"""The graph page of a collection that declares categories, end to end on the
test app (web/main_routes.collection_graph, web/collection_graph.py,
collection_graph.html).

A small collection is imported through services.external_collection, as in
test_collection_taxonomy_pages. Its collection ontology has the IRI that
config/collections.yaml names for the collection physical-systems, and its
reference document is a row of the collection hub. The module ``graph-body``
is imported twice, so that it has a version before its current one. The
ontologies have other names than the modules of the view that the
configuration declares, so the page without a parameter draws the first
module, and the tests of a declared view replace the configuration.
"""

import re
from dataclasses import replace
from html import unescape
from xml.etree import ElementTree

import pytest
from sqlalchemy import select

from services import collections as coll
from services import external_collection as ec

HTML = {'Accept': 'text/html', 'User-Agent': 'Mozilla/5.0'}
KEY = 'physical-systems'
PAGE = f'/collections/{KEY}/graph'
NS = 'https://ontserve.example/ontology/'
NAMES = ('graph-reference', 'graph-body', 'graph-papers', 'graph-systems', 'graph-draft')
PREFIXES = '''@prefix t: <https://example.org/graph/terms#> .
@prefix ref: <https://example.org/graph/reference#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix obo: <http://purl.obolibrary.org/obo/> .
'''
PART_OF, HAS_PART = 'obo:BFO_0000176', 'obo:BFO_0000178'


def some(prop, cls):
    return f'[ a owl:Restriction ; owl:onProperty {prop} ; owl:someValuesFrom {cls} ]'


REFERENCE = '''<https://example.org/graph/reference> a owl:Ontology ; rdfs:label "Reference ontology"@en .
ref:Continuant a owl:Class ; rdfs:label "continuant"@en .
ref:Body a owl:Class ; rdfs:label "body"@en ; rdfs:subClassOf ref:Continuant .
ref:Quality a owl:Class ; rdfs:label "quality"@en ; rdfs:subClassOf ref:Continuant .
ref:Content a owl:Class ; rdfs:label "content"@en .
ref:Spec a owl:Class ; rdfs:label "specification"@en ; rdfs:subClassOf ref:Content .
obo:BFO_0000176 a owl:ObjectProperty ; rdfs:label "part of"@en .
obo:BFO_0000178 a owl:ObjectProperty ; rdfs:label "has part"@en .
ref:inheresIn a owl:ObjectProperty ; rdfs:label "inheres in"@en .
ref:describes a owl:ObjectProperty ; rdfs:label "describes"@en .
'''
BODY_HEADER = '''<https://example.org/graph/body> a owl:Ontology ; owl:imports <https://example.org/graph/reference> ;
    rdfs:label "Body module"@en ; owl:versionInfo "{version}" .
'''
BODY_FIRST = f'''
t:Arm a owl:Class ; rdfs:label "arm"@en ; obo:IAO_0000115 "An arm of a robot. It has joints."@en ;
    obo:IAO_0000119 "URDF robot element"@en ;
    rdfs:subClassOf ref:Body, {some(HAS_PART, 't:Joint')} .
t:Joint a owl:Class ; rdfs:label "joint"@en ; rdfs:subClassOf ref:Body, {some(PART_OF, 't:Arm')} .
t:Angle a owl:Class ; rdfs:label "angle"@en ; rdfs:subClassOf ref:Quality, {some('ref:inheresIn', 't:Joint')} .
t:loose a owl:ObjectProperty ; rdfs:label "loose"@en ; rdfs:range t:Arm .
'''
BODY_SECOND = BODY_FIRST + '''
t:Hinge a owl:Class ; rdfs:label "hinge"@en ; rdfs:subClassOf t:Joint .
t:serial a owl:DatatypeProperty ; rdfs:label "serial"@en ; rdfs:domain t:Arm ; rdfs:range xsd:string .
'''
PAPERS = f'''<https://example.org/graph/papers> a owl:Ontology ; owl:imports <https://example.org/graph/body> ;
    rdfs:label "Papers module"@en ; owl:versionInfo "0.3.0" .
t:ArmSheet a owl:Class ; rdfs:label "arm sheet"@en ; rdfs:subClassOf ref:Spec, {some('ref:describes', 't:Arm')} .
t:PartSheet a owl:Class ; rdfs:label "part sheet"@en ; rdfs:subClassOf ref:Spec, {some('ref:describes', 'ref:Body')} .
'''
DRAFT = '''<https://example.org/graph/draft> a owl:Ontology ; rdfs:label "Sketches"@en ; owl:versionInfo "0.1.0-draft" .
t:Sketch a owl:Class ; rdfs:label "sketch"@en ; rdfs:subClassOf ref:Spec .
'''
SYSTEMS = '''@prefix c: <{iri}#> .
<{iri}> a owl:Ontology ; owl:imports <https://example.org/graph/body>, <https://example.org/graph/papers> ;
    rdfs:label "Example systems"@en ; owl:versionInfo "0.3.0" ; dct:subject c:scheme .
<https://example.org/graph/body> c:moduleOrder 1 .
<https://example.org/graph/papers> c:moduleOrder 2 .
c:scheme a skos:ConceptScheme ; rdfs:label "Term categories"@en .
c:physical a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Physical formulation"@en ;
    c:categoryOrder 1 ; c:anchorClass ref:Continuant .
c:information a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Information formulation"@en ;
    c:categoryOrder 2 ; c:anchorClass ref:Content .
c:material a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "M" ;
    rdfs:label "Material entities"@en ; c:categoryOrder 1 ; c:categoryColour "#0d6efd" ; c:anchorClass ref:Body .
c:quality a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "Q" ;
    rdfs:label "Qualities"@en ; c:categoryOrder 2 ; c:anchorClass ref:Quality .
c:description a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:information ; skos:notation "D" ;
    rdfs:label "Descriptions"@en ; c:categoryOrder 3 ; c:anchorClass ref:Spec .
'''


