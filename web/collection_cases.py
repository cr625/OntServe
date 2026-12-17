"""
The case index and the case pages of a collection whose collection ontology
declares facets of its cases and parts of a case page, read from the RDF index
of the collection (web/class_hierarchy_display.py).

    declarations    the facets and the parts that the collection ontology
                    declares, or None
    index_view      the case index for a selection of values, or None for a
                    selection that names an unknown facet or value
    case_view       the case page of one case, or None for a term that is no case
    term_cases      the rows of the card "Cases" on the page of a term
    occurrent_parts the occurrent parts of a process in their order
    landing_cases   the values of the first facet, for the collection page

Declarations. The terms of the declarations are read in the namespace of the
collection ontology, ``ontology_iri.rstrip('#/') + '#'``, as read_scheme reads
categoryOrder (web/term_categories.py). The header names the scheme of the
facets with caseFacets and the scheme of the parts with caseParts, and of
several the first in the order of the IRIs counts. facetOf on the scheme of
the facets names the class of the cases. The facets are the concepts of that
scheme with a skos:notation that state no other such concept with
skos:broader, in the order of categoryOrder, then of their labels, then of
their IRIs. A facet has its key from skos:notation, its label, its comment,
its paths from facetPath and the kind of its values from facetValue, which is
individual, class, literal or concept. A facet may also state its qualifier
with facetQualifier, its coverage class with facetCoverage and the position of
its column in the list of the cases with facetColumn. A facet of the finder of
the case map (web/collection_map.py) states its position there with
facetFinder and the words before its choice with finderLead. A key matches
``[a-z][a-z0-9-]*`` and is neither ``key`` nor ``page``, the names of the
collection and of the page in the address of the case index, and of two
facets with one key the first in the order counts. The values of a facet of
the kind concept are declared. They are the concepts of the scheme with a
skos:notation that state the facet with skos:broader, in the order of
categoryOrder, each with its key from skos:notation, its label, its comment
and its paths from facetPath. Such a facet has no path of its own, no
qualifier and no coverage class, and of two of its values with one key the
first counts. The relations of a path are separated by white space. A relation
is an IRI that begins with http:// or https://, and a circumflex before it
marks the relation as followed against its direction. A text with no relation
or with another token is no path. The paths of one declaration are in the
order of their number of relations, then of their text, since a graph keeps
no order of the values of a property.

The parts are the top concepts of the scheme of the parts in the order of
categoryOrder, then of their labels, each with its key, its label and its
comment. The sections are the concepts of that scheme with a skos:notation
and skos:broader a part, in the order of categoryOrder within their part, each
with its key, its label, its comment and its paths from partPath. The key of
a part or a section is its skos:notation, else the fragment of its IRI. A
section states the kind of its entries with partValue, which is individual or
case, and a section without the statement has the kind individual.

A facet without a readable path or with another kind is left out, and so are
a value without a readable path or with a key that is no key, a facet of the
kind concept without a value, a concept below a concept that is no facet of
the kind concept, a section without a readable path or with another kind, and
a part without a section. Each is logged as a warning that names the term and
the reason. The declarations are None where the header names no scheme of
facets, where the scheme names no class of the cases, or where no facet
remains. The parts are empty where the header names no scheme of parts.

Cases, paths and values. A case is an individual with an asserted class that
is the class of the cases or has it among its ancestors. A path is followed
over the asserted statements of the index without a reasoner. A relation
against its direction leads from an object to its subjects, a literal ends a
path, and a blank node at the end of a path is left out. A value of the kind
individual is an IRI at the end of a path. A class facet uses classes defined by the collection and any named
classes it selects with facetIncludeClass. It matches a class at the end
of a path or a type of that endpoint, including eligible superclasses. A value of the kind literal is a literal
at the end of a path, and a boolean has the labels yes and no. A case has a
declared value of a facet of the kind concept where one of the paths of the
value has an end other than a blank node. If the value declares a facetTarget,
the path must reach a declared target. For a final forward rdf:type step, an
asserted subclass of the target also qualifies. Where a facet has a qualifier, each
node before the end of a path gives the pairs of a value at the end and a
stated value of the qualifier property of that node, and a pair is listed
below its value.

The key of an individual is the name of its ontology, a dot and its fragment
(``owner`` and ``fragment`` of ``Hierarchy.term``). A class has its fragment,
a literal its lexical form, a boolean true or false, and a declared value its
skos:notation. Literals with one lexical form are one value. A pair has the
key of its value, a tilde and the key of the stated value. An individual
without an ontology in the index has its IRI as its key, and so has each of
two values of one facet that would have one key. A key is looked up as a
whole.

A boolean true comes before false, a declared value has its declared position,
and every other value follows the order of its label, a number in a label
compared as a number (``Hierarchy.sort_key``), then its IRI. A class value is
listed below the first by label of its asserted parents that are values of the
facet, and at the top without one. Where a facet has the kind class, a row of
the list, the header of a case page and the related cases name the most
specific values of a case, which leave out a value that is an ancestor of
another value of the case. The rank of a case is the position of its first
value in the first facet, a case without a value last, then its label, then
its IRI. The coverage of a facet is the individuals of its coverage class or
of a class below it, less the ends of the paths of the facet over all cases.

Cases below a case. A section of the kind case lists, for a case, the cases
other than that case at the end of its paths. A listed case is placed below
the first by rank of the cases that list it, of several sections of that case
the first in the order of the declarations, and a case that would then be
below itself keeps its place. The cases with no case above them follow the
least rank among themselves and the cases below them. Each case is followed
by the cases below it in the order of their ranks, each again with the cases
below it. Where no section of the kind case lists a case, the order is the
order of the ranks.

Selection and counts. A selection maps a facet key to the key of a value, of
a pair, or ``-``. A case matches a value or a pair that it has, and ``-``
where it has no value in the facet. A case is selected where it matches in
each facet of the selection. A facet key that the declarations do not have
and a key that no case has in that facet are unknown, and ``-`` is known in
each facet. The count of a value is the number of the cases that have it and
match the selection in the other facets, so the values beside a selected
value keep their counts. A value or a pair with the count 0 is left out
unless it is selected. The entry "none stated" has the key ``-`` and the
number of the matching cases without a value, and it is shown where that
number is above 0 or the entry is selected. A page has ``PAGE_SIZE`` cases,
and a page number outside the pages becomes the nearest page. A row has the
case, the first sentence of its comment and, for each facet with a column,
the values of the case, in the order of the column positions. A row of a
case below another case also names that case with the section of its listing
and whether the case has a row on the page (``within``). Its depth is the
number of the cases above it that have a row on the page, counted from the
case that lists it up to the first case without a row.

Case page. The header has the label and the comment of the case, its most
specific asserted classes, and for each facet the values of the case with
the parameters that select them, a pair with its value, and "none stated"
where the case has no value. The trail names the first value of the case in
the first facet, and ``within`` names the cases above the case from the
outermost. A section of the kind individual lists the IRIs at the end of its
paths. An IRI that is no case has a card with the term, its most specific
classes, its category (``term_category``), its comment and its stated
relations as ``Hierarchy.asserted_groups`` gives them, and the cards are in
the order of the values. A component with occurrent parts has them in their
order, and its relations then leave out has occurrent part. An IRI that is a
case has a row as in the list of the cases, and the rows follow the cards in
the order of the cases. A section of the kind case has the rows of the cases
that it lists, grouped under each of their most specific values of the first
facet in the order of the values, the cases without a value last. Its rows
leave out the column of the first facet and the columns of the facets of the
kind concept, and the section is left out where it lists no case, as is a
part without a section. The count of a section is the number of its cards and
of its distinct cases. The summary names each section with an entry. The
other statements are the stated relations of the case without each relation
that is the first relation of a path of a facet or a section in its own
direction. A case is named by each other case that states a relation to it,
in the order of the cases. For each facet and each most specific value of the
case that another case has, the related cases give the number of these cases
and the first ``PREVIEW`` of them in the order of the cases. A pair gives no
such row.

Card "Cases". A class has one row for each facet of the kind class that has
the class among its values, with the number of its cases. A declared value
that a case has gives a row with the label of its facet, the number of its
cases, the first ``PREVIEW`` of them and the parameters that select it. For
an individual the paths of the facets of the kind individual come first, then
those of the sections, then those of the other facets, and a path that a
later place repeats counts at its first place. Each facet or section with a
path that ends at the individual for some case gives one row, in the order of
its first such path. The row has the label of the facet or section, the
number of the cases of these paths, the first ``PREVIEW`` of them, and the
first ``PREVIEW`` nodes by label before the end of those of the paths that
have two relations or more. A path of a section of the kind case counts for
an individual that is a case alone, and not for the case from which it
starts. A row of a facet of the kind individual has the parameters that
select the individual.

Occurrent parts. The parts of a process are the IRIs that it states with
has occurrent part (``HAS_OCCURRENT_PART``). Their order takes, again and
again, the first by label of the parts that no remaining part precedes
(``PRECEDES``). Parts that a cycle of such statements holds follow in the
order of their labels.

A view holds plain data. A term for a link has the shape of ``_ref`` of
web/collection_taxonomy.py, and each place that links the case index has its
parameters as a mapping of facet key to value key, from which the templates
build the address (collection_cases.html, collection_case.html,
entity_detail.html, collection_stack.html). Nothing here touches Flask or the
database. What depends on the index alone is computed once and kept in
``index.derived``.
"""

