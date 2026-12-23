"""Case individuals and classes share a page but make different claims."""
from pathlib import Path
from types import SimpleNamespace

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader, select_autoescape
import pytest

from web import case_display

CORE = 'http://proethica.org/ontology/core#'
INTERMEDIATE = 'http://proethica.org/ontology/intermediate#'
CASE = 'http://proethica.org/ontology/case/151#'


@pytest.fixture(scope='module')
def template():
    templates = Path(__file__).resolve().parents[2] / 'web' / 'templates'
    loader = ChoiceLoader([DictLoader({'base.html': '{% block content %}{% endblock %}'}),
                           FileSystemLoader(templates)])
    env = Environment(loader=loader, autoescape=select_autoescape())
    env.globals.update(
        url_for=lambda route, ontology_name='', fragment=None, **kw: (
            f'/entity/{ontology_name}/{fragment}' if fragment else f'/ontology/{ontology_name}'),
        materialized_category=case_display.materialized_category, concept_meta=case_display.concept_type_meta,
        component_meta=case_display.component_meta, config={}, depiction_images=lambda *_: [])
    for name in ('format_key', 'pretty_key', 'qualify_pred', 'split_pascal'):
        env.filters[name] = str
    return env.get_template('entity_detail.html')


def node(uri, label, ontology, **kwargs):
    return dict(uri=uri, label=label, ontology=ontology, fragment=uri.split('#')[-1], linkable=True, **kwargs)


def render(template, entity, chain, ontology='proethica-case-151'):
    hierarchy = dict(chain=chain, children=[])
    classification = case_display.case_individual_classification(entity, '151', hierarchy)
    return template.render(
        entity=entity, ontology=dict(name=ontology), fragment=entity.uri.split('#')[-1],
        current_user=dict(is_authenticated=False), hierarchy=hierarchy, case_classification=classification,
        prop_groups=dict(definition=['Source text']), case_provenance=[dict(url='/case', num=151, title='Case title')])


def test_case_individual_shows_application_and_class_only_ancestry(template):
    core = node(CORE+'Principle', 'Principle', 'proethica-core')
    integrity = node(INTERMEDIATE+'IntegrityPrinciple', 'Integrity Principle', 'proethica-intermediate')
    instance = node(CASE+'Integrity_in_Code_Purpose', 'Integrity in Code Purpose', 'proethica-case-151',
                    is_current=True, is_individual=True)
    entity = SimpleNamespace(**instance, entity_type='individual', parent_uri=core['uri'],
                             properties={'rdf_types': [core['uri'], integrity['uri']]})
    html = render(template, entity, [core, integrity, instance])
    header = html.split('id="displayMode"', 1)[0]
    assert header.count('class="component-letter"') == 1 and '>P</span> Principle' in header
    assert '>Individual</span>' in header
    before, tree = html.split('<details id="class-hierarchy"', 1)
    assert 'Instance of ' in before and '/entity/proethica-intermediate/IntegrityPrinciple' in before
    assert 'open' not in tree.split('>', 1)[0]
    nodes = tree.split('</details>', 1)[0]
    assert 'Integrity Principle' in nodes and 'Integrity in Code Purpose' not in nodes
    assert 'Also classified as' not in html
    assert 'Application in This Case' in html and 'Source text' in html
    assert 'Recorded in' in html and 'This class was discovered' not in html
    assert '>Definition<' not in html


@pytest.mark.parametrize('ontology', ['proethica-intermediate-extended', 'proethica-case-151'])
def test_class_keeps_definition_hierarchy_and_discovery(template, ontology):
    core = node(CORE+'Principle', 'Principle', 'proethica-core')
    selected = node(INTERMEDIATE+'ExamplePrinciple', 'Example Principle', ontology, is_current=True)
    entity = SimpleNamespace(**selected, entity_type='class', parent_uri=core['uri'], properties={})
    html = render(template, entity, [core, selected], ontology)
    assert '>P</span> Principle' in html.split('id="displayMode"', 1)[0]
    assert '<div class="card mb-3" id="class-hierarchy"' in html
    assert '<strong>Example Principle</strong>' in html and '>Definition<' in html
    assert 'This class was discovered' in html and 'Discovered in' in html
    assert 'Application in This Case' not in html and 'Instance of ' not in html