def _manifest(collection, category, names):
    return ec.parse_manifest({
        'category': category, 'collection': collection, 'retrieved': '2026-11-24',
        'ontologies': [{'name': name, 'files': [{'path': f'{name}.ttl', 'format': 'turtle'}],
                        'credit': {'title': name, 'creators': ['Ada Lovelace'], 'license': 'CC-BY-4.0',
                                   'origin': 'project-authored'}} for name in names]})


def _remove_rows():
    from web.class_hierarchy_display import _current_family
    from web.models import db, Ontology
    for row in db.session.execute(select(Ontology).where(Ontology.name.in_(NAMES))).scalars().all():
        db.session.delete(row)
    db.session.commit()
    # The index of a family is kept by the identifiers of its versions, which a database can give again
    _current_family.cache_clear()


@pytest.fixture(scope='module')
def collection(app, tmp_path_factory):
    """The collection imported once for the module. The second import of the
    body gives it a current version with two more terms."""
    from web.models import db
    src, stored = tmp_path_factory.mktemp('graph-sources'), tmp_path_factory.mktemp('graph-ontologies')
    iri = coll.get_config().get(KEY).collection_ontology
    sources = {'graph-reference': REFERENCE, 'graph-body': BODY_HEADER.format(version='1.0.0') + BODY_FIRST,
               'graph-papers': PAPERS, 'graph-draft': DRAFT, 'graph-systems': SYSTEMS.format(iri=iri)}
    for name, body in sources.items():
        (src / f'{name}.ttl').write_text(PREFIXES + body, encoding='utf-8')
    members = ['graph-body', 'graph-papers', 'graph-systems', 'graph-draft']
    with app.app_context():
        _remove_rows()
        results = ec.import_collection(db.session, _manifest('hub', 'Foundation', ['graph-reference']),
                                       src, stored, NS, report=lambda line: None)
        results += ec.import_collection(db.session, _manifest(KEY, 'Physical Systems', members),
                                        src, stored, NS, report=lambda line: None)
        (src / 'graph-body.ttl').write_text(PREFIXES + BODY_HEADER.format(version='1.1.0') + BODY_SECOND,
                                            encoding='utf-8')
        again = ec.import_collection(db.session, _manifest(KEY, 'Physical Systems', ['graph-body']),
                                     src, stored, NS, report=lambda line: None)
        db.session.commit()
    yield {'first': {result['name']: result for result in results}, 'again': again}
    with app.app_context():
        _remove_rows()


@pytest.fixture()
def declared(monkeypatch):
    """A configuration in which the collection declares three views, one of them without a stored module."""
    config = coll.get_config()
    views = (coll.GraphView(key='parts', title='Parts and their sheets', modules=('graph-body', 'graph-papers'),
                            categories=('M', 'D')),
             coll.GraphView(key='qualities', title='Qualities of a joint', modules=('graph-body',), categories=('Q',)),
             coll.GraphView(key='absent', title='Absent modules', modules=('graph-nowhere',)))
    changed = replace(config, collections=tuple(
        replace(c, graph_views=views, graph_source_tags=('URDF', 'MJCF')) if c.key == KEY else c
        for c in config.collections))
    monkeypatch.setattr(coll, 'get_config', lambda path=None: changed)
    return changed


