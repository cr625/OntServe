"""Unit tests for web.collection_cases, which builds the case index, the case
page, the card "Cases" and the occurrent parts of a process from an RDF index
without a database.

The collection of most tests has a reference document, the module
``cases-schema`` with the classes and the relations of the cases, the case base
``cases-bank`` and a collection ontology that imports both and declares the
categories, the facets of the cases and the parts of a case page. Its five
cases have records of two classes, one below the other, and the case Alpha
pickup has two values of the first facet, where the case Delta review has none.
The execution Episode 7 has four occurrent parts whose order by precedes
differs from the order of their labels, and Episode 8 is the individual of the
coverage class that no case reaches. A test of a special case builds a
collection of its own with ``collection``.

The tests of the cases below a case use the collection ``nested``. Its sixth
case Omega task names three of the five cases as its sub cases and has the
record of the case Delta review as its own record. Its collection ontology
adds a facet of the kind concept with four declared values, a facet of the
kind class whose paths end at a class and at an individual, two sections of
the kind case and the section Sources.
"""

import logging

import pytest
from rdflib import Graph, RDF, URIRef

import web.class_hierarchy_display as display
import web.collection_cases as cc
from web.class_hierarchy_display import Hierarchy
from web.collection_cases import (
    Step, case_view, declarations, index_view, landing_cases, occurrent_parts, term_cases)
from web.collection_taxonomy import scheme_of

BASE = 'https://example.org/cases/'
T = BASE + 'terms#'
B = BASE + 'bank#'
COLLECTION = BASE + 'cases-collection'
OBO = 'http://purl.obolibrary.org/obo/'
PREFIXES = '''@prefix t: <https://example.org/cases/terms#> .
@prefix b: <https://example.org/cases/bank#> .
@prefix ref: <https://example.org/cases/reference#> .
@prefix c: <https://example.org/cases/cases-collection#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix obo: <http://purl.obolibrary.org/obo/> .
'''
REFERENCE = '''
    ref:Entity a owl:Class ; rdfs:label "entity" .
    ref:Process a owl:Class ; rdfs:label "process" ; rdfs:subClassOf ref:Entity .
    ref:Content a owl:Class ; rdfs:label "content" ; rdfs:subClassOf ref:Entity .
    obo:BFO_0000117 a owl:ObjectProperty ; rdfs:label "has occurrent part" .
    obo:BFO_0000063 a owl:ObjectProperty ; rdfs:label "precedes" .
'''
SCHEMA = '''
    t:Case a owl:Class ; rdfs:label "case" ; rdfs:subClassOf ref:Content .
    t:ShelfCase a owl:Class ; rdfs:label "shelf case" ; rdfs:subClassOf t:Case .
    t:Record a owl:Class ; rdfs:label "run record" ; rdfs:subClassOf ref:Content .
    t:SimRecord a owl:Class ; rdfs:label "simulation run record" ; rdfs:subClassOf t:Record .
    t:Task a owl:Class ; rdfs:label "task" ; rdfs:subClassOf ref:Content .
    t:Category a owl:Class ; rdfs:label "case category" ; rdfs:subClassOf ref:Content .
    t:Rule a owl:Class ; rdfs:label "rule" ; rdfs:subClassOf ref:Content .
    t:Assessment a owl:Class ; rdfs:label "assessment" ; rdfs:subClassOf ref:Content .
    t:CaseSet a owl:Class ; rdfs:label "case set" ; rdfs:subClassOf ref:Content .
    t:Observation a owl:Class ; rdfs:label "observation" ; rdfs:subClassOf ref:Content .
    t:Episode a owl:Class ; rdfs:label "episode" ; rdfs:subClassOf ref:Process .
    t:Happening a owl:Class ; rdfs:label "happening" ; rdfs:subClassOf ref:Process .
    t:Closure a owl:Class ; rdfs:label "closure" ; rdfs:subClassOf t:Happening .
    t:Grasp a owl:Class ; rdfs:label "grasp" ; rdfs:subClassOf t:Closure .
    t:Descent a owl:Class ; rdfs:label "descent" ; rdfs:subClassOf t:Happening .
    t:caseCategory a owl:ObjectProperty ; rdfs:label "case category" .
    t:hasTask a owl:ObjectProperty ; rdfs:label "has task" .
    t:hasRecord a owl:ObjectProperty ; rdfs:label "has record" .
    t:documents a owl:ObjectProperty ; rdfs:label "documents" .
    t:hasAssessment a owl:ObjectProperty ; rdfs:label "has assessment" .
    t:appliesRule a owl:ObjectProperty ; rdfs:label "applies rule" .
    t:met a owl:DatatypeProperty ; rdfs:label "check met" .
    t:hasCase a owl:ObjectProperty ; rdfs:label "has case" .
    t:context a owl:ObjectProperty ; rdfs:label "context observation" .
    t:hasObservation a owl:ObjectProperty ; rdfs:label "has observation" .
    t:derivedFrom a owl:ObjectProperty ; rdfs:label "derived from" .
'''
BANK = '''
    b:approach a owl:NamedIndividual, t:Category ; rdfs:label "Approach" .
    b:grasp a owl:NamedIndividual, t:Category ; rdfs:label "Grasp" .
    b:withdrawal a owl:NamedIndividual, t:Category ; rdfs:label "Withdrawal" .
    b:task-2 a owl:NamedIndividual, t:Task ; rdfs:label "Task 2: reach the brick" .
    b:task-10 a owl:NamedIndividual, t:Task ; rdfs:label "Task 10: lift the brick" .
    b:r1 a owl:NamedIndividual, t:Rule ; rdfs:label "Grasp rule" .
    b:r2 a owl:NamedIndividual, t:Rule ; rdfs:label "Withdrawal rule" .

    b:alpha a owl:NamedIndividual, t:ShelfCase ; rdfs:label "Alpha pickup" ;
        rdfs:comment "The arm withdrew holding the brick. A second sentence." ;
        owl:versionInfo "1.0" ;
        t:caseCategory b:grasp, b:withdrawal ; t:hasTask b:task-10 ; t:hasRecord b:rec-a ;
        t:hasAssessment b:as-a1, b:as-a2 ; t:hasObservation b:obs-a .
    b:rec-a a owl:NamedIndividual, t:SimRecord ; rdfs:label "Alpha trajectory" ; t:documents b:run-a .
    b:run-a a owl:NamedIndividual, t:Grasp ; rdfs:label "Alpha closure" .
    b:as-a1 a owl:NamedIndividual, t:Assessment ; rdfs:label "Alpha grasp check" ; t:appliesRule b:r1 ; t:met true .
    b:as-a2 a owl:NamedIndividual, t:Assessment ; rdfs:label "Alpha withdrawal check" ; t:appliesRule b:r2 ;
        t:met false .
    b:obs-a a owl:NamedIndividual, t:Observation ; rdfs:label "Alpha observation" .

    b:beta a owl:NamedIndividual, t:Case ; rdfs:label "Beta closure" ; rdfs:comment "The closure was empty." ;
        t:caseCategory b:grasp ; t:hasTask b:task-10 ; t:hasRecord b:rec-b ; t:hasAssessment b:as-b ;
        t:derivedFrom b:alpha .
    b:rec-b a owl:NamedIndividual, t:SimRecord ; rdfs:label "Beta trajectory" .
    b:as-b a owl:NamedIndividual, t:Assessment ; rdfs:label "Beta grasp check" ; t:appliesRule b:r1 ; t:met false .

    b:gamma a owl:NamedIndividual, t:Case ; rdfs:label "Gamma approach" ;
        t:caseCategory b:approach ; t:hasTask b:task-2 ; t:hasRecord b:rec-c ; t:hasAssessment b:as-c ;
        t:context b:obs-g .
    b:rec-c a owl:NamedIndividual, t:SimRecord, t:Record ; rdfs:label "Gamma trajectory" .
    b:as-c a owl:NamedIndividual, t:Assessment ; rdfs:label "Gamma withdrawal check" ; t:appliesRule b:r2 ;
        t:met true .
    b:obs-g a owl:NamedIndividual, t:Observation ; rdfs:label "Gamma observation" .

    b:delta a owl:NamedIndividual, t:Case ; rdfs:label "Delta review" ;
        t:hasTask b:task-2 ; t:hasRecord b:rec-d ; t:hasAssessment b:as-d .
    b:rec-d a owl:NamedIndividual, t:Record ; rdfs:label "Delta recording" ; t:documents b:ep-7 .
    b:as-d a owl:NamedIndividual, t:Assessment ; rdfs:label "Delta grasp check" ; t:appliesRule b:r1 ; t:met true .
    b:ep-7 a owl:NamedIndividual, t:Episode ; rdfs:label "Episode 7" ; rdfs:comment "A recorded episode." ;
        obo:BFO_0000117 b:p-a, b:p-b, b:p-c, b:p-d .
    b:p-a a owl:NamedIndividual, t:Descent ; rdfs:label "Episode 7, step A" ; rdfs:comment "The last step." .
    b:p-b a owl:NamedIndividual, t:Closure ; rdfs:label "Episode 7, step B" ; obo:BFO_0000063 b:p-a .
    b:p-c a owl:NamedIndividual, t:Descent ; rdfs:label "Episode 7, step C" .
    b:p-d a owl:NamedIndividual, t:Grasp ; rdfs:label "Episode 7, step D" ; obo:BFO_0000063 b:p-b .
    b:ep-8 a owl:NamedIndividual, t:Episode ; rdfs:label "Episode 8" .

    b:epsilon a owl:NamedIndividual, t:Case ; rdfs:label "Epsilon approach" ;
        t:caseCategory b:approach ; t:hasTask [ rdfs:label "an unnamed task" ] ; t:hasRecord b:rec-e .
    b:rec-e a owl:NamedIndividual, t:Record ; rdfs:label "Epsilon recording" .

    b:all a owl:NamedIndividual, t:CaseSet ; rdfs:label "All cases" ;
        t:hasCase b:alpha, b:beta, b:gamma, b:delta, b:epsilon ; t:context b:obs-src .
    b:grasp-set a owl:NamedIndividual, t:CaseSet ; rdfs:label "Grasp cases" ; t:hasCase b:alpha, b:beta .
    b:obs-src a owl:NamedIndividual, t:Observation ; rdfs:label "Source observation" .
'''
HEADER = ' ;\n    dct:subject c:categories ;\n    c:caseFacets c:case-facets ;\n    c:caseParts c:case-parts'
CATEGORIES = '''
    c:categories a skos:ConceptScheme ; rdfs:label "Term categories"@en .
    c:physical a skos:Concept ; skos:topConceptOf c:categories ; rdfs:label "Physical formulation"@en ;
        c:categoryOrder 1 ; c:anchorClass ref:Process .
    c:information a skos:Concept ; skos:topConceptOf c:categories ; rdfs:label "Information formulation"@en ;
        c:categoryOrder 2 ; c:anchorClass ref:Content .
    c:processes a skos:Concept ; skos:inScheme c:categories ; skos:broader c:physical ; skos:notation "P" ;
        rdfs:label "Processes"@en ; c:categoryOrder 1 ; c:anchorClass ref:Process .
    c:records a skos:Concept ; skos:inScheme c:categories ; skos:broader c:information ; skos:notation "Rc" ;
        rdfs:label "Records"@en ; c:categoryOrder 2 ; c:anchorClass t:Record .
'''
FACET_SCHEME = '''
    c:case-facets a skos:ConceptScheme ; rdfs:label "Facets of the example cases"@en ;
        rdfs:comment "A facet is a path of relations from a case."@en ; c:facetOf t:Case .
'''


