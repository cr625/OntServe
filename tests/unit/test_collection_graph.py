"""Unit tests for web.collection_graph: the view of the graph page of a
collection, built from an RDF index without a database.

The collection of most tests has a reference document, the modules ``body``
and ``papers``, and a collection ontology that imports both. Its four
categories stand under two formulations. An arm of ``body`` has joints and
links as parts, a motor is a member of a joint through a subproperty of the
part relation, and the sheets of ``papers`` describe these classes. A test of
a special case builds a collection of its own with ``collection``.
"""

from bisect import bisect_right

import pytest
from rdflib import Graph, RDF, URIRef

from web.class_hierarchy_display import Hierarchy
from web.collection_graph import INDENT, NUDGE, _first_free, advance, graph_view
from web.collection_taxonomy import scheme_of

BASE = 'https://example.org/'
T = BASE + 'terms#'
PREFIXES = '''@prefix t: <https://example.org/terms#> .
@prefix c: <https://example.org/collection#> .
@prefix ref: <https://example.org/reference#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix obo: <http://purl.obolibrary.org/obo/> .
'''
PART_OF, HAS_PART = 'obo:BFO_0000176', 'obo:BFO_0000178'


def some(prop, cls):
    return f'[ a owl:Restriction ; owl:onProperty {prop} ; owl:someValuesFrom {cls} ]'


REFERENCE = '''
    ref:Continuant a owl:Class ; rdfs:label "continuant" .
    ref:Body a owl:Class ; rdfs:label "body" ; rdfs:subClassOf ref:Continuant ;
        obo:IAO_0000115 "A body. A second sentence." .
    ref:Maker a owl:Class ; rdfs:label "maker" ; rdfs:subClassOf ref:Body .
    ref:Quality a owl:Class ; rdfs:label "quality" ; rdfs:subClassOf ref:Continuant .
    ref:Content a owl:Class ; rdfs:label "content" .
    ref:Spec a owl:Class ; rdfs:label "specification" ; rdfs:subClassOf ref:Content .
    ref:Value a owl:Class ; rdfs:label "value" ; rdfs:subClassOf ref:Content .
    obo:BFO_0000176 a owl:ObjectProperty ; rdfs:label "part of" .
    obo:BFO_0000178 a owl:ObjectProperty ; rdfs:label "has part" .
    ref:memberOf a owl:ObjectProperty ; rdfs:label "member of" ; rdfs:subPropertyOf obo:BFO_0000176 .
    ref:inheresIn a owl:ObjectProperty ; rdfs:label "inheres in" .
    ref:describes a owl:ObjectProperty ; rdfs:label "describes" .
    ref:about a owl:ObjectProperty ; rdfs:label "about" .
'''
BODY = f'''
    t:Arm a owl:Class ; rdfs:label "arm" ; obo:IAO_0000115 "An arm of a robot. It has joints." ;
        obo:IAO_0000119 "URDF robot element, MJCF worldbody" ;
        rdfs:subClassOf ref:Body, {some(HAS_PART, 't:Joint')}, {some(HAS_PART, 't:Link')} .
    t:Joint a owl:Class ; rdfs:label "joint" ; obo:IAO_0000119 "URDF joint element" ;
        rdfs:subClassOf ref:Body, {some(PART_OF, 't:Arm')} .
    t:Hinge a owl:Class ; rdfs:label "hinge" ; rdfs:subClassOf t:Joint .
    t:Link a owl:Class ; rdfs:label "link" ; rdfs:subClassOf ref:Body, {some(PART_OF, 't:Arm')} .
    t:Motor a owl:Class ; rdfs:label "motor" ; rdfs:subClassOf ref:Body, {some('ref:memberOf', 't:Joint')} .
    t:Angle a owl:Class ; rdfs:label "angle" ; rdfs:subClassOf ref:Quality, {some('ref:inheresIn', 't:Joint')} .
    t:hasChild a owl:ObjectProperty ; rdfs:label "has child" ; rdfs:domain t:Joint ; rdfs:range t:Link .
    t:serial a owl:DatatypeProperty ; rdfs:label "serial" ; rdfs:domain t:Arm ; rdfs:range xsd:string .
    t:loose a owl:ObjectProperty ; rdfs:label "loose" ; rdfs:range t:Arm .
'''
PAPERS = f'''
    t:ArmSheet a owl:Class ; rdfs:label "arm sheet" ; rdfs:subClassOf ref:Spec, {some('ref:describes', 't:Arm')} .
    t:JointSheet a owl:Class ; rdfs:label "joint sheet" ;
        rdfs:subClassOf ref:Spec, {some('ref:describes', 't:Joint')}, {some(PART_OF, 't:ArmSheet')} .
    t:FineSheet a owl:Class ; rdfs:label "fine sheet" ; rdfs:subClassOf t:JointSheet .
    t:PartSheet a owl:Class ; rdfs:label "part sheet" ; rdfs:subClassOf ref:Spec, {some('ref:describes', 'ref:Body')} .
    t:Note a owl:Class ; rdfs:label "note" ; rdfs:subClassOf ref:Spec .
    t:Limit a owl:Class ; rdfs:label "limit" ; rdfs:subClassOf ref:Value, {some('ref:about', 't:Angle')} .
    t:madeBy a owl:ObjectProperty ; rdfs:label "made by" ; rdfs:domain t:PartSheet ; rdfs:range ref:Maker .
'''
SCHEME = '''
    c:scheme a skos:ConceptScheme ; rdfs:label "Term categories"@en .
    c:physical a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Physical formulation"@en ;
        c:categoryOrder 1 ; c:anchorClass ref:Continuant .
    c:information a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Information formulation"@en ;
        c:categoryOrder 2 ; c:anchorClass ref:Content .
    c:material a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "M" ;
        rdfs:label "Material entities"@en ; c:categoryOrder 1 ; c:categoryColour "#0d6efd" ; c:anchorClass ref:Body .
    c:quality a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "Q" ;
        rdfs:label "Qualities"@en ; c:categoryOrder 2 ; c:anchorClass ref:Quality .
    c:description a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:information ; skos:notation "D" ;
        rdfs:label "Descriptions"@en ; c:categoryOrder 3 ; c:anchorClass ref:Spec .
    c:value a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:information ; skos:notation "Va" ;
        rdfs:label "Values"@en ; c:categoryOrder 4 ; c:anchorClass ref:Value .
'''
TAGS = ('URDF', 'MJCF', 'OpenUSD')