def _main(client, path):
    response = client.get(path, headers=HTML)
    assert response.status_code == 200, path
    html = response.get_data(as_text=True)
    return html[html.index('<main'):html.index('</main>')]


def _text(html):
    """The text of a part of a page, with its white space collapsed."""
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', html)).split())


def _drawing(main):
    """The SVG of the page as a parsed element."""
    start = main.index('<svg class="cg-graph"')
    return ElementTree.fromstring(main[start:main.index('</svg>', start) + len('</svg>')])


def _cards(main):
    return re.findall(r'data-card="([^"]+)"', main)


@pytest.mark.integration
class TestGraphPage:

    def test_the_import_stores_two_versions_of_the_body(self, app, collection):
        from web.models import db, Ontology, OntologyVersion
        assert all(result['ok'] for result in collection['first'].values()), collection
        assert all(result['ok'] for result in collection['again']), collection
        with app.app_context():
            numbers = db.session.execute(
                select(OntologyVersion.version_number, OntologyVersion.is_current)
                .join(Ontology, OntologyVersion.ontology_id == Ontology.id)
                .where(Ontology.name == 'graph-body').order_by(OntologyVersion.version_number)).all()
        assert [tuple(row) for row in numbers] == [(1, False), (2, True)]

    def test_without_a_stored_view_the_page_draws_the_first_module(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE)
        text = _text(main)
        assert '<h1 class="mb-1">Classes of Body module</h1>' in main
        assert 'Body module 1.1.0, in every category' in text
        assert '<a href="/ontology/graph-body">Body module</a>' in main
        assert sorted(_cards(main)) == ['Angle', 'Arm', 'Hinge', 'Joint']
        # No view of config/collections.yaml names a stored module, so the page offers the choice
        assert 'aria-label="Views"' not in main
        assert '<details class="mb-4 cg-choice" open>' in main
        assert 'name="modules" value="graph-body" id="choice-module-graph-body" checked>' in main
        assert 'name="modules" value="graph-papers" id="choice-module-graph-papers">' in main
        assert 'name="modules" value="graph-draft" id="choice-module-graph-draft">' in main
        assert 'value="graph-systems"' not in main and 'value="graph-reference"' not in main
        assert main.count('name="categories"') == 3 and main.count('name="categories" value="') == 3
        assert 'name="compare" value="previous" id="choice-compare">' in main

    def test_the_drawing_is_well_formed_and_links_the_page_of_each_class(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE)
        drawing = _drawing(main)
        cards = drawing.findall('a')
        assert [card.get('data-card') for card in cards] == ['Angle', 'Arm', 'Hinge', 'Joint']
        assert [card.get('href') for card in cards] == [f'/entity/graph-body/{name}'
                                                         for name in ('Angle', 'Arm', 'Hinge', 'Joint')]
        arm = cards[1]
        assert arm.find('title').text == 'arm: An arm of a robot.'
        assert [' '.join(''.join(row.itertext()).split()) for row in arm.findall("text[@class='cg-row']")] == [
            'subclass of body (graph-reference)', 'has part some joint', 'serial → xsd:string']
        lines = drawing.find("g[@class='cg-lines']").findall('g')
        assert sorted((line.get('data-source'), line.get('data-target')) for line in lines) == [
            ('Angle', 'Joint'), ('Arm', 'Joint'), ('Joint', 'Arm')]
        assert all(len(line.find('polyline').get('points').split()) in (4, 6) for line in lines)
        assert (drawing.get('width'), drawing.get('height')) == tuple(drawing.get('viewBox').split()[2:])
        assert [text.text for text in drawing.findall("text[@class='cg-category']")] == ['Material entities',
                                                                                          'Qualities']
        assert 'The bands are the classes of the category Material entities' in _text(main)
        assert 'css/collection_graph.css' in logged_in_client.get(PAGE, headers=HTML).get_data(as_text=True)

    def test_the_static_files_of_the_page(self, client):
        for path in ('/static/css/collection_graph.css', '/static/js/collection_graph.js'):
            assert client.get(path).status_code == 200, path

    def test_the_modules_and_the_categories_of_a_request(self, logged_in_client, collection):
        main = _main(logged_in_client, f'{PAGE}?modules=graph-body,graph-papers&categories=M&categories=D')
        text = _text(main)
        assert '<h1 class="mb-1">Classes of Body module and Papers module</h1>' in main
        assert 'Papers module 0.3.0, in the categories Material entities and Descriptions' in text
        assert sorted(_cards(main)) == ['Arm', 'ArmSheet', 'Body', 'Hinge', 'Joint', 'PartSheet']
        # The body of the reference document is a class of another ontology with a page of its own
        assert '<a class="cg-card cg-foreign" data-card="Body" href="/entity/graph-reference/Body">' in main
        assert 'A class of another ontology that a row names' in text
        assert 'The classes of other ontologies are in one band' in text
        assert 'name="categories" value="Q" id="choice-category-2">' in main
        assert 'name="categories" value="M" id="choice-category-1" checked>' in main
        outside = main[main.index('id="outside"'):]
        assert 'Each restriction of the classes of the view has this form.' in _text(outside)
        assert re.search(r'<td>loose</td><td>no named class</td><td>arm</td><td><a href="/ontology/graph-body"',
                         outside)
        assert '<td>Qualities</td><td class="text-end">1</td><td>angle</td>' in outside

    def test_a_view_of_one_module_names_the_ontology_of_a_class_of_another(self, logged_in_client, collection):
        main = _main(logged_in_client, f'{PAGE}?modules=graph-papers')
        assert sorted(_cards(main)) == ['Arm', 'ArmSheet', 'Body', 'PartSheet']
        assert '<a class="cg-card cg-foreign" data-card="Arm" href="/entity/graph-body/Arm">' in main
        rows = [' '.join(''.join(row.itertext()).split()) for row in _drawing(main).iter('text')
                if row.get('class') == 'cg-row']
        assert 'describes some arm (graph-body)' in rows and 'describes some body (graph-reference)' in rows

    def test_a_view_without_a_class(self, logged_in_client, collection):
        main = _main(logged_in_client, f'{PAGE}?modules=graph-body&categories=D')
        assert '<p class="mb-4">The module defines no class in this category.</p>' in main
        assert '<svg class="cg-graph"' not in main and 'class="cg-legend"' not in main
        assert 'The module defines these classes, which the view does not draw.' in main

    def test_unknown_names_have_no_page(self, logged_in_client, collection):
        for query in ('?modules=graph-nowhere', '?categories=Zz', '?view=nowhere', '?modules=graph-systems'):
            assert logged_in_client.get(PAGE + query, headers=HTML).status_code == 404, query
        assert logged_in_client.get('/collections/nowhere/graph', headers=HTML).status_code == 404
        # A collection without a collection ontology has no graph page
        assert logged_in_client.get('/collections/robotics/graph', headers=HTML).status_code == 404

    def test_the_page_of_a_private_collection_needs_a_login(self, client, collection):
        response = client.get(PAGE, headers=HTML)
        assert response.status_code == 302 and response.headers['Location'].startswith('/auth/login?next=')

    def test_the_collection_page_links_the_graph_page(self, logged_in_client, collection):
        main = _main(logged_in_client, f'/collections/{KEY}')
        assert f'&middot; <a href="{PAGE}">graph of the classes</a>' in main

    def test_the_page_belongs_to_the_collection_in_the_navbar(self, logged_in_client, collection):
        html = logged_in_client.get(PAGE, headers=HTML).get_data(as_text=True)
        nav = html[html.index('<ul class="navbar-nav me-auto">'):html.index('<main')]
        assert re.search(rf'href="/collections/{KEY}">\s*Physical Systems\s*</a>', nav)
        trail = html[html.index('<main'):html.index('<h1')]
        assert f'<a href="/collections/{KEY}">' in trail and 'Graph' in _text(trail)


