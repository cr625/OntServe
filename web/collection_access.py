"""
Sign-in requirement for the ontologies of a private collection.

A collection that is not public on the deployment (``default_visibility`` in
config/collections.yaml, opened by ONTSERVE_PUBLIC_COLLECTIONS) shows its
ontologies to signed-in users only (services.collections.is_private).

``guard`` runs before every request. For an anonymous request it refuses a
route that serves one such ontology, an entity or a version of it, found from
the view arguments: a page redirects to the login page with the requested
address as ``next``, and any other response (an export, the API, the JSON of
the editor) is 404, as for an ontology that does not exist. The listings and
searches leave out the ontologies of ``hidden_ids``, and the IRI lookups of
web/ontology_routes/helpers/links.py skip their entity rows. The entity pages
of a public collection that a private collection imports from read no RDF
index of the private family (``hides_collection``,
web/ontology_routes/detail_routes.py). The pages of a collection check the
visibility of the collection themselves (web/main_routes.py); for an anonymous
request on an HTML page of a private collection, ``guard`` redirects to the
login page first.
"""

from flask import abort, g, has_request_context, redirect, request, url_for
from flask_login import current_user
from sqlalchemy import select

from services import collections as coll

_G_KEY = 'private_ontology_ids'

# The endpoints that render an HTML page of one ontology, of an entity of it
# or of its editor. The catch-all of web/uri_resolution.py and the ontology
# page, which negotiates its format, are decided in ``_page``.
PAGE_ENDPOINTS = frozenset({
    'ontology.case_section',
    'ontology.edit_ontology',
    'ontology.ontology_settings',
    'ontology.entity_detail',
    'ontology.entity_detail_versioned',
    'ontology_editor.edit_ontology',
    'ontology_editor.visualize_ontology',
})
# The HTML pages of a collection (web/main_routes.py). Its case facets are JSON
# and keep the 404 of the view.
COLLECTION_PAGES = frozenset({
    'main.collection_landing',
    'main.collection_about',
    'main.collection_term',
    'main.collection_graph',
    'main.collection_cases',
    'main.collection_map',
    'main.collection_adaptation',
    'main.collection_adaptation_draft',
})
# The views that /ontology/<name>/<action> reaches through the catch-all
CATCH_ALL_PAGES = frozenset({'edit', 'settings'})
CATCH_ALL = 'uri.resolve_uri_path'


def hidden_ids() -> frozenset:
    """The ids of the ontologies that the current request does not see: those
    of the collections that are not public, for an anonymous request. Empty
    for a signed-in user, on a deployment whose collections are all public
    and outside a request. Read once per request."""
    if not has_request_context() or current_user.is_authenticated:
        return frozenset()
    if _G_KEY not in g:
        config = coll.get_config()
        ids = frozenset()
        if not all(c.public for c in config.collections):
            from web.models import db, Ontology
            rows = db.session.execute(select(Ontology)).scalars().all()
            ids = frozenset(o.id for o in rows if coll.is_private(o, config))
        setattr(g, _G_KEY, ids)
    return g.get(_G_KEY)


def hides_collection(key) -> bool:
    """True when the collection ``key`` is not public and the request is anonymous."""
    if not has_request_context() or current_user.is_authenticated:
        return False
    collection = coll.get_config().get(key)
    return collection is not None and not collection.public


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _catch_all_name(args):
    """The ontology name of a path of the catch-all: its first segment, as in
    /ontology/<name>/content and /ontology/<name>/case-section/<id>."""
    return (args.get('ontology_path') or '').split('/')[0] or None


def requested_ids(endpoint, args) -> set:
    """The ids of the ontologies that the view arguments name: by name
    (``ontology_name``, ``ontology_id``, which the editor routes give as a
    name, the first segment of the catch-all path), and through an entity
    (``entity_id``) or a version (``version_id``)."""
    from web.models import db, Ontology, OntologyEntity, OntologyVersion
    names = {args.get('ontology_name'), args.get('ontology_id')}
    if endpoint == CATCH_ALL:
        names.add(_catch_all_name(args))
    names = {str(name) for name in names if name}
    ids = set()
    if names:
        ids.update(db.session.execute(select(Ontology.id).where(Ontology.name.in_(names))).scalars())
    for key, column, model in (('entity_id', OntologyEntity.ontology_id, OntologyEntity),
                               ('version_id', OntologyVersion.ontology_id, OntologyVersion)):
        value = _int(args.get(key))
        if value is not None:
            ids.update(db.session.execute(select(column).where(model.id == value)).scalars())
    return ids


def _page(endpoint, args) -> bool:
    """True when the request asks for an HTML page."""
    if request.method not in ('GET', 'HEAD'):
        return False
    if endpoint == 'ontology.ontology_detail_or_uri_resolution':
        from web.ontology_routes.detail_routes import serves_page
        return serves_page(request.headers.get('Accept', ''))
    if endpoint == CATCH_ALL:
        path = args.get('ontology_path') or ''
        return (('/' not in path and args.get('entity_name') in CATCH_ALL_PAGES)
                or (path.endswith('/case-section') and path.count('/') == 1))
    return endpoint in PAGE_ENDPOINTS


def login_target() -> str:
    """The path and the query of the request, for the ``next`` parameter of the login page."""
    query = request.query_string.decode('utf-8', 'replace')
    return request.path + ('?' + query if query else '')


def guard():
    """Refuse an anonymous request for a page of a private collection, or for
    an ontology of it, an entity or a version of that ontology (before_request)."""
    endpoint, args = request.endpoint, request.view_args or {}
    if not endpoint or not args:
        return None
    if (endpoint in COLLECTION_PAGES and request.method in ('GET', 'HEAD')
            and hides_collection(args.get('key'))):
        response = redirect(url_for('auth.login', next=login_target()))
        if endpoint == 'main.collection_cases' and args.get('key') == 'physical-systems':
            # Asset redirects must not outlive sign-in in a shared CDN cache.
            response.headers['Cache-Control'] = 'private, no-store'
            response.vary.add('Cookie')
        return response
    hidden = hidden_ids()
    if not hidden or not requested_ids(endpoint, args) & hidden:
        return None
    if _page(endpoint, args):
        return redirect(url_for('auth.login', next=login_target()))
    abort(404)
