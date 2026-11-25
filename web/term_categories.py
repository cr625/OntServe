"""
The categories of the terms of a collection, read from its collection ontology.

A collection ontology imports the modules of a collection and names a SKOS
concept scheme with ``dcterms:subject`` on its header (config/collections.yaml,
``collection_ontology``). A top concept of the scheme is a formulation. A
concept of the scheme with a ``skos:notation`` is a category, and its
``skos:broader`` names its formulation. Three annotation properties in the
namespace of the collection ontology describe a category:

    anchorClass      a class whose asserted subclasses belong to the category
    categoryOrder    the position of a category or a formulation in a list
    categoryColour   the colour of the letter of the category, as #rrggbb

The letter of a category is its notation. A class belongs to the category of
the nearest anchor among its asserted superclasses, and among anchors at the
same distance the category that comes first on a page wins
(``Scheme.category_of`` with web.taxonomy_views.nearest_anchor).

A fourth annotation property, ``moduleOrder``, states the position of a module
in the list of the modules of the collection. Its subject is the IRI of the
module. A parsed graph keeps no order of the import statements, and a stored
copy of the collection ontology can list them in another order than its source.

The reader takes an rdflib graph and the IRI of the collection ontology, and
it touches neither Flask nor the database.
"""

import re
from dataclasses import dataclass
from typing import Callable, Dict, Hashable, Iterable, Optional, Tuple

from rdflib import Graph, Literal, RDF, RDFS, URIRef
from rdflib.namespace import DCTERMS, SKOS

from web.taxonomy_views import nearest_anchor

ANCHOR, ORDER, COLOUR, MODULE_ORDER = 'anchorClass', 'categoryOrder', 'categoryColour', 'moduleOrder'
_HEX = re.compile(r'#[0-9a-fA-F]{6}\Z')
_DARK, _LIGHT = '#212529', '#ffffff'