def document(name, body, imports=(), header=''):
    listed = ''.join(f' ;\n    owl:imports <{BASE}{target}>' for target in imports)
    return name, BASE + name, f'{PREFIXES}<{BASE}{name}> a owl:Ontology{listed}{header} .\n{body}'


def collection(*modules):
    """The index and the scheme of a collection whose collection ontology
    imports the given modules, each a pair of a name and a body, in this order."""
    documents = [document('reference', REFERENCE)]
    for number, (name, body) in enumerate(modules, start=1):
        documents.append(document(name, body, imports=('reference',), header=f''' ;
    rdfs:label "{name.capitalize()} module"@en ; owl:versionInfo "1.{number}.0"'''))
    order = ''.join(f'<{BASE}{name}> c:moduleOrder {number} .\n' for number, (name, _) in enumerate(modules, start=1))
    documents.append(document('collection', SCHEME + order, imports=[name for name, _ in modules], header=''' ;
    rdfs:label "Example systems"@en ; dct:subject c:scheme'''))
    rows = [(name, str(node), None) for name, _, text in documents
            for node in set(Graph().parse(data=text, format='turtle').subjects(RDF.type)) if isinstance(node, URIRef)]
    index = Hierarchy(documents, rows, reference_names=['reference'])
    return index, scheme_of(index, BASE + 'collection')


@pytest.fixture(scope='module')
def example():
    return collection(('body', BODY), ('papers', PAPERS))


@pytest.fixture(scope='module')
def view(example):
    return graph_view(*example, ['body', 'papers'], source_tags=TAGS)


def _cards(view):
    return {card['key']: card for card in view['cards']}


def _lines(view):
    return sorted((line['source'], line['target']) for line in view['lines'])


def _line(view, source, target):
    return next(line for line in view['lines'] if (line['source'], line['target']) == (source, target))


def _rows(card):
    return [' '.join(part for part in (row['prop'], row['link'], row['name'], f"({row['home']})" if row['home'] else '')
                     if part) for row in card['rows']]


def _band(view, card):
    """The number of the band of a card, from the heights of the separators."""
    return bisect_right(view['bands'], card['y'])


