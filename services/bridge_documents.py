"""
Bridges: documents that relate terms of one ontology to terms of others.

A bridge names its source and its targets on its ontology header, with the
annotation properties bridgesSource and bridgesTarget of the OntServe bridge
vocabulary. It states that a class of its source is a subclass of a class of
a target, or that a relation of its source is a subproperty of a relation of
a target. With consideredTarget it records a relation that was considered and
is not stated. An axiom annotation gives the rationale of a statement
(rdfs:comment) and its sources (dcterms:source). A bridge declares the terms
that it relates and defines none of them.

``read`` gives the statements of a bridge. The RDF index of a collection
(web/class_hierarchy_display.py) keeps a bridge of the collection apart from
the merged graph, so that a class keeps the parents that its module states,
and the pages name what the bridge states of a term beside those parents
(web/collection_taxonomy.py). The extraction of entity rows stores no row for
a bridge (web/entity_extraction.py). Nothing here touches Flask or the
database.
"""

from dataclasses import dataclass
from typing import Optional, Tuple

from rdflib import Graph, Literal, OWL, RDF, RDFS, URIRef
from rdflib.namespace import DCTERMS

VOCABULARY = 'https://ontserve.ontorealm.net/ontology/bridge-vocabulary#'
BRIDGES_SOURCE = URIRef(VOCABULARY + 'bridgesSource')
BRIDGES_TARGET = URIRef(VOCABULARY + 'bridgesTarget')
CONSIDERED_TARGET = URIRef(VOCABULARY + 'consideredTarget')

CONSIDERED = 'considered'
# The predicates of a statement with the words of a page for each
RELATIONS = ((RDFS.subClassOf, 'subclass of'), (RDFS.subPropertyOf, 'subproperty of'),
             (OWL.equivalentClass, 'equivalent to'), (OWL.equivalentProperty, 'equivalent to'),
             (CONSIDERED_TARGET, CONSIDERED))


@dataclass(frozen=True)
class Statement:
    """One relation from a term of the source to a term of a target.
    ``relation`` is ``CONSIDERED`` for a relation that the bridge records and
    does not state. ``name`` is the target as the bridge abbreviates it, such
    as soma:Joint."""
    subject: URIRef
    relation: str
    target: URIRef
    name: str
    rationale: str = ''
    sources: Tuple[str, ...] = ()

    @property
    def stated(self) -> bool:
        return self.relation != CONSIDERED


@dataclass(frozen=True)
class Bridge:
    iri: str
    label: str
    comment: str
    version: str
    sources: Tuple[str, ...]        # the IRIs of the ontologies whose terms the bridge places
    targets: Tuple[str, ...]        # the IRIs of the ontologies under whose terms it places them
    statements: Tuple[Statement, ...]

    def of(self, node: URIRef) -> Tuple[Statement, ...]:
        """The statements whose subject is ``node``."""
        return tuple(s for s in self.statements if s.subject == node)

    @property
    def stated(self) -> Tuple[Statement, ...]:
        return tuple(s for s in self.statements if s.stated)

    @property
    def considered(self) -> Tuple[Statement, ...]:
        return tuple(s for s in self.statements if not s.stated)


def header_of(graph: Graph) -> Optional[URIRef]:
    """The ontology node of a bridge: the one that names a source. None for a
    document that is no bridge."""
    headers = sorted(h for h in graph.subjects(RDF.type, OWL.Ontology)
                     if isinstance(h, URIRef) and (h, BRIDGES_SOURCE, None) in graph)
    return headers[0] if headers else None


def is_bridge(graph: Graph) -> bool:
    return header_of(graph) is not None


def _text(graph: Graph, node, predicate) -> str:
    """One literal value with its white space collapsed, the English one first."""
    values = sorted((v for v in graph.objects(node, predicate) if isinstance(v, Literal)),
                    key=lambda v: (v.language not in ('en', None), str(v)))
    return ' '.join(str(values[0]).split()) if values else ''


def _short(graph: Graph, node: URIRef) -> str:
    """A term as the prefixes of the document abbreviate it, else its local name."""
    try:
        prefix, _, local = graph.namespace_manager.compute_qname(str(node), generate=False)
    except (KeyError, ValueError):
        return str(node).rsplit('#', 1)[-1].rstrip('/').rsplit('/', 1)[-1]
    return f'{prefix}:{local}' if prefix else local


def read(graph: Graph) -> Optional[Bridge]:
    """The bridge that a document is, or None. A statement has an IRI as its
    subject and as its target. Its rationale and its sources are those of the
    axiom annotation that names the three parts of the statement."""
    header = header_of(graph)
    if header is None:
        return None
    notes = {}
    for axiom in graph.subjects(RDF.type, OWL.Axiom):
        key = (graph.value(axiom, OWL.annotatedSource), graph.value(axiom, OWL.annotatedProperty),
               graph.value(axiom, OWL.annotatedTarget))
        notes.setdefault(key, (_text(graph, axiom, RDFS.comment),
                               tuple(sorted(str(s) for s in graph.objects(axiom, DCTERMS.source)
                                            if isinstance(s, URIRef)))))
    statements = []
    for predicate, relation in RELATIONS:
        for subject, target in graph.subject_objects(predicate):
            if isinstance(subject, URIRef) and isinstance(target, URIRef) and subject != target:
                rationale, sources = notes.get((subject, predicate, target), ('', ()))
                statements.append(Statement(subject, relation, target, _short(graph, target), rationale, sources))
    statements.sort(key=lambda s: (str(s.subject), not s.stated, s.relation, str(s.target)))

    def iris(predicate):
        return tuple(sorted(str(value) for value in graph.objects(header, predicate) if isinstance(value, URIRef)))
    return Bridge(iri=str(header), label=_text(graph, header, RDFS.label), comment=_text(graph, header, RDFS.comment),
                  version=_text(graph, header, OWL.versionInfo), sources=iris(BRIDGES_SOURCE),
                  targets=iris(BRIDGES_TARGET), statements=tuple(statements))
