"""
Collections: the bodies of work whose ontologies OntServe hosts.

A collection groups the ontologies of one project or source and carries their
policy (config/collections.yaml): the landing page, the collections it uses,
whether it is listed, whether its classes receive embeddings, its reasoning
recipe and whether its case ontologies render with the case page. Categories
(services.ontology_categories) classify ontologies within a collection.

A collection can name a collection ontology, which imports its modules and
declares the categories of their terms (web/term_categories.py). Its landing
page and the pages of its ontologies are then generated from the contents of
the ontologies (web/collection_taxonomy.py). ``imports_from`` names the
collections that host the ontologies its members import. The class pages
read an imported ontology as a reference document, and the pages of the
collection see the ontologies of those collections (``scope_keys``).
``iri_map`` names a table of the terms that a revision renamed or moved
(services/term_redirects.py). ``graph_views`` names the views of the graph
page of the collection, each with its modules and the letters of its
categories, and ``graph_source_tags`` the words that the page shows on the
card of a class whose definition source contains them (web/collection_graph.py).

Every ontology resolves to one collection key or to None, in this order:
``metadata.collection`` when it names a configured collection, the
``members`` list of a collection, the ``categories`` list of a collection
(matched against the category resolution), then the rules of
``DEFAULT_RULES``. Nothing here touches Flask or the database: the functions
accept the objects that services.ontology_categories accepts (the
``Ontology`` model, a row dict with a ``metadata`` key, a test stub).

The ProEthica scope is the ProEthica collection, the collections it uses
(transitively) and the ontologies of no collection. The lookups ProEthica
depends on consider the rows of this scope only, so an ontology of another
collection that declares the same IRI, fragment or label does not answer
them. An ontology of no collection stays in the scope, as every ontology was
before collections existed.
"""

import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

import yaml

from services import ontology_categories as categories
from services import proethica_stack as stack

CONFIG_PATH = Path(__file__).resolve().parent.parent / 'config' / 'collections.yaml'

COLLECTION_KEY = categories.COLLECTION_KEY   # metadata key of an explicit collection
PROETHICA = 'proethica'
SHARED = 'shared'

HOME_INDEX = 'index'
HOME_DEFAULT = 'default_collection'
LANDINGS = ('proethica_stack', 'generic')
REASONING = ('proethica_merged', 'none')
VISIBILITY = ('public', 'private')
PUBLIC_ENV = 'ONTSERVE_PUBLIC_COLLECTIONS'   # collections that this deployment opens


class CollectionsConfigError(ValueError):
    """A collections file that does not follow the schema."""


@dataclass(frozen=True)
class GraphView:
    key: str
    title: str
    modules: Tuple[str, ...]
    categories: Tuple[str, ...] = ()    # the letters of the categories, none for every category


@dataclass(frozen=True)
class Collection:
    key: str
    title: str
    description: str = ''
    landing: str = 'generic'
    uses: Tuple[str, ...] = ()
    default_visibility: str = 'public'
    embeddings: bool = False
    reasoning: str = 'none'
    case_view: bool = False
    categories: Tuple[str, ...] = ()
    members: Tuple[str, ...] = ()
    subcategories: Tuple[str, ...] = ()
    collection_ontology: Optional[str] = None
    imports_from: Tuple[str, ...] = ()
    iri_map: Optional[str] = None
    graph_views: Tuple[GraphView, ...] = ()
    graph_source_tags: Tuple[str, ...] = ()

    @property
    def public(self) -> bool:
        return self.default_visibility == 'public'


@dataclass(frozen=True)
class CollectionsConfig:
    home: str
    default_collection: str
    collections: Tuple[Collection, ...]

    @property
    def by_key(self) -> Dict[str, Collection]:
        return {c.key: c for c in self.collections}

    def get(self, key: Optional[str]) -> Optional[Collection]:
        return self.by_key.get(key) if key else None


_FIELDS = {'title', 'description', 'landing', 'uses', 'default_visibility', 'embeddings',
           'reasoning', 'case_view', 'categories', 'members', 'subcategories', 'collection_ontology',
           'imports_from', 'iri_map', 'graph_views', 'graph_source_tags'}
_VIEW_FIELDS = {'key', 'title', 'modules', 'categories'}


def _names(value: Any, where: str) -> Tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise CollectionsConfigError(f'{where} must be a list')
    return tuple(str(v).strip() for v in value if str(v).strip())