import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, NamedTuple, Optional, Tuple

from rdflib import BNode, Literal, RDF, RDFS, URIRef
from rdflib.namespace import SKOS, XSD

from web.class_hierarchy_display import PAGE_SIZE, PREVIEW, local_name
from web.collection_taxonomy import _own_classes, _ref, first_sentence, scheme_of, term_category

logger = logging.getLogger(__name__)

HAS_OCCURRENT_PART = URIRef('http://purl.obolibrary.org/obo/BFO_0000117')
PRECEDES = URIRef('http://purl.obolibrary.org/obo/BFO_0000063')
KINDS = ('individual', 'class', 'literal', 'concept')
SECTION_KINDS = ('individual', 'case')
NONE = '-'
_KEY = re.compile(r'[a-z][a-z0-9-]*')
_RESERVED = frozenset({'key', 'page'})  # the collection and the page in the address of the case index
_LAST = 10 ** 6     # the position of a concept without categoryOrder


class Step(NamedTuple):
    """One relation of a path, ``inverse`` where it is followed against its direction."""
    iri: str
    inverse: bool


Path = Tuple[Step, ...]


@dataclass(frozen=True)
class Value:
    """A value that a facet of the kind concept declares, with the paths that give it to a case."""
    iri: str
    key: str
    label: str
    comment: str
    paths: Tuple[Path, ...]
    targets: FrozenSet[URIRef] = frozenset()


@dataclass(frozen=True)
class Facet:
    iri: str
    key: str
    label: str
    comment: str
    paths: Tuple[Path, ...]
    kind: str
    qualifier: Optional[str]
    coverage: Optional[str]
    column: Optional[int]
    values: Tuple[Value, ...] = ()
    finder: Optional[int] = None    # the position of the facet in the finder of the case map
    lead: str = ''                  # the words before the choice of a value in the finder
    include_classes: FrozenSet[URIRef] = frozenset()


@dataclass(frozen=True)
class Section:
    iri: str
    key: str
    label: str
    comment: str
    paths: Tuple[Path, ...]
    kind: str = 'individual'


@dataclass(frozen=True)
class Part:
    iri: str
    key: str
    label: str
    comment: str
    sections: Tuple[Section, ...]


@dataclass(frozen=True)
class Declarations:
    ontology: str       # IRI of the collection ontology
    iri: str            # IRI of the scheme of the facets
    cases: str          # IRI of the class of the cases
    label: str
    comment: str
    facets: Tuple[Facet, ...]
    parts: Tuple[Part, ...]

    @property
    def listings(self) -> Tuple[Section, ...]:
        """The sections of the kind case, in the order of the parts and of their sections."""
        return tuple(section for part in self.parts for section in part.sections if section.kind == 'case')


# --- Declarations ---

