"""The pages of a collection with a bridge, end to end on the test app: what
a class page and a relation page show of the relations that the bridge states
or considered, the page of the bridge, and its card on the page of the
collection (services/bridge_documents.py, web/collection_taxonomy.py).

A small collection is imported through services.external_collection. Its
collection ontology has the IRI that config/collections.yaml names for the
collection physical-systems, its reference document is a row of the collection
hub, and the two robot ontologies are rows of the collection robotics, which
the collection uses. The second robot ontology declares a class of the first,
and its name comes first in the order of the names.
"""

import re
from html import unescape

import pytest
from sqlalchemy import func, select

from services import collections as coll
from services import external_collection as ec

HTML = {'Accept': 'text/html', 'User-Agent': 'Mozilla/5.0'}
KEY = 'physical-systems'
T, ROB = 'https://example.org/brg/terms#', 'http://robots.example/onto.owl#'
NS = 'https://ontserve.example/ontology/'
NAMES = ('brg-reference', 'brg-core', 'brg-systems', 'brg-bridge', 'brg-robots', 'aaa-brg-user')
PREFIXES = '''@prefix t: <https://example.org/brg/terms#> .
@prefix ref: <https://example.org/brg/reference#> .
@prefix rob: <http://robots.example/onto.owl#> .
@prefix parts: <http://robots.example/parts#> .
@prefix u: <http://robots.example/user.owl#> .
@prefix bv: <https://ontserve.ontorealm.net/ontology/bridge-vocabulary#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
'''
REFERENCE = '''<https://example.org/brg/reference> a owl:Ontology ; rdfs:label "Reference ontology"@en .
ref:Continuant a owl:Class ; rdfs:label "continuant"@en .
'''
CORE = '''<https://example.org/brg/core> a owl:Ontology ; owl:imports <https://example.org/brg/reference> ;
    rdfs:label "Core module"@en ; owl:versionInfo "1.0.0" .
t:Body a owl:Class ; rdfs:label "body"@en ; rdfs:subClassOf ref:Continuant .
t:Arm a owl:Class ; rdfs:label "arm"@en ; rdfs:subClassOf t:Body .
t:Joint a owl:Class ; rdfs:label "joint"@en ; rdfs:subClassOf t:Body .
t:hasPart a owl:ObjectProperty ; rdfs:label "has part"@en ; rdfs:domain t:Body ; rdfs:range t:Body .
'''
SYSTEMS = '''@prefix c: <{iri}#> .
<{iri}> a owl:Ontology ; owl:imports <https://example.org/brg/core> ;
    rdfs:label "Example systems"@en ; owl:versionInfo "0.3.0" ; dct:subject c:scheme .
c:scheme a skos:ConceptScheme ; rdfs:label "Term categories"@en .
c:physical a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Physical formulation"@en ;
    c:categoryOrder 1 ; c:anchorClass ref:Continuant .
c:material a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "M" ;
    rdfs:label "Material entities"@en ; c:categoryOrder 1 ; c:anchorClass t:Body .
'''
BRIDGE = '''<https://example.org/brg/bridge> a owl:Ontology ;
    rdfs:label "Bridge to the robot ontologies"@en ;
    rdfs:comment "Relations of the bodies to robot terms. A second sentence."@en ; owl:versionInfo "0.1.0" ;
    bv:bridgesSource <{iri}> ;
    bv:bridgesTarget <http://robots.example/onto.owl> , <http://robots.example/parts> .
t:Arm a owl:Class . t:Joint a owl:Class . t:hasPart a owl:ObjectProperty .
rob:Manipulator a owl:Class . rob:Robot a owl:Class . parts:Device a owl:Class .
rob:hasComponent a owl:ObjectProperty .
t:Arm rdfs:subClassOf rob:Manipulator , parts:Device .
[] a owl:Axiom ; owl:annotatedSource t:Arm ; owl:annotatedProperty rdfs:subClassOf ;
    owl:annotatedTarget rob:Manipulator ; rdfs:comment "An arm moves things, as a manipulator does."@en ;
    dct:source <http://robots.example/onto.owl> , <https://doi.org/10.1000/arm> , <https://example.org/brg/core> ,
        <https://example.org/brg/bridge-upper> .
t:hasPart rdfs:subPropertyOf rob:hasComponent .
t:Arm bv:consideredTarget rob:Robot .
[] a owl:Axiom ; owl:annotatedSource t:Arm ; owl:annotatedProperty bv:consideredTarget ;
    owl:annotatedTarget rob:Robot ; rdfs:comment "A robot is an agent, and an arm alone is none."@en .
'''
ROBOTS = '''<http://robots.example/onto.owl> a owl:Ontology ; rdfs:label "Robot ontology"@en .
rob:Manipulator a owl:Class ; rdfs:label "Manipulator"@en .
rob:Robot a owl:Class ; rdfs:label "Robot"@en .
rob:hasComponent a owl:ObjectProperty ; rdfs:label "has component"@en .
'''
USER = '''<http://robots.example/user.owl> a owl:Ontology ; rdfs:label "A user of the robot ontology"@en .
rob:Manipulator a owl:Class .
u:Welder a owl:Class ; rdfs:label "Welder"@en ; rdfs:subClassOf rob:Manipulator .
'''