def _column(view, card):
    """The letter of the column of a card."""
    return view['columns'][bisect_right([column['x'] for column in view['columns']], card['x']) - 1]['letter']


def _pieces(view):
    for number, line in enumerate(view['lines']):
        for (x1, y1), (x2, y2) in zip(line['path'][:-1], line['path'][1:], strict=True):
            if (x1, y1) != (x2, y2):
                upright = x1 == x2
                low, high = sorted((y1, y2) if upright else (x1, x2))
                yield number, upright, (x1 if upright else y1), low, high


def shared_stretches(view):
    """The pairs of lines to different cards that share a stretch of the drawing."""
    found, parts = set(), list(_pieces(view))
    for position, (n1, upright1, at1, low1, high1) in enumerate(parts):
        for n2, upright2, at2, low2, high2 in parts[position + 1:]:
            a, b = view['lines'][n1], view['lines'][n2]
            if (a['target'] != b['target'] and upright1 == upright2 and abs(at1 - at2) < 0.5
                    and min(high1, high2) - max(low1, low2) > 0.5):
                found.add((f"{a['source']} to {a['target']}", f"{b['source']} to {b['target']}"))
    return sorted(found)


def crossed_cards(view):
    """The lines that pass through the inside of a card."""
    found = set()
    for number, upright, at, low, high in _pieces(view):
        line = view['lines'][number]
        for card in view['cards']:
            x1, x2, y1, y2 = card['x'], card['x'] + card['w'], card['y'], card['y'] + card['h']
            if upright:
                inside = x1 + 0.5 < at < x2 - 0.5 and min(high, y2) - max(low, y1) > 0.5
            else:
                inside = y1 + 0.5 < at < y2 - 0.5 and min(high, x2) - max(low, x1) > 0.5
            if inside:
                found.add((f"{line['source']} to {line['target']}", card['key']))
    return sorted(found)


def cards_on_each_other(view):
    cards = view['cards']
    return [(a['key'], b['key']) for position, a in enumerate(cards) for b in cards[position + 1:]
            if min(a['x'] + a['w'], b['x'] + b['w']) - max(a['x'], b['x']) > 0.5
            and min(a['y'] + a['h'], b['y'] + b['h']) - max(a['y'], b['y']) > 0.5]


def assert_clean(view):
    assert shared_stretches(view) == []
    assert crossed_cards(view) == []
    assert cards_on_each_other(view) == []
    for card in view['cards']:
        assert 0 <= card['x'] and card['x'] + card['w'] <= view['width']
        assert 0 <= card['y'] and card['y'] + card['h'] <= view['height']
    for line in view['lines']:
        assert all(0 <= x <= view['width'] and 0 <= y <= view['height'] for x, y in line['path'])


# --- Small parts ---

def test_the_estimate_of_a_text_width():
    assert advance('', 12) == 0
    assert advance('ill', 12) < advance('aaa', 12) < advance('mmm', 12) < advance('MMM', 12)
    assert advance('joint', 12, bold=True) > advance('joint', 12)
    assert advance('joint', 24) == pytest.approx(2 * advance('joint', 12))


def test_the_first_free_lane():
    lanes = []
    assert _first_free(lanes, 0, 10) == 0
    assert _first_free(lanes, 20, 30) == 0      # the extents do not meet
    assert _first_free(lanes, 5, 25) == 1
    assert _first_free(lanes, 10, 12) == 2      # an extent that ends where another starts meets it
    assert lanes == [[(0, 10), (20, 30)], [(5, 25)], [(10, 12)]]


# --- The cards and their rows ---

def test_a_view_has_a_card_for_each_class_of_its_modules(view):
    cards = _cards(view)
    assert [module['name'] for module in view['modules']] == ['body', 'papers']
    assert [category['letter'] for category in view['categories']] == ['M', 'Q', 'D', 'Va']
    assert sorted(key for key, card in cards.items() if not card['foreign']) == [
        'Angle', 'Arm', 'ArmSheet', 'FineSheet', 'Hinge', 'Joint', 'JointSheet', 'Limit', 'Link', 'Motor', 'Note',
        'PartSheet']
    arm = cards['Arm']
    assert (arm['label'], arm['iri'], arm['ontology'], arm['fragment']) == ('arm', T + 'Arm', 'body', 'Arm')
    assert (arm['letter'], arm['meta']['color'], arm['summary']) == ('M', '#0d6efd', 'An arm of a robot.')
    assert view['left_out'] == [] and view['other_axioms'] == 0 and view['new'] == 0