def read_path(text: str) -> Optional[Path]:
    """The steps of a path, or None for a text that is no path."""
    steps = []
    for token in text.split():
        inverse = token.startswith('^')
        iri = token[1:] if inverse else token
        if not iri.startswith(('http://', 'https://')) or len(iri.split('//', 1)[1]) == 0:
            return None
        steps.append(Step(iri, inverse))
    return tuple(steps) or None


def declarations(index, ontology_iri: Optional[str]) -> Optional[Declarations]:
    """The facets and the parts that the collection ontology declares, read once per index."""
    if index is None or not ontology_iri:
        return None
    key = ('case declarations', ontology_iri)
    if key not in index.derived:
        index.derived[key] = _read(index, ontology_iri)
    return index.derived[key]


def _read(index, ontology_iri: str) -> Optional[Declarations]:
    g = index.g
    namespace = ontology_iri.rstrip('#/') + '#'
    header = URIRef(ontology_iri)

    def term(name: str) -> URIRef:
        return URIRef(namespace + name)

    def text(node, predicate=RDFS.label) -> str:
        return index.text(node, predicate)

    def first(node, predicate) -> Optional[URIRef]:
        return next(iter(sorted(v for v in g.objects(node, predicate) if isinstance(v, URIRef))), None)

    def position(node) -> Tuple[int, Any, str]:
        value = g.value(node, term('categoryOrder'))
        number = value.toPython() if isinstance(value, Literal) else None
        if not isinstance(number, int) or isinstance(number, bool):
            number = _LAST
        return (number, index.sort_key(node), str(node))

    def key_of(node) -> str:
        notation = text(node, SKOS.notation)
        return notation or local_name(node)

    def paths(node, predicate) -> Tuple[Path, ...]:
        found = []
        for value in sorted(str(v) for v in g.objects(node, predicate) if isinstance(v, Literal)):
            path = read_path(value)
            if path is None:
                logger.warning('Case declarations: %s states %r, which is no path', node, value)
            elif path not in found:
                found.append(path)
        return tuple(sorted(found, key=lambda path: (len(path), ' '.join(
            ('^' if s.inverse else '') + s.iri for s in path))))

    scheme = first(header, term('caseFacets'))
    if scheme is None:
        return None
    cases = first(scheme, term('facetOf'))
    if cases is None:
        logger.warning('Case declarations: the scheme %s names no class of the cases', scheme)
        return None
    facets, keys = [], set()
    members = {c for c in g.subjects(SKOS.inScheme, scheme)
               if isinstance(c, URIRef) and g.value(c, SKOS.notation) is not None}
    narrower = defaultdict(list)    # a member to the members that state it with skos:broader, in their order
    for node in sorted(members, key=position):
        for above in sorted((set(g.objects(node, SKOS.broader)) & members) - {node}):
            narrower[above].append(node)
    below = {node for nodes in narrower.values() for node in nodes}
    read = set()                    # the narrower members that a facet of the kind concept has read

    def values(node) -> Tuple[Value, ...]:
        found, taken = [], set()
        for value in narrower.get(node, ()):
            read.add(value)
            key = text(value, SKOS.notation)
            listed = paths(value, term('facetPath'))
            targets = frozenset(g.objects(value, term('facetTarget')))
            reason = None
            if not _KEY.fullmatch(key):
                reason = f'its key {key!r} is not a key of a value'
            elif key in taken:
                reason = f'an earlier value of the facet has the key {key!r}'
            elif not listed:
                reason = 'it has no readable path'
            elif any(not isinstance(target, URIRef) for target in targets):
                reason = 'its facet target must be an IRI'
            if reason:
                logger.warning('Case declarations: the value %s is left out, since %s', value, reason)
                continue
            taken.add(key)
            found.append(Value(iri=str(value), key=key, label=text(value) or local_name(value),
                               comment=text(value, RDFS.comment), paths=listed, targets=targets))
        return tuple(found)

    for node in sorted(members - below, key=position):
        key = text(node, SKOS.notation)
        kind = text(node, term('facetValue'))
        concept = kind == 'concept'
        found = () if concept else paths(node, term('facetPath'))
        declared = values(node) if concept else ()
        reason = None
        if not _KEY.fullmatch(key) or key in _RESERVED:
            reason = f'its key {key!r} is not a key of a facet'
        elif key in keys:
            reason = f'an earlier facet has the key {key!r}'
        elif kind not in KINDS:
            reason = f'its kind {kind!r} is not individual, class, literal or concept'
        elif concept and not declared:
            reason = 'it has no readable value'
        elif not concept and not found:
            reason = 'it has no readable path'
        if reason:
            logger.warning('Case declarations: the facet %s is left out, since %s', node, reason)
            continue
        if concept and g.value(node, term('facetPath')) is not None:
            logger.warning('Case declarations: the paths of the facet %s are not read, since the values of a '
                           'facet of the kind concept state the paths', node)
        keys.add(key)
        column = g.value(node, term('facetColumn'))
        column = column.toPython() if isinstance(column, Literal) else None
        finder = g.value(node, term('facetFinder'))
        finder = finder.toPython() if isinstance(finder, Literal) else None
        # A facet of the kind concept has neither a qualifier nor a coverage class
        qualifier = None if concept else first(node, term('facetQualifier'))
        coverage = None if concept else first(node, term('facetCoverage'))
        facets.append(Facet(
            iri=str(node), key=key, label=text(node) or local_name(node), comment=text(node, RDFS.comment),
            paths=found, kind=kind, qualifier=str(qualifier) if qualifier is not None else None,
            coverage=str(coverage) if coverage is not None else None,
            column=column if isinstance(column, int) and not isinstance(column, bool) else None,
            values=declared,
            include_classes=frozenset(cls for cls in g.objects(node, term('facetIncludeClass'))
                                      if cls in index.classes) if kind == 'class' else frozenset(),
            finder=finder if isinstance(finder, int) and not isinstance(finder, bool) else None,
            lead=text(node, term('finderLead'))))
    for node in sorted(below - read, key=position):
        logger.warning('Case declarations: the concept %s is left out, since the concept above it is no facet '
                       'of the kind concept', node)
    if not facets:
        logger.warning('Case declarations: the scheme %s has no readable facet', scheme)
        return None
    return Declarations(ontology=ontology_iri, iri=str(scheme), cases=str(cases),
                        label=text(scheme) or local_name(scheme), comment=text(scheme, RDFS.comment),
                        facets=tuple(facets), parts=_read_parts(index, header, term, text, first, position,
                                                                key_of, paths))


