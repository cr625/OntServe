"""The cases below a case on the case index and on the case pages of a
collection, end to end on the test app (web/main_routes.collection_cases,
web/ontology_routes/detail_routes.entity_detail, web/collection_cases.py,
collection_cases.html, collection_case.html, macros/collection_case.html).

The collection is that of test_collection_case_pages with a sixth case. The
case Omega task names three of the five cases as its sub cases, has the record
of the case Delta review as its record, was derived from a dataset and names
the class of its arm. The collection ontology adds a facet of the kind concept
with four declared values, a facet of the kind class with a path that ends at
a class, two sections of the kind case and the section Sources. The documents
have names of their own, since both test modules store the collection under
the key physical-systems.
"""

import re

import pytest
from sqlalchemy import select

from services import collections as coll
from services import external_collection as ec
from tests.integration.test_collection_case_pages import (
    BANK, HTML, INDEX, KEY, NS, PREFIXES, REFERENCE, SCHEMA, SYSTEMS, T, _element, _facet as _values, _facets,
    _main, _manifest, _rows, _tag, _text)

NAMES = ('nest-reference', 'nest-schema', 'nest-bank', 'nest-systems')
MORE_SCHEMA = '''t:Dataset a owl:Class ; rdfs:label "dataset"@en ; rdfs:subClassOf ref:Content .
t:Machine a owl:Class ; rdfs:label "machine"@en ; rdfs:subClassOf ref:Entity .
t:Arm a owl:Class ; rdfs:label "arm"@en ; rdfs:subClassOf t:Machine .
t:hasSubCase a owl:ObjectProperty ; rdfs:label "has sub case"@en .
t:arm a owl:ObjectProperty ; rdfs:label "has arm"@en .
t:design a owl:AnnotationProperty ; rdfs:label "design"@en .
'''
MORE_BANK = '''b:task-20 a owl:NamedIndividual, t:Task ; rdfs:label "Task 20: move the brick"@en .
b:data a owl:NamedIndividual, t:Dataset ; rdfs:label "Recorded dataset"@en .
b:arm-1 a owl:NamedIndividual, t:Arm ; rdfs:label "Arm 1"@en .
b:omega a owl:NamedIndividual, t:Case ; rdfs:label "Omega task"@en ; rdfs:comment "The whole task."@en ;
    t:hasTask b:task-20 ; t:hasSubCase b:alpha, b:beta, b:gamma ; t:hasRecord b:rec-d ;
    t:derivedFrom b:data ; t:design t:Arm .
b:delta t:documents b:ep-7 .
b:beta t:arm b:arm-1 .
'''


def _value(name, key, position, label, paths):
    listed = ', '.join(f'"{path}"' for path in paths)
    return f'''c:{name} a owl:NamedIndividual, skos:Concept ; skos:inScheme c:case-facets ; skos:broader c:entry-facet ;
    skos:notation "{key}" ; c:categoryOrder {position} ; rdfs:label "{label}"@en ;
    rdfs:comment "The {label.lower()}."@en ; c:facetPath {listed} .
'''


def _listing(name, key, position, label, part, paths, kind=None):
    listed = ', '.join(f'"{path}"' for path in paths)
    stated = f' ; c:partValue "{kind}"' if kind else ''
    return f'''c:{name} a skos:Concept ; skos:inScheme c:case-parts ; skos:broader c:{part} ; skos:notation "{key}" ;
    c:categoryOrder {position} ; rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()}."@en ;
    c:partPath {listed}{stated} .
'''


