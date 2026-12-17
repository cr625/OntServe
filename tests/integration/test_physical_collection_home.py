"""The collection has one HTML home and two independently importable RDF documents."""
from pathlib import Path

import pytest

from services import collections
from web.app import create_app
from web.class_hierarchy_display import _current_family
from web.models import Ontology, OntologyVersion, db

pytestmark = pytest.mark.physical_files

BASE = 'https://ontserve.ontorealm.net/ontology/'
FAMILY = Path(__file__).resolve().parents[2] / 'ontologies/external/physical-systems'
HOME = '/collections/physical-systems'
HTML = {'Accept': 'text/html'}


@pytest.fixture
def physical_client(monkeypatch):
    monkeypatch.setenv('ONTSERVE_DB_URL', 'sqlite:///:memory:')
    config = collections.with_public(collections.get_config(), ['physical-systems'])
    monkeypatch.setattr(collections, 'get_config', lambda: config)
    app = create_app('testing')
    documents = {name: (FAMILY / (name + '.ttl')).read_text()
                 for name in ('physical-systems', 'physical-schema')}
    for name, body in [('physical-core', '''
        :Arm a owl:Class ; rdfs:label "Arm" ; rdfs:subClassOf <http://purl.obolibrary.org/obo/BFO_0000001> .
    '''), ('physical-part-library', '''
        :ProjectArm a owl:Class ; rdfs:label "ProjectArm" ; rdfs:subClassOf :Arm .
        :prototype a owl:NamedIndividual, :ProjectArm .
    ''')]:
        documents[name] = f'''@prefix owl: <http://www.w3.org/2002/07/owl#> .
            @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
            @prefix : <urn:example:physical#> .
            <{BASE}{name}> a owl:Ontology . {body}'''
    with app.app_context():
        for name, content in documents.items():
            row = Ontology(name=name, base_uri=BASE + name, meta_data={'collection': 'physical-systems'})
            row.versions.append(OntologyVersion(version_number=1, content=content, is_current=True))
            db.session.add(row)
        db.session.commit()
    _current_family.cache_clear()
    yield app.test_client()
    _current_family.cache_clear()


def test_withdrawn_class_page(physical_client):
    for path in ('/entity/guard-cases/ProposalRunRecord', '/entity/physical-mechanics/PrismaticJoint',
                 '/entity/physical-core/PredictedValueExpression', '/entity/physical-mechanics/PredictedValueExpression',
                 '/entity/physical-manipulation/WorkCell', '/entity/physical-core/WorkCell',
                 '/entity/physical-hardware/RobotArmCalibrationRecord', '/entity/physical-hardware/PositionSensorOffset'):
        response = physical_client.get(path, headers=HTML)
        assert response.status_code == 410
        assert 'Location' not in response.headers


def test_unified_classes_module_filters_and_distinct_imports(physical_client):
    def page(path):
        response = physical_client.get(path, headers=HTML)
        assert response.status_code == 200
        return response.get_data(as_text=True)

    for html in (page(HOME), page(HOME + '?scope=full')):
        assert '<h1 class="mb-1">Physical Systems</h1>' in html
        assert 'id="bfo-graph"' in html
        for name in ('physical-schema', 'physical-systems'):
            assert f'href="/ontology/{name}/content"' in html
        assert 'aria-label="Class modules"' in html and 'Collection scope' not in html
        assert 'ProjectArm' in html and 'prototype' not in html
        assert 'href="/collections/physical-systems/cases">Browse Cases' in html
    for topic in ('physical-core', 'physical-part-library'):
        tree = page(HOME + '?topic=' + topic + '&layout=tree')
        assert 'data-class="ProjectArm"' in tree and 'Physical Systems class' in tree
        assert 'bfo-instances' not in tree
    assert physical_client.get(HOME + '?topic=unknown').status_code == 404

    for name, query, target in [
        ('physical-schema', '', HOME),
        ('physical-schema', '?topic=physical-core&layout=tree', HOME + '?layout=tree&topic=physical-core'),
        ('physical-systems', '?layout=tree', HOME + '?layout=tree'),
    ]:
        iri = '/ontology/' + name
        alias = physical_client.get(iri + query, headers=HTML)
        assert alias.status_code == 302 and alias.location == target
        assert 'Accept' in alias.vary
        if query:
            assert 'class="bfo-tree"' in page(target)
        source = physical_client.get(iri, headers={'Accept': 'text/turtle'})
        assert source.status_code == 200 and source.mimetype == 'text/turtle'
        assert (FAMILY / (name + '.ttl')).read_bytes() == source.data == physical_client.get(iri + '/content').data


