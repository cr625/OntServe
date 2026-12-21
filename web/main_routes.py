"""
Main routes for OntServe web application.

Handles the home page, the collections index and landing pages, the graph
page and the case index of a collection, health check, search, and error
handlers.
"""

import logging
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

import yaml
from flask import Blueprint, abort, render_template, request, jsonify, current_app, redirect, url_for, send_file
from flask_login import current_user
from sqlalchemy import select, func, or_

from web.models import db, Ontology, OntologyEntity
from web.collection_access import hidden_ids
from web.level_views import headline_counts
from services import collections as coll
from services import ontology_categories as categories
from services import proethica_stack as stack
from services import term_redirects
from services.ontology_credit import credit_for

logger = logging.getLogger(__name__)

main_bp = Blueprint('main', __name__)

PUBLICATIONS_PATH = Path(__file__).resolve().parent.parent / 'config' / 'publications.yaml'


@lru_cache(maxsize=1)
def load_publications():
    """The publications list of config/publications.yaml, read once per process."""
    try:
        data = yaml.safe_load(PUBLICATIONS_PATH.read_text(encoding='utf-8')) or {}
    except (OSError, yaml.YAMLError) as exc:
        logger.warning('Publications list not loaded: %s', exc)
        return ()
    return tuple(p for p in data.get('publications') or []
                 if isinstance(p, dict) and p.get('title'))


_counts_cache = {'at': 0.0, 'value': None}


def cached_headline_counts():
    """headline_counts, kept per process for HEADLINE_COUNTS_TTL seconds: the
    counts change only when a sync or a commit rewrites the entity rows."""
    ttl = current_app.config.get('HEADLINE_COUNTS_TTL', 300)
    now = time.monotonic()
    if _counts_cache['value'] is None or now - _counts_cache['at'] >= ttl:
        _counts_cache['value'] = headline_counts(db.session)
        _counts_cache['at'] = now
    return _counts_cache['value']


def collections_index_url():
    """The URL of the collections index: / when / renders it, else /collections."""
    return url_for('main.index') if coll.get_config().home == coll.HOME_INDEX else url_for('main.collections_index')


def _all_ontologies():
    return db.session.execute(select(Ontology).order_by(Ontology.name)).scalars().all()


def _render_stack(canonical_url=None):
    """The landing page of the ProEthica collection: the ProEthica stack
    (services.proethica_stack) over the ontologies of the ProEthica scope, the
    four levels with their headline counts, the cases by decade, and every
    other ontology of the scope in a Reference list."""
    config = coll.get_config()
    scope = coll.proethica_scope(config)
    ontologies = [o for o in _all_ontologies() if coll.resolve(o, config) in scope]
    partition = stack.partition(ontologies)
    case_groups = categories.group_ontologies(partition.cases)
    publications = load_publications()
    return render_template('index.html',
                           stack=partition,
                           counts=cached_headline_counts(),
                           case_group=case_groups[0] if case_groups else None,
                           publications=publications,
                           total_count=len(ontologies),
                           canonical_url=canonical_url)


def _render_index(canonical_url=None):
    """The collections index: the default collection first and in full, then
    the other collections. Signed-in users also see the collections that are
    not public and the ontologies of no collection."""
    config = coll.get_config()
    ontologies = _all_ontologies()
    signed_in = current_user.is_authenticated
    entries = coll.index_entries(ontologies, include_private=signed_in, config=config)
    lead = next((e for e in entries if e.collection.key == config.default_collection), None)
    others = [e for e in entries if e is not lead]
    cases = [o for o in lead.ontologies if o.category == stack.CASES_CATEGORY] if lead else []
    return render_template('collections.html',
                           lead=lead,
                           others=others,
                           case_count=len(cases),
                           unassigned=coll.unassigned(ontologies, config) if signed_in else [],
                           canonical_url=canonical_url)


def _collection_modules(collection):
    """The indexed family and its module inventory, shared by the map and its documentation."""
    from web.class_hierarchy_display import family_index
    from web.collection_taxonomy import landing_view, scheme_of
    index = family_index(collection.key) if collection.collection_ontology else None
    scheme = scheme_of(index, collection.collection_ontology)
    return index, landing_view(index, scheme) if scheme is not None else None


