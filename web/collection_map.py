"""
The case map of a collection whose collection ontology declares facets of its
cases, read from the declarations and the table of the cases that the case
index reads (web/collection_cases.py).

    map_view    the case map for a selection of values, or None for a
                selection that names an unknown facet or value
    map_data    the data of a view that the script of the page draws

Cases. The map takes the selection of the case index, a mapping of a facet
key to the key of a value, of a pair, or ``-``, and it has the cases that
match the selection in the order of the index. Where more than ``LIMIT``
cases match, the map has the first ``LIMIT`` of them and the view states both
numbers. A case of the map has its number, which is its position among the
cases of the map from 0, its key, its label, the first sentence of its
comment, the case above it with the section of that listing (``within``) and
the number of the cases below it over all cases of the collection.

Relations. A relation of the map is a set of arrows, each from one case of
the map to another. A section of the kind case gives one relation, with an
arrow from a case to each case that the section lists for it. A property
that a case states with another case as its value gives one relation, with an
arrow from the case to the value, unless a path of a section of the kind case
is that property alone, since the section then draws the same statements. The
relations of the sections come first in the order of the declarations, and
the relations of the properties follow in the order of their labels. The key
of a relation of a section is the key of the section. The key of a relation
of a property is the fragment of the property, or its IRI where the fragment
is the key of an earlier relation or of another property of the map. A
relation without an arrow between two cases of the map is left out.

Aspects. Each facet gives one aspect, with the values that a case of the map
has in the facet. A facet without such a value gives no aspect. The values are
in the order of the facet, and where the facet has the kind class a value
follows the value above it, with its depth below the top. A value names the
cases of the map that have it by their numbers (``cases``) and those of them
for which it is a most specific value (``specific``). Where the facet has a
qualifier, a value also names, for each case with a pair of that value, the
labels of the stated values of the pairs (``marks``). ``slot`` is the place of
a value among the most specific values of all cases of the collection, in the
order of the values, so a selection leaves it as it is and the page can give a
value one colour in each map. ``shared`` counts the values of an aspect that
two cases or more have, and ``none`` names the cases without a value. An aspect
has a code of two letters for the nodes of its values. The code is the first
letters of the first two words of the key of the facet, else the first letter
with the first later letter that gives no code of an earlier facet.

Matrix. The matrix has a row for each case of the map and, for each aspect, a
cell for each value. A cell states whether the case has the value, and it
has the marks of the case for that value.

Finder. A facet that states facetFinder is a field of the finder, in the
order of the stated positions and then of the facets, with the words of
finderLead before its choice. The choices of a field are the values of the
facet that a top case has, in the order of the aspect, each with the number
of the top cases that have it. A top case is a case with no case above it. A
selected key that is none of these choices is a further choice of its field.
Where the selection has a value in a field, the finder lists the top cases
that match the selection in each field, without the other facets of the
selection. A listed case has, for each section of the kind case, the
number of the cases that the section lists for it. Where two fields or more
have a value and no top case matches, the finder names for each of these
fields the top cases that match in that field alone (``near``).

A view holds plain data, as the views of web/collection_cases.py. A term for
a link has the shape of ``_ref`` of web/collection_taxonomy.py, and a place
that links the map or the case index has its parameters as a mapping of facet
key to value key. ``map_data`` takes the functions that build an address, so
nothing here touches Flask or the database.
"""

from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Optional

from rdflib import RDFS, URIRef

from web.class_hierarchy_display import local_name
from web.collection_cases import (Declarations, Facet, _Table, _Values, _label, _order, _table, _value_term,
                                  term_key)
from web.collection_taxonomy import _ref, first_sentence

LIMIT = 150     # the largest number of cases of a map