def _read_parts(index, header, term, text, first, position, key_of, paths) -> Tuple[Part, ...]:
    g = index.g
    scheme = first(header, term('caseParts'))
    if scheme is None:
        return ()
    tops = {t for t in set(g.objects(scheme, SKOS.hasTopConcept)) | set(g.subjects(SKOS.topConceptOf, scheme))
            if isinstance(t, URIRef)}
    tops = sorted(tops, key=position)
    below = defaultdict(list)
    for node in sorted((c for c in g.subjects(SKOS.inScheme, scheme)
                        if isinstance(c, URIRef) and c not in tops and g.value(c, SKOS.notation) is not None),
                       key=position):
        part = next((t for t in tops if (node, SKOS.broader, t) in g), None)
        if part is None:
            continue
        found = paths(node, term('partPath'))
        if not found:
            logger.warning('Case declarations: the section %s is left out, since it has no readable path', node)
            continue
        kind = text(node, term('partValue')) or SECTION_KINDS[0]
        if kind not in SECTION_KINDS:
            logger.warning('Case declarations: the section %s is left out, since its kind %r is not individual '
                           'or case', node, kind)
            continue
        below[part].append(Section(iri=str(node), key=key_of(node), label=text(node) or local_name(node),
                                   comment=text(node, RDFS.comment), paths=found, kind=kind))
    parts = []
    for node in tops:
        if not below[node]:
            logger.warning('Case declarations: the part %s is left out, since it has no section', node)
            continue
        parts.append(Part(iri=str(node), key=key_of(node), label=text(node) or local_name(node),
                          comment=text(node, RDFS.comment), sections=tuple(below[node])))
    return tuple(parts)


# --- Paths and values ---

def _step(index, nodes, step: Step) -> set:
    relation, following = URIRef(step.iri), set()
    for node in nodes:
        if isinstance(node, Literal):
            continue
        if step.inverse:
            following.update(index.g.subjects(relation, node))
        else:
            following.update(index.g.objects(node, relation))
    return following


def _ends(index, case, path: Path) -> set:
    """Each pair of a node before the end of a path and an end of the path."""
    anchors = {case}
    for step in path[:-1]:
        anchors = _step(index, anchors, step)
    return {(anchor, end) for anchor in anchors for end in _step(index, {anchor}, path[-1])}


def _concept_match(index, path, ends, targets):
    if ends and (not targets or not ends.isdisjoint(targets)):
        return True
    return bool(targets and path[-1] == Step(str(RDF.type), False)
                and not index.ancestors(ends).isdisjoint(targets))


def _matches_value(index, case, value: Value) -> bool:
    return any(_concept_match(index, path, {end for _, end in _ends(index, case, path)
                                            if not isinstance(end, BNode)}, value.targets)
               for path in value.paths)


def _facet_nodes(index, facet, end, own):
    kind = facet.kind
    if (kind == 'individual' and isinstance(end, URIRef)) or (kind == 'literal' and isinstance(end, Literal)):
        return {end}
    if kind == 'class' and isinstance(end, URIRef):
        types = {end} | set(index.types.get(end, ()))
        values = index.ancestors(types & own) & own
        if facet.include_classes:
            values |= index.ancestors(types & index.classes) & facet.include_classes
        return values
    return set()


def _is_boolean(node) -> bool:
    return isinstance(node, Literal) and node.datatype == XSD.boolean


def _order(index, node) -> Tuple[int, Any, str]:
    """A boolean true first, then false, then every other value by label and IRI."""
    if _is_boolean(node):
        return (0, [node.toPython() is not True], '')
    return (1, index.sort_key(node), str(node))


def _label(index, node) -> str:
    if _is_boolean(node):
        return 'yes' if node.toPython() is True else 'no'
    return index.label(node)


def _literal_key(node: Literal) -> str:
    if _is_boolean(node):
        return 'true' if node.toPython() is True else 'false'
    return str(node)


def term_key(index, node) -> str:
    """The key of an individual: the name of its ontology, a dot and its fragment, else its IRI."""
    if isinstance(node, Literal):
        return _literal_key(node)
    term = index.term(node)
    return f"{term['owner']}.{term['fragment']}" if term['owner'] else str(node)


def _term(index, node) -> Optional[Dict[str, Any]]:
    return _ref(index, node) if isinstance(node, URIRef) else None


