"""The ontologies of a private collection answer signed-in users only
(web/collection_access.py, services.collections.is_private).

A small ontology of the collection physical-systems, which
config/collections.yaml keeps private, one of the public collection robotics
and one of the public collection hub, which the private ontology imports, are
stored for the module. For an anonymous request every page of the private
ontology, of an entity or of a version of it redirects to the login page, and
every other response about it is 404. The listings, the searches and /resolve
leave it out, the class page of the hub ontology does not list its subclass,
and the SPARQL graph of the web app holds only the ontologies of public
collections. A signed-in user sees everything, the public ontologies answer
everyone as before, and ONTSERVE_PUBLIC_COLLECTIONS opens the collection on a
deployment. /auth/check answers nginx.

A test makes the requests of one visitor only: the requests of a test share
the application context that pytest-flask pushes, and Flask-Login keeps the
user of the first request in it.
"""

from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import inspect, select, text

from services import collections as coll
from services.sparql_service import SPARQLService

HTML = {'Accept': 'text/html', 'User-Agent': 'Mozilla/5.0'}
JSON = {'Accept': 'application/json'}
PRIVATE, PUBLIC, HUB = 'priv-arm', 'pub-arm', 'hub-ref'
HUB_NS = 'https://example.org/hub/ref#'
PRIVATE_NS, PUBLIC_NS = 'https://example.org/priv/arm#', 'https://example.org/pub/arm#'
SHARED_IRI = 'https://example.org/shared#Joint'
# An IRI under the namespace that the path form /ontology/<path>/<name> of
# web/uri_resolution.py resolves
PATH_IRI = 'http://proethica.org/ontology/privtest#Secret'
PREFIXES = '''@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
'''
PRIVATE_TTL = PREFIXES + f'''<https://example.org/priv/arm> a owl:Ontology ; rdfs:label "Private arm" ;
    owl:imports <https://example.org/hub/ref> .
<{PRIVATE_NS}Gripper> a owl:Class ; rdfs:label "Private gripper" ; rdfs:comment "A gripper of the private arm." ;
    rdfs:subClassOf <{HUB_NS}Continuant> .
<{SHARED_IRI}> a owl:Class ; rdfs:label "Private joint" .
<{PATH_IRI}> a owl:Class ; rdfs:label "Secret" .
'''
PUBLIC_TTL = PREFIXES + f'''<https://example.org/pub/arm> a owl:Ontology ; rdfs:label "Public arm" .
<{PUBLIC_NS}Arm> a owl:Class ; rdfs:label "Public arm class" .
<{SHARED_IRI}> a owl:Class ; rdfs:label "Public joint" .
'''
HUB_TTL = PREFIXES + f'''<https://example.org/hub/ref> a owl:Ontology ; rdfs:label "Hub reference" .
<{HUB_NS}Continuant> a owl:Class ; rdfs:label "continuant" .
'''


def _remove_rows():
    from web.class_hierarchy_display import _current_family
    from web.models import db, Ontology
    for row in db.session.execute(select(Ontology).where(Ontology.name.in_((PRIVATE, PUBLIC, HUB)))).scalars():
        db.session.delete(row)
    db.session.commit()
    # The index of a family is kept by the identifiers of its versions, which SQLite gives again
    _current_family.cache_clear()


def _ontology(name, base, collection, content, entities):
    from web.models import Ontology, OntologyEntity, OntologyVersion
    row = Ontology(name=name, base_uri=base, ontology_type='base', source_system='external',
                   description=f'The {name} test ontology', meta_data={'collection': collection})
    row.versions.append(OntologyVersion(version_number=1, version_tag='v1', content=content,
                                        is_current=True, is_draft=False))
    row.versions.append(OntologyVersion(version_number=2, content=content, is_current=False, is_draft=True))
    for uri, label in entities:
        row.entities.append(OntologyEntity(entity_type='class', uri=uri, label=label,
                                           content_hash=OntologyEntity.compute_content_hash(uri, label, None)))
    return row


