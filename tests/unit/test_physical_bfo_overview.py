"""The collection overview classifies vocabulary terms independently of their publishing modules."""
from pathlib import Path

import pytest
from rdflib import OWL, RDF, RDFS, Graph, URIRef

from services.term_redirects import PageStatus, target
from web.class_hierarchy_display import Hierarchy
from web.physical_validation import class_validation
from web.physical_collection import BFO, PHYS, bfo_overview, class_source_relationships, module_sections

pytestmark = pytest.mark.physical_files

EXTERNAL = Path(__file__).resolve().parents[2] / 'ontologies' / 'external'


def test_mechanics_maps_adaptations_and_related_matches_to_their_own_terms():
    name = 'physical-mechanics'
    content = (EXTERNAL / 'physical-systems' / (name + '.ttl')).read_text()
    index = Hierarchy([(name, 'https://ontserve.ontorealm.net/ontology/' + name, content)], [])

    def lookup(iri):
        if iri.startswith('http://knowrob.org/kb/urdf.owl#'):
            return iri.split('#')[1], 'knowrob-urdf'
        return None

    groups = class_source_relationships(index, PHYS.RevoluteJoint, lookup)
    by_label = {g['label']: {t['source_name']: t for t in g['targets']} for g in groups}
    assert set(by_label['Adapted from']) == {'urdf:HingeJoint', 'soma:HingeJoint'}
    assert set(by_label['Related match']) == {'urdf:RevoluteJoint', 'soma:RevoluteJoint'}
    assert by_label['Adapted from']['urdf:HingeJoint']['ontology'] == 'knowrob-urdf'
    assert by_label['Related match']['soma:RevoluteJoint']['external'].endswith('SOMA.owl#RevoluteJoint')
    assert [g['label'] for g in class_source_relationships(index, PHYS.Actuator, lookup)] == ['Related match']