def facet(name, key, position, label, paths, kind, extra=''):
    listed = ', '.join(f'"{path}"' for path in paths)
    return f'''
    c:{name} a skos:Concept ; skos:inScheme c:case-facets ; skos:notation "{key}" ; c:categoryOrder {position} ;
        rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()} of a case."@en ;
        c:facetPath {listed} ; c:facetValue "{kind}"{extra} .'''


FACETS = ''.join([
    facet('category-facet', 'category', 1, 'Case category', [T + 'caseCategory'], 'individual', ' ; c:facetColumn 1'),
    facet('task-facet', 'task', 2, 'Task', [T + 'hasTask'], 'individual', ' ; c:facetColumn 2'),
    facet('record-facet', 'record', 3, 'Kind of record', [T + 'hasRecord'], 'class', ' ; c:facetColumn 4'),
    facet('happening-facet', 'happening', 4, 'Happening documented',
          [f'{T}hasRecord {T}documents', f'{T}hasRecord {T}documents {OBO}BFO_0000117'], 'class',
          ' ; c:facetCoverage t:Episode'),
    facet('rule-facet', 'rule', 5, 'Rule applied', [f'{T}hasAssessment {T}appliesRule'], 'individual',
          ' ; c:facetQualifier t:met'),
    facet('check-facet', 'check', 6, 'Check met', [f'{T}hasAssessment {T}met'], 'literal', ' ; c:facetColumn 3'),
    facet('set-facet', 'set', 7, 'Case set', ['^' + T + 'hasCase'], 'individual'),
])


def part(name, key, position, label):
    return f'''
    c:{name} a skos:Concept ; skos:topConceptOf c:case-parts ; skos:inScheme c:case-parts ; skos:notation "{key}" ;
        c:categoryOrder {position} ; rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()} of a case."@en .'''


def section(name, key, position, label, broader, paths, extra=''):
    listed = ', '.join(f'"{path}"' for path in paths)
    return f'''
    c:{name} a skos:Concept ; skos:inScheme c:case-parts ; skos:broader c:{broader} ; skos:notation "{key}" ;
        c:categoryOrder {position} ; rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()}."@en ;
        c:partPath {listed}{extra} .'''


PARTS = '\n    c:case-parts a skos:ConceptScheme ; rdfs:label "Parts of a case page"@en .' + ''.join([
    part('outcome', 'outcome', 3, 'Outcome'),
    part('problem', 'problem', 1, 'Problem'),
    part('solution', 'solution', 2, 'Attempted solution'),
    section('tasks', 'tasks', 1, 'Tasks', 'problem', [T + 'hasTask']),
    section('motivating', 'motivating', 2, 'Motivating observations', 'problem',
            [T + 'context', f'^{T}hasCase {T}context']),
    section('run-records', 'records', 1, 'Run records', 'solution', [T + 'hasRecord']),
    section('executions', 'executions', 2, 'Executions', 'solution', [f'{T}hasRecord {T}documents']),
    section('assessments', 'assessments', 1, 'Assessments', 'outcome', [T + 'hasAssessment']),
    section('observations', 'observations', 2, 'Observations', 'outcome', [T + 'hasObservation']),
])


def document(name, body, imports=(), header=''):
    listed = ''.join(f' ;\n    owl:imports <{BASE}{target}>' for target in imports)
    return name, BASE + name, f'{PREFIXES}<{BASE}{name}> a owl:Ontology{listed}{header} .\n{body}'


def collection(declared=CATEGORIES + FACET_SCHEME + FACETS + PARTS, header=HEADER, bank=BANK, schema=SCHEMA):
    """The index of a collection whose collection ontology imports the schema and the case base and
    states ``declared``."""
    documents = [document('cases-reference', REFERENCE), document('cases-schema', schema, ['cases-reference']),
                 document('cases-bank', bank, ['cases-schema']),
                 document('cases-collection', declared, ['cases-schema', 'cases-bank'],
                          ' ;\n    rdfs:label "Example cases"@en' + header)]
    rows = [(name, str(node), None) for name, _, text in documents
            for node in set(Graph().parse(data=text, format='turtle').subjects(RDF.type)) if isinstance(node, URIRef)]
    return Hierarchy(documents, rows, reference_names=['cases-reference'])


@pytest.fixture(scope='module')
def index():
    return collection()


@pytest.fixture(scope='module')
def declared(index):
    return declarations(index, COLLECTION)


def key(fragment):
    return 'cases-bank.' + fragment


def flat(facet_view):
    """The values of a facet on the case index in the order of the page, each with its count. A
    value comes first, then its pairs and its subclasses, and the entry "none stated" comes last."""
    found = []

    def walk(nodes):
        for node in nodes:
            found.append((node['key'], node['count']))
            found.extend((pair['key'], pair['count']) for pair in node['pairs'])
            walk(node['children'])
    walk(facet_view['values'])
    if facet_view['none'] is not None:
        found.append(('-', facet_view['none']['count']))
    return found


