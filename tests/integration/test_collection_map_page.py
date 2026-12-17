"""The case map of a collection and the links that lead to it, end to end on
the test app (web/main_routes.collection_map, web/collection_map.py,
collection_map.html, and the links of collection_cases.html,
collection_case.html and collection_stack.html).

The collection is that of test_collection_case_nesting with two statements
more. Its case Omega task lists three of the five other cases as its unit
cases and the case Delta review as its reviewed run, the case Beta closure
states that it was derived from the case Alpha pickup, and the case Epsilon
approach has no case above it. The collection ontology makes the facets
Design and Task the fields of the finder. The documents have names of their
own, since the three test modules of the case pages store the collection
under a separate collection key. The collection declares no adaptation of its
cases, so its pages have no link to an adaptation page
(test_collection_adaptation_page).

The script of the page runs in a browser alone. These tests state the page
that the server sends: the finder, the two tables, the data of the script and
the addresses of the script files.
"""

import json
import re
from dataclasses import replace
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from services import collections as coll
from services import external_collection as ec
from tests.integration.test_collection_case_nesting import MORE_BANK, MORE_SCHEMA, MORE_SYSTEMS
from tests.integration.test_collection_case_pages import (
    BANK, HTML, NS, PREFIXES, REFERENCE, SCHEMA, SYSTEMS, _element, _main, _manifest, _tag, _text)

KEY = 'map-fixture'
INDEX = f'/collections/{KEY}/cases'
MAP = f'/collections/{KEY}/map'
NAMES = ('map-reference', 'map-schema', 'map-bank', 'map-systems')
FINDER = '''c:design-facet c:facetFinder 1 ; c:finderLead "I have"@en .
c:task-facet c:facetFinder 2 ; c:finderLead "and the task"@en .
'''
FACETS = ['category', 'task', 'record', 'happening', 'rule', 'check', 'set', 'entry', 'design']


def _remove_rows():
    from web.class_hierarchy_display import _current_family
    from web.models import db, Ontology
    for row in db.session.execute(select(Ontology).where(Ontology.name.in_(NAMES))).scalars().all():
        db.session.delete(row)
    db.session.commit()
    _current_family.cache_clear()


@pytest.fixture(scope='module')
def generic_config():
    config = coll.get_config()
    fixture = replace(config.get('physical-systems'), key=KEY)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(coll, 'get_config', lambda path=None: replace(config, collections=config.collections + (fixture,)))
        yield


@pytest.fixture(scope='module')
def collection(app, tmp_path_factory, generic_config):
    """The collection with the case Omega task and the fields of the finder, imported once for the module."""
    from web.models import db
    src, stored = tmp_path_factory.mktemp('map-sources'), tmp_path_factory.mktemp('map-ontologies')
    iri = coll.get_config().get(KEY).collection_ontology
    sources = {'map-reference': REFERENCE, 'map-schema': SCHEMA + MORE_SCHEMA,
               'map-bank': BANK.format(iri=iri) + MORE_BANK,
               'map-systems': SYSTEMS.format(iri=iri) + MORE_SYSTEMS + FINDER}
    for name, body in sources.items():
        (src / f'{name}.ttl').write_text(PREFIXES + body, encoding='utf-8')
    with app.app_context():
        _remove_rows()
        results = ec.import_collection(db.session, _manifest('hub', 'Foundation', ['map-reference']),
                                       src, stored, NS, report=lambda line: None)
        results += ec.import_collection(db.session, _manifest(KEY, 'Physical Systems',
                                                              ['map-schema', 'map-bank', 'map-systems']),
                                        src, stored, NS, report=lambda line: None)
        db.session.commit()
    yield {result['name']: result for result in results}
    with app.app_context():
        _remove_rows()


def bank(name):
    return 'map-bank.' + name


ORDER = [bank(name) for name in ('epsilon', 'omega', 'gamma', 'alpha', 'beta', 'delta')]
EPSILON, OMEGA, GAMMA, ALPHA, BETA, DELTA = range(6)


def _page(client, path):
    response = client.get(path, headers=HTML)
    assert response.status_code == 200, path
    return response.get_data(as_text=True)


def _data(html):
    """The data that the page holds for its script."""
    held = _element(html, 'id="case-map-data"', '</script>')
    return json.loads(held[held.index('>') + 1:])


