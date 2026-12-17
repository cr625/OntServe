"""
Shared parts of the taxonomy pages: the nearest anchor of a class, and the
trees of a set of classes under their primary parents.

The ProEthica level pages (web/level_views.py) use them over the entity rows,
with the nine core components as anchors. The pages of a collection that
declares categories (web/collection_taxonomy.py) use them over the RDF index
of the collection, with the anchor classes of its categories.

Nothing here touches Flask, the database or RDF. A caller passes its own
items with functions that give the identifier, the parents and the sort key
of an item.
"""

from collections import defaultdict, deque
from typing import Any, Callable, Dict, Hashable, Iterable, List, Optional, Tuple


def nearest_anchor(start: Hashable, parents: Callable[[Hashable], Iterable[Hashable]],
                   is_anchor: Callable[[Hashable], bool],
                   rank: Callable[[Hashable], Any]) -> Optional[Hashable]:
    """The anchor that ``start`` reaches in the fewest steps over its asserted
    parents, ``start`` itself included. Among the anchors at that distance the
    one of the lowest ``rank`` is returned, and None when no anchor is reached.
    The search does not pass through an anchor."""
    seen = {start}
    frontier = deque([start])
    while frontier:
        # One breadth-first layer at a time, so the nearest anchor wins
        hits = []
        for _ in range(len(frontier)):
            node = frontier.popleft()
            if is_anchor(node):
                hits.append(node)
                continue
            for parent in parents(node):
                if parent not in seen:
                    seen.add(parent)
                    frontier.append(parent)
        if hits:
            return min(hits, key=rank)
    return None


def primary_forest(items: Iterable[Any], key: Callable[[Any], Hashable],
                   parent: Callable[[Any], Optional[Hashable]],
                   order: Callable[[Any], Any]) -> Tuple[List[Any], Dict[Hashable, List[Any]]]:
    """The items arranged under their primary parents, as ``(roots, children)``.

    An item whose primary parent is not among the items is a root. The roots
    keep the order of the items, and ``children`` maps the identifier of an
    item to the items directly below it. A cycle of primary parents is reached
    from no root, so its first item by ``order`` becomes a root, and the trees
    cover every item once."""
    items = list(items)
    by_key = {key(item): item for item in items}
    present = set(by_key)
    children: Dict[Hashable, List[Any]] = defaultdict(list)
    roots: List[Any] = []
    for item in items:
        above = parent(item)
        if above in present and above != key(item):
            children[above].append(item)
        else:
            roots.append(item)

    reached = set()

    def mark(start: Any) -> None:
        pending = [start]
        while pending:
            item = pending.pop()
            if key(item) not in reached:
                reached.add(key(item))
                pending.extend(children.get(key(item), []))

    for item in roots:
        mark(item)
    for item in sorted(items, key=order):
        if key(item) in reached:
            continue
        # The parents of an item that no root reaches lead into a cycle
        path, current = [], item
        while key(current) not in path:
            path.append(key(current))
            current = by_key[parent(current)]
        cycle = path[path.index(key(current)):]
        first = min((by_key[k] for k in cycle), key=order)
        roots.append(first)
        mark(first)
    return roots, children


def tree(item: Any, children: Dict[Hashable, List[Any]], key: Callable[[Any], Hashable],
         order: Callable[[Any], Any], describe: Callable[[Any], Dict[str, Any]],
         seen: frozenset = frozenset()) -> Dict[str, Any]:
    """One node of a tree: ``describe(item)`` with the nodes of the items below
    it under ``children``, in the order of ``order``. An item is left out below
    itself."""
    seen = seen | {key(item)}
    below = [child for child in sorted(children.get(key(item), []), key=order) if key(child) not in seen]
    node = describe(item)
    node['children'] = [tree(child, children, key, order, describe, seen) for child in below]
    return node


def size(node: Dict[str, Any]) -> int:
    """The number of nodes of a tree."""
    return 1 + sum(size(child) for child in node['children'])
