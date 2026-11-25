"""Unit tests for web.collection_taxonomy: the views of a collection that
declares categories, built from an RDF index without a database.

The collection of the tests has a reference document, the modules ``core``
and ``cases``, a collection ontology that imports both, and a draft that the
collection ontology does not import. Its three categories stand under two
formulations, and the category of the instruments has two anchor classes.
"""

import pytest
from rdflib import Graph, RDF, URIRef

from web.class_hierarchy_display import Hierarchy
from web.collection_taxonomy import (counted, document_of, first_sentence, import_path, landing_view,
                                     ontology_view, relation_view, scheme_of, term_category)

BASE = 'https://example.org/'
T, REF = BASE + 'terms#', BASE + 'reference#'
PREFIXES = '''@prefix t: <https://example.org/terms#> .
@prefix c: <https://example.org/collection#> .
@prefix ref: <https://example.org/reference#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix obo: <http://purl.obolibrary.org/obo/> .
'''


def document(name, body, imports=(), header=''):
    listed = ''.join(f' ;\n    owl:imports <{BASE}{target}>' for target in imports)
    return name, BASE + name, f'{PREFIXES}<{BASE}{name}> a owl:Ontology{listed}{header} .\n{body}'


REFERENCE = document('reference', '''
    ref:Continuant a owl:Class ; rdfs:label "continuant" .
    ref:Content a owl:Class ; rdfs:label "content" .
''')
CORE = document('core', '''
    t:Body a owl:Class ; rdfs:label "body" ; rdfs:subClassOf ref:Continuant ;
        obo:IAO_0000115 "A body of a robot." ; rdfs:comment "A comment on the body." .
    t:Arm a owl:Class ; rdfs:label "arm" ; rdfs:subClassOf t:Body ; skos:definition "An arm of a robot." .
    t:Tool a owl:Class ; rdfs:label "tool" ; rdfs:subClassOf t:Body .
    t:Sensor a owl:Class ; rdfs:label "sensor" ; rdfs:subClassOf t:Body .
    t:Gripper a owl:Class ; rdfs:label "gripper" ; rdfs:subClassOf t:Arm, t:Tool .
    t:Record a owl:Class ; rdfs:label "record" ; rdfs:subClassOf ref:Content ;
        rdfs:comment "A record of an observation." .
    t:Stray a owl:Class ; rdfs:label "stray" .
    t:hasPart a owl:ObjectProperty ; rdfs:label "has part" ; rdfs:domain t:Body ; rdfs:range t:Body ;
        rdfs:comment "A body has a part." .
    t:about a owl:ObjectProperty ; rdfs:label "about" .
    t:describes a owl:ObjectProperty ; rdfs:label "describes" ; rdfs:subPropertyOf t:about ;
        rdfs:domain [ owl:unionOf ( t:Record t:Arm ) ] ; rdfs:range t:Body .
    t:mass a owl:DatatypeProperty ; rdfs:label "mass" ; rdfs:domain t:Body ; rdfs:range xsd:double .
    t:remark a owl:AnnotationProperty ; rdfs:label "remark" .
''', imports=('reference',), header=''' ;
    rdfs:label "Core module"@en ; rdfs:comment "The bodies of a robot, e.g. its arms. A second sentence."@en ;
    owl:versionInfo "1.0.0" ; dct:subject t:Body''')
CASES = document('cases', '''
    t:Trial a owl:Class ; rdfs:label "trial" ; rdfs:subClassOf t:Record .
    t:Probe a owl:Class ; rdfs:label "probe" ; rdfs:subClassOf t:Sensor .
    t:left a t:Arm, t:Body ; rdfs:label "left arm" .
    t:grip a t:Gripper, t:Record ; rdfs:label "grip" .
    t:odd a t:Unknown .
    t:thing a t:Stray .
''' + '\n'.join(f'    t:r{n} a t:Record ; rdfs:label "record {n}" .' for n in range(1, 9)),
                 imports=('core',), header=' ;\n    owl:versionInfo "0.2.0"')
DRAFT = document('draft', 't:Sketch a owl:Class ; rdfs:label "sketch" ; rdfs:subClassOf t:Record .',
                 header=' ;\n    rdfs:comment "A sketch of a module"@en ; owl:versionInfo "0.1.0-draft"')
