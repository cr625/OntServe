"""Unit tests for web.collection_values, which builds the table of the values
of an entity from an RDF index without a database.

The collection of the tests has the documents of test_collection_cases with a
schema and a bank of its own. The part specification Servo S1 states ten
values, and the specification Robot arm design names the servo and has the
elements Joint 2 and Joint 10, of which the first names the servo as well.
One value is a part of the servo and of Joint 2, and one is a part of both
joints. The value table has four groups, which are declared in another order
than their positions, and five columns, of which the columns Place,
Characteristic and Condition order the rows.
"""

import logging

import pytest
from rdflib import URIRef

import web.collection_values as cv
from tests.unit.test_collection_cases import B, COLLECTION, T, collection
from web.collection_cases import Step
from web.collection_values import value_count, value_table, values_view

TABLE = ' ;\n    c:valueTable c:values'
SCHEMA = '''
    t:Spec a owl:Class ; rdfs:label "specification" ; rdfs:subClassOf ref:Content .
    t:PartSpec a owl:Class ; rdfs:label "part specification" ; rdfs:subClassOf t:Spec .
    t:Stated a owl:Class ; rdfs:label "stated value" ; rdfs:subClassOf ref:Content .
    t:Limit a owl:Class ; rdfs:label "limit" ; rdfs:subClassOf t:Stated .
    t:Sheet a owl:Class ; rdfs:label "sheet" ; rdfs:subClassOf ref:Content .
    t:Material a owl:Class ; rdfs:label "material" ; rdfs:subClassOf ref:Content .
    t:partOf a owl:ObjectProperty ; rdfs:label "part of" .
    t:names a owl:ObjectProperty ; rdfs:label "names part" .
    t:under a owl:ObjectProperty ; rdfs:label "under condition" .
    t:made a owl:ObjectProperty ; rdfs:label "made of" .
    t:evidence a owl:ObjectProperty ; rdfs:label "has evidence" .
    t:name a owl:DatatypeProperty ; rdfs:label "characteristic" .
    t:number a owl:DatatypeProperty ; rdfs:label "number" .
    t:unit a owl:DatatypeProperty ; rdfs:label "unit" .
    t:place a owl:DatatypeProperty ; rdfs:label "place" .
'''
BANK = '''
    b:sheet-1 a owl:NamedIndividual, t:Sheet ; rdfs:label "Sheet of the servo" .
    b:sheet-2 a owl:NamedIndividual, t:Sheet ; rdfs:label "Drawing of the servo" .
    b:steel a owl:NamedIndividual, t:Material ; rdfs:label "Steel" .
    b:brass a owl:NamedIndividual, t:Material ; rdfs:label "Brass" .

    b:servo a owl:NamedIndividual, t:PartSpec ; rdfs:label "Servo S1" .
    b:spare a owl:NamedIndividual, t:PartSpec ; rdfs:label "Servo S2" .
    b:arm a owl:NamedIndividual, t:Spec ; rdfs:label "Robot arm design" ; t:names b:servo .
    b:joint-2 a owl:NamedIndividual, t:Spec ; rdfs:label "Joint 2" ; t:partOf b:arm ; t:names b:servo .
    b:joint-10 a owl:NamedIndividual, t:Spec ; rdfs:label "Joint 10" ; t:partOf b:arm .
    b:note a owl:NamedIndividual, t:Sheet ; rdfs:label "A note on the arm" ; t:partOf b:arm .

    b:v-6 a owl:NamedIndividual, t:Stated ; rdfs:label "S1: operating voltage = 6 volt" ; t:partOf b:servo ;
        t:name "operating voltage" ; t:number 6 ; t:unit "volt" ; t:place "item 5-1, page 3" ;
        t:evidence b:sheet-1 .
    b:v-12 a owl:NamedIndividual, t:Stated ; rdfs:label "S1: operating voltage = 12 volt" ; t:partOf b:servo ;
        t:name "operating voltage" ; t:number 12 ; t:unit "volt" ; t:place "item 5-1, page 3" ;
        t:evidence b:sheet-1 .
    b:v-time-6 a owl:NamedIndividual, t:Stated ; rdfs:label "S1: no load time at 6 volt" ; t:partOf b:servo ;
        t:name "no load time" ; t:number 0.238 ; t:unit "second" ; t:under b:v-6 ;
        t:place "item 5-2, page 3" ; t:evidence b:sheet-1 .
    b:v-time-12 a owl:NamedIndividual, t:Stated ; rdfs:label "S1: no load time at 12 volt" ; t:partOf b:servo ;
        t:name "no load time" ; t:number 0.192 ; t:unit "second" ; t:under b:v-12 ;
        t:place "item 5-2, page 3" ; t:evidence b:sheet-1 .
    b:v-torque-6 a owl:NamedIndividual, t:Stated ; rdfs:label "S1: stall torque at 6 volt" ; t:partOf b:servo ;
        t:name "stall torque" ; t:number 2.5 ; t:unit "newton metre" ; t:under b:v-6 ;
        t:place "item 5-4, page 3" ; t:evidence b:sheet-1 .
    b:v-torque-12 a owl:NamedIndividual, t:Stated ; rdfs:label "S1: stall torque at 12 volt" ; t:partOf b:servo ;
        t:name "stall torque" ; t:number 10.0 ; t:unit "newton metre" ; t:under b:v-12 ;
        t:place "item 5-4, page 3" ; t:evidence b:sheet-1 .
    b:v-size a owl:NamedIndividual, t:Stated ; rdfs:label "S1: size" ; t:partOf b:servo ;
        t:name "size" ; t:number "45x25", "45x9" ; t:unit "millimetre" ; t:place "item 6-1, page 4" ;
        t:evidence b:sheet-1, b:sheet-2 .
    b:v-gears a owl:NamedIndividual, t:Stated ; rdfs:label "S1: gear material" ; t:partOf b:servo ;
        t:name "gear material" ; t:made b:steel, b:brass ; t:place "item 6-4, page 4" ; t:evidence b:sheet-1 .
    b:v-shared a owl:NamedIndividual, t:Stated ; rdfs:label "S1 in joint 2: horn" ; t:partOf b:servo, b:joint-2 ;
        t:name "horn" ; t:number "25T" ; t:place "item 6-9, page 4" .
    b:v-ratio a owl:NamedIndividual, t:Stated ; rdfs:label "S1: gear ratio" ; t:partOf b:servo ;
        t:name "gear ratio" ; t:number "1/345" ; t:place "item 10-1, page 4" ; t:evidence b:sheet-1 .

    b:v-j2-lower a owl:NamedIndividual, t:Limit ; rdfs:label "Joint 2: lower limit" ; t:partOf b:joint-2 ;
        t:name "lower limit" ; t:number -1.5 ; t:unit "radian" ; t:place "joint 2" .
    b:v-j2-upper a owl:NamedIndividual, t:Limit ; rdfs:label "Joint 2: upper limit" ; t:partOf b:joint-2 ;
        t:name "upper limit" ; t:number 1.5 ; t:unit "radian" ; t:place "joint 2" .
    b:v-j10-lower a owl:NamedIndividual, t:Limit ; rdfs:label "Joint 10: lower limit" ; t:partOf b:joint-10 ;
        t:name "lower limit" ; t:number -3 ; t:unit "radian" ; t:place "joint 10" .
    b:v-both a owl:NamedIndividual, t:Stated ; rdfs:label "Joints: damping" ; t:partOf b:joint-2, b:joint-10 ;
        t:name "damping" ; t:number 0.6 ; t:place "default class" .
    b:v-mass a owl:NamedIndividual, t:Stated ; rdfs:label "Arm: mass" ; t:partOf b:arm ;
        t:name "mass" ; t:number 0.9 ; t:unit "kilogram" ; t:place "body base" .
'''
SCHEME = '''
    c:values a skos:ConceptScheme ; rdfs:label "Stated values"@en ;
        rdfs:comment "The values that a specification states."@en ;
        c:valueClass t:Stated ; c:valueSource t:evidence .'''


