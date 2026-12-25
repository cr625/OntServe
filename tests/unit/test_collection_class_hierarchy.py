from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
import pytest
from rdflib import Graph, RDF, RDFS, OWL, URIRef

from web.class_hierarchy_display import Hierarchy, PAGE_SIZE, import_order


NS = 'https://example.org/terms#'
HEAD = '''@prefix t: <https://example.org/terms#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix dct: <http://purl.org/dc/terms/> .
'''
schema = HEAD + '''
t:Range a owl:Class ; rdfs:isDefinedBy <https://example.org/vocabulary> ;
    rdfs:subClassOf [ a owl:Restriction; owl:onProperty t:low; owl:qualifiedCardinality 1; owl:onDataRange xsd:double ] .
t:CommandRange a owl:Class ; rdfs:subClassOf t:Range .
t:Observed a owl:Class ; owl:equivalentClass [ owl:intersectionOf ( t:CommandRange
    [a owl:Restriction; owl:onProperty t:source; owl:someValuesFrom t:Recording] ) ] .
t:low a owl:DatatypeProperty ; rdfs:domain t:Range ; rdfs:range xsd:double .
t:unused a owl:ObjectProperty ; rdfs:domain t:Range .
t:source a owl:ObjectProperty .
t:hasSubset a owl:ObjectProperty ; rdfs:domain t:CaseSet ; rdfs:range t:CaseSet .
t:CaseSet a owl:Class . t:Recording a owl:Class .
t:Hardware a owl:Class . t:Profile a owl:Class .
'''
def doc(name, triples):
    iri = 'https://example.org/'+name
    return name, iri, HEAD + '<'+iri+'> a owl:Ontology .\n' + triples


@pytest.fixture(scope='module')
def index():
    docs = [('vocabulary','https://example.org/vocabulary',schema),
            doc('ranges', '<https://example.org/ranges> dct:subject t:Range . t:value a t:Observed; t:low "-87.8343734741211"^^xsd:double; t:source t:r319; t:note "pending verification" .'),
            doc('hardware','t:arm a t:Hardware .'), doc('profile','t:p a t:Profile; t:device t:arm .'),
            doc('library','t:library a t:CaseSet; t:hasSubset t:shelf .'),
            doc('shelf','t:shelf a t:CaseSet; t:hasSubset t:withdrawal . t:withdrawal a t:CaseSet .'),
            doc('catalog','t:Entry a owl:Class . t:RuleEntry a owl:Class; rdfs:subClassOf t:Entry . t:rule a t:RuleEntry .'),
            doc('recordings','\n'.join(f't:r{i} a t:Recording .' for i in range(320)))]
    indexed = [(name,str(node),None) for name, _, data in docs
               for node,_ in Graph().parse(data=data,format='turtle').subject_objects(RDF.type) if isinstance(node,URIRef)]
    return Hierarchy(docs,indexed)

def test_schema_and_focal_subclasses_have_qualified_bounds_and_inherited_values(index):
    root, mid, observed = (URIRef(NS+name) for name in ('Range','CommandRange','Observed'))
    assert index.term(root)['owner']=='vocabulary'
    assert index.children[root] & index.classes == {mid} and index.children[mid] & index.classes == {observed}
    field, unused = index.fields(root)
    assert field['target']['fragment']=='double' and field['constraint']=='exactly 1'
    assert unused['property']['fragment'] == 'unused'
    assert index.instances[observed] == {URIRef(NS+'value')}
    instance=index.entity(URIRef(NS+'value'))
    own, other = instance['asserted']
    assert [c['fragment'] for c in own['classes']] == ['Observed']
    source, = own['properties']
    assert source['property']['fragment'] == 'source' and source['values'][0]['owner'] == 'recordings'
    low, note = other['properties']
    assert low['property']['fragment'] == 'low' and low['values'][0]['label'] == '-87.8343734741211'
    assert note['property']['fragment'] == 'note' and note['values'][0]['label'] == 'pending verification'
    class_page=index.entity(URIRef(NS+'Observed'))
    local, = class_page['fields']
    assert local['property']['fragment'] == 'source' and local['constraint'] == 'some'
    assert not index.entity(URIRef(NS+'CommandRange'))['fields']
    assert class_page['members'][0]['owner']=='ranges'