SCHEME = '''
    c:scheme a skos:ConceptScheme ; rdfs:label "Term categories"@en ; rdfs:comment "The categories of the terms."@en .
    c:physical a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Physical formulation"@en ;
        rdfs:comment "What a robot is made of."@en ; c:categoryOrder 1 ; c:anchorClass ref:Continuant .
    c:information a skos:Concept ; skos:topConceptOf c:scheme ; rdfs:label "Information formulation"@en ;
        c:categoryOrder 2 ; c:anchorClass ref:Content .
    c:material a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "M" ;
        rdfs:label "Material entities"@en ; rdfs:comment "Bodies."@en ; c:categoryOrder 1 ;
        c:categoryColour "#1d3557" ; c:anchorClass t:Body .
    c:instrument a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:physical ; skos:notation "I" ;
        rdfs:label "Instruments"@en ; c:categoryOrder 2 ; c:anchorClass t:Tool, t:Sensor .
    c:record a skos:Concept ; skos:inScheme c:scheme ; skos:broader c:information ; skos:notation "Rc" ;
        rdfs:label "Records"@en ; c:categoryOrder 3 ; c:anchorClass t:Record .
'''
BOTH = '<https://example.org/core> c:moduleOrder 1 .\n<https://example.org/cases> c:moduleOrder 2 .\n'


def build(order=BOTH):
    """The index of the collection. The text of the collection ontology
    imports the cases before the core, and ``order`` states the positions."""
    collection = document('collection', SCHEME + order, imports=('cases', 'core'), header=''' ;
    rdfs:label "Example systems"@en ; owl:versionInfo "0.3.0" ; dct:subject c:scheme''')
    documents = [REFERENCE, CORE, CASES, DRAFT, collection]
    rows = [(name, str(node), None) for name, _, text in documents
            for node in set(Graph().parse(data=text, format='turtle').subjects(RDF.type)) if isinstance(node, URIRef)]
    return Hierarchy(documents, rows, reference_names=['reference'])


@pytest.fixture(scope='module')
def index():
    return build()


@pytest.fixture(scope='module')
def scheme(index):
    return scheme_of(index, BASE + 'collection')


def _labels(refs):
    return [ref['label'] for ref in refs]


def _group(view, letter):
    return next(group for group in view['groups'] if group['letter'] == letter)


def _node(nodes, label):
    for node in nodes:
        if node['label'] == label:
            return node
        found = _node(node['children'], label)
        if found:
            return found
    return None


def _shape(nodes):
    """The labels of a forest, each with the forest below it."""
    return [(node['label'], _shape(node['children'])) for node in nodes]


# --- Small parts ---

def test_first_sentence():
    assert first_sentence('The bodies of a robot, e.g. its arms. A second sentence.') == \
        'The bodies of a robot, e.g. its arms.'
    assert first_sentence('Version 1.2 of the module. More text.') == 'Version 1.2 of the module.'
    assert first_sentence('Is it a joint? It is.') == 'Is it a joint?'
    assert first_sentence('A sketch of a module') == 'A sketch of a module'
    assert first_sentence('') == '' and first_sentence(None) == ''


def test_counted():
    assert counted(1, 'class', 'classes') == '1 class'
    assert counted(0, 'class', 'classes') == '0 classes'
    assert counted(3095, 'individual', 'individuals') == '3,095 individuals'


def test_the_scheme_is_read_once_for_an_index(index, scheme):
    assert scheme.label == 'Term categories'
    assert scheme_of(index, BASE + 'collection') is scheme
    assert scheme_of(index, BASE + 'core') is None
    assert scheme_of(index, None) is None and scheme_of(None, BASE + 'collection') is None


def test_the_document_of_an_ontology_iri(index):
    assert document_of(index, BASE + 'core') == 'core' and document_of(index, BASE + 'core/') == 'core'
    assert document_of(index, BASE + 'absent') is None


def test_the_import_path_names_a_document_after_those_it_imports(index):
    assert import_path(index, 'collection') == ['reference', 'core', 'cases']
    assert import_path(index, 'core') == ['reference'] and import_path(index, 'draft') == []


# --- The landing page ---

def test_the_modules_follow_the_stated_order(index, scheme):
    view = landing_view(index, scheme)
    assert [card['name'] for card in view['modules']] == ['core', 'cases']
    assert view['ordered'] is True
    assert view['ontology'] == {'name': 'collection', 'label': 'Example systems', 'version': '0.3.0',
                                'draft': False, 'reference': False}
    assert view['comment'] == 'The categories of the terms.'