def group(name, key, position, label, paths, extra=''):
    listed = ', '.join(f'"{path}"' for path in paths)
    notation = f' skos:notation "{key}" ;' if key is not None else ''
    order = f' c:categoryOrder {position} ;' if position is not None else ''
    return f'''
    c:{name} a skos:Concept ; skos:topConceptOf c:values ; skos:inScheme c:values ;{notation}{order}
        rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()} of an entity."@en ;
        c:rowPath {listed}{extra} .'''


def column(name, key, position, label, text, extra=''):
    notation = f' skos:notation "{key}" ;' if key is not None else ''
    order = f' c:categoryOrder {position} ;' if position is not None else ''
    return f'''
    c:{name} a skos:Concept ; skos:inScheme c:values ;{notation}{order}
        rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()} of a value."@en ;
        c:columnPath "{text}"{extra} .'''


def second(name):
    """A second scheme of a value table with one group and one column."""
    return f'''
    c:{name} a skos:ConceptScheme ; rdfs:label "Other values"@en ; c:valueClass t:Stated .
    c:{name}-group a skos:Concept ; skos:topConceptOf c:{name} ; skos:notation "all" ; rdfs:label "All"@en ;
        c:rowPath "^{T}partOf" .
    c:{name}-column a skos:Concept ; skos:inScheme c:{name} ; skos:notation "name" ; rdfs:label "Name"@en ;
        c:columnPath "{T}name" .'''