# The columns of the concepts table that /resolve reads when no entity row
# answers. The table has no model, and the database of the test app lacks it.
CONCEPTS = ('CREATE TABLE concepts (uri TEXT, label TEXT, semantic_label TEXT, primary_type TEXT, '
            'description TEXT, metadata TEXT)')


@pytest.fixture(scope='module')
def seeded(app):
    """The ids of the private and the public ontology, of their first
    versions and of an entity of each."""
    from web.models import db
    with app.app_context():
        _remove_rows()
        created = not inspect(db.engine).has_table('concepts')
        if created:
            db.session.execute(text(CONCEPTS))
        private = _ontology(PRIVATE, 'https://example.org/priv/arm', 'physical-systems', PRIVATE_TTL,
                            [(PRIVATE_NS + 'Gripper', 'Private gripper'), (SHARED_IRI, 'Private joint'),
                             (PATH_IRI, 'Secret')])
        public = _ontology(PUBLIC, 'https://example.org/pub/arm', 'robotics', PUBLIC_TTL,
                           [(PUBLIC_NS + 'Arm', 'Public arm class'), (SHARED_IRI, 'Public joint')])
        hub = _ontology(HUB, 'https://example.org/hub/ref', 'hub', HUB_TTL, [(HUB_NS + 'Continuant', 'continuant')])
        db.session.add_all([private, public, hub])
        db.session.commit()
        ids = {name: {'id': row.id, 'version': row.versions[0].id,
                      'entity': next(e.id for e in row.entities if e.uri != SHARED_IRI)}
               for name, row in ((PRIVATE, private), (PUBLIC, public))}
    yield ids
    with app.app_context():
        _remove_rows()
        if created:
            db.session.execute(text('DROP TABLE concepts'))
            db.session.commit()


@pytest.fixture(params=['anonymous', 'signed in'])
def visitor(request, client):
    """A client and whether it is signed in."""
    if request.param == 'anonymous':
        return client, False
    return request.getfixturevalue('logged_in_client'), True


@pytest.fixture()
def opened(monkeypatch):
    """The deployment opens physical-systems (ONTSERVE_PUBLIC_COLLECTIONS)."""
    monkeypatch.setenv(coll.PUBLIC_ENV, 'physical-systems')
    monkeypatch.setattr(coll, '_CACHE', {})


def _login_next(response):
    """The ``next`` target of a redirect to the login page, else None."""
    if response.status_code != 302:
        return None
    parts = urlsplit(response.headers['Location'])
    return parse_qs(parts.query).get('next', [None])[0] if parts.path == '/auth/login' else None


# ---------------------------------------------------------------------------
# Pages of the collection: a redirect to the login page
# ---------------------------------------------------------------------------

COLLECTION_PAGES = [
    '/collections/physical-systems',
    '/collections/physical-systems/about',
    '/collections/physical-systems/graph',
    '/collections/physical-systems/cases?q=grasp',
    '/collections/physical-systems/map',
    '/collections/physical-systems/adaptation?case=one',
]


@pytest.mark.integration
class TestCollectionPages:

    @pytest.mark.parametrize('path', COLLECTION_PAGES)
    def test_an_anonymous_request_goes_to_the_login_page(self, client, seeded, path):
        response = client.get(path, headers=HTML)
        assert _login_next(response) == path, (path, response.status_code)

    def test_the_case_facets_answer_404(self, client, seeded):
        assert client.get('/collections/physical-systems/case-facets').status_code == 404

    def test_an_unknown_collection_answers_404(self, client, seeded):
        assert client.get('/collections/nowhere').status_code == 404

    def test_a_public_collection_answers_everyone(self, client, seeded):
        assert client.get('/collections/shared', headers=HTML).status_code == 200


# ---------------------------------------------------------------------------
# Pages of one ontology: a redirect to the login page
# ---------------------------------------------------------------------------

