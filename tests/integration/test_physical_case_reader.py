"""Private case snapshots use a separate SQLite database for each publication."""

from contextlib import closing
import gzip
import json
import sqlite3
from urllib.parse import parse_qs, urlsplit

import pytest

from services import collections


pytestmark = pytest.mark.integration
CASES = '/collections/physical-systems/cases'


def publish(root, version):
    release = root / version
    release.mkdir()
    with closing(sqlite3.connect(release / 'reader.sqlite')) as db:
        db.executescript("""
            CREATE TABLE content(kind TEXT, key TEXT, mime TEXT, payload BLOB,
                                 PRIMARY KEY(kind, key)) WITHOUT ROWID;
            CREATE TABLE slugs(slug TEXT PRIMARY KEY, iri TEXT);
            CREATE TABLE individuals(iri TEXT PRIMARY KEY, label TEXT, item TEXT, is_case INTEGER);
            CREATE TABLE tags(iri TEXT, kind TEXT, value TEXT, PRIMARY KEY(iri, kind, value));
            INSERT INTO slugs VALUES ('sample', 'urn:Sample');
            INSERT INTO tags VALUES ('urn:Sample', 'type', 'trial'), ('urn:Sample', 'module', 'arm');
        """)
        for kind, key, value in (
            ('file', 'index', 'catalog'),
            ('file', 'assets/app.js', 'script'),
            ('record', 'urn:Sample', {'kind': 'record'}),
            ('template', 'urn:Sample', {'kind': 'template'}),
            ('data', 'catalog-version', version),
            ('data', 'case-map', {'cases': ['urn:Sample']}),
            ('data', 'facets', {'modules': ['arm']}),
        ):
            if kind == 'file':
                mime = 'text/javascript' if key.endswith('.js') else 'text/html'
            else:
                mime = 'application/json'
                value = json.dumps(value)
            db.execute('INSERT INTO content VALUES (?,?,?,?)',
                       (kind, key, mime, gzip.compress(value.encode())))
        db.execute('INSERT INTO individuals VALUES (?,?,?,?)',
                   ('urn:Sample', 'trial', json.dumps({'iri': 'urn:Sample'}), 1))
        db.executemany('INSERT INTO individuals VALUES (?,?,?,?)',
                       [(f'urn:part:{i}', f'part {i:02}', json.dumps({'id': i}), 0)
                        for i in range(30)])
        db.commit()
    (root / 'next').symlink_to(release)
    (root / 'next').replace(root / 'current')


@pytest.fixture
def snapshot(app, monkeypatch, tmp_path):
    publish(tmp_path, 'first')
    path = tmp_path / 'current' / 'reader.sqlite'
    monkeypatch.setitem(app.config, 'PHYSICAL_CASE_SNAPSHOT', path)
    return tmp_path


def assert_private(response):
    assert response.cache_control.private and response.cache_control.no_store
    assert 'Cookie' in response.vary


@pytest.mark.parametrize('path', ['', '/assets/app.js', '/api/case?slug=sample&view=template'])
def test_sign_in_preserves_the_destination_and_does_not_cache_redirects(client, snapshot, path):
    response = client.get(CASES + path)
    assert response.status_code == 302
    target = urlsplit(response.location)
    assert target.path == '/auth/login'
    assert parse_qs(target.query)['next'] == [CASES + path]
    assert_private(response)


def test_opening_the_ontology_collection_does_not_publish_the_snapshot(client, snapshot, monkeypatch):
    monkeypatch.setenv(collections.PUBLIC_ENV, 'physical-systems')
    monkeypatch.setattr(collections, '_CACHE', {})
    assert client.get(CASES + '/api/case-map').status_code == 404


def test_browser_links_and_compressed_asset(logged_in_client, snapshot):
    get = logged_in_client.get
    for path in ('', '/', '/records', '/named/sample'):
        page = get(CASES + path)
        assert page.data == b'catalog'
        assert_private(page)
    asset = get(CASES + '/assets/app.js', headers={'Accept-Encoding': 'gzip'})
    assert asset.headers['Content-Encoding'] == 'gzip'
    assert 'Accept-Encoding' in asset.vary
    assert asset.mimetype == 'text/javascript'
    assert gzip.decompress(asset.data) == b'script'
    assert_private(asset)
    for path in ('/named/missing', '/api/case?slug=missing', '/reader.sqlite', '/assets/missing'):
        assert get(CASES + path).status_code == 404
    assert get('/collections/shared/cases/api/case-map').status_code == 404


def test_records_and_snapshot_switch(logged_in_client, snapshot):
    get = logged_in_client.get
    assert get(CASES + '/api/case-map').json == {'cases': ['urn:Sample']}
    assert get(CASES + '/api/case?iri=urn:Sample').json == {'kind': 'record'}
    assert get(CASES + '/api/case?slug=sample&view=template').json == {'kind': 'template'}
    assert get(CASES + '/api/catalog-version').json == 'first'
    publish(snapshot, 'second')
    assert get(CASES + '/api/catalog-version').json == 'second'


def test_search_and_filter_before_pagination(logged_in_client, snapshot):
    url = CASES + '/api/browse'
    selection = logged_in_client.get(url + '?scope=cases&q=SAMPLE&type=trial&module=arm')
    assert_private(selection)
    assert selection.json == dict(modules=['arm'], total=1, page=0, size=30,
                                  items=[{'iri': 'urn:Sample'}])
    assert logged_in_client.get(url + '?type=trial&module=unknown').json['total'] == 0
    assert logged_in_client.get(url + '?q=PART').json['total'] == 30
    last = logged_in_client.get(url + '?page=100').json
    assert (last['total'], last['page'], last['items']) == (31, 1, [{'iri': 'urn:Sample'}])