def _graph_views(value: Any, where: str) -> Tuple[GraphView, ...]:
    """The views of the graph page of a collection. A view has a key, a title
    and at least one module, and the keys of a collection differ."""
    if value is None:
        return ()
    if not isinstance(value, list):
        raise CollectionsConfigError(f'{where} must be a list')
    views = []
    for position, spec in enumerate(value, start=1):
        if not isinstance(spec, dict):
            raise CollectionsConfigError(f'{where}: view {position} is not a mapping')
        extra = sorted(set(spec) - _VIEW_FIELDS)
        if extra:
            raise CollectionsConfigError(f"{where}: view {position} has unknown keys {', '.join(extra)}")
        key, title = str(spec.get('key') or ''), ' '.join(str(spec.get('title') or '').split())
        if not key or categories.slugify(key) != key:
            raise CollectionsConfigError(f'{where}: the key of view {position} is not a slug')
        if not title:
            raise CollectionsConfigError(f'{where}: view {key} has no title')
        if key in {view.key for view in views}:
            raise CollectionsConfigError(f'{where}: two views have the key {key}')
        modules = _names(spec.get('modules'), f'{where}.{key}.modules')
        if not modules:
            raise CollectionsConfigError(f'{where}: view {key} names no module')
        views.append(GraphView(key=key, title=title, modules=modules,
                               categories=_names(spec.get('categories'), f'{where}.{key}.categories')))
    return tuple(views)


def parse_config(data: Any) -> CollectionsConfig:
    """Check a loaded collections file and return it."""
    if not isinstance(data, dict):
        raise CollectionsConfigError('the collections file is not a mapping')
    raw = data.get('collections')
    if not isinstance(raw, dict) or not raw:
        raise CollectionsConfigError('collections must be a non-empty mapping')
    items = []
    for key, spec in raw.items():
        key = str(key)
        if categories.slugify(key) != key:
            raise CollectionsConfigError(f'collection key {key} is not a slug')
        spec = spec or {}
        extra = sorted(set(spec) - _FIELDS)
        if extra:
            raise CollectionsConfigError(f"{key}: unknown keys {', '.join(extra)}")
        title = str(spec.get('title') or '').strip()
        if not title:
            raise CollectionsConfigError(f'{key}: title is required')
        item = Collection(
            key=key, title=title, description=' '.join(str(spec.get('description') or '').split()),
            landing=str(spec.get('landing') or 'generic'),
            uses=_names(spec.get('uses'), f'{key}.uses'),
            default_visibility=str(spec.get('default_visibility') or 'public'),
            embeddings=bool(spec.get('embeddings', False)),
            reasoning=str(spec.get('reasoning') or 'none'),
            case_view=bool(spec.get('case_view', False)),
            categories=_names(spec.get('categories'), f'{key}.categories'),
            members=_names(spec.get('members'), f'{key}.members'),
            subcategories=_names(spec.get('subcategories'), f'{key}.subcategories'),
            collection_ontology=(str(spec['collection_ontology']).strip()
                                 if spec.get('collection_ontology') else None),
            imports_from=_names(spec.get('imports_from'), f'{key}.imports_from'),
            iri_map=str(spec['iri_map']).strip() if spec.get('iri_map') else None,
            graph_views=_graph_views(spec.get('graph_views'), f'{key}.graph_views'),
            graph_source_tags=_names(spec.get('graph_source_tags'), f'{key}.graph_source_tags'),
        )
        for field, value, allowed in (('landing', item.landing, LANDINGS), ('reasoning', item.reasoning, REASONING),
                                      ('default_visibility', item.default_visibility, VISIBILITY)):
            if value not in allowed:
                raise CollectionsConfigError(f"{key}.{field} must be one of {', '.join(allowed)}: {value}")
        items.append(item)
    keys = {c.key for c in items}
    if PROETHICA not in keys:
        raise CollectionsConfigError(f'the collection {PROETHICA} is required')
    seen_members: Dict[str, str] = {}
    seen_categories: Dict[str, str] = {}
    for c in items:
        for field, names in (('uses', c.uses), ('imports_from', c.imports_from)):
            unknown = sorted(set(names) - keys)
            if unknown:
                raise CollectionsConfigError(f"{c.key}.{field} names unknown collections: {', '.join(unknown)}")
        if c.key in c.imports_from:
            raise CollectionsConfigError(f'{c.key}.imports_from names the collection itself')
        for name, seen, what in [(m, seen_members, 'member') for m in c.members] + \
                                [(k, seen_categories, 'category') for k in c.categories]:
            if name in seen:
                raise CollectionsConfigError(f'{what} {name} is listed by {seen[name]} and {c.key}')
            seen[name] = c.key
    home = str(data.get('home') or HOME_INDEX)
    if home not in (HOME_INDEX, HOME_DEFAULT):
        raise CollectionsConfigError(f'home must be {HOME_INDEX} or {HOME_DEFAULT}: {home}')
    default = str(data.get('default_collection') or PROETHICA)
    if default not in keys:
        raise CollectionsConfigError(f'default_collection names an unknown collection: {default}')
    return CollectionsConfig(home=home, default_collection=default, collections=tuple(items))