PAGES = [
    f'/ontology/{PRIVATE}',
    f'/ontology/{PRIVATE}?view=standard',
    f'/entity/{PRIVATE}/Gripper',
    f'/entity/{PRIVATE}/version/v1/Gripper',
    f'/ontology/{PRIVATE}/case-section/roles',
    f'/ontology/{PRIVATE}/settings',
    f'/ontology/{PRIVATE}/edit',
    f'/editor/ontology/{PRIVATE}/visualize',
]


@pytest.mark.integration
class TestPages:

    @pytest.mark.parametrize('path', PAGES)
    def test_an_anonymous_request_goes_to_the_login_page(self, client, seeded, path):
        response = client.get(path, headers=HTML)
        assert _login_next(response) == path, (path, response.status_code)

    @pytest.mark.parametrize('path', [
        f'/ontology/{PRIVATE}', f'/ontology/{PRIVATE}?view=standard', f'/entity/{PRIVATE}/Gripper',
        f'/ontology/{PRIVATE}/settings', f'/editor/ontology/{PRIVATE}/visualize',
    ])
    def test_a_signed_in_user_reads_the_page(self, logged_in_client, seeded, path):
        response = logged_in_client.get(path, headers=HTML)
        assert response.status_code == 200, path
        assert 'Private' in response.get_data(as_text=True) or PRIVATE in response.get_data(as_text=True)

    def test_the_entity_page_shows_the_entity(self, logged_in_client, seeded):
        html = logged_in_client.get(f'/entity/{PRIVATE}/Gripper', headers=HTML).get_data(as_text=True)
        assert 'Private gripper' in html

    @pytest.mark.parametrize('path', [f'/ontology/{PUBLIC}', f'/entity/{PUBLIC}/Arm', f'/ontology/{HUB}'])
    def test_a_public_collection_answers_everyone(self, client, seeded, path):
        assert client.get(path, headers=HTML).status_code == 200, path

    def test_the_class_page_of_an_imported_ontology(self, visitor, seeded):
        """The class page of the hub ontology reads the index of the family
        physical-systems, which imports it, for a signed-in user only."""
        c, signed_in = visitor
        response = c.get(f'/entity/{HUB}/Continuant', headers=HTML)
        page = response.get_data(as_text=True)
        assert response.status_code == 200 and 'continuant' in page
        assert ('Private gripper' in page) == signed_in and (PRIVATE in page) == signed_in

    def test_the_login_returns_to_the_page(self, app, client, seeded):
        from web.models import db, User
        with app.app_context():
            user = User(username='private-access-user', email='private@test.local', password='test-password')
            db.session.add(user)
            db.session.commit()
            user_id = user.id
        try:
            target = _login_next(client.get(f'/ontology/{PRIVATE}?view=standard', headers=HTML))
            response = client.post('/auth/login', query_string={'next': target},
                                   data={'username': 'private-access-user', 'password': 'test-password'})
            assert response.status_code == 302 and response.headers['Location'] == target
            assert client.get(target, headers=HTML).status_code == 200
        finally:
            with app.app_context():
                db.session.delete(db.session.get(User, user_id))
                db.session.commit()


# ---------------------------------------------------------------------------
# Machine responses about one ontology: 404
# ---------------------------------------------------------------------------

