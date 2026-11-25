"""Unit tests for services.bridge_documents: the statements of a bridge, read
from a small Turtle document without a database, and the rule of the entity
extraction that a bridge gets no row (web.entity_extraction.build_entity_rows).

The bridge of the tests relates terms of a collection to terms of a robot
ontology and of a parts ontology. It states two superclasses of the arm with
their rationales, a superproperty and an equivalent class without a
rationale, and it records two relations as considered.
"""

from rdflib import Graph, URIRef

from services import bridge_documents as bridges
from services.bridge_documents import CONSIDERED
from web.entity_extraction import build_entity_rows

T, ROB, PARTS = 'https://example.org/terms#', 'http://robots.example/onto.owl#', 'http://robots.example/parts#'
PREFIXES = '''@prefix t: <https://example.org/terms#> .
@prefix rob: <http://robots.example/onto.owl#> .
@prefix parts: <http://robots.example/parts#> .
@prefix bv: <https://ontserve.ontorealm.net/ontology/bridge-vocabulary#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix dct: <http://purl.org/dc/terms/> .
'''
HEADER = '''<https://example.org/bridge-robots> a owl:Ontology ;
    rdfs:label "Brücke zur Roboterontologie"@de , "Bridge to the robot ontology"@en ;
    rdfs:comment """Relations of the bodies
        to robot terms. A second sentence."""@en ;
    owl:versionInfo "0.1.0" ;
    bv:bridgesSource <https://example.org/collection> ;
    bv:bridgesTarget <http://robots.example/parts> , <http://robots.example/onto.owl> .
'''
BODY = '''
t:Arm a owl:Class . t:Joint a owl:Class . t:Hand a owl:Class .
rob:Manipulator a owl:Class . rob:Joint a owl:Class . rob:Hand a owl:Class . parts:Device a owl:Class .
t:hasPart a owl:ObjectProperty . rob:hasComponent a owl:ObjectProperty .

t:Arm rdfs:subClassOf rob:Manipulator , parts:Device , t:Arm , [ a owl:Restriction ; owl:onProperty t:hasPart ;
    owl:someValuesFrom t:Joint ] .
[] a owl:Axiom ; owl:annotatedSource t:Arm ; owl:annotatedProperty rdfs:subClassOf ;
    owl:annotatedTarget rob:Manipulator ;
    rdfs:comment """An arm moves things,
        as a manipulator does."""@en ;
    dct:source <http://robots.example/onto.owl> , <https://doi.org/10.1000/arm> , "a text and no IRI" .
[] a owl:Axiom ; owl:annotatedSource t:Arm ; owl:annotatedProperty rdfs:subClassOf ;
    owl:annotatedTarget parts:Device ; rdfs:comment "An arm is a device." .
t:hasPart rdfs:subPropertyOf rob:hasComponent .
t:Hand owl:equivalentClass rob:Hand .

t:Joint bv:consideredTarget rob:Joint .
[] a owl:Axiom ; owl:annotatedSource t:Joint ; owl:annotatedProperty bv:consideredTarget ;
    owl:annotatedTarget rob:Joint ; rdfs:comment "The robot joint is a constraint, and the joint here is a body." ;
    dct:source <http://robots.example/onto.owl> .
t:Arm bv:consideredTarget rob:Joint .
'''


def graph(header=HEADER, body=BODY):
    return Graph().parse(data=PREFIXES + header + body, format='turtle')


def _triples(bridge):
    return [(str(s.subject)[len(T):], s.relation, s.name) for s in bridge.statements]


def test_a_document_that_names_no_source_is_no_bridge():
    plain = graph(header='<https://example.org/module> a owl:Ontology ; rdfs:label "A module"@en .\n')
    assert bridges.header_of(plain) is None
    assert not bridges.is_bridge(plain)
    assert bridges.read(plain) is None
    # The target alone makes no bridge either
    targeted = graph(header='<https://example.org/module> a owl:Ontology ;\n'
                            '    bv:bridgesTarget <http://robots.example/onto.owl> .\n')
    assert bridges.read(targeted) is None