def _address(href):
    """The path, the parameters and the fragment of an address of a page."""
    parts = urlsplit(unescape(href))
    return parts.path, {name: values[0] for name, values in parse_qs(parts.query).items()}, parts.fragment


def _relation_rows(main):
    table = _element(main, 'id="map-relation-table"', '</table>')
    return re.findall(r'<tr data-relation="([^"]+)" data-kind="([^"]+)" data-source="([^"]+)" data-target="([^"]+)"',
                      table)


def _options(main, field):
    """The choices of a field of the finder: the value, the text, the count and whether it is selected."""
    held = _element(main, f'id="finder-{field}"', '</select>')
    return [(value, _text(text), count, bool(selected)) for value, count, selected, text in re.findall(
        r'<option value="([^"]*)"(?: data-count="(\d+)")?( selected)?>(.*?)</option>', held, re.S)]


def _found(html):
    """The cases of a list of the finder, each with the numbers of the cases that it lists and its link."""
    rows = []
    for item in re.findall(r'<li data-finder-case=.*?</li>', html, re.S):
        link = re.search(r'<a href="([^"]+)" class="small ms-1 text-nowrap">Show on the map</a>', item).group(1)
        rows.append((_tag(item, 'data-finder-case=')['data-finder-case'],
                     re.findall(r'data-listed="([^"]+)" data-count="(\d+)"', item), _address(link)))
    return rows