def test_modules_without_a_stated_position_follow_the_text_of_the_imports():
    unordered = build(order='')
    view = landing_view(unordered, scheme_of(unordered, BASE + 'collection'))
    assert [card['name'] for card in view['modules']] == ['cases', 'core']
    assert view['ordered'] is False
    # A module with a position comes before a module without one
    partly = build(order='<https://example.org/core> c:moduleOrder 4 .\n')
    view = landing_view(partly, scheme_of(partly, BASE + 'collection'))
    assert [card['name'] for card in view['modules']] == ['core', 'cases']
    assert view['ordered'] is False


def test_a_module_card_counts_the_terms_of_the_module(index, scheme):
    core, cases = landing_view(index, scheme)['modules']
    assert (core['label'], core['version'], core['summary']) == (
        'Core module', '1.0.0', 'The bodies of a robot, e.g. its arms.')
    assert (core['classes'], core['relations'], core['individuals']) == (7, 5, 0)
    assert [(c['letter'], c['count'], c['detail']) for c in core['categories']] == [
        ('M', 2, '2 classes'), ('I', 3, '3 classes'), ('Rc', 1, '1 class'), (None, 1, '1 class')]
    # A module without a label has its name. The individual of an unknown class is not counted.
    assert (cases['label'], cases['summary'], cases['classes'], cases['relations'], cases['individuals']) == (
        'cases', '', 2, 0, 11)
    assert [(c['letter'], c['anchor'], c['count'], c['detail']) for c in cases['categories']] == [
        ('M', 'category-m', 1, '1 individual'), ('I', 'category-i', 2, '1 class · 1 individual'),
        ('Rc', 'category-rc', 10, '1 class · 9 individuals'), (None, 'category-other', 1, '1 individual')]
    assert cases['categories'][0]['meta'] == {'name': 'Material entities', 'color': '#1d3557', 'text_color': '#ffffff'}
    assert cases['categories'][-1]['label'] == 'Outside the categories' and cases['categories'][-1]['meta'] is None


def test_the_categories_of_the_landing_page_count_the_classes_of_the_modules(index, scheme):
    view = landing_view(index, scheme)
    physical, information = view['formulations']
    assert (physical['key'], physical['label'], physical['comment'], physical['count']) == (
        'physical', 'Physical formulation', 'What a robot is made of.', 6)
    assert [(c['letter'], c['count'], _labels(c['anchors'])) for c in physical['categories']] == [
        ('M', 2, ['body']), ('I', 4, ['sensor', 'tool'])]
    assert [(c['letter'], c['count'], _labels(c['anchors'])) for c in information['categories']] == [
        ('Rc', 2, ['record'])]
    # The class of the draft is outside the imports and is not counted
    assert (view['classes'], view['outside']) == (9, 1)
    anchor = physical['categories'][0]['anchors'][0]
    assert anchor == {'label': 'body', 'ontology': 'core', 'fragment': 'Body', 'external': None,
                      'iri': T + 'Body', 'reference': False}


def test_an_ontology_outside_the_imports_is_listed_apart(index, scheme):
    assert landing_view(index, scheme)['others'] == [
        {'name': 'draft', 'label': 'draft', 'version': '0.1.0-draft', 'draft': True, 'reference': False,
         'summary': 'A sketch of a module'}]


# --- The page of an ontology ---

def test_a_reference_document_and_an_unknown_name_have_no_page(index, scheme):
    assert ontology_view(index, scheme, 'reference') is None
    assert ontology_view(index, scheme, 'absent') is None


def test_the_header_of_an_ontology_page(index, scheme):
    core = ontology_view(index, scheme, 'core')
    assert (core['name'], core['label'], core['version'], core['draft'], core['whole']) == (
        'core', 'Core module', '1.0.0', False, False)
    assert core['summary'] == 'The bodies of a robot, e.g. its arms.'
    assert core['comment'] == 'The bodies of a robot, e.g. its arms. A second sentence.'
    assert [d['name'] for d in core['imports']] == [] and [d['name'] for d in core['references']] == ['reference']
    assert core['references'][0]['reference'] is True
    assert [d['name'] for d in core['imported_by']] == ['cases', 'collection']
    assert _labels(core['subjects']) == ['body']
    assert core['counts'] == {'classes': 7, 'relations': 5, 'individuals': 0, 'unplaced': 0}
    cases = ontology_view(index, scheme, 'cases')
    assert [d['name'] for d in cases['imports']] == ['core']
    assert cases['counts'] == {'classes': 2, 'relations': 0, 'individuals': 11, 'unplaced': 1}
    assert ontology_view(index, scheme, 'draft')['draft'] is True