PART_OF, NAMES = T + 'partOf', T + 'names'
STATED = group('stated-group', 'stated', 1, 'Stated values', ['^' + PART_OF])
ELEMENTS = group('elements-group', 'elements', 2, 'Values of the elements', [f'^{PART_OF} ^{PART_OF}'])
PARTS = group('parts-group', 'parts', 3, 'Values of the named parts', [f'{NAMES} ^{PART_OF}'])
NAMING = group('naming-group', 'naming', 4, 'Values of the naming specifications', [f'^{NAMES} ^{PART_OF}'])
GROUPS = ELEMENTS + NAMING + STATED + PARTS
NAME = column('name-column', 'name', 1, 'Characteristic', T + 'name', ' ; c:rowOrder 2')
VALUE = column('value-column', 'value', 2, 'Value', f'{T}number | {T}unit')
CONDITION = column('condition-column', 'condition', 3, 'Condition',
                   f'{T}under {T}name | {T}under {T}number | {T}under {T}unit', ' ; c:rowOrder 3')
MATERIAL = column('material-column', 'material', 4, 'Material', T + 'made')
PLACE = column('place-column', 'place', 5, 'Place', T + 'place', ' ; c:rowOrder 1')
COLUMNS = PLACE + MATERIAL + NAME + CONDITION + VALUE
C = COLLECTION + '#'
NO_SOURCE = SCHEME.replace(' ; c:valueSource t:evidence', '')
NO_CLASS = SCHEME.replace(' c:valueClass t:Stated ;', '')


def valued(declared=SCHEME + GROUPS + COLUMNS, header=TABLE, bank=BANK):
    return collection(declared, header=header, bank=bank, schema=SCHEMA)


@pytest.fixture(scope='module')
def index():
    return valued()


@pytest.fixture(scope='module')
def declared(index):
    return value_table(index, COLLECTION)


def view_of(index, declared, name):
    return values_view(index, declared, B + name)


def group_of(view, name):
    return next(entry for entry in view['groups'] if entry['key'] == name)


def rows(block):
    return [row['term']['fragment'] for row in block['rows']]


def texts(row):
    return [cell['text'] for cell in row['cells']]


def warnings(caplog):
    return [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]


# --- Declarations ---

def test_the_table_with_its_class_its_source_and_the_order_of_its_rows(declared):
    assert (declared.ontology, declared.iri, declared.key) == (COLLECTION, C + 'values', 'values')
    assert (declared.label, declared.comment) == ('Stated values', 'The values that a specification states.')
    assert (declared.row_class, declared.source) == (T + 'Stated', T + 'evidence')
    assert [(c.key, c.order) for c in declared.columns] == [('name', 2), ('value', None), ('condition', 3),
                                                            ('material', None), ('place', 1)]
    assert [declared.columns[number].key for number in declared.order] == ['place', 'name', 'condition', 'value',
                                                                           'material']


def test_the_groups_and_the_columns_in_the_order_of_their_positions(declared):
    assert [g.key for g in declared.groups] == ['stated', 'elements', 'parts', 'naming']
    assert [c.key for c in declared.columns] == ['name', 'value', 'condition', 'material', 'place']
    naming = declared.groups[3]
    assert (naming.iri, naming.label, naming.comment) == (
        C + 'naming-group', 'Values of the naming specifications',
        'The values of the naming specifications of an entity.')
    assert naming.paths == ((Step(NAMES, True), Step(PART_OF, True)),)
    value = declared.columns[1]
    assert (value.iri, value.label, value.comment) == (C + 'value-column', 'Value', 'The value of a value.')