class _Values:
    """The values of the cases in one facet."""

    def __init__(self, index, facet: Facet, cases: List[URIRef], own: set):
        self.facet = facet
        found = defaultdict(set)        # case to the value nodes
        stated = defaultdict(set)       # case to (value node, stated node)
        self.ends = set()
        qualifier = URIRef(facet.qualifier) if facet.qualifier else None
        declared = {URIRef(value.iri): value for value in facet.values}
        place = {node: number for number, node in enumerate(declared)}
        for case in cases:
            for node, value in declared.items():
                if _matches_value(index, case, value):
                    found[case].add(node)
            for path in facet.paths:
                for anchor, end in _ends(index, case, path):
                    self.ends.add(end)
                    nodes = _facet_nodes(index, facet, end, own)
                    found[case] |= nodes
                    if qualifier is not None and not isinstance(anchor, Literal):
                        stated[case] |= {(node, value) for node in nodes
                                         for value in index.g.objects(anchor, qualifier)
                                         if not isinstance(value, BNode)}
        everything = set().union(*found.values()) if found else set()

        def order(node):
            """A declared value at its declared position, every other value by label and IRI."""
            return place[node] if node in place else _order(index, node)
        self.key_of = self._keys(index, everything)
        self.node_of = {}
        for node in sorted(everything, key=order):
            self.node_of.setdefault(self.key_of[node], node)
        self.order = sorted(self.node_of, key=lambda k: order(self.node_of[k]))
        self.rank = {key: position for position, key in enumerate(self.order)}
        self.values = {case: frozenset(self.key_of[n] for n in found.get(case, ())) for case in cases}
        self.pair_of = {}
        pairs = defaultdict(set)
        for case in cases:
            for node, value in stated.get(case, ()):
                pair = f'{self.key_of[node]}~{term_key(index, value)}'
                self.pair_of.setdefault(pair, (self.key_of[node], value))
                pairs[case].add(pair)
        self.pairs = {case: frozenset(pairs.get(case, ())) for case in cases}
        self.pairs_below = defaultdict(list)
        for pair in sorted(self.pair_of, key=lambda p: _order(index, self.pair_of[p][1])):
            self.pairs_below[self.pair_of[pair][0]].append(pair)
        self.parent = {}
        if facet.kind == 'class':
            for key, node in self.node_of.items():
                above = sorted((p for p in index.parents.get(node, ()) if p in self.key_of),
                               key=lambda p: _order(index, p))
                self.parent[key] = self.key_of[above[0]] if above else None
        self.qualifier = _label(index, qualifier) if qualifier is not None else ''
        self.labels = {key: declared[node].label if node in declared else _label(index, node)
                       for key, node in self.node_of.items()}
        self.specific = {case: self._specific(index, keys) for case, keys in self.values.items()}

    def _keys(self, index, nodes) -> Dict[Any, str]:
        if self.facet.kind == 'concept':
            stated = {URIRef(value.iri): value.key for value in self.facet.values}
            return {node: stated[node] for node in nodes}
        if self.facet.kind == 'literal':
            return {node: _literal_key(node) for node in nodes}
        if self.facet.kind == 'class':
            wanted = {node: local_name(node) for node in nodes}
        else:
            wanted = {node: term_key(index, node) for node in nodes}
        taken = Counter(wanted.values())
        return {node: key if taken[key] == 1 else str(node) for node, key in wanted.items()}

    def _specific(self, index, keys: FrozenSet[str]) -> List[str]:
        if self.facet.kind == 'class':
            nodes = {self.node_of[k] for k in keys}
            above = set().union(*(index.ancestors(index.parents.get(n, ())) for n in nodes)) if nodes else set()
            keys = {k for k in keys if self.node_of[k] not in above}
        return sorted(keys, key=self.rank.__getitem__)

    def matches(self, case, key: str) -> bool:
        if key == NONE:
            return not self.values[case]
        return key in self.values[case] or key in self.pairs[case]

    def known(self, key: str) -> bool:
        return key == NONE or key in self.node_of or key in self.pair_of

    def pair_label(self, index, pair: str) -> str:
        return f'{self.qualifier}: {_label(index, self.pair_of[pair][1])}'

    def chip(self, index, key: str) -> str:
        """The label of a selected key: a value, a value with its pair, or "none stated"."""
        if key == NONE:
            return 'none stated'
        if key in self.pair_of:
            return f'{self.labels[self.pair_of[key][0]]}, {self.pair_label(index, key)}'
        return self.labels[key]


class _Table:
    """The cases in their order, the values of each facet, and the cases that a case lists in a
    section of the kind case."""

    def __init__(self, index, declared: Declarations):
        cls = URIRef(declared.cases)
        cases = [node for node, types in index.types.items()
                 if isinstance(node, URIRef) and cls in index.ancestors(types)]
        own = _own_classes(index)
        self.facets = {facet.key: _Values(index, facet, cases, own) for facet in declared.facets}
        self.first = first = self.facets[declared.facets[0].key]

        def position(case):
            held = [first.rank[k] for k in first.values[case]]
            return (min(held) if held else len(first.rank), index.sort_key(case), str(case))
        ranked = sorted(cases, key=position)
        rank = {case: number for number, case in enumerate(ranked)}
        # The cases that a case lists in each section of the kind case, and for each listed case the
        # cases that list it, by their rank and then by the order of the sections
        self.listed = {}
        listing = defaultdict(list)
        for number, section in enumerate(declared.listings):
            for case in ranked:
                ends = {end for path in section.paths for _, end in _ends(index, case, path)}
                found = sorted((end for end in ends if end in rank and end != case), key=rank.__getitem__)
                if found:
                    self.listed[(case, section.key)] = found
                for other in found:
                    listing[other].append((rank[case], number, case, section))
        # A case is placed below the first case that lists it, unless that case is below the case
        self.enclosing = {}
        for case in ranked:
            for _, _, other, section in sorted(listing.get(case, ()), key=lambda entry: entry[:2]):
                if case not in self._chain(other):
                    self.enclosing[case] = (other, section)
                    break
        below = defaultdict(list)
        least = dict(rank)      # the least rank of a case and of the cases below it
        for case in ranked:
            if case in self.enclosing:
                below[self.enclosing[case][0]].append(case)
            for other in self._chain(case)[1:]:
                least[other] = min(least[other], rank[case])
        self.cases = []
        pending = sorted((case for case in ranked if case not in self.enclosing), key=least.__getitem__,
                         reverse=True)
        while pending:
            case = pending.pop()
            self.cases.append(case)
            pending.extend(reversed(below[case]))
        self.position = {case: number for number, case in enumerate(self.cases)}
        self.ends = {}

    def _chain(self, case) -> List[URIRef]:
        """A case and the cases that enclose it, the nearest first."""
        chain = [case]
        while chain[-1] in self.enclosing:
            chain.append(self.enclosing[chain[-1]][0])
        return chain

    def within(self, case) -> List[URIRef]:
        """The cases that enclose a case, the outermost first."""
        return self._chain(case)[:0:-1]

    def ends_of(self, index, path: Path) -> Dict[URIRef, set]:
        """For each case, the pairs of a node before the end and an end of a path."""
        if path not in self.ends:
            self.ends[path] = {case: _ends(index, case, path) for case in self.cases}
        return self.ends[path]


def _table(index, declared: Declarations) -> _Table:
    key = ('case table', declared.ontology)
    if key not in index.derived:
        index.derived[key] = _Table(index, declared)
    return index.derived[key]


def _with(selection: Dict[str, str], facet: str, key: str) -> Dict[str, str]:
    """The parameters that add a value to a selection, or remove it where it is the selected one."""
    params = {name: value for name, value in selection.items() if name != facet}
    if selection.get(facet) != key:
        params[facet] = key
    return params


def _value_term(index, values: _Values, key: str) -> Optional[Dict[str, Any]]:
    return _term(index, values.node_of[key])