def _machine_requests(ids):
    """(method, path, headers, status for a signed-in user) of the private ontology."""
    private = ids[PRIVATE]
    return [
        ('GET', f'/ontology/{PRIVATE}', {'Accept': 'text/turtle'}, 200),
        ('GET', f'/ontology/{PRIVATE}', {'Accept': 'application/ld+json'}, 200),
        ('GET', f'/ontology/{PRIVATE}', {}, 200),
        ('GET', f'/ontology/{PRIVATE}.ttl', {}, 200),
        ('GET', f'/ontology/{PRIVATE}.json', {}, 200),
        ('GET', f'/ontology/{PRIVATE}.owl', {}, 400),
        ('GET', f'/ontology/{PRIVATE}/content', {}, 200),
        ('GET', f'/ontology/{PRIVATE}/shacl', {}, 404),
        ('GET', f'/api/ontology/{PRIVATE}', {}, 200),
        ('GET', f'/api/ontology/{PRIVATE}/version-history', {}, 200),
        ('GET', f'/api/versions/{private["version"]}', {}, 200),
        ('GET', f'/editor/api/ontologies/{PRIVATE}/entities', {}, 200),
        ('GET', f'/editor/api/enhanced/visualization/{PRIVATE}', {}, None),
        ('GET', f'/editor/api/hierarchy/visualization/{PRIVATE}', {}, None),
        ('GET', f'/editor/api/entity/{private["entity"]}/similar', {}, 200),
        ('POST', f'/editor/api/simple/reasoning/{PRIVATE}', {}, 400),
        ('GET', '/resolve?uri=' + PRIVATE_NS.replace('#', '%23') + 'Gripper', JSON, 200),
        ('GET', '/resolve?uri=' + PRIVATE_NS.replace('#', '%23') + 'Gripper', {'Accept': 'text/turtle'}, 200),
        ('GET', '/ontology/privtest/Secret', JSON, 200),
    ]


@pytest.mark.integration
class TestMachineResponses:

    def test_an_anonymous_request_receives_404(self, client, seeded):
        for method, path, headers, _ in _machine_requests(seeded):
            response = client.open(path, method=method, headers=headers, json={} if method == 'POST' else None)
            assert response.status_code == 404, (method, path, response.status_code)
            assert 'Location' not in response.headers
            assert 'Private' not in response.get_data(as_text=True), path

    def test_a_signed_in_user_receives_the_data(self, logged_in_client, seeded):
        for method, path, headers, status in _machine_requests(seeded):
            response = logged_in_client.open(path, method=method, headers=headers,
                                             json={} if method == 'POST' else None)
            if status is None:
                assert response.status_code != 404, path
            else:
                assert response.status_code == status, (method, path, response.status_code)

    def test_the_document_reaches_a_signed_in_user(self, logged_in_client, seeded):
        response = logged_in_client.get(f'/ontology/{PRIVATE}.ttl')
        assert 'Private gripper' in response.get_data(as_text=True)
        assert logged_in_client.get('/resolve', query_string={'uri': PRIVATE_NS + 'Gripper'},
                                    headers=JSON).get_json()['ontology'] == PRIVATE

    def test_an_iri_of_both_collections_resolves_to_the_visible_row(self, visitor, seeded):
        """Signed in, the row of the private ontology comes first by name."""
        c, signed_in = visitor
        found = c.get('/resolve', query_string={'uri': SHARED_IRI}, headers=JSON).get_json()['ontology']
        assert found == (PRIVATE if signed_in else PUBLIC)

    def test_the_embedding_of_a_private_entity(self, visitor, seeded):
        """The test database stores no embedding, so a signed-in user learns that the entity has none."""
        c, signed_in = visitor
        response = c.get('/resolve/embedding', query_string={'uri': PRIVATE_NS + 'Gripper'})
        assert response.status_code == 404
        assert response.get_json()['error'] == ('No embedding for this entity' if signed_in else 'Entity not found')

    def test_a_public_collection_answers_everyone(self, client, seeded):
        public = seeded[PUBLIC]
        for path in (f'/ontology/{PUBLIC}.ttl', f'/api/ontology/{PUBLIC}', f'/api/versions/{public["version"]}',
                     f'/editor/api/ontologies/{PUBLIC}/entities', f'/editor/api/entity/{public["entity"]}/similar'):
            assert client.get(path).status_code == 200, path
        assert client.get(f'/ontology/{PUBLIC}', headers={'Accept': 'text/turtle'}).status_code == 200


# ---------------------------------------------------------------------------
# Listings and searches
# ---------------------------------------------------------------------------

def _names(response):
    return {row['name'] for row in response.get_json()}


