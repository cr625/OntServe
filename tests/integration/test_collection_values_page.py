"""The card of the value table on the page of an entity and the number of
values on the adaptation page, end to end on the test app
(web/ontology_routes/detail_routes.entity_detail, web/collection_values.py,
entity_detail.html, web/collection_adaptation.py and
collection_adaptation.html).

The collection is that of test_collection_adaptation_page with a value table.
Its task Task 10 states five values, of which two hold under a condition, and
its task Task 2 states one value and names Task 10. The table has the groups
Stated values, Values of the named parts and Values of the naming
specifications and four columns, of which the columns Place, Characteristic
and Condition order the rows. The documents have names of their own, since
the other test modules of the case pages store the collection under the key
physical-systems.

The rules of the table are stated by tests/unit/test_collection_values.py on
an index without a database. These tests state the card that the server
sends.
"""

import re

import pytest
from sqlalchemy import select

from services import collections as coll
from services import external_collection as ec
from tests.integration.test_collection_adaptation_page import SCHEME, SCOPE_TERMS, SCOPES
from tests.integration.test_collection_case_nesting import MORE_BANK, MORE_SCHEMA, MORE_SYSTEMS
from tests.integration.test_collection_case_pages import (
    BANK, KEY, NS, PREFIXES, REFERENCE, SCHEMA, SYSTEMS, T, _element, _main, _manifest, _tag, _text)
from tests.integration.test_collection_map_page import FINDER

PAGE = f'/collections/{KEY}/adaptation'
NAMES = ('values-reference', 'values-schema', 'values-bank', 'values-systems')
VALUE_TERMS = '''t:Stated a owl:Class ; rdfs:label "stated value"@en ; rdfs:subClassOf ref:Content .
t:Limit a owl:Class ; rdfs:label "limit"@en ; rdfs:subClassOf t:Stated .
t:Sheet a owl:Class ; rdfs:label "sheet"@en ; rdfs:subClassOf ref:Content .
t:partOf a owl:ObjectProperty ; rdfs:label "part of"@en .
t:names a owl:ObjectProperty ; rdfs:label "names part"@en .
t:under a owl:ObjectProperty ; rdfs:label "under condition"@en .
t:evidence a owl:ObjectProperty ; rdfs:label "has evidence"@en .
t:name a owl:DatatypeProperty ; rdfs:label "characteristic"@en .
t:number a owl:DatatypeProperty ; rdfs:label "number"@en .
t:unit a owl:DatatypeProperty ; rdfs:label "unit"@en .
t:place a owl:DatatypeProperty ; rdfs:label "place"@en .
'''
VALUES = '''b:sheet a owl:NamedIndividual, t:Sheet ; rdfs:label "Sheet of task 10"@en .
b:v-6 a owl:NamedIndividual, t:Stated ; rdfs:label "Task 10: voltage 6 volt"@en ; t:partOf b:task-10 ;
    t:name "voltage" ; t:number 6 ; t:unit "volt" ; t:place "item 5-1, page 3" ; t:evidence b:sheet .
b:v-12 a owl:NamedIndividual, t:Stated ; rdfs:label "Task 10: voltage 12 volt"@en ; t:partOf b:task-10 ;
    t:name "voltage" ; t:number 12 ; t:unit "volt" ; t:place "item 5-1, page 3" ; t:evidence b:sheet .
b:v-time-6 a owl:NamedIndividual, t:Stated ; rdfs:label "Task 10: time at 6 volt"@en ; t:partOf b:task-10 ;
    t:name "time" ; t:number 0.238 ; t:unit "second" ; t:under b:v-6 ; t:place "item 5-2, page 3" ;
    t:evidence b:sheet .
b:v-time-12 a owl:NamedIndividual, t:Stated ; rdfs:label "Task 10: time at 12 volt"@en ; t:partOf b:task-10 ;
    t:name "time" ; t:number 0.192 ; t:unit "second" ; t:under b:v-12 ; t:place "item 5-2, page 3" ;
    t:evidence b:sheet .
b:v-ratio a owl:NamedIndividual, t:Stated ; rdfs:label "Task 10: gear ratio"@en ; t:partOf b:task-10 ;
    t:name "gear ratio" ; t:number "1/345" ; t:place "item 10-1, page 4" ; t:evidence b:sheet .
b:task-2 t:names b:task-10 .
b:v-limit a owl:NamedIndividual, t:Limit ; rdfs:label "Task 2: lower limit"@en ; t:partOf b:task-2 ;
    t:name "lower limit" ; t:number -1.5 ; t:unit "radian" ; t:place "joint 2" .
'''