def _render_modules(collection, config, ontologies, canonical_url=None):
    """The landing page of a collection that declares categories: its modules
    in the order that its collection ontology states, generated from the
    contents of the ontologies (web.collection_taxonomy). None when the
    collection names no collection ontology or the stored ontologies do not
    hold its categories."""
    from web.case_base_display import hosted_case_base, root_case_documents
    from web.collection_cases import declarations, landing_cases
    from web.physical_collection import bfo_graph, bfo_overview, module_sections
    index, view = _collection_modules(collection)
    if view is None:
        return None
    libraries, case_counts, physical_modules, hierarchy = [], None, None, None
    graph, class_modules, topic = None, None, None
    if collection.key == 'physical-systems' and 'physical-core' in index.docs:
        # Keep links to the earlier set and model views working on the library page.
        browse = request.args.get('browse')
        if browse in ('sets', 'model') and 'physical-case-library' in index.docs:
            return redirect(url_for('ontology.ontology_detail_or_uri_resolution', ontology_name='physical-case-library',
                                    browse=browse, _anchor='case-library'))
        modules = view['modules']
        class_modules = [m for m in modules if index.defined(m['name'])[0]]
        topic = request.args.get('topic')
        if topic and topic not in {m['name'] for m in class_modules}:
            abort(404)
        physical_modules = module_sections(modules)
        hierarchy = bfo_overview(index, modules, physical_modules, topic=topic, include_individuals=False)
        if hierarchy and request.args.get('layout') != 'tree':
            graph = bfo_graph(index, hierarchy, collection.graph_source_tags)
    else:
        roots = {iri.rstrip('/#') for iri in root_case_documents(index.g)}
        libraries = [base for o in ontologies
                     if o.base_uri and o.base_uri.rstrip('/#') in roots and coll.resolve(o, config) == collection.key
                     and (base := hosted_case_base(o))]
        declared = declarations(index, collection.collection_ontology)
        case_counts = landing_cases(index, declared) if declared is not None else None
    return render_template('collection_stack.html', collection=collection, view=view,
                           physical_modules=physical_modules, hierarchy=hierarchy, bfo_diagram=graph,
                           class_modules=class_modules, class_topic=topic, has_schema='physical-schema' in index.docs,
                           case_library=libraries, landing_cases=case_counts,
                           imports_from=[config.get(key) for key in collection.imports_from],
                           uses=[config.get(key) for key in collection.uses],
                           canonical_url=canonical_url)


def _render_landing(collection, canonical_url=None):
    """The landing page of one collection: the ProEthica stack, the modules
    of a collection that declares categories, or the members by category and
    subcategory with the summary of their credit."""
    if collection.landing == 'proethica_stack':
        return _render_stack(canonical_url)
    config = coll.get_config()
    ontologies = _all_ontologies()
    modules = _render_modules(collection, config, ontologies, canonical_url)
    if modules is not None:
        return modules
    groups = coll.landing_groups(collection.key, ontologies, config)
    members = [o for group in groups for _, rows in group.subgroups for o in rows]
    return render_template('collection_landing.html',
                           collection=collection,
                           groups=groups,
                           credits={o.name: credit_for(o) for o in members},
                           member_count=len(members),
                           uses=[config.get(key) for key in collection.uses],
                           canonical_url=canonical_url)


@main_bp.route('/collections')
def collections_index():
    """The collections index, at / as well when / renders it (config/collections.yaml, home)."""
    config = coll.get_config()
    return _render_index(url_for('main.index') if config.home == coll.HOME_INDEX else None)


@main_bp.route('/collections/<key>')
def collection_landing(key):
    """The landing page of a collection. A collection that is not public
    answers signed-in users only. The default collection carries a canonical
    link to / when / renders its landing page."""
    config = coll.get_config()
    collection = config.get(key)
    if collection is None or not (collection.public or current_user.is_authenticated):
        abort(404)
    at_home = config.home == coll.HOME_DEFAULT and key == config.default_collection
    return _render_landing(collection, url_for('main.index') if at_home else None)


@main_bp.get('/collections/<key>/term')
def collection_term(key):
    """Open the entity page for a full IRI in the collection."""
    from rdflib import URIRef
    from web.class_hierarchy_display import family_index

    iri = request.args.get('iri')
    collection = coll.get_config().get(key)
    if not iri or collection is None or not (collection.public or current_user.is_authenticated):
        abort(404)
    index = family_index(key)
    node = URIRef(iri)
    if index is None or node not in index.owners:
        abort(404)
    term = index.term(node)
    if not term['owner']:
        abort(404)
    return redirect(url_for('ontology.entity_detail', ontology_name=term['owner'], fragment=term['fragment']))