def test_the_header_of_a_bridge():
    bridge = bridges.read(graph())
    assert bridges.is_bridge(graph())
    assert bridge.iri == 'https://example.org/bridge-robots'
    # The English label comes first, and white space is collapsed
    assert bridge.label == 'Bridge to the robot ontology'
    assert bridge.comment == 'Relations of the bodies to robot terms. A second sentence.'
    assert bridge.version == '0.1.0'
    assert bridge.sources == ('https://example.org/collection',)
    assert bridge.targets == ('http://robots.example/onto.owl', 'http://robots.example/parts')


def test_the_statements_follow_their_subjects_and_the_stated_ones_come_first():
    bridge = bridges.read(graph())
    assert _triples(bridge) == [
        ('Arm', 'subclass of', 'rob:Manipulator'),
        ('Arm', 'subclass of', 'parts:Device'),
        ('Arm', CONSIDERED, 'rob:Joint'),
        ('Hand', 'equivalent to', 'rob:Hand'),
        ('Joint', CONSIDERED, 'rob:Joint'),
        ('hasPart', 'subproperty of', 'rob:hasComponent'),
    ]
    assert [s.stated for s in bridge.statements] == [True, True, False, True, False, True]
    assert len(bridge.stated) == 4 and len(bridge.considered) == 2


def test_a_class_expression_and_the_class_itself_are_no_targets():
    bridge = bridges.read(graph())
    targets = {str(s.target) for s in bridge.of(URIRef(T + 'Arm'))}
    assert targets == {ROB + 'Manipulator', PARTS + 'Device', ROB + 'Joint'}


def test_the_rationale_and_the_sources_come_from_the_axiom_annotation():
    bridge = bridges.read(graph())
    by_target = {(str(s.subject), s.relation, str(s.target)): s for s in bridge.statements}
    manipulator = by_target[(T + 'Arm', 'subclass of', ROB + 'Manipulator')]
    assert manipulator.rationale == 'An arm moves things, as a manipulator does.'
    # A source is an IRI, and a literal value is left out
    assert manipulator.sources == ('http://robots.example/onto.owl', 'https://doi.org/10.1000/arm')
    device = by_target[(T + 'Arm', 'subclass of', PARTS + 'Device')]
    assert device.rationale == 'An arm is a device.' and device.sources == ()
    considered = by_target[(T + 'Joint', CONSIDERED, ROB + 'Joint')]
    assert considered.rationale.startswith('The robot joint is a constraint')
    assert considered.sources == ('http://robots.example/onto.owl',)
    # The annotation of one statement is not the annotation of another with the same target
    assert by_target[(T + 'Arm', CONSIDERED, ROB + 'Joint')].rationale == ''
    assert by_target[(T + 'hasPart', 'subproperty of', ROB + 'hasComponent')].rationale == ''


def test_a_target_without_a_prefix_has_its_local_name():
    unbound = PREFIXES + HEADER + 't:Arm rdfs:subClassOf <http://elsewhere.example/kinds/Limb> .\n'
    bridge = bridges.read(Graph().parse(data=unbound, format='turtle'))
    assert [s.name for s in bridge.statements] == ['Limb']


def test_the_statements_of_one_term():
    bridge = bridges.read(graph())
    assert [s.name for s in bridge.of(URIRef(T + 'Joint'))] == ['rob:Joint']
    assert bridge.of(URIRef(T + 'Body')) == ()


def test_the_extraction_stores_no_row_for_a_bridge():
    rows, counts = build_entity_rows(7, graph())
    assert rows == [] and counts == {'class': 0, 'property': 0, 'individual': 0}
    # The same declarations in a document that names no source are rows as before
    plain = graph(header='<https://example.org/module> a owl:Ontology .\n')
    rows, counts = build_entity_rows(7, plain)
    assert counts['class'] == 7 and counts['property'] == 2
    assert {row.ontology_id for row in rows} == {7}
