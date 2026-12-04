"""The collection has one HTML home and two independently importable RDF documents."""
from pathlib import Path

import pytest

from services import collections
from web.app import create_app
from web.class_hierarchy_display import _current_family
from web.models import Ontology, OntologyVersion, db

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


def test_browsing_scopes_and_imports(physical_client):
    def page(path):
        response = physical_client.get(path, headers=HTML)
        assert response.status_code == 200
        return response.get_data(as_text=True)

    schema = page(HOME)
    full = page(HOME + '?scope=full')
    for html in (schema, full):
        assert '<h1 class="mb-1">Physical Systems</h1>' in html
        assert 'id="bfo-graph"' in html
        for name in ('physical-schema', 'physical-systems'):
            assert f'href="/ontology/{name}/content"' in html
    assert 'aria-label="Schema topics"' in schema
    assert 'ProjectArm' not in schema and 'ProjectArm' in full
    assert '1 individual placed under BFO' in full
    assert 'ProjectArm' not in page(HOME + '?topic=physical-core&layout=tree')
    assert physical_client.get(HOME + '?topic=physical-part-library').status_code == 404

    for name, query, target in [
        ('physical-schema', '', HOME),
        ('physical-schema', '?topic=physical-core&layout=tree', HOME + '?layout=tree&topic=physical-core'),
        ('physical-systems', '?layout=tree', HOME + '?scope=full&layout=tree'),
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