def map_view(index, declared: Declarations, selection: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """The case map for a selection, or None for an unknown facet or value."""
    table = _table(index, declared)
    for name, key in selection.items():
        if name not in table.facets or not table.facets[name].known(key):
            return None
    chosen = [case for case in table.cases
              if all(table.facets[name].matches(case, key) for name, key in selection.items())]
    shown = chosen[:LIMIT]
    number = {case: position for position, case in enumerate(shown)}
    below = Counter(other for case in table.cases for other in table.within(case))
    cases = [_case(index, table, case, number, below[case]) for case in shown]
    codes = _codes([facet.key for facet in declared.facets])
    aspects = [aspect for aspect in (_aspect(index, table.facets[facet.key], shown, table.cases, number, selection,
                                             codes[facet.key]) for facet in declared.facets)
               if aspect['values']]
    chips = [{'facet': f.label, 'key': f.key, 'value': table.facets[f.key].chip(index, selection[f.key]),
              'params': {n: v for n, v in selection.items() if n != f.key}}
             for f in declared.facets if f.key in selection]
    concept = next((a['key'] for a in aspects if a['kind'] == 'concept'), None)
    first = aspects[0]['key'] if aspects else None
    return {'label': declared.label, 'total': len(table.cases), 'selected': len(chosen), 'limit': LIMIT,
            'chips': chips, 'cases': cases,
            'relations': _relations(index, declared, table, shown, number), 'aspects': aspects,
            'matrix': _matrix(cases, aspects), 'finder': _finder(index, declared, table, selection),
            'defaults': {'colour': concept or first, 'columns': first}}


def _case(index, table: _Table, case: URIRef, number: Dict[URIRef, int], below: int) -> Dict[str, Any]:
    within = None
    if case in table.enclosing:
        other, section = table.enclosing[case]
        within = {'case': _ref(index, other), 'key': term_key(index, other), 'section': section.label,
                  'number': number.get(other)}
    return {'number': number[case], 'case': _ref(index, case), 'key': term_key(index, case),
            'label': index.label(case), 'summary': first_sentence(index.text(case, RDFS.comment)),
            'within': within, 'below': below}


def _relations(index, declared: Declarations, table: _Table, shown: List[URIRef],
               number: Dict[URIRef, int]) -> List[Dict[str, Any]]:
    relations, keys = [], set()
    drawn = set()       # the properties whose statements a section of the kind case draws
    for section in declared.listings:
        drawn |= {URIRef(path[0].iri) for path in section.paths if len(path) == 1}
        links = [(number[case], number[other]) for case in shown
                 for other in table.listed.get((case, section.key), ()) if other in number]
        if links and section.key not in keys:
            keys.add(section.key)
            relations.append({'key': section.key, 'label': section.label, 'comment': section.comment,
                              'kind': 'section', 'term': None, 'links': links, 'count': len(links)})
    stated = defaultdict(set)
    for case in shown:
        for relation, value in index.g.predicate_objects(case):
            if value in number and value != case and relation not in drawn:
                stated[relation].add((number[case], number[value]))
    fragments = Counter(local_name(relation) for relation in stated)
    for relation in sorted(stated, key=lambda r: _order(index, r)):
        key = local_name(relation)
        if fragments[key] > 1 or key in keys:
            key = str(relation)
        keys.add(key)
        links = sorted(stated[relation])
        relations.append({'key': key, 'label': index.label(relation),
                          'comment': first_sentence(index.text(relation, RDFS.comment)), 'kind': 'property',
                          'term': _ref(index, relation), 'links': links, 'count': len(links)})
    return relations


def _codes(keys: List[str]) -> Dict[str, str]:
    """A code of two letters for each facet key, in the order of the keys."""
    codes, taken = {}, set()
    for key in keys:
        words = [word for word in key.split('-') if word]
        letters = ''.join(words)
        wanted = [words[0][0] + words[1][0]] if len(words) > 1 else []
        wanted += [letters[0] + letter for letter in letters[1:]]
        code = next((c for c in wanted if c not in taken), None)
        if code is None:
            code = next(f'{letters[0]}{n}' for n in range(1, len(keys) + 2) if f'{letters[0]}{n}' not in taken)
        taken.add(code)
        codes[key] = code.upper()
    return codes


def _tree(values: _Values, keys) -> List[tuple]:
    """The keys of a facet with their depths, each value of the kind class after the value above it."""
    listed = []

    def follow(above: Optional[str], depth: int) -> None:
        for key in values.order:
            if key in keys and values.parent.get(key) == above:
                listed.append((key, depth))
                follow(key, depth + 1)
    follow(None, 0)
    seen = {key for key, _ in listed}
    # A value below a value that is none of the keys is listed at the top
    return listed + [(key, 0) for key in values.order if key in keys and key not in seen]


def _aspect(index, values: _Values, shown: List[URIRef], every: List[URIRef], number: Dict[URIRef, int],
            selection: Dict[str, str], code: str) -> Dict[str, Any]:
    facet = values.facet
    # The place of a value among the most specific values of all cases of the collection, in the
    # order in which a map of all cases lists the values
    owned = {key for case in every for key in values.specific[case]}
    stated = {key for case in every for key in values.values[case]}
    slot = {key: position for position, key in enumerate(k for k, _ in _tree(values, stated) if k in owned)}
    held, specific = defaultdict(list), defaultdict(list)
    for case in shown:
        for key in values.values[case]:
            held[key].append(number[case])
        for key in values.specific[case]:
            specific[key].append(number[case])
    other = {name: key for name, key in selection.items() if name != facet.key}
    rows = []
    for key, depth in _tree(values, held):
        marks = {}
        for case in shown:
            labels = [_label(index, values.pair_of[pair][1]) for pair in values.pairs_below.get(key, ())
                      if pair in values.pairs[case]]
            if labels:
                marks[number[case]] = labels
        rows.append({'key': key, 'label': values.labels[key], 'term': _value_term(index, values, key),
                     'depth': depth, 'parent': values.parent.get(key), 'cases': held[key],
                     'specific': specific.get(key, []), 'marks': marks, 'count': len(held[key]),
                     'slot': slot.get(key), 'params': {**other, facet.key: key}})
    return {'key': facet.key, 'label': facet.label, 'comment': facet.comment, 'kind': facet.kind, 'code': code,
            'qualifier': values.qualifier, 'values': rows,
            'shared': sum(1 for row in rows if row['count'] > 1),
            'none': [number[case] for case in shown if not values.values[case]]}


def _matrix(cases: List[Dict[str, Any]], aspects: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    held = [[(set(value['cases']), value['marks']) for value in aspect['values']] for aspect in aspects]
    return [{'case': case, 'groups': [[{'has': case['number'] in numbers, 'marks': marks.get(case['number'], [])}
                                        for numbers, marks in group] for group in held]}
            for case in cases]


def _finder(index, declared: Declarations, table: _Table, selection: Dict[str, str]) -> Optional[Dict[str, Any]]:
    facets = sorted((f for f in declared.facets if f.finder is not None),
                    key=lambda f: (f.finder, declared.facets.index(f)))
    if not facets:
        return None
    tops = [case for case in table.cases if case not in table.enclosing]

    def matching(chosen: Dict[str, str]) -> List[URIRef]:
        return [case for case in tops if all(table.facets[name].matches(case, key) for name, key in chosen.items())]

    def row(case: URIRef) -> Dict[str, Any]:
        listed = [{'key': section.key, 'label': section.label,
                   'count': len(table.listed[(case, section.key)])}
                  for section in declared.listings if (case, section.key) in table.listed]
        return {'case': _ref(index, case), 'key': term_key(index, case),
                'summary': first_sentence(index.text(case, RDFS.comment)), 'listed': listed}

    fields = []
    for facet in facets:
        values = table.facets[facet.key]
        selected = selection.get(facet.key)
        counts = Counter(key for case in tops for key in values.values[case])
        options = [{'key': key, 'label': values.labels[key], 'depth': depth, 'count': counts[key]}
                   for key, depth in _tree(values, {k for k in values.order if counts[k] or k == selected})]
        if selected is not None and selected not in counts and selected not in values.node_of:
            # A pair or the entry "none stated", which the choices of the field do not have
            options.append({'key': selected, 'label': values.chip(index, selected), 'depth': 0,
                            'count': len(matching({facet.key: selected}))})
        fields.append({'key': facet.key, 'label': facet.label, 'lead': facet.lead, 'selected': selected,
                       'options': options})
    chosen = {facet.key: selection[facet.key] for facet in facets if facet.key in selection}
    result = None
    if chosen:
        found = matching(chosen)
        near = []
        if not found and len(chosen) > 1:
            near = [_near(index, table, facet, chosen[facet.key], [row(case) for case in
                                                                    matching({facet.key: chosen[facet.key]})])
                    for facet in facets if facet.key in chosen]
        result = {'cases': [row(case) for case in found], 'near': [entry for entry in near if entry['cases']]}
    return {'fields': fields, 'chosen': chosen, 'result': result}


def _near(index, table: _Table, facet: Facet, key: str, cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {'key': facet.key, 'facet': facet.label, 'value': table.facets[facet.key].chip(index, key),
            'params': {facet.key: key}, 'cases': cases}


# --- Data of the script ---

def map_data(view: Dict[str, Any], term_url: Callable[[Optional[Dict[str, Any]]], Optional[str]],
             index_url: Callable[[Dict[str, str]], str], map_url: Callable[[Dict[str, str]], str]) -> Dict[str, Any]:
    """The cases, relations and aspects of a view for the script of the page. ``term_url`` gives
    the address of the page of a term or None, and ``index_url`` and ``map_url`` give the address
    of the case index and of the map for the parameters of a selection."""
    cases = [{'key': case['key'], 'label': case['label'], 'summary': case['summary'],
              'url': term_url(case['case']), 'below': case['below'],
              'within': case['within']['number'] if case['within'] else None,
              'section': case['within']['section'] if case['within'] else ''}
             for case in view['cases']]
    relations = [{'key': relation['key'], 'label': relation['label'], 'kind': relation['kind'],
                  'url': term_url(relation['term']), 'links': [list(link) for link in relation['links']]}
                 for relation in view['relations']]
    aspects = []
    for aspect in view['aspects']:
        place = {value['key']: position for position, value in enumerate(aspect['values'])}
        aspects.append({
            'key': aspect['key'], 'label': aspect['label'], 'code': aspect['code'], 'kind': aspect['kind'],
            'qualifier': aspect['qualifier'], 'none': aspect['none'],
            'values': [{'key': value['key'], 'label': value['label'], 'parent': place.get(value['parent']),
                        'cases': value['cases'], 'specific': value['specific'], 'slot': value['slot'],
                        'marks': {str(number): labels for number, labels in value['marks'].items()},
                        'url': term_url(value['term']), 'index_url': index_url(value['params']),
                        'map_url': map_url(value['params'])}
                       for value in aspect['values']]})
    return {'cases': cases, 'relations': relations, 'aspects': aspects, 'defaults': view['defaults']}
