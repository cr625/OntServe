"""Unit tests for web.collection_map, which builds the case map of a collection
from the declarations and the table of the cases of web.collection_cases
without a database.

The tests use the collection ``nested`` of test_collection_cases. Its case
Omega task lists the cases Gamma approach, Alpha pickup and Beta closure as
its unit cases and the case Delta review as its reviewed run, the case Beta
closure states that it was derived from the case Alpha pickup, and the case
Epsilon approach has no case above it. The order of its cases is Epsilon
approach, Omega task, Gamma approach, Alpha pickup, Beta closure and Delta
review, so these are the numbers 0 to 5 of the map without a selection. The
tests of the finder add the statements of ``FINDER`` to the collection
ontology, which make the facets Design and Task the fields of the finder.
"""

import json

import pytest

import web.collection_map as cm
from tests.unit.test_collection_cases import (
    COLLECTION, NESTED, NESTED_BANK, NESTED_FACETS, T, collection, key, nested_collection, section)
from web.collection_cases import declarations
from web.collection_map import map_data, map_view

FINDER = '''
    c:design-facet c:facetFinder 1 ; c:finderLead "I have"@en .
    c:task-facet c:facetFinder 2 ; c:finderLead "and I want to"@en .
'''
EPSILON, OMEGA, GAMMA, ALPHA, BETA, DELTA = range(6)


@pytest.fixture(scope='module')
def nested():
    return nested_collection()


@pytest.fixture(scope='module')
def stated(nested):
    return declarations(nested, COLLECTION)


@pytest.fixture(scope='module')
def view(nested, stated):
    return map_view(nested, stated, {})


@pytest.fixture(scope='module')
def finding():
    return nested_collection(NESTED + FINDER)


@pytest.fixture(scope='module')
def fields(finding):
    return declarations(finding, COLLECTION)


def aspect_of(view, name):
    return next(aspect for aspect in view['aspects'] if aspect['key'] == name)


def relation_of(view, name):
    return next(relation for relation in view['relations'] if relation['key'] == name)


def case_keys(rows):
    return [row['key'] for row in rows]


# --- Cases ---

def test_the_cases_of_the_map_in_the_order_of_the_index(view):
    assert case_keys(view['cases']) == [key('epsilon'), key('omega'), key('gamma'), key('alpha'), key('beta'),
                                        key('delta')]
    assert [case['number'] for case in view['cases']] == [0, 1, 2, 3, 4, 5]
    assert (view['total'], view['selected'], view['chips']) == (6, 6, [])
    omega = view['cases'][OMEGA]
    assert (omega['label'], omega['summary'], omega['within'], omega['below']) == (
        'Omega task', 'The whole task.', None, 4)
    assert omega['case']['label'] == 'Omega task' and omega['case']['fragment'] == 'omega'
    alpha = view['cases'][ALPHA]
    assert (alpha['summary'], alpha['below']) == ('The arm withdrew holding the brick.', 0)
    assert (alpha['within']['key'], alpha['within']['section'], alpha['within']['number']) == (
        key('omega'), 'Unit cases', OMEGA)
    assert view['cases'][DELTA]['within']['section'] == 'Reviewed runs'
    assert view['cases'][EPSILON]['within'] is None


def test_a_selection_narrows_the_map_and_a_case_above_outside_the_map_has_no_number(nested, stated):
    found = map_view(nested, stated, {'category': key('grasp')})
    assert case_keys(found['cases']) == [key('alpha'), key('beta')]
    assert (found['total'], found['selected']) == (6, 2)
    assert [case['number'] for case in found['cases']] == [0, 1]
    within = found['cases'][0]['within']
    assert (within['key'], within['case']['label'], within['number']) == (key('omega'), 'Omega task', None)
    assert found['chips'] == [{'facet': 'Case category', 'key': 'category', 'value': 'Grasp', 'params': {}}]


def test_a_selection_in_two_facets_and_of_a_pair(nested, stated):
    found = map_view(nested, stated, {'category': key('grasp'), 'rule': key('r1') + '~true'})
    assert case_keys(found['cases']) == [key('alpha')]
    assert [(chip['key'], chip['value'], chip['params']) for chip in found['chips']] == [
        ('category', 'Grasp', {'rule': key('r1') + '~true'}),
        ('rule', 'Grasp rule, check met: yes', {'category': key('grasp')})]