def test_the_paths_of_a_column_in_the_order_of_its_text(declared):
    assert declared.columns[2].paths == ((Step(T + 'under', False), Step(T + 'name', False)),
                                         (Step(T + 'under', False), Step(T + 'number', False)),
                                         (Step(T + 'under', False), Step(T + 'unit', False)))
    assert declared.columns[0].paths == ((Step(T + 'name', False),),)


def test_the_paths_of_a_group_from_the_shortest_on():
    both = group('stated-group', 'stated', 1, 'Stated values', [f'^{PART_OF} ^{PART_OF}', '^' + PART_OF])
    table = value_table(valued(SCHEME + both + COLUMNS), COLLECTION)
    assert table.groups[0].paths == ((Step(PART_OF, True),), (Step(PART_OF, True), Step(PART_OF, True)))


def test_a_group_or_a_column_without_a_position_comes_last_and_one_without_a_notation_has_its_fragment():
    late = group('added', None, None, 'Added values', [NAMES])
    plain = column('number', None, None, 'Number', T + 'number')
    table = value_table(valued(SCHEME + GROUPS + late + COLUMNS + plain), COLLECTION)
    assert [g.key for g in table.groups] == ['stated', 'elements', 'parts', 'naming', 'added']
    assert [c.key for c in table.columns] == ['name', 'value', 'condition', 'material', 'place', 'number']


def test_groups_and_columns_with_one_position_are_in_the_order_of_their_labels():
    groups = ''.join(group(name, name, 1, label, [NAMES])
                     for name, label in (('g-b', 'Values 10'), ('g-a', 'Values 2'), ('g-c', 'More values')))
    columns = ''.join(column(name, name, 1, label, T + 'name')
                      for name, label in (('c-b', 'Number 10'), ('c-a', 'Number 2')))
    table = value_table(valued(SCHEME + groups + columns), COLLECTION)
    assert [g.key for g in table.groups] == ['g-c', 'g-a', 'g-b']
    assert [c.key for c in table.columns] == ['c-a', 'c-b']


def test_a_collection_whose_header_names_no_table_has_none(caplog):
    with caplog.at_level(logging.WARNING, logger=cv.logger.name):
        assert value_table(valued(header=''), COLLECTION) is None
    assert warnings(caplog) == []
    assert value_table(None, COLLECTION) is None
    assert value_table(valued(), None) is None and value_table(valued(), '') is None


def test_the_table_is_read_once_for_an_index(index, declared):
    assert value_table(index, COLLECTION) is declared
    assert index.derived[('value table', COLLECTION)] is declared


@pytest.mark.parametrize('name, first', [('a-values', 'a-values'), ('x-values', 'values')])
def test_of_two_tables_that_the_header_names_the_first_in_the_order_of_the_iris_counts(name, first):
    index = valued(SCHEME + GROUPS + COLUMNS + second(name), header=f'{TABLE}, c:{name}')
    table = value_table(index, COLLECTION)
    assert table.key == first
    assert [g.key for g in table.groups] == (['all'] if first == name else ['stated', 'elements', 'parts', 'naming'])


def test_a_table_whose_columns_state_no_position_is_ordered_by_its_columns_in_their_order():
    columns = COLUMNS.replace(' ; c:rowOrder 1', '').replace(' ; c:rowOrder 2', '').replace(' ; c:rowOrder 3', '')
    assert 'rowOrder' not in columns
    table = value_table(valued(SCHEME + GROUPS + columns), COLLECTION)
    assert table.order == (0, 1, 2, 3, 4) and {c.order for c in table.columns} == {None}


def test_two_columns_with_one_position_are_in_the_order_of_the_columns():
    columns = COLUMNS.replace(' ; c:rowOrder 3', ' ; c:rowOrder 1')
    table = value_table(valued(SCHEME + GROUPS + columns), COLLECTION)
    assert [table.columns[number].key for number in table.order] == ['condition', 'place', 'name', 'value',
                                                                     'material']


def test_a_position_that_is_no_integer_is_none_and_of_two_positions_the_smaller_counts():
    columns = (COLUMNS.replace(' ; c:rowOrder 3', ' ; c:rowOrder "first", true, 2.5')
               .replace(' ; c:rowOrder 2', ' ; c:rowOrder 7, 4'))
    table = value_table(valued(SCHEME + GROUPS + columns), COLLECTION)
    assert [(c.key, c.order) for c in table.columns] == [('name', 4), ('value', None), ('condition', None),
                                                         ('material', None), ('place', 1)]
    assert [table.columns[number].key for number in table.order] == ['place', 'name', 'value', 'condition',
                                                                     'material']