def facet_of(view, name):
    return next(entry for entry in view['facets'] if entry['key'] == name)


def labels(refs):
    return [ref['label'] for ref in refs]


def case_keys(view):
    return [row['key'] for row in view['rows']]


# --- Declarations ---

def test_the_facets_in_their_order_with_their_paths_kinds_and_settings(declared):
    assert declared.cases == T + 'Case'
    assert (declared.label, declared.comment) == ('Facets of the example cases',
                                                  'A facet is a path of relations from a case.')
    assert [f.key for f in declared.facets] == ['category', 'task', 'record', 'happening', 'rule', 'check', 'set']
    assert [f.kind for f in declared.facets] == ['individual', 'individual', 'class', 'class', 'individual',
                                                 'literal', 'individual']
    happening = declared.facets[3]
    assert happening.label == 'Happening documented' and happening.comment == 'The happening documented of a case.'
    assert happening.paths == ((Step(T + 'hasRecord', False), Step(T + 'documents', False)),
                               (Step(T + 'hasRecord', False), Step(T + 'documents', False),
                                Step(OBO + 'BFO_0000117', False)))
    assert happening.coverage == T + 'Episode' and happening.qualifier is None and happening.column is None
    assert declared.facets[4].qualifier == T + 'met'
    assert [(f.key, f.column) for f in declared.facets if f.column] == [('category', 1), ('task', 2),
                                                                         ('record', 4), ('check', 3)]


def test_a_path_against_the_direction_of_its_relation(declared):
    assert declared.facets[-1].paths == ((Step(T + 'hasCase', True),),)


def test_the_parts_in_their_order_with_their_sections(declared):
    assert [(p.key, p.label) for p in declared.parts] == [('problem', 'Problem'), ('solution', 'Attempted solution'),
                                                          ('outcome', 'Outcome')]
    assert [[s.key for s in p.sections] for p in declared.parts] == [
        ['tasks', 'motivating'], ['records', 'executions'], ['assessments', 'observations']]
    motivating = declared.parts[0].sections[1]
    assert motivating.paths == ((Step(T + 'context', False),),
                                (Step(T + 'hasCase', True), Step(T + 'context', False)))


def test_the_declarations_are_read_once_per_index(index, declared):
    assert declarations(index, COLLECTION) is declared


def test_no_declarations_without_a_scheme_of_the_facets():
    assert declarations(collection(header=' ;\n    dct:subject c:categories'), COLLECTION) is None


def test_no_declarations_without_a_class_of_the_cases():
    scheme = FACET_SCHEME.replace(' ; c:facetOf t:Case', '')
    assert declarations(collection(CATEGORIES + scheme + FACETS + PARTS), COLLECTION) is None


def test_no_declarations_without_a_readable_facet():
    unreadable = facet('one', 'one', 1, 'One', ['not a path'], 'individual')
    assert declarations(collection(CATEGORIES + FACET_SCHEME + unreadable + PARTS), COLLECTION) is None


def test_the_parts_are_empty_without_a_scheme_of_the_parts():
    found = declarations(collection(header=HEADER.replace(' ;\n    c:caseParts c:case-parts', '')), COLLECTION)
    assert found.parts == () and len(found.facets) == 7


def test_an_unreadable_facet_is_left_out_with_a_warning(caplog):
    extra = ''.join([
        facet('word', 'word', 8, 'Word', [f'{T}hasTask t:hasRecord'], 'individual'),
        facet('empty', 'empty', 9, 'Empty', [''], 'individual'),
        facet('colour', 'colour', 10, 'Colour', [T + 'hasTask'], 'colour'),
        facet('again', 'task', 11, 'Task again', [T + 'hasRecord'], 'individual'),
        facet('page', 'page', 12, 'Page', [T + 'hasRecord'], 'individual'),
        facet('upper', 'Upper', 13, 'Upper', [T + 'hasRecord'], 'individual'),
        facet('key', 'key', 14, 'Key', [T + 'hasRecord'], 'individual'),
    ])
    with caplog.at_level(logging.WARNING, logger='web.collection_cases'):
        found = declarations(collection(CATEGORIES + FACET_SCHEME + FACETS + extra + PARTS), COLLECTION)
    assert [f.key for f in found.facets] == ['category', 'task', 'record', 'happening', 'rule', 'check', 'set']
    assert found.facets[1].label == 'Task'
    warned = caplog.text
    for name in ('word', 'empty', 'colour', 'again', 'page', 'upper', 'key'):
        assert f'{BASE}cases-collection#{name}' in warned, name


def test_a_section_without_a_path_and_a_part_without_a_section_are_left_out(caplog):
    parts = PARTS.replace(f'c:partPath "{T}hasObservation"', 'c:partPath "nothing here"')
    parts = parts.replace(f'c:partPath "{T}hasAssessment"', 'c:partPath ""')
    with caplog.at_level(logging.WARNING, logger='web.collection_cases'):
        found = declarations(collection(CATEGORIES + FACET_SCHEME + FACETS + parts), COLLECTION)
    assert [p.key for p in found.parts] == ['problem', 'solution']
    assert f'{BASE}cases-collection#observations' in caplog.text
    assert f'{BASE}cases-collection#outcome' in caplog.text


def test_a_second_scheme_under_the_header_leaves_the_categories_as_they_are(index):
    scheme = scheme_of(index, COLLECTION)
    assert scheme.iri == BASE + 'cases-collection#categories'
    assert [c.letter for c in scheme.categories] == ['P', 'Rc']


# --- Cases and values ---

def test_an_individual_of_a_subclass_of_the_class_of_the_cases_is_a_case(index, declared):
    view = index_view(index, declared, {})
    assert sorted(case_keys(view)) == sorted(key(name) for name in ('alpha', 'beta', 'gamma', 'delta', 'epsilon'))
    assert (view['total'], view['selected'], view['page'], view['pages']) == (5, 5, 1, 1)


def test_the_values_of_each_kind_with_their_counts(index, declared):
    view = index_view(index, declared, {})
    assert flat(facet_of(view, 'category')) == [(key('approach'), 2), (key('grasp'), 2), (key('withdrawal'), 1),
                                                ('-', 1)]
    assert flat(facet_of(view, 'check')) == [('true', 3), ('false', 2), ('-', 1)]
    assert [v['label'] for v in facet_of(view, 'check')['values']] == ['yes', 'no']
    assert flat(facet_of(view, 'set')) == [(key('all'), 5), (key('grasp-set'), 2)]


def test_a_class_value_brings_the_ancestors_that_the_collection_defines(index, declared):
    view = index_view(index, declared, {})
    assert flat(facet_of(view, 'record')) == [('Record', 5), ('SimRecord', 3)]
    happening = flat(facet_of(view, 'happening'))
    assert happening == [('Episode', 1), ('Happening', 2), ('Closure', 2), ('Grasp', 2), ('Descent', 1), ('-', 3)]
    assert all(found not in ('Process', 'Entity', 'Content') for found, _ in happening)


def test_the_pairs_of_a_qualifier_are_listed_below_their_value(index, declared):
    rule = facet_of(index_view(index, declared, {}), 'rule')
    assert flat(rule) == [(key('r1'), 3), (key('r1') + '~true', 2), (key('r1') + '~false', 1),
                          (key('r2'), 2), (key('r2') + '~true', 1), (key('r2') + '~false', 1), ('-', 1)]
    assert [pair['label'] for pair in rule['values'][0]['pairs']] == ['check met: yes', 'check met: no']


def test_a_blank_node_at_the_end_of_a_path_is_left_out(index, declared):
    task = facet_of(index_view(index, declared, {}), 'task')
    assert flat(task) == [(key('task-2'), 2), (key('task-10'), 2), ('-', 1)]
    assert index_view(index, declared, {'task': '-'})['rows'][0]['key'] == key('epsilon')


def test_the_key_of_an_individual_without_an_ontology_and_of_two_values_with_one_key():
    elsewhere = 'https://example.org/elsewhere#task-x'
    other = BASE + 'other#task-10'
    bank = BANK + f'''
    b:zeta a owl:NamedIndividual, t:Case ; rdfs:label "Zeta" ; t:hasTask <{elsewhere}>, <{other}> .
    <{other}> a owl:NamedIndividual, t:Task ; rdfs:label "Other task 10" .
'''
    built = collection(bank=bank)
    task = facet_of(index_view(built, declarations(built, COLLECTION), {}), 'task')
    assert sorted(found for found, _ in flat(task)) == sorted([key('task-2'), B + 'task-10', other, elsewhere, '-'])