def test_a_class_of_a_reference_document_that_a_row_names_has_a_card(view):
    cards = _cards(view)
    assert sorted(key for key, card in cards.items() if card['foreign']) == ['Body', 'Maker']
    body = cards['Body']
    assert (body['label'], body['home'], body['ontology'], body['summary']) == ('body', 'reference', 'reference',
                                                                              'A body.')
    assert body['rows'] == [] and body['tags'] == []
    # A parent alone gives no card. The specification of the reference document is the parent of five sheets
    assert 'Spec' not in cards and 'Continuant' not in cards


def test_the_rows_of_a_card(view):
    cards = _cards(view)
    assert _rows(cards['Arm']) == ['subclass of body (reference)', 'has part some joint', 'has part some link',
                                   'serial → xsd:string']
    assert [row['kind'] for row in cards['Arm']['rows']] == ['parent', 'axiom', 'axiom', 'data']
    assert _rows(cards['Joint']) == ['subclass of body (reference)', 'part of some arm', 'has child → link']
    assert [row['kind'] for row in cards['Joint']['rows']] == ['parent', 'axiom', 'relation']
    assert _rows(cards['Hinge']) == ['subclass of joint']
    assert _rows(cards['PartSheet']) == ['subclass of specification (reference)', 'describes some body (reference)',
                                         'made by → maker (reference)']
    assert _rows(cards['Note']) == ['subclass of specification (reference)']


def test_a_relation_without_a_card_in_its_domain_is_listed(view):
    assert view['undrawn'] == [{'label': 'loose', 'domain': 'no named class', 'range': 'arm', 'module': 'body'}]


def test_a_word_of_the_definition_source_is_a_tag(view):
    cards = _cards(view)
    assert [tag['text'] for tag in cards['Arm']['tags']] == ['MJCF', 'URDF']    # from the right edge of the card
    assert [tag['text'] for tag in cards['Joint']['tags']] == ['URDF']
    assert cards['Link']['tags'] == []
    assert view['tags'] == ['URDF', 'MJCF']
    assert graph_view(*collection(('body', BODY)), ['body'])['tags'] == []


def test_restrictions_of_another_form_are_counted():
    rig = f'''
    t:Arm a owl:Class ; rdfs:label "arm" ; rdfs:subClassOf ref:Body .
    t:Rig a owl:Class ; rdfs:label "rig" ;
        rdfs:subClassOf ref:Body, [ a owl:Restriction ; owl:onProperty {HAS_PART} ; owl:allValuesFrom t:Arm ] ;
        owl:equivalentClass [ a owl:Class ; owl:intersectionOf ( ref:Body {some(HAS_PART, 't:Arm')} ) ] .
    t:Odd a owl:Class ; rdfs:label "odd" ; rdfs:subClassOf ref:Body,
        [ a owl:Restriction ; owl:onProperty {HAS_PART} ;
          owl:someValuesFrom [ a owl:Class ; owl:unionOf ( t:Arm t:Rig ) ] ] .
'''
    view = graph_view(*collection(('rig', rig)), ['rig'])
    assert view['other_axioms'] == 2
    assert 'has part some arm' in _rows(_cards(view)['Rig'])
    assert _lines(view) == [('Rig', 'Arm')]


# --- The modules and the categories of a view ---

def test_a_view_of_some_categories_lists_the_classes_of_the_others(example):
    view = graph_view(*example, ['body', 'papers'], ['M', 'D'])
    assert [category['letter'] for category in view['categories']] == ['M', 'D']
    assert [column['letter'] for column in view['columns']] == ['M', 'D']
    assert view['left_out'] == [{'label': 'Qualities', 'classes': ['angle']}, {'label': 'Values', 'classes': ['limit']}]
    assert 'Angle' not in _cards(view) and 'Limit' not in _cards(view)
    # Of the 17 lines of the whole view, the two of the angle and of the limit are absent
    assert ('Angle', 'Joint') not in _lines(view) and len(view['lines']) == 15
    assert_clean(view)


