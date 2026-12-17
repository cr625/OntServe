"""The parsed graph of the current version of an ontology, shared by the
entity page helpers (display.py, links.py).

The Turtle of an entity, its crosswalk links, its disjoint classes, its class
definition and the edges that point at it are read from the parsed current
version of its ontology. ``current_graph`` parses a version once per worker and
serves the graph to these helpers on every page of the ontology; a parse of
proethica-intermediate-extended (1.9 MB of Turtle) takes over a second.

An entry is kept per ontology under the id of the current version and the
SHA-256 digest of its content, both read on every call: a new version, or a
version whose content was rewritten in place (tools/reload_ontology.py),
replaces the entry at the next read. The cache holds at most
``ENTITY_GRAPH_CACHE_TRIPLES`` triples (config, about 1.2 KB of memory per
triple) of at most ``MAX_ENTRIES`` ontologies and evicts the ontology read least
recently; a larger graph is parsed for the request alone. Within a request the
version of an ontology is read from the database once.

The graphs are shared by the threads of a worker and are only read: callers
must not add or remove triples or bind prefixes.
"""
import hashlib
import threading
from collections import OrderedDict

import rdflib
from flask import current_app, has_app_context, has_request_context, request
from sqlalchemy import select

from web.models import db, OntologyVersion

DEFAULT_TRIPLES = 50_000
MAX_ENTRIES = 32
# Per request in the WSGI environ, not in g: g lives as long as the application
# context, which a test or a script can hold across several requests.
_ENVIRON_KEY = 'ontserve.current_version_graphs'


class GraphCache:
    """A bounded LRU of parsed graphs, one entry per ontology.

    An entry is ``(identity, graph, triples)``. Lookups and changes of the
    entries run under one lock. A graph is parsed outside it, by one thread per
    identity: a thread that asks for a graph another thread is parsing waits
    for that parse and reads its result."""

    def __init__(self, max_entries=MAX_ENTRIES):
        self.max_entries = max_entries
        self.triples = 0
        self._lock = threading.Lock()
        self._entries = OrderedDict()
        self._parsing = {}

    def _hit(self, key, identity):
        entry = self._entries.get(key)
        if entry is not None and entry[0] == identity:
            self._entries.move_to_end(key)
            return entry[1]
        return None

    def get(self, key, identity, content, limit):
        """The graph of ``content`` under ``identity``, parsed at the first
        request. Raises what the parser raises; a failed parse is not kept."""
        with self._lock:
            graph = self._hit(key, identity)
            if graph is not None:
                return graph
            parsing = self._parsing.setdefault(identity, threading.Lock())
        with parsing:
            with self._lock:
                graph = self._hit(key, identity)
            if graph is not None:
                return graph
            try:
                graph = rdflib.Graph()
                graph.parse(data=content, format='turtle')
                self._store(key, identity, graph, limit)
            finally:
                with self._lock:
                    if self._parsing.get(identity) is parsing:
                        del self._parsing[identity]
        return graph

    def _store(self, key, identity, graph, limit):
        size = len(graph)
        with self._lock:
            replaced = self._entries.pop(key, None)
            if replaced is not None:
                self.triples -= replaced[2]
            if size > limit:
                return
            self._entries[key] = (identity, graph, size)
            self.triples += size
            while self._entries and (self.triples > limit or len(self._entries) > self.max_entries):
                _, (_, _, evicted) = self._entries.popitem(last=False)
                self.triples -= evicted

    def clear(self):
        with self._lock:
            self._entries = OrderedDict()
            self.triples = 0

    def __len__(self):
        return len(self._entries)


_CACHE = GraphCache()


def _limit():
    if has_app_context():
        return int(current_app.config.get('ENTITY_GRAPH_CACHE_TRIPLES', DEFAULT_TRIPLES))
    return DEFAULT_TRIPLES


def current_graph(ontology):
    """The parsed graph of the current version of ``ontology``, or None when
    the ontology has no current version or the version has no content. Raises
    what the query raises (several current versions) and what the parser
    raises, as the parse in each helper did."""
    memo = request.environ.setdefault(_ENVIRON_KEY, {}) if has_request_context() else None
    if memo is not None and ontology.id in memo:
        return memo[ontology.id]
    row = db.session.execute(
        select(OntologyVersion.id, OntologyVersion.content).where(
            OntologyVersion.ontology_id == ontology.id,
            OntologyVersion.is_current.is_(True))
    ).one_or_none()
    graph = None
    if row is not None and row.content:
        identity = (row.id, hashlib.sha256(row.content.encode('utf-8')).hexdigest())
        graph = _CACHE.get(ontology.id, identity, row.content, _limit())
    if memo is not None:
        memo[ontology.id] = graph
    return graph