MORE_SYSTEMS = f'''c:entry-facet a skos:Concept ; skos:inScheme c:case-facets ; skos:notation "entry" ;
    c:categoryOrder 8 ; rdfs:label "Kind of entry"@en ; rdfs:comment "The kind of entry of a case."@en ;
    c:facetValue "concept" ; c:facetColumn 0 .
c:design-facet a skos:Concept ; skos:inScheme c:case-facets ; skos:notation "design" ; c:categoryOrder 9 ;
    rdfs:label "Design"@en ; rdfs:comment "The design of a case."@en ;
    c:facetPath "{T}design", "{T}arm" ; c:facetValue "class" .
''' + ''.join([
    _value('whole', 'task-case', 1, 'Task case', [T + 'hasSubCase']),
    _value('unit', 'unit-case', 2, 'Unit case', ['^' + T + 'hasSubCase']),
    _value('run', 'reviewed-run', 3, 'Reviewed run', [T + 'documents']),
    _value('draft', 'draft', 4, 'Draft', [T + 'draftOf']),
    _listing('unit-cases', 'units', 0, 'Unit cases', 'solution', [T + 'hasSubCase'], 'case'),
    _listing('sources', 'sources', 3, 'Sources', 'solution', [T + 'derivedFrom']),
    _listing('reviewed', 'reviewed', 3, 'Reviewed runs', 'outcome', [f'{T}hasRecord {T}documents ^{T}documents'],
             'case'),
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
    """The collection with the case Omega task, imported once for the module."""
    from web.models import db
    src, stored = tmp_path_factory.mktemp('nest-sources'), tmp_path_factory.mktemp('nest-ontologies')
    iri = coll.get_config().get(KEY).collection_ontology
    sources = {'nest-reference': REFERENCE, 'nest-schema': SCHEMA + MORE_SCHEMA,
               'nest-bank': BANK.format(iri=iri) + MORE_BANK, 'nest-systems': SYSTEMS.format(iri=iri) + MORE_SYSTEMS}
    for name, body in sources.items():
        (src / f'{name}.ttl').write_text(PREFIXES + body, encoding='utf-8')
    with app.app_context():
        _remove_rows()
        results = ec.import_collection(db.session, _manifest('hub', 'Foundation', ['nest-reference']),
                                       src, stored, NS, report=lambda line: None)
        results += ec.import_collection(db.session, _manifest(KEY, 'Physical Systems',
                                                              ['nest-schema', 'nest-bank', 'nest-systems']),
                                        src, stored, NS, report=lambda line: None)
        db.session.commit()
    yield {result['name']: result for result in results}
    with app.app_context():
        _remove_rows()


def bank(name):
    return 'nest-bank.' + name


def _depths(html):
    """The rows of a table of cases in their order, each with its depth, 0 for a row without one."""
    return [(case, int(depth or 0)) for case, depth in re.findall(r'<tr data-case="([^"]+)"(?: data-depth="(\d+)")?',
                                                                  html)]


def _groups(html):
    return re.findall(r'<tbody data-group="([^"]+)" data-count="(\d+)"', html)


def _head(table):
    return _text(table[table.index('<thead'):table.index('</thead>')])


@pytest.mark.integration
class TestNestedIndex:

    def test_the_import_stores_the_collection(self, collection):
        assert all(result['ok'] for result in collection.values()), collection

    def test_a_case_follows_the_case_that_lists_it(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX)
        assert _tag(main, 'id="case-index"')['data-cases-total'] == '6'
        assert _depths(main) == [(bank('epsilon'), 0), (bank('omega'), 0), (bank('gamma'), 1), (bank('alpha'), 1),
                                 (bank('beta'), 1), (bank('delta'), 1)]
        table = _element(main, 'id="case-list"', '</table>')
        assert ('Cases in the order of their first value of the facet Case category, each case that another case '
                'lists below that case') in _text(table)
        assert _head(table) == 'Case Kind of entry Case category Task Kind of record Check met'
        # A row below the row of its case is indented and names the case for a screen reader
        gamma = _element(table, f'data-case="{bank("gamma")}"', '</tr>')
        assert 'cc-depth-1' in _tag(gamma, 'scope="row"')['class']
        assert '<span class="visually-hidden">Unit cases of Omega task:</span>' in gamma
        assert 'data-within' not in table
        delta = _element(table, f'data-case="{bank("delta")}"', '</tr>')
        assert '<span class="visually-hidden">Reviewed runs of Omega task:</span>' in delta
        omega = _element(table, f'data-case="{bank("omega")}"', '</tr>')
        assert 'cc-depth' not in omega and 'visually-hidden' not in omega

    def test_the_declared_values_and_a_class_at_the_end_of_a_path(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX)
        assert [key for key, _ in _facets(main)] == ['category', 'task', 'record', 'happening', 'rule', 'check',
                                                     'set', 'entry', 'design']
        assert _values(main, 'entry') == [('task-case', 1), ('unit-case', 3), ('reviewed-run', 1), ('-', 1)]
        assert _values(main, 'design') == [('Machine', 2), ('Arm', 2), ('-', 4)]
        facet = _text(_element(main, 'data-facet="entry"', '</div>'))
        assert facet.startswith('Kind of entry Task case 1 Unit case 3 Reviewed run 1 none stated 1')
        gamma = _element(main, f'data-case="{bank("gamma")}"', '</tr>')
        assert re.findall(r'data-facet="([^"]+)"', gamma) == ['entry', 'category', 'task', 'record', 'check']
        cell = _element(gamma, 'data-facet="entry"', '</td>')
        assert _text(cell).endswith('Unit case') and 'href="/entity/nest-systems/unit"' in cell

    def test_a_row_without_the_row_of_its_case_names_the_case(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX + '?entry=unit-case')
        assert _depths(main) == [(bank('gamma'), 0), (bank('alpha'), 0), (bank('beta'), 0)]
        assert '3 of 6 cases' in _text(main) and 'Kind of entry: Unit case' in _text(main)
        assert re.findall(r'data-within="([^"]+)"', main) == [bank('omega')] * 3
        line = _element(main, 'data-within=', '</div>')
        assert _text(line).endswith('Unit cases of Omega task') and 'href="/entity/nest-bank/omega"' in line
        assert 'visually-hidden">Unit cases of' not in main
        selected = _tag(main, 'data-value="unit-case"')
        assert selected['aria-current'] == 'true' and selected['href'] == INDEX

    def test_a_selection_of_a_class_at_the_end_of_a_path_and_of_no_value(self, logged_in_client, collection):
        assert _rows(_main(logged_in_client, INDEX + '?design=Arm')) == [bank('omega'), bank('beta')]
        assert _rows(_main(logged_in_client, INDEX + '?entry=-')) == [bank('epsilon')]
        # A declared value that no case has is no value of the address
        assert logged_in_client.get(INDEX + '?entry=draft', headers=HTML).status_code == 404

    def test_a_page_of_the_pager_names_the_case_of_another_page(self, logged_in_client, collection, monkeypatch):
        import web.collection_cases as cc
        monkeypatch.setattr(cc, 'PAGE_SIZE', 2)
        main = _main(logged_in_client, INDEX + '?page=2')
        assert _depths(main) == [(bank('gamma'), 0), (bank('alpha'), 0)]
        assert re.findall(r'data-within="([^"]+)"', main) == [bank('omega')] * 2


@pytest.mark.integration
class TestNestedCasePage:

    def test_the_sections_of_the_case_that_lists_cases(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/nest-bank/omega')
        assert re.findall(r'data-section="([^"]+)" data-count="(\d+)"', main) == [
            ('tasks', '1'), ('motivating', '0'), ('units', '3'), ('records', '1'), ('executions', '1'),
            ('sources', '1'), ('assessments', '0'), ('observations', '0'), ('reviewed', '1')]
        assert 'Tasks 1 · Unit cases 3 · Run records 1 · Executions 1 · Sources 1 · Reviewed runs 1' in _text(main)
        nav = _text(_element(main, 'aria-label="Case sections"', '</nav>'))
        assert 'Unit cases 3' in nav and 'Reviewed runs 1' in nav

    def test_a_section_of_the_kind_case_groups_its_rows(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/nest-bank/omega')
        units = _element(main, 'data-section="units"', '</section>')
        assert _groups(units) == [(bank('approach'), '1'), (bank('grasp'), '2'), (bank('withdrawal'), '1')]
        assert _rows(units) == [bank('gamma'), bank('alpha'), bank('beta'), bank('alpha')]
        assert _head(units) == 'Case Task Kind of record Check met'
        assert 'Unit cases of the case Omega task' in _text(units)
        heads = re.findall(r'<tr class="cc-group">(.*?)</tr>', units, re.S)
        assert [_text(head) for head in heads] == ['Approach 1', 'Grasp 2', 'Withdrawal 1']
        assert 'colspan="4"' in heads[0] and 'href="/entity/nest-bank/approach"' in heads[0]
        alpha = _element(units, f'data-case="{bank("alpha")}"', '</tr>')
        assert '<a href="/entity/nest-bank/alpha"' in alpha and 'The arm withdrew holding the brick.' in _text(alpha)
        assert re.findall(r'data-facet="([^"]+)"', alpha) == ['task', 'record', 'check']
        assert 'data-depth' not in units and 'data-within' not in units and 'The case states none.' not in units
        # The cases without a value of the first facet are one group without a row that names it
        reviewed = _element(main, 'data-section="reviewed"', '</section>')
        assert _groups(reviewed) == [('-', '1')] and _rows(reviewed) == [bank('delta')]
        assert 'cc-group' not in reviewed and 'data-card' not in reviewed

    def test_a_section_with_a_card_and_a_section_with_a_row(self, logged_in_client, collection):
        omega = _main(logged_in_client, '/entity/nest-bank/omega')
        sources = _element(omega, 'data-section="sources"', '</section>')
        assert f'data-card="{bank("data")}"' in sources and '<table' not in sources
        beta = _main(logged_in_client, '/entity/nest-bank/beta')
        sources = _element(beta, 'data-section="sources"', '</section>')
        assert _tag(beta, 'data-section="sources"')['data-count'] == '1'
        assert _rows(sources) == [bank('alpha')] and 'data-card' not in sources and 'data-group' not in sources
        assert _head(sources) == 'Case Kind of entry Case category Task Kind of record Check met'
        assert 'The case states none.' not in sources
        # The section lists the relation, so the other statements leave it out
        assert _tag(beta, 'id="other-statements"')['data-count'] == '0'

    def test_a_section_of_the_kind_case_without_a_case_is_left_out(self, logged_in_client, collection):
        beta = _main(logged_in_client, '/entity/nest-bank/beta')
        assert re.findall(r'data-section="([^"]+)"', beta) == ['tasks', 'motivating', 'records', 'executions',
                                                               'sources', 'assessments', 'observations']
        nav = _text(_element(beta, 'aria-label="Case sections"', '</nav>'))
        assert 'Unit cases' not in nav and 'Reviewed runs' not in nav
        delta = _main(logged_in_client, '/entity/nest-bank/delta')
        assert 'data-section="reviewed"' not in delta

    def test_the_trail_names_the_case_above_the_case(self, logged_in_client, collection):
        beta = _main(logged_in_client, '/entity/nest-bank/beta')
        trail = _element(beta, 'aria-label="Collections"', '</nav>')
        assert '<a href="/entity/nest-bank/omega">Omega task</a>' in trail
        assert f'<a href="{INDEX}?category=nest-bank.grasp">Grasp</a>' in trail
        assert _text(trail).endswith('Cases › Omega task › Grasp › Beta closure')
        omega = _main(logged_in_client, '/entity/nest-bank/omega')
        assert _text(_element(omega, 'aria-label="Collections"', '</nav>')).endswith('Cases › Omega task')
        delta = _main(logged_in_client, '/entity/nest-bank/delta')
        assert _text(_element(delta, 'aria-label="Collections"', '</nav>')).endswith(
            'Cases › Omega task › Delta review')

    def test_the_header_with_a_declared_value_and_a_class(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/nest-bank/omega')
        entry = _element(main, 'data-facet="entry"', '</div>')
        assert re.findall(r'data-value="([^"]+)"', entry) == ['task-case']
        assert f'href="{INDEX}?entry=task-case"' in entry and 'Task case' in _text(entry)
        design = _element(main, 'data-facet="design"', '</div>')
        assert re.findall(r'data-value="([^"]+)"', design) == ['Arm'] and f'href="{INDEX}?design=Arm"' in design
        assert _tag(main, 'id="other-statements"')['data-count'] == '0'
        related = _element(_main(logged_in_client, '/entity/nest-bank/beta'), 'id="related-cases"', '</section>')
        named = _element(related, f'data-named-by="{bank("omega")}"', '</li>')
        assert 'Omega task' in _text(named) and 'has sub case' in _text(named)


@pytest.mark.integration
class TestNestedEntityPages:

    def test_the_card_cases_of_a_declared_value(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/nest-systems/unit')
        card = _element(main, 'id="term-cases"', '</dl>')
        assert _tag(card, 'data-facet="entry"')['data-count'] == '3'
        assert f'href="{INDEX}?entry=unit-case"' in card and 'Kind of entry' in _text(card)
        assert 'Gamma approach' in _text(card) and 'Beta closure' in _text(card)

    def test_the_card_cases_of_a_listed_case_and_of_a_class_at_the_end_of_a_path(self, logged_in_client, collection):
        alpha = _main(logged_in_client, '/entity/nest-bank/alpha?view=standard')
        card = _element(alpha, 'id="term-cases"', '</dl>')
        assert _tag(card, 'data-section="units"')['data-count'] == '1' and 'Omega task' in _text(card)
        assert _tag(card, 'data-section="sources"')['data-count'] == '1' and 'Beta closure' in _text(card)
        delta = _main(logged_in_client, '/entity/nest-bank/delta?view=standard')
        card = _element(delta, 'id="term-cases"', '</dl>')
        assert _tag(card, 'data-section="reviewed"')['data-count'] == '1'
        assert 'Omega task' in _text(card) and 'through' in _text(card) and 'Episode 7' in _text(card)
        arm = _main(logged_in_client, '/entity/nest-schema/Arm')
        card = _element(arm, 'id="term-cases"', '</dl>')
        assert _tag(card, 'data-facet="design"')['data-count'] == '2' and f'href="{INDEX}?design=Arm"' in card