@pytest.mark.parametrize('component,letter', [
    ('Role', 'R'), ('Principle', 'P'), ('Obligation', 'O'), ('State', 'S'), ('Resource', 'Rs'),
    ('Action', 'A'), ('Event', 'E'), ('Capability', 'Ca'), ('Constraint', 'Cs'),
])
def test_subclass_badge_uses_core_ancestor_and_links_to_the_component(template, component, letter):
    core = node(CORE+component, component, 'proethica-core')
    parent = node(INTERMEDIATE+'Group', 'Group', 'proethica-intermediate')
    selected = node(INTERMEDIATE+'Example', 'Example', 'proethica-intermediate', is_current=True)
    entity = SimpleNamespace(**selected, entity_type='class', parent_uri=parent['uri'], properties={})
    header = render(template, entity, [core, parent, selected], selected['ontology']).split('id="displayMode"', 1)[0]
    assert header.count('class="component-letter"') == 1
    assert f'>{letter}</span> {component}' in header
    assert f'href="/entity/proethica-core/{component}"' in header
    assert '>Class</span>' in header and 'DTupleFramework' not in header


def test_core_class_keeps_single_framework_badge(template):
    core = node(CORE+'Principle', 'Principle', 'proethica-core', is_current=True)
    entity = SimpleNamespace(**core, entity_type='class', parent_uri=None, properties={})
    header = render(template, entity, [core], core['ontology']).split('id="displayMode"', 1)[0]
    assert header.count('class="component-letter"') == 1 and '>P</span> D-tuple component' in header
    assert 'href="/entity/proethica-core/DTupleFramework"' in header


def test_class_name_alone_does_not_identify_a_component(template):
    parent = node('https://example.org/#Principle', 'Principle', 'other')
    selected = node(INTERMEDIATE+'ExamplePrinciple', 'Example Principle', 'proethica-intermediate', is_current=True)
    entity = SimpleNamespace(**selected, entity_type='class', parent_uri=parent['uri'], properties={})
    header = render(template, entity, [parent, selected], selected['ontology']).split('id="displayMode"', 1)[0]
    assert 'component-letter' not in header and '>Class</span>' in header


def test_other_types_link_to_definitions_even_if_the_materialized_parent_is_secondary(monkeypatch, template):
    core = node(CORE+'Role', 'Role', 'proethica-core')
    primary = node(INTERMEDIATE+'TestRole', 'TestRole', 'proethica-case-11')
    other = INTERMEDIATE+'OtherRole'
    instance = node(CASE+'Role_1', 'Role 1', 'proethica-case-151', is_individual=True)
    entity = SimpleNamespace(**instance, entity_type='individual', parent_uri=other,
                             properties={'rdf_types': [core['uri'], primary['uri'], other]})
    labels = {primary['uri']: dict(label='Test Role', ontology='proethica-intermediate-extended'),
              other: dict(label='Other Role', ontology='proethica-intermediate')}
    monkeypatch.setattr(case_display, 'class_label_index', lambda uris: {u: labels[u] for u in uris})
    html = render(template, entity, [core, primary, instance])
    assert '/entity/proethica-intermediate-extended/TestRole' in html
    assert '/entity/proethica-case-11/TestRole' not in html
    assert html.count('/entity/proethica-intermediate/OtherRole') == 1
    assert 'Description in This Case' in html


def test_wrong_case_classes_and_support_nodes_do_not_get_the_individual_template():
    for uri, kind, props in [(CASE+'C', 'class', {}), (CASE+'D', 'individual', {'named_individual': False}),
                             (CASE.replace('/151#', '/15#')+'I', 'individual', {})]:
        entity = SimpleNamespace(uri=uri, entity_type=kind, properties=props)
        assert case_display.case_individual_classification(entity, '151', {}) is None


def test_scope_note_preserves_literal_and_does_not_imply_inheritance(template):
    env = template.environment.overlay()
    env.filters = {**env.filters, 'extract_name': str}
    note = '[discussion] The limit applies to peak flow.'
    entity = SimpleNamespace(entity_type='individual', label='Runoff', uri=CASE+'Runoff',
                             parent_uri=None, properties={'scopeNote': note}, comment='A design limit.')
    case_card = env.get_template('macros/case_display.html').module.render_entity_card
    detail = env.get_template('macros/component_sections.html').module.definition_card
    for html in (case_card(entity), detail(entity, dict(scope_notes=[note]))):
        assert 'Scope note' in html
        assert 'Inherited' not in html
        assert html.count(note) == 1