@pytest.mark.integration
class TestListings:

    def test_the_ontology_api(self, visitor, seeded):
        c, signed_in = visitor
        names = _names(c.get('/api/ontologies'))
        assert PUBLIC in names and (PRIVATE in names) == signed_in

    @pytest.mark.parametrize('query', ['gripper', 'arm', 'joint'])
    def test_the_search(self, visitor, seeded, query):
        c, signed_in = visitor
        page = c.get('/search', query_string={'q': query}).get_data(as_text=True)
        assert (PRIVATE in page) == signed_in and ('Private' in page) == signed_in

    def test_the_search_finds_the_public_ontology(self, client, seeded):
        page = client.get('/search', query_string={'q': 'joint'}).get_data(as_text=True)
        assert PUBLIC in page and 'Public joint' in page

    @pytest.mark.parametrize('query', [{'category': 'Physical Systems'}, {'source': 'external'}])
    def test_the_flat_list(self, visitor, seeded, query):
        c, signed_in = visitor
        assert (PRIVATE in c.get('/', query_string=query).get_data(as_text=True)) == signed_in

    def test_the_drafts(self, visitor, seeded):
        c, signed_in = visitor
        page = c.get('/drafts').get_data(as_text=True)
        assert PUBLIC in page and (PRIVATE in page) == signed_in

    def test_the_semantic_entity_search(self, visitor, seeded, monkeypatch):
        """The routes pass the ids to leave out to the search, which runs
        on pgvector; the stub returns the stored rows without them."""
        from editor.services import OntologyEntityService
        from web.models import db, OntologyEntity
        c, signed_in = visitor

        def search(self, query, ontology_id=None, entity_type=None, limit=10, exclude_ontology_ids=()):
            stmt = select(OntologyEntity).where(OntologyEntity.ontology_id.in_(
                [seeded[PRIVATE]['id'], seeded[PUBLIC]['id']]))
            return [e.to_dict() for e in db.session.execute(stmt).scalars()
                    if e.ontology_id not in exclude_ontology_ids]
        monkeypatch.setattr(OntologyEntityService, 'search_similar_entities', search)

        for path, key in (('/editor/api/entities/search?query=arm', 'results'),
                          (f'/editor/api/entity/{seeded[PUBLIC]["entity"]}/similar', 'similar_entities')):
            found = {r['uri'] for r in c.get(path).get_json()[key]}
            assert SHARED_IRI in found and (PRIVATE_NS + 'Gripper' in found) == signed_in, path


# ---------------------------------------------------------------------------
# The opening of a private collection on one deployment
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestOpenedCollection:

    def test_the_pages_and_the_data_answer_everyone(self, client, seeded, opened):
        assert client.get(f'/ontology/{PRIVATE}', headers=HTML).status_code == 200
        assert client.get(f'/entity/{PRIVATE}/Gripper', headers=HTML).status_code == 200
        assert client.get(f'/ontology/{PRIVATE}.ttl').status_code == 200
        assert client.get('/resolve', query_string={'uri': SHARED_IRI}, headers=JSON).get_json()['ontology'] == PRIVATE

    def test_the_listings_include_the_collection(self, client, seeded, opened):
        assert PRIVATE in _names(client.get('/api/ontologies'))
        assert PRIVATE in client.get('/search', query_string={'q': 'gripper'}).get_data(as_text=True)


# ---------------------------------------------------------------------------
# SPARQL
# ---------------------------------------------------------------------------

class _Cursor:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, query, params=None):
        pass

    def fetchall(self):
        return list(self._rows)


class _Connection:
    def __init__(self, rows):
        self._rows = rows

    def cursor(self):
        return _Cursor(self._rows)


class _Storage:
    """The two calls of PostgreSQLStorage that SPARQLService makes, with the
    rows of ROWS in the columns of its query."""

    def _get_connection(self):
        return _Connection(ROWS)

    def _return_connection(self, conn):
        pass