def test_a_table_without_a_source_relation_names_none():
    assert 'valueSource' not in NO_SOURCE and 'valueClass' not in NO_CLASS
    table = value_table(valued(NO_SOURCE + GROUPS + COLUMNS), COLLECTION)
    assert table.source is None


FAULTS = {
    'a group with a key that is no key': (
        group('upper', 'Upper', 5, 'Upper values', [NAMES]), '',
        f"Value table: the group {C}upper is left out, since its key 'Upper' is not a key of a group"),
    'a group with the key of an earlier group': (
        group('second', 'stated', 5, 'Second values', [NAMES]), '',
        f"Value table: the group {C}second is left out, since an earlier group has the key 'stated'"),
    'a group without a readable path': (
        group('pathless', 'pathless', 5, 'Pathless values', ['part of', 'names']), '',
        f'Value table: the group {C}pathless is left out, since it has no readable path'),
    'a column with a key that is no key': (
        '', column('upper', 'Upper', 6, 'Upper', T + 'name'),
        f"Value table: the column {C}upper is left out, since its key 'Upper' is not a key of a column"),
    'a column with the key of an earlier column': (
        '', column('second', 'name', 6, 'Second', T + 'name'),
        f"Value table: the column {C}second is left out, since an earlier column has the key 'name'"),
    'a column with two texts of paths': (
        '', column('double', 'double', 6, 'Double', T + 'name', f' ; c:columnPath "{T}unit"'),
        f'Value table: the column {C}double is left out, since it does not state one text of readable paths'),
    'a column with a text in which one path is not readable': (
        '', column('partly', 'partly', 6, 'Partly', f'{T}name | unit'),
        f'Value table: the column {C}partly is left out, since it does not state one text of readable paths'),
    'a column with a text that ends with a bar': (
        '', column('open', 'open', 6, 'Open', f'{T}name |'),
        f'Value table: the column {C}open is left out, since it does not state one text of readable paths'),
}


@pytest.mark.parametrize('fault', sorted(FAULTS))
def test_a_group_or_a_column_with_a_fault_is_left_out_and_logged(fault, caplog):
    more_groups, more_columns, message = FAULTS[fault]
    with caplog.at_level(logging.WARNING, logger=cv.logger.name):
        table = value_table(valued(SCHEME + GROUPS + more_groups + COLUMNS + more_columns), COLLECTION)
    assert [g.key for g in table.groups] == ['stated', 'elements', 'parts', 'naming']
    assert [c.key for c in table.columns] == ['name', 'value', 'condition', 'material', 'place']
    assert warnings(caplog) == [message]


def test_a_group_and_a_column_can_have_one_key(caplog):
    with caplog.at_level(logging.WARNING, logger=cv.logger.name):
        table = value_table(valued(SCHEME + GROUPS + COLUMNS + column('stated', 'stated', 6, 'Stated', T + 'name')),
                            COLLECTION)
    assert [c.key for c in table.columns][-1] == 'stated' and warnings(caplog) == []


def test_a_column_without_a_path_is_left_out(caplog):
    bare = column('bare', 'bare', 6, 'Bare', T + 'name').replace(f' ;\n        c:columnPath "{T}name"', '')
    assert 'columnPath' not in bare
    with caplog.at_level(logging.WARNING, logger=cv.logger.name):
        table = value_table(valued(SCHEME + GROUPS + COLUMNS + bare), COLLECTION)
    assert [c.key for c in table.columns] == ['name', 'value', 'condition', 'material', 'place']
    assert warnings(caplog) == [
        f'Value table: the column {C}bare is left out, since it does not state one text of readable paths']


SCHEME_FAULTS = {
    'a scheme that names no class of the rows': (
        NO_CLASS + GROUPS + COLUMNS,
        [f'Value table: the scheme {C}values is left out, since it names no class of the rows']),
    'a scheme without a group': (
        SCHEME + COLUMNS, [f'Value table: the scheme {C}values is left out, since it has no readable group']),
    'a scheme without a column': (
        SCHEME + GROUPS, [f'Value table: the scheme {C}values is left out, since it has no readable column']),
    'a scheme whose one group has a fault': (
        SCHEME + group('upper', 'Upper', 1, 'Upper values', [NAMES]) + COLUMNS,
        [f"Value table: the group {C}upper is left out, since its key 'Upper' is not a key of a group",
         f'Value table: the scheme {C}values is left out, since it has no readable group']),
}


