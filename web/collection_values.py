"""
The table of the values of an entity of a collection whose collection ontology
declares a value table, read from the RDF index of the collection
(web/class_hierarchy_display.py).

    value_table    the value table that the collection ontology declares, or
                   None
    values_view    the table of one entity, or None where no group has a row
    value_count    the number of the rows of the table of one entity

Declarations. The terms of the declarations are read in the namespace of the
collection ontology, as the facets of the cases are (web/collection_cases.py).
The header names the scheme of the table with valueTable, and of several the
first in the order of the IRIs counts. The scheme names with valueClass the
class of the rows, and it can name with valueSource the relation from a row
to the source of its value.

A group is a top concept of the scheme. It has its key from skos:notation,
else from the fragment of its IRI, its label, its comment and its paths from
rowPath, each in the form of a path of a facet. A column is a concept that
names the scheme with skos:inScheme and is no group. It has its key, its
label and its comment in the same way and its paths from columnPath, one text
with a vertical bar between two paths. A column can state with rowOrder its
position in the order of the rows, an integer, of which the smallest counts
where it states several. The groups are in the order of categoryOrder, then
of their labels, then of their IRIs, and so are the columns.

A group or a column with a key that is no key, with the key of an earlier
group or column or without a readable path is left out. A column that states
two texts of paths, or a text in which one path is not readable, is left out
as well. A scheme that names no class of the rows, or that has no readable
group or no readable column, is left out. Each is logged as a warning that
names the term and the reason. The declarations are None where the header
names no scheme of the table.

Rows. A row of an entity is an IRI at the end of a path of a group from the
entity that is an individual of the class of the rows, or of a class below
that class by the asserted subclass axioms. A row belongs to the first group
in the order of the declarations that gives it. The term before the end of
the path states the row. The rows of a group are listed by that term, the
entity itself first and the other terms in the order of their labels, and a
row that two terms of its group state is listed below each.

Cells. A cell has the ends of each path of its column from the row, in the
order of the paths. An end is a literal with its text or a term with its
label, and the ends of one path are in the natural order of their texts. The
text of a cell has a space between two ends.

Order. The rows below a term are in the natural order of the texts of their
cells in the columns with a position, in the order of the positions. Rows
with the same texts there are in the natural order of the texts of their
other cells in the order of the columns, and then of their IRIs. A run of
digits counts as a number in the natural order.

Sources. The sources of the rows below a term are the IRIs that these rows
state with the source relation, in the order of their labels. A group has
these sources as its own where the rows below each of its terms have the
same sources, and no sources of its own otherwise.

A view holds plain data, as the views of web/collection_cases.py. A term for
a link has the shape of ``_ref`` of web/collection_taxonomy.py. Nothing here
touches Flask or the database. The declarations are computed once per index
and kept in ``index.derived``.
"""

import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from rdflib import Literal, RDFS, URIRef
from rdflib.namespace import SKOS

from web.class_hierarchy_display import local_name
from web.collection_cases import Path, _KEY, _LAST, _ends, read_path
from web.collection_taxonomy import _ref

logger = logging.getLogger(__name__)

_DIGITS = re.compile(r'(\d+)')


@dataclass(frozen=True)
class Group:
    iri: str
    key: str
    label: str
    comment: str
    paths: Tuple[Path, ...]


@dataclass(frozen=True)
class Column:
    iri: str
    key: str
    label: str
    comment: str
    paths: Tuple[Path, ...]     # in the order of the declaration
    order: Optional[int] = None  # the position of the column in the order of the rows


@dataclass(frozen=True)
class ValueTable:
    ontology: str           # IRI of the collection ontology
    iri: str                # IRI of the scheme of the table
    key: str                # the fragment of the scheme, the name of the table in an address
    label: str
    comment: str
    row_class: str          # IRI of the class of the rows
    source: Optional[str]   # IRI of the relation from a row to its source
    order: Tuple[int, ...]  # the numbers of the columns in the order in which their cells order the rows
    groups: Tuple[Group, ...]
    columns: Tuple[Column, ...]


# --- Declarations ---