def test_unknown_names_give_none_and_a_selection_without_a_case_gives_an_empty_map(nested, stated):
    assert map_view(nested, stated, {'colour': 'red'}) is None
    assert map_view(nested, stated, {'category': 'nothing'}) is None
    empty = map_view(nested, stated, {'category': key('approach'), 'entry': 'task-case'})
    assert (empty['cases'], empty['relations'], empty['aspects'], empty['matrix']) == ([], [], [], [])
    assert (empty['selected'], empty['defaults']) == (0, {'colour': None, 'columns': None})


def test_the_map_has_the_first_cases_up_to_its_limit(nested, stated, monkeypatch):
    monkeypatch.setattr(cm, 'LIMIT', 2)
    found = map_view(nested, stated, {})
    assert case_keys(found['cases']) == [key('epsilon'), key('omega')]
    assert (found['selected'], found['limit']) == (6, 2)
    # The cases that the case Omega task lists are outside the map, so no relation has an arrow
    assert found['relations'] == []
    assert found['cases'][1]['below'] == 4


# --- Relations ---

def test_the_relations_of_the_sections_and_of_the_stated_properties(view):
    assert [(r['key'], r['label'], r['kind'], r['count']) for r in view['relations']] == [
        ('units', 'Unit cases', 'section', 3), ('reviewed', 'Reviewed runs', 'section', 1),
        ('derivedFrom', 'derived from', 'property', 1)]
    assert relation_of(view, 'units')['links'] == [(OMEGA, GAMMA), (OMEGA, ALPHA), (OMEGA, BETA)]
    assert relation_of(view, 'reviewed')['links'] == [(OMEGA, DELTA)]
    derived = relation_of(view, 'derivedFrom')
    assert derived['links'] == [(BETA, ALPHA)]
    assert (derived['term']['label'], derived['term']['fragment']) == ('derived from', 'derivedFrom')
    assert relation_of(view, 'units')['term'] is None and relation_of(view, 'units')['comment'] == 'The unit cases.'


def test_a_relation_without_an_arrow_between_two_cases_of_the_map_is_left_out(nested, stated):
    found = map_view(nested, stated, {'entry': 'unit-case'})
    assert case_keys(found['cases']) == [key('gamma'), key('alpha'), key('beta')]
    assert [(r['key'], r['links']) for r in found['relations']] == [('derivedFrom', [(2, 1)])]


def test_a_property_that_is_a_path_of_a_section_of_the_kind_case_gives_no_relation():
    adapted = section('adapted', 'adapted', 4, 'Adapted cases', 'outcome', ['^' + T + 'derivedFrom'],
                      ' ; c:partValue "case"')
    built = nested_collection(NESTED + adapted)
    found = map_view(built, declarations(built, COLLECTION), {})
    assert [r['key'] for r in found['relations']] == ['units', 'reviewed', 'adapted']
    numbers = {row['key']: row['number'] for row in found['cases']}
    assert relation_of(found, 'adapted')['links'] == [(numbers[key('alpha')], numbers[key('beta')])]


def test_two_properties_with_one_fragment_have_their_iris_as_keys():
    bank = NESTED_BANK + '\n    b:gamma ref:derivedFrom b:alpha .\n    b:delta t:context b:gamma .\n'
    built = nested_collection(bank=bank)
    found = map_view(built, declarations(built, COLLECTION), {})
    assert [r['key'] for r in found['relations']] == [
        'units', 'reviewed', 'context', T + 'derivedFrom', 'https://example.org/cases/reference#derivedFrom']
    assert [r['label'] for r in found['relations']][2:] == ['context observation', 'derived from', 'derivedFrom']
    assert relation_of(found, 'context')['links'] == [(DELTA, GAMMA)]


def test_a_case_that_states_a_relation_to_itself_gives_no_arrow():
    built = nested_collection(bank=NESTED_BANK + '\n    b:epsilon t:derivedFrom b:epsilon .\n')
    found = map_view(built, declarations(built, COLLECTION), {})
    assert relation_of(found, 'derivedFrom')['links'] == [(BETA, ALPHA)]


# --- Aspects ---

