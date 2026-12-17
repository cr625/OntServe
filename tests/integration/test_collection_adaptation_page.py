"""The adaptation page of a case of a collection and the links that lead to
it, end to end on the test app (web/main_routes.collection_adaptation,
web/main_routes.collection_adaptation_draft, web/collection_adaptation.py,
collection_adaptation.html, and the links of collection_case.html and
collection_map.html).

The collection is that of test_collection_map_page with a scheme of the
adaptation and a seventh case, Zeta note, which has no component. Its case
base states three reuse scopes in one order, Task, Design and Unit, and the
scope of each task, run record, rule and assessment of its cases apart from
the assessment of the case Gamma approach, which states none. The scheme has
the groups Tasks and Rules, each with a replacement relation, the groups Run
records and Assessments without one, and the group Unit cases of the kind
case. The documents have names of their own, since the other test modules of
the case pages store the collection under the key physical-systems.

The rules of the page are stated by tests/unit/test_collection_adaptation.py
on an index without a database. These tests state the page that the server
sends and the draft at its address.
"""

import re
from dataclasses import replace
from html import unescape

import pytest
from rdflib import Graph, Literal, OWL, RDF, RDFS, URIRef
from sqlalchemy import select

from services import collections as coll
from services import external_collection as ec
from tests.integration.test_collection_case_nesting import MORE_BANK, MORE_SCHEMA, MORE_SYSTEMS
from tests.integration.test_collection_case_pages import (
    BANK, HTML, INDEX, KEY, NS, PREFIXES, REFERENCE, SCHEMA, SYSTEMS, T, _element, _main, _manifest, _tag, _text)
from tests.integration.test_collection_map_page import FINDER, _address, _page

PAGE = f'/collections/{KEY}/adaptation'
DRAFT = PAGE + '/draft'
MAP = f'/collections/{KEY}/map'
NAMES = ('adapt-reference', 'adapt-schema', 'adapt-bank', 'adapt-systems')
B = 'https://example.org/cases/bank#'
EX = 'https://example.org/adapted-case#'
SCOPE_TERMS = '''t:Scope a owl:Class ; rdfs:label "reuse scope"@en ; rdfs:subClassOf ref:Content .
t:scope a owl:ObjectProperty ; rdfs:label "has reuse scope"@en .
t:wider a owl:ObjectProperty ; rdfs:label "has next wider scope"@en .
t:adapts a owl:ObjectProperty ; rdfs:label "adapts case"@en ; rdfs:subPropertyOf t:derivedFrom .
t:revisionOf a owl:ObjectProperty ; rdfs:label "revision of"@en .
'''
SCOPES = '''b:scope-task a owl:NamedIndividual, t:Scope ; rdfs:label "Task"@en ;
    rdfs:comment "The same task. More."@en .
b:scope-design a owl:NamedIndividual, t:Scope ; rdfs:label "Design"@en ; rdfs:comment "The same design."@en ;
    t:wider b:scope-task .
b:scope-unit a owl:NamedIndividual, t:Scope ; rdfs:label "Unit"@en ; rdfs:comment "The same unit."@en ;
    t:wider b:scope-design .
b:task-20 t:scope b:scope-task .
b:task-10 t:scope b:scope-design .
b:task-2 t:scope b:scope-task .
b:rec-a t:scope b:scope-design .
b:rec-b t:scope b:scope-design .
b:rec-c t:scope b:scope-design .
b:rec-d t:scope b:scope-unit .
b:rec-e t:scope b:scope-task .
b:r1 t:scope b:scope-unit ; rdfs:comment "The grasp rule of the unit. A second sentence."@en .
b:r2 t:scope b:scope-design .
b:as-a1 t:scope b:scope-unit .
b:as-a2 t:scope b:scope-design .
b:as-b t:scope b:scope-unit .
b:as-d t:scope b:scope-unit .
b:zeta a owl:NamedIndividual, t:Case ; rdfs:label "Zeta note"@en .
'''


def _group(name, key, position, label, paths, extra=''):
    listed = ', '.join(f'"{path}"' for path in paths)
    return f'''c:{name} a skos:Concept ; skos:topConceptOf c:case-adaptation ; skos:notation "{key}" ;
    c:categoryOrder {position} ; rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()} of a case."@en ;
    c:partPath {listed} ; c:adaptationNote "An adapted case has {label.lower()} of its own."@en{extra} .
'''