def _manifest(collection, category, names):
    return ec.parse_manifest({
        'category': category, 'collection': collection, 'retrieved': '2026-11-24',
        'ontologies': [{'name': name, 'display_name': f'Title of {name}',
                        'files': [{'path': f'{name}.ttl', 'format': 'turtle'}],
                        'credit': {'title': name, 'creators': ['Ada Lovelace'], 'license': 'CC-BY-4.0',
                                   'origin': 'project-authored'}} for name in names]})


def _remove_rows():
    from web.class_hierarchy_display import _current_family
    from web.models import db, Ontology
    for row in db.session.execute(select(Ontology).where(Ontology.name.in_(NAMES))).scalars().all():
        db.session.delete(row)
    db.session.commit()
    # The index of a family is kept by the identifiers of its versions, which SQLite gives again
    _current_family.cache_clear()


@pytest.fixture(scope='module')
def collection(app, tmp_path_factory):
    """The collection, its bridge and the two robot ontologies, imported once for the module."""
    from web.models import db
    src, stored = tmp_path_factory.mktemp('brg-sources'), tmp_path_factory.mktemp('brg-ontologies')
    iri = coll.get_config().get(KEY).collection_ontology
    sources = {'brg-reference': REFERENCE, 'brg-core': CORE, 'brg-systems': SYSTEMS.format(iri=iri),
               'brg-bridge': BRIDGE.format(iri=iri), 'brg-robots': ROBOTS, 'aaa-brg-user': USER}
    for name, body in sources.items():
        (src / f'{name}.ttl').write_text(PREFIXES + body, encoding='utf-8')
    with app.app_context():
        _remove_rows()
        results = ec.import_collection(db.session, _manifest('hub', 'Foundation', ['brg-reference']),
                                       src, stored, NS, report=lambda line: None)
        results += ec.import_collection(
            db.session, _manifest('robotics', 'Robotics and Automation', ['brg-robots', 'aaa-brg-user']),
            src, stored, NS, report=lambda line: None)
        results += ec.import_collection(
            db.session, _manifest(KEY, 'Physical Systems', ['brg-core', 'brg-systems', 'brg-bridge']),
            src, stored, NS, report=lambda line: None)
    yield {result['name']: result for result in results}
    with app.app_context():
        _remove_rows()


def _main(client, path):
    response = client.get(path, headers=HTML)
    assert response.status_code == 200, path
    html = response.get_data(as_text=True)
    return html[html.index('<main'):html.index('</main>')]


def _text(html):
    """The text of a part of a page, with its white space collapsed."""
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', html)).split())


def _section(main, start, end):
    return main[main.index(start):main.index(end, main.index(start))]


def _bridge_lines(main):
    return re.findall(r'<li class="class-bridge[^"]*">(.*?)</li>', main, re.S)


@pytest.mark.integration
class TestImport:

    def test_the_import_stores_the_bridge_without_an_entity_row(self, app, collection):
        from web.models import db, Ontology, OntologyEntity
        assert all(result['ok'] for result in collection.values()), collection
        assert set(collection) == set(NAMES)
        assert collection['brg-bridge']['entities'] == 0 and collection['brg-core']['entities'] == 4
        with app.app_context():
            bridge = db.session.execute(select(Ontology).where(Ontology.name == 'brg-bridge')).scalar_one()
            assert coll.resolve(bridge) == KEY and bridge.base_uri == 'https://example.org/brg/bridge'
            assert 'bridgesSource' in bridge.current_content
            rows = db.session.execute(select(func.count()).select_from(OntologyEntity)
                                      .where(OntologyEntity.ontology_id == bridge.id)
                                      .execution_options(all_collections=True)).scalar()
            assert rows == 0
            # The class that the bridge declares has its one row in the module that defines it
            owners = db.session.execute(select(Ontology.name).join(OntologyEntity)
                                        .where(OntologyEntity.uri == T + 'Arm')
                                        .execution_options(all_collections=True)).scalars().all()
            assert owners == ['brg-core']

    def test_a_later_extraction_removes_the_rows_of_an_earlier_one(self, app, collection):
        from web.entity_extraction import extract_entities_from_content
        from web.models import db, Ontology, OntologyEntity
        with app.app_context():
            bridge = db.session.execute(select(Ontology).where(Ontology.name == 'brg-bridge')).scalar_one()
            uri = ROB + 'Manipulator'
            db.session.add(OntologyEntity(ontology_id=bridge.id, entity_type='class', uri=uri, label='Manipulator',
                                          content_hash=OntologyEntity.compute_content_hash(uri, 'Manipulator', None)))
            db.session.commit()
            counts = extract_entities_from_content(bridge, bridge.current_content)
            db.session.commit()
            assert sum(counts.values()) == 0
            rows = db.session.execute(select(func.count()).select_from(OntologyEntity)
                                      .where(OntologyEntity.ontology_id == bridge.id)
                                      .execution_options(all_collections=True)).scalar()
            assert rows == 0


