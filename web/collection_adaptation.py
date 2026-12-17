"""
The adaptation page of a case of a collection whose collection ontology
declares an adaptation of its cases, read from the RDF index of the collection
(web/class_hierarchy_display.py) with the declarations and the table of the
cases that the case index reads (web/collection_cases.py).

    adaptation        the adaptation that the collection ontology declares,
                      or None
    adaptation_view   the adaptation page of one case for a chosen reuse
                      scope, or None for an unknown case or an unknown scope

Declarations. The terms of the declarations are read in the namespace of the
collection ontology, as the facets of the cases are. The header names the
scheme of the adaptation with caseAdaptation, and of several the first in the
order of the IRIs counts. The scheme names three relations, each with one
IRI: with scopeRelation the relation from a component of a case to its reuse
scope, with scopeOrder the relation from a reuse scope to the next wider one,
and with adaptationRelation the relation from an adapted case to the case
that it adapts. The groups are the top concepts of the scheme in the order of
categoryOrder, then of their labels, then of their IRIs. A group has its key
from skos:notation, else from the fragment of its IRI, its label, its comment
and its paths from partPath, which have the form of a path of a facet. It
states the kind of its entries with partValue, which is individual or case,
and a group without the statement has the kind individual. A group states
with adaptationNote what an adapted case has in the place of a component that
does not apply. A group of the kind individual can name with
replacementRelation the relation from a component of an adapted case to the
component of the source case in whose place it is.

A group with a key that is no key, with the key of an earlier group, with
another kind or without a readable path is left out, and so is a scheme that
lacks one of the three relations or has no group of the kind individual. Each
is logged as a warning that names the term and the reason. The declarations
are None where the header names no scheme of the adaptation.

Scopes. A reuse scope is an IRI that a term states with the scope relation,
or that a statement of the order relation has as its subject or as its value.
The next wider scope of a scope is the first in the order of the IRIs among
the IRIs other than itself that it states with the order relation. The wider
scopes of a scope are the scopes of the chain of the next wider scopes, which
ends at a scope without one or before a scope that the chain has reached. The
scopes are in the order of the number of their wider scopes, then of their
labels, then of their IRIs, so the widest scope comes first. The key of a
scope is the key of an individual (``term_key`` of web/collection_cases.py),
and the IRI for each of two scopes that would have one key.

Cases and components. The cases of a page are its case and the cases below
it. A group of the kind case gives, for a case, the cases other than that case
at the end of its paths, in the order of the case index. Each of these cases
follows the case that gives it and is followed by the cases that the groups
give for it, and a case has one place, the first. A group of the kind
individual gives, for a case, the IRIs at the end of its paths that are no
cases, which are the components of the case. A component belongs to the
first group in the order of the declarations that gives it for a case of the
page. It is listed once, with the cases of the page that have it.

Status. A page without a chosen scope lists the components with their stated
scopes. With a chosen scope a component applies where it states a scope and
each scope that it states is the chosen scope or one of its wider scopes. A
component that states another scope does not apply, and a component without
a stated scope has neither status. A case applies as it is where each of its
components applies and each case that a group of the kind case gives for it
applies as it is, and it needs an adapted case otherwise. Each scope has the
number of the components of the page that state it and the number that apply
where it is the chosen scope.

Values. Where the collection ontology declares a value table
(web/collection_values.py), the page names the table, and a component has
the number of the rows that the table of the component has.

Draft. A page has a draft where a scope is chosen and its case needs an
adapted case. The draft is a Turtle text with one new node for each case of
the page that needs an adapted case and one for each component that does not
apply and whose group names a replacement relation. A new node is in the
namespace ``PLACEHOLDER``. Its name is the fragment of its source with
``SUFFIX``, and the key of the source takes the place of the fragment where
two sources have one fragment. A number follows a name that an earlier node
has. A new node has the asserted classes and the label of its source, the
label with ", adapted" after it. The node of a case
states the adaptation relation and each relation that the adaptation relation
states as its superproperty, with the source case as the value. The node of a
component states the scopes of its source and, in the same way, the
replacement relation of its group with the source as the value.

A new node restates the statements of its source that the paths of the groups
give. For a path, these are the statements of its last relation from a node
before the end to an end, where the last relation is followed in its own
direction. The value of a restated statement is the component where it
applies, the new node of the component or of the case where the draft has
one, and the case where it applies as it is. In the place of a statement to a
component that does not apply and has no new node, the draft has a comment
line with the statement and the note of the group, and in the place of a
statement to a component without a stated scope a comment line that says so.
The restated statements of a node are in the order of the groups, within a
group the cases in the order of the case index and the components in the
order of their labels. A comment line names the relations of the other
statements of the source, which the draft does not restate. A new node ends
with a line that has a full stop alone, so each line of the node can be
removed by itself.

The draft names a term with a prefix where its namespace is the placeholder
namespace, which has the prefix ``ex``, one of the namespaces of ``_KNOWN``
or a namespace for which the graph of the index has a prefix. The graph has
the prefixes that the documents of the index declare. A term of another
namespace has its IRI in angle brackets, and so has a term whose name after
the namespace has not the form of a local name. Nothing is written to the
database.

A view holds plain data, as the views of web/collection_cases.py. A term for
a link has the shape of ``_ref`` of web/collection_taxonomy.py. A place that
links the case index has its parameters as a mapping of facet key to value
key, and a place that links the adaptation page has the key of the case and
of the scope. Nothing here touches Flask or the database. The declarations
and the scopes are computed once per index and kept in ``index.derived``.
"""

