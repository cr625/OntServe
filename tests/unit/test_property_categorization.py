"""Unit tests for the attribute/relationship split shared by the case-page
cards and the entity detail page (web/ontology_routes.categorize_entity_properties).

IRI-valued triples are object properties (R->P->O / defeasibility edges) and must
be grouped as relationships; literal-valued triples stay as attributes; the
conceptCategory and <concept>class keys are dropped from display.
"""
from types import SimpleNamespace

from web.ontology_routes import categorize_entity_properties, iri_values


def test_iri_values_detects_single_and_list_and_literal():
    assert iri_values('http://x/case/60#Foo') == ['http://x/case/60#Foo']
    assert iri_values(['http://x#A', 'http://x#B']) == ['http://x#A', 'http://x#B']
    assert iri_values('public_responsibility') is None
    assert iri_values(['plain', 'text']) is None


def test_categorize_splits_relationships_from_attributes():
    entity = SimpleNamespace(properties={
        'rolecategory': 'public_responsibility',
        'caseinvolvement': 'The engineer did X.',
        'hasObligation': 'http://proethica.org/ontology/case/60#Some_Obligation',
        'adheresToPrinciple': ['http://proethica.org/ontology/case/60#P1',
                               'http://proethica.org/ontology/case/60#P2'],
        'conceptCategory': 'Role',
        'roleclass': 'Multi-State Licensed Engineer',
        'sourcetext': 'verbatim quote',
    })

    groups = categorize_entity_properties(entity)

    rel_keys = [k for k, _ in groups['relationships']]
    assert set(rel_keys) == {'hasObligation', 'adheresToPrinciple'}
    # adheresToPrinciple keeps both target IRIs
    rel = dict(groups['relationships'])
    assert len(rel['adheresToPrinciple']) == 2

    core_labels = [label for label, _ in groups['core']]
    assert 'Role category' in core_labels        # literal attribute, humanised
    assert 'caseinvolvement' not in core_labels   # routed to description group

    # conceptCategory and <concept>class never displayed
    all_labels = ' '.join(
        label for grp in ('core', 'description', 'evidence', 'extraction_meta')
        for label, _ in groups[grp]
    )
    assert 'Concept' not in all_labels
    assert 'Role Class' not in all_labels
    # caseinvolvement is the description; sourcetext is evidence
    assert any('engineer did X' in str(v) for _, v in groups['description'])
    assert groups['evidence']


def test_source_excerpt_routes_to_the_definition_card():
    # proeth-core:sourceExcerpt is a page-cited quote from an iao:0000119 source: it joins the
    # definition layer beside the source, not the raw Properties list.
    excerpt = 'Dennis et al. (2016, p. 4): "We can focus not on developing ethical principles..."'
    entity = SimpleNamespace(properties={
        'IAO_0000119': ['Davis (1991). Thinking Like an Engineer.',
                        'Dennis et al. (2016). Formal verification of ethical choices.'],
        'sourceExcerpt': excerpt,
    })

    groups = categorize_entity_properties(entity)

    assert groups['source_excerpt'] == [excerpt]
    assert len(groups['definition_source']) == 2
    assert not groups['core']


def test_focused_properties_keep_unpreviewed_values_and_other_cards():
    from copy import deepcopy
    from rdflib import URIRef
    from web.class_hierarchy_display import Hierarchy, PREVIEW

    ns = 'https://example.org/terms#'
    targets = [ns + f'target{i}' for i in range(PREVIEW + 2)]
    values = list(range(PREVIEW + 2))
    rdf = f'''
        @prefix t: <{ns}> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
        <https://example.org/terms> a owl:Ontology .
        t:Record a owl:Class .
        t:record a t:Record ; t:related {', '.join('<'+v+'>' for v in targets)} ;
            t:reading {', '.join(str(v) for v in values)} ;
            t:zero 0 ; t:note "visible note" ; t:sourcetext "evidence" .
        t:target0 rdfs:label "First linked target" .
    '''
    index = Hierarchy([('sample', 'https://example.org/terms', rdf)], [])
    entity = SimpleNamespace(properties={
        'related': targets, 'reading': values, 'zero': 0, 'note': 'visible note',
        'sourcetext': 'evidence', 'additionalNote': 'only in the index',
        'unrelated': targets[0],  # Same target under a different predicate remains.
    })
    original = deepcopy(entity.properties)
    focus = index.entity(URIRef(ns + 'record'))
    groups = categorize_entity_properties(entity, focus=focus)
    fields = {f['property']['fragment']: f for g in focus['asserted'] for f in g['properties']}
    visible_targets = {v['iri'] for v in fields['related']['values']}
    remaining_targets = [v for v in targets if v not in visible_targets]
    assert groups['relationships'] == [('related', remaining_targets), ('unrelated', [targets[0]])]
    assert len(remaining_targets) == 2
    core_values = [v for _, v in groups['core']]
    assert core_values == [values[PREVIEW:], 'only in the index']
    assert groups['evidence'] == [('Source text', 'evidence')]
    assert entity.properties == original

    # Full-IRI keys use the same exact predicate and target matching.
    full_key = SimpleNamespace(properties={ns + 'related': targets})
    assert categorize_entity_properties(full_key, focus=focus)['relationships'] == [(ns + 'related', remaining_targets)]

    # A page without the focused assertion preview retains the original display.
    ordinary = categorize_entity_properties(entity)
    assert dict(ordinary['relationships'])['related'] == targets
    assert 0 in [v for _, v in ordinary['core']]
    assert categorize_entity_properties(entity, focus=index.entity(URIRef(ns+'Record'))) == ordinary
