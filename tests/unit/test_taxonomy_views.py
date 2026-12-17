"""Unit tests for web.taxonomy_views: the nearest anchor of a class and the
trees of a set of items under their primary parents. The items are letters,
and a dictionary gives the parents of each."""

from web.taxonomy_views import nearest_anchor, primary_forest, size, tree


def _anchor(start, parents, anchors):
    """The nearest anchor of ``start``. ``anchors`` lists them from the lowest rank."""
    return nearest_anchor(start, lambda node: parents.get(node, ()), lambda node: node in anchors, anchors.index)


def test_the_anchor_reached_in_the_fewest_steps_wins():
    parents = {'a': ['b', 'c'], 'b': ['near'], 'c': ['d'], 'd': ['far']}
    # The far anchor has the lower rank and stays behind the near one
    assert _anchor('a', parents, ['far', 'near']) == 'near'


def test_the_lowest_rank_wins_among_anchors_at_the_same_distance():
    parents = {'a': ['x', 'y']}
    assert _anchor('a', parents, ['y', 'x']) == 'y'
    assert _anchor('a', parents, ['x', 'y']) == 'x'


def test_a_start_that_is_an_anchor_is_its_own_anchor():
    assert _anchor('a', {'a': ['b']}, ['b', 'a']) == 'a'


def test_no_anchor_is_reached():
    assert _anchor('a', {'a': ['b'], 'b': ['c']}, ['z']) is None
    assert _anchor('a', {}, []) is None


def test_a_cycle_of_parents_ends_the_search():
    parents = {'a': ['b'], 'b': ['c'], 'c': ['a']}
    assert _anchor('a', parents, ['z']) is None
    assert _anchor('a', parents, ['c']) == 'c'


def test_a_class_under_two_parents_reaches_their_common_anchor_once():
    parents = {'a': ['b', 'c'], 'b': ['top'], 'c': ['top']}
    asked = []

    def above(node):
        asked.append(node)
        return parents.get(node, ())
    assert nearest_anchor('a', above, lambda node: node == 'top', lambda node: 0) == 'top'
    # The parents of an anchor are not asked for
    assert asked == ['a', 'b', 'c']


def _forest(items, parent):
    return primary_forest(items, key=lambda item: item, parent=parent.get, order=lambda item: item)


def test_items_are_arranged_under_their_primary_parents():
    roots, children = _forest(['d', 'b', 'a', 'c'], {'b': 'a', 'c': 'a', 'd': 'b'})
    assert roots == ['a']
    assert dict(children) == {'a': ['b', 'c'], 'b': ['d']}


def test_an_item_whose_parent_is_not_among_the_items_is_a_root():
    roots, children = _forest(['c', 'b', 'a'], {'a': 'outside', 'b': 'a', 'c': 'elsewhere'})
    # The roots keep the order of the items
    assert roots == ['c', 'a']
    assert dict(children) == {'a': ['b']}


def test_an_item_that_names_itself_as_its_parent_is_a_root():
    roots, children = _forest(['a', 'b'], {'a': 'a', 'b': 'a'})
    assert roots == ['a'] and dict(children) == {'a': ['b']}


def test_the_first_item_of_a_cycle_becomes_a_root():
    roots, children = _forest(['r', 'z', 'y', 'x', 'w'], {'x': 'z', 'y': 'x', 'z': 'y', 'w': 'x'})
    assert roots == ['r', 'x']
    described = [tree(root, children, lambda i: i, lambda i: i, lambda i: {'label': i}) for root in roots]
    # The trees hold every item once
    assert sum(size(node) for node in described) == 5
    assert described[1] == {'label': 'x', 'children': [
        {'label': 'w', 'children': []},
        {'label': 'y', 'children': [{'label': 'z', 'children': []}]}]}


def test_a_tree_orders_the_children_and_describes_each_item():
    children = {'a': ['c', 'b'], 'b': ['d']}
    node = tree('a', children, key=lambda i: i, order=lambda i: i, describe=lambda i: {'label': i.upper()})
    assert node == {'label': 'A', 'children': [
        {'label': 'B', 'children': [{'label': 'D', 'children': []}]},
        {'label': 'C', 'children': []}]}
    assert size(node) == 4


def test_an_item_is_left_out_below_itself():
    node = tree('a', {'a': ['b'], 'b': ['a', 'c']}, lambda i: i, lambda i: i, lambda i: {'label': i})
    assert node == {'label': 'a', 'children': [{'label': 'b', 'children': [{'label': 'c', 'children': []}]}]}


def test_a_node_without_children_has_the_size_one():
    assert size({'children': []}) == 1