def test_each_facet_with_a_value_is_an_aspect_with_a_code(view):
    assert [aspect['key'] for aspect in view['aspects']] == NESTED_FACETS
    assert [aspect['code'] for aspect in view['aspects']] == ['CA', 'TA', 'RE', 'HA', 'RU', 'CH', 'SE', 'EN', 'DE']
    category = aspect_of(view, 'category')
    assert (category['label'], category['kind'], category['qualifier']) == ('Case category', 'individual', '')
    assert [(v['key'], v['label'], v['cases'], v['count']) for v in category['values']] == [
        (key('approach'), 'Approach', [EPSILON, GAMMA], 2), (key('grasp'), 'Grasp', [ALPHA, BETA], 2),
        (key('withdrawal'), 'Withdrawal', [ALPHA], 1)]
    assert (category['shared'], category['none']) == (2, [OMEGA, DELTA])
    assert category['values'][0]['term']['label'] == 'Approach'
    assert category['values'][0]['params'] == {'category': key('approach')}


def test_the_codes_of_the_facet_keys():
    assert cm._codes(['category', 'entry', 'task-kind', 'task', 'hardware', 'setup', 'record', 'happening', 'rule',
                      'check', 'set']) == {
        'category': 'CA', 'entry': 'EN', 'task-kind': 'TK', 'task': 'TA', 'hardware': 'HA', 'setup': 'SE',
        'record': 'RE', 'happening': 'HP', 'rule': 'RU', 'check': 'CH', 'set': 'ST'}
    # A key without a free letter has its first letter and a number
    assert cm._codes(['a', 'ab', 'a-b', 'a-b-c']) == {'a': 'A1', 'ab': 'AB', 'a-b': 'A2', 'a-b-c': 'AC'}


def test_a_class_value_follows_the_value_above_it(view):
    design = aspect_of(view, 'design')
    assert [(v['key'], v['depth'], v['parent'], v['cases'], v['specific']) for v in design['values']] == [
        ('Machine', 0, None, [OMEGA, BETA], []), ('Arm', 1, 'Machine', [OMEGA, BETA], [OMEGA, BETA])]
    assert (design['shared'], design['none']) == (2, [EPSILON, GAMMA, ALPHA, DELTA])
    record = aspect_of(view, 'record')
    assert [(v['key'], v['depth'], v['cases'], v['specific']) for v in record['values']] == [
        ('Record', 0, [EPSILON, OMEGA, GAMMA, ALPHA, BETA, DELTA], [EPSILON, OMEGA, DELTA]),
        ('SimRecord', 1, [GAMMA, ALPHA, BETA], [GAMMA, ALPHA, BETA])]


def test_the_marks_of_a_facet_with_a_qualifier(view):
    rule = aspect_of(view, 'rule')
    assert rule['qualifier'] == 'check met'
    assert [(v['label'], v['cases'], v['marks']) for v in rule['values']] == [
        ('Grasp rule', [ALPHA, BETA, DELTA], {ALPHA: ['yes'], BETA: ['no'], DELTA: ['yes']}),
        ('Withdrawal rule', [GAMMA, ALPHA], {GAMMA: ['yes'], ALPHA: ['no']})]
    assert aspect_of(view, 'category')['values'][0]['marks'] == {}


def test_the_values_of_a_declared_and_of_a_literal_facet(view):
    entry = aspect_of(view, 'entry')
    assert [(v['key'], v['label'], v['cases']) for v in entry['values']] == [
        ('task-case', 'Task case', [OMEGA]), ('unit-case', 'Unit case', [GAMMA, ALPHA, BETA]),
        ('reviewed-run', 'Reviewed run', [DELTA])]
    assert entry['none'] == [EPSILON]
    check = aspect_of(view, 'check')
    assert [(v['key'], v['label'], v['cases'], v['term']) for v in check['values']] == [
        ('true', 'yes', [GAMMA, ALPHA, DELTA], None), ('false', 'no', [ALPHA, BETA], None)]


def test_the_values_of_an_aspect_are_those_of_the_cases_of_the_map(nested, stated):
    found = map_view(nested, stated, {'category': key('grasp')})
    assert [aspect['key'] for aspect in found['aspects']] == NESTED_FACETS
    assert [aspect['key'] for aspect in map_view(nested, stated, {'category': key('approach')})['aspects']] == [
        'category', 'task', 'record', 'rule', 'check', 'set', 'entry']
    category = aspect_of(found, 'category')
    assert [(v['label'], v['cases']) for v in category['values']] == [('Grasp', [0, 1]), ('Withdrawal', [0])]
    # The parameters of a value keep the selection in the other facets
    assert aspect_of(found, 'task')['values'][0]['params'] == {'category': key('grasp'), 'task': key('task-10')}
    assert category['values'][1]['params'] == {'category': key('withdrawal')}