@pytest.mark.integration
class TestDeclaredViews:

    def test_the_page_draws_the_first_declared_view(self, logged_in_client, collection, declared):
        main = _main(logged_in_client, PAGE)
        assert '<h1 class="mb-1">Parts and their sheets</h1>' in main
        assert sorted(_cards(main)) == ['Arm', 'ArmSheet', 'Body', 'Hinge', 'Joint', 'PartSheet']
        assert '<details class="mb-4 cg-choice">' in main
        start = main.index('aria-label="Views"')
        views = main[start:main.index('</nav>', start)]
        assert re.findall(r'href="([^"]+)" class="chip( active)?"', views) == [
            (f'{PAGE}?view=parts', ' active'), (f'{PAGE}?view=qualities', '')]
        # The page does not name the declared view that has no stored module
        assert 'Absent modules' not in main
        # A word of the definition source that the collection names is a tag of the card
        assert [text.text for text in _drawing(main).iter('text') if text.get('class') == 'cg-tagtext'] == ['URDF']
        assert 'One of the words URDF and MJCF, where the definition source of the class contains it.' in _text(main)

    def test_another_declared_view(self, logged_in_client, collection, declared):
        main = _main(logged_in_client, f'{PAGE}?view=qualities')
        assert '<h1 class="mb-1">Qualities of a joint</h1>' in main and _cards(main) == ['Angle']
        assert 'in the category Qualities' in _text(main)
        assert f'href="{PAGE}?view=qualities" class="chip active" aria-current="page"' in main

    def test_a_declared_view_without_a_stored_module_has_no_page(self, logged_in_client, collection, declared):
        assert logged_in_client.get(f'{PAGE}?view=absent', headers=HTML).status_code == 404

    def test_a_request_changes_the_modules_or_the_categories_of_a_view(self, logged_in_client, collection, declared):
        letters = _main(logged_in_client, f'{PAGE}?categories=Q')
        assert '<h1 class="mb-1">Classes of Body module and Papers module</h1>' in letters
        assert _cards(letters) == ['Angle']
        assert '<details class="mb-4 cg-choice" open>' in letters
        assert 'class="chip active"' not in letters and f'href="{PAGE}?view=parts" class="chip"' in letters
        both = _main(logged_in_client, f'{PAGE}?view=qualities&categories=M')
        assert '<h1 class="mb-1">Classes of Body module</h1>' in both
        assert sorted(_cards(both)) == ['Arm', 'Hinge', 'Joint']
        modules = _main(logged_in_client, f'{PAGE}?view=qualities&modules=graph-papers')
        assert sorted(_cards(modules)) == ['Arm', 'ArmSheet', 'Body', 'PartSheet']     # every category