import logging
import re
import textwrap
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from rdflib import Literal, OWL, RDF, RDFS, URIRef
from rdflib.namespace import DCTERMS, PROV, SKOS, XSD

from web.class_hierarchy_display import local_name
from web.collection_cases import (Declarations, Path, _KEY, _LAST, _classes, _ends, _order, _table, read_path,
                                  term_key)
from web.collection_taxonomy import _ref, first_sentence
from web.collection_values import value_count, value_table

logger = logging.getLogger(__name__)

KINDS = ('individual', 'case')
APPLIES, ADAPT, UNSTATED = 'applies', 'adapt', 'unstated'
PLACEHOLDER = 'https://example.org/adapted-case#'   # the namespace of the new nodes of a draft
SUFFIX = '-adapted'
_WIDTH = 100        # the length of a comment line of a draft
_KNOWN = {str(RDF): 'rdf', str(RDFS): 'rdfs', str(OWL): 'owl', str(XSD): 'xsd', str(SKOS): 'skos',
          str(PROV): 'prov', str(DCTERMS): 'dcterms'}
_PREFIX = re.compile(r'[A-Za-z][A-Za-z0-9_-]*')
_LOCAL = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*')
_METADATA = frozenset({RDF.type, RDFS.label, RDFS.comment, RDFS.isDefinedBy})


@dataclass(frozen=True)
class Group:
    iri: str
    key: str
    label: str
    comment: str
    paths: Tuple[Path, ...]
    kind: str
    note: str                       # what an adapted case has in the place of a component that does not apply
    replacement: Optional[str]      # IRI of the relation from a new component to its source


@dataclass(frozen=True)
class Adaptation:
    ontology: str           # IRI of the collection ontology
    iri: str                # IRI of the scheme of the adaptation
    label: str
    comment: str
    scope_relation: str     # IRI of the relation from a component to its reuse scope
    scope_order: str        # IRI of the relation from a reuse scope to the next wider one
    relation: str           # IRI of the relation from an adapted case to the case that it adapts
    groups: Tuple[Group, ...]


# --- Declarations ---

def adaptation(index, cases: Optional[Declarations]) -> Optional[Adaptation]:
    """The adaptation that the collection ontology of the case declarations declares, read once
    per index."""
    if index is None or cases is None:
        return None
    key = ('case adaptation', cases.ontology)
    if key not in index.derived:
        index.derived[key] = _read(index, cases.ontology)
    return index.derived[key]


def adaptation_sources(index, declared: Optional[Adaptation], case: URIRef) -> List[Dict[str, Any]]:
    """The source cases explicitly named by the collection's adaptation relation."""
    if declared is None:
        return []
    sources = index.g.objects(case, URIRef(declared.relation))
    return [_ref(index, node) for node in sorted(
        (source for source in sources if isinstance(source, URIRef)), key=lambda node: _order(index, node))]


