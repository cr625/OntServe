"""The case index and the case pages of a collection that declares facets and
parts, end to end on the test app (web/main_routes.collection_cases,
web/ontology_routes/detail_routes.entity_detail, web/collection_cases.py,
collection_cases.html, collection_case.html).

A small collection is imported through services.external_collection, as in
test_collection_graph_pages. Its collection ontology has the IRI that
config/collections.yaml names for the collection physical-systems, and its
reference document is a row of the collection hub. The case base
``cases-bank`` has five cases, and its header names its case set with
organizesCaseSet in the namespace of the collection ontology, which
web/case_base_display.py reads, so that its ontology page shows the case base.
"""

import re
from dataclasses import replace
from html import unescape

import pytest
from sqlalchemy import select

from services import collections as coll
from services import external_collection as ec

HTML = {'Accept': 'text/html', 'User-Agent': 'Mozilla/5.0'}
KEY = 'physical-systems'
INDEX = f'/collections/{KEY}/cases'
NS = 'https://ontserve.example/ontology/'
NAMES = ('cases-reference', 'cases-schema', 'cases-bank', 'cases-systems')
PREFIXES = '''@prefix t: <https://example.org/cases/terms#> .
@prefix b: <https://example.org/cases/bank#> .
@prefix ref: <https://example.org/cases/reference#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix obo: <http://purl.obolibrary.org/obo/> .
'''
T = 'https://example.org/cases/terms#'
OBO = 'http://purl.obolibrary.org/obo/'

