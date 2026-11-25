"""The label order of the individuals on the generic ontology page
(web/ontology_routes/helpers/display.natural_label_key)."""

from web.ontology_routes.helpers import natural_label_key


def test_numbers_sort_by_value_and_a_label_precedes_its_extensions():
    labels = ['Episode 10', 'Episode 2, descent 1', 'SO-101 arm', 'Episode 2',
              'Episode 2, gripper closure 10', 'Episode 2, gripper closure 9', 'episode 1']
    assert sorted(labels, key=natural_label_key) == [
        'episode 1', 'Episode 2', 'Episode 2, descent 1', 'Episode 2, gripper closure 9',
        'Episode 2, gripper closure 10', 'Episode 10', 'SO-101 arm']


def test_labels_that_start_with_a_number_and_empty_labels_compare():
    labels = ['12 roles', 'Role', '', None, '2 roles']
    assert sorted(labels, key=natural_label_key) == ['', None, '2 roles', '12 roles', 'Role']