def test_case_containment_is_an_instance_property(index):
    assert index.doc_members['library'] == {URIRef(NS+'library')}
    assert index.specific_types(URIRef(NS+'library')) == {URIRef(NS+'CaseSet')}
    assert not index.children[URIRef(NS+'CaseSet')] & index.classes
    case=index.entity(URIRef(NS+'library'))
    group, = case['asserted']
    assert [c['fragment'] for c in group['classes']] == ['CaseSet']
    field, = group['properties']
    assert field['property']['fragment'] == 'hasSubset' and field['values'][0]['owner'] == 'shelf'
    assert not index.children[URIRef(NS+'library')]


@pytest.fixture
def templates():
    templates = Path(__file__).resolve().parents[2] / 'web' / 'templates'
    env = Environment(loader=FileSystemLoader(templates), autoescape=select_autoescape())
    env.globals['url_for'] = lambda route, ontology_name, fragment=None: (
        f'/entity/{ontology_name}/{fragment}' if fragment else f'/ontology/{ontology_name}')
    for name in ('format_key', 'pretty_key', 'qualify_pred', 'split_pascal'):
        env.filters[name] = str
    return env


def test_focal_property_sections_render_links_and_omit_unasserted_values(index, templates):
    render = templates.get_template('partials/class_hierarchy.html').module.entity_properties
    individual = str(render(index.entity(URIRef(NS+'value'))))
    assert 'Properties and values' in individual
    assert 'Instance of' not in individual  # The native Class Hierarchy card supplies the type.
    assert '/entity/recordings/r319' in individual and individual.count('-87.8343734741211') == 1
    assert 'pending verification' in individual
    assert 'unused' not in individual and 'No asserted value' not in individual and 'Declared on' not in individual
    cls = str(render(index.entity(URIRef(NS+'Observed'))))
    assert 'Properties defined on' in cls and '/entity/vocabulary/source' in cls
    assert 'unused' not in cls and '/entity/vocabulary/low' not in cls
    assert '/entity/ranges/value' in cls


def test_multiple_direct_types_group_each_asserted_predicate_once():
    data = doc('multi', '''
        t:A a owl:Class ; rdfs:subClassOf t:Parent,
            [ a owl:Restriction ; owl:onProperty t:shared ; owl:someValuesFrom t:Target ],
            [ a owl:Restriction ; owl:onProperty t:shared ; owl:allValuesFrom t:Target ] .
        t:B a owl:Class . t:Parent a owl:Class . t:Target a owl:Class .
        t:shared a owl:ObjectProperty ; rdfs:domain t:B .
        t:inherited a owl:DatatypeProperty ; rdfs:domain t:Parent .
        t:example a t:A, t:B, t:Parent ; t:shared t:value ; t:inherited 12 .
    ''')
    view = Hierarchy([data], []).entity(URIRef(NS+'example'))
    assert [c['fragment'] for c in view['direct_types']] == ['A', 'B']
    joint, other = view['asserted']
    assert joint['classes'] == view['direct_types'] and other['classes'] == []
    shared, = joint['properties']
    assert shared['property']['fragment'] == 'shared' and shared['values'][0]['fragment'] == 'value'
    inherited, = other['properties']
    assert inherited['property']['fragment'] == 'inherited' and inherited['values'][0]['label'] == '12'