# --- Order ---

def test_the_values_are_in_the_order_of_their_labels_with_numbers_compared_as_numbers(index, declared):
    task = facet_of(index_view(index, declared, {}), 'task')
    assert [v['label'] for v in task['values']] == ['Task 2: reach the brick', 'Task 10: lift the brick']


def test_a_class_value_is_listed_below_its_parent_among_the_values(index, declared):
    happening = facet_of(index_view(index, declared, {}), 'happening')
    assert [v['label'] for v in happening['values']] == ['episode', 'happening']
    below = happening['values'][1]['children']
    assert [v['label'] for v in below] == ['closure', 'descent']
    assert [v['label'] for v in below[0]['children']] == ['grasp']


def test_the_cases_follow_their_first_value_in_the_first_facet_and_those_without_one_come_last(index, declared):
    view = index_view(index, declared, {})
    assert case_keys(view) == [key(name) for name in ('epsilon', 'gamma', 'alpha', 'beta', 'delta')]


# --- Selection and counts ---

def test_a_selection_of_one_value(index, declared):
    view = index_view(index, declared, {'category': key('grasp')})
    assert case_keys(view) == [key('alpha'), key('beta')]
    assert (view['total'], view['selected']) == (5, 2)
    # The values beside the selected one keep their counts
    category = facet_of(view, 'category')
    assert flat(category) == [(key('approach'), 2), (key('grasp'), 2), (key('withdrawal'), 1), ('-', 1)]
    assert category['selected'] == key('grasp')
    assert [v['selected'] for v in category['values']] == [False, True, False]
    # A value with the count 0 is left out
    assert flat(facet_of(view, 'task')) == [(key('task-10'), 2)]
    assert flat(facet_of(view, 'happening')) == [('Happening', 1), ('Closure', 1), ('Grasp', 1), ('-', 1)]


def test_a_selection_in_two_facets(index, declared):
    view = index_view(index, declared, {'category': key('grasp'), 'check': 'true'})
    assert case_keys(view) == [key('alpha')]
    assert flat(facet_of(view, 'check')) == [('true', 1), ('false', 2)]
    assert flat(facet_of(view, 'category')) == [(key('approach'), 1), (key('grasp'), 1), (key('withdrawal'), 1),
                                                ('-', 1)]
    assert [(chip['facet'], chip['value'], chip['params']) for chip in view['chips']] == [
        ('Case category', 'Grasp', {'check': 'true'}), ('Check met', 'yes', {'category': key('grasp')})]


def test_a_selection_of_a_pair(index, declared):
    view = index_view(index, declared, {'rule': key('r1') + '~false'})
    assert case_keys(view) == [key('beta')]
    rule = facet_of(view, 'rule')
    assert rule['selected'] == key('r1') + '~false'
    assert [pair['selected'] for pair in rule['values'][0]['pairs']] == [False, True]
    assert view['chips'][0]['value'] == 'Grasp rule, check met: no'


def test_a_selection_of_the_cases_without_a_value(index, declared):
    view = index_view(index, declared, {'category': '-'})
    assert case_keys(view) == [key('delta')]
    assert facet_of(view, 'category')['none']['selected'] is True
    assert view['chips'][0]['value'] == 'none stated'


def test_a_superclass_selects_the_cases_of_its_subclasses(index, declared):
    assert case_keys(index_view(index, declared, {'happening': 'Closure'})) == [key('alpha'), key('delta')]
    assert len(index_view(index, declared, {'record': 'Record'})['rows']) == 5


def test_the_parameters_of_a_value_add_it_and_those_of_the_selected_value_remove_it(index, declared):
    view = index_view(index, declared, {'category': key('grasp')})
    category, task = facet_of(view, 'category'), facet_of(view, 'task')
    assert category['values'][0]['params'] == {'category': key('approach')}
    assert category['values'][1]['params'] == {}
    assert task['values'][0]['params'] == {'category': key('grasp'), 'task': key('task-10')}
    assert category['none']['params'] == {'category': '-'}


def test_a_selected_value_with_the_count_0_is_shown(index, declared):
    view = index_view(index, declared, {'category': key('grasp'), 'task': key('task-2')})
    assert view['rows'] == [] and view['selected'] == 0
    assert flat(facet_of(view, 'task')) == [(key('task-2'), 0), (key('task-10'), 2)]
    assert flat(facet_of(view, 'category')) == [(key('approach'), 1), (key('grasp'), 0), ('-', 1)]


def test_unknown_names_give_none_and_a_known_value_without_a_selected_case_gives_an_empty_list(index, declared):
    assert index_view(index, declared, {'nowhere': key('grasp')}) is None
    assert index_view(index, declared, {'category': 'nowhere'}) is None
    assert index_view(index, declared, {'category': key('grasp') + '~true'}) is None
    assert index_view(index, declared, {'set': '-'})['rows'] == []
    assert index_view(index, declared, {'check': 'true', 'category': '-'})['rows'][0]['key'] == key('delta')


def test_the_page_number_is_brought_into_its_range(index, declared):
    for number in (-3, 0, 1, 2, 99):
        view = index_view(index, declared, {}, page=number)
        assert (view['page'], view['pages'], len(view['rows'])) == (1, 1, 5), number


def test_a_page_has_the_page_size_of_the_member_lists(index, declared, monkeypatch):
    assert cc.PAGE_SIZE == display.PAGE_SIZE == 24
    monkeypatch.setattr(cc, 'PAGE_SIZE', 2)
    view = index_view(index, declared, {}, page=3)
    assert (view['page'], view['pages'], case_keys(view)) == (3, 3, [key('delta')])
    assert index_view(index, declared, {}, page=7)['page'] == 3


# --- Rows and coverage ---

def test_the_columns_of_the_table_in_the_order_of_their_positions(index, declared):
    view = index_view(index, declared, {})
    assert [column['key'] for column in view['columns']] == ['category', 'task', 'check', 'record']
    alpha = next(row for row in view['rows'] if row['key'] == key('alpha'))
    assert [cell['facet'] for cell in alpha['cells']] == ['category', 'task', 'check', 'record']
    assert [[v['label'] for v in cell['values']] for cell in alpha['cells']] == [
        ['Grasp', 'Withdrawal'], ['Task 10: lift the brick'], ['yes', 'no'], ['simulation run record']]
    assert alpha['summary'] == 'The arm withdrew holding the brick.'
    assert alpha['case']['label'] == 'Alpha pickup' and alpha['case']['ontology'] == 'cases-bank'
    delta = view['rows'][-1]
    assert [cell['values'] for cell in delta['cells']][0] == []
    assert [v['label'] for v in delta['cells'][3]['values']] == ['run record']


def test_the_coverage_of_a_facet(index, declared):
    coverage = index_view(index, declared, {'category': key('grasp')})['coverage']
    assert [(c['facet'], c['facet_label'], c['class']['label'], c['total'], c['without']) for c in coverage] == [
        ('happening', 'Happening documented', 'episode', 2, 1)]


# --- Case page ---

def sections(view):
    return [(s['key'], s['count'], labels(card['term'] for card in s['cards']))
            for part in view['parts'] for s in part['sections']]


def test_the_sections_of_a_case_page_with_their_cards_in_order(index, declared):
    view = case_view(index, declared, B + 'alpha')
    assert (view['key'], view['label'], view['comment']) == (key('alpha'), 'Alpha pickup',
                                                             'The arm withdrew holding the brick. A second sentence.')
    assert labels(view['classes']) == ['shelf case'] and view['ontology'] == 'cases-bank'
    assert [p['key'] for p in view['parts']] == ['problem', 'solution', 'outcome']
    assert sections(view) == [
        ('tasks', 1, ['Task 10: lift the brick']), ('motivating', 1, ['Source observation']),
        ('records', 1, ['Alpha trajectory']), ('executions', 1, ['Alpha closure']),
        ('assessments', 2, ['Alpha grasp check', 'Alpha withdrawal check']), ('observations', 1, ['Alpha observation'])]
    assert [(s['label'], s['count']) for s in view['summary']] == [
        ('Tasks', 1), ('Motivating observations', 1), ('Run records', 1), ('Executions', 1), ('Assessments', 2),
        ('Observations', 1)]