REFERENCE = '''<https://example.org/cases/reference> a owl:Ontology ; rdfs:label "Reference ontology"@en .
ref:Entity a owl:Class ; rdfs:label "entity"@en .
ref:Process a owl:Class ; rdfs:label "process"@en ; rdfs:subClassOf ref:Entity .
ref:Content a owl:Class ; rdfs:label "content"@en ; rdfs:subClassOf ref:Entity .
obo:BFO_0000117 a owl:ObjectProperty ; rdfs:label "has occurrent part"@en .
obo:BFO_0000063 a owl:ObjectProperty ; rdfs:label "precedes"@en .
'''
SCHEMA = '''<https://example.org/cases/schema> a owl:Ontology ; owl:imports <https://example.org/cases/reference> ;
    rdfs:label "Case schema"@en ; owl:versionInfo "1.0.0" .
t:Case a owl:Class ; rdfs:label "case"@en ; rdfs:subClassOf ref:Content .
t:ShelfCase a owl:Class ; rdfs:label "shelf case"@en ; rdfs:subClassOf t:Case .
t:Record a owl:Class ; rdfs:label "run record"@en ; rdfs:subClassOf ref:Content .
t:SimRecord a owl:Class ; rdfs:label "simulation run record"@en ; rdfs:subClassOf t:Record .
t:Task a owl:Class ; rdfs:label "task"@en ; rdfs:subClassOf ref:Content .
t:Category a owl:Class ; rdfs:label "case category"@en ; rdfs:subClassOf ref:Content .
t:Rule a owl:Class ; rdfs:label "rule"@en ; rdfs:subClassOf ref:Content .
t:Assessment a owl:Class ; rdfs:label "assessment"@en ; rdfs:subClassOf ref:Content .
t:CaseSet a owl:Class ; rdfs:label "case set"@en ; rdfs:subClassOf ref:Content .
t:Observation a owl:Class ; rdfs:label "observation"@en ; rdfs:subClassOf ref:Content .
t:Episode a owl:Class ; rdfs:label "episode"@en ; rdfs:subClassOf ref:Process .
t:Happening a owl:Class ; rdfs:label "happening"@en ; rdfs:subClassOf ref:Process .
t:Closure a owl:Class ; rdfs:label "closure"@en ; rdfs:subClassOf t:Happening .
t:Grasp a owl:Class ; rdfs:label "grasp"@en ; rdfs:subClassOf t:Closure .
t:Descent a owl:Class ; rdfs:label "descent"@en ; rdfs:subClassOf t:Happening .
t:caseCategory a owl:ObjectProperty ; rdfs:label "case category"@en .
t:hasTask a owl:ObjectProperty ; rdfs:label "has task"@en .
t:hasRecord a owl:ObjectProperty ; rdfs:label "has record"@en .
t:documents a owl:ObjectProperty ; rdfs:label "documents"@en .
t:hasAssessment a owl:ObjectProperty ; rdfs:label "has assessment"@en .
t:appliesRule a owl:ObjectProperty ; rdfs:label "applies rule"@en .
t:met a owl:DatatypeProperty ; rdfs:label "check met"@en .
t:hasCase a owl:ObjectProperty ; rdfs:label "has case"@en .
t:context a owl:ObjectProperty ; rdfs:label "context observation"@en .
t:hasObservation a owl:ObjectProperty ; rdfs:label "has observation"@en .
t:derivedFrom a owl:ObjectProperty ; rdfs:label "derived from"@en .
'''
BANK = '''@prefix c: <{iri}#> .
<https://example.org/cases/bank> a owl:Ontology ; owl:imports <https://example.org/cases/schema> ;
    rdfs:label "Case bank"@en ; owl:versionInfo "1.0.0" ; c:organizesCaseSet b:all .
b:approach a owl:NamedIndividual, t:Category ; rdfs:label "Approach"@en .
b:grasp a owl:NamedIndividual, t:Category ; rdfs:label "Grasp"@en .
b:withdrawal a owl:NamedIndividual, t:Category ; rdfs:label "Withdrawal"@en .
b:task-2 a owl:NamedIndividual, t:Task ; rdfs:label "Task 2: reach the brick"@en .
b:task-10 a owl:NamedIndividual, t:Task ; rdfs:label "Task 10: lift the brick"@en .
b:r1 a owl:NamedIndividual, t:Rule ; rdfs:label "Grasp rule"@en .
b:r2 a owl:NamedIndividual, t:Rule ; rdfs:label "Withdrawal rule"@en .
b:alpha a owl:NamedIndividual, t:ShelfCase ; rdfs:label "Alpha pickup"@en ;
    rdfs:comment "The arm withdrew holding the brick. A second sentence."@en ; owl:versionInfo "1.0" ;
    t:caseCategory b:grasp, b:withdrawal ; t:hasTask b:task-10 ; t:hasRecord b:rec-a ;
    t:hasAssessment b:as-a1, b:as-a2 ; t:hasObservation b:obs-a .
b:rec-a a owl:NamedIndividual, t:SimRecord ; rdfs:label "Alpha trajectory"@en ; t:documents b:run-a .
b:run-a a owl:NamedIndividual, t:Grasp ; rdfs:label "Alpha closure"@en .
b:as-a1 a owl:NamedIndividual, t:Assessment ; rdfs:label "Alpha grasp check"@en ; t:appliesRule b:r1 ; t:met true .
b:as-a2 a owl:NamedIndividual, t:Assessment ; rdfs:label "Alpha withdrawal check"@en ; t:appliesRule b:r2 ;
    t:met false .
b:obs-a a owl:NamedIndividual, t:Observation ; rdfs:label "Alpha observation"@en .
b:beta a owl:NamedIndividual, t:Case ; rdfs:label "Beta closure"@en ; rdfs:comment "The closure was empty."@en ;
    t:caseCategory b:grasp ; t:hasTask b:task-10 ; t:hasRecord b:rec-b ; t:hasAssessment b:as-b ;
    t:derivedFrom b:alpha .
b:rec-b a owl:NamedIndividual, t:SimRecord ; rdfs:label "Beta trajectory"@en .
b:as-b a owl:NamedIndividual, t:Assessment ; rdfs:label "Beta grasp check"@en ; t:appliesRule b:r1 ; t:met false .
b:gamma a owl:NamedIndividual, t:Case ; rdfs:label "Gamma approach"@en ;
    t:caseCategory b:approach ; t:hasTask b:task-2 ; t:hasRecord b:rec-c ; t:hasAssessment b:as-c ;
    t:context b:obs-g .
b:rec-c a owl:NamedIndividual, t:SimRecord, t:Record ; rdfs:label "Gamma trajectory"@en .
b:as-c a owl:NamedIndividual, t:Assessment ; rdfs:label "Gamma withdrawal check"@en ; t:appliesRule b:r2 ;
    t:met true .
b:obs-g a owl:NamedIndividual, t:Observation ; rdfs:label "Gamma observation"@en .
b:delta a owl:NamedIndividual, t:Case ; rdfs:label "Delta review"@en ;
    t:hasTask b:task-2 ; t:hasRecord b:rec-d ; t:hasAssessment b:as-d .
b:rec-d a owl:NamedIndividual, t:Record ; rdfs:label "Delta recording"@en ; t:documents b:ep-7 .
b:as-d a owl:NamedIndividual, t:Assessment ; rdfs:label "Delta grasp check"@en ; t:appliesRule b:r1 ; t:met true .
b:ep-7 a owl:NamedIndividual, t:Episode ; rdfs:label "Episode 7"@en ; rdfs:comment "A recorded episode."@en ;
    obo:BFO_0000117 b:p-a, b:p-b, b:p-c, b:p-d .
b:p-a a owl:NamedIndividual, t:Descent ; rdfs:label "Episode 7, step A"@en ; rdfs:comment "The last step."@en .
b:p-b a owl:NamedIndividual, t:Closure ; rdfs:label "Episode 7, step B"@en ; obo:BFO_0000063 b:p-a .
b:p-c a owl:NamedIndividual, t:Descent ; rdfs:label "Episode 7, step C"@en .
b:p-d a owl:NamedIndividual, t:Grasp ; rdfs:label "Episode 7, step D"@en ; obo:BFO_0000063 b:p-b .
b:ep-8 a owl:NamedIndividual, t:Episode ; rdfs:label "Episode 8"@en .
b:epsilon a owl:NamedIndividual, t:Case ; rdfs:label "Epsilon approach"@en ;
    t:caseCategory b:approach ; t:hasRecord b:rec-e .
b:rec-e a owl:NamedIndividual, t:Record ; rdfs:label "Epsilon recording"@en .
b:all a owl:NamedIndividual, t:CaseSet ; rdfs:label "All cases"@en ;
    t:hasCase b:alpha, b:beta, b:gamma, b:delta, b:epsilon ; t:context b:obs-src .
b:grasp-set a owl:NamedIndividual, t:CaseSet ; rdfs:label "Grasp cases"@en ; t:hasCase b:alpha, b:beta .
b:obs-src a owl:NamedIndividual, t:Observation ; rdfs:label "Source observation"@en .
'''