def test_focal_card_keeps_bfo_and_prov_paths_in_one_closed_disclosure(templates):
    graph = doc('library', '''
        @prefix bfo: <http://purl.obolibrary.org/obo/> .
        @prefix prov: <http://www.w3.org/ns/prov#> .
        bfo:BFO_0000001 a owl:Class ; rdfs:label "BFO entity" .
        t:InformationContentEntity a owl:Class ; rdfs:subClassOf bfo:BFO_0000001 .
        prov:Entity a owl:Class ; rdfs:label "PROV entity" .
        prov:Collection a owl:Class ; rdfs:subClassOf prov:Entity .
        t:CaseSet a owl:Class ; rdfs:subClassOf t:InformationContentEntity, prov:Collection .
        t:SpecializedSet a owl:Class ; rdfs:subClassOf t:CaseSet .
        t:library a t:CaseSet ; rdfs:label "Named collection" .
    ''')
    index = Hierarchy([graph], [])
    render = templates.get_template('macros/component_sections.html').module.class_hierarchy_card
    ontology = {'name': 'library'}
    instance = index.entity(URIRef(NS+'library'))
    card = str(render(instance['hierarchy'], ontology, focus=instance))
    lead, tag, rest = card.partition('<details')
    attrs, _, paths = rest.partition('>')
    assert 'Named collection' in lead and 'Instance of' in lead and 'CaseSet' in lead
    assert 'Thing' not in lead and 'BFO entity' not in lead and 'PROV entity' not in lead
    assert tag and 'open' not in attrs and paths.count('Full class hierarchy') == 1
    assert 'BFO entity' in paths and 'PROV entity' in paths and paths.count('Named collection') == 2
    cls = index.entity(URIRef(NS+'CaseSet'))
    lead = str(render(cls['hierarchy'], ontology, focus=cls)).partition('<details')[0]
    assert 'Subclass of' in lead and 'InformationContentEntity' in lead and 'Collection' in lead
    assert 'Direct subclasses' in lead and 'SpecializedSet' in lead and 'Thing' not in lead


def test_standard_proethica_card_still_leads_with_its_full_chain(templates):
    render = templates.get_template('macros/component_sections.html').module.class_hierarchy_card
    hierarchy = {'chain': [
        {'label': 'Thing'},
        {'label': 'Participant Role', 'ontology': 'proethica-intermediate', 'fragment': 'ParticipantRole',
         'linkable': True},
        {'label': 'Client Role', 'is_current': True},
    ], 'children': []}
    card = str(render(hierarchy, {'name': 'proethica-intermediate'}))
    assert card.index('Thing') < card.index('Participant Role') < card.index('Client Role')
    assert '/entity/proethica-intermediate/ParticipantRole' in card
    assert 'Full class hierarchy' not in card and '<details' not in card

def test_named_individual_pages_bound_the_recorded_set(index):
    assert len(index.instances[URIRef(NS+'Recording')])==320
    first=index.entity(URIRef(NS+'Recording'),0); second=index.entity(URIRef(NS+'Recording'),2)
    assert len(first['members'])==PAGE_SIZE and first['page']==1 and second['members'][0]['fragment']==f'r{PAGE_SIZE}'
    assert index.entity(URIRef(NS+'Recording'),999)['page']==14

@pytest.mark.parametrize(('name','fragment'), [('hardware','Hardware'),('profile','Profile'),('catalog','RuleEntry'),
    ('vocabulary','Range'),('shelf','CaseSet')])
def test_local_instance_data_and_shared_schema_have_native_owners(index,name,fragment):
    cls = URIRef(NS+fragment)
    assert cls in index.doc_classes[name] | set().union(*(index.types[m] for m in index.doc_members[name]))
    assert index.term(cls)['owner']==('catalog' if name=='catalog' else 'vocabulary')