@pytest.mark.integration
class TestTermPages:

    def test_a_class_page_names_what_the_bridge_states(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/brg-core/Arm')
        # A class of Physical Systems lists the superclasses that a bridge states in the card of
        # its sources (web.ontology_routes.detail_routes), each with the row of its statement
        sources = _section(main, 'id="class-sources"', '</section>')
        assert _text(_section(sources, '<dl', '</dl>')) == (
            'Bridge superclass Manipulator (brg-robots) · brg-bridge parts:Device · brg-bridge')
        assert '<a href="/ontology/brg-bridge#statement-Arm-rob-Manipulator">brg-bridge</a>' in sources
        assert '<a href="/ontology/brg-bridge#statement-Arm-parts-Device">brg-bridge</a>' in sources
        # The card of the hierarchy keeps the relation that the bridge considered and does not state
        card = _section(main, 'id="class-hierarchy"', '<details')
        considered, = _bridge_lines(card)
        assert _text(considered) == 'Considered by the bridge brg-bridge and not stated: Robot (brg-robots)'
        assert ('<a href="/ontology/brg-bridge#statement-Arm-rob-Robot" '
                'title="Bridge to the robot ontologies">brg-bridge</a>') in considered
        assert '<li class="class-bridge text-muted">' in card and '<li class="class-bridge">' not in card

    def test_the_path_of_the_class_keeps_the_parent_of_its_module(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/brg-core/Arm')
        card = _section(main, 'id="class-hierarchy"', '</details>')
        lines = [_text(line) for line in re.findall(r'<li[^>]*>(.*?)</li>', _section(card, '<ul', '<details'), re.S)]
        assert lines[:2] == ['arm', 'Subclass of body']
        full = _text(card[card.index('<details'):])
        assert 'body' in full and 'continuant' in full
        assert 'Manipulator' not in full and 'Other inheritance paths' not in main

    def test_a_target_has_the_page_of_the_ontology_that_defines_it(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/brg-core/Arm')
        # The other robot ontology has a row for the class as well, and its name comes first
        assert '<a href="/entity/brg-robots/Manipulator">Manipulator</a>' in main
        assert '/entity/aaa-brg-user/Manipulator' not in main
        # A term without a row is named as the bridge names it and leads to its IRI
        assert '<a href="http://robots.example/parts#Device">parts:Device</a>' in main

    def test_a_class_without_a_statement_has_no_line(self, logged_in_client, collection):
        for path in ('/entity/brg-core/Body', '/entity/brg-core/Joint'):
            assert 'class-bridge' not in _main(logged_in_client, path), path

    def test_a_relation_page_names_what_the_bridge_states(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/brg-core/hasPart')
        row = _section(main, '<div class="property-row class-bridge">', '</div>\n                        </div>')
        assert _text(row) == ('Bridge Subproperty of has component (brg-robots) , '
                              'stated by the bridge brg-bridge')
        assert '<a href="/entity/brg-robots/hasComponent">has component</a>' in row
        assert '<a href="/ontology/brg-bridge#statement-hasPart-rob-hasComponent"' in row
        assert 'id="class-hierarchy"' not in main

    def test_the_page_of_a_target_states_nothing_of_the_bridge(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/brg-robots/Manipulator')
        assert 'class-bridge' not in main and 'brg-bridge' not in main


@pytest.mark.integration
class TestBridgePage:

    def test_the_header_names_the_ontologies_of_the_bridge(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/brg-bridge')
        assert '<h1 class="mb-1">Bridge to the robot ontologies</h1>' in main
        header = _text(_section(main, '<header', '</header>'))
        assert 'Relations of the bodies to robot terms.' in header and 'version 0.1.0' in header
        assert 'Relates terms of: brg-systems' in header
        # The ontology of the parts has no row and no hosted term, so its IRI is named
        assert 'To terms of: brg-robots , http://robots.example/parts' in header
        assert ('<a href="/ontology/brg-robots" class="font-monospace" title="Title of brg-robots">'
                'brg-robots</a>') in main
        assert 'No ontology of the collection imports this bridge.' in _text(main)
        assert ('href="/ontology/brg-bridge?view=standard" class="btn btn-sm btn-outline-secondary">'
                'Schema view</a>') in main

    def test_the_stated_relations_have_their_rationales_and_sources(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/brg-bridge')
        stated = _section(main, 'id="stated"', '</section>')
        assert 'Stated relations <span class="fs-6 fw-normal text-body-secondary">3</span>' in stated
        rows = re.findall(r'<li id="([^"]+)"[^>]*>(.*?)</li>', stated, re.S)
        assert [anchor for anchor, _ in rows] == ['statement-Arm-parts-Device', 'statement-Arm-rob-Manipulator',
                                                 'statement-hasPart-rob-hasComponent']
        manipulator = _text(rows[1][1])
        assert manipulator.startswith('arm brg-core subclass of Manipulator brg-robots '
                                      'An arm moves things, as a manipulator does.')
        assert manipulator.endswith('Sources: brg-core , brg-robots , bridge-upper (not hosted), doi:10.1000/arm')
        assert '<a href="/entity/brg-core/Arm" class="fw-semibold">arm</a>' in rows[1][1]
        assert '<a href="/entity/brg-robots/Manipulator" class="fw-semibold">Manipulator</a>' in rows[1][1]
        assert '<a href="https://doi.org/10.1000/arm" rel="noopener">doi:10.1000/arm</a>' in rows[1][1]
        assert ('<span class="font-monospace" title="https://example.org/brg/bridge-upper">bridge-upper</span> '
                '(not hosted)') in rows[1][1]
        # A relation without a rationale has its terms alone
        assert _text(rows[0][1]) == 'arm brg-core subclass of parts:Device'
        assert _text(rows[2][1]) == 'has part brg-core subproperty of has component brg-robots'

    def test_the_considered_relations_stand_apart(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/brg-bridge')
        considered = _section(main, 'id="considered"', '</section>')
        assert 'Considered and not stated <span class="fs-6 fw-normal text-body-secondary">1</span>' in considered
        rows = re.findall(r'<li id="([^"]+)"[^>]*>(.*?)</li>', considered, re.S)
        assert [anchor for anchor, _ in rows] == ['statement-Arm-rob-Robot']
        assert _text(rows[0][1]) == ('arm brg-core no relation stated to Robot brg-robots '
                                     'A robot is an agent, and an arm alone is none.')
        index = _text(_section(main, '<nav class="component-index', '</nav>'))
        assert index == 'Stated relations 3 Considered and not stated 1'

    def test_the_schema_view_is_the_generic_page(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/brg-bridge?view=standard')
        assert 'bridge-statements' not in main and 'No ontology of the collection imports this bridge.' not in main

    def test_a_semantic_client_receives_the_document(self, logged_in_client, collection):
        response = logged_in_client.get('/ontology/brg-bridge', headers={'Accept': 'text/turtle'})
        assert response.status_code == 200 and response.mimetype == 'text/turtle'
        assert 'bridgesSource' in response.get_data(as_text=True)

    def test_the_page_answers_a_client_without_a_login_as_the_page_of_a_module_does(self, client, collection):
        module, bridge = (client.get(path, headers=HTML).status_code
                          for path in ('/ontology/brg-core', '/ontology/brg-bridge'))
        assert module == bridge

    def test_a_module_keeps_its_page(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/brg-core')
        assert 'This ontology defines 3 classes and 1 relation.' in _text(main)
        assert 'bridge-statements' not in main and 'brg-bridge' not in main


@pytest.mark.integration
class TestCollectionPage:

    def test_the_page_of_the_collection_has_a_card_for_the_bridge(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}')
        bridges = _section(main, 'id="bridges"', '</section>')
        assert '<a href="/ontology/brg-bridge" class="stretched-link">Bridge to the robot ontologies</a>' in bridges
        text = _text(bridges)
        assert 'brg-bridge · 0.1.0' in text and 'Relations of the bodies to robot terms.' in text
        assert 'A second sentence.' not in text
        assert '3 stated relations · 1 considered and not stated' in text

    def test_the_bridge_is_no_module_and_no_ontology_outside_the_imports(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}')
        assert 'id="module-brg-core"' in main and 'id="module-brg-bridge"' not in main
        assert 'id="other-ontologies"' not in main
        assert '1 module · 3 classes' in _text(main[:main.index('id="modules"')])

    def test_the_graph_page_draws_the_classes_of_the_modules(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}/graph?modules=brg-core')
        assert 'data-card="Arm"' in main and 'Manipulator' not in main