def test_a_selection_leaves_the_place_of_a_value_as_it_is(view, nested, stated):
    # The place counts the most specific values of all cases of the collection
    assert [(v['label'], v['slot']) for v in aspect_of(view, 'category')['values']] == [
        ('Approach', 0), ('Grasp', 1), ('Withdrawal', 2)]
    found = map_view(nested, stated, {'category': key('grasp')})
    assert [(v['label'], v['slot']) for v in aspect_of(found, 'category')['values']] == [
        ('Grasp', 1), ('Withdrawal', 2)]
    assert [(v['key'], v['slot']) for v in aspect_of(found, 'entry')['values']] == [('unit-case', 1)]
    # A class that is a most specific value of no case has no place
    assert [(v['key'], v['slot']) for v in aspect_of(view, 'design')['values']] == [('Machine', None), ('Arm', 0)]
    assert [(v['key'], v['slot']) for v in aspect_of(view, 'record')['values']] == [('Record', 0), ('SimRecord', 1)]
    # The places follow the order of the values, also below a class without a place
    assert [(v['key'], v['slot']) for v in aspect_of(view, 'happening')['values']] == [
        ('Episode', 0), ('Happening', None), ('Closure', None), ('Grasp', 1), ('Descent', 2)]


def test_the_first_aspects_of_the_colours_and_of_the_columns(view):
    assert view['defaults'] == {'colour': 'entry', 'columns': 'category'}
    plain = collection()
    assert map_view(plain, declarations(plain, COLLECTION), {})['defaults'] == {
        'colour': 'category', 'columns': 'category'}


# --- Matrix ---

def test_the_matrix_has_a_cell_for_each_value_of_each_aspect(view):
    assert [row['case']['key'] for row in view['matrix']] == case_keys(view['cases'])
    assert all([len(group) for group in row['groups']] == [len(aspect['values']) for aspect in view['aspects']]
               for row in view['matrix'])
    alpha = view['matrix'][ALPHA]
    place = [aspect['key'] for aspect in view['aspects']]
    assert alpha['groups'][place.index('category')] == [
        {'has': False, 'marks': []}, {'has': True, 'marks': []}, {'has': True, 'marks': []}]
    assert alpha['groups'][place.index('rule')] == [{'has': True, 'marks': ['yes']}, {'has': True, 'marks': ['no']}]
    assert view['matrix'][EPSILON]['groups'][place.index('rule')] == [
        {'has': False, 'marks': []}, {'has': False, 'marks': []}]


# --- Finder ---

def test_a_collection_without_a_field_has_no_finder(view):
    assert view['finder'] is None


def test_the_reader_of_the_facets_reads_the_fields_of_the_finder(fields, stated):
    assert [(f.key, f.finder, f.lead) for f in fields.facets if f.finder is not None] == [
        ('task', 2, 'and I want to'), ('design', 1, 'I have')]
    assert all((f.finder, f.lead) == (None, '') for f in stated.facets)
    odd = nested_collection(NESTED + '\n    c:design-facet c:facetFinder "first" ; c:finderLead "I have"@en .\n')
    assert [(f.finder, f.lead) for f in declarations(odd, COLLECTION).facets if f.key == 'design'] == [
        (None, 'I have')]


def test_the_fields_of_the_finder_with_the_values_of_the_top_cases(finding, fields):
    finder = map_view(finding, fields, {})['finder']
    assert [(f['key'], f['label'], f['lead'], f['selected']) for f in finder['fields']] == [
        ('design', 'Design', 'I have', None), ('task', 'Task', 'and I want to', None)]
    assert [(o['key'], o['label'], o['depth'], o['count']) for o in finder['fields'][0]['options']] == [
        ('Machine', 'machine', 0, 1), ('Arm', 'arm', 1, 1)]
    # The tasks of the cases below the case Omega task are no choices
    assert [(o['key'], o['count']) for o in finder['fields'][1]['options']] == [(key('task-20'), 1)]
    assert (finder['chosen'], finder['result']) == ({}, None)