def test_a_section_with_two_paths_and_an_empty_section(index, declared):
    gamma = case_view(index, declared, B + 'gamma')
    assert sections(gamma)[1] == ('motivating', 2, ['Gamma observation', 'Source observation'])
    beta = case_view(index, declared, B + 'beta')
    assert ('observations', 0, []) in sections(beta) and ('executions', 0, []) in sections(beta)
    assert 'Observations' not in [s['label'] for s in beta['summary']]


def test_the_header_of_a_case_page(index, declared):
    view = case_view(index, declared, B + 'alpha')
    assert view['trail'] == {'key': key('grasp'), 'label': 'Grasp', 'params': {'category': key('grasp')}}
    rule = next(entry for entry in view['facets'] if entry['key'] == 'rule')
    assert [(v['label'], v['params'], [(p['label'], p['params']) for p in v['pairs']]) for v in rule['values']] == [
        ('Grasp rule', {'rule': key('r1')}, [('check met: yes', {'rule': key('r1') + '~true'})]),
        ('Withdrawal rule', {'rule': key('r2')}, [('check met: no', {'rule': key('r2') + '~false'})])]
    happening = next(entry for entry in view['facets'] if entry['key'] == 'happening')
    assert [v['label'] for v in happening['values']] == ['grasp']
    delta = case_view(index, declared, B + 'delta')
    assert delta['trail'] is None
    category = delta['facets'][0]
    assert category['values'] == [] and category['none'] == {'category': '-'}


def test_a_card_has_its_classes_its_category_and_its_relations(index, declared):
    view = case_view(index, declared, B + 'alpha')
    card = view['parts'][1]['sections'][0]['cards'][0]
    assert (card['key'], card['term']['label']) == (key('rec-a'), 'Alpha trajectory')
    assert labels(card['classes']) == ['simulation run record']
    assert card['category']['letter'] == 'Rc'
    assert [(r['property']['label'], r['count'], labels(r['values'])) for r in card['relations']] == [
        ('documents', 1, ['Alpha closure'])]
    assert card['parts'] == []


def test_a_card_of_an_execution_has_its_occurrent_parts_in_their_order(index, declared):
    view = case_view(index, declared, B + 'delta')
    card = view['parts'][1]['sections'][1]['cards'][0]
    assert card['term']['label'] == 'Episode 7' and card['comment'] == 'A recorded episode.'
    assert card['category']['letter'] == 'P'
    assert labels(part['term'] for part in card['parts']) == ['Episode 7, step C', 'Episode 7, step D',
                                                              'Episode 7, step B', 'Episode 7, step A']
    # The relation has occurrent part is the list of the parts
    assert card['relations'] == []


def test_the_other_statements_leave_out_the_relations_of_the_paths(index, declared):
    alpha = case_view(index, declared, B + 'alpha')
    assert [(r['property']['label'], labels(r['values'])) for r in alpha['other']] == [('versionInfo', ['1.0'])]
    beta = case_view(index, declared, B + 'beta')
    assert [(r['property']['label'], labels(r['values'])) for r in beta['other']] == [
        ('derived from', ['Alpha pickup'])]


def test_the_cases_that_name_the_case(index, declared):
    alpha = case_view(index, declared, B + 'alpha')
    assert [(row['key'], row['case']['label'], row['relations']) for row in alpha['named_by']] == [
        (key('beta'), 'Beta closure', ['derived from'])]
    assert case_view(index, declared, B + 'gamma')['named_by'] == []


def test_the_cases_with_a_value_in_common(index, declared):
    alpha = case_view(index, declared, B + 'alpha')
    rows = [(row['facet'], row['value'], row['count'], labels(row['cases'])) for row in alpha['common']]
    assert rows == [
        ('category', key('grasp'), 1, ['Beta closure']),
        ('task', key('task-10'), 1, ['Beta closure']),
        ('record', 'SimRecord', 2, ['Gamma approach', 'Beta closure']),
        ('happening', 'Grasp', 1, ['Delta review']),
        ('rule', key('r1'), 2, ['Beta closure', 'Delta review']),
        ('rule', key('r2'), 1, ['Gamma approach']),
        ('check', 'true', 2, ['Gamma approach', 'Delta review']),
        ('check', 'false', 1, ['Beta closure']),
        ('set', key('all'), 4, ['Epsilon approach', 'Gamma approach', 'Beta closure', 'Delta review']),
        ('set', key('grasp-set'), 1, ['Beta closure'])]
    first = alpha['common'][0]
    assert (first['facet_label'], first['value_label'], first['params']) == ('Case category', 'Grasp',
                                                                             {'category': key('grasp')})


def test_a_row_of_the_values_in_common_names_the_first_cases(index, declared, monkeypatch):
    monkeypatch.setattr(cc, 'PREVIEW', 2)
    built = collection()
    alpha = case_view(built, declarations(built, COLLECTION), B + 'alpha')
    row = next(row for row in alpha['common'] if row['value'] == key('all'))
    assert row['count'] == 4 and labels(row['cases']) == ['Epsilon approach', 'Gamma approach']


def test_a_term_that_is_no_case_has_no_case_page(index, declared):
    assert case_view(index, declared, B + 'rec-a') is None
    assert case_view(index, declared, T + 'Case') is None


# --- Card "Cases" ---

def rows_of(found):
    return [(row['kind'], row['key'], row['label'], row['count'], labels(row['cases']), labels(row['through']),
             row['params']) for row in found]


def test_the_card_of_a_class_has_a_row_for_each_facet_of_the_kind_class(index, declared):
    assert rows_of(term_cases(index, declared, T + 'Closure')) == [
        ('facet', 'happening', 'Happening documented', 2, [], [], {'happening': 'Closure'})]
    assert rows_of(term_cases(index, declared, T + 'SimRecord')) == [
        ('facet', 'record', 'Kind of record', 3, [], [], {'record': 'SimRecord'})]


def test_the_card_of_an_individual_under_a_facet_of_the_kind_individual(index, declared):
    assert rows_of(term_cases(index, declared, B + 'task-10')) == [
        ('facet', 'task', 'Task', 2, ['Alpha pickup', 'Beta closure'], [], {'task': key('task-10')})]


def test_the_card_of_a_component_under_its_section(index, declared):
    assert rows_of(term_cases(index, declared, B + 'rec-a')) == [
        ('section', 'records', 'Run records', 1, ['Alpha pickup'], [], None)]


def test_a_node_behind_a_path_of_two_relations_names_the_nodes_before_the_end(index, declared):
    assert rows_of(term_cases(index, declared, B + 'r1')) == [
        ('facet', 'rule', 'Rule applied', 3, ['Alpha pickup', 'Beta closure', 'Delta review'],
         ['Alpha grasp check', 'Beta grasp check', 'Delta grasp check'], {'rule': key('r1')})]
    assert rows_of(term_cases(index, declared, B + 'obs-src')) == [
        ('section', 'motivating', 'Motivating observations', 5,
         ['Epsilon approach', 'Gamma approach', 'Alpha pickup', 'Beta closure', 'Delta review'], ['All cases'], None)]


def test_a_path_that_a_section_and_a_facet_of_the_kind_class_state_has_the_label_of_the_section(index, declared):
    assert rows_of(term_cases(index, declared, B + 'ep-7')) == [
        ('section', 'executions', 'Executions', 1, ['Delta review'], ['Delta recording'], None)]
    assert rows_of(term_cases(index, declared, B + 'p-b')) == [
        ('facet', 'happening', 'Happening documented', 1, ['Delta review'], ['Episode 7'], None)]


def test_a_term_without_a_row(index, declared):
    assert term_cases(index, declared, B + 'ep-8') == []
    assert term_cases(index, declared, B + 'alpha') == []
    assert term_cases(index, declared, T + 'Case') == []


# --- Occurrent parts and the collection page ---

def test_the_occurrent_parts_follow_precedes_where_it_differs_from_the_labels(index):
    parts = occurrent_parts(index, B + 'ep-7')
    assert [part['key'] for part in parts] == [key('p-c'), key('p-d'), key('p-b'), key('p-a')]
    last = parts[-1]
    assert (labels(last['classes']), last['comment']) == (['descent'], 'The last step.')