def _facet(name, key, position, label, paths, kind, extra=''):
    listed = ', '.join(f'"{path}"' for path in paths)
    return f'''c:{name} a skos:Concept ; skos:inScheme c:case-facets ; skos:notation "{key}" ;
    c:categoryOrder {position} ; rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()} of a case."@en ;
    c:facetPath {listed} ; c:facetValue "{kind}"{extra} .
'''


def _section(name, key, position, label, part, paths):
    listed = ', '.join(f'"{path}"' for path in paths)
    return f'''c:{name} a skos:Concept ; skos:inScheme c:case-parts ; skos:broader c:{part} ; skos:notation "{key}" ;
    c:categoryOrder {position} ; rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()}."@en ;
    c:partPath {listed} .
'''


SYSTEMS = '''@prefix c: <{iri}#> .
<{iri}> a owl:Ontology ; owl:imports <https://example.org/cases/schema>, <https://example.org/cases/bank> ;
    rdfs:label "Example cases"@en ; owl:versionInfo "0.4.0" ; dct:subject c:scheme ;
    c:caseFacets c:case-facets ; c:caseParts c:case-parts .
c:scheme a skos:ConceptScheme ; rdfs:label "Term categories"@en .
c:physical a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Physical formulation"@en ;
    c:categoryOrder 1 ; c:anchorClass ref:Process .
c:information a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Information formulation"@en ;
    c:categoryOrder 2 ; c:anchorClass ref:Content .
c:processes a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "P" ;
    rdfs:label "Processes"@en ; c:categoryOrder 1 ; c:anchorClass ref:Process .
c:records-category a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:information ; skos:notation "Rc" ;
    rdfs:label "Records"@en ; c:categoryOrder 2 ; c:anchorClass t:Record .
c:case-facets a skos:ConceptScheme ; rdfs:label "Facets of the example cases"@en ;
    rdfs:comment "A facet is a path of relations from a case."@en ; c:facetOf t:Case .
c:case-parts a skos:ConceptScheme ; rdfs:label "Parts of a case page"@en ;
    skos:hasTopConcept c:problem, c:solution, c:outcome .
c:problem a skos:Concept ; skos:inScheme c:case-parts ; skos:notation "problem" ; c:categoryOrder 1 ;
    rdfs:label "Problem"@en ; rdfs:comment "What the case was to achieve."@en .
c:solution a skos:Concept ; skos:inScheme c:case-parts ; skos:notation "solution" ; c:categoryOrder 2 ;
    rdfs:label "Attempted solution"@en ; rdfs:comment "What was done in the case."@en .
c:outcome a skos:Concept ; skos:inScheme c:case-parts ; skos:notation "outcome" ; c:categoryOrder 3 ;
    rdfs:label "Outcome"@en ; rdfs:comment "What the case found."@en .
''' + ''.join([
    _facet('category-facet', 'category', 1, 'Case category', [T + 'caseCategory'], 'individual',
           ' ; c:facetColumn 1'),
    _facet('task-facet', 'task', 2, 'Task', [T + 'hasTask'], 'individual', ' ; c:facetColumn 2'),
    _facet('record-facet', 'record', 3, 'Kind of record', [T + 'hasRecord'], 'class', ' ; c:facetColumn 3'),
    _facet('happening-facet', 'happening', 4, 'Happening documented',
           [f'{T}hasRecord {T}documents', f'{T}hasRecord {T}documents {OBO}BFO_0000117'], 'class',
           ' ; c:facetCoverage t:Episode'),
    _facet('rule-facet', 'rule', 5, 'Rule applied', [f'{T}hasAssessment {T}appliesRule'], 'individual',
           ' ; c:facetQualifier t:met'),
    _facet('check-facet', 'check', 6, 'Check met', [f'{T}hasAssessment {T}met'], 'literal', ' ; c:facetColumn 4'),
    _facet('set-facet', 'set', 7, 'Case set', ['^' + T + 'hasCase'], 'individual'),
    _section('tasks', 'tasks', 1, 'Tasks', 'problem', [T + 'hasTask']),
    _section('motivating', 'motivating', 2, 'Motivating observations', 'problem',
             [T + 'context', f'^{T}hasCase {T}context']),
    _section('run-records', 'records', 1, 'Run records', 'solution', [T + 'hasRecord']),
    _section('executions', 'executions', 2, 'Executions', 'solution', [f'{T}hasRecord {T}documents']),
    _section('assessments', 'assessments', 1, 'Assessments', 'outcome', [T + 'hasAssessment']),
    _section('observations', 'observations', 2, 'Observations', 'outcome', [T + 'hasObservation']),
])