@pytest.mark.integration
class TestCaseMapPage:

    def test_the_import_stores_the_collection(self, collection):
        assert all(result['ok'] for result in collection.values()), collection

    def test_the_page_with_its_heading_its_trail_and_its_counts(self, logged_in_client, collection):
        html = _page(logged_in_client, MAP)
        assert '<title>Physical Systems case map - OntServe</title>' in html
        main = html[html.index('<main'):html.index('</main>')]
        assert '<h1 class="mb-1">Physical Systems case map</h1>' in main
        trail = _element(main, 'aria-label="Collections"', '</nav>')
        assert _text(trail).endswith('Physical Systems › Cases › Map')
        assert f'<a href="/collections/{KEY}">' in trail and f'<a href="{INDEX}">Cases</a>' in trail
        held = _tag(main, 'id="case-map"')
        assert [held[name] for name in ('data-cases-total', 'data-cases-selected', 'data-cases-drawn')] == [
            '6', '6', '6']
        line = _element(main, 'class="cc-count-line', '</p>')
        assert _text(line) == '6 cases Case index' and 'Show all cases' not in line
        assert _tag(line, 'id="map-index-link"')['href'] == INDEX
        assert 'data-map-limit' not in main and 'No case has the selected values.' not in main

    def test_the_controls_of_the_relations_and_of_the_facets(self, logged_in_client, collection):
        main = _main(logged_in_client, MAP)
        # The script shows the controls, the drawing and the details once it has drawn the cases
        for name in ('map-controls', 'map-legend', 'map-network', 'map-details', 'map-message'):
            assert 'hidden' in main[main.index(f'id="{name}"'):main.index('>', main.index(f'id="{name}"'))], name
        relations = _element(main, 'id="map-relations"', '</span>')
        assert re.findall(r'data-relation="([^"]+)" aria-pressed="(\w+)"', relations) == [
            ('units', 'true'), ('reviewed', 'true'), ('derivedFrom', 'true')]
        assert re.findall(r'>([^<]+)</button>', relations) == ['Unit cases 3', 'Reviewed runs 1', 'derived from 1']
        assert _tag(relations, 'data-relation="units"')['title'] == 'The unit cases.'
        aspects = main[main.index('id="map-aspects"'):main.index('id="map-mode-label"')]
        assert re.findall(r'data-aspect="([^"]+)" aria-pressed="(\w+)"', aspects) == [
            (name, 'false') for name in FACETS]
        assert re.findall(r'<span class="cm-code">(\w+)</span>', aspects) == [
            'CA', 'TA', 'RE', 'HA', 'RU', 'CH', 'SE', 'EN', 'DE']
        # The number of a facet counts its values that two cases or more have
        assert _text(_element(aspects, 'data-aspect="category"', '</button>')) == 'CA Case category 2'
        assert _text(_element(aspects, 'data-aspect="entry"', '</button>')) == 'EN Kind of entry 1'
        assert _tag(aspects, 'data-aspect="category"')['title'] == 'The case category of a case.'
        for name in ('map-by', 'map-colour'):
            assert re.findall(r'<option value="([^"]+)"', _element(main, f'id="{name}"', '</select>')) == FACETS

    def test_the_table_of_the_relations(self, logged_in_client, collection):
        main = _main(logged_in_client, MAP)
        assert _relation_rows(main) == [
            ('units', 'section', ORDER[OMEGA], ORDER[GAMMA]), ('units', 'section', ORDER[OMEGA], ORDER[ALPHA]),
            ('units', 'section', ORDER[OMEGA], ORDER[BETA]), ('reviewed', 'section', ORDER[OMEGA], ORDER[DELTA]),
            ('derivedFrom', 'property', ORDER[BETA], ORDER[ALPHA])]
        table = _element(main, 'id="map-relation-table"', '</table>')
        listed = _element(table, 'data-relation="units"', '</tr>')
        assert _text(listed) == 'Omega task lists under Unit cases Gamma approach'
        assert 'href="/entity/map-bank/omega"' in listed and 'href="/entity/map-bank/gamma"' in listed
        stated = _element(table, 'data-relation="derivedFrom"', '</tr>')
        assert _text(stated) == 'Beta closure derived from Alpha pickup'
        assert 'href="/entity/map-schema/derivedFrom"' in stated

    def test_the_matrix_of_the_values(self, logged_in_client, collection):
        main = _main(logged_in_client, MAP)
        matrix = _element(main, 'id="map-matrix"', '</table>')
        groups = re.findall(r'<th scope="colgroup" colspan="(\d+)" class="cm-aspect" data-aspect="([^"]+)"', matrix)
        assert [name for _, name in groups] == FACETS
        values = re.findall(r'<th scope="col" class="cm-value( cm-first)?" data-aspect="([^"]+)" '
                            r'data-value="([^"]+)" data-count="(\d+)"', matrix)
        assert [(name, int(span)) for span, name in groups] == [
            (name, sum(1 for value in values if value[1] == name)) for name in FACETS]
        assert [(key, count) for _, name, key, count in values if name == 'category'] == [
            (bank('approach'), '2'), (bank('grasp'), '2'), (bank('withdrawal'), '1')]
        assert [(key, count) for _, name, key, count in values if name == 'design'] == [('Machine', '2'), ('Arm', '2')]
        assert [(key, count) for _, name, key, count in values if name == 'entry'] == [
            ('task-case', '1'), ('unit-case', '3'), ('reviewed-run', '1')]
        # The first value of each facet opens its group of columns
        assert [name for first, name, _, _ in values if first] == FACETS
        heading = _element(matrix, f'data-value="{bank("grasp")}"', '</th>')
        assert f'href="{INDEX}?category={bank("grasp")}"' in heading and _text(heading) == 'Grasp'
        body = matrix[matrix.index('<tbody'):]
        assert re.findall(r'<tr data-case="([^"]+)"', body) == ORDER
        rows = re.findall(r'<tr data-case=.*?</tr>', body, re.S)
        assert all(len(re.findall(r'<td', row)) == len(values) for row in rows)
        place = [(name, key) for _, name, key, _ in values]

        def cell(row, name, key):
            return re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)[place.index((name, key))]

        alpha = rows[ALPHA]
        assert '<a href="/entity/map-bank/alpha"' in alpha[:alpha.index('</th>')]
        assert cell(alpha, 'category', bank('approach')).strip() == ''
        assert 'cm-has' in cell(alpha, 'category', bank('grasp'))
        assert '<span class="visually-hidden">yes</span>' in cell(alpha, 'category', bank('withdrawal'))
        # A facet with a qualifier has the stated value of the qualifier in the place of the dot
        assert (_text(cell(alpha, 'rule', bank('r1'))), _text(cell(alpha, 'rule', bank('r2')))) == ('yes', 'no')
        assert _text(cell(rows[EPSILON], 'rule', bank('r1'))) == ''
        assert 'cm-has' in cell(rows[OMEGA], 'design', 'Machine') and 'cm-has' in cell(rows[BETA], 'design', 'Arm')

    def test_the_data_of_the_script(self, logged_in_client, collection):
        data = _data(_main(logged_in_client, MAP))
        assert sorted(data) == ['aspects', 'cases', 'defaults', 'relations']
        assert [case['key'] for case in data['cases']] == ORDER
        assert data['cases'][OMEGA] == {'key': bank('omega'), 'label': 'Omega task', 'summary': 'The whole task.',
                                        'url': '/entity/map-bank/omega', 'below': 4, 'within': None, 'section': ''}
        assert [(case['within'], case['section']) for case in data['cases']] == [
            (None, ''), (None, ''), (OMEGA, 'Unit cases'), (OMEGA, 'Unit cases'), (OMEGA, 'Unit cases'),
            (OMEGA, 'Reviewed runs')]
        assert [(r['key'], r['label'], r['kind'], r['url'], r['links']) for r in data['relations']] == [
            ('units', 'Unit cases', 'section', None, [[OMEGA, GAMMA], [OMEGA, ALPHA], [OMEGA, BETA]]),
            ('reviewed', 'Reviewed runs', 'section', None, [[OMEGA, DELTA]]),
            ('derivedFrom', 'derived from', 'property', '/entity/map-schema/derivedFrom', [[BETA, ALPHA]])]
        assert [aspect['key'] for aspect in data['aspects']] == FACETS
        design = next(aspect for aspect in data['aspects'] if aspect['key'] == 'design')
        assert (design['code'], design['kind'], design['none']) == ('DE', 'class', [EPSILON, GAMMA, ALPHA, DELTA])
        assert design['values'] == [
            {'key': 'Machine', 'label': 'machine', 'parent': None, 'cases': [OMEGA, BETA], 'specific': [],
             'slot': None, 'marks': {}, 'url': '/entity/map-schema/Machine', 'index_url': INDEX + '?design=Machine',
             'map_url': MAP + '?design=Machine'},
            {'key': 'Arm', 'label': 'arm', 'parent': 0, 'cases': [OMEGA, BETA], 'specific': [OMEGA, BETA],
             'slot': 0, 'marks': {}, 'url': '/entity/map-schema/Arm', 'index_url': INDEX + '?design=Arm',
             'map_url': MAP + '?design=Arm'}]
        rule = next(aspect for aspect in data['aspects'] if aspect['key'] == 'rule')
        assert rule['qualifier'] == 'check met'
        assert [(value['label'], value['marks']) for value in rule['values']] == [
            ('Grasp rule', {str(ALPHA): ['yes'], str(BETA): ['no'], str(DELTA): ['yes']}),
            ('Withdrawal rule', {str(GAMMA): ['yes'], str(ALPHA): ['no']})]
        entry = next(aspect for aspect in data['aspects'] if aspect['key'] == 'entry')
        assert [(value['key'], value['slot'], value['cases']) for value in entry['values']] == [
            ('task-case', 0, [OMEGA]), ('unit-case', 1, [GAMMA, ALPHA, BETA]), ('reviewed-run', 2, [DELTA])]
        assert data['defaults'] == {'colour': 'entry', 'columns': 'category'}

    def test_the_scripts_and_the_styles_of_the_page(self, app, logged_in_client, collection):
        html = _page(logged_in_client, MAP)
        address = app.jinja_env.globals['D3_JS_URL']
        assert address == 'https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js'
        drawing = _tag(html, f'src="{address}"')
        assert drawing['integrity'] == app.jinja_env.globals['D3_JS_INTEGRITY']
        assert drawing['integrity'].startswith('sha384-') and drawing['crossorigin'] == 'anonymous'
        # The script of the page follows the library that it draws with. The address of a static file
        # ends with the version of the file.
        assert html.index(f'src="{address}"') < html.index('src="/static/js/collection_map.js')
        assert html.index('</main>') < html.index(f'src="{address}"')
        for sheet in ('collection_cases.css', 'collection_map.css'):
            assert f'href="/static/css/{sheet}' in html[:html.index('<main')]

    def test_a_selection_narrows_the_map(self, logged_in_client, collection):
        main = _main(logged_in_client, MAP + '?entry=unit-case')
        held = _tag(main, 'id="case-map"')
        assert [held[name] for name in ('data-cases-total', 'data-cases-selected', 'data-cases-drawn')] == [
            '6', '3', '3']
        line = _element(main, 'class="cc-count-line', '</p>')
        assert _text(line) == '3 of 6 cases Kind of entry: Unit case × Show all cases Case index with this selection'
        chip = _tag(line, 'class="chip cc-chip"')
        assert (chip['href'], chip['aria-label']) == (MAP, 'Remove Kind of entry: Unit case')
        assert re.search(rf'<a href="{MAP}" class="ms-1">Show all cases</a>', line)
        assert _tag(line, 'id="map-index-link"')['href'] == INDEX + '?entry=unit-case'
        data = _data(main)
        assert [case['key'] for case in data['cases']] == [ORDER[GAMMA], ORDER[ALPHA], ORDER[BETA]]
        # The case above the three cases is outside the map, so they name its section alone
        assert [(case['within'], case['section']) for case in data['cases']] == [(None, 'Unit cases')] * 3
        assert _relation_rows(main) == [('derivedFrom', 'property', ORDER[BETA], ORDER[ALPHA])]
        assert [(r['key'], r['links']) for r in data['relations']] == [('derivedFrom', [[2, 1]])]
        # A value of the map keeps the selection in the other facets
        category = next(aspect for aspect in data['aspects'] if aspect['key'] == 'category')
        assert _address(category['values'][0]['map_url']) == (
            MAP, {'entry': 'unit-case', 'category': bank('approach')}, '')
        assert _address(category['values'][0]['index_url']) == (
            INDEX, {'entry': 'unit-case', 'category': bank('approach')}, '')
        two = _main(logged_in_client, MAP + f'?entry=unit-case&category={bank("grasp")}')
        assert [case['key'] for case in _data(two)['cases']] == [ORDER[ALPHA], ORDER[BETA]]
        assert _address(_tag(two, 'id="map-index-link"')['href']) == (
            INDEX, {'entry': 'unit-case', 'category': bank('grasp')}, '')

    def test_a_selection_without_a_case(self, logged_in_client, collection):
        html = _page(logged_in_client, MAP + f'?entry=task-case&category={bank("approach")}')
        main = html[html.index('<main'):html.index('</main>')]
        held = _tag(main, 'id="case-map"')
        assert (held['data-cases-selected'], held['data-cases-drawn']) == ('0', '0')
        assert 'No case has the selected values.' in _text(main) and '0 of 6 cases' in _text(main)
        for absent in ('id="map-controls"', 'id="map-matrix"', 'id="case-map-data"'):
            assert absent not in main, absent
        assert 'collection_map.js' not in html and 'd3.min.js' not in html

    def test_the_map_has_the_first_cases_up_to_its_limit(self, logged_in_client, collection, monkeypatch):
        import web.collection_map as cm
        monkeypatch.setattr(cm, 'LIMIT', 2)
        main = _main(logged_in_client, MAP)
        held = _tag(main, 'id="case-map"')
        assert [held[name] for name in ('data-cases-total', 'data-cases-selected', 'data-cases-drawn')] == [
            '6', '6', '2']
        line = _element(main, 'data-map-limit="2"', '</p>')
        assert _text(line) == ('The map has the first 2 of the 6 cases in the order of the case index. '
                               'A selection of values narrows them.')
        assert [case['key'] for case in _data(main)['cases']] == [ORDER[EPSILON], ORDER[OMEGA]]
        assert 'No case of the map states a relation to another case of the map.' in _text(main)
        assert 'id="map-relation-table"' not in main

    def test_answers_without_a_page(self, logged_in_client, collection, monkeypatch):
        # The map has no pages, so page names no parameter of it
        for query in ('?nowhere=x', '?category=nowhere', '?entry=draft', '?entry=task-case~true', '?page=2'):
            assert logged_in_client.get(MAP + query, headers=HTML).status_code == 404, query
        assert logged_in_client.get('/collections/nowhere/map', headers=HTML).status_code == 404
        assert logged_in_client.get('/collections/robotics/map', headers=HTML).status_code == 404
        # A parameter with an empty value counts as absent, as the form of the finder sends each field
        empty = _main(logged_in_client, MAP + '?design=&task=')
        assert _tag(empty, 'id="case-map"')['data-cases-selected'] == '6'
        assert 'id="finder-result"' not in empty and 'Show all cases' not in empty
        # A collection ontology without declarations has no case map
        config = coll.get_config()
        changed = replace(config, collections=tuple(
            replace(c, collection_ontology='https://example.org/cases/schema') if c.key == KEY else c
            for c in config.collections))
        monkeypatch.setattr(coll, 'get_config', lambda path=None: changed)
        assert logged_in_client.get(MAP, headers=HTML).status_code == 404

    def test_the_map_of_a_private_collection_needs_a_login(self, client, collection):
        response = client.get(MAP, headers=HTML)
        assert response.status_code == 302 and response.headers['Location'].startswith('/auth/login?next=')

    def test_the_static_files_of_the_page(self, client):
        assert client.get('/static/css/collection_map.css').status_code == 200
        assert client.get('/static/js/collection_map.js').status_code == 200

    def test_the_map_belongs_to_the_collection_in_the_navbar(self, logged_in_client, collection):
        html = _page(logged_in_client, MAP)
        nav = html[html.index('<ul class="navbar-nav me-auto">'):html.index('<main')]
        assert re.search(rf'href="/collections/{KEY}">\s*Physical Systems\s*</a>', nav)