def test_an_unknown_module_or_letter_gives_no_view(example):
    assert graph_view(*example, ['nowhere']) is None
    assert graph_view(*example, []) is None
    assert graph_view(*example, ['body'], ['Zz']) is None
    assert graph_view(*example, ['collection']) is None     # the collection ontology is no module of its own page
    known = graph_view(*example, ['body', 'nowhere'], ['M', 'Zz'])
    assert [module['name'] for module in known['modules']] == ['body']
    assert [category['letter'] for category in known['categories']] == ['M']


def test_the_modules_stand_in_the_order_of_the_collection(example):
    view = graph_view(*example, ['papers', 'body'])
    assert [(module['name'], module['version']) for module in view['modules']] == [('body', '1.1.0'),
                                                                                    ('papers', '1.2.0')]


def test_a_view_without_a_class_is_empty(example):
    view = graph_view(*example, ['body'], ['D'])
    assert view['cards'] == [] and view['lines'] == [] and (view['width'], view['height']) == (0, 0)
    assert view['left_out'] == [{'label': 'Material entities', 'classes': ['arm', 'hinge', 'joint', 'link', 'motor']},
                                {'label': 'Qualities', 'classes': ['angle']}]
    assert [relation['label'] for relation in view['undrawn']] == ['has child', 'loose', 'serial']


def test_a_class_of_a_module_outside_the_view_has_a_card_of_another_ontology(example):
    view = graph_view(*example, ['papers'])
    cards = _cards(view)
    assert {key: card['home'] for key, card in cards.items() if card['foreign']} == {
        'Angle': 'body', 'Arm': 'body', 'Body': 'reference', 'Joint': 'body', 'Maker': 'reference'}
    assert _rows(cards['ArmSheet']) == ['subclass of specification (reference)', 'describes some arm (body)']
    assert cards['Arm']['rows'] == [] and cards['Arm']['ontology'] == 'body'
    assert ('ArmSheet', 'Arm') in _lines(view) and ('Limit', 'Angle') in _lines(view)
    assert_clean(view)


# --- The columns and the bands ---

def test_the_categories_of_the_first_formulation_stand_in_reverse(view, example):
    assert [(column['letter'], column['formulation']) for column in view['columns']] == [
        ('Q', 'Physical formulation'), ('M', 'Physical formulation'),
        ('D', 'Information formulation'), ('Va', 'Information formulation')]
    assert [column['x'] for column in view['columns']] == sorted(column['x'] for column in view['columns'])
    one = graph_view(*example, ['body'])
    assert [column['letter'] for column in one['columns']] == ['M', 'Q']       # one formulation keeps the order
    cards = _cards(view)
    assert {key: _column(view, card) for key, card in cards.items()} == {
        'Angle': 'Q', 'Arm': 'M', 'Hinge': 'M', 'Joint': 'M', 'Link': 'M', 'Motor': 'M', 'Body': 'M', 'Maker': 'M',
        'ArmSheet': 'D', 'FineSheet': 'D', 'JointSheet': 'D', 'Note': 'D', 'PartSheet': 'D', 'Limit': 'Va'}


def test_the_bands_are_the_classes_of_the_first_category_a_whole_before_its_parts(view):
    cards = _cards(view)
    assert view['lead'] == 'Material entities'
    assert len(view['bands']) == 5 and view['bands'] == sorted(view['bands'])
    # The motor is a member of a joint through a subproperty of the part relation
    assert [_band(view, cards[key]) for key in ('Arm', 'Joint', 'Motor', 'Link')] == [0, 1, 2, 3]


def test_a_class_of_another_category_is_in_the_band_of_the_class_it_names(view):
    cards = _cards(view)
    bands = {key: _band(view, card) for key, card in cards.items()}
    assert (bands['ArmSheet'], bands['JointSheet'], bands['Angle']) == (0, 1, 1)
    assert bands['Limit'] == 1                              # through the angle, which names the joint
    assert (bands['PartSheet'], bands['Body'], bands['Maker']) == (4, 4, 4)
    assert bands['Note'] == 5
    assert view['foreign_band'] and view['last_band']


def test_a_subclass_stands_indented_below_its_parent(view):
    cards = _cards(view)
    for child, parent in (('Hinge', 'Joint'), ('FineSheet', 'JointSheet')):
        assert cards[child]['x'] == cards[parent]['x'] + INDENT
        assert cards[child]['w'] == cards[parent]['w'] - INDENT
        assert cards[child]['y'] > cards[parent]['y'] + cards[parent]['h']
        assert _band(view, cards[child]) == _band(view, cards[parent])
        assert (child, parent) not in _lines(view)
    assert len({(card['x'], card['w']) for key, card in cards.items() if key in ('Arm', 'Joint', 'Link', 'Body')}) == 1