def value_table(index, ontology_iri: Optional[str]) -> Optional[ValueTable]:
    """The value table that a collection ontology declares, read once per index."""
    if index is None or not ontology_iri:
        return None
    key = ('value table', ontology_iri)
    if key not in index.derived:
        index.derived[key] = _read(index, ontology_iri)
    return index.derived[key]


def _column_paths(index, node, predicate) -> Optional[Tuple[Path, ...]]:
    """The paths of a column in the order of its one statement, or None where the column states
    no text, two texts or a text with a part that is no path."""
    stated = sorted(str(v) for v in index.g.objects(node, predicate) if isinstance(v, Literal))
    if len(stated) != 1:
        return None
    paths = tuple(read_path(part) for part in stated[0].split('|'))
    return paths if all(path is not None for path in paths) else None


def _read(index, ontology_iri: str) -> Optional[ValueTable]:
    g = index.g
    namespace = ontology_iri.rstrip('#/') + '#'

    def term(name: str) -> URIRef:
        return URIRef(namespace + name)

    def first(node, name: str) -> Optional[URIRef]:
        return next(iter(sorted(v for v in g.objects(node, term(name)) if isinstance(v, URIRef))), None)

    def whole(values) -> List[int]:
        """The integers among the values of a statement."""
        numbers = (value.toPython() for value in values if isinstance(value, Literal))
        return [number for number in numbers if isinstance(number, int) and not isinstance(number, bool)]

    def position(node) -> Tuple[int, Any, str]:
        return (min(whole(g.objects(node, term('categoryOrder'))), default=_LAST), index.sort_key(node), str(node))

    scheme = first(URIRef(ontology_iri), 'valueTable')
    if scheme is None:
        return None
    row_class = first(scheme, 'valueClass')
    if row_class is None:
        logger.warning('Value table: the scheme %s is left out, since it names no class of the rows', scheme)
        return None
    tops = {t for t in set(g.objects(scheme, SKOS.hasTopConcept)) | set(g.subjects(SKOS.topConceptOf, scheme))
            if isinstance(t, URIRef)}
    others = {c for c in g.subjects(SKOS.inScheme, scheme) if isinstance(c, URIRef)} - tops
    groups, columns, keys = [], [], set()
    for kind, nodes in (('group', tops), ('column', others)):
        for node in sorted(nodes, key=position):
            key = index.text(node, SKOS.notation) or local_name(node)
            if kind == 'group':
                paths = tuple(sorted(
                    {path for path in (read_path(str(v)) for v in g.objects(node, term('rowPath'))
                                       if isinstance(v, Literal)) if path is not None},
                    key=lambda path: (len(path), ' '.join(('^' if s.inverse else '') + s.iri for s in path))))
            else:
                paths = _column_paths(index, node, term('columnPath'))
            reason = None
            if not _KEY.fullmatch(key):
                reason = f'its key {key!r} is not a key of a {kind}'
            elif (kind, key) in keys:
                reason = f'an earlier {kind} has the key {key!r}'
            elif not paths:
                reason = ('it has no readable path' if kind == 'group'
                          else 'it does not state one text of readable paths')
            if reason:
                logger.warning('Value table: the %s %s is left out, since %s', kind, node, reason)
                continue
            keys.add((kind, key))
            shared = {'iri': str(node), 'key': key, 'label': index.text(node, RDFS.label) or local_name(node),
                      'comment': index.text(node, RDFS.comment), 'paths': paths}
            if kind == 'group':
                groups.append(Group(**shared))
            else:
                columns.append(Column(**shared, order=min(whole(g.objects(node, term('rowOrder'))), default=None)))
    if not groups or not columns:
        logger.warning('Value table: the scheme %s is left out, since it has no readable %s', scheme,
                       'group' if not groups else 'column')
        return None
    source = first(scheme, 'valueSource')
    placed = sorted((column.order, number) for number, column in enumerate(columns) if column.order is not None)
    order = [number for _, number in placed] + [number for number, column in enumerate(columns)
                                                 if column.order is None]
    return ValueTable(ontology=ontology_iri, iri=str(scheme), key=local_name(scheme),
                      label=index.text(scheme, RDFS.label) or local_name(scheme),
                      comment=index.text(scheme, RDFS.comment), row_class=str(row_class),
                      source=str(source) if source is not None else None, order=tuple(order),
                      groups=tuple(groups), columns=tuple(columns))