@pytest.mark.parametrize('fault', sorted(SCHEME_FAULTS))
def test_a_scheme_with_a_fault_gives_no_table_and_is_logged(fault, caplog):
    stated, messages = SCHEME_FAULTS[fault]
    with caplog.at_level(logging.WARNING, logger=cv.logger.name):
        assert value_table(valued(stated), COLLECTION) is None
    assert warnings(caplog) == messages


def test_a_top_concept_that_the_scheme_names_is_a_group():
    named = (STATED.replace(' skos:topConceptOf c:values ; skos:inScheme c:values ;', '')
             + '\n    c:values skos:hasTopConcept c:stated-group .')
    assert 'topConceptOf' not in named
    table = value_table(valued(SCHEME + named + COLUMNS), COLLECTION)
    assert [g.key for g in table.groups] == ['stated'] and len(table.columns) == 5


# --- Rows ---

def test_the_values_of_a_part_in_the_order_of_their_place(index, declared):
    view = view_of(index, declared, 'servo')
    stated = group_of(view, 'stated')
    assert (stated['label'], stated['comment'], stated['count']) == ('Stated values',
                                                                     'The stated values of an entity.', 10)
    assert len(stated['blocks']) == 1
    block = stated['blocks'][0]
    assert block['term'] is None and block['count'] == 10
    assert rows(block) == ['v-6', 'v-12', 'v-time-6', 'v-time-12', 'v-torque-6', 'v-torque-12', 'v-size',
                           'v-gears', 'v-shared', 'v-ratio']


def test_rows_at_one_place_with_one_characteristic_follow_their_condition_before_their_value(index, declared):
    block = group_of(view_of(index, declared, 'servo'), 'stated')['blocks'][0]
    assert [texts(row)[1:3] for row in block['rows'][2:4]] == [['0.238 second', 'operating voltage 6 volt'],
                                                               ['0.192 second', 'operating voltage 12 volt']]
    columns = COLUMNS.replace(' ; c:rowOrder 3', '')
    other = valued(SCHEME + GROUPS + columns)
    block = values_view(other, value_table(other, COLLECTION), B + 'servo')['groups'][0]['blocks'][0]
    assert rows(block)[2:4] == ['v-time-12', 'v-time-6']


def test_a_view_names_the_table_its_columns_and_its_number_of_rows(index, declared):
    view = view_of(index, declared, 'servo')
    assert (view['key'], view['label'], view['comment']) == ('values', 'Stated values',
                                                             'The values that a specification states.')
    assert view['source_label'] == 'has evidence'
    assert view['columns'] == [
        {'key': 'name', 'label': 'Characteristic', 'comment': 'The characteristic of a value.'},
        {'key': 'value', 'label': 'Value', 'comment': 'The value of a value.'},
        {'key': 'condition', 'label': 'Condition', 'comment': 'The condition of a value.'},
        {'key': 'material', 'label': 'Material', 'comment': 'The material of a value.'},
        {'key': 'place', 'label': 'Place', 'comment': 'The place of a value.'}]
    assert [(g['key'], g['count']) for g in view['groups']] == [('stated', 10), ('naming', 4)]
    assert view['total'] == 14 == value_count(index, declared, B + 'servo')


def test_a_row_links_to_its_page(index, declared):
    row = group_of(view_of(index, declared, 'servo'), 'stated')['blocks'][0]['rows'][4]
    assert row['term'] == {'label': 'S1: stall torque at 6 volt', 'ontology': 'cases-bank',
                           'fragment': 'v-torque-6', 'external': None, 'iri': B + 'v-torque-6', 'reference': False}


def test_a_cell_has_the_ends_of_its_paths_in_their_order(index, declared):
    block = group_of(view_of(index, declared, 'servo'), 'stated')['blocks'][0]
    by_name = {row['term']['fragment']: row for row in block['rows']}
    assert texts(by_name['v-torque-6']) == ['stall torque', '2.5 newton metre', 'operating voltage 6 volt', '',
                                            'item 5-4, page 3']
    assert texts(by_name['v-torque-12']) == ['stall torque', '10.0 newton metre', 'operating voltage 12 volt', '',
                                             'item 5-4, page 3']
    assert texts(by_name['v-ratio']) == ['gear ratio', '1/345', '', '', 'item 10-1, page 4']
    value = by_name['v-torque-6']['cells'][1]
    assert value['parts'] == [{'text': '2.5', 'term': None}, {'text': 'newton metre', 'term': None}]
    assert by_name['v-ratio']['cells'][2] == {'text': '', 'parts': []}


