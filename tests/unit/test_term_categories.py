"""Unit tests for web.term_categories: the categories, the formulations and
the order of the modules that a collection ontology declares, read from a
Turtle document without a database."""

import pytest
from rdflib import Graph

from web.term_categories import Category, read_scheme, text_colour

COLLECTION = 'https://example.org/collection'
C = COLLECTION + '#'
T = 'https://example.org/terms#'
DOCUMENT = '''
@prefix c: <https://example.org/collection#> .
@prefix t: <https://example.org/terms#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .

<https://example.org/collection> a owl:Ontology ; dct:subject t:Body, c:scheme, "categories" .

c:scheme a skos:ConceptScheme ; rdfs:label "Term categories"@en ;
    rdfs:comment "Two  formulations\\n of the terms."@en ; skos:hasTopConcept c:physical .
c:information a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Information formulation"@en ;
    c:categoryOrder 2 ; c:anchorClass t:Content .
c:physical a skos:Concept ; rdfs:label "Physical formulation"@en ; rdfs:comment "What exists."@en ;
    c:categoryOrder 1 ; c:anchorClass t:Quality, t:Body .

c:material a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "M" ;
    rdfs:label "Material entities"@en ; rdfs:comment "Bodies and their parts."@en ;
    c:categoryOrder 1 ; c:categoryColour "#1D3557" ; c:anchorClass t:Body .
c:quality a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "Q" ;
    rdfs:label "Qualities"@en ; c:categoryOrder 2 ; c:categoryColour "navy" ; c:anchorClass t:Quality, t:Body .
c:record a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:information ; skos:notation "Rc" ;
    rdfs:label "Records"@en ; c:categoryColour "#ffd166" ; c:anchorClass t:Record .
c:case a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:information ; skos:notation "Cs" ;
    rdfs:label "Cases"@en ; c:anchorClass t:Case .
c:loose a skos:Concept ; skos:inScheme c:scheme ; skos:notation "M" .
c:sign a skos:Concept ; skos:inScheme c:scheme ; skos:notation "+" ; rdfs:label "Additions"@en ; c:categoryOrder 7 .
c:unlettered a skos:Concept ; skos:inScheme c:scheme ; rdfs:label "A concept without a notation"@en .
c:elsewhere a skos:Concept ; skos:inScheme c:another ; skos:notation "E" .

<https://example.org/b> c:moduleOrder 1, 5 .
<https://example.org/a/> c:moduleOrder 2 .
<https://example.org/c> c:moduleOrder "3" .
<https://example.org/d> c:moduleOrder true .
<https://example.org/e#> c:moduleOrder 4 .
'''


@pytest.fixture(scope='module')
def scheme():
    return read_scheme(Graph().parse(data=DOCUMENT, format='turtle'), COLLECTION)


def test_the_text_on_a_colour_has_the_higher_contrast():
    assert text_colour('#1d3557') == '#ffffff'
    assert text_colour('#ffd166') == '#212529'
    assert text_colour('#000000') == '#ffffff' and text_colour('#ffffff') == '#212529'


def test_the_header_names_the_scheme(scheme):
    assert (scheme.ontology, scheme.iri, scheme.label) == (COLLECTION, C + 'scheme', 'Term categories')
    # White space of a text is collapsed
    assert scheme.comment == 'Two formulations of the terms.'


def test_an_ontology_without_a_concept_scheme_has_no_categories():
    graph = Graph().parse(data=DOCUMENT, format='turtle')
    assert read_scheme(graph, 'https://example.org/another') is None
    plain = Graph().parse(format='turtle', data='''
        @prefix dct: <http://purl.org/dc/terms/> .
        <https://example.org/plain> dct:subject <https://example.org/topic> .''')
    assert read_scheme(plain, 'https://example.org/plain') is None