def test_the_occurrent_parts_without_a_statement_of_precedes_follow_their_labels():
    bank = BANK.replace('obo:BFO_0000063 b:p-a', 'rdfs:comment "No order."').replace(
        'obo:BFO_0000063 b:p-b', 'rdfs:comment "No order."')
    parts = occurrent_parts(collection(bank=bank), B + 'ep-7')
    assert labels(part['term'] for part in parts) == ['Episode 7, step A', 'Episode 7, step B', 'Episode 7, step C',
                                                      'Episode 7, step D']


def test_the_occurrent_parts_in_a_cycle_of_precedes_follow_their_labels():
    bank = BANK + '''
    b:ep-9 a owl:NamedIndividual, t:Episode ; rdfs:label "Episode 9" ; obo:BFO_0000117 b:q-1, b:q-2, b:q-3 .
    b:q-1 a owl:NamedIndividual, t:Descent ; rdfs:label "Episode 9, part 1" ; obo:BFO_0000063 b:q-2 .
    b:q-2 a owl:NamedIndividual, t:Descent ; rdfs:label "Episode 9, part 2" ; obo:BFO_0000063 b:q-1 .
    b:q-3 a owl:NamedIndividual, t:Descent ; rdfs:label "Episode 9, part 3" .
'''
    parts = occurrent_parts(collection(bank=bank), B + 'ep-9')
    assert labels(part['term'] for part in parts) == ['Episode 9, part 3', 'Episode 9, part 1', 'Episode 9, part 2']


def test_a_term_without_occurrent_parts(index):
    assert occurrent_parts(index, B + 'alpha') == []


def test_the_values_of_the_first_facet_for_the_collection_page(index, declared):
    landing = landing_cases(index, declared)
    assert (landing['key'], landing['label'], landing['total'], landing['none']) == ('category', 'Case category', 5, 1)
    assert [(v['key'], v['label'], v['count'], v['params']) for v in landing['values']] == [
        (key('approach'), 'Approach', 2, {'category': key('approach')}),
        (key('grasp'), 'Grasp', 2, {'category': key('grasp')}),
        (key('withdrawal'), 'Withdrawal', 1, {'category': key('withdrawal')})]


# --- Cases below a case ---

NESTED_SCHEMA = SCHEMA + '''
    t:Dataset a owl:Class ; rdfs:label "dataset" ; rdfs:subClassOf ref:Content .
    t:Machine a owl:Class ; rdfs:label "machine" ; rdfs:subClassOf ref:Entity .
    t:Arm a owl:Class ; rdfs:label "arm" ; rdfs:subClassOf t:Machine .
    t:hasSubCase a owl:ObjectProperty ; rdfs:label "has sub case" .
    t:arm a owl:ObjectProperty ; rdfs:label "has arm" .
    t:design a owl:AnnotationProperty ; rdfs:label "design" .
'''
NESTED_BANK = BANK + '''
    b:task-20 a owl:NamedIndividual, t:Task ; rdfs:label "Task 20: move the brick" .
    b:data a owl:NamedIndividual, t:Dataset ; rdfs:label "Recorded dataset" .
    b:arm-1 a owl:NamedIndividual, t:Arm ; rdfs:label "Arm 1" .
    b:omega a owl:NamedIndividual, t:Case ; rdfs:label "Omega task" ; rdfs:comment "The whole task." ;
        t:hasTask b:task-20 ; t:hasSubCase b:alpha, b:beta, b:gamma ; t:hasRecord b:rec-d ;
        t:derivedFrom b:data ; t:design t:Arm .
    b:delta t:documents b:ep-7 .
    b:beta t:arm b:arm-1 .
'''


def value(name, key, position, label, above, paths):
    listed = ', '.join(f'"{path}"' for path in paths)
    return f'''
    c:{name} a skos:Concept ; skos:inScheme c:case-facets ; skos:broader c:{above} ; skos:notation "{key}" ;
        c:categoryOrder {position} ; rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()}."@en ;
        c:facetPath {listed} .'''


ENTRY = '''
    c:entry-facet a skos:Concept ; skos:inScheme c:case-facets ; skos:notation "entry" ; c:categoryOrder 8 ;
        rdfs:label "Kind of entry"@en ; rdfs:comment "The kind of entry of a case."@en ;
        c:facetValue "concept" ; c:facetColumn 0 .''' + ''.join([
    value('whole', 'task-case', 1, 'Task case', 'entry-facet', [T + 'hasSubCase']),
    value('unit', 'unit-case', 2, 'Unit case', 'entry-facet', ['^' + T + 'hasSubCase']),
    value('run', 'reviewed-run', 3, 'Reviewed run', 'entry-facet', [T + 'documents']),
    value('draft', 'draft', 4, 'Draft', 'entry-facet', [T + 'draftOf']),
])
DESIGN = facet('design-facet', 'design', 9, 'Design', [T + 'design', T + 'arm'], 'class')
NESTED_PARTS = PARTS + ''.join([
    section('unit-cases', 'units', 0, 'Unit cases', 'solution', [T + 'hasSubCase'], ' ; c:partValue "case"'),
    section('sources', 'sources', 3, 'Sources', 'solution', [T + 'derivedFrom']),
    section('reviewed', 'reviewed', 3, 'Reviewed runs', 'outcome', [f'{T}hasRecord {T}documents ^{T}documents'],
            ' ; c:partValue "case"'),
])
NESTED = CATEGORIES + FACET_SCHEME + FACETS + ENTRY + DESIGN + NESTED_PARTS
NESTED_FACETS = ['category', 'task', 'record', 'happening', 'rule', 'check', 'set', 'entry', 'design']


def nested_collection(declared=NESTED, bank=NESTED_BANK):
    return collection(declared, bank=bank, schema=NESTED_SCHEMA)


@pytest.fixture(scope='module')
def nested():
    return nested_collection()


@pytest.fixture(scope='module')
def stated(nested):
    return declarations(nested, COLLECTION)


def section_of(view, name):
    return next(s for part in view['parts'] for s in part['sections'] if s['key'] == name)


def section_keys(view):
    return [s['key'] for part in view['parts'] for s in part['sections']]


def groups(section_view):
    return [(group['key'], group['label'], [row['key'] for row in group['rows']])
            for group in section_view['groups']]


def places(view):
    """Each row of the index with its depth, the case that lists it, and whether that case has a row."""
    return [(row['key'], row['depth'], row['within'] and (row['within']['key'], row['within']['shown']))
            for row in view['rows']]


def test_a_facet_of_the_kind_concept_declares_its_values(stated):
    assert [f.key for f in stated.facets] == NESTED_FACETS
    entry = stated.facets[7]
    assert (entry.kind, entry.paths, entry.qualifier, entry.coverage, entry.column) == ('concept', (), None, None, 0)
    assert [(v.key, v.label, v.comment) for v in entry.values] == [
        ('task-case', 'Task case', 'The task case.'), ('unit-case', 'Unit case', 'The unit case.'),
        ('reviewed-run', 'Reviewed run', 'The reviewed run.'), ('draft', 'Draft', 'The draft.')]
    assert entry.values[0].iri == COLLECTION + '#whole'
    assert entry.values[1].paths == ((Step(T + 'hasSubCase', True),),)
    assert all(f.values == () for f in stated.facets if f.kind != 'concept')


def test_the_kind_of_a_section_and_the_sections_that_list_cases(stated, declared):
    assert {s.key: s.kind for p in stated.parts for s in p.sections} == {
        'tasks': 'individual', 'motivating': 'individual', 'units': 'case', 'records': 'individual',
        'executions': 'individual', 'sources': 'individual', 'assessments': 'individual',
        'observations': 'individual', 'reviewed': 'case'}
    assert [s.key for s in stated.listings] == ['units', 'reviewed']
    assert declared.listings == ()


