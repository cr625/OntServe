from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from web.ontology_routes.helpers import shapes


NS = 'https://example.org/#'


def prop(name, domain, value_type=None):
    return SimpleNamespace(uri=NS + name, domain=domain, range=value_type, properties={},
                           ontology_id=1, comment='')


@pytest.mark.parametrize('focus_page', [True, False])
def test_class_page_property_domains_ranges_and_shape_targets(monkeypatch, focus_page):
    cls, parent, source = (NS + name for name in ('CaseSet', 'InformationContentEntity', 'Library'))
    entity = SimpleNamespace(uri=cls, entity_type='class')
    properties = [
        prop('outgoing', cls),                 # Already in the native fields section
        prop('selfRelation', cls, cls),        # Still meaningful in the incoming direction
        prop('unionDomain', [source, cls]),    # Additional direct domain declaration
        prop('unionRange', source, [parent, cls]),
        prop('ancestorDomain', parent),
        prop('ancestorRange', source, parent),
        prop('unrelated', source),
    ]
    result = Mock()
    result.scalars.return_value.all.return_value = properties
    names, targets, shape_links = Mock(), Mock(), Mock()
    names.all.return_value = [(1, 'vocabulary')]
    targets.all.return_value = [(p.uri, 'vocabulary', None, True) for p in properties]
    shape_links.all.return_value = [(NS+'shapeAttribute', 'vocabulary')]
    execute = Mock(side_effect=[result, names, targets, shape_links])
    monkeypatch.setattr(shapes, 'db', SimpleNamespace(session=SimpleNamespace(execute=execute)))
    ancestors = Mock(return_value=[cls, parent])
    monkeypatch.setattr(shapes, '_class_ancestor_uris_all', ancestors)
    shape_rows = Mock(return_value=([{'uri': NS+'shapeAttribute'}], []))
    monkeypatch.setattr(shapes, '_class_shape_schemas', shape_rows)

    if focus_page:
        fields = [{'property': {'iri': NS+name}} for name in ('outgoing', 'selfRelation')]
        result = shapes.class_property_schema(entity, focus={'fields': fields})
    else:
        result = shapes.class_property_schema(entity)
    groups = {group['data_key']: group for group in result['groups']}
    domains = {row['name'] for row in groups['domain_props']['rows']}
    incoming = {row['name'] for row in groups['referenced_by']['rows']}
    assert groups['definitional']['rows'][0]['path_ontology'] == 'vocabulary'
    if focus_page:
        ancestors.assert_not_called()
        shape_rows.assert_called_once_with([cls])
        assert domains == {'unionDomain'}
        assert incoming == {'selfRelation', 'unionRange'}
        assert groups['referenced_by']['badge'] == 'rdfs:range on this class'
    else:
        ancestors.assert_called_once_with(entity)
        shape_rows.assert_called_once_with([cls, parent])
        assert domains == {'outgoing', 'selfRelation', 'unionDomain', 'ancestorDomain'}
        assert incoming == {'selfRelation', 'unionRange', 'ancestorRange'}
        assert 'ancestor' in groups['referenced_by']['badge']
