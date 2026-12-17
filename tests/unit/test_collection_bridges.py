"""Unit tests for a bridge of a collection: the RDF index that keeps it
outside the merged graph (web.class_hierarchy_display) and the views that
name its statements (web.collection_taxonomy), built without a database.

The collection of the tests has a reference document, the module ``core``, a
collection ontology that imports the module, and a bridge that no document
imports. The bridge places the arm under two classes of other ontologies and
a relation under a relation, and it records two relations as considered.
"""

import pytest
from rdflib import Graph, RDF, URIRef

from web.class_hierarchy_display import Hierarchy
from web.collection_taxonomy import (bridge_statements, bridge_view, landing_view, ontology_view, scheme_of,
                                     statement_anchor)

BASE = 'https://example.org/'
T, ROB, PARTS = BASE + 'terms#', 'http://robots.example/onto.owl#', 'http://robots.example/parts#'
PREFIXES = '''@prefix t: <https://example.org/terms#> .
@prefix c: <https://example.org/collection#> .
@prefix ref: <https://example.org/reference#> .
@prefix rob: <http://robots.example/onto.owl#> .
@prefix parts: <http://robots.example/parts#> .
@prefix bv: <https://ontserve.ontorealm.net/ontology/bridge-vocabulary#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
'''


def document(name, body, imports=(), header=''):
    listed = ''.join(f' ;\n    owl:imports <{BASE}{target}>' for target in imports)
    return name, BASE + name, f'{PREFIXES}<{BASE}{name}> a owl:Ontology{listed}{header} .\n{body}'


REFERENCE = document('reference', 'ref:Continuant a owl:Class ; rdfs:label "continuant" .')
CORE = document('core', '''
    t:Body a owl:Class ; rdfs:label "body" ; rdfs:subClassOf ref:Continuant .
    t:Arm a owl:Class ; rdfs:label "arm" ; rdfs:subClassOf t:Body .
    t:Joint a owl:Class ; rdfs:label "joint" ; rdfs:subClassOf t:Body .
    t:hasPart a owl:ObjectProperty ; rdfs:label "has part" ; rdfs:domain t:Body ; rdfs:range t:Body .
''', imports=('reference',), header=' ;\n    rdfs:label "Core module"@en ; owl:versionInfo "1.0.0"')
SCHEME = '''
    c:scheme a skos:ConceptScheme ; rdfs:label "Term categories"@en .
    c:physical a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Physical formulation"@en ;
        c:categoryOrder 1 ; c:anchorClass ref:Continuant .
    c:material a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "M" ;
        rdfs:label "Material entities"@en ; c:categoryOrder 1 ; c:anchorClass t:Body .
'''
BRIDGE = document('bridge-robots', '''
    t:Arm a owl:Class . t:Joint a owl:Class . t:hasPart a owl:ObjectProperty .
    rob:Manipulator a owl:Class . rob:Joint a owl:Class . rob:Robot a owl:Class . parts:Device a owl:Class .
    rob:hasComponent a owl:ObjectProperty .

    t:Arm rdfs:subClassOf rob:Manipulator , parts:Device .
    [] a owl:Axiom ; owl:annotatedSource t:Arm ; owl:annotatedProperty rdfs:subClassOf ;
        owl:annotatedTarget rob:Manipulator ; rdfs:comment "An arm moves things, as a manipulator does." ;
        dct:source <http://robots.example/onto.owl> , <https://doi.org/10.1000/arm> , <https://example.org/core> ,
            <https://example.org/bridge-upper> , <http://elsewhere.example/report> .
    t:hasPart rdfs:subPropertyOf rob:hasComponent .
    t:Arm bv:consideredTarget rob:Robot .
    [] a owl:Axiom ; owl:annotatedSource t:Arm ; owl:annotatedProperty bv:consideredTarget ;
        owl:annotatedTarget rob:Robot ; rdfs:comment "A robot is an agent, and an arm alone is none." .
    t:Joint bv:consideredTarget rob:Joint .
''', header=''' ;
    rdfs:label "Bridge to the robot ontologies"@en ;
    rdfs:comment "Relations of the bodies to robot terms. A second sentence."@en ; owl:versionInfo "0.1.0" ;
    bv:bridgesSource <https://example.org/collection> ;
    bv:bridgesTarget <http://robots.example/onto.owl> , <http://robots.example/parts>''')