def test_the_classes_of_an_ontology_stand_under_their_categories(index, scheme):
    core = ontology_view(index, scheme, 'core')
    assert [(f['key'], f['label'], [g['letter'] for g in f['groups']]) for f in core['formulations']] == [
        ('physical', 'Physical formulation', ['M', 'I']), ('information', 'Information formulation', ['Rc']),
        ('other', None, [None])]
    assert [g['anchor'] for g in core['groups']] == ['category-m', 'category-i', 'category-rc', 'category-other']
    assert _shape(_group(core, 'M')['nodes']) == [('body', [('arm', [])])]
    # The gripper is an arm and a tool. The tool is the nearer anchor.
    assert _shape(_group(core, 'I')['nodes']) == [('sensor', []), ('tool', [('gripper', [])])]
    assert _labels(_node(_group(core, 'I')['nodes'], 'gripper')['also_under']) == ['arm']
    instruments = _group(core, 'I')
    assert (instruments['classes'], instruments['individuals'], instruments['count'], instruments['detail']) == (
        3, 0, 3, '3 classes')
    assert _labels(instruments['anchors']) == ['sensor', 'tool']


def test_the_definition_of_a_class(index, scheme):
    core = ontology_view(index, scheme, 'core')
    # The IAO definition comes before the comment, and the comment is used where no definition is stated
    assert _node(_group(core, 'M')['nodes'], 'body')['definition'] == 'A body of a robot.'
    assert _node(_group(core, 'M')['nodes'], 'arm')['definition'] == 'An arm of a robot.'
    assert _node(_group(core, 'Rc')['nodes'], 'record')['definition'] == 'A record of an observation.'
    assert _node(_group(core, 'I')['nodes'], 'tool')['definition'] == ''


def test_a_root_names_its_parent_unless_the_headings_identify_it(index, scheme):
    core = ontology_view(index, scheme, 'core')
    cases = ontology_view(index, scheme, 'cases')
    draft = ontology_view(index, scheme, 'draft')

    def under(view, letter, label):
        node = next(n for n in _group(view, letter)['nodes'] if n['label'] == label)
        return node['under'] and node['under']['label']
    # The parent is an anchor of the formulation
    assert under(core, 'M', 'body') is None and under(core, 'Rc', 'record') is None
    # The parent is the one anchor of the category
    assert under(cases, 'M', 'arm') is None and under(draft, 'Rc', 'sketch') is None
    # A category with two anchors: the root names the anchor, and an anchor names its parent
    assert under(cases, 'I', 'probe') == 'sensor'
    assert under(core, 'I', 'tool') == 'body' and under(core, 'I', 'sensor') == 'body'
    # A class below the roots names no parent
    assert 'under' not in _node(_group(core, 'M')['nodes'], 'arm')


def test_a_class_with_two_parents_stands_under_the_parent_of_its_category(index, scheme):
    cases = ontology_view(index, scheme, 'cases')
    gripper = _node(_group(cases, 'I')['nodes'], 'gripper')
    # Neither parent is on the page, and the arm comes first by label
    assert gripper['under']['label'] == 'tool' and _labels(gripper['also_under']) == ['arm']


def test_a_class_of_another_document_names_its_document(index, scheme):
    cases = ontology_view(index, scheme, 'cases')
    assert _shape(_group(cases, 'Rc')['nodes']) == [('record', [('trial', [])])]
    record = _node(_group(cases, 'Rc')['nodes'], 'record')
    assert (record['ontology'], record['module']) == ('core', 'core')
    trial = _node(_group(cases, 'Rc')['nodes'], 'trial')
    assert (trial['ontology'], trial['module'], trial['individuals']) == ('cases', None, None)