@main_bp.route('/collections/<key>/about')
def collection_about(key):
    """Documentation of the Physical Systems collection, from its current imports and BFO coverage."""
    config = coll.get_config()
    collection = config.get(key)
    if key != 'physical-systems' or collection is None or not (collection.public or current_user.is_authenticated):
        abort(404)
    from rdflib import DCTERMS, URIRef
    from web.physical_collection import bfo_overview, module_sections
    index, view = _collection_modules(collection)
    if view is None:
        abort(404)
    hierarchy = bfo_overview(index, view['modules'], module_sections(view['modules']))
    foundations = []
    for name in index.doc_imports.get('physical-core', ()):
        if name in index.references:
            header = index.headers[name]
            title = index.text(URIRef(header['iri']), DCTERMS.title)
            foundations.append({'name': name, 'label': title or header['label'] or name})
    return render_template('physical_collection_about.html', collection=collection, view=view,
                           coverage=hierarchy['coverage'] if hierarchy else None, foundations=foundations,
                           imports_from=[config.get(k) for k in collection.imports_from],
                           uses=[config.get(k) for k in collection.uses])


@lru_cache(maxsize=64)
def _declared_terms(binding, version_id, content_hash):
    """The terms that one stored version declares with a type, and the version
    that its header states. None for a text that does not parse as Turtle. The
    result is kept by the identifier and the digest of the version."""
    from rdflib import Graph, OWL, RDF, URIRef
    from web.models import OntologyVersion
    try:
        graph = Graph().parse(data=db.session.get(OntologyVersion, version_id).content, format='turtle')
    except Exception as exc:    # rdflib raises several kinds of error for a text it cannot read
        logger.warning('Version %s not read for the graph page: %s', version_id, exc)
        return None
    header = next((h for h in sorted(graph.subjects(RDF.type, OWL.Ontology)) if isinstance(h, URIRef)), None)
    stated = graph.value(header, OWL.versionInfo) if header is not None else None
    terms = frozenset(s for s in graph.subjects(RDF.type, None) if isinstance(s, URIRef))
    return terms, ' '.join(str(stated).split()) if stated is not None else ''


def _earlier_versions(names, moved):
    """For each named ontology with a stored version before its current one:
    the terms that the version before declares and the version that it states.
    A term that the version before declares under an earlier IRI (``moved``,
    services.term_redirects.moved_iris) is among them under its IRI as well."""
    from rdflib import URIRef
    from web.models import OntologyVersion
    rows = db.session.execute(
        select(Ontology.name, OntologyVersion.id, OntologyVersion.version_number, OntologyVersion.is_current,
               OntologyVersion.content_hash)
        .join(OntologyVersion, OntologyVersion.ontology_id == Ontology.id)
        .where(Ontology.name.in_(list(names)))
        .order_by(Ontology.name, OntologyVersion.version_number)).all()
    found = {}
    for name in names:
        versions = [row for row in rows if row[0] == name]
        current = next((row[2] for row in versions if row[3]), None)
        before = [row for row in versions if current is not None and row[2] < current]
        if before:
            read = _declared_terms(str(db.engine.url), before[-1][1], before[-1][4])
            if read is not None:
                terms, stated = read
                found[name] = (terms | {URIRef(moved[str(term)]) for term in terms if str(term) in moved}, stated)
    return found


def _listed(name):
    """The values of a query parameter, given several times or separated by commas."""
    return [part.strip() for value in request.args.getlist(name) for part in value.split(',') if part.strip()]