def build(bridge=BRIDGE, imports=('core',), references=('reference',)):
    """The index of the collection, whose collection ontology imports ``imports``."""
    collection = document('collection', SCHEME, imports=imports, header=''' ;
    rdfs:label "Example systems"@en ; owl:versionInfo "0.3.0" ; dct:subject c:scheme''')
    documents = [REFERENCE, CORE, collection] + ([bridge] if bridge else [])
    # A bridge has no entity row (web.entity_extraction)
    rows = [(name, str(node), None) for name, _, text in documents if name != 'bridge-robots'
            for node in set(Graph().parse(data=text, format='turtle').subjects(RDF.type)) if isinstance(node, URIRef)]
    return Hierarchy(documents, rows, reference_names=references)


@pytest.fixture(scope='module')
def index():
    return build()


def hosted_term(iri):
    """The rows that the site of the tests has for terms of the robot ontology."""
    return {ROB + 'Manipulator': ('Manipulator', 'robots'), ROB + 'Robot': (None, 'robots'),
            PARTS + 'Device': ('Device', 'robot-parts')}.get(iri)


def hosted_document(iri):
    return {'http://robots.example/onto.owl': ('robots', 'Robot ontology')}.get(iri)


# --- The index ---

def test_a_bridge_stays_outside_the_merged_graph(index):
    assert list(index.bridges) == ['bridge-robots']
    assert 'bridge-robots' not in index.docs and 'bridge-robots' not in index.headers
    arm = URIRef(T + 'Arm')
    assert index.parents[arm] == {URIRef(T + 'Body')}
    view = index.entity(arm, 1)
    assert [term['label'] for term in view['superclasses']] == ['body']
    assert len(index.class_paths(arm)) == 1
    assert (arm, None, URIRef(ROB + 'Manipulator')) not in index.g
    # The module remains the owner of a class that the bridge declares
    assert index.term(arm)['owner'] == 'core'
    assert index.bridges['bridge-robots'].label == 'Bridge to the robot ontologies'


def test_a_bridge_that_a_document_imports_is_a_document_of_the_index():
    merged = build(imports=('core', 'bridge-robots'))
    assert merged.bridges == {}
    assert 'bridge-robots' in merged.docs
    assert URIRef(ROB + 'Manipulator') in merged.parents[URIRef(T + 'Arm')]


def test_a_bridge_among_the_reference_documents_is_not_read():
    kept = build(references=('reference', 'bridge-robots'))
    assert kept.bridges == {} and 'bridge-robots' not in kept.docs
    assert kept.parents[URIRef(T + 'Arm')] == {URIRef(T + 'Body')}


def test_a_collection_without_a_bridge():
    plain = build(bridge=None)
    assert plain.bridges == {}
    assert bridge_statements(plain, T + 'Arm') == []
    assert landing_view(plain, scheme_of(plain, BASE + 'collection'))['bridges'] == []


# --- What the bridges state of one term ---

def test_the_statements_of_a_class_without_a_lookup(index):
    stated, considered = bridge_statements(index, T + 'Arm')
    assert stated['relation'] == 'subclass of' and stated['stated']
    assert stated['bridge'] == {'name': 'bridge-robots', 'label': 'Bridge to the robot ontologies',
                                'version': '0.1.0', 'draft': False, 'reference': False}
    # A term that the index does not hold has the name that the bridge gives it and its IRI
    assert [(t['label'], t['ontology'], t['external']) for t in stated['targets']] == [
        ('rob:Manipulator', None, ROB + 'Manipulator'), ('parts:Device', None, PARTS + 'Device')]
    assert [t['anchor'] for t in stated['targets']] == ['statement-Arm-rob-Manipulator', 'statement-Arm-parts-Device']
    assert considered['relation'] == 'considered' and not considered['stated']
    assert [t['label'] for t in considered['targets']] == ['rob:Robot']


def test_the_statements_of_a_class_with_the_pages_of_the_targets(index):
    stated, considered = bridge_statements(index, T + 'Arm', hosted_term)
    assert [(t['label'], t['ontology'], t['fragment'], t['external']) for t in stated['targets']] == [
        ('Manipulator', 'robots', 'Manipulator', None), ('Device', 'robot-parts', 'Device', None)]
    # A row without a label keeps the name that the bridge gives the term
    assert [(t['label'], t['ontology']) for t in considered['targets']] == [('rob:Robot', 'robots')]


def test_the_statements_of_a_relation_and_of_a_term_without_one(index):
    rows = bridge_statements(index, T + 'hasPart', hosted_term)
    assert [(row['relation'], [t['label'] for t in row['targets']]) for row in rows] == [
        ('subproperty of', ['rob:hasComponent'])]
    only = bridge_statements(index, T + 'Joint')
    assert [(row['relation'], row['stated']) for row in only] == [('considered', False)]
    assert bridge_statements(index, T + 'Body') == []