def test_evidence_downloads_are_scoped_and_do_not_repeat_source_links(physical_client):
    from rdflib import Graph
    from web.entity_extraction import replace_entities_from_graph

    archive = 'https://huggingface.co/spaces/systemada/physical-ai/resolve/shelf-cases-v0.1.0/cases/approach/'
    git_file = 'https://raw.githubusercontent.com/org/repo/0123456789abcdef/model.xml'
    edition = 'https://example.org/doc/sheet.pdf'
    content = f'''@prefix owl: <http://www.w3.org/2002/07/owl#> .
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
        @prefix dct: <http://purl.org/dc/terms/> .
        @prefix phys: <{BASE}physical-systems#> .
        @prefix : <{BASE}shelf-cases#> .
        <{BASE}shelf-cases> a owl:Ontology .
        phys:EvidenceFile a owl:Class . :Scene a owl:Class ; rdfs:subClassOf phys:EvidenceFile .
        :Setup a owl:Class .
        :scene a owl:NamedIndividual, :Scene ; dct:source <{archive}scene.xml>, <{archive}trace.json> ;
            phys:sha256 "scene-digest" ; rdfs:seeAlso <https://example.org/paper> .
        :setup a owl:NamedIndividual, :Setup ; dct:source <{archive}scene.xml> .
        :path-only a owl:NamedIndividual, phys:EvidenceFile ; phys:sourcePath "results/trace.json" .
        :sheet a owl:NamedIndividual, phys:EvidenceFile ; rdfs:label "Specification, Edition A/0" ; dct:source <{edition}> .
        <{git_file}> a owl:NamedIndividual, phys:EvidenceFile .'''
    with physical_client.application.app_context():
        ontology = Ontology(name='shelf-cases', base_uri=BASE+'shelf-cases', meta_data={'collection':'physical-systems'})
        ontology.versions.append(OntologyVersion(version_number=1, content=content, is_current=True))
        db.session.add(ontology)
        db.session.flush()
        replace_entities_from_graph(ontology, Graph().parse(data=content, format='turtle'))
        db.session.commit()
    _current_family.cache_clear()

    def page(term):
        response = physical_client.get('/entity/shelf-cases/'+term, headers=HTML)
        assert response.status_code == 200
        return response.get_data(as_text=True)

    scene = page('scene')
    for filename, label in [('scene.xml', 'Download Scene XML'), ('trace.json', 'Download Trace JSON')]:
        href = archive + filename
        assert scene.count(f'href="{href}') == 1
        assert f'href="{href}?download=true" download="{filename}" data-save-text>{label}</a>' in scene
    assert scene.count('Archived on Hugging Face · shelf-cases-v0.1.0') == 2
    assert 'scene-digest' in scene and 'href="https://example.org/paper"' in scene
    sheet = page('sheet')
    assert f'href="{edition}" download=' in sheet and 'Hosted by example.org · Edition A/0' in sheet
    model = page('model.xml')
    assert f'href="{git_file}" download=' in model and 'Archived on GitHub · 0123456789abcdef' in model
    local = page('path-only')
    assert 'class="mt-3 evidence-download"' not in local and 'results/trace.json' in local
    setup = page('setup')
    assert 'class="mt-3 evidence-download"' not in setup and f'href="{archive}scene.xml"' in setup