def test_the_individuals_of_a_class_are_previewed(index, scheme):
    cases = ontology_view(index, scheme, 'cases')
    records = _node(_group(cases, 'Rc')['nodes'], 'record')['individuals']
    assert (records['total'], records['more']) == (9, 3)
    assert _labels(records['shown']) == ['grip', 'record 1', 'record 2', 'record 3', 'record 4', 'record 5']
    assert records['shown'][0]['ontology'] == 'cases' and records['shown'][0]['fragment'] == 'grip'
    # An individual of a class and of its superclass is listed under the class
    arm = _node(_group(cases, 'M')['nodes'], 'arm')['individuals']
    assert (arm['total'], _labels(arm['shown']), arm['more']) == (1, ['left arm'], 0)
    # An individual of two classes is listed under both
    assert _labels(_node(_group(cases, 'I')['nodes'], 'gripper')['individuals']['shown']) == ['grip']
    assert (_group(cases, 'Rc')['classes'], _group(cases, 'Rc')['individuals'], _group(cases, 'Rc')['count']) == (1, 9, 10)


def test_an_individual_of_a_class_outside_the_categories(index, scheme):
    cases = ontology_view(index, scheme, 'cases')
    outside = _group(cases, None)
    assert (outside['anchor'], outside['label'], outside['anchors']) == (
        'category-other', 'Outside the categories', [])
    assert _labels(_node(outside['nodes'], 'stray')['individuals']['shown']) == ['thing']
    assert cases['formulations'][-1]['key'] == 'other'


def test_the_relations_of_an_ontology_by_kind(index, scheme):
    sections = ontology_view(index, scheme, 'core')['relations']
    assert [(s['label'], _labels(s['rows'])) for s in sections] == [
        ('Object properties', ['about', 'describes', 'has part']), ('Data properties', ['mass']),
        ('Annotation properties', ['remark'])]
    describes = sections[0]['rows'][1]
    # The members of a union, by label
    assert _labels(describes['domain']) == ['arm', 'record'] and _labels(describes['range']) == ['body']
    assert _labels(describes['parents']) == ['about']
    assert (describes['ontology'], describes['fragment']) == ('core', 'describes')
    assert sections[0]['rows'][2]['definition'] == 'A body has a part.'
    mass = sections[1]['rows'][0]
    assert mass['range'] == [{'label': 'xsd:double', 'ontology': None, 'fragment': None, 'external': None,
                              'iri': 'http://www.w3.org/2001/XMLSchema#double', 'reference': False}]
    assert ontology_view(index, scheme, 'cases')['relations'] == []


def test_the_page_of_the_collection_ontology_lists_the_classes_of_its_modules(index, scheme):
    view = ontology_view(index, scheme, 'collection')
    assert view['whole'] is True
    assert [d['name'] for d in view['imports']] == ['core', 'cases']
    assert view['counts'] == {'classes': 9, 'relations': 0, 'individuals': 0, 'unplaced': 0}
    assert _shape(_group(view, 'I')['nodes']) == [('sensor', [('probe', [])]), ('tool', [('gripper', [])])]
    assert _shape(_group(view, 'Rc')['nodes']) == [('record', [('trial', [])])]
    # Each class names its module, and no individual is listed
    assert _node(_group(view, 'I')['nodes'], 'probe')['module'] == 'cases'
    assert _node(_group(view, 'Rc')['nodes'], 'record')['individuals'] is None


# --- The pages of the terms ---

def test_the_category_of_a_term(index, scheme):
    def letter(iri):
        found = term_category(index, scheme, iri)
        return found and found['letter']
    assert letter(T + 'Gripper') == 'I' and letter(T + 'Body') == 'M'
    assert letter(T + 'left') == 'M'
    # An individual of two categories has the one that comes first on a page
    assert letter(T + 'grip') == 'I'
    assert term_category(index, scheme, T + 'left') == {
        'anchor': 'category-m', 'letter': 'M', 'label': 'Material entities', 'comment': 'Bodies.',
        'meta': {'name': 'Material entities', 'color': '#1d3557', 'text_color': '#ffffff'}}
    for outside in (T + 'Stray', T + 'thing', T + 'odd', T + 'hasPart', REF + 'Continuant'):
        assert term_category(index, scheme, outside) is None


def test_the_view_of_a_relation(index):
    relation = relation_view(index, T + 'describes')
    assert (relation['label'], relation['ontology'], relation['fragment'], relation['definition']) == (
        'describes', 'core', 'describes', '')
    assert _labels(relation['domain']) == ['arm', 'record'] and _labels(relation['parents']) == ['about']
    assert relation_view(index, T + 'hasPart')['definition'] == 'A body has a part.'
    # A class and an unknown IRI are no relations
    assert relation_view(index, T + 'Body') is None and relation_view(index, T + 'absent') is None