def test_the_ends_of_one_path_are_in_the_natural_order_and_a_term_has_its_link(index, declared):
    block = group_of(view_of(index, declared, 'servo'), 'stated')['blocks'][0]
    by_name = {row['term']['fragment']: row for row in block['rows']}
    assert by_name['v-size']['cells'][1]['text'] == '45x9 45x25 millimetre'
    material = by_name['v-gears']['cells'][3]
    assert material['text'] == 'Brass Steel'
    assert [(part['text'], part['term']['fragment'], part['term']['ontology']) for part in material['parts']] == [
        ('Brass', 'brass', 'cases-bank'), ('Steel', 'steel', 'cases-bank')]


def test_the_sources_of_a_block_in_the_order_of_their_labels(index, declared):
    block = group_of(view_of(index, declared, 'servo'), 'stated')['blocks'][0]
    assert [(source['label'], source['fragment']) for source in block['sources']] == [
        ('Drawing of the servo', 'sheet-2'), ('Sheet of the servo', 'sheet-1')]
    arm = group_of(view_of(index, declared, 'arm'), 'elements')
    assert [block['sources'] for block in arm['blocks']] == [[], []]


def test_a_group_has_the_sources_that_the_rows_below_each_of_its_terms_share(index, declared):
    stated = group_of(view_of(index, declared, 'servo'), 'stated')
    assert [source['fragment'] for source in stated['sources']] == ['sheet-2', 'sheet-1']
    assert group_of(view_of(index, declared, 'arm'), 'elements')['sources'] == []
    shared = valued(bank=BANK + '\n    b:v-j2-upper t:evidence b:sheet-2 .\n    b:v-j10-lower t:evidence b:sheet-2 .')
    elements = group_of(values_view(shared, value_table(shared, COLLECTION), B + 'arm'), 'elements')
    assert [[source['fragment'] for source in block['sources']] for block in elements['blocks']] == [
        ['sheet-2'], ['sheet-2']]
    assert [source['fragment'] for source in elements['sources']] == ['sheet-2']
    differing = valued(bank=BANK + '\n    b:v-j2-upper t:evidence b:sheet-2 .')
    elements = group_of(values_view(differing, value_table(differing, COLLECTION), B + 'arm'), 'elements')
    assert [[source['fragment'] for source in block['sources']] for block in elements['blocks']] == [['sheet-2'], []]
    assert elements['sources'] == []


def test_the_rows_of_a_group_are_listed_by_the_term_that_states_them(index, declared):
    elements = group_of(view_of(index, declared, 'arm'), 'elements')
    assert [(block['term']['label'], block['term']['fragment'], block['count']) for block in elements['blocks']] == [
        ('Joint 2', 'joint-2', 4), ('Joint 10', 'joint-10', 2)]
    assert [rows(block) for block in elements['blocks']] == [
        ['v-both', 'v-shared', 'v-j2-lower', 'v-j2-upper'], ['v-both', 'v-j10-lower']]


def test_a_row_that_two_terms_state_is_listed_below_each_and_counted_once(index, declared):
    view = view_of(index, declared, 'arm')
    elements = group_of(view, 'elements')
    assert sum(block['count'] for block in elements['blocks']) == 6 and elements['count'] == 5
    assert [(g['key'], g['count']) for g in view['groups']] == [('stated', 1), ('elements', 5), ('parts', 9)]
    assert view['total'] == 15 == value_count(index, declared, B + 'arm')


def test_a_row_belongs_to_the_first_group_that_gives_it(index, declared):
    arm = view_of(index, declared, 'arm')
    assert 'v-shared' in rows(group_of(arm, 'elements')['blocks'][0])
    named = group_of(arm, 'parts')['blocks']
    assert [block['term']['fragment'] for block in named] == ['servo']
    assert rows(named[0]) == ['v-6', 'v-12', 'v-time-6', 'v-time-12', 'v-torque-6', 'v-torque-12', 'v-size',
                              'v-gears', 'v-ratio']
    joint = view_of(index, declared, 'joint-2')
    assert rows(group_of(joint, 'stated')['blocks'][0]) == ['v-both', 'v-shared', 'v-j2-lower', 'v-j2-upper']
    assert 'v-shared' not in rows(group_of(joint, 'parts')['blocks'][0])
    assert [(g['key'], g['count']) for g in joint['groups']] == [('stated', 4), ('parts', 9)]