def _manifest(collection, category, names):
    return ec.parse_manifest({
        'category': category, 'collection': collection, 'retrieved': '2026-11-25',
        'ontologies': [{'name': name, 'files': [{'path': f'{name}.ttl', 'format': 'turtle'}],
                        'credit': {'title': name, 'creators': ['Ada Lovelace'], 'license': 'CC-BY-4.0',
                                   'origin': 'project-authored'}} for name in names]})


def _remove_rows():
    from web.class_hierarchy_display import _current_family
    from web.models import db, Ontology
    for row in db.session.execute(select(Ontology).where(Ontology.name.in_(NAMES))).scalars().all():
        db.session.delete(row)
    db.session.commit()
    # The index of a family is kept by the identifiers of its versions, which a database can give again
    _current_family.cache_clear()


@pytest.fixture(scope='module')
def collection(app, tmp_path_factory):
    """The collection imported once for the module."""
    from web.models import db
    src, stored = tmp_path_factory.mktemp('cases-sources'), tmp_path_factory.mktemp('cases-ontologies')
    iri = coll.get_config().get(KEY).collection_ontology
    sources = {'cases-reference': REFERENCE, 'cases-schema': SCHEMA, 'cases-bank': BANK.format(iri=iri),
               'cases-systems': SYSTEMS.format(iri=iri)}
    for name, body in sources.items():
        (src / f'{name}.ttl').write_text(PREFIXES + body, encoding='utf-8')
    with app.app_context():
        _remove_rows()
        results = ec.import_collection(db.session, _manifest('hub', 'Foundation', ['cases-reference']),
                                       src, stored, NS, report=lambda line: None)
        results += ec.import_collection(db.session, _manifest(KEY, 'Physical Systems',
                                                              ['cases-schema', 'cases-bank', 'cases-systems']),
                                        src, stored, NS, report=lambda line: None)
        db.session.commit()
    yield {result['name']: result for result in results}
    with app.app_context():
        _remove_rows()


def _main(client, path):
    response = client.get(path, headers=HTML)
    assert response.status_code == 200, path
    html = response.get_data(as_text=True)
    return html[html.index('<main'):html.index('</main>')]


def _text(html):
    """The text of a part of a page, with its white space collapsed."""
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', html)).split())


def _tag(html, marker):
    """The start tag that contains ``marker``, with its attributes as a mapping."""
    at = html.index(marker)
    start = html.rindex('<', 0, at)
    return dict(re.findall(r'([\w-]+)="([^"]*)"', html[start:html.index('>', at)]))


