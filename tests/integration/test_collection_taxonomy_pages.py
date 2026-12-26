"""The pages of a collection that declares categories, end to end on the test
app: the landing page of the collection, the page of an ontology by category
with its Schema view, the pages of a class, an individual and a relation, and
the redirect of an earlier entity page (web/collection_taxonomy.py,
web/term_categories.py, services/term_redirects.py).

A small collection is imported through services.external_collection, which
stores a normalised Turtle. Its collection ontology has the IRI that
config/collections.yaml names for the collection physical-systems, and its
reference document is a row of the collection hub.
"""

import re
from html import unescape

import pytest
from sqlalchemy import select

from services import collections as coll
from services import external_collection as ec

HTML = {'Accept': 'text/html', 'User-Agent': 'Mozilla/5.0'}
KEY = 'physical-systems'
BASE = 'https://example.org/tax/'
NS = 'https://ontserve.example/ontology/'
NAMES = ('tax-reference', 'tax-core', 'tax-cases', 'tax-systems', 'tax-draft', 'tax-shared')
PREFIXES = '''@prefix t: <https://example.org/tax/terms#> .
@prefix ref: <https://example.org/tax/reference#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix obo: <http://purl.obolibrary.org/obo/> .
'''
REFERENCE = '''<https://example.org/tax/reference> a owl:Ontology ; rdfs:label "Reference ontology"@en .
ref:Continuant a owl:Class ; rdfs:label "continuant"@en .
ref:Content a owl:Class ; rdfs:label "content"@en .
'''
CORE = '''<https://example.org/tax/core> a owl:Ontology ; owl:imports <https://example.org/tax/reference> ;
    rdfs:label "Core module"@en ; owl:versionInfo "1.0.0" ; dct:subject t:Body ;
    rdfs:comment "The bodies of a robot. A second sentence."@en .
t:Body a owl:Class ; rdfs:label "body"@en ; rdfs:subClassOf ref:Continuant ; obo:IAO_0000115 "A body of a robot."@en .
t:Arm a owl:Class ; rdfs:label "arm"@en ; rdfs:subClassOf t:Body .
t:Tool a owl:Class ; rdfs:label "tool"@en ; rdfs:subClassOf t:Body .
t:Sensor a owl:Class ; rdfs:label "sensor"@en ; rdfs:subClassOf t:Body .
t:Gripper a owl:Class ; rdfs:label "gripper"@en ; rdfs:subClassOf t:Arm, t:Tool .
t:Record a owl:Class ; rdfs:label "record"@en ; rdfs:subClassOf ref:Content ;
    rdfs:comment "A record of an observation."@en .
t:about a owl:ObjectProperty ; rdfs:label "about"@en .
t:describes a owl:ObjectProperty ; rdfs:label "describes"@en ; rdfs:subPropertyOf t:about ;
    rdfs:domain [ a owl:Class ; owl:unionOf ( t:Record t:Arm ) ] ; rdfs:range t:Body ;
    obo:IAO_0000115 "A record or an arm describes a body."@en ; rdfs:comment "A comment on the relation."@en .
t:mass a owl:DatatypeProperty ; rdfs:label "mass"@en ; rdfs:domain t:Body ; rdfs:range xsd:double .
'''
CASES = '''<https://example.org/tax/cases> a owl:Ontology ; owl:imports <https://example.org/tax/core> ;
    rdfs:label "Recorded cases"@en ; owl:versionInfo "0.2.0" ; t:about t:left .
t:Trial a owl:Class ; rdfs:label "trial"@en ; rdfs:subClassOf t:Record .
t:left a owl:NamedIndividual, t:Arm ; rdfs:label "left arm"@en .
t:grip a owl:NamedIndividual, t:Gripper ; rdfs:label "LeRobot grip"@en ; t:about t:left .
''' + ''.join(f't:r{n} a owl:NamedIndividual, t:Record ; rdfs:label "record {n}"@en .\n' for n in range(1, 9))
DRAFT = '''<https://example.org/tax/draft> a owl:Ontology ; rdfs:label "Sketches"@en ; owl:versionInfo "0.1.0-draft" .
t:Sketch a owl:Class ; rdfs:label "sketch"@en ; rdfs:subClassOf t:Record .
'''
# The collection ontology writes the import of the core before that of the
# cases. The stored Turtle lists them by IRI, and the stated positions remain.
SYSTEMS = '''@prefix c: <{iri}#> .
<{iri}> a owl:Ontology ; owl:imports <https://example.org/tax/core>, <https://example.org/tax/cases> ;
    rdfs:label "Example systems"@en ; owl:versionInfo "0.3.0" ; dct:subject c:scheme .
<https://example.org/tax/core> c:moduleOrder 1 .
<https://example.org/tax/cases> c:moduleOrder 2 .
c:scheme a skos:ConceptScheme ; rdfs:label "Term categories"@en ; rdfs:comment "The categories of the terms."@en .
c:physical a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Physical formulation"@en ;
    c:categoryOrder 1 ; c:anchorClass ref:Continuant .
c:information a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Information formulation"@en ;
    c:categoryOrder 2 ; c:anchorClass ref:Content .
c:material a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "M" ;
    rdfs:label "Material entities"@en ; c:categoryOrder 1 ; c:categoryColour "#1d3557" ; c:anchorClass t:Body .
c:instrument a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "I" ;
    rdfs:label "Instruments"@en ; c:categoryOrder 2 ; c:anchorClass t:Tool, t:Sensor .
c:record a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:information ; skos:notation "Rc" ;
    rdfs:label "Records"@en ; c:categoryOrder 3 ; c:anchorClass ref:Content .
'''
SOURCES = {'tax-reference': REFERENCE, 'tax-core': CORE, 'tax-cases': CASES, 'tax-draft': DRAFT}