@pytest.mark.integration
class TestCaseFinder:

    def test_the_fields_with_the_values_of_the_top_cases(self, logged_in_client, collection):
        main = _main(logged_in_client, MAP)
        finder = _element(main, 'id="case-finder"', '</section>')
        form = _element(finder, '<form', '</form>')
        assert (_tag(form, '<form')['method'], _tag(form, '<form')['action']) == ('get', MAP)
        assert re.findall(r'<label for="([^"]+)">([^<]+)</label>', form) == [
            ('finder-design', 'I have'), ('finder-task', 'and the task')]
        assert re.findall(r'<select[^>]* name="([^"]+)" id="([^"]+)"', form) == [
            ('design', 'finder-design'), ('task', 'finder-task')]
        # A value below another value is indented, and the tasks of the cases below a case are no choices
        assert _options(main, 'design') == [('', 'any design', '', False), ('Machine', 'machine', '1', False),
                                            ('Arm', 'arm', '1', False)]
        assert '>&nbsp;&nbsp;&nbsp;arm</option>' in form and '>machine</option>' in form
        assert _options(main, 'task') == [('', 'any task', '', False),
                                          (bank('task-20'), 'Task 20: move the brick', '1', False)]
        assert 'id="finder-result"' not in finder
        assert 'The finder lists the cases that no other case lists below it' in _text(finder)

    def test_the_result_lists_the_top_cases_with_the_cases_that_they_list(self, logged_in_client, collection):
        main = _main(logged_in_client, MAP + f'?design=Arm&task={bank("task-20")}')
        result = _element(main, 'id="finder-result"', '</section>')
        assert _tag(result, 'id="finder-result"')['data-finder-cases'] == '1'
        assert _found(result) == [(bank('omega'), [('units', '3'), ('reviewed', '1')],
                                   (MAP, {'design': 'Arm', 'task': bank('task-20')}, 'case=' + bank('omega')))]
        item = _element(result, 'data-finder-case=', '</li>')
        assert _text(item) == 'Omega task Unit cases 3 Reviewed runs 1 Show on the map The whole task.'
        assert '<a href="/entity/map-bank/omega"' in item and 'data-adapt=' not in main
        assert [option[0] for option in _options(main, 'design') if option[3]] == ['Arm']
        assert [option[0] for option in _options(main, 'task') if option[3]] == [bank('task-20')]
        # The map has each case with the chosen values, and the result has the top cases among them
        assert [case['key'] for case in _data(main)['cases']] == [ORDER[OMEGA]]
        one = _main(logged_in_client, MAP + '?design=Arm')
        assert [case['key'] for case in _data(one)['cases']] == [ORDER[OMEGA], ORDER[BETA]]
        assert [row[0] for row in _found(_element(one, 'id="finder-result"', '</section>'))] == [bank('omega')]

    def test_a_selection_outside_the_fields_gives_no_result(self, logged_in_client, collection):
        main = _main(logged_in_client, MAP + f'?category={bank("grasp")}')
        assert 'id="case-finder"' in main and 'id="finder-result"' not in main
        both = _main(logged_in_client, MAP + f'?design=Arm&category={bank("grasp")}')
        result = _element(both, 'id="finder-result"', '</section>')
        assert _found(result) == [(bank('omega'), [('units', '3'), ('reviewed', '1')],
                                   (MAP, {'design': 'Arm'}, 'case=' + bank('omega')))]
        assert [case['key'] for case in _data(both)['cases']] == [ORDER[BETA]]

    def test_the_nearest_cases_where_no_case_has_the_values_together(self, logged_in_client, collection):
        main = _main(logged_in_client, MAP + f'?design=Arm&task={bank("task-2")}')
        result = _element(main, 'id="finder-result"', '</section>')
        assert _tag(result, 'id="finder-result"')['data-finder-cases'] == '0'
        assert 'None of the cases that no other case lists has these values together.' in _text(result)
        assert re.findall(r'data-finder-near="([^"]+)"', result) == ['design']
        near = _element(result, 'data-finder-near="design"', '</div>')
        assert _text(near).startswith('Design: arm Omega task')
        assert _found(near) == [(bank('omega'), [('units', '3'), ('reviewed', '1')],
                                 (MAP, {'design': 'Arm'}, 'case=' + bank('omega')))]
        # The chosen value stays a choice of its field, with no top case
        assert _options(main, 'task') == [('', 'any task', '', False),
                                          (bank('task-2'), 'Task 2: reach the brick', '0', True),
                                          (bank('task-20'), 'Task 20: move the brick', '1', False)]
        alone = _main(logged_in_client, MAP + f'?task={bank("task-2")}')
        result = _element(alone, 'id="finder-result"', '</section>')
        assert 'None of the cases that no other case lists has this value.' in _text(result)
        assert 'data-finder-near' not in result and _found(result) == []

    def test_a_collection_without_a_field_has_no_finder(self, logged_in_client, collection, monkeypatch):
        import web.collection_map as cm
        monkeypatch.setattr(cm, '_finder', lambda *args: None)
        main = _main(logged_in_client, MAP)
        assert 'id="case-finder"' not in main and 'id="map-matrix"' in main