def test_an_unreadable_value_or_section_is_left_out_with_a_warning(caplog):
    extra = ''.join([
        value('upper', 'Upper', 5, 'Upper', 'entry-facet', [T + 'hasTask']),
        value('again', 'unit-case', 6, 'Unit again', 'entry-facet', [T + 'hasTask']),
        value('pathless', 'pathless', 7, 'Pathless', 'entry-facet', ['no path']),
        value('stray', 'stray', 1, 'Stray', 'task-facet', [T + 'hasTask']),
        value('deep', 'deep', 1, 'Deep', 'whole', [T + 'hasTask']),
        f'''
    c:bare-facet a skos:Concept ; skos:inScheme c:case-facets ; skos:notation "bare" ; c:categoryOrder 10 ;
        rdfs:label "Bare"@en ; c:facetValue "concept" .
    c:entry-facet c:facetPath "{T}hasTask" .''',
        section('odd', 'odd', 9, 'Odd', 'problem', [T + 'hasTask'], ' ; c:partValue "colour"'),
    ])
    with caplog.at_level(logging.WARNING, logger='web.collection_cases'):
        found = declarations(nested_collection(NESTED + extra), COLLECTION)
    # A facet of the kind concept without a value is left out, and one with a path keeps its values
    assert [f.key for f in found.facets] == NESTED_FACETS
    entry = found.facets[7]
    assert [v.key for v in entry.values] == ['task-case', 'unit-case', 'reviewed-run', 'draft']
    assert entry.values[1].label == 'Unit case' and entry.paths == ()
    assert found.facets[1].values == ()
    assert 'odd' not in [s.key for p in found.parts for s in p.sections]
    for name in ('upper', 'again', 'pathless', 'stray', 'deep', 'bare-facet', 'odd'):
        assert f'{BASE}cases-collection#{name}' in caplog.text, name
    assert f'the paths of the facet {BASE}cases-collection#entry-facet are not read' in caplog.text


def test_the_declared_values_in_their_order_with_their_counts(nested, stated):
    view = index_view(nested, stated, {})
    entry = facet_of(view, 'entry')
    assert entry['kind'] == 'concept'
    assert flat(entry) == [('task-case', 1), ('unit-case', 3), ('reviewed-run', 1), ('-', 1)]
    assert [v['label'] for v in entry['values']] == ['Task case', 'Unit case', 'Reviewed run']
    assert entry['values'][0]['term']['iri'] == COLLECTION + '#whole'


def test_declared_entry_paths_can_require_a_specific_set_or_class():
    schema = NESTED_SCHEMA + """
        t:Attempt a owl:Class ; rdfs:subClassOf t:Case .
        t:Demonstration a owl:Class ; rdfs:subClassOf t:Attempt .
    """
    bank = NESTED_BANK + """
        b:groups t:includes b:omega .
        b:study t:includes b:alpha .
        b:alpha a t:Demonstration .
        b:delta a t:Attempt .
    """
    entries = value('grouping', 'grouping', 5, 'Grouping', 'entry-facet', ['^' + T + 'includes'])
    entries += value('attempt', 'attempt', 6, 'Physical Attempt', 'entry-facet',
                     ['http://www.w3.org/1999/02/22-rdf-syntax-ns#type'])
    index = collection(NESTED + entries + 'c:grouping c:facetTarget b:groups . c:attempt c:facetTarget t:Attempt .',
                       bank=bank, schema=schema)
    declared = declarations(index, COLLECTION)
    assert set(case_keys(index_view(index, declared, {'entry': 'attempt'}))) == {key('alpha'), key('delta')}
    assert case_keys(index_view(index, declared, {'entry': 'grouping'})) == [key('omega')]


def test_a_selection_of_a_declared_value(nested, stated):
    view = index_view(nested, stated, {'entry': 'unit-case'})
    assert case_keys(view) == [key('gamma'), key('alpha'), key('beta')]
    assert [(chip['facet'], chip['value']) for chip in view['chips']] == [('Kind of entry', 'Unit case')]
    assert case_keys(index_view(nested, stated, {'entry': '-'})) == [key('epsilon')]
    assert case_keys(index_view(nested, stated, {'entry': 'reviewed-run', 'category': '-'})) == [key('delta')]
    # A declared value that no case has is unknown
    assert index_view(nested, stated, {'entry': 'draft'}) is None


def test_a_class_at_the_end_of_a_path_is_a_value_with_its_ancestors(nested, stated):
    design = facet_of(index_view(nested, stated, {}), 'design')
    assert flat(design) == [('Machine', 2), ('Arm', 2), ('-', 4)]
    assert case_keys(index_view(nested, stated, {'design': 'Arm'})) == [key('omega'), key('beta')]
    omega = case_view(nested, stated, B + 'omega')
    assert [v['label'] for v in next(e for e in omega['facets'] if e['key'] == 'design')['values']] == ['arm']


def test_a_case_follows_the_case_that_lists_it(nested, stated, index, declared):
    view = index_view(nested, stated, {})
    assert view['nested'] is True
    assert places(view) == [
        (key('epsilon'), 0, None), (key('omega'), 0, None), (key('gamma'), 1, (key('omega'), True)),
        (key('alpha'), 1, (key('omega'), True)), (key('beta'), 1, (key('omega'), True)),
        (key('delta'), 1, (key('omega'), True))]
    assert [row['within'] and row['within']['section'] for row in view['rows']] == [
        None, None, 'Unit cases', 'Unit cases', 'Unit cases', 'Reviewed runs']
    assert view['rows'][2]['within']['case']['label'] == 'Omega task'
    # A collection without a section of the kind case keeps the order of the ranks
    plain = index_view(index, declared, {})
    assert plain['nested'] is False
    assert all((row['depth'], row['within']) == (0, None) for row in plain['rows'])


def test_a_row_without_the_row_of_the_case_that_lists_it(nested, stated, monkeypatch):
    view = index_view(nested, stated, {'category': key('grasp')})
    assert places(view) == [(key('alpha'), 0, (key('omega'), False)), (key('beta'), 0, (key('omega'), False))]
    monkeypatch.setattr(cc, 'PAGE_SIZE', 2)
    assert places(index_view(nested, stated, {}, page=1)) == [(key('epsilon'), 0, None), (key('omega'), 0, None)]
    assert places(index_view(nested, stated, {}, page=2)) == [
        (key('gamma'), 0, (key('omega'), False)), (key('alpha'), 0, (key('omega'), False))]


def test_a_case_below_a_case_below_a_case():
    built = nested_collection(bank=NESTED_BANK + '\n    b:alpha t:hasSubCase b:epsilon .\n')
    found = declarations(built, COLLECTION)
    assert places(index_view(built, found, {})) == [
        (key('omega'), 0, None), (key('gamma'), 1, (key('omega'), True)), (key('alpha'), 1, (key('omega'), True)),
        (key('epsilon'), 2, (key('alpha'), True)), (key('beta'), 1, (key('omega'), True)),
        (key('delta'), 1, (key('omega'), True))]
    # The depth counts the cases above a row up to the first case without a row
    assert places(index_view(built, found, {'entry': 'unit-case'})) == [
        (key('gamma'), 0, (key('omega'), False)), (key('alpha'), 0, (key('omega'), False)),
        (key('epsilon'), 1, (key('alpha'), True)), (key('beta'), 0, (key('omega'), False))]
    assert [above['key'] for above in case_view(built, found, B + 'epsilon')['within']] == [key('omega'), key('alpha')]


def test_two_cases_that_list_each_other():
    built = nested_collection(bank=NESTED_BANK + '''
    b:gamma t:hasSubCase b:epsilon .
    b:epsilon t:hasSubCase b:gamma .
''')
    found = declarations(built, COLLECTION)
    assert places(index_view(built, found, {})) == [
        (key('omega'), 0, None), (key('gamma'), 1, (key('omega'), True)), (key('epsilon'), 2, (key('gamma'), True)),
        (key('alpha'), 1, (key('omega'), True)), (key('beta'), 1, (key('omega'), True)),
        (key('delta'), 1, (key('omega'), True))]
    # Each of the two lists the other on its page
    assert groups(section_of(case_view(built, found, B + 'gamma'), 'units')) == [
        (key('approach'), 'Approach', [key('epsilon')])]
    assert groups(section_of(case_view(built, found, B + 'epsilon'), 'units')) == [
        (key('approach'), 'Approach', [key('gamma')])]