def _paths(index, node, predicate) -> Tuple[Path, ...]:
    """The readable paths that a term states, by their number of relations and then by their text."""
    found = []
    for value in sorted(str(v) for v in index.g.objects(node, predicate) if isinstance(v, Literal)):
        path = read_path(value)
        if path is None:
            logger.warning('Case adaptation: %s states %r, which is no path', node, value)
        elif path not in found:
            found.append(path)
    return tuple(sorted(found, key=lambda path: (len(path), ' '.join(
        ('^' if step.inverse else '') + step.iri for step in path))))


def _read(index, ontology_iri: str) -> Optional[Adaptation]:
    g = index.g
    namespace = ontology_iri.rstrip('#/') + '#'

    def term(name: str) -> URIRef:
        return URIRef(namespace + name)

    def first(node, name: str) -> Optional[URIRef]:
        return next(iter(sorted(v for v in g.objects(node, term(name)) if isinstance(v, URIRef))), None)

    def position(node) -> Tuple[int, Any, str]:
        value = g.value(node, term('categoryOrder'))
        number = value.toPython() if isinstance(value, Literal) else None
        if not isinstance(number, int) or isinstance(number, bool):
            number = _LAST
        return (number, index.sort_key(node), str(node))

    scheme = first(URIRef(ontology_iri), 'caseAdaptation')
    if scheme is None:
        return None
    named = {name: first(scheme, name) for name in ('scopeRelation', 'scopeOrder', 'adaptationRelation')}
    missing = [name for name, relation in named.items() if relation is None]
    if missing:
        logger.warning('Case adaptation: the scheme %s is left out, since it states no %s', scheme,
                       ' and no '.join(missing))
        return None
    tops = {t for t in set(g.objects(scheme, SKOS.hasTopConcept)) | set(g.subjects(SKOS.topConceptOf, scheme))
            if isinstance(t, URIRef)}
    groups, keys = [], set()
    for node in sorted(tops, key=position):
        key = index.text(node, SKOS.notation) or local_name(node)
        kind = index.text(node, term('partValue')) or KINDS[0]
        paths = _paths(index, node, term('partPath'))
        reason = None
        if not _KEY.fullmatch(key):
            reason = f'its key {key!r} is not a key of a group'
        elif key in keys:
            reason = f'an earlier group has the key {key!r}'
        elif kind not in KINDS:
            reason = f'its kind {kind!r} is not individual or case'
        elif not paths:
            reason = 'it has no readable path'
        if reason:
            logger.warning('Case adaptation: the group %s is left out, since %s', node, reason)
            continue
        keys.add(key)
        replacement = first(node, 'replacementRelation') if kind == KINDS[0] else None
        groups.append(Group(iri=str(node), key=key, label=index.text(node, RDFS.label) or local_name(node),
                            comment=index.text(node, RDFS.comment), paths=paths, kind=kind,
                            note=index.text(node, term('adaptationNote')),
                            replacement=str(replacement) if replacement is not None else None))
    if not any(group.kind == KINDS[0] for group in groups):
        logger.warning('Case adaptation: the scheme %s is left out, since it has no readable group of the kind '
                       'individual', scheme)
        return None
    return Adaptation(ontology=ontology_iri, iri=str(scheme),
                      label=index.text(scheme, RDFS.label) or local_name(scheme),
                      comment=index.text(scheme, RDFS.comment), scope_relation=str(named['scopeRelation']),
                      scope_order=str(named['scopeOrder']), relation=str(named['adaptationRelation']),
                      groups=tuple(groups))


# --- Scopes ---

