import json
from types import SimpleNamespace

from flask import Flask

from web import main_routes
from web.physical_collection import reviewed_case_url


def test_released_catalog_and_bookmarked_ontology_facets(tmp_path, monkeypatch):
    app = Flask(__name__)
    app.register_blueprint(main_routes.main_bp)
    collection = SimpleNamespace(key='physical-systems', public=True, collection_ontology='urn:test')
    monkeypatch.setattr(main_routes.coll, 'get_config', lambda: {'physical-systems': collection})
    from web import class_hierarchy_display, collection_cases
    monkeypatch.setattr(class_hierarchy_display, 'family_index', lambda key: {})
    monkeypatch.setattr(collection_cases, 'declarations', lambda *args: SimpleNamespace(
        facets=[SimpleNamespace(key='task'), SimpleNamespace(key='record')]))
    monkeypatch.setattr(collection_cases, 'index_view', lambda *args: {})
    monkeypatch.setattr(main_routes, 'render_template', lambda *args, **kwargs: 'ontology facets')
    index = tmp_path / 'index.html'
    app.config['PHYSICAL_CASE_CATALOG'] = str(index)
    app.config['PHYSICAL_CASE_SNAPSHOT'] = tmp_path / 'absent.sqlite'
    cases = '/collections/physical-systems/cases'
    client = app.test_client()
    assert client.get(cases).data == b'ontology facets'
    assert client.get(cases + '/api/case-map').status_code == 404
    index.write_text('reviewed catalog')
    for query in ('', '?record=ProposalRunRecord', '?task=https%3A%2F%2Fexample.org%2Ftask'):
        assert client.get(cases + query).data == b'reviewed catalog'
    assert client.get(cases + '?task=guard-cases.place-brick-task').data == b'ontology facets'
    assert client.get('/collections/physical-systems/case-facets').data == b'ontology facets'
    assert client.get('/collections/other/cases').status_code == 404
    selected = [('passedTask', 'urn:task:clear'), ('passedTask', 'urn:task:park')]
    assert client.get(cases, query_string=selected).data == b'reviewed catalog'
    app.config['PHYSICAL_CASE_READER_ORIGIN'] = 'http://localhost:5025'
    assert client.get(cases + '?record=ProposalRunRecord').location == (
        'http://localhost:5025/experiments/catalog/?record=ProposalRunRecord')
    assert client.get(cases + '?task=guard-cases.place-brick-task').data == b'ontology facets'
    assert client.get('/collections/physical-systems/case-facets').data == b'ontology facets'


def test_reviewed_case_links_follow_the_exported_iri_and_page(tmp_path):
    catalog = tmp_path / 'catalog/index.html'
    assets = tmp_path / 'assets'
    assets.mkdir()
    iri = 'urn:example:shelf'
    assert reviewed_case_url(catalog, iri) is None
    reader = '/experiments/cases/shelf-alignment/'
    edition = {'cases': [{'id': iri}], 'nodes': {iri: {'href': reader},
               'urn:example:scene': {'href': '/experiments/cases/somewhere/'}}}
    (assets / 'map.json').write_text(json.dumps(edition))
    assert reviewed_case_url(catalog, iri) == reader
    assert reviewed_case_url(catalog, iri, 'http://localhost:5025') == 'http://localhost:5025' + reader
    assert reviewed_case_url(catalog, 'urn:example:scene') is None
    (assets / 'map.json').write_text('{')
    assert reviewed_case_url(catalog, iri) is None