def _luminance(colour: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def text_colour(colour: str) -> str:
    """Dark or white text, whichever has the higher contrast on ``colour`` (WCAG 2.1)."""
    background = _luminance(colour)
    on_light = (1.05) / (background + 0.05)
    on_dark = (background + 0.05) / (_luminance(_DARK) + 0.05)
    return _LIGHT if on_light >= on_dark else _DARK


def _slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def _local(iri: str) -> str:
    return iri.rsplit('#', 1)[-1].rstrip('/').rsplit('/', 1)[-1]


@dataclass(frozen=True)
class Category:
    iri: str
    key: str                    # the identifier of its section on a page
    label: str
    comment: str
    letter: str
    colour: Optional[str]
    formulation: Optional[str]  # IRI of its formulation
    anchors: Tuple[str, ...]

    @property
    def meta(self) -> Dict[str, Optional[str]]:
        """Name and colours of the letter, in the shape of case_display.component_meta."""
        return {'name': self.label, 'color': self.colour,
                'text_color': text_colour(self.colour) if self.colour else None}


@dataclass(frozen=True)
class Formulation:
    iri: str
    key: str
    label: str
    comment: str
    anchors: Tuple[str, ...]
    categories: Tuple[Category, ...]


@dataclass(frozen=True)
class Scheme:
    ontology: str               # IRI of the collection ontology
    iri: str
    label: str
    comment: str
    formulations: Tuple[Formulation, ...]
    categories: Tuple[Category, ...]    # every category in the order of a page
    concepts: frozenset                 # IRIs of the scheme, its formulations and its categories
    modules: Tuple[str, ...] = ()       # IRIs of the modules with a stated position, in that order

    @property
    def anchors(self) -> Dict[str, Category]:
        """Anchor class to category. A class that two categories name belongs to the first."""
        out: Dict[str, Category] = {}
        for category in self.categories:
            for anchor in category.anchors:
                out.setdefault(anchor, category)
        return out

    def category_of(self, node: Hashable, parents: Callable[[Hashable], Iterable[Hashable]],
                    anchors: Optional[Dict[str, Category]] = None) -> Optional[Category]:
        """The category of a class: that of the nearest anchor among the class
        and its asserted superclasses. ``parents`` gives the asserted parents
        of a node."""
        anchors = self.anchors if anchors is None else anchors
        rank = {category.iri: position for position, category in enumerate(self.categories)}
        found = nearest_anchor(node, parents, lambda n: str(n) in anchors,
                               lambda n: rank[anchors[str(n)].iri])
        return anchors[str(found)] if found is not None else None

    def formulation(self, iri: Optional[str]) -> Optional[Formulation]:
        return next((f for f in self.formulations if f.iri == iri), None)


def read_scheme(graph: Graph, ontology_iri: str) -> Optional[Scheme]:
    """The scheme that the header of ``ontology_iri`` names in ``graph``, or
    None when the ontology names no SKOS concept scheme."""
    header = URIRef(ontology_iri)
    namespace = ontology_iri.rstrip('#/') + '#'
    scheme = next((s for s in sorted(graph.objects(header, DCTERMS.subject))
                   if (s, RDF.type, SKOS.ConceptScheme) in graph), None)
    if scheme is None:
        return None

    def text(node, predicate) -> str:
        value = graph.value(node, predicate)
        return ' '.join(str(value).split()) if value is not None else ''

    def position(node) -> Tuple[int, str]:
        value = graph.value(node, URIRef(namespace + ORDER))
        number = value.toPython() if isinstance(value, Literal) else None
        return (number if isinstance(number, int) else 10 ** 6, text(node, RDFS.label).casefold() or str(node))

    def anchors(node) -> Tuple[str, ...]:
        return tuple(sorted(str(a) for a in graph.objects(node, URIRef(namespace + ANCHOR)) if isinstance(a, URIRef)))

    tops = set(graph.objects(scheme, SKOS.hasTopConcept)) | set(graph.subjects(SKOS.topConceptOf, scheme))
    members = {c for c in graph.subjects(SKOS.inScheme, scheme)
               if isinstance(c, URIRef) and c not in tops and graph.value(c, SKOS.notation) is not None}

    used = set()

    def key_for(node, letter: str) -> str:
        key = _slug(letter)
        if not key or key in used:
            key = _slug(_local(str(node)))
        used.add(key)
        return key

    def category(node) -> Category:
        colour = text(node, URIRef(namespace + COLOUR))
        letter = text(node, SKOS.notation)
        broader = next((b for b in sorted(graph.objects(node, SKOS.broader)) if b in tops), None)
        return Category(iri=str(node), key=key_for(node, letter), label=text(node, RDFS.label) or _local(str(node)),
                        comment=text(node, RDFS.comment), letter=letter,
                        colour=colour.lower() if _HEX.match(colour) else None,
                        formulation=str(broader) if broader is not None else None, anchors=anchors(node))

    ordered = [category(node) for node in sorted(members, key=position)]
    formulations = []
    for top in sorted((t for t in tops if isinstance(t, URIRef)), key=position):
        formulations.append(Formulation(
            iri=str(top), key=_slug(_local(str(top))), label=text(top, RDFS.label) or _local(str(top)),
            comment=text(top, RDFS.comment), anchors=anchors(top),
            categories=tuple(c for c in ordered if c.formulation == str(top))))
    loose = [c for c in ordered if c.formulation is None]
    categories = tuple(c for f in formulations for c in f.categories) + tuple(loose)
    concepts = frozenset([str(scheme)] + [f.iri for f in formulations] + [c.iri for c in categories])
    stated = []
    for module, value in graph.subject_objects(URIRef(namespace + MODULE_ORDER)):
        number = value.toPython() if isinstance(value, Literal) else None
        if isinstance(module, URIRef) and isinstance(number, int) and not isinstance(number, bool):
            stated.append((number, str(module).rstrip('/#')))
    return Scheme(ontology=ontology_iri, iri=str(scheme), label=text(scheme, RDFS.label) or _local(str(scheme)),
                  comment=text(scheme, RDFS.comment), formulations=tuple(formulations),
                  categories=categories, concepts=concepts,
                  modules=tuple(dict.fromkeys(iri for _, iri in sorted(stated))))
