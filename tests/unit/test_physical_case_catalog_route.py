from types import SimpleNamespace

from flask import Flask

from web import main_routes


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
    cases = '/collections/physical-systems/cases'
    client = app.test_client()
    assert client.get(cases).data == b'ontology facets'
    index.write_text('reviewed catalog')
    for query in ('', '?record=ProposalRunRecord', '?task=https%3A%2F%2Fexample.org%2Ftask'):
        assert client.get(cases + query).data == b'reviewed catalog'
    assert client.get(cases + '?task=guard-cases.place-brick-task').data == b'ontology facets'
    assert client.get('/collections/physical-systems/case-facets').data == b'ontology facets'
    assert client.get('/collections/other/cases').status_code == 404