# --- Rows ---

def _natural(text: str) -> List[Any]:
    """The key of a text in the natural order, in which a run of digits counts as a number."""
    return [int(part) if part.isdigit() else part for part in _DIGITS.split(text.casefold())]


def _is_row(index, declared: ValueTable, node) -> bool:
    return isinstance(node, URIRef) and URIRef(declared.row_class) in index.ancestors(index.types.get(node, ()))


def _rows(index, declared: ValueTable, node: URIRef) -> List[Tuple[Group, Dict[URIRef, set]]]:
    """Each group that gives a row for a node, with the rows by the term that states them."""
    placed, found = set(), []
    for group in declared.groups:
        stated: Dict[URIRef, set] = {}
        for path in group.paths:
            for anchor, end in _ends(index, node, path):
                if end not in placed and isinstance(anchor, URIRef) and _is_row(index, declared, end):
                    stated.setdefault(anchor, set()).add(end)
        if stated:
            placed.update(row for rows in stated.values() for row in rows)
            found.append((group, stated))
    return found


def value_count(index, declared: Optional[ValueTable], iri: str) -> int:
    """The number of the rows that the table of an entity has."""
    if index is None or declared is None:
        return 0
    return len({row for _, stated in _rows(index, declared, URIRef(iri)) for rows in stated.values() for row in rows})


# --- Table ---

def _cell(index, row: URIRef, column: Column) -> Dict[str, Any]:
    parts = []
    for path in column.paths:
        ends = {end for _, end in _ends(index, row, path)}
        for end in sorted(ends, key=lambda end: (_natural(index.label(end)), str(end))):
            parts.append({'text': index.label(end), 'term': _ref(index, end) if isinstance(end, URIRef) else None})
    return {'text': ' '.join(part['text'] for part in parts), 'parts': parts}


def values_view(index, declared: Optional[ValueTable], iri: str) -> Optional[Dict[str, Any]]:
    """The table of the values of an entity, or None where no group has a row for it."""
    if index is None or declared is None:
        return None
    node = URIRef(iri)
    found = _rows(index, declared, node)
    if not found:
        return None
    source = URIRef(declared.source) if declared.source else None
    columns = declared.columns

    def row_view(row: URIRef) -> Dict[str, Any]:
        return {'term': _ref(index, row), 'cells': [_cell(index, row, column) for column in columns]}

    def place(entry: Dict[str, Any]) -> Tuple[Any, ...]:
        return ([_natural(entry['cells'][number]['text']) for number in declared.order], entry['term']['iri'])

    groups = []
    for group, stated in found:
        blocks = []
        for anchor in sorted(stated, key=lambda anchor: (anchor != node, index.sort_key(anchor), str(anchor))):
            rows = sorted((row_view(row) for row in stated[anchor]), key=place)
            sources = {value for row in stated[anchor] for value in index.g.objects(row, source)
                       if isinstance(value, URIRef)} if source is not None else set()
            blocks.append({'term': _ref(index, anchor) if anchor != node else None,
                           'sources': [_ref(index, value)
                                       for value in sorted(sources, key=lambda v: (index.sort_key(v), str(v)))],
                           'rows': rows, 'count': len(rows)})
        shared = blocks[0]['sources'] if all(block['sources'] == blocks[0]['sources'] for block in blocks) else []
        groups.append({'key': group.key, 'label': group.label, 'comment': group.comment, 'blocks': blocks,
                       'sources': shared, 'count': len({row for rows in stated.values() for row in rows})})
    return {'key': declared.key, 'label': declared.label, 'comment': declared.comment,
            'source_label': index.label(source) if source is not None else None,
            'columns': [{'key': column.key, 'label': column.label, 'comment': column.comment} for column in columns],
            'groups': groups, 'total': sum(group['count'] for group in groups)}