class _Scopes:
    """The reuse scopes of an index in their order, and the scopes that each term states."""

    def __init__(self, index, declared: Adaptation):
        g = index.g
        relation, order = URIRef(declared.scope_relation), URIRef(declared.scope_order)
        self.of = defaultdict(set)      # a term to the scopes that it states
        for component, scope in g.subject_objects(relation):
            if isinstance(component, URIRef) and isinstance(scope, URIRef):
                self.of[component].add(scope)
        nodes = {scope for scopes in self.of.values() for scope in scopes}
        above = {}                      # a scope to its next wider scope
        for scope in sorted({s for s in g.subjects(order, None) if isinstance(s, URIRef)}):
            stated = sorted(o for o in g.objects(scope, order) if isinstance(o, URIRef) and o != scope)
            if stated:
                above[scope] = stated[0]
            if len(stated) > 1:
                logger.warning('Case adaptation: the scope %s names %d next wider scopes, of which %s counts',
                               scope, len(stated), stated[0])
        nodes |= set(above) | set(above.values())
        nodes |= {o for o in g.objects(None, order) if isinstance(o, URIRef)}
        self.wider = {}                 # a scope to its wider scopes, the next one first
        for scope in nodes:
            chain = []
            while (chain[-1] if chain else scope) in above:
                following = above[chain[-1] if chain else scope]
                if following == scope or following in chain:
                    break
                chain.append(following)
            self.wider[scope] = tuple(chain)
        self.order = sorted(nodes, key=lambda scope: (len(self.wider[scope]), _order(index, scope)))
        wanted = {scope: term_key(index, scope) for scope in self.order}
        taken = Counter(wanted.values())
        self.key_of = {scope: key if taken[key] == 1 else str(scope) for scope, key in wanted.items()}
        self.node_of = {key: scope for scope, key in self.key_of.items()}

    def status(self, term: URIRef, chosen: URIRef) -> str:
        """Whether a term applies as it is for a chosen scope, does not apply, or states no scope."""
        stated = self.of.get(term)
        if not stated:
            return UNSTATED
        return APPLIES if stated <= {chosen, *self.wider[chosen]} else ADAPT

    def stated(self, index, term: URIRef) -> List[URIRef]:
        """The scopes that a term states, in the order of the scopes."""
        return sorted(self.of.get(term, ()), key=self.order.index)


def _scopes(index, declared: Adaptation) -> _Scopes:
    key = ('case adaptation scopes', declared.ontology)
    if key not in index.derived:
        index.derived[key] = _Scopes(index, declared)
    return index.derived[key]


# --- Cases, components and their status ---

class _Plan:
    """The cases of an adaptation page with their components by group and, for a chosen scope, the
    status of each component, the cases that need an adapted case and the new nodes of a draft."""

    def __init__(self, index, table, declared: Adaptation, scopes: _Scopes, case: URIRef,
                 chosen: Optional[URIRef]):
        self.index, self.declared, self.scopes, self.case, self.chosen = index, declared, scopes, case, chosen
        position = self.position = table.position
        self.rank = {group.key: number for number, group in enumerate(declared.groups)}
        components = [group for group in declared.groups if group.kind == KINDS[0]]
        listings = [group for group in declared.groups if group.kind == KINDS[1]]
        self.group_of = {}                  # a component or a case below a case to its group
        self.restated = defaultdict(set)    # a node to the statements (relation, value) that a draft restates

        def listed(member: URIRef) -> List[URIRef]:
            found = set()
            for group in listings:
                for path in group.paths:
                    for anchor, end in _ends(index, member, path):
                        if end in position and end != member:
                            found.add(end)
                            self.group_of.setdefault(end, group)
                            if not path[-1].inverse and isinstance(anchor, URIRef):
                                self.restated[anchor].add((URIRef(path[-1].iri), end))
            return sorted(found, key=position.__getitem__)

        # The case and the cases below it, each before the cases that the groups give for it
        self.members, self.depth, self.listed = [], {}, {}
        pending = [(case, 0)]
        while pending:
            member, depth = pending.pop()
            if member in self.depth:
                continue
            self.members.append(member)
            self.depth[member] = depth
            self.listed[member] = listed(member)
            pending.extend((other, depth + 1) for other in reversed(self.listed[member]) if other not in self.depth)
        self.own = defaultdict(set)         # a case to its components
        self.cases_of = defaultdict(list)   # a component to the cases of the page that have it
        for group in components:
            for member in self.members:
                for path in group.paths:
                    for anchor, end in _ends(index, member, path):
                        if not isinstance(end, URIRef) or end in position:
                            continue
                        self.group_of.setdefault(end, group)
                        self.own[member].add(end)
                        if member not in self.cases_of[end]:
                            self.cases_of[end].append(member)
                        if not path[-1].inverse and isinstance(anchor, URIRef):
                            self.restated[anchor].add((URIRef(path[-1].iri), end))
        self.components = sorted(self.cases_of, key=self.place)
        self.status, self.needs, self.new = {}, {}, {}
        if chosen is None:
            return
        self.status = {component: scopes.status(component, chosen) for component in self.components}
        self.needs = {member: any(self.status[component] != APPLIES for component in self.own[member])
                      for member in self.members}
        changed = True
        while changed:
            changed = False
            for member in self.members:
                if not self.needs[member] and any(self.needs[other] for other in self.listed[member]):
                    self.needs[member] = changed = True
        replaced = [component for component in self.components
                    if self.status[component] == ADAPT and self.group_of[component].replacement]
        self.new = _names(index, [member for member in self.members if self.needs[member]] + replaced)

    def counts(self, components) -> Dict[str, int]:
        found = Counter(self.status[component] for component in components) if self.status else {}
        return {name: found.get(name, 0) for name in (APPLIES, ADAPT, UNSTATED)}

    def place(self, node: URIRef) -> Tuple[int, Any, Any]:
        """The place of a component or of a case below a case among the entries of its group: a
        case in the order of the case index, a component by its label."""
        if node in self.position:
            return (self.rank[self.group_of[node].key], 0, self.position[node])
        return (self.rank[self.group_of[node].key], 1, _order(self.index, node))