def test_a_case_that_two_cases_list_is_below_the_first_of_them():
    built = nested_collection(bank=NESTED_BANK + '\n    b:delta t:hasSubCase b:alpha .\n')
    found = declarations(built, COLLECTION)
    assert places(index_view(built, found, {})) == [
        (key('epsilon'), 0, None), (key('omega'), 0, None), (key('gamma'), 1, (key('omega'), True)),
        (key('beta'), 1, (key('omega'), True)), (key('delta'), 1, (key('omega'), True)),
        (key('alpha'), 2, (key('delta'), True))]
    assert [above['key'] for above in case_view(built, found, B + 'alpha')['within']] == [key('omega'), key('delta')]
    # The page of each of the two lists the case
    assert key('alpha') in [row for _, _, rows in groups(section_of(case_view(built, found, B + 'omega'), 'units'))
                            for row in rows]
    assert groups(section_of(case_view(built, found, B + 'delta'), 'units')) == [
        (key('grasp'), 'Grasp', [key('alpha')]), (key('withdrawal'), 'Withdrawal', [key('alpha')])]


def test_a_section_of_the_kind_case_lists_its_cases_under_their_values_of_the_first_facet(nested, stated):
    view = case_view(nested, stated, B + 'omega')
    units = section_of(view, 'units')
    assert (units['kind'], units['count'], units['cards']) == ('case', 3, [])
    assert groups(units) == [(key('approach'), 'Approach', [key('gamma')]),
                             (key('grasp'), 'Grasp', [key('alpha'), key('beta')]),
                             (key('withdrawal'), 'Withdrawal', [key('alpha')])]
    first = units['groups'][0]
    assert first['term']['label'] == 'Approach' and first['params'] == {'category': key('approach')}
    # The rows leave out the columns of the first facet and of the facet of the kind concept, and
    # a row names no case above it
    assert [column['key'] for column in units['columns']] == ['task', 'check', 'record']
    row = units['groups'][1]['rows'][0]
    assert [cell['facet'] for cell in row['cells']] == ['task', 'check', 'record']
    assert [v['label'] for v in row['cells'][0]['values']] == ['Task 10: lift the brick']
    assert (row['depth'], row['within'], row['summary']) == (0, None, 'The arm withdrew holding the brick.')
    # A path that leads to a record and to a case lists the case alone
    reviewed = section_of(view, 'reviewed')
    assert (reviewed['count'], groups(reviewed)) == (1, [('-', '', [key('delta')])])
    assert ('Unit cases', 3) in [(s['label'], s['count']) for s in view['summary']]


def test_the_cases_without_a_value_of_the_first_facet_come_last_in_a_section():
    built = nested_collection(bank=NESTED_BANK + '\n    b:omega t:hasSubCase b:delta .\n')
    found = declarations(built, COLLECTION)
    units = section_of(case_view(built, found, B + 'omega'), 'units')
    assert units['count'] == 4
    assert groups(units)[-1] == ('-', 'none stated', [key('delta')])
    assert units['groups'][-1]['term'] is None and units['groups'][-1]['params'] == {'category': '-'}
    # Of two sections that list a case the first names its place in the list of the cases
    delta = index_view(built, found, {})['rows'][-1]
    assert (delta['key'], delta['within']['section']) == (key('delta'), 'Unit cases')


def test_a_section_of_the_kind_case_without_a_case_is_left_out(nested, stated):
    assert section_keys(case_view(nested, stated, B + 'beta')) == [
        'tasks', 'motivating', 'records', 'executions', 'sources', 'assessments', 'observations']
    # The path of the reviewed runs leads from the case Delta review to that case alone
    assert 'reviewed' not in section_keys(case_view(nested, stated, B + 'delta'))
    assert section_keys(case_view(nested, stated, B + 'omega')) == [
        'tasks', 'motivating', 'units', 'records', 'executions', 'sources', 'assessments', 'observations', 'reviewed']


def test_a_part_without_a_section_on_the_page_is_left_out():
    extra = part('below', 'below', 4, 'Cases below') + section(
        'listed', 'listed', 1, 'Listed cases', 'below', [T + 'hasSubCase'], ' ; c:partValue "case"')
    built = nested_collection(NESTED + extra)
    found = declarations(built, COLLECTION)
    assert [p['key'] for p in case_view(built, found, B + 'beta')['parts']] == ['problem', 'solution', 'outcome']
    assert [p['key'] for p in case_view(built, found, B + 'omega')['parts']] == ['problem', 'solution', 'outcome',
                                                                                'below']


def test_a_case_at_the_end_of_a_path_of_a_section_has_a_row(nested, stated):
    beta = case_view(nested, stated, B + 'beta')
    sources = section_of(beta, 'sources')
    assert (sources['kind'], sources['count'], sources['cards']) == ('individual', 1, [])
    assert groups(sources) == [('', '', [key('alpha')])]
    assert [column['key'] for column in sources['columns']] == ['entry', 'category', 'task', 'check', 'record']
    assert ('Sources', 1) in [(s['label'], s['count']) for s in beta['summary']]
    # The section lists the relation, so the other statements leave it out
    assert beta['other'] == []
    omega = section_of(case_view(nested, stated, B + 'omega'), 'sources')
    assert labels(card['term'] for card in omega['cards']) == ['Recorded dataset'] and omega['groups'] == []


def test_a_case_page_names_the_cases_above_the_case(nested, stated, index, declared):
    beta = case_view(nested, stated, B + 'beta')
    assert [(above['key'], above['case']['label']) for above in beta['within']] == [(key('omega'), 'Omega task')]
    assert beta['trail']['label'] == 'Grasp'
    omega = case_view(nested, stated, B + 'omega')
    assert omega['within'] == [] and omega['trail'] is None
    entry = next(e for e in omega['facets'] if e['key'] == 'entry')
    assert [(v['key'], v['label'], v['params'], v['pairs']) for v in entry['values']] == [
        ('task-case', 'Task case', {'entry': 'task-case'}, [])]
    assert case_view(index, declared, B + 'beta')['within'] == []


def test_the_card_of_a_declared_value_of_a_listed_case_and_of_a_class_at_the_end_of_a_path(nested, stated):
    assert rows_of(term_cases(nested, stated, COLLECTION + '#unit')) == [
        ('facet', 'entry', 'Kind of entry', 3, ['Gamma approach', 'Alpha pickup', 'Beta closure'], [],
         {'entry': 'unit-case'})]
    assert term_cases(nested, stated, COLLECTION + '#draft') == []
    assert rows_of(term_cases(nested, stated, B + 'alpha')) == [
        ('section', 'units', 'Unit cases', 1, ['Omega task'], [], None),
        ('section', 'sources', 'Sources', 1, ['Beta closure'], [], None)]
    # The path of the reviewed runs also leads from the case to itself, which does not count
    assert rows_of(term_cases(nested, stated, B + 'delta')) == [
        ('section', 'reviewed', 'Reviewed runs', 1, ['Omega task'], ['Episode 7'], None)]
    assert rows_of(term_cases(nested, stated, T + 'Arm')) == [
        ('facet', 'design', 'Design', 2, [], [], {'design': 'Arm'})]
    assert term_cases(nested, stated, B + 'omega') == []
    # The record is an end of the path of the reviewed runs and no case, so that section has no row
    assert rows_of(term_cases(nested, stated, B + 'rec-d')) == [
        ('section', 'records', 'Run records', 2, ['Omega task', 'Delta review'], [], None)]


def test_the_card_has_one_row_for_a_section_or_a_facet_with_two_paths_to_the_term():
    # Gamma states the observation, and a case set of Alpha and Beta states it as well
    index = collection(bank=BANK + '\n    b:grasp-set t:context b:obs-g .\n')
    assert rows_of(term_cases(index, declarations(index, COLLECTION), B + 'obs-g')) == [
        ('section', 'motivating', 'Motivating observations', 3,
         ['Gamma approach', 'Alpha pickup', 'Beta closure'], ['Grasp cases'], None)]
    # Beta has the task of the case that it is derived from, beside its own task
    facets = FACETS.replace(f'c:facetPath "{T}hasTask" ;', f'c:facetPath "{T}hasTask", "{T}derivedFrom {T}hasTask" ;')
    assert facets != FACETS
    index = collection(CATEGORIES + FACET_SCHEME + facets + PARTS)
    assert rows_of(term_cases(index, declarations(index, COLLECTION), B + 'task-10')) == [
        ('facet', 'task', 'Task', 2, ['Alpha pickup', 'Beta closure'], ['Alpha pickup'], {'task': key('task-10')})]