def with_public(config: CollectionsConfig, keys: Iterable[str]) -> CollectionsConfig:
    """The config with the named collections public. A deployment names in
    ``PUBLIC_ENV`` the collections that it opens to every visitor although
    the file keeps them private."""
    keys = {str(k).strip() for k in keys} - {''}
    unknown = sorted(keys - set(config.by_key))
    if unknown:
        raise CollectionsConfigError(f"{PUBLIC_ENV} names unknown collections: {', '.join(unknown)}")
    if not keys:
        return config
    return replace(config, collections=tuple(
        replace(c, default_visibility='public') if c.key in keys else c for c in config.collections))


_CACHE: Dict[str, Tuple[Optional[float], CollectionsConfig]] = {}


def get_config(path: Optional[Path] = None) -> CollectionsConfig:
    """The collections file, read again when its modification time changes.
    The collections that ``PUBLIC_ENV`` names (separated by commas or spaces)
    are public in the result."""
    path = Path(path or CONFIG_PATH)
    mtime = path.stat().st_mtime if path.exists() else None
    cached = _CACHE.get(str(path))
    if cached is None or cached[0] != mtime:
        if mtime is None:
            raise CollectionsConfigError(f'collections file not found: {path}')
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
        opened = os.environ.get(PUBLIC_ENV, '').replace(',', ' ').split()
        _CACHE[str(path)] = (mtime, with_public(parse_config(data), opened))
    return _CACHE[str(path)][1]


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------

def _attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _is_proethica(ontology: Any) -> bool:
    """The case ontologies, the proethica- names and the ontologies of the stack."""
    name = str(_attr(ontology, 'name', '') or '')
    return (_attr(ontology, 'ontology_type') == 'case'
            or bool(categories.case_id_from_name(name))
            or name.startswith('proethica-')
            or stack.level_for(name) is not None
            or name in stack.SUPPORT_NAMES
            or name in (stack.CASES_VOCABULARY, stack.CASES_CODE))


Rule = Tuple[Callable[[Any], bool], str]

DEFAULT_RULES: Sequence[Rule] = (
    (_is_proethica, PROETHICA),
    (lambda o: _attr(o, 'ontology_type') == 'upper', SHARED),
)


def resolve(ontology: Any, config: Optional[CollectionsConfig] = None,
            rules: Sequence[Rule] = DEFAULT_RULES, explicit: bool = True) -> Optional[str]:
    """The collection key of one ontology, or None when nothing assigns it.
    With ``explicit=False`` the metadata value is ignored, which gives the
    default the settings page shows."""
    config = config or get_config()
    keys = config.by_key
    value = categories.collection_of(ontology) if explicit else None
    if value in keys:
        return value
    name = str(_attr(ontology, 'name', '') or '')
    for c in config.collections:
        if name in c.members:
            return c.key
    category = categories.resolve(ontology).category
    for c in config.collections:
        if category in c.categories:
            return c.key
    for predicate, key in rules:
        try:
            if predicate(ontology) and key in keys:
                return key
        except Exception:
            continue
    return None


def collection_for_category(category: str, config: Optional[CollectionsConfig] = None) -> Optional[str]:
    """The collection whose ``categories`` list names this category, or None."""
    config = config or get_config()
    return next((c.key for c in config.collections if category in c.categories), None)


def uses_closure(key: str, config: Optional[CollectionsConfig] = None) -> FrozenSet[str]:
    """The collection and every collection it uses, directly or through another."""
    config = config or get_config()
    seen, todo = set(), [key]
    while todo:
        current = todo.pop()
        if current in seen or config.get(current) is None:
            continue
        seen.add(current)
        todo.extend(config.get(current).uses)
    return frozenset(seen)


def family_key(key: Optional[str], config: Optional[CollectionsConfig] = None) -> Optional[str]:
    """The collection whose RDF index serves the class pages of collection
    ``key`` (web.class_hierarchy_display): the collection itself when it names
    a collection ontology or imports from other collections, else the first
    collection in file order that imports from it, else None."""
    config = config or get_config()
    collection = config.get(key)
    if collection is None:
        return None
    if collection.collection_ontology or collection.imports_from:
        return collection.key
    return next((c.key for c in config.collections if key in c.imports_from), None)


def proethica_scope(config: Optional[CollectionsConfig] = None) -> FrozenSet[Optional[str]]:
    """The collection keys of the ProEthica scope, None (no collection) included."""
    return uses_closure(PROETHICA, config) | {None}