def test_a_subclass_keeps_the_band_of_a_parent_that_has_one():
    states = f'''
    t:Arm a owl:Class ; rdfs:label "arm" ; rdfs:subClassOf ref:Body .
    t:Hand a owl:Class ; rdfs:label "hand" ; rdfs:subClassOf ref:Body .
    t:State a owl:Class ; rdfs:label "state" ; rdfs:subClassOf ref:Quality .
    t:Bent a owl:Class ; rdfs:label "bent" ; rdfs:subClassOf t:State, {some('ref:inheresIn', 't:Arm')} .
    t:Grip a owl:Class ; rdfs:label "grip" ; rdfs:subClassOf ref:Quality, {some('ref:inheresIn', 't:Hand')} .
    t:FirmGrip a owl:Class ; rdfs:label "firm grip" ; rdfs:subClassOf t:Grip, {some('ref:inheresIn', 't:Arm')} .
'''
    view = graph_view(*collection(('states', states)), ['states'])
    cards = _cards(view)
    bands = {key: _band(view, card) for key, card in cards.items()}
    assert (bands['Arm'], bands['Hand']) == (0, 1)
    # The state names no class, so the class below it takes the band of the arm that it names
    assert (bands['State'], bands['Bent']) == (2, 0)
    assert (bands['Grip'], bands['FirmGrip']) == (1, 1)
    assert cards['FirmGrip']['x'] == cards['Grip']['x'] + INDENT and cards['Bent']['x'] == cards['State']['x']
    assert _lines(view) == [('Bent', 'Arm'), ('Bent', 'State'), ('FirmGrip', 'Arm'), ('Grip', 'Hand')]
    assert view['last_band'] and not view['foreign_band']
    assert_clean(view)


def test_a_class_stands_below_a_parent_of_another_ontology_in_one_band():
    sheets = f'''
    t:Arm a owl:Class ; rdfs:label "arm" ; rdfs:subClassOf ref:Body .
    t:ArmSheet a owl:Class ; rdfs:label "arm sheet" ; rdfs:subClassOf ref:Spec, {some('ref:describes', 't:Arm')} .
    t:PartSheet a owl:Class ; rdfs:label "part sheet" ; rdfs:subClassOf ref:Spec, {some('ref:describes', 'ref:Body')} .
    t:specifies a owl:ObjectProperty ; rdfs:label "specifies" ; rdfs:domain ref:Spec ; rdfs:range t:Arm .
'''
    view = graph_view(*collection(('sheets', sheets)), ['sheets'])
    cards = _cards(view)
    # A relation of the view with a class of another ontology in its domain is a row of the card of that class
    assert cards['Spec']['foreign'] and _rows(cards['Spec']) == ['specifies → arm']
    assert cards['PartSheet']['x'] == cards['Spec']['x'] + INDENT
    assert _band(view, cards['PartSheet']) == _band(view, cards['Spec']) == _band(view, cards['Body']) == 1
    assert _band(view, cards['ArmSheet']) == 0
    assert _lines(view) == [('Arm', 'Body'), ('ArmSheet', 'Arm'), ('ArmSheet', 'Spec'), ('PartSheet', 'Body'),
                            ('Spec', 'Arm')]
    assert_clean(view)


def test_the_first_category_with_a_class_of_the_view_gives_the_bands(example):
    view = graph_view(*example, ['papers'])
    cards = _cards(view)
    assert view['lead'] == 'Descriptions'
    assert [column['letter'] for column in view['columns']] == ['Q', 'M', 'D', 'Va']
    # The joint sheet is a part of the arm sheet
    assert [_band(view, cards[key]) for key in ('ArmSheet', 'JointSheet', 'FineSheet', 'Note', 'PartSheet')] == [
        0, 1, 1, 2, 3]
    assert {_band(view, cards[key]) for key in ('Arm', 'Joint', 'Angle', 'Body', 'Maker', 'Limit')} == {4}
    assert view['foreign_band'] and not view['last_band']