# --- Case index ---

def index_view(index, declared: Declarations, selection: Dict[str, str], page: int = 1) -> Optional[Dict[str, Any]]:
    """The case index for a selection, or None for an unknown facet or value."""
    table = _table(index, declared)
    for name, key in selection.items():
        if name not in table.facets or not table.facets[name].known(key):
            return None

    def matching(without=None):
        return [case for case in table.cases
                if all(table.facets[name].matches(case, key) for name, key in selection.items() if name != without)]

    chosen = matching()
    facets = [_facet_view(index, table.facets[f.key], matching(f.key), selection) for f in declared.facets]
    chips = [{'facet': f.label, 'key': f.key, 'value': table.facets[f.key].chip(index, selection[f.key]),
              'params': {n: v for n, v in selection.items() if n != f.key}}
             for f in declared.facets if f.key in selection]
    pages = max(1, (len(chosen) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(page, 1), pages)
    columns = _columns(declared)
    shown = chosen[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]
    rows = [{**_row(index, table, case, columns), **_placed(index, table, case, set(shown))} for case in shown]
    return {'label': declared.label, 'comment': declared.comment, 'first': declared.facets[0].label,
            'total': len(table.cases), 'selected': len(chosen), 'page': page, 'pages': pages,
            'facets': facets, 'chips': chips, 'columns': [{'key': f.key, 'label': f.label} for f in columns],
            'rows': rows, 'nested': bool(table.enclosing), 'coverage': _coverage(index, declared, table)}


def _columns(declared: Declarations) -> List[Facet]:
    """The facets with a column in the list of the cases, in the order of the column positions."""
    return sorted((f for f in declared.facets if f.column is not None),
                  key=lambda f: (f.column, declared.facets.index(f)))


def _facet_view(index, values: _Values, pool: List[URIRef], selection: Dict[str, str]) -> Dict[str, Any]:
    facet = values.facet
    counts, pairs = Counter(), Counter()
    for case in pool:
        counts.update(values.values[case])
        pairs.update(values.pairs[case])
    selected = selection.get(facet.key)

    def node(key):
        below = [n for n in (node(k) for k in values.order if values.parent.get(k) == key) if n]
        shown_pairs = [{'key': p, 'label': values.pair_label(index, p), 'count': pairs[p], 'selected': p == selected,
                        'params': _with(selection, facet.key, p)}
                       for p in values.pairs_below.get(key, ()) if pairs[p] or p == selected]
        if not (counts[key] or key == selected or below or shown_pairs):
            return None
        return {'key': key, 'label': values.labels[key], 'count': counts[key], 'selected': key == selected,
                'params': _with(selection, facet.key, key), 'term': _value_term(index, values, key),
                'pairs': shown_pairs, 'children': below}
    roots = [n for n in (node(k) for k in values.order if values.parent.get(k) is None) if n]
    without = sum(1 for case in pool if not values.values[case])
    none = None
    if without or selected == NONE:
        none = {'key': NONE, 'count': without, 'selected': selected == NONE,
                'params': _with(selection, facet.key, NONE)}
    return {'key': facet.key, 'label': facet.label, 'comment': facet.comment, 'kind': facet.kind,
            'selected': selected, 'values': roots, 'none': none}


def _row(index, table: _Table, case: URIRef, columns: List[Facet]) -> Dict[str, Any]:
    cells = []
    for facet in columns:
        values = table.facets[facet.key]
        cells.append({'facet': facet.key, 'values': [
            {'key': k, 'label': values.labels[k], 'term': _value_term(index, values, k)}
            for k in values.specific[case]]})
    return {'case': _ref(index, case), 'key': term_key(index, case),
            'summary': first_sentence(index.text(case, RDFS.comment)), 'cells': cells, 'depth': 0, 'within': None}


def _placed(index, table: _Table, case: URIRef, shown: set) -> Dict[str, Any]:
    """The place of a row among the rows of a page: the number of the cases above it, counted from
    the case that lists it, that follow one another on the page, and the case that lists it with
    the section of the listing."""
    if case not in table.enclosing:
        return {'depth': 0, 'within': None}
    other, section = table.enclosing[case]
    depth = 0
    for above in table.within(case)[::-1]:
        if above not in shown:
            break
        depth += 1
    return {'depth': depth, 'within': {'case': _ref(index, other), 'key': term_key(index, other),
                                       'section': section.label, 'shown': other in shown}}


def _coverage(index, declared: Declarations, table: _Table) -> List[Dict[str, Any]]:
    found = []
    for facet in declared.facets:
        if facet.coverage is None:
            continue
        cls = URIRef(facet.coverage)
        members = set(index.instances.get(cls, ())) | index.subclass_members(cls, index.classes)
        if members:
            found.append({'facet': facet.key, 'facet_label': facet.label, 'class': _ref(index, cls),
                          'total': len(members), 'without': len(members - table.facets[facet.key].ends)})
    return found


# --- Case page ---

def case_view(index, declared: Declarations, iri: str) -> Optional[Dict[str, Any]]:
    """The case page of a case, or None for a term that is no case."""
    table = _table(index, declared)
    case = URIRef(iri)
    if case not in table.position:
        return None
    scheme = scheme_of(index, declared.ontology)
    first = table.facets[declared.facets[0].key]
    trail = None
    if first.values[case]:
        key = min(first.values[case], key=first.rank.__getitem__)
        trail = {'key': key, 'label': first.labels[key], 'params': {first.facet.key: key}}
    facets = []
    for facet in declared.facets:
        values = table.facets[facet.key]
        listed = []
        for key in values.specific[case]:
            listed.append({'key': key, 'label': values.labels[key], 'term': _value_term(index, values, key),
                           'params': {facet.key: key},
                           'pairs': [{'key': p, 'label': values.pair_label(index, p), 'params': {facet.key: p}}
                                     for p in values.pairs_below.get(key, ()) if p in values.pairs[case]]})
        facets.append({'key': facet.key, 'label': facet.label, 'comment': facet.comment, 'values': listed,
                       'none': None if listed else {facet.key: NONE}})
    columns = _columns(declared)
    parts = []
    for part in declared.parts:
        sections = []
        for section in part.sections:
            if section.kind == 'case':
                # The cases that the section lists, under their values of the first facet
                listed = table.listed.get((case, section.key), [])
                if not listed:
                    continue
                # The groups show the first facet, and the section itself the kind of its entries
                shown = [f for f in columns if f.key != first.facet.key and f.kind != 'concept']
                cards, groups = [], _groups(index, table, listed, shown)
            else:
                ends = {end for path in section.paths for _, end in table.ends_of(index, path)[case]
                        if isinstance(end, URIRef)}
                listed = sorted((end for end in ends if end in table.position), key=table.position.__getitem__)
                shown = columns
                cards = [_card(index, scheme, node)
                         for node in sorted(ends - set(listed), key=lambda n: _order(index, n))]
                groups = [{'key': '', 'label': '', 'term': None, 'params': None,
                           'rows': [_row(index, table, other, shown) for other in listed]}] if listed else []
            sections.append({'key': section.key, 'label': section.label, 'comment': section.comment,
                             'kind': section.kind, 'count': len(cards) + len(listed), 'cards': cards,
                             'groups': groups, 'columns': [{'key': f.key, 'label': f.label} for f in shown]})
        if sections:
            parts.append({'key': part.key, 'label': part.label, 'comment': part.comment, 'sections': sections})
    first_relations = {URIRef(path[0].iri) for f in declared.facets for path in f.paths if not path[0].inverse}
    first_relations |= {URIRef(path[0].iri) for part in declared.parts for section in part.sections
                        for path in section.paths if not path[0].inverse}
    other = [row for row in _relations(index, case) if URIRef(row['property']['iri']) not in first_relations]
    subcase_relation = URIRef(declared.ontology.rstrip('/#') + '#hasSubCase')
    parents = sorted(index.g.subjects(subcase_relation, case), key=lambda n: _order(index, n))
    return {'case': _ref(index, case), 'key': term_key(index, case), 'label': index.label(case),
            'parent_cases': [_ref(index, parent) for parent in parents],
            'comment': index.text(case, RDFS.comment), 'classes': _classes(index, case),
            'ontology': index.term(case)['owner'], 'trail': trail,
            'within': [{'case': _ref(index, other), 'key': term_key(index, other)} for other in table.within(case)],
            'facets': facets, 'parts': parts,
            'summary': [{'key': s['key'], 'label': s['label'], 'count': s['count']}
                        for p in parts for s in p['sections'] if s['count']],
            'other': other, 'named_by': _named_by(index, table, case), 'common': _common(index, declared, table, case)}


def _groups(index, table: _Table, listed: List[URIRef], columns: List[Facet]) -> List[Dict[str, Any]]:
    """The cases of a section under each of their most specific values of the first facet, and
    last the cases without a value."""
    first = table.first
    groups = []
    for key in first.order:
        rows = [_row(index, table, other, columns) for other in listed if key in first.specific[other]]
        if rows:
            groups.append({'key': key, 'label': first.labels[key], 'term': _value_term(index, first, key),
                           'params': {first.facet.key: key}, 'rows': rows})
    without = [_row(index, table, other, columns) for other in listed if not first.values[other]]
    if without:
        groups.append({'key': NONE, 'label': 'none stated' if groups else '', 'term': None,
                       'params': {first.facet.key: NONE}, 'rows': without})
    return groups


def _classes(index, node) -> List[Dict[str, Any]]:
    return [_ref(index, cls) for cls in sorted(index.specific_types(node), key=lambda c: _order(index, c))]


def _relations(index, node, leave_out=()) -> List[Dict[str, Any]]:
    """The stated relations of a term with their first values and their numbers."""
    types = sorted(index.specific_types(node), key=lambda c: _order(index, c))
    return [row for group in index.asserted_groups(node, types) for row in group['properties']
            if row['property'].get('iri') not in leave_out]


def _card(index, scheme, node: URIRef) -> Dict[str, Any]:
    parts = occurrent_parts(index, str(node))
    return {'term': _ref(index, node), 'key': term_key(index, node), 'classes': _classes(index, node),
            'category': term_category(index, scheme, str(node)) if scheme is not None else None,
            'comment': index.text(node, RDFS.comment),
            'relations': _relations(index, node, (str(HAS_OCCURRENT_PART),) if parts else ()), 'parts': parts}


def _named_by(index, table: _Table, case: URIRef) -> List[Dict[str, Any]]:
    rows = []
    for other in table.cases:
        if other == case:
            continue
        relations = sorted(set(index.g.predicates(other, case)), key=lambda r: _order(index, r))
        if relations:
            rows.append({'key': term_key(index, other), 'case': _ref(index, other),
                         'relations': [index.label(r) for r in relations]})
    return rows


def _common(index, declared: Declarations, table: _Table, case: URIRef) -> List[Dict[str, Any]]:
    rows = []
    for facet in declared.facets:
        values = table.facets[facet.key]
        for key in values.specific[case]:
            others = [other for other in table.cases if other != case and key in values.values[other]]
            if others:
                rows.append({'facet': facet.key, 'facet_label': facet.label, 'value': key,
                             'value_label': values.labels[key], 'count': len(others),
                             'cases': [_ref(index, other) for other in others[:PREVIEW]],
                             'params': {facet.key: key}})
    return rows


# --- Card "Cases" ---

def _places(declared: Declarations) -> List[Tuple[str, str, str, Path, Optional[Facet], bool]]:
    """The distinct paths of the declarations with the facet or section of their first place, and
    whether the place is a section of the kind case."""
    stated = [('facet', f.key, f.label, path, f, False) for f in declared.facets if f.kind == 'individual'
              for path in f.paths]
    stated += [('section', s.key, s.label, path, None, s.kind == 'case') for part in declared.parts
               for s in part.sections for path in s.paths]
    stated += [('facet', f.key, f.label, path, None, False) for f in declared.facets if f.kind != 'individual'
               for path in f.paths]
    places, seen = [], set()
    for place in stated:
        if place[3] not in seen:
            seen.add(place[3])
            places.append(place)
    return places


def term_cases(index, declared: Declarations, iri: str) -> List[Dict[str, Any]]:
    """The rows of the card "Cases" of a term, an empty list for a term without one."""
    table = _table(index, declared)
    node = URIRef(iri)
    rows = []
    if node in index.classes:
        for facet in declared.facets:
            values = table.facets[facet.key]
            key = values.key_of.get(node) if facet.kind == 'class' else None
            if key is None:
                continue
            count = sum(1 for case in table.cases if key in values.values[case])
            rows.append({'kind': 'facet', 'key': facet.key, 'label': facet.label, 'count': count,
                         'cases': [], 'through': [], 'params': {facet.key: key}})
        return rows
    for facet in declared.facets:
        values = table.facets[facet.key]
        key = values.key_of.get(node) if facet.kind == 'concept' else None
        if key is not None:
            cases = [case for case in table.cases if key in values.values[case]]
            rows.append({'kind': 'facet', 'key': facet.key, 'label': facet.label, 'count': len(cases),
                         'cases': [_ref(index, case) for case in cases[:PREVIEW]], 'through': [],
                         'params': {facet.key: key}})
    places: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for kind, key, label, path, facet, listing in _places(declared):
        if listing and node not in table.position:
            continue    # a section of the kind case lists cases alone
        found = {}
        for case, ends in table.ends_of(index, path).items():
            if listing and case == node:
                continue    # a section of the kind case lists no case on its own page
            anchors = {anchor for anchor, end in ends if end == node}
            if anchors:
                found[case] = anchors
        if not found:
            continue
        place = places.setdefault((kind, key), {'label': label, 'facet': facet, 'cases': set(), 'through': set()})
        place['cases'] |= set(found)
        if len(path) > 1:
            place['through'] |= {a for anchors in found.values() for a in anchors if isinstance(a, URIRef)}
    for (kind, key), place in places.items():
        cases = [case for case in table.cases if case in place['cases']]
        through = sorted(place['through'], key=lambda a: _order(index, a))
        params = None
        if place['facet'] is not None:
            params = {key: table.facets[key].key_of[node]}
        rows.append({'kind': kind, 'key': key, 'label': place['label'], 'count': len(cases),
                     'cases': [_ref(index, case) for case in cases[:PREVIEW]],
                     'through': [_ref(index, a) for a in through[:PREVIEW]], 'params': params})
    return rows


# --- Occurrent parts and the collection page ---

def _ordered_parts(index, node: URIRef) -> List[URIRef]:
    key = ('occurrent parts', node)
    if key not in index.derived:
        parts = {p for p in index.g.objects(node, HAS_OCCURRENT_PART) if isinstance(p, URIRef)}
        # Label order breaks ties, including a cycle with no free part.
        predecessors = {
            part: (parts.intersection(index.g.subjects(PRECEDES, part)) - {part})
            for part in sorted(parts, key=lambda p: _order(index, p))
        }
        listed = []
        while predecessors:
            chosen = next((p for p, earlier in predecessors.items() if not earlier),
                          next(iter(predecessors)))
            listed.append(chosen)
            del predecessors[chosen]
            for earlier in predecessors.values():
                earlier.discard(chosen)
        index.derived[key] = listed
    return index.derived[key]


def occurrent_parts(index, iri: str) -> List[Dict[str, Any]]:
    """The occurrent parts of a process in their order, an empty list for a term without parts."""
    return [{'term': _ref(index, part), 'key': term_key(index, part), 'classes': _classes(index, part),
             'comment': index.text(part, RDFS.comment)} for part in _ordered_parts(index, URIRef(iri))]


def landing_cases(index, declared: Declarations) -> Dict[str, Any]:
    """The values of the first facet with the numbers of their cases, for the collection page."""
    table = _table(index, declared)
    facet = declared.facets[0]
    values = table.facets[facet.key]
    counts = Counter(k for case in table.cases for k in values.values[case])
    return {'key': facet.key, 'label': facet.label, 'total': len(table.cases),
            'none': sum(1 for case in table.cases if not values.values[case]),
            'values': [{'key': k, 'label': values.labels[k], 'count': counts[k], 'params': {facet.key: k}}
                       for k in values.order if counts[k]]}


def task_library_view(index, declared: Declarations) -> Dict[str, Any]:
    """Project the declared unit-case and reviewed-run relations for the task browser."""
    table = _table(index, declared)
    tasks = []
    for case in table.cases:
        sections = []
        for listing in declared.listings:
            children = table.listed.get((case, listing.key), ())
            if children:
                sections.append({'label': listing.label, 'key': listing.key,
                                 'members': [_ref(index, child) for child in children]})
        if sections:
            tasks.append({'term': _ref(index, case), 'sections': sections})
    filters = [_facet_view(index, table.facets[key], table.cases, {})
               for key in ('case-type', 'category', 'check') if key in table.facets]
    namespace = declared.ontology.rstrip('/#') + '#'

    def term(name):
        return URIRef(namespace + name)

    def members(name):
        return [case for case in table.cases if term(name) in index.ancestors(index.types[case])]

    def kind_tree(cls, path):
        children = index.children.get(cls, set()) & _own_classes(index) - path
        return {'term': _ref(index, cls),
                'children': [kind_tree(child, path | {child}) for child in sorted(children, key=index.sort_key)]}

    comparison = []
    for case in members('UnsuccessfulGraspCase'):
        ref = _ref(index, case)
        source = index.headers.get(ref['ontology'], {})
        comparison.append({'case': ref, 'source': source.get('label') or ref['ontology']})
    model = []
    groups = (
        ('Elements of a case', ('hasCaseElement', 'hasSubCase', 'hasComponent', 'CaseComponent', 'ExpectedOutcome')),
        ('Sets and retrieval', ('CaseSet', 'organizesCaseSet', 'hasCaseSubset', 'hasCase', 'caseCategory')),
        ('Templates and references', ('CaseTemplate', 'usesCaseTemplate', 'hasReferenceCase')),
    )
    for title, names in groups:
        terms = [_ref(index, term(name)) for name in names if (term(name), RDFS.label, None) in index.g]
        if terms:
            model.append({'title': title, 'terms': terms})
    root = URIRef(declared.cases)
    return {'tasks': tasks, 'filters': filters, 'comparison': comparison, 'model': model,
            'kinds': kind_tree(root, {root}),
            'specified': [_ref(index, case) for case in members('SpecifiedCase')]}