def test_new_classes_use_versioned_imports_multiple_parents_and_native_template():
    base = 'https://sample.org/'
    def graph(name, triples):
        return name, base+name, HEAD+'<'+base+name+'> a owl:Ontology .\n'+triples
    docs = [
        graph('new-module','<https://sample.org/new-module> owl:imports <https://sample.org/revision-2> . '
              't:FreshClass a owl:Class ; rdfs:subClassOf t:Middle, t:Alternative . '
              't:NewSubject a t:FreshClass .'),
        graph('foundation','<https://sample.org/foundation> owl:versionIRI <https://sample.org/revision-2> . '
              't:Middle a owl:Class ; rdfs:subClassOf t:Root . t:Alternative a owl:Class ; rdfs:subClassOf t:Root . '
              't:Root a owl:Class .'),
        graph('other','t:Root a owl:Class ; rdfs:subClassOf t:Unrelated .')]
    indexed = [(name,str(u),None) for name,_,data in docs for u in Graph().parse(data=data).subjects(RDF.type,OWL.Class)]
    index = Hierarchy(docs,indexed,{'foundation','other'})
    card = index.entity(URIRef(NS+'NewSubject'))['hierarchy']
    rows = card['chain']
    assert [r['label'] for r in rows] == ['Thing','Root','Alternative','FreshClass','NewSubject']
    alternate, = card['alternatives']
    assert [r['label'] for r in alternate] == ['Thing','Root','Middle','FreshClass','NewSubject']
    assert [r['depth'] for r in rows] == [0,1,2,3,4]
    assert rows[1]['ontology']=='foundation' and rows[1]['relation']=='universal'
    assert rows[2]['source_uri']==NS+'Alternative'
    assert rows[3]['ontology']=='new-module' and rows[-1]['is_individual']
    assert 'other' not in index.docs


def test_unresolved_parent_and_cycles_remain_unresolved():
    unknown = doc('app','t:Fresh a owl:Class ; rdfs:subClassOf t:Missing . '
                  't:Loop a owl:Class ; rdfs:subClassOf t:Other . t:Other a owl:Class ; rdfs:subClassOf t:Loop .')
    index = Hierarchy([unknown],[])
    chain = index.entity(URIRef(NS+'Fresh'))['hierarchy']['chain']
    assert [n['label'] for n in chain]==['Missing','Fresh']
    assert not chain[0]['linkable'] and chain[0]['external']==NS+'Missing'
    assert not index.entity(URIRef(NS+'Loop'))['hierarchy']['chain']


# The documents below state what the pages of a collection with categories
# read from the index (web/collection_taxonomy.py): the header of a document,
# its imports in the order of its text, and the terms that it defines.
MODULES = 'https://example.org/'
PREFIXES = HEAD + '@prefix sh: <http://www.w3.org/ns/shacl#> .\n'


def module(name, body, imports=(), header=''):
    iri = MODULES + name
    listed = ''.join(f' ;\n    owl:imports <{MODULES}{target}>' for target in imports)
    return name, iri, f'{PREFIXES}<{iri}> a owl:Ontology{listed}{header} .\n{body}'


@pytest.fixture(scope='module')
def modules():
    return Hierarchy([
        module('core', '''
            t:Body a owl:Class ; rdfs:label "body" ; rdfs:isDefinedBy <https://example.org/core> .
            t:Value a owl:Class ; rdfs:label "value" .
            t:about a owl:ObjectProperty ; rdfs:label "about" ; rdfs:isDefinedBy <https://example.org/core> .
            t:amount a owl:DatatypeProperty, rdf:Property ; rdfs:label "amount" .
            t:note a owl:AnnotationProperty .
        '''.replace('rdf:Property', '<http://www.w3.org/1999/02/22-rdf-syntax-ns#Property>'),
               header=' ;\n    rdfs:label "Core"@en, "Kern"@de ; rdfs:comment "First  line.\\nSecond line." ;\n'
                      '    owl:versionInfo "1.2.0" ; dct:subject t:Body, "bodies"'),
        module('arm', '''
            t:Arm a owl:Class ; rdfs:label "arm" ; rdfs:subClassOf t:Body ; rdfs:isDefinedBy <https://example.org/arm> .
            t:Body a owl:Class ; rdfs:label "body" .
            sh:NodeShape a owl:Class .
            t:left a t:Arm, t:Body .
        ''', imports=('core',)),
        module('all', '', imports=('arm', 'core', 'missing')),
    ], [])


def test_import_order_follows_the_text_after_the_first_import():
    text = '<https://example.org/b> a owl:Thing .\n<x> owl:imports <https://example.org/c> ,\n  <https://example.org/b> .'
    assert import_order(text, {'https://example.org/b', 'https://example.org/c', 'https://example.org/a'}) == [
        'https://example.org/c', 'https://example.org/b', 'https://example.org/a']