@pytest.mark.integration
class TestMarksOfNewTerms:

    def test_the_page_marks_no_term_without_the_parameter(self, logged_in_client, collection):
        main = _main(logged_in_client, PAGE)
        assert not re.search(r'class="cg-(card|line|tag|tagtext|pill|mark)[^"]* cg-new"', main)
        assert 'name="compare" value="previous" id="choice-compare">' in main

    def test_the_terms_that_the_version_before_does_not_declare(self, logged_in_client, collection):
        main = _main(logged_in_client, f'{PAGE}?modules=graph-body,graph-papers&compare=previous')
        assert re.findall(r'<a class="cg-card cg-new" data-card="([^"]+)"', main) == ['Hinge']
        drawing = _drawing(main)
        arm = next(card for card in drawing.findall('a') if card.get('data-card') == 'Arm')
        marked = [text.text for text in arm.findall('text') if text.get('class') == 'cg-tagtext cg-new']
        assert marked == ['new']                # the data property of the second version, on the row of the arm
        legend = _text(main[main.index('class="cg-legend"'):main.index('<figure')])
        assert 'A term that Body module 1.1.0 declares and version 1.0.0 does not.' in legend
        assert 'Papers module' not in legend
        assert 'name="compare" value="previous" id="choice-compare" checked>' in main

    def test_a_term_that_the_version_before_declares_under_an_earlier_iri_has_no_mark(
            self, logged_in_client, collection, monkeypatch, tmp_path):
        # The table gives the hinge an earlier IRI, which the first version of the body declares
        terms = 'https://example.org/graph/terms#'
        table = tmp_path / 'map.tsv'
        table.write_text('earlier_iri\tiri\tkind\tearlier_module\tmodule\tchange\n'
                         f'{terms}Angle\t{terms}Hinge\tclass\tgraph-body\tgraph-body\trenamed\n', encoding='utf-8')
        config = coll.get_config()
        changed = replace(config, collections=tuple(
            replace(c, iri_map=str(table)) if c.key == KEY else c for c in config.collections))
        monkeypatch.setattr(coll, 'get_config', lambda path=None: changed)
        main = _main(logged_in_client, f'{PAGE}?modules=graph-body,graph-papers&compare=previous')
        assert not re.search(r'<a class="cg-card[^"]* cg-new"', main)
        # The data property of the second version keeps its mark
        assert len(re.findall(r'class="cg-tagtext cg-new"', main)) == 1
        assert 'A term that the version before declares under an earlier IRI has no mark.' in _text(main)

    def test_a_module_with_one_version_has_no_mark(self, logged_in_client, collection):
        main = _main(logged_in_client, f'{PAGE}?modules=graph-papers&compare=previous')
        assert not re.search(r'class="cg-(card|line|tag|tagtext|mark)[^"]* cg-new"', main)
        assert 'No module of the view has a stored version before its current one, so no term is marked.' in _text(main)
