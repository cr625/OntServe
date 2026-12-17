from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from flask import Blueprint, Flask, render_template
from web.shacl_display import shacl_view

BASE = 'https://example.org/ranges'
SOURCE = '''@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <https://example.org/ranges#> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
ex:rule ex:range ex:joint .
ex:joint a sh:NodeShape ; sh:class ex:Command ; sh:property ex:value, [
  sh:path ex:scale ; sh:hasValue ex:Normalized ; sh:minCount 1 ; sh:maxCount 1
] .
ex:value a sh:PropertyShape ; sh:path rdf:value ; sh:datatype xsd:double ;
  sh:minInclusive "-87.8343734741211"^^xsd:double ;
  sh:maxInclusive "79.55294799804688"^^xsd:double ; sh:severity sh:Warning .
'''


def test_constraints_and_precision_come_from_graph():
    view = shacl_view(SOURCE, BASE)
    assert len(view['nodes']) == 1 and view['property_count'] == 2
    value = next(p for p in view['nodes'][0]['properties'] if p['term']['iri'] == BASE+'#value')
    predicates = {item['predicate']['text']: item['value']['text'] for item in value['constraints']}
    assert predicates['sh:minInclusive'] == '-87.8343734741211'
    assert predicates['sh:maxInclusive'] == '79.55294799804688'
    assert predicates['sh:datatype'] == 'xsd:double'
    assert view['sha256'] == sha256(SOURCE.encode()).hexdigest()
    changed = shacl_view(SOURCE.replace('79.55294799804688', '78.0'), BASE)
    assert changed != view and view['sha256'] != changed['sha256']


def test_rule_shape_and_property_shape_are_distinguished():
    kinds = shacl_view(SOURCE, BASE)['entity_kinds']
    assert kinds[BASE+'#rule'] == 'SHACL definition'
    assert kinds[BASE+'#joint'] == 'SHACL node shape'
    assert kinds[BASE+'#value'] == 'SHACL property shape'
    assert BASE+'#Normalized' not in kinds


def test_standalone_shape_and_nested_paths_are_not_omitted():
    source = SOURCE + '''ex:other a sh:PropertyShape ;
      sh:path (ex:first [sh:inversePath ex:second]) ; sh:in ("yes" "no") ; sh:pattern "[a-z]+" .'''
    row = shacl_view(source, BASE)['standalone'][0]
    assert 'ex:first' in row['path']['text'] and 'sh:inversePath ex:second' in row['path']['text']
    assert any(c['predicate']['text']=='sh:in' and c['value']['text']=='(yes / no)' for c in row['constraints'])
    assert any(c['predicate']['text']=='sh:pattern' for c in row['constraints'])


def test_cycles_in_anonymous_terms_are_bounded():
    source = SOURCE + 'ex:joint sh:not _:loop . _:loop sh:not _:loop .'
    assert '[recursive reference]' in str(shacl_view(source, BASE))


def test_ontologies_without_shapes_have_no_shacl_section():
    assert not shacl_view('', BASE)['has_shapes']
    assert not shacl_view('@prefix ex: <https://example.org/> . ex:A a ex:Class .', BASE)['has_shapes']


def test_view_escapes_rdf_labels_and_preserves_raw_source_link():
    root = Path(__file__).resolve().parents[2]
    app = Flask(__name__, template_folder=str(root/'web/templates'))
    bp = Blueprint('ontology', __name__)
    bp.add_url_rule('/ontology/<ontology_name>/shacl', 'ontology_shacl_source', lambda ontology_name: '')
    bp.add_url_rule('/entity/<ontology_name>/<fragment>', 'entity_detail', lambda ontology_name, fragment: '')
    app.register_blueprint(bp)
    source = SOURCE + 'ex:joint rdfs:label "<script>alert(1)</script>" .'
    with app.test_request_context('/'):
        html = render_template('partials/shacl_shapes.html', shacl=shacl_view(source, BASE),
                               ontology=SimpleNamespace(name='ranges', current_version=SimpleNamespace(version_number=1)),
                               shacl_indexed_uris={BASE+'#value'})
    assert '<script>alert(1)</script>' not in html
    assert '&lt;script&gt;' in html
    assert '/ontology/ranges/shacl' in html
    assert '/entity/ranges/value' in html
    assert '-87.8343734741211' in html
    assert 'sh:hasValue' in html and 'ex:Normalized' in html