@pytest.mark.integration
class TestLinksToTheMap:

    def test_the_index_links_the_map_with_its_selection(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX)
        line = _element(main, 'class="cc-count-line', '</p>')
        assert _tag(line, 'id="index-map-link"')['href'] == MAP and _text(line) == '6 cases Case map'
        chosen = _main(logged_in_client, INDEX + f'?entry=unit-case&category={bank("grasp")}')
        line = _element(chosen, 'class="cc-count-line', '</p>')
        assert _text(line).endswith('Show all cases Case map with this selection')
        assert _address(_tag(line, 'id="index-map-link"')['href']) == (
            MAP, {'entry': 'unit-case', 'category': bank('grasp')}, '')
        # The link leaves the page of the pager out, which the map does not have
        paged = _main(logged_in_client, INDEX + '?page=1')
        assert _tag(paged, 'id="index-map-link"')['href'] == MAP

    def test_the_page_of_the_collection_links_the_map(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}')
        library = _element(main, 'id="case-library"', '</section>')
        assert re.search(rf'<a href="{INDEX}"[^>]*>\s*Browse all 6 cases\s*</a>', library)
        link = _element(library, 'id="landing-map-link"', '</a>')
        assert _tag(link, 'id="landing-map-link"')['href'] == MAP and _text(link) == 'Case map'

    def test_a_case_page_links_the_map_with_the_case_selected(self, logged_in_client, collection):
        for name in ('beta', 'omega'):
            main = _main(logged_in_client, f'/entity/map-bank/{name}')
            link = _element(main, 'id="case-map-link"', '</a>')
            assert _tag(link, 'id="case-map-link"')['href'] == f'{MAP}#case={bank(name)}'
            assert _text(link) == 'Show on the map'
            assert 'id="case-adaptation-link"' not in main
        # The generic page of the term has no such link
        assert 'id="case-map-link"' not in _main(logged_in_client, '/entity/map-bank/beta?view=standard')

    def test_a_collection_without_an_adaptation_has_no_adaptation_page(self, logged_in_client, collection):
        for address in ('adaptation', 'adaptation/draft'):
            assert logged_in_client.get(f'/collections/{KEY}/{address}?case={bank("omega")}',
                                        headers=HTML).status_code == 404, address