def _concept(name, key, position, label, statement, top=False):
    scheme = 'skos:topConceptOf c:values ; skos:inScheme c:values' if top else 'skos:inScheme c:values'
    return f'''c:{name} a skos:Concept ; {scheme} ; skos:notation "{key}" ; c:categoryOrder {position} ;
    rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()} of a term."@en ; {statement} .
'''


TABLE = '''c:values a skos:ConceptScheme ; rdfs:label "Stated values"@en ;
    rdfs:comment "The values that a term states."@en ; c:valueClass t:Stated ; c:valueSource t:evidence .
''' + ''.join([
    _concept('stated-group', 'stated', 1, 'Stated values', f'c:rowPath "^{T}partOf"', top=True),
    _concept('parts-group', 'parts', 2, 'Values of the named parts', f'c:rowPath "{T}names ^{T}partOf"', top=True),
    _concept('naming-group', 'naming', 3, 'Values of the naming specifications',
             f'c:rowPath "^{T}names ^{T}partOf"', top=True),
    _concept('name-column', 'name', 1, 'Characteristic', f'c:columnPath "{T}name" ; c:rowOrder 2'),
    _concept('value-column', 'value', 2, 'Value', f'c:columnPath "{T}number | {T}unit"'),
    _concept('condition-column', 'condition', 3, 'Condition',
             f'c:columnPath "{T}under {T}name | {T}under {T}number | {T}under {T}unit" ; c:rowOrder 3'),
    _concept('place-column', 'place', 4, 'Place', f'c:columnPath "{T}place" ; c:rowOrder 1'),
])


def _remove_rows():
    from web.class_hierarchy_display import _current_family
    from web.models import db, Ontology
    for row in db.session.execute(select(Ontology).where(Ontology.name.in_(NAMES))).scalars().all():
        db.session.delete(row)
    db.session.commit()
    _current_family.cache_clear()


@pytest.fixture(scope='module')
def collection(app, tmp_path_factory):
    """The collection with the value table and the scheme of the adaptation, imported once for the module."""
    from web.models import db
    src, stored = tmp_path_factory.mktemp('values-sources'), tmp_path_factory.mktemp('values-ontologies')
    iri = coll.get_config().get(KEY).collection_ontology
    sources = {'values-reference': REFERENCE, 'values-schema': SCHEMA + MORE_SCHEMA + SCOPE_TERMS + VALUE_TERMS,
               'values-bank': BANK.format(iri=iri) + MORE_BANK + SCOPES + VALUES,
               'values-systems': SYSTEMS.format(iri=iri) + MORE_SYSTEMS + FINDER + SCHEME + TABLE
               + f'<{iri}> c:caseAdaptation c:case-adaptation ; c:valueTable c:values .\n'}
    for name, body in sources.items():
        (src / f'{name}.ttl').write_text(PREFIXES + body, encoding='utf-8')
    with app.app_context():
        _remove_rows()
        results = ec.import_collection(db.session, _manifest('hub', 'Foundation', ['values-reference']),
                                       src, stored, NS, report=lambda line: None)
        results += ec.import_collection(db.session, _manifest(KEY, 'Physical Systems',
                                                              ['values-schema', 'values-bank', 'values-systems']),
                                        src, stored, NS, report=lambda line: None)
        db.session.commit()
    yield {result['name']: result for result in results}
    with app.app_context():
        _remove_rows()