def test_raw_shacl_route_preserves_source_through_uri_dispatch(monkeypatch):
    from web.ontology_routes import detail_routes
    from web.uri_resolution import uri_bp
    ontology = SimpleNamespace(current_content=SOURCE, base_uri=BASE)
    monkeypatch.setattr(detail_routes, 'db', SimpleNamespace(one_or_404=lambda statement: ontology))
    app = Flask(__name__)
    app.register_blueprint(uri_bp)
    bp = Blueprint('ontology', __name__)
    detail_routes.register_detail_routes(bp)
    app.register_blueprint(bp)
    response = app.test_client().get('/ontology/ranges/shacl')
    assert response.status_code == 200
    assert response.data == SOURCE.encode()
    assert response.headers['Content-Type'] == 'text/plain; charset=utf-8'
    ontology.current_content = ''
    assert app.test_client().get('/ontology/ranges/shacl').status_code == 404


def test_observation_shape_and_evidence_keep_separate_identifiers():
    source = SOURCE + '''
        @prefix phys: <https://ontserve.ontorealm.net/ontology/physical-systems#> .
        @prefix dct: <http://purl.org/dc/terms/> .
        @prefix prov: <http://www.w3.org/ns/prov#> .
        ex:joint phys:usesRange ex:observed .
        ex:observed phys:minimumInclusive -3.5 ; phys:maximumInclusive 2.5 ;
          phys:positionScale ex:scale ; phys:commandProfile ex:setup ; prov:wasDerivedFrom ex:source .
        ex:source dct:identifier "Example/data" ; dct:hasVersion "aabbcc" ; dct:source <https://example.org/data/aabbcc> .
    '''
    view = shacl_view(source, BASE)
    observation, = view['observed_ranges']
    assert observation['minimum']['text'] == '-3.5'
    assert observation['maximum']['text'] == '2.5'
    assert observation['range']['iri'] == BASE + '#observed'
    assert observation['shape']['iri'] == BASE + '#joint'
    assert observation['profile']['iri'] == BASE + '#setup'
    assert observation['scale']['iri'] == BASE + '#scale'
    assert view['nodes'][0]['ranges'] == [observation['range']]
    assert BASE + '#observed' not in view['entity_kinds']
    assert view['entity_kinds'][BASE + '#joint'] == 'SHACL node shape'
    app = Flask(__name__, template_folder=str(Path(__file__).resolve().parents[2] / 'web/templates'))
    bp = Blueprint('ontology', __name__)
    bp.add_url_rule('/entity/<ontology_name>/<fragment>', 'entity_detail', lambda ontology_name, fragment: '')
    app.register_blueprint(bp)
    with app.test_request_context('/'):
        html = render_template('partials/observed_command_ranges.html', observed_ranges=[observation],
                               ontology=SimpleNamespace(name='example'))
        for text in ['-3.5', '2.5', 'Example/data', 'aabbcc', 'https://example.org/data/aabbcc']:
            assert text in html
        for target in ['observed', 'joint', 'setup', 'scale', 'source']:
            assert f'/entity/example/{target}' in html
        panel = app.jinja_env.get_template('macros/credit_panel.html').module.credit_panel
        closed = str(panel({'title': 'Recorded intervals'}, collapsed=True))
        assert '<details ' in closed and ' open' not in closed and 'Source and credit</summary>' in closed
        assert '<details ' not in str(panel({'title': 'Recorded intervals'}))


def test_credit_panel_only_suppresses_explicitly_project_authored_material():
    root = Path(__file__).resolve().parents[2]
    app = Flask(__name__, template_folder=str(root/'web/templates'))
    with app.test_request_context('/'):
        panel = app.jinja_env.get_template('macros/credit_panel.html').module.credit_panel
        block = {'title': 'Shared terminology', 'creators': ['The same author'], 'license': {'id': 'CC-BY-4.0'},
                 'source': {'url': 'https://example.org/source'}}
        assert 'id="credit"' not in panel(dict(block, origin='project-authored'))
        for origin in (None, 'mixed', 'external'):
            html = panel(dict(block, origin=origin))
            assert 'id="credit"' in html and 'https://example.org/source' in html
        html = panel(dict(block, origin='mixed', contributions=[
            {'text': 'Borrowed terms', 'url': 'https://example.org/terms'},
            {'text': 'Recorded observations', 'url': 'https://example.org/episodes'}]))
        assert 'Sources used' in html and 'Borrowed terms' in html and 'https://example.org/episodes' in html
        assert 'Ontology license' in html and 'Ontology creators' in html
