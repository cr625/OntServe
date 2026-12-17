"""services.collections: the collections file, the resolution of an ontology
to its collection, the scopes and the grouping of the landing pages."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from services import collections as coll

# The rows of the development database before phase 1 (names, types and
# sources of the ontology listing of 2 July 2026 and the rows added up to
# October 2026), which must all stay in the ProEthica scope.
PRE_PHASE1_ROWS = [
    ('engineering-ethics', 'base', 'external'), ('proethica-intermediate', 'base', 'proethica'),
    ('Relations Ontology 2015', 'base', 'external'), ('Information Artifact Ontology 2020', 'base', 'external'),
    ('w3c-prov-o', 'upper', 'external'), ('proethica-core', 'core', 'proethica'),
    ('ASCE Code of Ethics', 'base', 'external'), ('IEEE Code of Ethics', 'base', 'external'),
    ('ASME Code of Ethics', 'base', 'external'), ('Terminological Foundations', 'base', 'external'),
    ('IFC Integration for Engineering Ethics', 'base', 'external'), ('proethica-cases', 'domain', 'proethica'),
    ('proethica-intermediate-extended', 'extracted', 'proethica'), ('bfo', 'upper', 'external'),
    ('semantic-change-ontology', 'base', 'external'), ('proethica-provenance', 'base', 'proethica'),
    ('NSPE Code of Ethics', 'base', 'external'), ('ifc-roles', 'base', 'manual'),
    ('proethica-foundation', 'base', 'manual'), ('iao', 'base', 'manual'),
    ('proethica-shapes', 'base', 'proethica'), ('proethica-case-72', 'case', 'proethica'),
]


def ont(name, otype='base', source='manual', meta=None, oid=None):
    return SimpleNamespace(name=name, ontology_type=otype, source_system=source, meta_data=meta or {}, id=oid)


@pytest.fixture(scope='module')
def config():
    return coll.get_config()


@pytest.mark.unit
class TestShippedConfig:

    def test_keys_order_and_home(self, config):
        assert [c.key for c in config.collections] == ['proethica', 'shared', 'hub', 'robotics', 'physical-systems']
        assert (config.home, config.default_collection) == ('index', 'proethica')
        assert config.get('proethica').landing == 'proethica_stack'

    def test_policies(self, config):
        proethica, robotics = config.get('proethica'), config.get('robotics')
        assert proethica.case_view and proethica.embeddings and proethica.reasoning == 'proethica_merged'
        assert not robotics.case_view and not robotics.embeddings and robotics.reasoning == 'none'
        assert config.get('physical-systems').default_visibility == 'private'
        assert config.get('physical-systems').subcategories == ('Core modules', 'Cases')

    def test_physical_systems_names_its_collection_ontology(self, config):
        physical = config.get('physical-systems')
        assert physical.collection_ontology == 'https://ontserve.ontorealm.net/ontology/physical-systems'
        assert (physical.imports_from, physical.uses) == (('hub',), ('robotics',))
        assert physical.iri_map == '../ontologies/external/physical-systems/iri-map.tsv'
        assert all(c.collection_ontology is None and not c.imports_from and c.iri_map is None
                   for c in config.collections if c.key != 'physical-systems')

    def test_physical_systems_declares_a_view_of_its_graph_page(self, config):
        physical = config.get('physical-systems')
        assert physical.graph_views == (coll.GraphView(
            key='description', title='Physical side and description side',
            modules=('physical-mechanics', 'physical-hardware'), categories=('M', 'D')),)
        assert physical.graph_source_tags == ('URDF', 'MJCF', 'OpenUSD')
        assert all(not c.graph_views and not c.graph_source_tags
                   for c in config.collections if c.key != 'physical-systems')


@pytest.mark.unit
class TestResolve:

    @pytest.mark.parametrize('row', PRE_PHASE1_ROWS, ids=lambda r: r[0])
    def test_rows_before_phase1_stay_in_the_proethica_scope(self, config, row):
        assert coll.resolve(ont(*row), config) in coll.proethica_scope(config)

    @pytest.mark.parametrize('name, otype, expected', [
        ('proethica-case-7', 'case', 'proethica'), ('proethica-core', 'core', 'proethica'),
        ('engineering-ethics', 'base', 'proethica'), ('NSPE Code of Ethics', 'base', 'proethica'),
        ('ASCE Code of Ethics', 'base', 'proethica'), ('ifc-roles', 'base', 'proethica'),
        ('bfo', 'upper', 'shared'), ('semantic-change-ontology', 'base', 'shared'),
        ('some-upper', 'upper', 'shared'), ('mystery', 'base', None),
    ])
    def test_members_and_rules(self, config, name, otype, expected):
        assert coll.resolve(ont(name, otype), config) == expected

    def test_category_lists(self, config):
        assert coll.resolve(ont('soma', meta={'category': 'Robotics and Automation'}), config) == 'robotics'
        assert coll.resolve(ont('ps-arm', meta={'category': 'Physical Systems'}), config) == 'physical-systems'

    def test_explicit_value_wins_and_unknown_values_are_ignored(self, config):
        assert coll.resolve(ont('bfo', 'upper', meta={'collection': 'robotics'}), config) == 'robotics'
        # The phase 1 value of the robotics rows: unknown, so the category decides
        legacy = ont('dul', meta={'collection': 'robotics-and-automation', 'category': 'Robotics and Automation'})
        assert coll.resolve(legacy, config) == 'robotics'
        assert coll.resolve(ont('mystery', meta={'collection': 'nowhere'}), config) is None

    def test_default_ignores_the_explicit_value(self, config):
        row = ont('bfo', 'upper', meta={'collection': 'robotics'})
        assert coll.resolve(row, config, explicit=False) == 'shared'

    def test_row_dicts(self, config):
        row = {'id': 1, 'name': 'soma', 'ontology_type': 'base', 'source_system': 'external',
               'metadata': {'collection': 'robotics'}}
        assert coll.resolve(row, config) == 'robotics'

    def test_collection_for_category(self, config):
        assert coll.collection_for_category('Robotics and Automation', config) == 'robotics'
        assert coll.collection_for_category('Foundation', config) is None


@pytest.mark.unit
class TestScopes:

    def test_proethica_scope(self, config):
        assert coll.proethica_scope(config) == {'proethica', 'shared', None}

    def test_scope_keys(self, config):
        assert coll.scope_keys('robotics', config) == {'robotics', 'shared'}
        assert coll.scope_keys('hub', config) == {'hub'}
        for key in ('proethica', 'shared', None):
            assert coll.scope_keys(key, config) == coll.proethica_scope(config)

    def test_a_collection_that_imports_sees_no_use_of_a_used_collection(self, config):
        """Physical Systems imports BFO from the hub. The shared collection, which
        robotics uses, holds another copy of BFO and stays outside the scope."""
        assert coll.uses_closure('physical-systems', config) == {'physical-systems', 'robotics', 'shared'}
        assert coll.scope_keys('physical-systems', config) == {'physical-systems', 'robotics', 'hub'}

    def test_family_key(self, config):
        assert coll.family_key('physical-systems', config) == 'physical-systems'
        # The pages of the hub read the index of the collection that imports from it
        assert coll.family_key('hub', config) == 'physical-systems'
        for key in ('proethica', 'shared', 'robotics', 'nowhere', None):
            assert coll.family_key(key, config) is None

    def test_ids_in_scope(self, config):
        rows = [ont('proethica-core', 'core', oid=1), ont('soma', meta={'collection': 'robotics'}, oid=2),
                ont('mystery', oid=3), ont('bfo', 'upper', oid=4)]
        assert coll.ids_in_scope(rows, coll.proethica_scope(config), config) == [1, 3, 4]
        assert coll.ids_in_scope(rows, coll.scope_keys('robotics', config), config) == [2, 4]

    def test_policy_and_embeddings(self, config):
        shared, robotics = ont('bfo', 'upper'), ont('soma', meta={'collection': 'robotics'})
        assert coll.policy_for(shared, config).key == 'proethica'
        assert coll.policy_for(ont('mystery'), config).key == 'proethica'
        assert coll.policy_for(robotics, config).key == 'robotics'
        assert coll.embeddings_allowed(shared, config) and coll.embeddings_allowed(ont('mystery'), config)
        assert not coll.embeddings_allowed(robotics, config)


@pytest.mark.unit
class TestIndexAndLanding:

    def rows(self):
        return [ont('soma', meta={'collection': 'robotics', 'subcategory': 'Activities'}),
                ont('dul', meta={'collection': 'robotics', 'subcategory': 'Upper ontologies'}),
                ont('adas-car', meta={'collection': 'robotics', 'subcategory': 'Automated driving'}),
                ont('knowrob', meta={'collection': 'robotics', 'subcategory': 'Activities'}),
                ont('pmk', meta={'collection': 'robotics'}),
                ont('bfo', 'upper', 'external'), ont('ifc-roles', 'base', 'manual'),
                ont('semantic-change-ontology', 'base', 'external'), ont('mystery')]

    def test_index_entries(self, config):
        entries = coll.index_entries(self.rows(), config=config)
        assert [(e.collection.key, e.count) for e in entries] == [
            ('proethica', 1), ('shared', 2), ('hub', 0), ('robotics', 5)]
        assert [e.collection.key for e in coll.index_entries([], include_private=True, config=config)][-1] \
            == 'physical-systems'
        assert [o.name for o in coll.unassigned(self.rows(), config)] == ['mystery']

    def test_landing_of_one_category(self, config):
        [group] = coll.landing_groups('robotics', self.rows(), config)
        assert group.label is None
        assert [(sub, [o.name for o in rows]) for sub, rows in group.subgroups] == [
            ('Activities', ['knowrob', 'soma']), ('Automated driving', ['adas-car']),
            ('Upper ontologies', ['dul']), (None, ['pmk'])]

    def test_landing_follows_the_listed_subcategories(self, config):
        robotics = replace(config.get('robotics'), subcategories=('Upper ontologies', 'Automated driving'))
        listed = replace(config, collections=tuple(
            robotics if c.key == 'robotics' else c for c in config.collections))
        [group] = coll.landing_groups('robotics', self.rows(), listed)
        assert [sub for sub, _ in group.subgroups] == ['Upper ontologies', 'Automated driving', 'Activities', None]

    def test_landing_by_category(self, config):
        groups = coll.landing_groups('shared', self.rows(), config)
        assert [g.label for g in groups] == ['Foundation', 'External Vocabularies']


@pytest.mark.unit
class TestParseConfig:

    BASE = {'collections': {'proethica': {'title': 'ProEthica'}, 'robotics': {'title': 'Robotics'}}}

    def test_minimal(self):
        cfg = coll.parse_config(self.BASE)
        assert cfg.home == 'index' and cfg.default_collection == 'proethica'
        assert cfg.get('robotics').landing == 'generic' and not cfg.get('robotics').embeddings

    def test_collection_ontology_imports_and_iri_map(self):
        data = {'collections': {**self.BASE['collections'], 'arms': {
            'title': 'Arms', 'uses': ['robotics'], 'imports_from': ['proethica'],
            'collection_ontology': ' https://example.org/arms ', 'iri_map': 'external/arms.tsv'}}}
        cfg = coll.parse_config(data)
        arms = cfg.get('arms')
        assert (arms.collection_ontology, arms.imports_from, arms.iri_map) == (
            'https://example.org/arms', ('proethica',), 'external/arms.tsv')
        assert coll.family_key('arms', cfg) == 'arms'
        assert coll.scope_keys('arms', cfg) == {'arms', 'proethica', 'robotics'}

    def test_graph_views(self):
        data = {'collections': {**self.BASE['collections'], 'arms': {
            'title': 'Arms', 'graph_source_tags': ['URDF', ' MJCF '],
            'graph_views': [{'key': 'parts', 'title': ' Parts  of an arm ', 'modules': ['arm-core', 'arm-parts'],
                             'categories': ['M', 'D']},
                            {'key': 'all', 'title': 'Every class', 'modules': ['arm-core']}]}}}
        arms = coll.parse_config(data).get('arms')
        assert arms.graph_views == (
            coll.GraphView(key='parts', title='Parts of an arm', modules=('arm-core', 'arm-parts'),
                           categories=('M', 'D')),
            coll.GraphView(key='all', title='Every class', modules=('arm-core',), categories=()))
        assert arms.graph_source_tags == ('URDF', 'MJCF')
        plain = coll.parse_config(self.BASE).get('robotics')
        assert plain.graph_views == () and plain.graph_source_tags == ()

    @pytest.mark.parametrize('views, message', [
        ({'key': 'parts'}, 'graph_views must be a list'),
        (['parts'], 'view 1 is not a mapping'),
        ([{'key': 'parts', 'title': 'Parts', 'modules': ['a'], 'colour': 'red'}], 'view 1 has unknown keys colour'),
        ([{'key': 'Two Parts', 'title': 'Parts', 'modules': ['a']}], 'the key of view 1 is not a slug'),
        ([{'title': 'Parts', 'modules': ['a']}], 'the key of view 1 is not a slug'),
        ([{'key': 'parts', 'modules': ['a']}], 'view parts has no title'),
        ([{'key': 'parts', 'title': 'Parts', 'modules': ['a']}, {'key': 'parts', 'title': 'Again', 'modules': ['b']}],
         'two views have the key parts'),
        ([{'key': 'parts', 'title': 'Parts'}], 'view parts names no module'),
        ([{'key': 'parts', 'title': 'Parts', 'modules': 'a'}], 'modules must be a list'),
        ([{'key': 'parts', 'title': 'Parts', 'modules': ['a'], 'categories': 'M'}], 'categories must be a list'),
    ])
    def test_graph_view_errors(self, views, message):
        data = {'collections': {**self.BASE['collections'], 'arms': {'title': 'Arms', 'graph_views': views}}}
        with pytest.raises(coll.CollectionsConfigError, match=message):
            coll.parse_config(data)

    def test_graph_source_tags_are_a_list(self):
        data = {'collections': {**self.BASE['collections'], 'arms': {'title': 'Arms', 'graph_source_tags': 'URDF'}}}
        with pytest.raises(coll.CollectionsConfigError, match='graph_source_tags must be a list'):
            coll.parse_config(data)

    @pytest.mark.parametrize('change, message', [
        ({'collections': {'robotics': {'title': 'R'}}}, 'proethica is required'),
        ({'collections': {'proethica': {'title': 'P', 'uses': ['nowhere']}}}, 'unknown collections'),
        ({'collections': {'proethica': {'title': 'P', 'imports_from': ['nowhere']}}},
         'imports_from names unknown collections'),
        ({'collections': {'proethica': {'title': 'P', 'imports_from': ['proethica']}}}, 'names the collection itself'),
        ({'collections': {'proethica': {'title': 'P', 'members': ['bfo']}, 'shared': {'title': 'S', 'members': ['bfo']}}},
         'listed by'),
        ({'collections': {'proethica': {'title': 'P', 'landing': 'custom'}}}, 'landing'),
        ({'collections': {'proethica': {'title': 'P', 'colour': 'red'}}}, 'unknown keys'),
        ({'collections': {'Pro Ethica': {'title': 'P'}}}, 'not a slug'),
        ({'collections': {'proethica': {}}}, 'title is required'),
        ({'home': 'stack'}, 'home must be'),
        ({'default_collection': 'nowhere'}, 'default_collection'),
    ])
    def test_errors(self, change, message):
        data = {**self.BASE, **change}
        with pytest.raises(coll.CollectionsConfigError, match=message):
            coll.parse_config(data)


@pytest.mark.unit
class TestPublicOverride:

    def test_named_collections_become_public(self, config):
        opened = coll.with_public(config, ['physical-systems'])
        assert opened.get('physical-systems').public and not config.get('physical-systems').public
        assert [e.collection.key for e in coll.index_entries([], config=opened)][-1] == 'physical-systems'
        assert coll.with_public(config, []) is config

    def test_unknown_names_are_an_error(self, config):
        with pytest.raises(coll.CollectionsConfigError, match='unknown collections: nowhere'):
            coll.with_public(config, ['nowhere'])

    def test_the_environment_names_them(self, monkeypatch, tmp_path):
        path = tmp_path / 'collections.yaml'
        path.write_text(coll.CONFIG_PATH.read_text(encoding='utf-8'), encoding='utf-8')
        monkeypatch.setenv(coll.PUBLIC_ENV, 'physical-systems, robotics')
        assert coll.get_config(path).get('physical-systems').public
        assert not coll.get_config().get('physical-systems').public