def test_formulations_follow_their_stated_order(scheme):
    physical, information = scheme.formulations
    assert (physical.iri, physical.key, physical.label, physical.comment) == (
        C + 'physical', 'physical', 'Physical formulation', 'What exists.')
    assert physical.anchors == (T + 'Body', T + 'Quality')
    assert (information.key, information.anchors) == ('information', (T + 'Content',))
    assert [c.letter for c in physical.categories] == ['M', 'Q']
    # Categories without a stated position follow by label
    assert [c.letter for c in information.categories] == ['Cs', 'Rc']
    assert scheme.formulation(C + 'information') is information
    assert scheme.formulation(C + 'material') is None and scheme.formulation(None) is None


def test_a_category_is_a_concept_of_the_scheme_with_a_notation(scheme):
    assert [c.iri[len(C):] for c in scheme.categories] == ['material', 'quality', 'case', 'record', 'sign', 'loose']
    material = scheme.categories[0]
    assert material == Category(
        iri=C + 'material', key='m', label='Material entities', comment='Bodies and their parts.', letter='M',
        colour='#1d3557', formulation=C + 'physical', anchors=(T + 'Body',))
    assert scheme.concepts == frozenset(C + name for name in (
        'scheme', 'physical', 'information', 'material', 'quality', 'case', 'record', 'sign', 'loose'))


def test_the_key_of_a_category_is_its_letter_or_its_local_name(scheme):
    keys = {c.iri[len(C):]: c.key for c in scheme.categories}
    # A letter that an earlier category has, and a notation without a letter or a digit
    assert keys == {'material': 'm', 'quality': 'q', 'case': 'cs', 'record': 'rc', 'sign': 'sign', 'loose': 'loose'}


def test_a_category_outside_the_formulations_comes_last(scheme):
    sign, loose = scheme.categories[-2:]
    assert sign.formulation is None and loose.formulation is None
    # A category without a label has its local name
    assert (loose.label, loose.letter, loose.comment, loose.anchors) == ('loose', 'M', '', ())


def test_the_letter_of_a_category_has_its_colours(scheme):
    by_key = {c.key: c for c in scheme.categories}
    assert by_key['m'].meta == {'name': 'Material entities', 'color': '#1d3557', 'text_color': '#ffffff'}
    assert by_key['rc'].meta == {'name': 'Records', 'color': '#ffd166', 'text_color': '#212529'}
    # A colour that is not written as #rrggbb is left out
    assert by_key['q'].colour is None
    assert by_key['q'].meta == {'name': 'Qualities', 'color': None, 'text_color': None}


def test_an_anchor_of_two_categories_belongs_to_the_first(scheme):
    anchors = scheme.anchors
    assert set(anchors) == {T + name for name in ('Body', 'Quality', 'Record', 'Case')}
    assert anchors[T + 'Body'].key == 'm' and anchors[T + 'Quality'].key == 'q'


def test_a_class_has_the_category_of_its_nearest_anchor(scheme):
    parents = {
        T + 'Arm': [T + 'Body'],
        T + 'Near': [T + 'Step', T + 'Record'], T + 'Step': [T + 'Quality'],
        T + 'Level': [T + 'Record', T + 'Quality'],
        T + 'Apart': [T + 'Thing'],
    }

    def category(name):
        found = scheme.category_of(T + name, lambda node: parents.get(node, ()))
        return found.key if found else None
    assert category('Body') == 'm' and category('Arm') == 'm'
    # The record anchor is one step away and the quality anchor two
    assert category('Near') == 'rc'
    # At the same distance the category that comes first on a page wins
    assert category('Level') == 'q'
    assert category('Apart') is None


def test_the_modules_follow_their_stated_positions(scheme):
    # A position is an integer. A module with two positions is listed at the first.
    assert scheme.modules == ('https://example.org/b', 'https://example.org/a', 'https://example.org/e')


def test_a_collection_ontology_without_positions_states_no_order():
    graph = Graph().parse(format='turtle', data='''
        @prefix skos: <http://www.w3.org/2004/02/skos/core#> .
        @prefix dct: <http://purl.org/dc/terms/> .
        <https://example.org/small> dct:subject <https://example.org/small#scheme> .
        <https://example.org/small#scheme> a skos:ConceptScheme .''')
    scheme = read_scheme(graph, 'https://example.org/small')
    assert (scheme.label, scheme.comment, scheme.formulations, scheme.categories, scheme.modules) == (
        'scheme', '', (), (), ())