def test_overview_follows_hosted_subclasses_and_opens_both_hardware_paths():
    family = EXTERNAL / 'physical-systems'
    header_graph = Graph().parse(family / 'physical-systems.ttl')
    root_iri = next(header_graph.subjects(RDF.type, OWL.Ontology))
    names = sorted(iri.split('/')[-1] for iri in header_graph.objects(root_iri, OWL.imports)
                   if (family / (iri.split('/')[-1] + '.ttl')).exists())
    projects = ['physical-systems', *names]
    references = ['bfo-2020', 'iof-core-202603']
    documents = []
    rows = []
    for name in projects + references:
        directory = 'foundation' if name in references else 'physical-systems'
        content = (EXTERNAL / directory / (name + '.ttl')).read_text()
        graph = Graph().parse(data=content, format='turtle')
        header = next(graph.subjects(RDF.type, OWL.Ontology))
        rows.extend((name, str(term), str(graph.value(term, RDFS.label) or ''))
                    for term in set(graph.subjects(RDF.type)) if isinstance(term, URIRef))
        documents.append((name, str(header), content))
    index = Hierarchy(documents, rows, reference_names=references)
    modules = [{'name': name} for name in names]
    root = bfo_overview(index, modules, module_sections(modules))
    schema_names = index.doc_imports['physical-schema']
    vocabulary = [{'name': name} for name in schema_names]
    sections = module_sections(vocabulary)
    schema = bfo_overview(index, vocabulary, sections)
    assert schema['coverage']['classes'] == 87 and schema['coverage']['individuals'] == 0
    assert root['coverage']['classes'] == 107
    moves = {
        ('joint-range', 'physical-mechanics'): (
            'CommandProfile', 'JointPositionRange', 'JointCommandRange', 'ObservedCommandRange'),
        ('guard-cases', 'physical-policy'): ('Prompt',),
        ('guard-cases', 'physical-case-schema'): ('ProposalRunRecord',),
        ('physical-so101', 'physical-hardware'): ('RobotArmIdentificationRecord',),
        ('imperio-case-reviews', 'physical-manipulation'): ('VisualCarriageObservation', 'VisualReleaseObservation'),
    }
    for removed in ('PrismaticJoint', 'PredictedValueExpression', 'WorkCell',
                    'RobotArmCalibrationRecord', 'PositionSensorOffset'):
        assert all(PHYS[removed] not in index.defined(name)[0] for name in names)
    assert 'physical-case-schema' not in index.doc_imports['physical-mechanics']
    for (old, new), terms in moves.items():
        for term in terms:
            assert {name for name in names if PHYS[term] in index.defined(name)[0]} == {new}
            assert target(old, term) is PageStatus.GONE
            assert target(new, term) is None

    def class_names(branch):
        yield branch['term']['fragment']
        for child in branch['children'] + branch['more']:
            yield from class_names(child)

    mechanics = set(class_names(bfo_overview(index, vocabulary, sections, topic='physical-mechanics')))
    hardware = set(class_names(bfo_overview(index, vocabulary, sections, topic='physical-hardware')))
    assert 'Servo' in mechanics & hardware
    assert 'PartSpecification' in hardware - mechanics
    assert 'SO101Arm' not in set(class_names(schema))
    assert root['term']['iri'] == str(BFO['0000001'])
    visible_paths = {}
    displayed = set()
    declarations = {}

    def check(node, path, visible):
        iri = URIRef(node['term']['iri'])
        displayed.add(iri)
        declarations[node['term']['fragment']] = {source['name']: source for source in node['sources']}
        step = (node['term']['fragment'], node['source'])
        path = [*path, step]
        if visible:
            visible_paths[step[0]] = path
        for key in ('children', 'more'):
            for child in node[key]:
                assert iri in index.parents[URIRef(child['term']['iri'])]
                check(child, path, visible and node['open'] and key == 'children')

    check(root, [], True)
    project_classes = set().union(*(index.defined(n)[0] for n in names))
    assert project_classes <= displayed
    common = [('BFO_0000001', 'BFO'), ('BFO_0000002', 'BFO')]
    assert visible_paths['Servo'] == common + [
        ('BFO_0000004', 'BFO'), ('BFO_0000040', 'BFO'), ('MaterialComponent', 'IOF'),
        ('Actuator', 'Mechanics'), ('Servo', 'Hardware')]
    assert visible_paths['PartSpecification'] == common + [
        ('BFO_0000031', 'BFO'), ('InformationContentEntity', 'IOF'),
        ('DesignSpecification', 'IOF'), ('PartSpecification', 'Hardware')]
    assert 'Case' not in visible_paths

    assert 'Manufacturer' in declarations and 'ComputingProcess' in declarations
    assert declarations['PartSpecification']['physical-part-library']['total'] == 45
    assert declarations['VisionLanguageActionModel']['physical-policy-library']['total'] == 4
    case_sets = declarations['CaseSet']['physical-case-library']
    assert 'Physical Systems Cases' in {term['label'] for term in case_sets['shown']}
    coverage = root['coverage']
    assert coverage['unplaced_sources'] == coverage['unplaced_classes'] == []
    assert coverage['unplaced_count'] == 0
    assert coverage['placed_shape_count'] == 9
    assert coverage['validation_count'] == 25
    unique = set().union(*(index.doc_members[name] for name in names))
    assert coverage['individuals'] + coverage['validation_count'] == len(unique)
    validated = {term['fragment'] for term in coverage['validation_classes']}
    assert len(validated) == 11 and {
        'Grasp', 'GripperClosure', 'PickAndPlaceEpisode', 'CommandedJointPosition',
        'VisualCarriageObservation', 'VisualReleaseObservation'} <= validated
    grasp = class_validation(index, PHYS.Grasp)['targets']
    assert [(row['term']['fragment'], row['inherited'] and row['inherited']['fragment']) for row in grasp] == [
        ('HoldingEvidenceShape', None), ('ApproachBeforeClosure', 'GripperClosure')]
    assert class_validation(index, PHYS.PickAndPlaceEpisode)['targets'][0]['file']
    assert class_validation(index, PHYS.Servo) is None
    profiles = class_validation(index, PHYS.CommandedJointPosition)['profiles']
    assert len(profiles) == 1
    joints = profiles[0]['joints']
    assert {joint['label'] for joint in joints} == {
        'Elbow flex', 'Jaw', 'Shoulder lift', 'Shoulder pan', 'Wrist flex', 'Wrist roll'}
    assert next(joint for joint in joints if joint['label'] == 'Jaw')['channels'] == ['gripper']
    fields = [field['shape']['iri'] for joint in joints for field in joint['checks'][0]['fields']]
    assert len(fields) == 24 and len(set(fields)) == 19

    # An unplaced domain individual remains visible alongside the shape count.
    orphan = URIRef('urn:test:unplaced')
    index.doc_members['joint-range'].add(orphan)
    index.types[orphan].add(URIRef('urn:test:unplaced-type'))
    index.derived.clear()
    changed = bfo_overview(index, modules, module_sections(modules))['coverage']
    assert changed['validation_count'] == 25 and changed['unplaced_count'] == 1
    assert changed['unplaced_sources'][0]['name'] == 'joint-range'
