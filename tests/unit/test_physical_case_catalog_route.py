import sqlite3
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
        with client.get(cases + query) as response:
            assert response.data == b'reviewed catalog'
    assert client.get(cases + '?task=guard-cases.place-brick-task').data == b'ontology facets'
    assert client.get('/collections/physical-systems/case-facets').data == b'ontology facets'
    assert client.get('/collections/other/cases').status_code == 404
    selected = [('passedTask', 'urn:task:clear'), ('passedTask', 'urn:task:park')]
    with client.get(cases, query_string=selected) as response:
        assert response.data == b'reviewed catalog'
    app.config['PHYSICAL_CASE_READER_ORIGIN'] = 'http://localhost:5025'
    assert client.get(cases + '?record=ProposalRunRecord').location == (
        'http://localhost:5025/experiments/catalog/?record=ProposalRunRecord')
    assert client.get(cases + '?task=guard-cases.place-brick-task').data == b'ontology facets'
    assert client.get('/collections/physical-systems/case-facets').data == b'ontology facets'


def test_reviewed_case_links_follow_the_active_snapshot(tmp_path):
    app = Flask(__name__)
    snapshot = tmp_path / "reader.sqlite"
    app.config["PHYSICAL_CASE_SNAPSHOT"] = snapshot
    iri = "https://example.org/ontology/shelf#test"
    with app.app_context():
        assert reviewed_case_url(None, iri) is None
        db = sqlite3.connect(snapshot)
        with db:
            db.execute("CREATE TABLE individuals(iri TEXT PRIMARY KEY, is_case INTEGER)")
            db.executemany("INSERT INTO individuals VALUES (?,?)", [(iri, 1), ("urn:scene", 0)])
        db.close()
        assert reviewed_case_url(None, iri, "https://obsolete.invalid") == (
            "/collections/physical-systems/cases/records?iri=https%3A%2F%2Fexample.org%2Fontology%2Fshelf%23test")
        assert reviewed_case_url(None, "urn:scene") is None
        assert reviewed_case_url(None, "urn:unknown") is None
        snapshot.write_bytes(b"not sqlite")
        assert reviewed_case_url(None, iri) is None