def _card(client, name):
    """The card of the value table on the page of a term of the case bank."""
    main = _main(client, f'/entity/values-bank/{name}')
    start = main.rindex('<', 0, main.index('id="value-table"'))
    # The card ends where the last block of its last group ends
    return main[start:main.rindex('</details>') + len('</details>')]


def _groups(card):
    """The groups of a card in their order: the key, the number of rows and whether the group is open."""
    return [(key, int(count), bool(is_open)) for key, count, is_open in re.findall(
        r'<details class="value-group[^"]*" data-group="([\w-]+)" data-count="(\d+)"( open)?>', card)]


def _group(card, key):
    return _element(card, f'data-group="{key}"', '</details>')


def _rows(html):
    """The rows of a part of a card in their order, each with the texts of its cells."""
    return [(name, [_text(cell) for cell in re.findall(r'<td>(.*?)</td>', row, re.S)])
            for name, row in re.findall(r'<tr data-row="([^"]+)">(.*?)</tr>', html, re.S)]


@pytest.mark.integration
class TestValueCard:

    def test_the_import_stores_the_collection(self, collection):
        assert all(result['ok'] for result in collection.values()), collection

    def test_the_card_names_the_table_and_the_number_of_its_rows(self, logged_in_client, collection):
        card = _card(logged_in_client, 'task-10')
        assert _tag(card, 'id="value-table"') == {'class': 'card mb-3', 'id': 'value-table', 'data-table': 'values',
                                                  'data-count': '6'}
        heading = _element(card, '<h6', '</h6>')
        assert _text(heading + '</h6>') == 'Stated values 6'
        assert 'The values that a term states.' in _text(card)

    def test_the_groups_with_rows_in_their_order_and_the_first_one_open(self, logged_in_client, collection):
        card = _card(logged_in_client, 'task-10')
        assert _groups(card) == [('stated', 5, True), ('naming', 1, False)]
        stated = _group(card, 'stated')
        assert _text(_element(stated, '<summary', '</summary>') + '</summary>') == 'Stated values 5'
        assert 'The stated values of a term.' in _text(stated)

    def test_the_columns_in_their_order_with_their_comments(self, logged_in_client, collection):
        stated = _group(_card(logged_in_client, 'task-10'), 'stated')
        head = _element(stated, '<thead', '</thead>')
        assert re.findall(r'<th scope="col" data-column="([\w-]+)" title="([^"]+)">([^<]+)</th>', head) == [
            ('name', 'The characteristic of a term.', 'Characteristic'), ('value', 'The value of a term.', 'Value'),
            ('condition', 'The condition of a term.', 'Condition'), ('place', 'The place of a term.', 'Place')]
        assert 'Stated values of Task 10: lift the brick' in _text(_element(stated, '<caption', '</caption>'))

    def test_the_rows_in_the_order_of_their_place_their_characteristic_and_their_condition(self, logged_in_client,
                                                                                         collection):
        stated = _group(_card(logged_in_client, 'task-10'), 'stated')
        assert _rows(stated) == [
            ('v-6', ['voltage', '6 volt', '', 'item 5-1, page 3']),
            ('v-12', ['voltage', '12 volt', '', 'item 5-1, page 3']),
            ('v-time-6', ['time', '0.238 second', 'voltage 6 volt', 'item 5-2, page 3']),
            ('v-time-12', ['time', '0.192 second', 'voltage 12 volt', 'item 5-2, page 3']),
            ('v-ratio', ['gear ratio', '1/345', '', 'item 10-1, page 4'])]

    def test_the_first_cell_of_a_row_links_to_the_page_of_the_value(self, logged_in_client, collection):
        stated = _group(_card(logged_in_client, 'task-10'), 'stated')
        assert re.findall(r'<td><a href="([^"]+)">([^<]+)</a></td>', stated) == [
            (f'/entity/values-bank/{name}', text) for name, text in (
                ('v-6', 'voltage'), ('v-12', 'voltage'), ('v-time-6', 'time'), ('v-time-12', 'time'),
                ('v-ratio', 'gear ratio'))]
        page = _main(logged_in_client, '/entity/values-bank/v-time-6')
        assert 'Task 10: time at 6 volt' in _text(page) and 'id="value-table"' not in page

    def test_a_group_names_the_sources_of_its_rows_once(self, logged_in_client, collection):
        stated = _group(_card(logged_in_client, 'task-10'), 'stated')
        sources = _element(stated, 'class="small value-sources', '</p>')
        assert _text(sources) == 'has evidence Sheet of task 10'
        assert 'href="/entity/values-bank/sheet"' in sources
        assert 'class="value-block"' not in stated and _tag(stated, '<tbody') == {'data-block': '', 'data-count': '5'}

    def test_the_rows_of_another_term_are_listed_below_that_term(self, logged_in_client, collection):
        naming = _group(_card(logged_in_client, 'task-10'), 'naming')
        assert _tag(naming, '<tbody') == {'data-block': 'task-2', 'data-count': '1'}
        block = _element(naming, 'class="value-block"', '</tr>')
        assert _text(block) == 'Task 2: reach the brick 1' and 'href="/entity/values-bank/task-2"' in block
        assert 'value-sources' not in naming
        assert _rows(naming) == [('v-limit', ['lower limit', '-1.5 radian', '', 'joint 2'])]

    def test_the_page_of_a_term_that_names_a_part_has_the_values_of_the_part(self, logged_in_client, collection):
        card = _card(logged_in_client, 'task-2')
        assert _tag(card, 'id="value-table"')['data-count'] == '6'
        assert _groups(card) == [('stated', 1, True), ('parts', 5, False)]
        parts = _group(card, 'parts')
        assert _tag(parts, '<tbody') == {'data-block': 'task-10', 'data-count': '5'}
        assert [name for name, _ in _rows(parts)] == ['v-6', 'v-12', 'v-time-6', 'v-time-12', 'v-ratio']
        assert _text(_element(parts, 'class="small value-sources', '</p>')) == 'has evidence Sheet of task 10'

    def test_a_term_without_a_row_has_no_card(self, logged_in_client, collection):
        for name in ('r1', 'sheet', 'alpha'):
            page = logged_in_client.get(f'/entity/values-bank/{name}?view=standard',
                                        headers={'Accept': 'text/html', 'User-Agent': 'Mozilla/5.0'})
            assert page.status_code == 200 and 'id="value-table"' not in page.get_data(as_text=True), name

    def test_the_style_rules_of_the_table_are_on_a_page_with_a_card_alone(self, logged_in_client, collection):
        """A page without a card has the text that it had before the table, so the stored copies of
        the ProEthica pages hold (tests/integration/test_golden_proethica_pages.py)."""
        headers = {'Accept': 'text/html', 'User-Agent': 'Mozilla/5.0'}
        with_card = logged_in_client.get('/entity/values-bank/task-10?view=standard', headers=headers)
        without = logged_in_client.get('/entity/values-bank/alpha?view=standard', headers=headers)
        assert '.value-rows' in with_card.get_data(as_text=True)
        assert '.value-rows' not in without.get_data(as_text=True)
        assert 'value-group' not in without.get_data(as_text=True)


@pytest.mark.integration
class TestAdaptationPage:

    def test_a_component_with_values_has_their_number_and_a_link_to_its_card(self, logged_in_client, collection):
        main = _main(logged_in_client, f'{PAGE}?case=values-bank.alpha')
        row = _element(main, 'data-component="values-bank.task-10"', '</tr>')
        held = _element(row, 'class="small ca-values"', '</div>')
        assert _tag(held, 'class="small ca-values"')['data-values'] == '6'
        assert _text(held) == 'Stated values 6'
        assert 'href="/entity/values-bank/task-10#value-table"' in held

    def test_a_component_without_values_has_no_number(self, logged_in_client, collection):
        main = _main(logged_in_client, f'{PAGE}?case=values-bank.alpha')
        assert len(re.findall(r'class="small ca-values"', main)) == 1
        assert 'ca-values' not in _element(main, 'data-component="values-bank.r1"', '</tr>')
