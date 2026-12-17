"""Term usage in a declared facet, with the paths supporting each match."""

from collections import defaultdict

from rdflib import BNode, RDF, URIRef

from web.collection_cases import Step, _concept_match, _facet_nodes, _table, _value_term, term_key
from web.collection_taxonomy import _own_classes, _ref


def term_map(index, declared, selection, aspect=None, subject=None):
    table = _table(index, declared)
    if any(key not in table.facets or not table.facets[key].known(value)
           for key, value in selection.items()):
        return None
    if aspect is None:
        aspect = 'case-type' if 'case-type' in table.facets else declared.facets[0].key
    if aspect not in table.facets:
        return None
    focused = None
    if subject:
        focused = URIRef(subject)
        if focused not in table.position:
            # The earlier map bookmarked a case by its compact term key.
            focused = next((case for case in table.cases if term_key(index, case) == subject), None)
            if focused is None:
                return None
    cases = [case for case in table.cases if (focused is None or case == focused)
             and all(table.facets[k].matches(case, v) for k, v in selection.items())]
    values = table.facets[aspect]
    facet = values.facet
    concepts = {URIRef(value.iri): value for value in facet.values}
    own = _own_classes(index)
    paths = defaultdict(dict)

    def path_terms(path):
        return [{'term': _ref(index, URIRef(step.iri)), 'inverse': step.inverse} for step in path]

    # Use the same path and class matching as the facet index. A case can
    # support one value through several paths, yet counts once for that value.
    for path in dict.fromkeys((*facet.paths, *(p for v in facet.values for p in v.paths))):
        ends_by_case = table.ends_of(index, path)
        for case in cases:
            ends = {end for _, end in ends_by_case[case] if not isinstance(end, BNode)}
            if path in facet.paths:
                for end in ends:
                    for node in _facet_nodes(index, facet, end, own):
                        paths[node].setdefault(path, set()).add(case)
            for node, concept in concepts.items():
                if path in concept.paths and _concept_match(index, path, ends, concept.targets):
                    paths[node].setdefault(path, set()).add(case)

    rows = []
    for key in values.order:
        node = values.node_of[key]
        members = [case for case in cases if key in values.values[case]]
        if not members:
            continue
        rows.append({'key': key, 'term': _value_term(index, values, key), 'label': values.labels[key],
                     'cases': [_ref(index, case) for case in members],
                     'paths': [{'steps': path_terms(path), 'count': len(group)}
                               for path, group in paths[node].items()],
                     'targets': [_ref(index, term) for term in sorted(concepts[node].targets)]
                                if node in concepts else [],
                     'qualifiers': [{'label': values.pair_label(index, pair),
                                     'count': sum(pair in values.pairs[case] for case in members)}
                                    for pair in values.pairs_below.get(key, ())
                                    if any(pair in values.pairs[case] for case in members)],
                     'asserted_type': focused is not None and node in index.types.get(focused, ())})
    type_facet = facet.kind == 'class' and facet.paths == ((Step(str(RDF.type), False),),)
    return {'type_facet': type_facet, 'facet': facet, 'definition': _ref(index, URIRef(facet.iri)), 'facets': declared.facets,
            'rows': rows, 'count': len(cases), 'total': len(table.cases),
            'missing': sum(not values.values[case] for case in cases),
            'subject': _ref(index, focused) if focused is not None else None,
            'filters': [(table.facets[k].facet.label, table.facets[k].chip(index, v)) for k, v in selection.items()]}