@main_bp.route('/collections/<key>/graph')
def collection_graph(key):
    """The graph page of a collection that declares categories
    (web.collection_graph): the classes of some of its modules as cards, drawn
    from the stored ontologies on each request.

    Without a parameter the page draws the first view of the collection
    (config/collections.yaml, graph_views) that names a stored module, or the
    first module of the collection in every category where it names no such
    view. ``view`` names another of these views. ``modules`` replaces the
    modules of the view and ``categories`` the letters of its categories,
    each given several times or separated by commas, and ``modules`` alone
    draws every category. With ``compare=previous`` the page marks each term
    that the current version of a module declares and the version before
    does not. A term that the version before declares under an earlier IRI,
    which the IRI table of the collection states (config/collections.yaml,
    iri_map), has no mark."""
    config = coll.get_config()
    collection = config.get(key)
    if collection is None or not (collection.public or current_user.is_authenticated):
        abort(404)
    from web.class_hierarchy_display import family_index
    from web.collection_graph import graph_view
    from web.collection_taxonomy import landing_view, scheme_of
    index = family_index(collection.key) if collection.collection_ontology else None
    scheme = scheme_of(index, collection.collection_ontology)
    if scheme is None:
        abort(404)
    landing = landing_view(index, scheme)
    stored = [entry['name'] for entry in landing['modules'] + landing['others']]
    views = [view for view in collection.graph_views if set(view.modules) & set(stored)]
    modules, letters, wanted = _listed('modules'), _listed('categories'), request.args.get('view')
    declared = next((view for view in views if view.key == wanted), None) if wanted else (views[0] if views else None)
    if wanted and declared is None:
        abort(404)
    # A request that names modules or categories has a view of its own
    chosen = None if modules or letters else declared
    if chosen is not None:
        letters = chosen.categories
    if not modules:
        modules = declared.modules if declared is not None else stored[:1]
    compare = request.args.get('compare') == 'previous'
    earlier = (_earlier_versions([name for name in stored if name in modules], term_redirects.moved_iris(collection))
               if compare else {})
    view = graph_view(index, scheme, modules, letters, {name: terms for name, (terms, _) in earlier.items()},
                      collection.graph_source_tags)
    if view is None:
        abort(404)
    drawn = {module['name'] for module in view['modules']}
    shown = {category['letter'] for category in view['categories']}
    return render_template(
        'collection_graph.html',
        collection=collection, view=view, chosen=chosen, views=views, compare=compare,
        choices={'modules': [{**entry, 'drawn': entry['name'] in drawn}
                             for entry in landing['modules'] + landing['others']],
                 'categories': [{'letter': c.letter, 'label': c.label, 'meta': c.meta, 'drawn': c.letter in shown}
                                for c in scheme.categories]},
        compared=[{**module, 'earlier': earlier[module['name']][1]}
                  for module in view['modules'] if module['name'] in earlier],
        source_tags=collection.graph_source_tags)


@main_bp.route('/collections/<key>/case-facets', defaults={'ontology_facets': True}, endpoint='collection_case_facets')
@main_bp.route('/collections/<key>/cases', strict_slashes=False)
@main_bp.route('/collections/<key>/cases/<path:reader_path>')
def collection_cases(key, ontology_facets=False, reader_path=''):
    """The case index of a collection whose collection ontology declares
    facets of its cases (web.collection_cases): the facets with their values,
    and the list of the cases that have the selected values.

    Each parameter other than ``page`` names a facet by its key, and its value
    is the key of a value of the facet, of a pair, or ``-`` for the cases
    without a value. A parameter with an empty value counts as absent, and of
    two values of one parameter the first counts. The page answers 404 for a
    parameter that names no facet and for a value that no case has."""
    config = coll.get_config()
    collection = config.get(key)
    if collection is None or not (collection.public or current_user.is_authenticated):
        abort(404)
    if ontology_facets and key != 'physical-systems':
        abort(404)
    if reader_path and key != 'physical-systems':
        abort(404)
    if key == 'physical-systems' and not ontology_facets:
        from web.physical_case_reader import serve
        response = serve(reader_path)
        if response is not None:
            return response
        if reader_path:
            abort(404)
        # Legacy facet addresses use compact term keys; the shared map uses full IRIs.
        term_filters = {'task', 'hardware', 'rule', 'policy-type', 'policy', 'case-type', 'element-type'}
        map_filters = term_filters | {'q', 'module', 'record', 'outcome', 'shared', 'focus', 'passedTask'}
        compact = any(value and not value.startswith(('https://', 'http://', 'urn:'))
                      for name in term_filters for value in request.args.getlist(name))
        catalog = Path(current_app.config['PHYSICAL_CASE_CATALOG'])
        if set(request.args) <= map_filters and not compact:
            reader = current_app.config.get('PHYSICAL_CASE_READER_ORIGIN')
            if reader:
                query = urlencode(list(request.args.items(multi=True)))
                return redirect(reader + '/experiments/catalog/' + ('?' + query if query else ''))
            if catalog.is_file():
                return send_file(catalog, mimetype='text/html', max_age=0)
    from web.class_hierarchy_display import family_index
    from web.collection_cases import declarations, index_view
    index = family_index(collection.key) if collection.collection_ontology else None
    declared = declarations(index, collection.collection_ontology)
    if declared is None:
        abort(404)
    keys = [facet.key for facet in declared.facets]
    if any(name != 'page' and name not in keys for name in request.args):
        abort(404)
    selection = {name: request.args.get(name) for name in keys if request.args.get(name)}
    view = index_view(index, declared, selection, request.args.get('page', 1, type=int))
    if view is None:
        abort(404)
    return render_template('collection_cases.html', collection=collection, view=view, selection=selection)


