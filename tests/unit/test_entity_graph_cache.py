"""The parsed graphs of the current ontology versions that the entity pages share
(web/ontology_routes/helpers/graphs.py)."""
import threading
import time

import pytest
import rdflib

from web.ontology_routes.helpers import graphs
from web.ontology_routes.helpers.graphs import GraphCache


def _ttl(n, ns='http://example.org/a#'):
    return '\n'.join([f'@prefix ex: <{ns}> .'] + [f'ex:s{i} ex:p ex:o{i} .' for i in range(n)])


@pytest.fixture
def parses(monkeypatch):
    """Counts the parses; each takes 0.1 s so that concurrent readers overlap."""
    calls = []
    real = rdflib.Graph.parse

    def counted(self, *args, **kwargs):
        calls.append(1)
        time.sleep(0.1)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(rdflib.Graph, 'parse', counted)
    return calls


def test_one_parse_per_version(parses):
    cache = GraphCache()
    first = cache.get(1, (10, 'a'), _ttl(3), limit=100)
    assert cache.get(1, (10, 'a'), _ttl(3), limit=100) is first
    assert len(first) == 3 and len(parses) == 1


def test_new_version_replaces_the_entry():
    cache = GraphCache()
    old = cache.get(1, (10, 'a'), _ttl(3), limit=100)
    new = cache.get(1, (11, 'b'), _ttl(5), limit=100)
    assert new is not old and len(new) == 5
    assert len(cache) == 1 and cache.triples == 5


def test_least_recently_read_is_evicted_past_the_limit():
    cache = GraphCache()
    cache.get(1, (1, 'a'), _ttl(4), limit=10)
    cache.get(2, (2, 'b'), _ttl(4), limit=10)
    cache.get(1, (1, 'a'), _ttl(4), limit=10)
    cache.get(3, (3, 'c'), _ttl(4), limit=10)
    assert list(cache._entries) == [1, 3] and cache.triples == 8


def test_entry_limit():
    cache = GraphCache(max_entries=2)
    for key in (1, 2, 3):
        cache.get(key, (key, 'x'), _ttl(1), limit=100)
    assert list(cache._entries) == [2, 3] and cache.triples == 2


def test_graph_over_the_limit_is_not_kept():
    cache = GraphCache()
    graph = cache.get(1, (1, 'a'), _ttl(20), limit=10)
    assert len(graph) == 20 and len(cache) == 0 and cache.triples == 0


def test_failed_parse_raises_and_is_not_kept():
    cache = GraphCache()
    with pytest.raises(Exception):
        cache.get(1, (1, 'a'), 'ex:s ex:p', limit=10)
    assert len(cache) == 0 and not cache._parsing


def test_concurrent_readers_share_one_parse(parses):
    cache = GraphCache()
    results = []
    threads = [threading.Thread(target=lambda: results.append(cache.get(1, (1, 'a'), _ttl(3), limit=100)))
               for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(parses) == 1 and len(results) == 4
    assert all(result is results[0] for result in results)


@pytest.mark.database
def test_current_graph_follows_the_current_version(app, db_session, helpers):
    from web.models import OntologyVersion

    ontology = helpers.create_test_ontology(db_session, name='graph-cache-test')
    version = OntologyVersion(ontology_id=ontology.id, version_number=1, content=_ttl(2), is_current=True)
    db_session.add(version)
    db_session.commit()

    with app.test_request_context('/'):
        first = graphs.current_graph(ontology)
        assert len(first) == 2 and graphs.current_graph(ontology) is first

    # The content of the version rewritten in place
    version.content = _ttl(3)
    db_session.commit()
    with app.test_request_context('/'):
        assert len(graphs.current_graph(ontology)) == 3

    # A new current version
    version.is_current = False
    db_session.add(OntologyVersion(ontology_id=ontology.id, version_number=2, content=_ttl(4), is_current=True))
    db_session.commit()
    with app.test_request_context('/'):
        assert len(graphs.current_graph(ontology)) == 4

    # No current version
    for v in db_session.query(OntologyVersion).filter_by(ontology_id=ontology.id):
        v.is_current = False
    db_session.commit()
    with app.test_request_context('/'):
        assert graphs.current_graph(ontology) is None