def test_the_finder_lists_the_top_cases_with_the_cases_that_they_list(finding, fields):
    found = map_view(finding, fields, {'design': 'Arm', 'task': key('task-20')})
    finder = found['finder']
    assert finder['chosen'] == {'design': 'Arm', 'task': key('task-20')}
    assert [f['selected'] for f in finder['fields']] == ['Arm', key('task-20')]
    assert case_keys(finder['result']['cases']) == [key('omega')] and finder['result']['near'] == []
    omega = finder['result']['cases'][0]
    assert (omega['case']['label'], omega['summary']) == ('Omega task', 'The whole task.')
    assert omega['listed'] == [{'key': 'units', 'label': 'Unit cases', 'count': 3},
                               {'key': 'reviewed', 'label': 'Reviewed runs', 'count': 1}]
    # The map itself has each case that matches, a top case or not
    assert case_keys(found['cases']) == [key('omega')]
    assert case_keys(map_view(finding, fields, {'design': 'Arm'})['cases']) == [key('omega'), key('beta')]


def test_the_finder_leaves_the_other_facets_of_the_selection_out(finding, fields):
    found = map_view(finding, fields, {'design': 'Arm', 'category': key('grasp')})
    assert case_keys(found['cases']) == [key('beta')]
    assert found['finder']['chosen'] == {'design': 'Arm'}
    assert case_keys(found['finder']['result']['cases']) == [key('omega')]
    # A selection outside the fields gives no result
    assert map_view(finding, fields, {'category': key('grasp')})['finder']['result'] is None


def test_the_finder_names_the_top_cases_of_each_field_where_no_case_matches(finding, fields):
    finder = map_view(finding, fields, {'design': 'Arm', 'task': key('task-2')})['finder']
    assert finder['result']['cases'] == []
    near = finder['result']['near']
    assert [(n['key'], n['facet'], n['value'], n['params'], case_keys(n['cases'])) for n in near] == [
        ('design', 'Design', 'arm', {'design': 'Arm'}, [key('omega')])]
    # The selected value stays a choice of its field, with no top case
    assert [(o['key'], o['count']) for o in finder['fields'][1]['options']] == [(key('task-2'), 0), (key('task-20'), 1)]
    # One field alone names no nearest cases
    alone = map_view(finding, fields, {'task': key('task-2')})['finder']
    assert alone['result'] == {'cases': [], 'near': []}


def test_a_selected_key_that_is_no_value_is_a_further_choice(finding, fields):
    finder = map_view(finding, fields, {'design': '-'})['finder']
    assert [(o['key'], o['label'], o['count']) for o in finder['fields'][0]['options']] == [
        ('Machine', 'machine', 1), ('Arm', 'arm', 1), ('-', 'none stated', 1)]
    assert case_keys(finder['result']['cases']) == [key('epsilon')]


def test_the_fields_follow_their_stated_positions():
    swapped = FINDER.replace('facetFinder 1', 'facetFinder 3')
    built = nested_collection(NESTED + swapped)
    finder = map_view(built, declarations(built, COLLECTION), {})['finder']
    assert [f['key'] for f in finder['fields']] == ['task', 'design']


# --- Data of the script ---

def _urls():
    def term_url(term):
        return f"/entity/{term['ontology']}/{term['fragment']}" if term and term['ontology'] else None

    def address(name):
        return lambda params: name + ''.join(f'/{k}={v}' for k, v in sorted(params.items()))
    return term_url, address('index'), address('map')