def _names(index, sources: List[URIRef]) -> Dict[URIRef, URIRef]:
    """A node of the placeholder namespace for each source, in the order of the sources."""
    wanted = {source: local_name(source) for source in sources}
    count = Counter(wanted.values())
    names, taken = {}, set()
    for source in sources:
        name = wanted[source] if count[wanted[source]] == 1 else term_key(index, source)
        name = re.sub(r'[^A-Za-z0-9._-]+', '-', name).strip('-.') or 'node'
        candidate, number = name + SUFFIX, 1
        while candidate in taken:
            number += 1
            candidate = f'{name}{SUFFIX}-{number}'
        taken.add(candidate)
        names[source] = URIRef(PLACEHOLDER + candidate)
    return names


# --- Adaptation page ---

def adaptation_view(index, cases: Declarations, declared: Adaptation, case_key: str,
                    scope_key: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The adaptation page of a case, or None for a key that names no case and for a scope key
    that names no scope."""
    table = _table(index, cases)
    case = next((node for node in table.cases if term_key(index, node) == case_key), None)
    if case is None:
        return None
    scopes = _scopes(index, declared)
    chosen = None
    if scope_key:
        chosen = scopes.node_of.get(scope_key)
        if chosen is None:
            return None
    plan = _Plan(index, table, declared, scopes, case, chosen)
    row_table = value_table(index, declared.ontology)

    def scope_view(scope: URIRef) -> Dict[str, Any]:
        return {'key': scopes.key_of[scope], 'label': index.label(scope), 'term': _ref(index, scope)}

    def component_view(component: URIRef) -> Dict[str, Any]:
        return {'term': _ref(index, component), 'key': term_key(index, component),
                'classes': _classes(index, component),
                'summary': first_sentence(index.text(component, RDFS.comment)),
                'scopes': [scope_view(scope) for scope in scopes.stated(index, component)],
                'status': plan.status.get(component), 'replaced': component in plan.new,
                'value_count': value_count(index, row_table, str(component)),
                'cases': [{'case': _ref(index, member), 'key': term_key(index, member)}
                          for member in plan.cases_of[component]]}

    groups = []
    for group in declared.groups:
        if group.kind != KINDS[0]:
            continue
        own = [component for component in plan.components if plan.group_of[component] is group]
        if not own:
            continue
        relation = URIRef(group.replacement) if group.replacement else None
        groups.append({'key': group.key, 'label': group.label, 'comment': group.comment, 'note': group.note,
                       'replacement': {'label': index.label(relation), 'term': _ref(index, relation)}
                       if relation is not None else None,
                       'components': [component_view(component) for component in own], **plan.counts(own)})
    stated = Counter(scope for component in plan.components for scope in scopes.of.get(component, ()))
    choices = [{**scope_view(scope), 'comment': index.text(scope, RDFS.comment), 'depth': len(scopes.wider[scope]),
                'stated': stated[scope], 'selected': scope == chosen,
                'applies': sum(1 for component in plan.components if scopes.status(component, scope) == APPLIES)}
               for scope in scopes.order]
    members = [{'case': _ref(index, member), 'key': term_key(index, member), 'label': index.label(member),
                'depth': plan.depth[member], 'components': len(plan.own[member]),
                'needs': plan.needs.get(member), **plan.counts(plan.own[member])}
               for member in plan.members]
    facets = sorted((facet for facet in cases.facets if facet.finder is not None),
                    key=lambda facet: (facet.finder, cases.facets.index(facet)))
    values = []
    for facet in facets:
        held = table.facets[facet.key]
        values.append({'key': facet.key, 'label': facet.label, 'values': [
            {'key': key, 'label': held.labels[key], 'params': {facet.key: key}} for key in held.specific[case]]})
    return {'label': declared.label, 'comment': declared.comment,
            'case': _ref(index, case), 'key': term_key(index, case), 'case_label': index.label(case),
            'summary': first_sentence(index.text(case, RDFS.comment)),
            'within': [{'case': _ref(index, other), 'key': term_key(index, other)} for other in table.within(case)],
            'values': values, 'scopes': choices, 'chosen': scope_view(chosen) if chosen is not None else None,
            'value_table': {'key': row_table.key, 'label': row_table.label} if row_table is not None else None,
            'members': members, 'below': len(plan.members) - 1,
            'listings': [{'key': group.key, 'label': group.label, 'note': group.note}
                         for group in declared.groups if group.kind == KINDS[1]],
            'groups': groups, 'total': len(plan.components), **plan.counts(plan.components),
            'replaced': sum(1 for component in plan.components if component in plan.new),
            'adapted': sum(1 for member in plan.members if member in plan.new),
            'draft': _draft(plan)}


# --- Draft ---

class _Turtle:
    """The terms of a Turtle text, with the namespaces that the text names by a prefix."""

    def __init__(self, index):
        self.prefixes = {PLACEHOLDER: 'ex', **_KNOWN}
        taken = set(self.prefixes.values())
        for prefix, namespace in sorted((str(prefix), str(namespace)) for prefix, namespace in index.g.namespaces()):
            if namespace not in self.prefixes and prefix not in taken and _PREFIX.fullmatch(prefix):
                self.prefixes[namespace] = prefix
                taken.add(prefix)
        self.spaces = sorted(self.prefixes, key=lambda namespace: (-len(namespace), namespace))
        self.used = set()

    def term(self, node) -> str:
        if isinstance(node, Literal):
            return node.n3()
        text = str(node)
        for namespace in self.spaces:
            if text.startswith(namespace) and _LOCAL.fullmatch(text[len(namespace):]):
                self.used.add(namespace)
                return f'{self.prefixes[namespace]}:{text[len(namespace):]}'
        return node.n3()

    def declared(self) -> List[str]:
        return [f'@prefix {self.prefixes[namespace]}: <{namespace}> .'
                for namespace in sorted(self.used, key=lambda namespace: self.prefixes[namespace])]


def _plain(text: str) -> str:
    """A text on one line, so that it stays within a comment line or a literal on one line."""
    return ' '.join(str(text).split())


def _comment(text: str, indent: str = '') -> List[str]:
    return [f'{indent}# {line}' for line in textwrap.wrap(_plain(text), _WIDTH - len(indent) - 2,
                                                        break_long_words=False, break_on_hyphens=False)]


def _number(count: int, singular: str, plural: str) -> str:
    return f'{count} {singular if count == 1 else plural}'


def _draft(plan: _Plan) -> Optional[str]:
    """The Turtle text of a draft of an adapted case, or None where no scope is chosen or the case
    applies as it is."""
    if plan.chosen is None or not plan.needs[plan.case]:
        return None
    index, declared, scopes = plan.index, plan.declared, plan.scopes
    turtle = _Turtle(index)
    scope_relation = URIRef(declared.scope_relation)

    def label(node) -> str:
        return _plain(index.label(node))

    def with_above(relation: URIRef) -> List[URIRef]:
        """A relation and each relation that it states as its superproperty."""
        above = sorted(o for o in index.g.objects(relation, RDFS.subPropertyOf)
                       if isinstance(o, URIRef) and o != relation)
        return [relation, *above]

    def block(source: URIRef, to_source: List[URIRef], note: str, scoped: bool) -> List[str]:
        kinds = sorted(index.types.get(source, set()) - {OWL.NamedIndividual}, key=lambda kind: _order(index, kind))
        lines = [f'{turtle.term(plan.new[source])} a '
                 + ', '.join(turtle.term(kind) for kind in [OWL.NamedIndividual, *kinds]) + ' ;']
        lines.append(f'    {turtle.term(RDFS.label)} {turtle.term(Literal(label(source) + ", adapted", lang="en"))} ;')
        restated = set(plan.restated.get(source, ()))
        if scoped:
            for scope in scopes.stated(index, source):
                lines.append(f'    {turtle.term(scope_relation)} {turtle.term(scope)} ;')
                restated.add((scope_relation, scope))
        for relation in to_source:
            lines.append(f'    {turtle.term(relation)} {turtle.term(source)} ;')
        if note:
            lines += _comment(note, '    ')
        current = None
        for relation, value in sorted(plan.restated.get(source, ()),
                                      key=lambda pair: (plan.place(pair[1]), str(pair[0]))):
            group = plan.group_of[value]
            if group is not current:
                current = group
                lines.append(f'    # {_plain(group.label)}')
            status = plan.status.get(value)
            if value in plan.new:
                lines.append(f'    {turtle.term(relation)} {turtle.term(plan.new[value])} ;')
            elif status in (APPLIES, None):
                # A component that applies, or a case that applies as it is
                lines.append(f'    {turtle.term(relation)} {turtle.term(value)} ;')
            else:
                left_out = f'{turtle.term(relation)} {turtle.term(value)}'
                reason = 'does not apply' if status == ADAPT else 'states no reuse scope'
                lines += _comment(f'"{label(value)}" {reason}, so the draft leaves out {left_out}.'
                                  + (f' {group.note}' if status == ADAPT and group.note else ''), '    ')
        others = sorted({turtle.term(relation) for relation, value in index.g.predicate_objects(source)
                         if relation not in _METADATA and (relation, value) not in restated})
        if others:
            lines += _comment('Statements of the source that the draft does not restate have these relations: '
                              + ', '.join(others) + '.', '    ')
        lines.append('    .')
        return lines

    blocks = []
    relation = with_above(URIRef(declared.relation))
    for member in plan.members:
        if member in plan.new:
            blocks.append(block(member, relation, '', False))
    for component in plan.components:
        if component in plan.new:
            group = plan.group_of[component]
            blocks.append(block(component, with_above(URIRef(group.replacement)), group.note, True))
    counts = plan.counts(plan.components)
    replaced = sum(1 for component in plan.components if component in plan.new)
    below = len(plan.members) - 1
    where = f' and of the {_number(below, "case", "cases")} below it' if below else ''
    summary = (f'Of the {_number(len(plan.components), "component", "components")} of the source case{where}, '
               f'{_number(counts[APPLIES], "applies as it is", "apply as they are")} and '
               f'{_number(counts[ADAPT], "does", "do")} not apply.')
    if counts[UNSTATED]:
        summary += f' {_number(counts[UNSTATED], "component states", "components state")} no reuse scope.'
    head = _comment('Draft of an adapted case')
    head += _comment(f'Source case: "{label(plan.case)}" <{plan.case}>')
    head += _comment(f'Chosen scope: "{label(plan.chosen)}". The other setup agrees with the setup of the source '
                     f'case down to this scope.')
    head += _comment(summary)
    head += _comment(f'The draft has a new node in the place of {_number(len(plan.new) - replaced, "case", "cases")} '
                     f'and of {_number(replaced, "component", "components")}. A new node restates a statement of '
                     f'its source to a component that applies, and it names the new node in the place of a '
                     f'component or a case that has one. A comment line is in the place of each other statement '
                     f'to a component.')
    head += _comment(f'A new node is in the placeholder namespace <{PLACEHOLDER}>. Its name, its label and its '
                     f'classes come from its source and are to be checked for the other setup. It names its '
                     f'source, and a component has the reuse scope of its source. A statement of the adapted case '
                     f'is to be written where a comment line names a statement that the draft leaves out. A line '
                     f'that begins with # is a comment.')
    body = [line for lines in blocks for line in [''] + lines]
    return '\n'.join(head + [''] + turtle.declared() + body) + '\n'