def test_a_class_with_two_parents_stands_below_the_first_and_has_a_line_to_the_other():
    tools = '''
    t:Base a owl:Class ; rdfs:label "base" ; rdfs:subClassOf ref:Body .
    t:Tool a owl:Class ; rdfs:label "tool" ; rdfs:subClassOf ref:Body .
    t:Clamp a owl:Class ; rdfs:label "clamp" ; rdfs:subClassOf t:Base, t:Tool .
'''
    view = graph_view(*collection(('tools', tools)), ['tools'])
    cards = _cards(view)
    assert _rows(cards['Clamp']) == ['subclass of base', 'subclass of tool']
    assert cards['Clamp']['x'] == cards['Base']['x'] + INDENT
    assert _band(view, cards['Clamp']) == _band(view, cards['Base']) == 0 and _band(view, cards['Tool']) == 1
    assert _lines(view) == [('Clamp', 'Tool')]
    assert_clean(view)


def test_cycles_of_parents_and_of_parts_are_drawn_once():
    rings = f'''
    t:Ring a owl:Class ; rdfs:label "ring" ; rdfs:subClassOf ref:Body, t:Loop .
    t:Loop a owl:Class ; rdfs:label "loop" ; rdfs:subClassOf ref:Body, t:Ring .
    t:Left a owl:Class ; rdfs:label "left" ; rdfs:subClassOf ref:Body, {some(PART_OF, 't:Right')} .
    t:Right a owl:Class ; rdfs:label "right" ; rdfs:subClassOf ref:Body, {some(PART_OF, 't:Left')} .
    t:Twist a owl:Class ; rdfs:label "twist" ; rdfs:subClassOf ref:Quality, {some('ref:inheresIn', 't:Turn')} .
    t:Turn a owl:Class ; rdfs:label "turn" ; rdfs:subClassOf ref:Quality, {some('ref:inheresIn', 't:Twist')} .
'''
    view = graph_view(*collection(('rings', rings)), ['rings'])
    cards = _cards(view)
    assert sorted(cards) == ['Left', 'Loop', 'Right', 'Ring', 'Turn', 'Twist']
    # The cycle of parents opens at its first class by label, below which the other stands
    assert cards['Ring']['x'] == cards['Loop']['x'] + INDENT
    assert [_band(view, cards[key]) for key in ('Loop', 'Ring', 'Left', 'Right')] == [0, 0, 1, 2]
    assert _band(view, cards['Turn']) == _band(view, cards['Twist']) == 3      # neither names a class of a band
    assert _lines(view) == [('Left', 'Right'), ('Loop', 'Ring'), ('Right', 'Left'), ('Turn', 'Twist'),
                            ('Twist', 'Turn')]
    assert_clean(view)


# --- The lines ---

def test_a_line_joins_a_row_to_the_card_of_the_class_that_the_row_names(view):
    # The body of the reference document has a card, so the row of each parent that names it has a line
    assert _lines(view) == [
        ('Angle', 'Joint'), ('Arm', 'Body'), ('Arm', 'Joint'), ('Arm', 'Link'), ('ArmSheet', 'Arm'),
        ('Joint', 'Arm'), ('Joint', 'Body'), ('Joint', 'Link'), ('JointSheet', 'ArmSheet'), ('JointSheet', 'Joint'),
        ('Limit', 'Angle'), ('Link', 'Arm'), ('Link', 'Body'), ('Motor', 'Body'), ('Motor', 'Joint'),
        ('PartSheet', 'Body'), ('PartSheet', 'Maker')]
    cards = _cards(view)
    line = _line(view, 'ArmSheet', 'Arm')
    # From the row on the side of the target to the height of the title of the target
    assert line['path'][0] == (cards['ArmSheet']['x'], cards['ArmSheet']['rows'][1]['y'])
    assert line['path'][-1] == (cards['Arm']['x'] + cards['Arm']['w'], cards['Arm']['y'] + 14)
    assert line['points'] == ' '.join(f'{x},{y}' for x, y in line['path'])
    assert_clean(view)