ROWS = [
    (PRIVATE, None, 'https://example.org/priv/arm', PRIVATE_TTL, 'base', 'external', {'collection': 'physical-systems'}),
    (PUBLIC, None, 'https://example.org/pub/arm', PUBLIC_TTL, 'base', 'external', {'collection': 'robotics'}),
    ('unassigned', None, 'https://example.org/none', PREFIXES + '<https://example.org/none#X> a owl:Class .',
     'base', 'manual', {}),
]
ASK_PRIVATE = f'ASK {{ <{PRIVATE_NS}Gripper> ?p ?o }}'


@pytest.mark.integration
class TestSparql:

    def test_the_web_graph_holds_the_public_collections(self):
        service = SPARQLService(db_storage=_Storage(), public_only=True)
        assert service.get_service_status()['ontology_count'] == 2
        assert service.execute_query(ASK_PRIVATE)['boolean'] is False
        assert service.execute_query(f'ASK {{ <{PUBLIC_NS}Arm> ?p ?o }}')['boolean'] is True

    def test_the_default_loads_every_ontology(self):
        service = SPARQLService(db_storage=_Storage())
        assert service.get_service_status()['ontology_count'] == 3
        assert service.execute_query(ASK_PRIVATE)['boolean'] is True

    def test_reload_keeps_the_filter(self):
        service = SPARQLService(db_storage=_Storage(), public_only=True)
        assert service.reload()['ontologies_loaded'] == 2
        assert service.execute_query(ASK_PRIVATE)['boolean'] is False

    def test_the_opened_collection_is_loaded(self, opened):
        service = SPARQLService(db_storage=_Storage(), public_only=True)
        assert service.get_service_status()['ontology_count'] == 3

    def test_the_endpoint_and_its_status(self, app, visitor, monkeypatch):
        c, _ = visitor
        monkeypatch.setattr(app, 'sparql_service', SPARQLService(db_storage=_Storage(), public_only=True),
                            raising=False)
        assert c.get('/sparql/status').get_json()['ontology_count'] == 2
        assert c.get('/sparql', query_string={'query': ASK_PRIVATE}).get_json()['boolean'] is False

    def test_the_app_builds_the_filtered_service(self, monkeypatch):
        """create_app passes public_only=True to the service of /sparql."""
        import storage.postgresql_storage
        from web.app import create_app
        monkeypatch.setattr(storage.postgresql_storage, 'PostgreSQLStorage', lambda config: _Storage())
        service = create_app('testing').sparql_service
        assert service.public_only and service.get_service_status()['ontology_count'] == 2

    @pytest.mark.database
    def test_the_database_query(self, pg_storage):
        """The real query over ONTSERVE_DB_URL: the filtered graph holds the
        current versions of the ontologies that are not private."""
        conn = pg_storage._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute('SELECT o.name, o.ontology_type, o.source_system, o.metadata FROM ontologies o '
                           'JOIN ontology_versions ov ON ov.ontology_id = o.id '
                           "WHERE ov.is_current AND ov.content <> ''")
            rows = cursor.fetchall()
        finally:
            pg_storage._return_connection(conn)
        public = [r for r in rows if not coll.is_private(
            {'name': r[0], 'ontology_type': r[1], 'source_system': r[2], 'metadata': r[3]})]
        service = SPARQLService(db_storage=pg_storage, public_only=True)
        assert service.get_service_status()['load_source'] == 'database'
        assert service.get_service_status()['ontology_count'] == len(public)


# ---------------------------------------------------------------------------
# /auth/check, the sign-in test of nginx auth_request
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestAuthCheck:

    def test_an_anonymous_request(self, client):
        response = client.get('/auth/check')
        assert response.status_code == 401 and response.get_data() == b''
        assert response.headers['Cache-Control'] == 'no-store' and 'Location' not in response.headers

    def test_a_signed_in_user(self, logged_in_client):
        response = logged_in_client.get('/auth/check')
        assert response.status_code == 204 and response.get_data() == b''
        assert response.headers['Cache-Control'] == 'no-store'