def _element(html, marker, closing):
    """The text of a page from the start tag that contains ``marker`` to the first ``closing`` after it."""
    start = html.rindex('<', 0, html.index(marker))
    return html[start:html.index(closing, start)]


def _facets(main):
    """The facets of the index in their order, each with its values and their counts in the order of the page."""
    nav = _element(main, 'id="case-facets"', '</nav>')
    blocks = re.split(r'(?=<div[^>]*data-facet=")', nav)[1:]
    return [(re.search(r'data-facet="([^"]+)"', block).group(1),
             [(value, int(count)) for value, count in re.findall(r'data-value="([^"]*)" data-count="(\d+)"', block)])
            for block in blocks]


def _facet(main, key):
    return dict(_facets(main))[key]


def _rows(main):
    return re.findall(r'<tr data-case="([^"]+)"', main)


def bank(name):
    return 'cases-bank.' + name


@pytest.mark.integration
class TestCaseIndex:

    def test_the_import_stores_the_collection(self, collection):
        assert all(result['ok'] for result in collection.values()), collection

    def test_the_index_with_its_facets_and_its_rows_in_order(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX)
        assert '<h1 class="mb-1">Physical Systems cases</h1>' in main
        assert 'A facet is a path of relations from a case.' in _text(main)
        held = _tag(main, 'id="case-index"')
        assert [held[name] for name in ('data-cases-total', 'data-cases-selected', 'data-page', 'data-pages')] == [
            '5', '5', '1', '1']
        assert '5 cases' in _text(main) and 'Show all cases' not in main
        assert [key for key, _ in _facets(main)] == ['category', 'task', 'record', 'happening', 'rule', 'check', 'set']
        assert _facet(main, 'category') == [(bank('approach'), 2), (bank('grasp'), 2), (bank('withdrawal'), 1),
                                            ('-', 1)]
        assert _facet(main, 'happening') == [('Episode', 1), ('Happening', 2), ('Closure', 2), ('Grasp', 2),
                                             ('Descent', 1), ('-', 3)]
        assert _facet(main, 'rule')[:3] == [(bank('r1'), 3), (bank('r1') + '~true', 2), (bank('r1') + '~false', 1)]
        assert _rows(main) == [bank(name) for name in ('epsilon', 'gamma', 'alpha', 'beta', 'delta')]
        nav = _tag(main, 'id="case-facets"')
        assert nav['aria-label'] == 'Facets of the example cases' and 'collapse d-lg-block' in nav['class']
        assert re.search(r'<button[^>]*data-bs-target="#case-facets"[^>]*>\s*Facets\s*</button>', main)
        facets = _text(_element(main, 'id="case-facets"', '</nav>'))
        assert facets.startswith('Facets A number counts the cases that have the value and match the selection '
                                 'in the other facets. Case category')

    def test_the_table_has_a_caption_columns_and_cells(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX)
        table = _element(main, 'id="case-list"', '</table>')
        assert 'Cases in the order of their first value of the facet Case category' in _text(table)
        head = _text(table[table.index('<thead'):table.index('</thead>')])
        assert head == 'Case Case category Task Kind of record Check met'
        alpha = _element(table, f'data-case="{bank("alpha")}"', '</tr>')
        assert '<a href="/entity/cases-bank/alpha"' in alpha
        assert 'The arm withdrew holding the brick.' in _text(alpha) and 'A second sentence' not in alpha
        assert re.findall(r'data-facet="([^"]+)"', alpha) == ['category', 'task', 'record', 'check']
        assert 'simulation run record' in _text(alpha) and 'yes' in _text(alpha)
        delta = _element(table, f'data-case="{bank("delta")}"', '</tr>')
        assert 'none stated' in _text(delta)

    def test_the_coverage_line(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX + '?category=cases-bank.grasp')
        held = _tag(main, 'data-coverage=')
        assert (held['data-coverage'], held['data-coverage-total'], held['data-coverage-without']) == (
            'happening', '2', '1')
        line = _element(main, 'data-coverage=', '</p>')
        assert _text(line) == ('1 of 2 individuals of episode is at the end of no path of the facet '
                               'Happening documented, so no case leads to it.')
        assert '<a href="/entity/cases-schema/Episode">episode</a>' in line

    def test_a_selection_of_one_value(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX + '?category=cases-bank.grasp')
        assert _rows(main) == [bank('alpha'), bank('beta')]
        assert _tag(main, 'id="case-index"')['data-cases-selected'] == '2'
        assert '2 of 5 cases' in _text(main)
        chip = _tag(main, 'aria-label="Remove Case category: Grasp"')
        assert chip['href'] == INDEX
        assert 'Case category: Grasp' in _text(main) and 'Show all cases' in _text(main)
        assert _facet(main, 'category') == [(bank('approach'), 2), (bank('grasp'), 2), (bank('withdrawal'), 1),
                                            ('-', 1)]
        assert _facet(main, 'task') == [(bank('task-10'), 2)]
        selected = _tag(main, f'data-value="{bank("grasp")}"')
        assert selected['aria-current'] == 'true' and selected['href'] == INDEX
        assert _tag(main, 'data-facet="category"')['data-selected'] == bank('grasp')

    def test_a_selection_in_two_facets(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX + '?category=cases-bank.grasp&check=true')
        assert _rows(main) == [bank('alpha')]
        assert _facet(main, 'check') == [('true', 1), ('false', 2)]
        assert _tag(main, 'aria-label="Remove Check met: yes"')['href'] == INDEX + '?category=cases-bank.grasp'

    def test_a_selection_of_a_pair_of_none_and_of_a_superclass(self, logged_in_client, collection):
        pair = _main(logged_in_client, INDEX + '?rule=cases-bank.r1~false')
        assert _rows(pair) == [bank('beta')]
        assert 'Rule applied: Grasp rule, check met: no' in _text(pair)
        none = _main(logged_in_client, INDEX + '?category=-')
        assert _rows(none) == [bank('delta')] and 'Case category: none stated' in _text(none)
        above = _main(logged_in_client, INDEX + '?happening=Closure')
        assert _rows(above) == [bank('alpha'), bank('delta')]

    def test_a_selection_without_a_case(self, logged_in_client, collection):
        main = _main(logged_in_client, INDEX + '?set=-')
        assert _rows(main) == [] and 'No case has the selected values.' in _text(main)
        assert 'id="case-list"' not in main

    def test_the_index_of_a_private_collection_needs_a_login(self, client, collection):
        response = client.get(INDEX, headers=HTML)
        assert response.status_code == 302 and response.headers['Location'].startswith('/auth/login?next=')

    def test_answers_without_a_page(self, logged_in_client, collection, monkeypatch):
        for query in ('?nowhere=x', '?category=nowhere', '?category=cases-bank.grasp~true'):
            assert logged_in_client.get(INDEX + query, headers=HTML).status_code == 404, query
        assert logged_in_client.get('/collections/nowhere/cases', headers=HTML).status_code == 404
        assert logged_in_client.get('/collections/robotics/cases', headers=HTML).status_code == 404
        # A page number out of range and an empty value have a page
        far = _main(logged_in_client, INDEX + '?page=99')
        assert _tag(far, 'id="case-index"')['data-page'] == '1'
        empty = _main(logged_in_client, INDEX + '?category=&page=')
        assert _tag(empty, 'id="case-index"')['data-cases-selected'] == '5'
        first = _main(logged_in_client, INDEX + '?category=cases-bank.approach&category=cases-bank.grasp')
        assert _rows(first) == [bank('epsilon'), bank('gamma')]
        # A collection ontology without declarations has no case index
        config = coll.get_config()
        changed = replace(config, collections=tuple(
            replace(c, collection_ontology='https://example.org/cases/schema') if c.key == KEY else c
            for c in config.collections))
        monkeypatch.setattr(coll, 'get_config', lambda path=None: changed)
        assert logged_in_client.get(INDEX, headers=HTML).status_code == 404

    def test_a_page_of_the_pager_keeps_the_selection(self, logged_in_client, collection, monkeypatch):
        import web.collection_cases as cc
        monkeypatch.setattr(cc, 'PAGE_SIZE', 1)
        main = _main(logged_in_client, INDEX + '?category=cases-bank.grasp&page=2')
        assert _rows(main) == [bank('beta')]
        assert 'Page 2 of 2' in _text(main)
        assert re.search(r'href="/collections/physical-systems/cases\?(category=cases-bank.grasp&amp;page=1|'
                         r'page=1&amp;category=cases-bank.grasp)"[^>]*>\s*Previous', main)

    def test_the_static_file_of_the_pages(self, client):
        assert client.get('/static/css/collection_cases.css').status_code == 200

    def test_the_index_belongs_to_the_collection_in_the_navbar(self, logged_in_client, collection):
        html = logged_in_client.get(INDEX, headers=HTML).get_data(as_text=True)
        nav = html[html.index('<ul class="navbar-nav me-auto">'):html.index('<main')]
        assert re.search(rf'href="/collections/{KEY}">\s*Physical Systems\s*</a>', nav)
        trail = html[html.index('<main'):html.index('<h1')]
        assert f'<a href="/collections/{KEY}">' in trail and 'Cases' in _text(trail)
        assert '<title>Physical Systems cases - OntServe</title>' in html