@main_bp.route('/collections/<key>/map')
def collection_map(key):
    """The case map of a collection whose collection ontology declares facets
    of its cases (web.collection_map): the cases of a selection with the
    relations between them and their values in each facet, and the finder.

    The parameters are those of the case index without ``page``. Each names a
    facet by its key, and its value is the key of a value of the facet, of a
    pair, or ``-`` for the cases without a value. A parameter with an empty
    value counts as absent, so the form of the finder sends each of its
    fields. The page answers 404 for a parameter that names no facet and for a
    value that no case has. The settings of the drawing, such as the relations
    that it draws, are in the fragment of the address, which the script of the
    page reads and writes."""
    config = coll.get_config()
    collection = config.get(key)
    if collection is None or not (collection.public or current_user.is_authenticated):
        abort(404)
    from web.class_hierarchy_display import family_index
    from web.collection_cases import declarations
    from web.collection_map import map_data, map_view
    index = family_index(collection.key) if collection.collection_ontology else None
    declared = declarations(index, collection.collection_ontology)
    if declared is None:
        abort(404)
    keys = [facet.key for facet in declared.facets]
    if key == 'physical-systems':
        from web.collection_term_map import term_map
        from web.physical_collection import reviewed_case_url
        if set(request.args) - set(keys) - {'facet', 'subject'}:
            abort(404)
        selection = {name: request.args[name] for name in keys if request.args.get(name)}
        view = term_map(index, declared, selection, request.args.get('facet'), request.args.get('subject'))
        if view is None:
            abort(404)
        subject = view['subject']
        reader_case = reviewed_case_url(current_app.config['PHYSICAL_CASE_CATALOG'], subject['iri'],
                                        current_app.config['PHYSICAL_CASE_READER_ORIGIN']) if subject else None
        return render_template('collection_term_map.html', collection=collection, view=view,
                               selection=selection, reader_case=reader_case)
    if any(name not in keys for name in request.args):
        abort(404)
    selection = {name: request.args.get(name) for name in keys if request.args.get(name)}
    view = map_view(index, declared, selection)
    if view is None:
        abort(404)

    def term_url(term):
        if not term:
            return None
        if term['ontology']:
            return url_for('ontology.entity_detail', ontology_name=term['ontology'], fragment=term['fragment'])
        return term['external']

    data = map_data(view, term_url,
                    lambda params: url_for('main.collection_cases', key=collection.key, **params),
                    lambda params: url_for('main.collection_map', key=collection.key, **params))
    from web.collection_adaptation import adaptation
    return render_template('collection_map.html', collection=collection, view=view, selection=selection, data=data,
                           adaptable=adaptation(index, declared) is not None)


def _adaptation(key):
    """The collection and the view of the adaptation page that the address
    names, or a 404.

    ``case`` names the case by its key and ``same`` the chosen reuse scope by
    its key. A parameter with an empty value counts as absent, and of two
    values of one parameter the first counts. The address answers 404 for a
    collection that does not show or declares no adaptation of its cases, for
    another parameter, without ``case``, and for a key that names no case or
    no scope."""
    config = coll.get_config()
    collection = config.get(key)
    if collection is None or not (collection.public or current_user.is_authenticated):
        abort(404)
    if any(name not in ('case', 'same') for name in request.args):
        abort(404)
    from web.class_hierarchy_display import family_index
    from web.collection_adaptation import adaptation, adaptation_view
    from web.collection_cases import declarations
    index = family_index(collection.key) if collection.collection_ontology else None
    cases = declarations(index, collection.collection_ontology)
    declared = adaptation(index, cases)
    case = request.args.get('case')
    if declared is None or not case:
        abort(404)
    view = adaptation_view(index, cases, declared, case, request.args.get('same') or None)
    if view is None:
        abort(404)
    return collection, view