def test_a_line_across_columns_runs_in_a_strip_of_the_band_of_its_target(view):
    cards = _cards(view)
    across = [(line['source'], line['target']) for line in view['lines'] if len(line['path']) == 6]
    assert across == [('Limit', 'Angle')]
    path = _line(view, 'Limit', 'Angle')['path']
    level = path[2][1]
    assert path[3][1] == level and path[2][0] > path[3][0]
    # The limit and the angle are in one band, so the line takes the upper strip of that band
    top = view['bands'][0]
    assert top < level < min(card['y'] for card in cards.values() if _band(view, card) == 1)
    assert all(len(line['path']) == 4 for line in view['lines'] if line['source'] != 'Limit')


def test_the_lines_to_one_side_of_one_card_share_a_track(view):
    to_arm = [_line(view, source, 'Arm')['path'] for source in ('Joint', 'Link')]
    assert to_arm[0][1][0] == to_arm[1][1][0] and to_arm[0][-1] == to_arm[1][-1]
    other = _line(view, 'Arm', 'Joint')['path']
    assert other[1][0] != to_arm[0][1][0]


def test_level_ends_on_the_two_sides_of_one_gutter_move_apart():
    turns = f'''
    t:Joint a owl:Class ; rdfs:label "joint" ; rdfs:subClassOf ref:Body, {some(HAS_PART, 't:Link')} .
    t:Hinge a owl:Class ; rdfs:label "hinge" ; rdfs:subClassOf t:Joint, {some(HAS_PART, 't:Pin')} .
    t:Pin a owl:Class ; rdfs:label "pin" ; rdfs:subClassOf t:Hinge .
    t:Link a owl:Class ; rdfs:label "link" ; rdfs:subClassOf ref:Body .
    t:Spin a owl:Class ; rdfs:label "spin" ; rdfs:subClassOf ref:Quality, {some('ref:inheresIn', 't:Joint')} .
    t:Turn a owl:Class ; rdfs:label "turn" ; rdfs:subClassOf t:Spin, {some('ref:inheresIn', 't:Link')} .
    t:Sheet a owl:Class ; rdfs:label "sheet" ; rdfs:subClassOf ref:Spec .
'''
    view = graph_view(*collection(('turns', turns)), ['turns'])
    cards = _cards(view)
    assert [column['letter'] for column in view['columns']] == ['Q', 'M', 'D']
    # The turn and the hinge stand at one height, and their second rows leave into the gutter between them
    assert cards['Turn']['y'] == cards['Hinge']['y']
    level = cards['Turn']['rows'][1]['y']
    assert level == cards['Hinge']['rows'][1]['y']
    long, short = _line(view, 'Turn', 'Link')['path'], _line(view, 'Hinge', 'Pin')['path']
    assert long[1][0] > short[1][0]                 # the track of the longer line is farther right
    assert long[0][1] == level + NUDGE and short[0][1] == level - NUDGE
    spin = _line(view, 'Spin', 'Joint')['path']
    assert spin[0][1] == cards['Spin']['rows'][1]['y']
    assert_clean(view)


# --- The terms of a later version ---

def test_a_term_outside_the_version_before_is_marked(example):
    index, scheme = example
    before = frozenset(index.defined('body')[0] | index.defined('body')[1]) - {URIRef(T + 'Hinge'),
                                                                               URIRef(T + 'hasChild')}
    view = graph_view(index, scheme, ['body', 'papers'], earlier={'body': before}, source_tags=TAGS)
    cards = _cards(view)
    assert view['new'] == 2
    assert [key for key, card in cards.items() if card['new']] == ['Hinge']
    assert [tag['text'] for tag in cards['Hinge']['tags']] == ['new'] and cards['Hinge']['tags'][0]['new']
    assert [(row['prop'], row['new']) for row in cards['Joint']['rows']] == [('', False), ('part of', False),
                                                                             ('has child', True)]
    # The line of a new term comes first, so that a track it shares keeps the colour of the other lines
    assert [(line['source'], line['target']) for line in view['lines'] if line['new']] == [('Joint', 'Link')]
    assert view['lines'][0]['new'] and not any(line['new'] for line in view['lines'][1:])
    # A module without a version before has no mark
    assert not any(card['new'] for key, card in cards.items() if key.endswith('Sheet'))
    assert_clean(view)


def test_a_mark_widens_a_card(example, view):
    index, scheme = example
    marked = graph_view(index, scheme, ['body', 'papers'], earlier={'body': frozenset()}, source_tags=TAGS)
    assert marked['new'] == 8                       # six classes, and the two properties that have a row
    assert marked['width'] > view['width']
    assert_clean(marked)