def test_the_data_of_the_script(view):
    data = map_data(view, *_urls())
    assert json.loads(json.dumps(data)) == data
    assert sorted(data) == ['aspects', 'cases', 'defaults', 'relations']
    assert data['cases'][OMEGA] == {'key': key('omega'), 'label': 'Omega task', 'summary': 'The whole task.',
                                    'url': '/entity/cases-bank/omega', 'below': 4, 'within': None, 'section': ''}
    assert (data['cases'][DELTA]['within'], data['cases'][DELTA]['section']) == (OMEGA, 'Reviewed runs')
    assert [(r['key'], r['kind'], r['url'], r['links']) for r in data['relations']] == [
        ('units', 'section', None, [[OMEGA, GAMMA], [OMEGA, ALPHA], [OMEGA, BETA]]),
        ('reviewed', 'section', None, [[OMEGA, DELTA]]),
        ('derivedFrom', 'property', '/entity/cases-schema/derivedFrom', [[BETA, ALPHA]])]
    design = next(aspect for aspect in data['aspects'] if aspect['key'] == 'design')
    assert (design['code'], design['kind'], design['none']) == ('DE', 'class', [EPSILON, GAMMA, ALPHA, DELTA])
    assert design['values'] == [
        {'key': 'Machine', 'label': 'machine', 'parent': None, 'cases': [OMEGA, BETA], 'specific': [], 'slot': None,
         'marks': {}, 'url': '/entity/cases-schema/Machine', 'index_url': 'index/design=Machine',
         'map_url': 'map/design=Machine'},
        {'key': 'Arm', 'label': 'arm', 'parent': 0, 'cases': [OMEGA, BETA], 'specific': [OMEGA, BETA], 'slot': 0,
         'marks': {}, 'url': '/entity/cases-schema/Arm', 'index_url': 'index/design=Arm', 'map_url': 'map/design=Arm'}]
    rule = next(aspect for aspect in data['aspects'] if aspect['key'] == 'rule')
    assert rule['values'][1]['marks'] == {str(GAMMA): ['yes'], str(ALPHA): ['no']}
    check = next(aspect for aspect in data['aspects'] if aspect['key'] == 'check')
    assert [v['url'] for v in check['values']] == [None, None]
    assert data['defaults'] == {'colour': 'entry', 'columns': 'category'}


def test_term_usage_counts_cases_once_across_paths():
    from web.collection_term_map import term_map

    index = nested_collection(bank=NESTED_BANK + 'b:omega t:arm b:arm-1 .')
    declared = declarations(index, COLLECTION)
    view = term_map(index, declared, {}, 'design')
    for row in view['rows']:
        assert {case['label'] for case in row['cases']} == {'Omega task', 'Beta closure'}
        assert sorted(p['count'] for p in row['paths']) == [1, 2]
    assert [row['key'] for row in view['rows']] == ['Arm', 'Machine']
    assert view['missing'] == 4
    omega = term_map(index, declared, {}, 'design', key('omega'))
    assert all(len(row['paths']) == 2 for row in omega['rows'])
    assert term_map(index, declared, {}, 'design', omega['subject']['iri']) == omega
    assert term_map(index, declared, {'design': '-'}, 'design', key('omega'))['count'] == 0
    assert term_map(index, declared, {}, 'design', 'unknown') is None


def test_term_usage_preserves_the_direction_and_qualification(nested, stated):
    from web.collection_term_map import term_map

    entry = term_map(nested, stated, {}, 'entry')
    unit = next(row for row in entry['rows'] if row['key'] == 'unit-case')
    assert unit['paths'][0]['steps'][0]['inverse']
    assert unit['paths'][0]['count'] == len(unit['cases']) == 3
    rules = term_map(nested, stated, {}, 'rule', key('alpha'))
    assert [r['qualifiers'][0]['label'].split(': ')[-1] for r in rules['rows']] == ['yes', 'no']


def test_direct_execution_and_record_share_a_reference_class_match():
    from web.collection_term_map import term_map
    from web.collection_cases import index_view
    from tests.unit.test_collection_cases import B, NESTED, NESTED_BANK

    index = nested_collection(
        declared=NESTED + f'c:happening-facet c:facetPath "{T}documents" ; c:facetIncludeClass ref:Process .',
        bank=NESTED_BANK + 'b:omega t:documents b:aggregate ; t:hasRecord b:aggregate . b:aggregate a ref:Process . '
                           'b:alpha t:documents b:ep-7 .')
    declared = declarations(index, COLLECTION)
    rows = term_map(index, declared, {}, 'happening')['rows']
    process = next(row for row in rows if row['key'] == 'Process')
    iris = [case['iri'] for case in process['cases']]
    assert B + 'omega' in iris and iris.count(B + 'alpha') == 1
    assert len(iris) == index_view(index, declared, {'happening': 'Process'})['selected']
    direct = term_map(index, declared, {}, 'happening', B + 'omega')
    assert 'Process' in {r['key'] for r in direct['rows']}
    # No other facet opted in to the reference class.
    assert 'Process' not in {r['key'] for r in term_map(index, declared, {}, 'record')['rows']}