@main_bp.route('/collections/<key>/adaptation')
def collection_adaptation(key):
    """The adaptation page of a case of a collection whose collection ontology
    declares an adaptation of its cases (web.collection_adaptation): the reuse
    scopes, the components of the case and of the cases below it by group and,
    for a chosen scope, the components that apply as they are, the cases that
    need an adapted case and the draft of an adapted case as a Turtle text.

    The parameters are those of ``_adaptation``. The page has no form and no
    script, and the request writes nothing."""
    collection, view = _adaptation(key)
    return render_template('collection_adaptation.html', collection=collection, view=view)


@main_bp.route('/collections/<key>/adaptation/draft')
def collection_adaptation_draft(key):
    """The draft of an adapted case of the adaptation page with the same
    parameters, as a plain text in Turtle. The address answers 404 where the
    page has no draft, which is without a chosen scope and for a case that
    applies as it is."""
    _, view = _adaptation(key)
    if not view['draft']:
        abort(404)
    return view['draft'], 200, {'Content-Type': 'text/plain; charset=utf-8', 'X-Content-Type-Options': 'nosniff'}


@main_bp.route('/')
def index():
    """Home page.

    Unfiltered: the collections index, or the landing page of the default
    collection (config/collections.yaml, home). A link with ``origin`` naming
    a collection (ProEthica links /?origin=proethica) is redirected to the
    landing page of that collection. With any filter (source, type, category,
    subcategory): the flat paginated table, or the case index for a category
    listed as cases.
    """
    page = request.args.get('page', 1, type=int)
    per_page = current_app.config['ONTOLOGIES_PER_PAGE']

    # Filter parameters
    source_system = request.args.get('source', None) or None
    ontology_type = request.args.get('type', None) or None
    category = request.args.get('category', None) or None
    subcategory = request.args.get('subcategory', None) or None
    filtered = bool(source_system or ontology_type or category or subcategory)

    # Build query with filters
    stmt = select(Ontology)

    if source_system:
        stmt = stmt.where(Ontology.source_system == source_system)
    if ontology_type:
        stmt = stmt.where(Ontology.ontology_type == ontology_type)
    if category or subcategory:
        # Category is resolved in Python (explicit metadata or rule default),
        # so restrict by id. The ontologies table is small (hundreds of rows);
        # revisit with a persisted column if it grows by orders of magnitude.
        candidates = db.session.execute(select(Ontology)).scalars().all()
        ids = [o.id for o in candidates if categories.matches(o, category, subcategory)]
        stmt = stmt.where(Ontology.id.in_(ids)) if ids else stmt.where(False)

    # Order by name
    stmt = stmt.order_by(Ontology.name)

    if not filtered:
        config = coll.get_config()
        origin = config.get(request.args.get('origin'))
        home_landing = config.home == coll.HOME_DEFAULT
        if origin and not (home_landing and origin.key == config.default_collection):
            return redirect(url_for('main.collection_landing', key=origin.key))
        if home_landing:
            return _render_landing(config.get(config.default_collection))
        return _render_index()

    # The lists leave out the ontologies of a private collection for an
    # anonymous user (web.collection_access)
    hidden = hidden_ids()
    if hidden:
        stmt = stmt.where(Ontology.id.not_in(hidden))
        if category or subcategory:
            candidates = [o for o in candidates if o.id not in hidden]

    # A category listed as 'cases' renders the case index: every matching case on
    # one page, newest NSPE case first, with the decades of the whole category.
    cat = categories.category_info(category) if category else None
    if cat and cat.listing == 'cases' and not (source_system or ontology_type):
        rows = db.session.execute(stmt).scalars().all()
        all_cases = [o for o in candidates if categories.matches(o, category, None)]
        decades = categories.group_ontologies(all_cases)
        return render_template('index.html',
                               stack=None,
                               case_index=_case_rows(rows),
                               case_category=cat,
                               case_decades=decades[0].subgroups if decades else [],
                               case_total=len(all_cases),
                               current_category=category,
                               current_subcategory=subcategory)

    pagination = db.paginate(
        stmt,
        page=page,
        per_page=per_page,
        error_out=False
    )
    ontologies = pagination.items
    _prefetch_entity_counts(ontologies)

    # Unfiltered repository total: lets the template distinguish "no ontologies
    # exist" from "no ontologies match this filter" (zero results)
    count = select(func.count(Ontology.id))
    if hidden:
        count = count.where(Ontology.id.not_in(hidden))
    total_count = db.session.execute(count).scalar() or 0

    return render_template('index.html',
                         stack=None,
                         ontologies=ontologies,
                         pagination=pagination,
                         current_source=source_system,
                         current_type=ontology_type,
                         current_category=category,
                         current_subcategory=subcategory,
                         category_info=categories.category_info,
                         total_count=total_count)