SCHEME = '''c:case-adaptation a skos:ConceptScheme ; rdfs:label "Adaptation of an example case"@en ;
    rdfs:comment "A component states its reuse scope."@en ;
    c:scopeRelation t:scope ; c:scopeOrder t:wider ; c:adaptationRelation t:adapts .
''' + ''.join([
    _group('tasks-group', 'tasks', 1, 'Tasks', [T + 'hasTask'], ' ; c:replacementRelation t:derivedFrom'),
    _group('rules-group', 'rules', 2, 'Rules', [f'{T}hasAssessment {T}appliesRule'],
           ' ; c:replacementRelation t:revisionOf'),
    _group('records-group', 'records', 3, 'Run records', [T + 'hasRecord']),
    _group('assessments-group', 'assessments', 4, 'Assessments', [T + 'hasAssessment']),
    _group('units-group', 'units', 5, 'Unit cases', [T + 'hasSubCase'], ' ; c:partValue "case"'),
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
    """The collection with the scheme of the adaptation and the reuse scopes, imported once for the module."""
    from web.models import db
    src, stored = tmp_path_factory.mktemp('adapt-sources'), tmp_path_factory.mktemp('adapt-ontologies')
    iri = coll.get_config().get(KEY).collection_ontology
    sources = {'adapt-reference': REFERENCE, 'adapt-schema': SCHEMA + MORE_SCHEMA + SCOPE_TERMS,
               'adapt-bank': BANK.format(iri=iri) + MORE_BANK + SCOPES,
               'adapt-systems': SYSTEMS.format(iri=iri) + MORE_SYSTEMS + FINDER + SCHEME
               + f'<{iri}> c:caseAdaptation c:case-adaptation .\n'}
    for name, body in sources.items():
        (src / f'{name}.ttl').write_text(PREFIXES + body, encoding='utf-8')
    with app.app_context():
        _remove_rows()
        results = ec.import_collection(db.session, _manifest('hub', 'Foundation', ['adapt-reference']),
                                       src, stored, NS, report=lambda line: None)
        results += ec.import_collection(db.session, _manifest(KEY, 'Physical Systems',
                                                              ['adapt-schema', 'adapt-bank', 'adapt-systems']),
                                        src, stored, NS, report=lambda line: None)
        db.session.commit()
    yield {result['name']: result for result in results}
    with app.app_context():
        _remove_rows()


def bank(name):
    return 'adapt-bank.' + name


TASK, DESIGN, UNIT = (bank('scope-' + name) for name in ('task', 'design', 'unit'))


def _of(case, scope=None):
    """The parameters of the page of a case, with a chosen scope or without one."""
    return f'?case={bank(case)}' + (f'&same={scope}' if scope else '')


def _scopes(main):
    """The scopes of a page in their order: the key, the numbers of the components that state it and that
    apply for it, whether it is the chosen scope, and its depth."""
    held = _element(main, 'class="list-unstyled ca-scopes', '</ol>')
    return [(key, int(stated), int(applies), bool(selected), int(depth)) for depth, key, stated, applies, selected in
            re.findall(r'<li class="ca-scope ca-depth-(\d)" data-scope="([^"]+)" data-stated="(\d+)" '
                       r'data-applies="(\d+)"( data-selected="yes")?>', held)]


def _cases(main):
    """The rows of the table of the cases: the key, the depth, the number of components and the need."""
    table = _element(main, 'id="adaptation-cases"', '</table>')
    return [(key, int(depth), int(count), needs) for key, depth, count, needs in re.findall(
        r'<tr data-case="([^"]+)" data-depth="(\d+)" data-count="(\d+)"(?: data-needs="(\w+)")?>', table)]


def _groups(main):
    """The groups of a page in their order: the key and the numbers of its section."""
    return [(key, int(count), applies, adapt, unstated) for key, count, applies, adapt, unstated in re.findall(
        r'<section class="case-section" id="group-[\w-]+" data-group="([\w-]+)" data-count="(\d+)"'
        r'(?: data-applies="(\d+)" data-adapt="(\d+)" data-unstated="(\d+)")?', main)]


def _components(main, group):
    """The rows of a group: the name of the component, its status, and whether the draft has a new node for
    it and whether the row is marked."""
    section = _element(main, f'id="group-{group}"', '</section>')
    return [(key.split('.')[1], status, bool(replaced), bool(marked)) for key, status, replaced, marked in re.findall(
        r'<tr data-component="([^"]+)"(?: data-status="(\w+)")?( data-replaced="yes")?( class="ca-row-adapt")?>',
        section)]


def _prose(html):
    """The text of a part of a page as a reader has it: a link and an emphasis leave no space behind them,
    and every other tag counts as a space."""
    return _text(re.sub(r'</?(?:a|strong)\b[^>]*>', '', html))


def _draft(main):
    """The text of the draft that a page shows."""
    held = _element(main, 'class="ca-draft"', '</pre>')
    return unescape(held[held.index('<code>') + len('<code>'):held.index('</code>')])


def b(name):
    return URIRef(B + name)


def t(name):
    return URIRef(T + name)


def ex(name):
    return URIRef(EX + name)


@pytest.mark.integration
class TestAdaptationPage:

    def test_the_import_stores_the_collection(self, collection):
        assert all(result['ok'] for result in collection.values()), collection

    def test_the_page_with_its_heading_its_trail_and_its_links(self, logged_in_client, collection):
        html = _page(logged_in_client, PAGE + _of('omega'))
        assert '<title>Adaptation of Omega task - Physical Systems cases - OntServe</title>' in html
        main = html[html.index('<main'):html.index('</main>')]
        assert '<h1 class="mb-1">Omega task: adaptation to another setup</h1>' in main
        trail = _element(main, 'aria-label="Collections"', '</nav>')
        assert _text(trail).endswith('Physical Systems › Cases › Omega task › Adaptation')
        assert f'<a href="{INDEX}">Cases</a>' in trail and '<a href="/entity/adapt-bank/omega">Omega task</a>' in trail
        held = _tag(main, 'class="ca-page cc-case"')
        assert (held['data-case'], held['data-components']) == (bank('omega'), '13')
        assert 'data-scope' not in held and 'data-applies' not in held
        header = _element(main, '<header', '</header>')
        assert 'The whole task.' in _text(header) and 'A component states its reuse scope.' in _text(header)
        link = _element(header, 'id="adaptation-case-link"', '</a>')
        assert (_tag(link, 'id="adaptation-case-link"')['href'], _text(link)) == ('/entity/adapt-bank/omega',
                                                                                 'Case page')
        link = _element(header, 'id="adaptation-map-link"', '</a>')
        assert (_tag(link, 'id="adaptation-map-link"')['href'], _text(link)) == (f'{MAP}#case={bank("omega")}',
                                                                                'Show on the map')
        # The jump line names the parts of the page with their numbers
        line = _element(main, '<p class="case-summary">', '</p>')
        assert re.findall(r'<a href="(#\w+)">([^<]+)</a>', line) == [
            ('#scopes', 'Reuse scopes 3'), ('#cases', 'Cases 4'), ('#components', 'Components 13'),
            ('#draft', 'Draft')]
        # The page has no form and no script of its own
        assert '<form' not in main and '<script' not in main
        for sheet in ('ontology_case.css', 'collection_cases.css', 'collection_adaptation.css'):
            assert f'href="/static/css/{sheet}' in html[:html.index('<main')]

    def test_the_values_of_the_case_in_the_fields_of_the_finder(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('omega'))
        held = _element(main, 'class="cc-case-facets', '</dl>')
        assert re.findall(r'<div class="cc-facet-row" data-facet="(\w+)">\s*<dt>([^<]+)</dt>', held) == [
            ('design', 'Design'), ('task', 'Task')]
        chips = re.findall(r'<a href="([^"]+)" class="chip" data-value="([^"]+)">([^<]+)</a>', held)
        assert [(_address(href), key, label) for href, key, label in chips] == [
            ((INDEX, {'design': 'Arm'}, ''), 'Arm', 'arm'),
            ((INDEX, {'task': bank('task-20')}, ''), bank('task-20'), 'Task 20: move the brick')]
        # A field in which the case has no value says so
        other = _element(_main(logged_in_client, PAGE + _of('gamma')), 'class="cc-case-facets', '</dl>')
        assert _text(other) == 'Design none stated Task Task 2: reach the brick'

    def test_the_scopes_from_the_widest_to_the_narrowest(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('omega'))
        assert _scopes(main) == [(TASK, 2, 2, False, 0), (DESIGN, 6, 8, False, 1), (UNIT, 4, 12, False, 2)]
        section = _element(main, 'id="scopes"', '</section>')
        items = re.findall(r'<li class="ca-scope.*?</li>', section, re.S)
        assert [_text(item) for item in items] == [
            'Task 2 of 13 components apply as they are, 2 components state this scope The same task. More.',
            'Design 8 of 13 components apply as they are, 6 components state this scope The same design.',
            'Unit 12 of 13 components apply as they are, 4 components state this scope The same unit.']
        # The label of a scope is the link that chooses it
        links = re.findall(r'<a href="([^"]+)" class="cc-value ca-scope-link"( aria-current="true")?>([^<]+)</a>',
                           section)
        assert [(_address(href), bool(current), label) for href, current, label in links] == [
            ((PAGE, {'case': bank('omega'), 'same': scope}, 'scopes'), False, label)
            for scope, label in ((TASK, 'Task'), (DESIGN, 'Design'), (UNIT, 'Unit'))]
        assert 'id="result"' not in main and 'id="adaptation-no-scope"' not in main

    def test_the_cases_and_the_components_without_a_chosen_scope(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('omega'))
        assert _cases(main) == [(bank('omega'), 0, 2, ''), (bank('gamma'), 1, 4, ''), (bank('alpha'), 1, 6, ''),
                                (bank('beta'), 1, 4, '')]
        table = _element(main, 'id="adaptation-cases"', '</table>')
        assert re.findall(r'<th scope="col"[^>]*>([^<]+)</th>', table) == ['Case', 'Components']
        # The case of the page is no link, and a case below opens its own page
        rows = re.findall(r'<tr data-case=.*?</tr>', table, re.S)
        assert '<a ' not in rows[0] and _text(rows[0]) == 'Omega task 2'
        assert _address(_tag(rows[1], 'class="case-link fw-semibold"')['href']) == (PAGE, {'case': bank('gamma')}, '')
        assert 'An adapted case has unit cases of its own.' in _text(_element(main, 'id="cases"', '</section>'))
        assert _groups(main) == [('tasks', 3, '', '', ''), ('rules', 2, '', '', ''), ('records', 4, '', '', ''),
                                 ('assessments', 4, '', '', '')]
        assert [name for name, *_ in _components(main, 'tasks')] == ['task-2', 'task-10', 'task-20']
        assert all(row[1:] == ('', False, False) for group in ('tasks', 'rules', 'records', 'assessments')
                   for row in _components(main, group))
        section = _element(main, 'id="group-rules"', '</section>')
        assert re.findall(r'<th scope="col">([^<]+)</th>', section) == ['Component', 'Reuse scope', 'Cases']
        assert 'data-note' not in main
        assert _text(_element(section, 'id="group-rules-title"', '</h3>')) == 'Rules 2'
        rule = _element(section, f'data-component="{bank("r1")}"', '</tr>')
        assert _prose(rule) == 'Grasp rule rule The grasp rule of the unit. Unit Alpha pickup, Beta closure'
        assert '<a href="/entity/adapt-bank/r1">Grasp rule</a>' in rule
        assert _tag(rule, 'class="cell-value"')['data-scope'] == UNIT
        assert '<a href="/entity/adapt-bank/scope-unit">Unit</a>' in rule
        # A component without a stated scope says so
        check = _element(main, f'data-component="{bank("as-c")}"', '</tr>')
        assert _prose(check) == 'Gamma withdrawal check assessment none stated Gamma approach'
        draft = _element(main, 'id="draft"', '</section>')
        assert 'data-new-cases' not in draft and 'class="ca-draft"' not in draft
        assert _text(draft) == ('Draft of an adapted case The page has a draft once a reuse scope is chosen and a '
                                'component of the case does not apply for it.')

    def test_a_chosen_scope_states_which_components_apply(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('omega', DESIGN))
        held = _tag(main, 'class="ca-page cc-case"')
        assert [held[name] for name in ('data-case', 'data-components', 'data-scope', 'data-applies', 'data-adapt',
                                        'data-unstated')] == [bank('omega'), '13', DESIGN, '8', '4', '1']
        assert _scopes(main) == [(TASK, 2, 2, False, 0), (DESIGN, 6, 8, True, 1), (UNIT, 4, 12, False, 2)]
        section = _element(main, 'id="scopes"', '</section>')
        assert re.findall(r'class="cc-value ca-scope-link" aria-current="true">([^<]+)</a>', section) == ['Design']
        assert _prose(_element(main, 'id="result"', '</p>')) == (
            'For another setup that agrees with the setup of the case down to the scope Design, 8 of the 13 '
            'components apply as they are and 4 do not apply. 1 component states no reuse scope. Each of the 4 '
            'cases needs an adapted case.')
        link = _tag(main, 'id="adaptation-no-scope"')
        assert _address(link['href']) == (PAGE, {'case': bank('omega')}, 'scopes')
        assert _groups(main) == [('tasks', 3, '3', '0', '0'), ('rules', 2, '1', '1', '0'),
                                 ('records', 4, '3', '1', '0'), ('assessments', 4, '1', '2', '1')]
        assert _components(main, 'tasks') == [('task-2', 'applies', False, False),
                                              ('task-10', 'applies', False, False),
                                              ('task-20', 'applies', False, False)]
        # The draft has a new node for a component of a group with a replacement relation alone
        assert _components(main, 'rules') == [('r1', 'adapt', True, True), ('r2', 'applies', False, False)]
        assert _components(main, 'records') == [('rec-a', 'applies', False, False), ('rec-b', 'applies', False, False),
                                                ('rec-d', 'adapt', False, True), ('rec-c', 'applies', False, False)]
        assert _components(main, 'assessments') == [('as-a1', 'adapt', False, True), ('as-a2', 'applies', False, False),
                                                    ('as-b', 'adapt', False, True), ('as-c', 'unstated', False, False)]
        section = _element(main, 'id="group-assessments"', '</section>')
        assert re.findall(r'<th scope="col">([^<]+)</th>', section) == ['Component', 'Reuse scope', 'Status', 'Cases']
        assert _text(_element(section, 'id="group-assessments-title"', '</h3>')) == (
            'Assessments 4 · 1 applies as it is, 2 do not apply, 1 without a scope')
        # A status is stated in words
        rule = _element(main, f'data-component="{bank("r1")}"', '</tr>')
        assert _text(_element(rule, 'class="ca-status-cell"', '</td>')) == 'Does not apply New node in the draft'
        record = _element(main, f'data-component="{bank("rec-d")}"', '</tr>')
        assert _text(_element(record, 'class="ca-status-cell"', '</td>')) == 'Does not apply'
        assert _text(_element(_element(main, f'data-component="{bank("r2")}"', '</tr>'),
                              'class="ca-status-cell"', '</td>')) == 'Applies as it is'
        assert _text(_element(_element(main, f'data-component="{bank("as-c")}"', '</tr>'),
                              'class="ca-status-cell"', '</td>')) == 'No scope stated'

    def test_a_group_with_a_component_that_does_not_apply_has_its_note(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('omega', DESIGN))
        assert re.findall(r'data-note="([\w-]+)"', main) == ['rules', 'records', 'assessments']
        rules = _element(main, 'data-note="rules"', '</p>')
        assert _prose(rules) == ('An adapted case has rules of its own. The draft has a new node in the place of a '
                                 'component of this group that does not apply, and the new node names that component '
                                 'with revision of.')
        assert '<a href="/entity/adapt-schema/revisionOf">revision of</a>' in rules
        assert _text(_element(main, 'data-note="records"', '</p>')) == (
            'An adapted case has run records of its own. The draft has a comment line in the place of a statement '
            'to a component of this group that does not apply.')

    def test_the_cases_of_a_chosen_scope(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('omega', DESIGN))
        assert _cases(main) == [(bank('omega'), 0, 2, 'yes'), (bank('gamma'), 1, 4, 'yes'),
                                (bank('alpha'), 1, 6, 'yes'), (bank('beta'), 1, 4, 'yes')]
        table = _element(main, 'id="adaptation-cases"', '</table>')
        assert re.findall(r'<th scope="col"[^>]*>([^<]+)</th>', table) == [
            'Case', 'Components', 'Apply as they are', 'Do not apply', 'No scope stated', 'Status']
        rows = re.findall(r'<tr data-case=.*?</tr>', table, re.S)
        assert [_text(row) for row in rows] == ['Omega task 2 1 1 0 Needs an adapted case',
                                                'Gamma approach 4 3 0 1 Needs an adapted case',
                                                'Alpha pickup 6 4 2 0 Needs an adapted case',
                                                'Beta closure 4 2 2 0 Needs an adapted case']
        # The link of a case below keeps the chosen scope
        assert _address(_tag(rows[2], 'class="case-link fw-semibold"')['href']) == (
            PAGE, {'case': bank('alpha'), 'same': DESIGN}, '')
        # A component without a stated scope leaves its case in need of an adapted case, and a case above a
        # case in need is in need as well
        narrow = _main(logged_in_client, PAGE + _of('omega', UNIT))
        assert _cases(narrow) == [(bank('omega'), 0, 2, 'yes'), (bank('gamma'), 1, 4, 'yes'),
                                  (bank('alpha'), 1, 6, 'no'), (bank('beta'), 1, 4, 'no')]
        assert _prose(_element(narrow, 'id="result"', '</p>')).endswith(
            '12 of the 13 components apply as they are and 0 do not apply. 1 component states no reuse scope. '
            '2 of the 4 cases need an adapted case.')
        rows = re.findall(r'<tr data-case=.*?</tr>', _element(narrow, 'id="adaptation-cases"', '</table>'), re.S)
        assert _text(rows[3]) == 'Beta closure 4 4 0 0 Applies as it is'
        wide = _main(logged_in_client, PAGE + _of('omega', TASK))
        held = _tag(wide, 'class="ca-page cc-case"')
        assert [held[name] for name in ('data-applies', 'data-adapt', 'data-unstated')] == ['2', '10', '1']
        assert [name for name, _, replaced, _ in _components(wide, 'tasks') + _components(wide, 'rules')
                if replaced] == ['task-10', 'r1', 'r2']

    def test_a_case_below_another_case(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('alpha', DESIGN))
        trail = _element(main, 'aria-label="Collections"', '</nav>')
        assert _text(trail).endswith('Physical Systems › Cases › Omega task › Alpha pickup › Adaptation')
        assert '<a href="/entity/adapt-bank/omega">Omega task</a>' in trail
        assert '<a href="/entity/adapt-bank/alpha">Alpha pickup</a>' in trail
        # A case without a case below it has no table of cases and no column of the cases
        assert 'id="cases"' not in main and 'id="adaptation-cases"' not in main
        assert '<th scope="col">Cases</th>' not in main and 'ca-cases' not in main
        line = _element(main, '<p class="case-summary">', '</p>')
        assert re.findall(r'<a href="(#\w+)">([^<]+)</a>', line) == [
            ('#scopes', 'Reuse scopes 3'), ('#components', 'Components 6'), ('#draft', 'Draft')]
        assert _prose(_element(main, 'id="result"', '</p>')) == (
            'For another setup that agrees with the setup of the case down to the scope Design, 4 of the 6 '
            'components apply as they are and 2 do not apply. The case needs an adapted case.')
        draft = _element(main, 'id="draft"', '</section>')
        assert (_tag(draft, 'id="draft"')['data-new-cases'], _tag(draft, 'id="draft"')['data-new-components']) == (
            '1', '1')
        assert 'with a new node in the place of 1 case and of 1 component.' in _text(draft)
        # The case Delta review is below the case Omega task on the case index, through a section of the kind
        # case that is no group of the adaptation
        delta = _main(logged_in_client, PAGE + _of('delta', DESIGN))
        assert _text(_element(delta, 'aria-label="Collections"', '</nav>')).endswith(
            'Cases › Omega task › Delta review › Adaptation')
        assert _prose(_element(delta, 'id="result"', '</p>')).endswith(
            '1 of the 4 components applies as it is and 3 do not apply. The case needs an adapted case.')

    def test_a_case_that_applies_as_it_is_has_no_draft(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('epsilon', TASK))
        assert _groups(main) == [('records', 1, '1', '0', '0')]
        assert _prose(_element(main, 'id="result"', '</p>')) == (
            'For another setup that agrees with the setup of the case down to the scope Task, 1 of the 1 component '
            'applies as it is and 0 do not apply. The case applies as it is.')
        scopes = _element(main, 'id="scopes"', '</section>')
        assert '1 of 1 component applies as it is, 1 component states this scope' in _text(scopes)
        assert '1 of 1 component applies as it is, no component states this scope' in _text(scopes)
        draft = _element(main, 'id="draft"', '</section>')
        assert 'class="ca-draft"' not in draft and 'id="adaptation-draft-link"' not in draft
        assert _text(draft) == ('Draft of an adapted case The page has no draft. Each component applies as it is '
                                'for the scope Task, so the case applies as it is.')
        assert _text(_element(main, 'class="cc-case-facets', '</dl>')) == 'Design none stated Task none stated'
        assert logged_in_client.get(DRAFT + _of('epsilon', TASK), headers=HTML).status_code == 404

    def test_a_case_without_a_component(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('zeta', DESIGN))
        held = _tag(main, 'class="ca-page cc-case"')
        assert [held[name] for name in ('data-components', 'data-applies', 'data-adapt', 'data-unstated')] == [
            '0', '0', '0', '0']
        assert _groups(main) == [] and 'id="result"' not in main
        assert 'No group of the adaptation lists a component of the case.' in _text(
            _element(main, 'id="components"', 'id="draft"'))
        assert _text(_element(main, 'id="draft"', '</section>')) == (
            'Draft of an adapted case The page has no draft, since no group of the adaptation lists a component '
            'of the case.')
        assert _address(_tag(main, 'id="adaptation-no-scope"')['href']) == (PAGE, {'case': bank('zeta')}, 'scopes')
        assert logged_in_client.get(DRAFT + _of('zeta', DESIGN), headers=HTML).status_code == 404


@pytest.mark.integration
class TestAdaptationDraft:

    def test_the_draft_on_the_page(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE + _of('omega', DESIGN))
        section = _element(main, 'id="draft"', '</section>')
        held = _tag(section, 'id="draft"')
        assert (held['data-new-cases'], held['data-new-components']) == ('4', '1')
        assert _text(_element(section, '<p class="small text-body-secondary">', '</p>')) == (
            'The draft is a starting text in Turtle, with a new node in the place of 4 cases and of 1 component. '
            'Nothing is stored. Open the draft as plain text')
        link = _tag(section, 'id="adaptation-draft-link"')
        assert _address(link['href']) == (DRAFT, {'case': bank('omega'), 'same': DESIGN}, '')
        # The frame of the draft can be reached with the keyboard and has the heading of its part as its name
        frame = _tag(section, 'class="ca-draft"')
        assert (frame['tabindex'], frame['role'], frame['aria-labelledby']) == ('0', 'region', 'draft-title')
        assert 'id="draft-title">Draft of an adapted case</h2>' in section
        text = _draft(main)
        assert text.startswith('# Draft of an adapted case\n# Source case: "Omega task" <https://example.org/cases/'
                               'bank#omega>\n# Chosen scope: "Design". The other setup agrees with the setup of the '
                               'source case down to this\n# scope.\n')
        assert '@prefix ex: <https://example.org/adapted-case#> .' in text

    def test_the_draft_at_its_address_is_the_text_of_the_page(self, logged_in_client, collection):
        response = logged_in_client.get(DRAFT + _of('omega', DESIGN), headers=HTML)
        assert response.status_code == 200
        assert response.headers['Content-Type'] == 'text/plain; charset=utf-8'
        assert response.headers['X-Content-Type-Options'] == 'nosniff'
        text = response.get_data(as_text=True)
        assert text == _draft(_main(logged_in_client, PAGE + _of('omega', DESIGN)))
        assert text.endswith('\n') and '<' + 'html' not in text

    def test_the_draft_reads_as_turtle_with_a_node_for_each_case_and_each_replaced_component(
            self, logged_in_client, collection):
        text = logged_in_client.get(DRAFT + _of('omega', DESIGN), headers=HTML).get_data(as_text=True)
        graph = Graph().parse(data=text, format='turtle')
        new = {ex(name + '-adapted') for name in ('omega', 'gamma', 'alpha', 'beta', 'r1')}
        assert set(graph.subjects()) == new
        assert set(graph.objects(ex('alpha-adapted'), RDF.type)) == {OWL.NamedIndividual, t('ShelfCase')}
        assert graph.value(ex('omega-adapted'), RDFS.label) == Literal('Omega task, adapted', lang='en')
        # The node of a case names its source with the adaptation relation and with the relation that the
        # adaptation relation states as its superproperty
        for name in ('omega', 'gamma', 'alpha', 'beta'):
            assert set(graph.predicates(ex(name + '-adapted'), b(name))) == {t('adapts'), t('derivedFrom')}
        assert set(graph.predicate_objects(ex('r1-adapted'))) == {
            (RDF.type, OWL.NamedIndividual), (RDF.type, t('Rule')),
            (RDFS.label, Literal('Grasp rule, adapted', lang='en')),
            (t('scope'), b('scope-unit')), (t('revisionOf'), b('r1'))}
        # A component that applies is named, a case below has its new node, and the run record of the unit
        # scope has a comment line alone
        assert set(graph.objects(ex('omega-adapted'), t('hasSubCase'))) == {
            ex('gamma-adapted'), ex('alpha-adapted'), ex('beta-adapted')}
        assert set(graph.objects(ex('omega-adapted'), t('hasTask'))) == {b('task-20')}
        assert set(graph.subject_objects(t('hasRecord'))) == {
            (ex('gamma-adapted'), b('rec-c')), (ex('alpha-adapted'), b('rec-a')), (ex('beta-adapted'), b('rec-b'))}
        said = ' '.join(line.strip().lstrip('#').strip() for line in text.splitlines() if line.lstrip().startswith('#'))
        assert '"Delta recording" does not apply, so the draft leaves out t:hasRecord b:rec-d.' in said
        assert 'An adapted case has run records of its own.' in said
        # The documents of the collection declare the prefixes of the terms
        for prefix, namespace in (('t', T), ('b', B), ('ex', EX)):
            assert f'@prefix {prefix}: <{namespace}> .' in text

    def test_the_draft_of_another_scope_and_of_a_case_below(self, logged_in_client, collection):
        narrow = Graph().parse(data=logged_in_client.get(DRAFT + _of('omega', UNIT), headers=HTML).get_data(
            as_text=True), format='turtle')
        # A case below that applies as it is is named as it is
        assert set(narrow.subjects()) == {ex('omega-adapted'), ex('gamma-adapted')}
        assert set(narrow.objects(ex('omega-adapted'), t('hasSubCase'))) == {ex('gamma-adapted'), b('alpha'),
                                                                             b('beta')}
        below = Graph().parse(data=logged_in_client.get(DRAFT + _of('alpha', DESIGN), headers=HTML).get_data(
            as_text=True), format='turtle')
        assert set(below.subjects()) == {ex('alpha-adapted'), ex('r1-adapted')}


@pytest.mark.integration
class TestAdaptationAddresses:

    def test_answers_without_a_page(self, logged_in_client, collection, monkeypatch):
        for address in (PAGE, DRAFT):
            for query in ('', '?same=' + DESIGN, '?case=nowhere', '?case=' + bank('task-20'), _of('omega', 'nowhere'),
                          _of('omega', 'scope-design'), _of('omega') + '&page=2', _of('omega', DESIGN) + '&design=Arm'):
                assert logged_in_client.get(address + query, headers=HTML).status_code == 404, address + query
        assert logged_in_client.get(f'/collections/nowhere/adaptation{_of("omega")}', headers=HTML).status_code == 404
        assert logged_in_client.get(f'/collections/robotics/adaptation{_of("omega")}', headers=HTML).status_code == 404
        # A parameter with an empty value counts as absent, so the page has no chosen scope and no draft
        empty = _main(logged_in_client, PAGE + _of('omega') + '&same=')
        assert 'data-scope' not in _tag(empty, 'class="ca-page cc-case"') and 'id="result"' not in empty
        assert logged_in_client.get(DRAFT + _of('omega') + '&same=', headers=HTML).status_code == 404
        assert logged_in_client.get(DRAFT + _of('omega'), headers=HTML).status_code == 404
        # A collection ontology without declarations has no adaptation page
        config = coll.get_config()
        changed = replace(config, collections=tuple(
            replace(c, collection_ontology='https://example.org/cases/schema') if c.key == KEY else c
            for c in config.collections))
        monkeypatch.setattr(coll, 'get_config', lambda path=None: changed)
        for address in (PAGE, DRAFT):
            assert logged_in_client.get(address + _of('omega', DESIGN), headers=HTML).status_code == 404

    def test_the_pages_of_a_private_collection_need_a_login(self, client, collection):
        for path in (PAGE + _of('omega', DESIGN), DRAFT + _of('omega', DESIGN)):
            response = client.get(path, headers=HTML)
            assert response.status_code == 302 and response.headers['Location'].startswith('/auth/login?next='), path

    def test_the_static_file_of_the_page(self, client):
        assert client.get('/static/css/collection_adaptation.css').status_code == 200

    def test_the_page_belongs_to_the_collection_in_the_navbar(self, logged_in_client, collection):
        html = _page(logged_in_client, PAGE + _of('omega'))
        nav = html[html.index('<ul class="navbar-nav me-auto">'):html.index('<main')]
        assert re.search(rf'href="/collections/{KEY}">\s*Physical Systems\s*</a>', nav)


@pytest.mark.integration
class TestLinksToTheAdaptationPage:

    def test_a_case_page_links_the_adaptation_page(self, logged_in_client, collection):
        for name in ('omega', 'beta'):
            main = _main(logged_in_client, f'/entity/adapt-bank/{name}')
            link = _element(main, 'id="case-adaptation-link"', '</a>')
            assert _address(_tag(link, 'id="case-adaptation-link"')['href']) == (PAGE, {'case': bank(name)}, '')
            assert _text(link) == 'Adapt this case'
            # The button follows the button of the map
            assert main.index('id="case-map-link"') < main.index('id="case-adaptation-link"')
        # The generic page of the term has no such link
        assert 'id="case-adaptation-link"' not in _main(logged_in_client, '/entity/adapt-bank/beta?view=standard')

    def test_a_case_of_the_finder_links_the_adaptation_page(self, logged_in_client, collection):
        main = _main(logged_in_client, MAP + f'?design=Arm&task={bank("task-20")}')
        result = _element(main, 'id="finder-result"', '</section>')
        item = _element(result, 'data-finder-case=', '</li>')
        link = _element(item, f'data-adapt="{bank("omega")}"', '</a>')
        assert _address(_tag(link, 'data-adapt=')['href']) == (PAGE, {'case': bank('omega')}, '')
        assert _text(item) == ('Omega task Unit cases 3 Reviewed runs 1 Show on the map Adapt this case '
                               'The whole task.')
        # A case of the nearest cases has the link as well
        near = _element(_main(logged_in_client, MAP + f'?design=Arm&task={bank("task-2")}'), 'id="finder-result"',
                        '</section>')
        assert re.findall(r'data-adapt="([^"]+)"', near) == [bank('omega')]

    def test_a_collection_without_an_adaptation_has_no_link_and_no_page(self, logged_in_client, collection,
                                                                        monkeypatch):
        # Each module of routes has the function under a name of its own
        import web.collection_adaptation as ca
        import web.ontology_routes.detail_routes as detail
        for module in (ca, detail):
            monkeypatch.setattr(module, 'adaptation', lambda index, cases: None)
        assert 'id="case-adaptation-link"' not in _main(logged_in_client, '/entity/adapt-bank/omega')
        main = _main(logged_in_client, MAP + f'?design=Arm&task={bank("task-20")}')
        assert 'data-adapt=' not in main and 'Adapt this case' not in main
        assert logged_in_client.get(PAGE + _of('omega'), headers=HTML).status_code == 404