def test_the_values_of_the_specifications_that_name_a_part(index, declared):
    naming = group_of(view_of(index, declared, 'servo'), 'naming')
    assert [(block['term']['label'], rows(block)) for block in naming['blocks']] == [
        ('Joint 2', ['v-both', 'v-j2-lower', 'v-j2-upper']), ('Robot arm design', ['v-mass'])]


def test_an_individual_of_a_class_below_the_class_of_the_rows_is_a_row_and_another_end_is_none(index, declared):
    stated = group_of(view_of(index, declared, 'arm'), 'stated')
    assert [(block['term'], rows(block)) for block in stated['blocks']] == [(None, ['v-mass'])]
    assert rows(group_of(view_of(index, declared, 'joint-10'), 'stated')['blocks'][0]) == ['v-both', 'v-j10-lower']


def test_the_entity_of_the_page_comes_before_the_other_terms_of_a_group():
    both = group('stated-group', 'stated', 1, 'Stated values', ['^' + PART_OF, f'^{PART_OF} ^{PART_OF}'])
    index = valued(SCHEME + both + COLUMNS)
    view = values_view(index, value_table(index, COLLECTION), B + 'arm')
    assert [block['term'] and block['term']['label'] for block in view['groups'][0]['blocks']] == [
        None, 'Joint 2', 'Joint 10']
    assert view['total'] == 6


def test_rows_with_the_same_texts_in_the_ordering_columns_follow_the_other_columns_and_then_their_iris():
    bank = BANK + '''
    b:v-twin-b a owl:NamedIndividual, t:Stated ; rdfs:label "Twin B" ; t:partOf b:spare ; t:name "twin" ;
        t:place "item 1" .
    b:v-twin-a a owl:NamedIndividual, t:Stated ; rdfs:label "Twin A" ; t:partOf b:spare ; t:name "twin" ;
        t:place "item 1" .
    b:v-first a owl:NamedIndividual, t:Stated ; rdfs:label "First" ; t:partOf b:spare ; t:name "alpha" ;
        t:place "item 1" .
    b:v-upper a owl:NamedIndividual, t:Stated ; rdfs:label "Upper" ; t:partOf b:spare ; t:name "Beta" ;
        t:place "Item 1" .
'''
    index = valued(bank=bank)
    block = values_view(index, value_table(index, COLLECTION), B + 'spare')['groups'][0]['blocks'][0]
    assert rows(block) == ['v-first', 'v-upper', 'v-twin-a', 'v-twin-b']


def test_a_table_without_a_source_relation_lists_no_sources():
    index = valued(NO_SOURCE + GROUPS + COLUMNS)
    view = values_view(index, value_table(index, COLLECTION), B + 'servo')
    assert view['source_label'] is None
    assert [block['sources'] for group in view['groups'] for block in group['blocks']] == [[], [], []]


def test_an_entity_without_a_row_has_no_table(index, declared):
    for name in ('spare', 'v-torque-6', 'sheet-1', 'absent'):
        assert view_of(index, declared, name) is None
        assert value_count(index, declared, B + name) == 0


def test_no_index_or_no_table_gives_no_view(index, declared):
    assert values_view(None, declared, B + 'servo') is None and values_view(index, None, B + 'servo') is None
    assert value_count(None, declared, B + 'servo') == 0 and value_count(index, None, B + 'servo') == 0


def test_the_natural_order_counts_a_run_of_digits_as_a_number():
    ordered = sorted(['item 10-1', 'Item 5-4', 'item 5-10', 'item 5-9', '2.5 volt', '10 volt', ''], key=cv._natural)
    assert ordered == ['', '2.5 volt', '10 volt', 'Item 5-4', 'item 5-9', 'item 5-10', 'item 10-1']


def test_a_row_is_an_individual_of_the_class_of_the_rows_or_of_a_class_below_it(index, declared):
    assert cv._is_row(index, declared, URIRef(B + 'v-j2-lower')) and cv._is_row(index, declared, URIRef(B + 'v-6'))
    assert not cv._is_row(index, declared, URIRef(B + 'joint-2'))
    assert not cv._is_row(index, declared, URIRef(B + 'absent'))
