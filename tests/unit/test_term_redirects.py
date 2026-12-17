"""Unit tests for services.term_redirects: the IRI table of a collection, the
page of the term that an earlier entity page named, and the IRI of a term
under its earlier IRI."""

import os

import pytest

from services import collections as coll
from services import term_redirects as redirects

OLD = 'https://example.org/ontology/'
NEW = 'https://example.org/ontology/systems#'
HEADER = 'earlier_iri\tiri\tkind\tearlier_module\tmodule\tchange\n'
ROWS = HEADER + ''.join('\t'.join(row) + '\n' for row in (
    # The term keeps its name and moves to another ontology
    (OLD + 'core#Joint', NEW + 'Joint', 'class', 'core', 'mechanics', 'namespace changed'),
    # The term has another name in the same ontology
    (OLD + 'ranges#range', NEW + 'usesRange', 'object property', 'ranges', 'ranges', 'renamed'),
    # The page of the term is the earlier page
    (OLD + 'core#Robot', NEW + 'Robot', 'class', 'core', 'core', 'namespace changed'),
    # A retired term has no page, and a term of the revision had none before
    (OLD + 'catalog#Entry', '', 'class', 'catalog', '', 'retired'),
    ('', NEW + 'Segment', 'class', '', 'mechanics', 'added'),
))


def _collections(**tables):
    """A collections file in which each named collection has an IRI table."""
    spec = {'proethica': {'title': 'ProEthica'}}
    spec.update({key: {'title': key.title(), 'iri_map': path} for key, path in tables.items()})
    return coll.parse_config({'collections': spec})


def test_the_local_name_of_an_iri():
    assert redirects.local_name(NEW + 'Joint') == 'Joint'
    assert redirects.local_name(OLD + 'core/') == 'core'


def test_the_table_maps_an_earlier_page_to_the_page_of_the_term(tmp_path):
    path = tmp_path / 'map.tsv'
    path.write_text(ROWS, encoding='utf-8')
    assert redirects.read_table(path) == {
        ('core', 'Joint'): ('mechanics', 'Joint'),
        ('ranges', 'range'): ('ranges', 'usesRange'),
    }


def test_a_table_without_a_required_column_is_refused(tmp_path):
    path = tmp_path / 'map.tsv'
    path.write_text('earlier_iri\tiri\tkind\n' + OLD + 'core#Joint\t' + NEW + 'Joint\tclass\n', encoding='utf-8')
    with pytest.raises(ValueError, match='missing columns earlier_module, module'):
        redirects.read_table(path)


def test_a_table_is_read_again_when_its_file_changes(tmp_path):
    path = tmp_path / 'map.tsv'
    assert redirects.table(path) == {}
    path.write_text(ROWS, encoding='utf-8')
    os.utime(path, (1_000, 1_000))
    first = redirects.table(path)
    assert first[('core', 'Joint')] == ('mechanics', 'Joint')
    # The same file gives the table that was read before
    assert redirects.table(path) is first
    path.write_text(HEADER, encoding='utf-8')
    os.utime(path, (2_000, 2_000))
    assert redirects.table(path) == {}


def test_the_target_of_an_earlier_page(tmp_path):
    (tmp_path / 'first.tsv').write_text(ROWS, encoding='utf-8')
    (tmp_path / 'second.tsv').write_text(
        HEADER + '\t'.join((OLD + 'core#Joint', NEW + 'Hinge', 'class', 'core', 'second', 'renamed')) + '\n'
        + '\t'.join((OLD + 'tasks#Task', NEW + 'Task', 'class', 'tasks', 'schema', 'namespace changed')) + '\n',
        encoding='utf-8')
    config = _collections(first='first.tsv', second='second.tsv', third='absent.tsv')
    # The tables are read in the order of the collections
    assert redirects.target('core', 'Joint', config, tmp_path) == ('mechanics', 'Joint')
    assert redirects.target('tasks', 'Task', config, tmp_path) == ('schema', 'Task')
    assert redirects.target('core', 'Robot', config, tmp_path) is None
    assert redirects.target('catalog', 'Entry', config, tmp_path) is None
    assert redirects.target('core', 'Joint', _collections(), tmp_path) is None


def test_the_earlier_iri_of_each_term_that_has_another_iri(tmp_path):
    path = tmp_path / 'map.tsv'
    path.write_text(ROWS, encoding='utf-8')
    # A retired term has no IRI, and a term that the revision added has no earlier one
    assert redirects.read_iris(path) == {
        OLD + 'core#Joint': NEW + 'Joint',
        OLD + 'ranges#range': NEW + 'usesRange',
        OLD + 'core#Robot': NEW + 'Robot',
    }


def test_a_table_without_the_column_of_the_iris_is_refused(tmp_path):
    path = tmp_path / 'map.tsv'
    path.write_text('earlier_iri\tkind\n' + OLD + 'core#Joint\tclass\n', encoding='utf-8')
    with pytest.raises(ValueError, match='missing columns iri'):
        redirects.read_iris(path)


def test_the_moved_iris_of_a_collection(tmp_path):
    (tmp_path / 'first.tsv').write_text(ROWS, encoding='utf-8')
    config = _collections(first='first.tsv', third='absent.tsv')
    moved = redirects.moved_iris(config.get('first'), tmp_path)
    assert moved[OLD + 'core#Joint'] == NEW + 'Joint' and len(moved) == 3
    # The same file gives the table that was read before
    assert redirects.moved_iris(config.get('first'), tmp_path) is moved
    # A collection without a table and a table without a file give no term
    assert redirects.moved_iris(config.get('proethica'), tmp_path) == {}
    assert redirects.moved_iris(config.get('third'), tmp_path) == {}


@pytest.mark.physical_files
def test_the_table_of_physical_systems_is_readable():
    config = coll.get_config()
    path = coll.CONFIG_PATH.parent / config.get('physical-systems').iri_map
    moved = redirects.read_table(path)
    assert moved[('physical-core', 'Joint')] == ('physical-mechanics', 'Joint')
    assert moved[('joint-range', 'range')] == ('joint-range', 'usesRange')
    # No page redirects to itself, and no redirect leads to a page that redirects again
    assert all(earlier != page for earlier, page in moved.items())
    assert not set(moved.values()) & set(moved)
    assert redirects.target('physical-core', 'Joint') == ('physical-mechanics', 'Joint')
    assert redirects.target('physical-core', 'Robot') is None
    # Each term of the table has an IRI of the collection under its earlier IRI
    iris = redirects.moved_iris(config.get('physical-systems'))
    assert iris['https://ontserve.ontorealm.net/ontology/physical-core#Joint'] == (
        'https://ontserve.ontorealm.net/ontology/physical-systems#Joint')
    assert all(iri.startswith('https://ontserve.ontorealm.net/ontology/physical-systems#') for iri in iris.values())