def _manifest(collection, category, names):
    return ec.parse_manifest({
        'category': category, 'collection': collection, 'retrieved': '2026-11-23',
        'ontologies': [{'name': name, 'files': [{'path': f'{name}.ttl', 'format': 'turtle'}],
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
    """Include shared classes with and without an available embedding."""
    from web.models import db, Ontology, OntologyEntity
    src, stored = tmp_path_factory.mktemp('tax-sources'), tmp_path_factory.mktemp('tax-ontologies')
    iri = coll.get_config().get(KEY).collection_ontology
    for name, body in {**SOURCES, 'tax-systems': SYSTEMS.format(iri=iri)}.items():
        (src / f'{name}.ttl').write_text(PREFIXES + body, encoding='utf-8')
    with app.app_context():
        _remove_rows()
        results = ec.import_collection(db.session, _manifest('hub', 'Foundation', ['tax-reference']),
                                       src, stored, NS, report=lambda line: None)
        results += ec.import_collection(
            db.session, _manifest(KEY, 'Physical Systems', ['tax-core', 'tax-cases', 'tax-systems', 'tax-draft']),
            src, stored, NS, report=lambda line: None)
        shared = Ontology(name='tax-shared', base_uri=BASE + 'shared', ontology_type='base',
                          source_system='external', meta_data={'collection': 'shared'})
        db.session.add(shared)
        db.session.flush()
        for label, embedding in [('Thing', [0.1] * 384), ('Unembedded', None)]:
            uri = BASE + 'shared#' + label
            db.session.add(OntologyEntity(ontology_id=shared.id, entity_type='class', uri=uri, label=label,
                                         embedding=embedding,
                                         content_hash=OntologyEntity.compute_content_hash(uri, label, None)))
        db.session.commit()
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


@pytest.mark.integration
class TestCollectionPage:

    def test_the_import_stores_every_ontology(self, collection):
        assert all(result['ok'] for result in collection.values()), collection
        assert set(collection) == set(NAMES) - {'tax-shared'}

    def test_the_modules_stand_in_the_stated_order(self, app, logged_in_client, collection):
        from web.models import db, Ontology
        with app.app_context():
            stored = db.session.execute(select(Ontology).where(Ontology.name == 'tax-systems')).scalar_one()
            text = stored.current_content
        # The stored text names the cases before the core
        assert text.index('<https://example.org/tax/cases>') < text.index('<https://example.org/tax/core>')
        main = _main(logged_in_client, f'/collections/{KEY}')
        assert main.index('id="module-tax-core"') < main.index('id="module-tax-cases"')
        assert 'id="module-tax-systems"' not in main and 'id="module-tax-reference"' not in main
        modules = _section(main, 'id="modules"', '</section>')
        assert '<a href="/ontology/tax-systems" class="font-monospace">tax-systems</a> imports these modules ' \
               'and states their order.' in modules
        assert '<a href="/ontology/tax-core" class="stretched-link">Core module</a>' in modules
        assert 'tax-core &middot; 1.0.0' in modules and 'The bodies of a robot.' in modules
        assert 'A second sentence.' not in modules

    def test_the_header_counts_the_modules_and_names_the_other_collections(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}')
        header = _text(main[:main.index('id="modules"')])
        assert '2 modules · 7 classes' in header
        assert 'imports from BFO Hub' in header and 'uses Robotics and Automation' in header
        assert '<a href="/collections/hub">BFO Hub</a>' in main

    def test_a_module_card_counts_its_terms_by_category(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}')
        core = _section(main, 'id="module-tax-core"', 'id="module-tax-cases"')
        assert 'href="/ontology/tax-core#category-m" class="chip" title="Material entities, 2 classes"' in core
        assert 'href="/ontology/tax-core#category-i" class="chip" title="Instruments, 3 classes"' in core
        assert '6 classes · 3 relations' in _text(core)
        cases = _section(main, 'id="module-tax-cases"', '</section>')
        assert 'title="Records, 1 class · 8 individuals"' in cases
        assert '1 class · 10 individuals' in _text(cases)

    def test_the_categories_stand_under_their_formulations(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}')
        categories = _section(main, 'id="categories"', '</section>')
        assert 'The categories of the terms.' in categories
        assert categories.index('id="formulation-physical"') < categories.index('id="formulation-information"')
        text = _text(categories)
        assert 'Physical formulation 5 classes' in text and 'Information formulation 2 classes' in text
        assert 'Classes under body' in text and 'Classes under sensor or tool' in text
        # An anchor class of a reference ontology names that ontology
        assert 'Classes under content tax-reference' in text
        assert '<a href="/entity/tax-core/Body">body</a>' in categories
        assert '<a href="/entity/tax-reference/Content">content</a>' in categories
        assert '<a href="/ontology/tax-systems#category-rc" class="stretched-link">Records</a>' in categories
        assert 'style="background: #1d3557; border-color: #1d3557; color: #ffffff;"' in categories

    def test_an_ontology_outside_the_imports_is_listed_apart(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}')
        others = main[main.index('id="other-ontologies"'):]
        assert 'Ontologies outside the imports' in others and '<a href="/ontology/tax-draft">tax-draft</a>' in others
        assert '<span class="chip">Draft</span>' in others

    def test_the_collection_is_private(self, client, collection):
        response = client.get(f'/collections/{KEY}')
        assert response.status_code == 302 and response.headers['Location'].startswith('/auth/login?next=')


@pytest.mark.integration
class TestOntologyPage:

    def test_the_page_of_a_module_lists_its_terms_by_category(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/tax-core')
        assert '<h1 class="mb-1">Core module</h1>' in main
        text = _text(main)
        assert 'This ontology defines 6 classes and 3 relations.' in text
        assert 'Reference ontologies: tax-reference' in text and 'Imported by: tax-cases , tax-systems' in text
        for anchor in ('formulation-physical', 'category-m', 'category-i', 'formulation-information', 'category-rc'):
            assert f'id="{anchor}"' in main, anchor
        assert 'id="category-other"' not in main
        material = _section(main, 'id="category-m"', '</section>')
        assert '<a href="/entity/tax-core/Body" class="fw-semibold">body</a>' in material
        assert 'A body of a robot.' in material and 'Classes under' in material
        # The gripper stands under the tool, the anchor of its category
        instruments = _text(_section(main, 'id="category-i"', '</section>'))
        assert instruments.index('tool') < instruments.index('gripper') and 'also under arm' in instruments
        assert 'sensor under body' in instruments

    def test_the_relations_of_a_module(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/tax-core')
        relations = main[main.index('id="relations"'):]
        text = _text(relations)
        assert 'Object properties 2' in text and 'Data properties 1' in text
        assert 'describes domain arm or record · range body · subproperty of about' in text
        assert 'A record or an arm describes a body.' in text
        assert 'mass domain body · range xsd:double' in text
        assert '<a href="/entity/tax-core/describes" class="fw-semibold">describes</a>' in relations

    def test_the_page_of_the_cases_lists_individuals_under_their_classes(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/tax-cases')
        text = _text(main)
        assert 'This ontology defines 1 class and declares 10 individuals of the classes below.' in text
        assert 'Imports: tax-core' in text
        records = _section(main, 'id="category-rc"', '</section>')
        # The class of another ontology names that ontology
        assert '<span class="small font-monospace text-body-secondary">tax-core</span>' in records
        assert '8 individuals' in _text(records) and 'and 2 more' in _text(records)
        assert '<a href="/entity/tax-cases/r1">record 1</a>' in records
        assert '<a href="/entity/tax-core/Record#class-instances">and 2 more</a>' in records

    def test_the_schema_view_is_the_generic_page(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/tax-core')
        assert 'href="/ontology/tax-core?view=standard" class="btn btn-sm btn-outline-secondary">Schema view</a>' in main
        schema = _main(logged_in_client, '/ontology/tax-core?view=standard')
        assert 'id="category-m"' not in schema and 'tax-core' in schema

    def test_the_page_of_the_collection_ontology_lists_the_classes_of_its_modules(self, logged_in_client, collection):
        main = _main(logged_in_client, '/ontology/tax-systems')
        text = _text(main)
        assert 'The 7 classes of the modules that this ontology imports.' in text
        assert 'Imports: tax-core › tax-cases' in text
        records = _text(_section(main, 'id="category-rc"', '</section>'))
        assert 'record tax-core' in records and 'trial tax-cases' in records


@pytest.mark.integration
class TestTermPages:

    def test_the_page_of_a_class_names_its_category(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/tax-core/Gripper')
        assert '</i> Class Hierarchy</h6>' in main
        assert '<a href="/ontology/tax-core#category-i"' in main
        assert 'title="Category of the term in Physical Systems"' in main
        assert 'Instruments' in _text(main)
        assert '/resolve/embedding' not in main

    def test_the_page_of_a_relation_reads_the_relation_from_the_index(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/tax-core/describes')
        text = _text(main)
        assert 'A record or an arm describes a body.' in text and 'A comment on the relation.' in text
        assert text.index('A record or an arm describes a body.') < text.index('A comment on the relation.')
        assert 'Subproperty of about' in text and 'Domain arm , record' in text and 'Range body' in text
        assert '<a href="/entity/tax-core/Arm">arm</a>' in main and '<a href="/entity/tax-core/about">about</a>' in main
        assert '</i> Class Hierarchy</h6>' not in main

    def test_a_statement_of_the_header_links_the_page_of_the_ontology(self, logged_in_client, collection):
        main = _main(logged_in_client, '/entity/tax-cases/left')
        referenced = main[main.index('Referenced by'):]
        assert 'Statements of this ontology that have this individual as their object.' in referenced
        assert '<a href="/ontology/tax-cases" class="font-monospace">tax-cases</a>' in referenced
        # A label is shown as it is written, with no space before a capital letter within a word
        assert '<a href="/entity/tax-cases/grip">LeRobot grip</a>' in referenced
        assert 'href="/entity/tax-cases/cases"' not in main

    def test_a_collection_with_embeddings_offers_the_embedding(self, client, collection):
        main = _main(client, '/entity/tax-shared/Thing')
        assert '/resolve/embedding?uri=' in main
        assert '/resolve/embedding' not in _main(client, '/entity/tax-shared/Unembedded')

    def test_entity_formats_are_together_in_the_sidebar(self, client, collection):
        main = _main(client, '/entity/tax-shared/Thing')
        body, sidebar = main.split('id="entityDownloads"', 1)
        assert 'id="ttlCollapse"' not in main and 'id="ttlCopyBtn"' not in main
        assert 'data-action="download"' not in body and 'id="entityTurtle"' in sidebar
        for label in ('Turtle (TTL)', 'JSON', 'Embedding (CSV)'):
            assert sidebar.count(f'aria-label="Download {label}"') == 1
            assert sidebar.count(f'aria-label="Preview {label}"') == 1


@pytest.mark.integration
@pytest.mark.physical_files
class TestEarlierPages:

    def test_the_page_of_a_moved_term_redirects(self, client, collection):
        response = client.get('/entity/physical-core/Joint')
        assert response.status_code == 301
        assert response.headers['Location'].endswith('/entity/physical-domain/Joint')
        response = client.get('/entity/joint-range/range')
        assert response.status_code == 301 and response.headers['Location'].endswith('/entity/physical-domain/usesRange')

    def test_a_retired_term_has_no_page(self, client, collection):
        assert client.get('/entity/physical-catalog/CaseBaseEntry').status_code == 410