def test_the_anchor_of_a_statement(index):
    bridge = index.bridges['bridge-robots']
    anchors = [statement_anchor(statement) for statement in bridge.statements]
    assert len(set(anchors)) == len(anchors) == 5
    assert 'statement-hasPart-rob-hasComponent' in anchors
    assert all(anchor.replace('-', '').isalnum() for anchor in anchors)


# --- The page of a bridge ---

def test_the_header_of_the_page_of_a_bridge(index):
    view = bridge_view(index, 'bridge-robots', hosted_term, hosted_document)
    assert (view['name'], view['label'], view['version'], view['draft']) == (
        'bridge-robots', 'Bridge to the robot ontologies', '0.1.0', False)
    assert view['iri'] == BASE + 'bridge-robots'
    assert view['summary'] == 'Relations of the bodies to robot terms.'
    assert view['comment'].endswith('A second sentence.')
    # The source is a document of the index
    assert view['sources'] == [{'name': 'collection', 'label': 'Example systems', 'iri': BASE + 'collection',
                                'absent': False}]
    # One target is an ontology with this IRI, and the other is the ontology that hosts the terms of its IRI
    assert [(doc['name'], doc['label'], doc['iri']) for doc in view['targets']] == [
        ('robot-parts', 'robot-parts', 'http://robots.example/parts'),
        ('robots', 'Robot ontology', 'http://robots.example/onto.owl')]


def test_the_relations_of_the_page_of_a_bridge(index):
    view = bridge_view(index, 'bridge-robots', hosted_term, hosted_document)
    assert [(row['subject']['label'], row['relation'], row['target']['label']) for row in view['stated']] == [
        ('arm', 'subclass of', 'Device'), ('arm', 'subclass of', 'Manipulator'),
        ('has part', 'subproperty of', 'rob:hasComponent')]
    assert [(row['subject']['label'], row['relation'], row['target']['label']) for row in view['considered']] == [
        ('arm', 'considered', 'rob:Robot'), ('joint', 'considered', 'rob:Joint')]
    manipulator = view['stated'][1]
    assert manipulator['anchor'] == 'statement-Arm-rob-Manipulator'
    assert (manipulator['subject']['ontology'], manipulator['subject']['fragment']) == ('core', 'Arm')
    assert manipulator['rationale'] == 'An arm moves things, as a manipulator does.'
    # The ontologies with a page come first. An IRI beside the one of the bridge that no
    # ontology has is named without a link, and a DOI is written as such.
    assert [(doc['name'], doc['label'], doc['absent']) for doc in manipulator['sources']] == [
        ('core', 'Core module', False), ('robots', 'Robot ontology', False),
        (None, 'bridge-upper', True), (None, 'doi:10.1000/arm', False),
        (None, 'http://elsewhere.example/report', False)]
    assert view['stated'][0]['sources'] == [] and view['stated'][0]['rationale'] == ''
    assert view['considered'][0]['rationale'] == 'A robot is an agent, and an arm alone is none.'


def test_the_page_of_a_bridge_without_a_lookup(index):
    view = bridge_view(index, 'bridge-robots')
    assert [(doc['name'], doc['label']) for doc in view['targets']] == [
        (None, 'http://robots.example/onto.owl'), (None, 'http://robots.example/parts')]
    assert [row['target']['label'] for row in view['stated']] == ['parts:Device', 'rob:Manipulator', 'rob:hasComponent']
    assert all(row['target']['ontology'] is None for row in view['stated'] + view['considered'])


def test_a_module_has_no_page_of_a_bridge_and_a_bridge_none_of_a_module(index):
    scheme = scheme_of(index, BASE + 'collection')
    assert bridge_view(index, 'core') is None and bridge_view(index, 'nowhere') is None
    assert ontology_view(index, scheme, 'bridge-robots') is None


# --- The page of the collection ---

def test_the_page_of_the_collection_lists_the_bridge_with_its_counts(index):
    view = landing_view(index, scheme_of(index, BASE + 'collection'))
    assert view['bridges'] == [{'name': 'bridge-robots', 'label': 'Bridge to the robot ontologies',
                                'version': '0.1.0', 'draft': False, 'reference': False,
                                'summary': 'Relations of the bodies to robot terms.', 'stated': 3, 'considered': 2}]
    # The bridge is no module and no ontology outside the imports
    assert [module['name'] for module in view['modules']] == ['core']
    assert view['others'] == []
    assert view['classes'] == 3