def _case_rows(ontologies):
    """Rows of the case index, newest NSPE case number first (two-digit-year
    pivot of categories.nspe_case_order); cases without a number come last."""
    rows = []
    for o in ontologies:
        md = o.meta_data if isinstance(o.meta_data, dict) else {}
        number = md.get(categories.CASE_NUMBER_KEY)
        rows.append({'name': o.name, 'title': md.get(categories.DISPLAY_NAME_KEY) or o.name,
                     'case_number': number, 'decade': o.subcategory,
                     'order': categories.nspe_case_order(number)})
    rows.sort(key=lambda r: (r['order'] is None, tuple(-v for v in (r['order'] or (0, 0))), r['name']))
    return rows


def _prefetch_entity_counts(ontologies):
    """Preload entity counts in a single query to avoid N+1 (2 COUNT queries per ontology)."""
    if not ontologies:
        return
    ont_ids = [o.id for o in ontologies]
    count_rows = db.session.execute(
        select(
            OntologyEntity.ontology_id,
            OntologyEntity.entity_type,
            func.count(OntologyEntity.id)
        )
        .where(OntologyEntity.ontology_id.in_(ont_ids))
        .group_by(OntologyEntity.ontology_id, OntologyEntity.entity_type)
    ).all()
    counts_by_ont = {}
    for ont_id, etype, cnt in count_rows:
        if ont_id not in counts_by_ont:
            counts_by_ont[ont_id] = {'class': 0, 'property': 0, 'individual': 0}
        counts_by_ont[ont_id][etype] = cnt
    for ont in ontologies:
        c = counts_by_ont.get(ont.id, {})
        ont._prefetched_class_count = c.get('class', 0)
        ont._prefetched_triple_count = c.get('class', 0) + c.get('property', 0) + c.get('individual', 0)


@main_bp.route('/health')
def health():
    """Health check endpoint for monitoring and testing."""
    return jsonify({
        'status': 'healthy',
        'service': 'ontserve-web',
        'database': 'connected' if db.engine else 'disconnected'
    })


@main_bp.route('/search')
def search():
    """Search for ontologies and entities."""
    query = request.args.get('q', '')
    search_type = request.args.get('type', 'all')

    results = {
        'ontologies': [],
        'entities': []
    }

    if query:
        # The ontologies of a private collection and their entities are left
        # out for an anonymous user (web.collection_access)
        hidden = hidden_ids()

        # Search ontologies
        if search_type in ['all', 'ontologies']:
            stmt = select(Ontology).where(
                or_(
                    Ontology.name.ilike(f'%{query}%'),
                    Ontology.description.ilike(f'%{query}%'),
                    Ontology.base_uri.ilike(f'%{query}%')
                )
            )
            if hidden:
                stmt = stmt.where(Ontology.id.not_in(hidden))
            results['ontologies'] = db.session.execute(stmt).scalars().all()

        # Search entities. Deprecated entities are excluded: they are retained
        # in the graphs only as machine-readable markers (owl:deprecated
        # bridge/stub classes), and surfacing them beside their live successors
        # presents duplicate vocabulary (e.g. the intermediate DecisionPoint
        # stub next to the live proeth-cases:DecisionPoint).
        if search_type in ['all', 'entities']:
            stmt = select(OntologyEntity).where(
                or_(
                    OntologyEntity.label.ilike(f'%{query}%'),
                    OntologyEntity.comment.ilike(f'%{query}%'),
                    OntologyEntity.uri.ilike(f'%{query}%')
                ),
                OntologyEntity.properties.op('->>')('deprecated').is_distinct_from('true')
            )
            if hidden:
                stmt = stmt.where(OntologyEntity.ontology_id.not_in(hidden))
            results['entities'] = db.session.execute(stmt.limit(50)).scalars().all()

    return render_template('search.html',
                         query=query,
                         search_type=search_type,
                         results=results)


@main_bp.app_errorhandler(404)
def not_found(error):
    """404 error handler."""
    return render_template('404.html'), 404


@main_bp.app_errorhandler(500)
def internal_error(error):
    """500 error handler."""
    db.session.rollback()
    return render_template('500.html'), 500