@pytest.mark.integration
class TestCasePage:

    def test_the_parts_and_the_sections_with_their_counts(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/alpha')
        assert f'data-case="{bank("alpha")}"' in main
        assert '<h1' in main and 'Alpha pickup' in _text(main[main.index('<h1'):main.index('</h1>')])
        assert re.findall(r'<section[^>]*data-part="([^"]+)"', main) == ['problem', 'solution', 'outcome']
        assert re.findall(r'data-section="([^"]+)" data-count="(\d+)"', main) == [
            ('tasks', '1'), ('motivating', '1'), ('records', '1'), ('executions', '1'), ('assessments', '2'),
            ('observations', '1')]
        assert 'Tasks 1 · Motivating observations 1 · Run records 1' in _text(main)
        beta = _main(logged_in_client, '/entity/cases-bank/beta')
        empty = _element(beta, 'data-section="observations"', '</section>')
        assert 'The case states none.' in _text(empty)

    def test_the_header_with_the_values_of_the_facets(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/alpha')
        row = _element(main, 'data-facet="rule"', '</div>')
        assert re.findall(r'data-value="([^"]+)"', row) == [bank('r1'), bank('r2')]
        assert f'href="{INDEX}?rule=cases-bank.r1~true"' in row and 'check met: yes' in _text(row)
        assert f'href="{INDEX}?category=cases-bank.grasp"' in main
        delta = _main(logged_in_client, '/entity/cases-bank/delta')
        row = _element(delta, 'data-facet="category"', '</div>')
        assert 'none stated' in _text(row) and f'href="{INDEX}?category=-"' in row
        assert 'href="/entity/cases-bank/alpha?view=standard"' in main and 'Standard view' in main

    def test_a_card_with_its_relations(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/alpha')
        card = _element(main, f'data-card="{bank("rec-a")}"', '</article>')
        assert 'href="/entity/cases-bank/rec-a"' in card and 'Alpha trajectory' in _text(card)
        assert 'simulation run record' in _text(card)
        assert 'documents' in _text(card) and 'href="/entity/cases-bank/run-a"' in card
        assert '>Rc<' in card

    def test_the_occurrent_parts_of_an_execution_in_their_order(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/delta')
        card = _element(main, f'data-card="{bank("ep-7")}"', '</article>')
        assert 'Occurrent parts' in card
        assert re.findall(r'data-occurrent="([^"]+)"', card) == [bank(name) for name in ('p-c', 'p-d', 'p-b', 'p-a')]
        assert 'has occurrent part' not in _text(card)

    def test_the_other_statements(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/alpha')
        assert _tag(main, 'id="other-statements"')['data-count'] == '1'
        other = _element(main, 'id="other-statements"', '</section>')
        assert 'The statements of the case that no section lists.' in _text(other)
        assert 'versionInfo' in _text(other) and '1.0' in _text(other)
        gamma = _main(logged_in_client, '/entity/cases-bank/gamma')
        assert _tag(gamma, 'id="other-statements"')['data-count'] == '0'
        other = _element(gamma, 'id="other-statements"', '</section>')
        assert _text(other).endswith('The statements of the case that no section lists. The case states none.')

    def test_the_related_cases(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/alpha')
        related = _element(main, 'id="related-cases"', '</section>')
        named = _element(related, f'data-named-by="{bank("beta")}"', '</li>')
        assert 'Beta closure' in _text(named) and 'derived from' in _text(named)
        assert _tag(related, 'data-related="category=cases-bank.grasp"')['data-count'] == '1'
        row = _element(related, 'data-related="set=cases-bank.all"', '</li>')
        assert _text(row).replace(' :', ':').startswith('Case set: All cases · 4 other cases:')
        assert f'href="{INDEX}?set=cases-bank.all"' in row
        gamma = _main(logged_in_client, '/entity/cases-bank/gamma')
        assert 'data-named-by' not in gamma

    def test_the_trail(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/alpha')
        trail = _element(main, 'aria-label="Collections"', '</nav>')
        assert f'<a href="{INDEX}">Cases</a>' in trail
        assert f'<a href="{INDEX}?category=cases-bank.grasp">Grasp</a>' in trail
        assert _text(trail).endswith('Cases › Grasp › Alpha pickup')
        delta = _main(logged_in_client, '/entity/cases-bank/delta')
        assert _text(_element(delta, 'aria-label="Collections"', '</nav>')).endswith('Cases › Delta review')

    def test_the_generic_page_under_view_standard_links_the_case_page(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/alpha?view=standard')
        assert 'data-section=' not in main and 'data-case=' not in main
        assert re.search(r'<a [^>]*href="/entity/cases-bank/alpha"[^>]*>\s*Case page\s*</a>', main)


@pytest.mark.integration
class TestEntityPages:

    def test_the_card_cases_of_a_class(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-schema/Closure')
        card = _element(main, 'id="term-cases"', '</dl>')
        assert 'The cases that lead to this term by a path that the collection ontology declares.' in _text(card)
        row = _tag(card, 'data-facet="happening"')
        assert row['data-count'] == '2'
        assert f'href="{INDEX}?happening=Closure"' in card and 'Happening documented' in _text(card)

    def test_the_card_cases_of_an_individual(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/task-10')
        card = _element(main, 'id="term-cases"', '</dl>')
        assert _tag(card, 'data-facet="task"')['data-count'] == '2'
        assert f'href="{INDEX}?task=cases-bank.task-10"' in card
        assert 'Alpha pickup' in _text(card) and 'Beta closure' in _text(card)
        rule = _element(_main(logged_in_client, '/entity/cases-bank/r1'), 'id="term-cases"', '</dl>')
        assert 'through' in _text(rule) and 'Alpha grasp check' in _text(rule)
        record = _element(_main(logged_in_client, '/entity/cases-bank/rec-a'), 'id="term-cases"', '</dl>')
        assert _tag(record, 'data-section="records"')['data-count'] == '1' and INDEX not in record

    def test_the_card_occurrent_parts(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/ep-7')
        assert _tag(main, 'id="occurrent-parts"')['data-count'] == '4'
        listed = _element(main, 'id="occurrent-parts"', '</ol>')
        assert re.findall(r'data-part="([^"]+)"', listed) == [bank(name) for name in ('p-c', 'p-d', 'p-b', 'p-a')]
        assert 'The last step.' in _text(listed)

    def test_a_term_without_cases_has_no_card(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/cases-bank/ep-8')
        assert 'id="term-cases"' not in main and 'id="occurrent-parts"' not in main


@pytest.mark.integration
class TestCollectionPage:

    def test_the_chips_of_the_first_facet_in_the_case_library(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}')
        library = _element(main, 'id="case-library"', '</section>')
        held = _tag(library, 'data-cases-total=')
        assert (held['data-facet'], held['data-cases-total']) == ('category', '5')
        assert re.findall(r'data-value="([^"]+)" data-count="(\d+)"', library) == [
            (bank('approach'), '2'), (bank('grasp'), '2'), (bank('withdrawal'), '1'), ('-', '1')]
        assert 'Cases for each value of the facet Case category' in _text(library)
        assert re.search(rf'<a href="{INDEX}"[^>]*>\s*Browse all 5 cases\s*</a>', library)
        assert f'href="{INDEX}?category=cases-bank.grasp"' in library

    def test_the_page_of_the_case_base_links_the_index(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/cases-bank')
        base = _element(main, 'id="case-base"', '</section>')
        assert re.search(rf'<a href="{INDEX}">\s*Physical Systems cases\s*</a>', base)


def test_physical_map_explains_term_usage_and_links_back_to_cases(logged_in_client, collection):
    path = f'/collections/{KEY}/map'
    main = _main(logged_in_client, path + '?facet=category')
    assert 'Ontology Facet Map' in main and 'id="term-usage"' in main
    assert 'Explore Case Connections in the Experiment Viewer' in main
    assert 'id="case-map-data"' not in main and 'id="case-finder"' not in main
    scoped = _main(logged_in_client, path + '?facet=category&subject=cases-bank.alpha')
    assert 'Alpha pickup' in scoped and '1 case in this selection' in scoped
    assert logged_in_client.get(path + '?subject=unknown', headers=HTML).status_code == 404
