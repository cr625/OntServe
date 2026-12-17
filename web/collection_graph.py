"""
The graph page of a collection that declares categories: the classes of some
of its modules as cards, drawn from the RDF index of the collection
(web/class_hierarchy_display.py) with the template collection_graph.html.

    graph_view    one view: the position of every card, row and line, and
                  what the view leaves out

A view names modules of the collection and letters of the categories that the
collection ontology declares (web/term_categories.py). It has a card for each
class that the modules define in these categories, and a card for each class
of another ontology in these categories that a row names, which is a class of
a module outside the view or of a reference document. The rows of a card are

    parent      an asserted named parent of the class
    axiom       a restriction of the form of a property with some named class,
                which an ontology of the collection states for the class
    relation    an object property that a module of the view defines with the
                class in its domain
    data        a data property of such a module with the class in its domain

and a line joins a row to the card of the class that the row names.

The columns are the categories in the order of a page. Where a view has
categories of two formulations, the categories of the first one stand in
reverse, so that the first category is beside the second formulation.

The bands are the classes of the first category in which the view has a class
of its own, those that have no parent of the view with a card in that
category, a whole before its parts. A class of another category stands in the
band of the first class of that category that one of its restrictions names.
Without such a class it stands in the band of the other ontologies where a
restriction names a class of one, then in the band of another class that a
restriction names, then in the band of its parent, and in a last band
otherwise. A subclass takes the band of a parent of the view in its column
unless that band is the last one, and a class stands indented below a parent
in its column and its band.

A line runs in the gutter beside the column of its card. A line between two
columns that are not neighbours crosses the columns between them in a strip
at the upper or the lower edge of the band of its target. The lines to one
side of one card share a track, and two tracks of one gutter whose extents
meet differ.

The view holds plain data in the units of the drawing, which are CSS pixels,
and the template writes the SVG and builds the links. Nothing here touches
Flask or the database.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from rdflib import BNode, OWL, RDFS, URIRef
from rdflib.namespace import XSD

from web.collection_taxonomy import _categoriser, _definition, first_sentence, landing_view
from web.term_categories import Category, Scheme

OBO = 'http://purl.obolibrary.org/obo/'
DEFINITION_SOURCE = URIRef(OBO + 'IAO_0000119')
# The part relations of BFO 2020 for continuants and for occurrents. A
# subproperty of one of them orders the bands as well.
PART_OF = frozenset(URIRef(OBO + name) for name in ('BFO_0000176', 'BFO_0000177', 'BFO_0000132'))
HAS_PART = frozenset(URIRef(OBO + name) for name in ('BFO_0000178', 'BFO_0000117'))
NO_CATEGORY = 'Outside the categories'
_FOREIGN, _LAST = 'band of the other ontologies', 'last band'
_KIND_ORDER = {'parent': 0, 'axiom': 1, 'relation': 2, 'data': 3}
_LINK = {'parent': 'subclass of', 'axiom': 'some'}

# Geometry of the drawing. The sizes of the texts are those of collection_graph.css.
TITLE_SIZE, ROW_SIZE, TAG_SIZE, HOME_SIZE = 13.0, 11.5, 9.5, 10.5
TITLE_H, ROW_H, PAD_Y = 28, 18, 7
PAD_X, BADGE, MARK = 10, 18, 12
CARD_GAP, INDENT, BAND_PAD = 10, 16, 16
TRACK, STUB, EDGE, LANE, NUDGE = 10, 16, 10, 8, 3
HEAD_H, MIN_W = 46, 150


def advance(text: str, size: float, bold: bool = False) -> float:
    """An upper estimate of the width of a text in a sans-serif face of the given size."""
    units = 0.0
    for char in text:
        if char in "ijl.,:;'|!":
            units += 0.26
        elif char in 'frt()[]- /':
            units += 0.33
        elif char in 'mw':
            units += 0.85
        elif char in 'MW':
            units += 0.92
        elif char == '→':
            units += 1.0
        elif char.isupper():
            units += 0.70
        else:
            units += 0.56
    return units * size * (1.22 if bold else 1.15)


def _tag_width(tag: str) -> float:
    return advance(tag, TAG_SIZE) + 12


def _badge_width(letter: str) -> float:
    return BADGE if len(letter) < 2 else BADGE + 6


@dataclass
class _Row:
    kind: str                       # parent, axiom, relation or data
    prop: str                       # the label of the property, empty for a parent
    name: str                       # the label of the class or the name of the datatype
    home: str = ''                  # the ontology of a class that no module of the view defines
    target: Optional[URIRef] = None
    new: bool = False

    @property
    def link(self) -> str:
        return _LINK.get(self.kind, '→')

    @property
    def text(self) -> str:
        home = f'({self.home})' if self.home else ''
        return ' '.join(part for part in (self.prop, self.link, self.name, home) if part)


@dataclass
class _Card:
    node: URIRef
    key: str                        # the name of the card on the page
    label: str
    category: Category
    module: str                     # the document that defines the class
    term: Dict[str, Any]
    foreign: bool = False           # a class that no module of the view defines
    new: bool = False
    tags: Tuple[str, ...] = ()
    summary: str = ''
    rows: List[_Row] = field(default_factory=list)
    parent: Optional[URIRef] = None  # the parent below whose card the card can stand
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    depth: int = 0

    @property
    def h(self) -> float:
        return TITLE_H + (len(self.rows) * ROW_H + PAD_Y if self.rows else 0)

    def row_y(self, number: int) -> float:
        return self.y + TITLE_H + 2 + number * ROW_H + ROW_H / 2

    @property
    def port_y(self) -> float:
        return self.y + TITLE_H / 2

    @property
    def marks(self) -> List[str]:
        return [*self.tags, *(['new'] if self.new else [])]

    @property
    def natural_width(self) -> float:
        title = PAD_X + advance(self.label, TITLE_SIZE, bold=True) + PAD_X
        title += sum(_tag_width(tag) + 4 for tag in self.marks) + (8 if self.marks else 0)
        title += 14 + advance(self.module, HOME_SIZE) if self.foreign else _badge_width(self.category.letter) + 7
        rows = [PAD_X + MARK + advance(row.text, ROW_SIZE) + (_tag_width('new') + 8 if row.new else 0) + PAD_X
                for row in self.rows]
        return max(title, *rows, MIN_W)


@dataclass
class _Line:
    source: _Card
    row: int
    target: _Card
    new: bool
    out: str = 'L'                  # the side of the card of the row on which the line starts
    into: str = 'L'                 # the side of the card of the class on which the line ends
    first: int = 0                  # the gutter beside the card of the row
    last: int = 0                   # the gutter beside the card of the class
    strip: Optional[Tuple[int, str]] = None  # the band and its edge, for a line across columns
    lane: int = 0
    cross: float = 0.0              # the height at which the line crosses the columns
    trunks: List[Tuple[int, Tuple]] = field(default_factory=list)
    lift: List[float] = field(default_factory=lambda: [0.0, 0.0])
    path: List[Tuple[float, float]] = field(default_factory=list)


def _first_free(lanes: List[List[Tuple[float, float]]], low: float, high: float) -> int:
    """The first lane that no extent between ``low`` and ``high`` occupies, which then holds that extent."""
    number = next((n for n, lane in enumerate(lanes) if all(high < a or low > b for a, b in lane)), len(lanes))
    if number == len(lanes):
        lanes.append([])
    lanes[number].append((low, high))
    return number


def _named(index, node: URIRef, predicate: URIRef) -> List[URIRef]:
    """The named classes or datatypes of the domain or the range of a property. A union gives its members."""
    found = []
    for value in index.g.objects(node, predicate):
        if isinstance(value, URIRef):
            found.append(value)
        else:
            for head in index.g.objects(value, OWL.unionOf):
                found.extend(member for member in index.g.items(head) if isinstance(member, URIRef))
    return sorted(set(found), key=lambda n: (index.label(n), str(n)))


def _restrictions(index, cls: URIRef) -> Tuple[List[Tuple[URIRef, URIRef]], int]:
    """The restrictions of a class of the form of a property with some named
    class, among its superclass expressions and the members of the
    intersections that define it, and the number of its other expressions."""
    found, other, seen = set(), 0, set()
    pending = [e for predicate in (RDFS.subClassOf, OWL.equivalentClass)
               for e in index.g.objects(cls, predicate) if isinstance(e, BNode)]
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        members = index.g.value(node, OWL.intersectionOf)
        if members is not None:
            pending.extend(m for m in index.g.items(members) if isinstance(m, BNode))
            continue
        prop, filler = index.g.value(node, OWL.onProperty), index.g.value(node, OWL.someValuesFrom)
        if isinstance(prop, URIRef) and isinstance(filler, URIRef):
            found.add((prop, filler))
        else:
            other += 1
    return sorted(found, key=lambda pair: (index.label(pair[0]), index.label(pair[1]), pair)), other


def _reaches(index, prop: URIRef, wanted: FrozenSet[URIRef]) -> bool:
    """Whether a property is one of ``wanted`` or a subproperty of one."""
    seen, pending = set(), [prop]
    while pending:
        node = pending.pop()
        if node in wanted:
            return True
        if node not in seen:
            seen.add(node)
            pending.extend(p for p in index.g.objects(node, RDFS.subPropertyOf) if isinstance(p, URIRef))
    return False


def definition_source_tags(index, cls, tags):
    source = ' '.join(str(value) for value in index.g.objects(cls, DEFINITION_SOURCE))
    return tuple(tag for tag in tags if tag in source)


def _cards(index, scheme: Scheme, names: Sequence[str], shown: Sequence[Category],
           earlier: Dict[str, Any], source_tags: Sequence[str]) -> Dict[str, Any]:
    """The cards of a view with their rows, and what the view leaves out."""
    category = _categoriser(index, scheme)
    inside = set().union(*(index.defined(name)[0] for name in names))
    cards: Dict[URIRef, _Card] = {}
    left_out: Dict[str, List[str]] = defaultdict(list)
    undrawn: List[Dict[str, str]] = []
    keys: set = set()

    def order(node: URIRef):
        return (index.label(node), str(node))

    def is_new(node: URIRef, module: str) -> bool:
        return earlier.get(module) is not None and node not in earlier[module]

    def key_of(node: URIRef) -> str:
        base = re.sub(r'[^A-Za-z0-9_]', '', re.split(r'[#/]', str(node))[-1]) or 'card'
        key, number = base, 1
        while key in keys:
            number += 1
            key = f'{base}-{number}'
        keys.add(key)
        return key

    def home(node: URIRef) -> str:
        """The ontology of a class that no module of the view defines."""
        return '' if node in inside else index.term(node)['owner'] or ''

    def foreign_card(node: URIRef) -> None:
        """A card for a class of another ontology that a row names."""
        if node in cards or not home(node) or category(node) not in shown:
            return
        cards[node] = _Card(node=node, key=key_of(node), label=index.label(node), category=category(node),
                            module=home(node), term=index.term(node), foreign=True,
                            summary=first_sentence(_definition(index, node)))

    for name in names:
        for cls in sorted(index.defined(name)[0], key=order):
            found = category(cls)
            if found not in shown:
                left_out[found.label if found else NO_CATEGORY].append(index.label(cls))
            elif cls not in cards:
                cards[cls] = _Card(node=cls, key=key_of(cls), label=index.label(cls), category=found, module=name,
                                   term=index.term(cls), new=is_new(cls, name),
                                   tags=definition_source_tags(index, cls, source_tags),
                                   summary=first_sentence(_definition(index, cls)))

    restrictions: Dict[URIRef, List[Tuple[URIRef, URIRef]]] = {}
    other_axioms = 0
    for node, card in list(cards.items()):
        restrictions[node], other = _restrictions(index, node)
        other_axioms += other
        for prop, filler in restrictions[node]:
            foreign_card(filler)
            card.rows.append(_Row('axiom', index.label(prop), index.label(filler), home(filler), filler))

    for name in names:
        kinds = index.doc_properties.get(name, {})
        for prop in sorted(index.defined(name)[1], key=order):
            if kinds.get(prop) not in ('object', 'data'):
                continue
            domains, ranges = _named(index, prop, RDFS.domain), _named(index, prop, RDFS.range)
            for domain in domains:
                foreign_card(domain)
            drawn = [domain for domain in domains if domain in cards]
            if not drawn or not ranges:
                undrawn.append({'label': index.label(prop),
                                'domain': ', '.join(index.label(d) for d in domains) or 'no named class',
                                'range': ', '.join(index.label(r) for r in ranges) or 'no named class',
                                'module': name})
                continue
            for domain in drawn:
                for target in ranges:
                    if kinds[prop] == 'object':
                        foreign_card(target)
                        row = _Row('relation', index.label(prop), index.label(target), home(target), target)
                    else:
                        datatype = str(target)
                        row = _Row('data', index.label(prop),
                                   'xsd:' + datatype[len(str(XSD)):] if datatype.startswith(str(XSD))
                                   else index.label(target))
                    row.new = is_new(prop, name)
                    cards[domain].rows.append(row)

    for node, card in cards.items():
        if not card.foreign:
            parents = sorted(index.parents.get(node, set()) - {OWL.Thing}, key=order)
            card.rows.extend(_Row('parent', '', index.label(p), home(p), p) for p in parents)
            beside = [p for p in parents if p in cards]
            if beside:
                # A parent in the column of the class comes first, and among such parents one of the view
                card.parent = min(beside, key=lambda p: (cards[p].category != card.category, cards[p].foreign,
                                                         order(p)))
        card.rows.sort(key=lambda row: (_KIND_ORDER[row.kind], row.prop, row.name))
    return {'cards': cards, 'restrictions': restrictions, 'other_axioms': other_axioms, 'undrawn': undrawn,
            'left_out': {label: sorted(labels) for label, labels in left_out.items()}}


def _place(index, scheme: Scheme, cards: Dict[URIRef, _Card],
           restrictions: Dict[URIRef, List[Tuple[URIRef, URIRef]]]) -> Dict[str, Any]:
    """Give each card a column, a band and a position, and route each line."""
    rank = {category.iri: position for position, category in enumerate(scheme.categories)}
    drawn = sorted({card.category for card in cards.values()}, key=lambda c: rank[c.iri])
    formulations = list(dict.fromkeys(category.formulation for category in drawn))
    columns = drawn
    if len(formulations) > 1:
        columns = ([c for c in reversed(drawn) if c.formulation == formulations[0]]
                   + [c for c in drawn if c.formulation != formulations[0]])
    # The first category in which the view has a class of its own gives the bands
    own = {card.category for card in cards.values() if not card.foreign}
    lead = next((category for category in drawn if category in own), drawn[0])

    def by_label(node: URIRef):
        return (cards[node].label, str(node))

    # The parent below whose card a card can stand, which is a parent in its column. A cycle of
    # such parents opens at its first member by label.
    up: Dict[URIRef, Optional[URIRef]] = {
        node: card.parent if card.parent is not None and cards[card.parent].category == card.category else None
        for node, card in cards.items()}
    for node in sorted(cards, key=by_label):
        path = [node]
        while up[path[-1]] is not None and up[path[-1]] not in path:
            path.append(up[path[-1]])
        if up[path[-1]] is not None:
            up[min(path[path.index(up[path[-1]]):], key=by_label)] = None

    def family(node: URIRef) -> Optional[URIRef]:
        """The parent of the view whose band a class takes."""
        parent = up[node]
        return parent if parent is not None and not cards[parent].foreign else None

    # The bands of the first category, a whole before its parts
    heads = [n for n, card in cards.items() if card.category == lead and not card.foreign and family(n) is None]
    wholes: Dict[URIRef, List[URIRef]] = defaultdict(list)
    for node in heads:
        for prop, filler in restrictions.get(node, ()):
            if filler in heads and filler != node:
                if _reaches(index, prop, PART_OF):
                    wholes[node].append(filler)
                elif _reaches(index, prop, HAS_PART):
                    wholes[filler].append(node)
    whole = {part: min(found, key=by_label) for part, found in wholes.items()}
    sequence: List[URIRef] = []

    def visit(node: URIRef) -> None:
        if node not in sequence:
            sequence.append(node)
            for part in sorted((p for p, w in whole.items() if w == node), key=by_label):
                visit(part)

    for node in sorted((n for n in heads if n not in whole), key=by_label):
        visit(node)
    for node in sorted(heads, key=by_label):    # a class in a cycle of parts
        visit(node)

    def band_of(node: URIRef, seen: FrozenSet[URIRef] = frozenset()):
        card = cards[node]
        if card.foreign:
            return _FOREIGN
        seen = seen | {node}
        parent = family(node)
        if parent is not None and parent not in seen:
            found = band_of(parent, seen)
            if found != _LAST:
                return found
        if card.category == lead:
            return node
        fillers = [f for _, f in restrictions.get(node, ()) if f in cards and f not in seen]
        for filler in fillers:
            if cards[filler].category == lead and not cards[filler].foreign:
                return band_of(filler, seen)
        if any(cards[filler].foreign for filler in fillers):
            return _FOREIGN
        for filler in fillers:
            found = band_of(filler, seen)
            if found != _LAST:
                return found
        if parent is None and card.parent is not None and card.parent not in seen:
            return band_of(card.parent, seen)       # a parent in another column or of another ontology
        return _LAST

    band = {node: band_of(node) for node in cards}
    used = set(band.values())
    rows = [row for row in (*sequence, _FOREIGN, _LAST) if row in used]
    band_number = {row: number for number, row in enumerate(rows)}

    def stacked(card: _Card) -> bool:
        """Whether a card stands below the card of its parent in the same cell."""
        parent = up[card.node]
        return parent is not None and band[parent] == band[card.node]

    cells: Dict[Tuple[str, Any], List[_Card]] = {}
    for category in columns:
        for row in rows:
            members = [card for card in cards.values() if card.category == category and band[card.node] == row]
            ordered: List[_Card] = []

            def add(card: _Card, depth: int, members=members, ordered=ordered) -> None:
                card.depth = depth
                ordered.append(card)
                for child in sorted((m for m in members if up[m.node] == card.node), key=lambda m: m.label):
                    add(child, depth + 1)

            for card in sorted((m for m in members if not stacked(m)), key=lambda m: (not m.foreign, m.label)):
                add(card, 0)
            cells[(category.iri, row)] = ordered
    width = {category.iri: max(card.natural_width + card.depth * INDENT
                               for card in cards.values() if card.category == category) for category in columns}

    # A line from each row to the card of the class that the row names
    column = {category.iri: number for number, category in enumerate(columns)}
    lines: List[_Line] = []
    for card in cards.values():
        for number, row in enumerate(card.rows):
            below = row.kind == 'parent' and row.target == up[card.node] and stacked(card)
            if row.target in cards and row.target != card.node and not below:
                lines.append(_Line(card, number, cards[row.target], row.new or card.new))
    for line in lines:
        a, b = column[line.source.category.iri], column[line.target.category.iri]
        if a == b:
            # Within a column the line runs on the outer side of the column
            line.out = line.into = 'L' if a < len(columns) / 2 else 'R'
            line.first = line.last = a if line.out == 'L' else a + 1
        else:
            line.out, line.into = ('R', 'L') if a < b else ('L', 'R')
            line.first, line.last = (a + 1, b) if a < b else (a, b + 1)
            if line.first != line.last:
                above = band_number[band[line.source.node]] <= band_number[band[line.target.node]]
                line.strip = (band_number[band[line.target.node]], 'upper' if above else 'lower')

    # The lines across columns to one side of one card share a lane of their strip
    runs: Dict[Tuple, List[_Line]] = defaultdict(list)
    for line in lines:
        if line.strip is not None:
            runs[(*line.strip, line.target.key, line.into)].append(line)
    reach = {}
    for key, members in runs.items():
        crossed = [member.first for member in members] + [members[0].last]
        reach[key] = (min(crossed), max(crossed))
    strips: Dict[Tuple[int, str], List[List[Tuple[float, float]]]] = defaultdict(list)
    for key in sorted(runs, key=lambda k: (reach[k][1] - reach[k][0], reach[k][0], k)):
        number = _first_free(strips[key[:2]], *reach[key])
        for member in runs[key]:
            member.lane = number

    # The heights, which no width changes
    y = float(HEAD_H)
    bands: List[Tuple[float, float]] = []
    for number, row in enumerate(rows):
        upper, lower = len(strips.get((number, 'upper'), ())) * LANE, len(strips.get((number, 'lower'), ())) * LANE
        tallest = 0.0
        for category in columns:
            cy = y + upper + BAND_PAD
            for card in cells[(category.iri, row)]:
                card.y = cy
                cy += card.h + CARD_GAP
            tallest = max(tallest, cy - CARD_GAP - y - upper - BAND_PAD)
        bands.append((y, upper + tallest + 2 * BAND_PAD + lower))
        y += bands[-1][1]
    height = y
    for line in lines:
        if line.strip is not None:
            top, tall = bands[line.strip[0]]
            inward = (len(strips[line.strip]) - line.lane - 0.5) * LANE    # lane 0 is next to the cards
            line.cross = top + inward if line.strip[1] == 'upper' else top + tall - inward

    # The upright stretches. Two of one gutter whose extents meet have different tracks, and a
    # shorter one has a track nearer to the column on the left of the gutter.
    extents: Dict[Tuple[int, Tuple], List[Tuple[float, float]]] = defaultdict(list)
    for line in lines:
        y1, y2 = line.source.row_y(line.row), line.target.port_y
        to = ('to', line.target.key, line.into)
        if line.strip is None:
            stretches = [(line.first, to, y1, y2)]
        else:
            stretches = [(line.first, ('across', *line.strip, line.target.key, line.into), y1, line.cross),
                         (line.last, to, line.cross, y2)]
        line.trunks = [(gutter, key) for gutter, key, _, _ in stretches]
        for gutter, key, a, b in stretches:
            extents[(gutter, key)].append((min(a, b), max(a, b)))
    spans = {key: (min(a for a, _ in parts) - 5, max(b for _, b in parts) + 5) for key, parts in extents.items()}
    tracks: Dict[Tuple[int, Tuple], int] = {}
    lanes: Dict[int, List[List[Tuple[float, float]]]] = defaultdict(list)
    for key in sorted(extents, key=lambda k: (spans[k][1] - spans[k][0], spans[k][0], repr(k))):
        tracks[key] = _first_free(lanes[key[0]], *spans[key])

    gutters = [2 * STUB + TRACK * (len(lanes[g]) - 1) if lanes.get(g)
               else (EDGE if g in (0, len(columns)) else 2 * STUB) for g in range(len(columns) + 1)]
    left: Dict[str, float] = {}
    x = 0.0
    for number, category in enumerate(columns):
        x += gutters[number]
        left[category.iri] = x
        x += width[category.iri]
    total = x + gutters[-1]
    for card in cards.values():
        card.x = left[card.category.iri] + card.depth * INDENT
        card.w = width[card.category.iri] - card.depth * INDENT

    def track_x(gutter: int, track: int) -> float:
        """Track 0 of the gutter on the left of the first column is next to that column."""
        if gutter == 0:
            return left[columns[0].iri] - STUB - TRACK * track
        before = columns[gutter - 1].iri
        return left[before] + width[before] + STUB + TRACK * track

    # Two level ends on the two sides of one gutter would lie on each other where the track
    # of the end on the left is farther right. Both ends then move apart by a few units.
    level: Dict[Tuple[int, float], Dict[str, List[Tuple[_Line, int, float]]]] = defaultdict(lambda: defaultdict(list))
    for line in lines:
        ends = ((0, line.first, line.out, line.source.row_y(line.row)), (1, line.last, line.into, line.target.port_y))
        for end, gutter, side, at in ends:
            # A line that leaves or enters a card on its right side is on the left of the gutter
            where = 'left' if side == 'R' else 'right'
            trunk = line.trunks[-1] if end else line.trunks[0]
            level[(gutter, at)][where].append((line, end, track_x(gutter, tracks[trunk])))
    for sides in level.values():
        if any(a[2] > b[2] for a in sides['left'] for b in sides['right']):
            for where, shift in (('left', NUDGE), ('right', -NUDGE)):
                for line, end, _ in sides[where]:
                    line.lift[end] = shift

    for line in lines:
        y1, y2 = line.source.row_y(line.row) + line.lift[0], line.target.port_y + line.lift[1]
        x1 = line.source.x if line.out == 'L' else line.source.x + line.source.w
        x2 = line.target.x if line.into == 'L' else line.target.x + line.target.w
        xs = [track_x(gutter, tracks[(gutter, key)]) for gutter, key in line.trunks]
        if line.strip is None:
            line.path = [(x1, y1), (xs[0], y1), (xs[0], y2), (x2, y2)]
        else:
            line.path = [(x1, y1), (xs[0], y1), (xs[0], line.cross), (xs[1], line.cross), (xs[1], y2), (x2, y2)]
    return {'columns': columns, 'lead': lead, 'left': left, 'bands': bands, 'lines': lines,
            'size': (total, height), 'foreign_band': _FOREIGN in used, 'last_band': _LAST in used}


def _number(value: float) -> float:
    return round(value, 1)


def _card_data(card: _Card) -> Dict[str, Any]:
    """One card in the shape that the template draws, with the position of each of its parts."""
    letter = card.category.letter
    badge = _badge_width(letter)
    left, right = card.x + PAD_X, card.x + card.w - PAD_X
    tags, at = [], right
    for tag in reversed(card.marks):
        wide = _tag_width(tag)
        tags.append({'text': tag, 'x': _number(at - wide), 'mid': _number(at - wide / 2), 'w': _number(wide),
                     'new': tag == 'new'})
        at -= wide + 4
    wide = _tag_width('new')
    rows = [{'kind': row.kind, 'prop': row.prop, 'link': row.link, 'name': row.name, 'home': row.home,
             'new': row.new, 'y': _number(card.row_y(number)), 'text_y': _number(card.row_y(number) + 4),
             'tag_y': _number(card.row_y(number) - 7), 'tag_text_y': _number(card.row_y(number) + 3.3)}
            for number, row in enumerate(card.rows)]
    return {
        'key': card.key, 'label': card.label, 'iri': card.term['iri'], 'ontology': card.term['owner'],
        'fragment': card.term['fragment'], 'external': card.term['external'], 'summary': card.summary,
        'foreign': card.foreign, 'home': card.module if card.foreign else '', 'new': card.new,
        'letter': letter, 'meta': card.category.meta,
        'x': _number(card.x), 'y': _number(card.y), 'w': _number(card.w), 'h': _number(card.h),
        'right': _number(card.x + card.w), 'rule_y': _number(card.y + TITLE_H),
        'badge_x': _number(left), 'badge_w': badge, 'mark_y': _number(card.y + 7),
        'letter_x': _number(left + badge / 2), 'letter_y': _number(card.y + 17.6),
        'title_x': _number(left + (0 if card.foreign else badge + 7)), 'title_y': _number(card.y + 18.4),
        'home_x': _number(right), 'home_y': _number(card.y + 18), 'tag_text_y': _number(card.y + 17.3),
        'tags': tags, 'rows': rows, 'dot_x': _number(left + 3.5), 'row_x': _number(left + MARK),
        'new_x': _number(right - wide), 'new_mid': _number(right - wide / 2), 'new_w': _number(wide),
    }


def graph_view(index, scheme: Scheme, modules: Iterable[str], letters: Iterable[str] = (),
               earlier: Optional[Dict[str, Any]] = None, source_tags: Sequence[str] = ()) -> Optional[Dict[str, Any]]:
    """The view of the named modules in the categories with the given letters,
    or in every category when no letter is given. None when the collection
    has none of the modules or none of the categories.

    ``earlier`` maps the name of a module to the terms that the version
    before its current one declares. A term of such a module outside that set
    is marked as new. ``source_tags`` holds the words that the page shows on a
    card where the definition source of the class contains them."""
    landing = landing_view(index, scheme)
    known = {entry['name']: entry for entry in landing['modules'] + landing['others']}
    wanted = set(modules)
    names = [name for name in known if name in wanted]
    wanted = set(letters)
    shown = [category for category in scheme.categories if not wanted or category.letter in wanted]
    if not names or not shown:
        return None
    built = _cards(index, scheme, names, shown, earlier or {}, source_tags)
    cards = built['cards']
    view: Dict[str, Any] = {
        'modules': [known[name] for name in names],
        'categories': [{'letter': c.letter, 'label': c.label, 'meta': c.meta} for c in shown],
        'undrawn': built['undrawn'], 'other_axioms': built['other_axioms'],
        'left_out': [{'label': label, 'classes': labels} for label, labels in sorted(built['left_out'].items())],
        'tags': [tag for tag in source_tags if any(tag in card.tags for card in cards.values())],
        'new': sum(card.new for card in cards.values()) + sum(row.new for card in cards.values() for row in card.rows),
        'width': 0, 'height': 0, 'lead': '', 'columns': [], 'bands': [], 'cards': [], 'lines': [],
        'foreign_band': False, 'last_band': False,
    }
    if not cards:
        return view
    layout = _place(index, scheme, cards, built['restrictions'])
    formulation = {f.iri: f.label for f in scheme.formulations}
    view.update({
        'width': round(layout['size'][0]), 'height': round(layout['size'][1]), 'lead': layout['lead'].label,
        'columns': [{'x': _number(layout['left'][c.iri]), 'label': c.label, 'letter': c.letter,
                     'formulation': formulation.get(c.formulation, '')} for c in layout['columns']],
        'bands': [_number(top) for top, _ in layout['bands'][1:]],
        'foreign_band': layout['foreign_band'], 'last_band': layout['last_band'],
        'cards': [_card_data(card) for card in cards.values()],
        # A line of a new term comes first, so that a track it shares with other lines keeps their colour
        'lines': [{'source': line.source.key, 'target': line.target.key, 'new': line.new,
                   'path': [(_number(px), _number(py)) for px, py in line.path],
                   'points': ' '.join(f'{_number(px)},{_number(py)}' for px, py in line.path)}
                  for line in sorted(layout['lines'], key=lambda item: not item.new)],
    })
    return view