def test_headers_and_imports_of_the_documents(modules):
    core = modules.headers['core']
    assert (core['iri'], core['label'], core['version']) == (MODULES + 'core', 'Core', '1.2.0')
    assert core['comment'] == 'First line. Second line.' and core['subjects'] == [URIRef(NS + 'Body')]
    assert modules.headers['arm']['label'] == '' and modules.headers['arm']['version'] == ''
    # The order of the text, and no entry for an import that no document of the index answers
    assert modules.doc_imports == {'core': [], 'arm': ['core'], 'all': ['arm', 'core']}


def test_a_document_defines_what_names_it_or_what_it_labels(modules):
    body, value, arm = (URIRef(NS + name) for name in ('Body', 'Value', 'Arm'))
    classes, properties = modules.defined('core')
    assert classes == {body, value}
    # An annotation property without a label belongs to another vocabulary
    assert properties == {URIRef(NS + 'about'), URIRef(NS + 'amount')}
    # The arm module repeats the body with a label, and the body names the core as its definition
    assert modules.defined('arm') == ({arm}, set())
    assert modules.defined('all') == (set(), set()) and modules.defined('nowhere') == (set(), set())


def test_the_most_specific_kind_of_a_property_is_kept(modules):
    assert modules.doc_properties['core'] == {
        URIRef(NS + 'about'): 'object', URIRef(NS + 'amount'): 'data', URIRef(NS + 'note'): 'annotation'}


def test_specific_types_leave_out_an_ancestor_of_another_type(modules):
    left = URIRef(NS + 'left')
    assert modules.types[left] == {URIRef(NS + 'Arm'), URIRef(NS + 'Body')}
    assert modules.specific_types(left) == {URIRef(NS + 'Arm')}
    assert modules.specific_types(URIRef(NS + 'nothing')) == set()


def test_case_scene_downloads_follow_shared_run_evidence():
    from rdflib import Namespace
    from web.evidence_downloads import case_scene_downloads

    ns = Namespace("https://example.org/cases#")
    data = f"""@prefix : <{ns}> .
        @prefix p: <https://ontserve.ontorealm.net/ontology/physical-systems#> .
        @prefix d: <http://purl.org/dc/terms/> .
        :newCase p:hasRecord :a, :b .
        :a p:hasEvidence :file, :json . :b p:hasEvidence :file .
        :relatedCase p:adaptsCase :newCase .
        :file a p:EvidenceFile ; d:format "MJCF" ; d:source <https://example.org/model.xml> .
        :json a p:EvidenceFile ; d:source <https://example.org/trace.json> ."""
    index = Hierarchy([("cases", str(ns).rstrip("#"), data)], [])
    scenes = case_scene_downloads(index, ns.newCase)
    assert [scene["record"]["iri"] for scene in scenes] == [str(ns.file)]
    assert [file["url"] for file in scenes[0]["downloads"]] == ["https://example.org/model.xml"]
    assert case_scene_downloads(index, ns.relatedCase) == []


def test_child_iri_retains_hosted_sources_and_both_parents(templates):
    first = ('base', NS.rstrip('#'), HEAD + """
        t:Parent a owl:Class . t:Other a owl:Class .
        t:Term a owl:Class ; rdfs:label "One term" ; rdfs:subClassOf t:Parent, t:Other .
    """)
    duplicate = ('module', 'https://example.org/module', HEAD + """
        t:Term a owl:Class ; rdfs:subClassOf t:Parent .
    """)
    term = NS + 'Term'
    index = Hierarchy([first, duplicate], [('base', term, 'One term'), ('module', term, 'One term')])
    render = templates.get_template('macros/component_sections.html').module.class_hierarchy_card
    for name in ('Parent', 'Other'):
        view = index.entity(URIRef(NS + name))
        child, = view['hierarchy']['children']
        assert child['ontology'] == 'base'
        assert child['uri'] == term
        assert child['other_sources'] == ['module']
        html = str(render(view['hierarchy'], {'name': 'base'}, focus=view))
        assert html.count('href="/entity/base/Term"') == 1
        assert html.count('href="/entity/module/Term"') == 1