def scope_keys(key: Optional[str], config: Optional[CollectionsConfig] = None) -> FrozenSet[Optional[str]]:
    """The keys whose ontologies the pages of collection ``key`` see: the
    ProEthica scope for a key inside it, else the collection and those it uses.
    A collection that imports from other collections sees itself, those
    collections and the collections it names under ``uses``. The uses of a
    used collection stay outside, so its pages read an imported IRI from the
    collection that hosts the import and from no other."""
    config = config or get_config()
    base = proethica_scope(config)
    if key in base:
        return base
    collection = config.get(key)
    if collection is not None and collection.imports_from:
        return frozenset({key, *collection.imports_from, *collection.uses})
    return uses_closure(key, config)


def scope_of(ontology: Any, config: Optional[CollectionsConfig] = None) -> FrozenSet[Optional[str]]:
    """scope_keys of the collection of an ontology, the ProEthica scope for None."""
    config = config or get_config()
    return scope_keys(resolve(ontology, config) if ontology is not None else None, config)


def ids_in_scope(ontologies: Iterable[Any], keys: FrozenSet[Optional[str]],
                 config: Optional[CollectionsConfig] = None) -> List[int]:
    config = config or get_config()
    return [_attr(o, 'id') for o in ontologies if resolve(o, config) in keys]


def policy_for(ontology: Any, config: Optional[CollectionsConfig] = None) -> Collection:
    """The collection whose policy applies to an ontology: the ProEthica
    collection for every ontology of the ProEthica scope, so its shared and
    unassigned ontologies keep the ProEthica behaviour, else its own collection."""
    config = config or get_config()
    key = resolve(ontology, config)
    if key in proethica_scope(config):
        return config.get(PROETHICA)
    return config.get(key)


def is_private(ontology: Any, config: Optional[CollectionsConfig] = None) -> bool:
    """True when the collection of an ontology is not public on this
    deployment (``default_visibility`` and ``PUBLIC_ENV``). The web app then
    serves the ontology to signed-in users only (web/collection_access.py).
    An ontology of no collection is public."""
    config = config or get_config()
    collection = config.get(resolve(ontology, config))
    return collection is not None and not collection.public


def embeddings_allowed(ontology: Any, config: Optional[CollectionsConfig] = None) -> bool:
    """True when the class rows of an ontology receive embeddings: the setting
    of its own collection, and True for an ontology of no collection."""
    config = config or get_config()
    key = resolve(ontology, config)
    return True if key is None else config.get(key).embeddings


# ---------------------------------------------------------------------------
# Index and landing pages
# ---------------------------------------------------------------------------

@dataclass
class IndexEntry:
    collection: Collection
    ontologies: List[Any]

    @property
    def count(self) -> int:
        return len(self.ontologies)


def index_entries(ontologies: Iterable[Any], include_private: bool = False,
                  config: Optional[CollectionsConfig] = None) -> List[IndexEntry]:
    """The collections in file order with their ontologies. A collection that
    is not public is included only with ``include_private``."""
    config = config or get_config()
    members: Dict[Optional[str], List[Any]] = {}
    for o in ontologies:
        members.setdefault(resolve(o, config), []).append(o)
    return [IndexEntry(c, members.get(c.key, [])) for c in config.collections
            if c.public or include_private]


def unassigned(ontologies: Iterable[Any], config: Optional[CollectionsConfig] = None) -> List[Any]:
    """The ontologies of no collection."""
    config = config or get_config()
    return [o for o in ontologies if resolve(o, config) is None]


@dataclass
class MemberGroup:
    label: Optional[str]            # category label, None when the collection has one category
    subgroups: List[Tuple[Optional[str], List[Any]]]

    @property
    def labelled(self) -> bool:
        """True when a subgroup carries a subcategory."""
        return any(sub for sub, _ in self.subgroups)


def landing_groups(key: str, ontologies: Iterable[Any],
                   config: Optional[CollectionsConfig] = None) -> List[MemberGroup]:
    """The ontologies of one collection by category (catalog order) and
    subcategory, names sorted. The subcategories that the collection lists
    come first in that order, the others follow in alphabetical order and
    the unlabelled ones come last."""
    config = config or get_config()
    collection = config.get(key)
    listed = {s: i for i, s in enumerate(collection.subcategories)} if collection else {}
    rows = sorted((o for o in ontologies if resolve(o, config) == key),
                  key=lambda o: (str(_attr(o, 'name', '') or '').lower()))
    groups = []
    for grp in categories.group_ontologies(rows):
        subs: Dict[Optional[str], List[Any]] = {}
        for o in grp.ontologies:
            subs.setdefault(categories.resolve(o).subcategory, []).append(o)
        # grp.subgroups is alphabetical with None last, and the sort is stable
        ordered = sorted((s for s, _ in grp.subgroups),
                         key=lambda s: (s is None, listed.get(s, len(listed))))
        groups.append(MemberGroup(grp.category.label, [(s, subs[s]) for s in ordered]))
    if len(groups) == 1:
        groups[0].label = None
    return groups
