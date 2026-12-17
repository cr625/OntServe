"""
OntServe Web Application

Flask application for managing and serving ontologies with semantic search capabilities.
"""

import os
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_cors import CORS

from web.models import db, init_db, User
from core.ontology_manager import OntologyManager
from core.ontology_merger import OntologyMergerService
from editor.routes import create_editor_blueprint
from storage.file_storage import FileStorage
from services.wolfram_service import WolframService


def create_app(config_name=None):
    """
    Application factory for creating Flask app.

    Args:
        config_name: Configuration to use (development, production, testing)

    Returns:
        Flask application instance
    """
    # Load environment variables from .env files before reading Config class
    from config.config_loader import load_ontserve_config
    config_summary = load_ontserve_config()
    logging.getLogger(__name__).info(
        "Loaded configuration from: %s", ", ".join(config_summary["loaded_files"]),
    )

    app = Flask(__name__)

    # Configure CORS to allow requests from ProEthica
    CORS(app, resources={
        r"/api/*": {
            "origins": [
                "https://proethica.org",
                "http://localhost:5000",
                "http://127.0.0.1:5000"
            ]
        }
    })

    # Load configuration — import deferred so .env is loaded before Config class body runs
    from web.app_config import config
    config_name = config_name or os.environ.get('FLASK_CONFIG', 'development')
    config_class = config[config_name]
    app.config.from_object(config_class)
    if hasattr(config_class, 'init_app'):
        config_class.init_app(app)

    # Initialize database
    init_db(app)
    migrate = Migrate(app, db)

    # Pages of an ontology limit their entity queries to its collection scope
    # (web/collection_scope.py)
    from flask_sqlalchemy.session import Session as _FlaskSQLAlchemySession
    from web import collection_scope
    collection_scope.install(_FlaskSQLAlchemySession)

    # Auto-sync ontology entities from TTL files on startup
    with app.app_context():
        try:
            from services.ontology_sync_service import sync_ontologies_on_startup
            from pathlib import Path
            ontologies_dir = Path(__file__).parent.parent / 'ontologies'
            sync_result = sync_ontologies_on_startup(db.session, ontologies_dir)
            if sync_result.get('updated', 0) > 0:
                logging.info(f"Ontology sync: {sync_result['updated']} ontologies updated")
            else:
                logging.debug(f"Ontology sync: all ontologies up to date")
        except Exception as e:
            logging.warning(f"Ontology sync failed (non-fatal): {e}")

    # Initialize OntologyManager
    ontology_config = {
        'storage_type': 'file',
        'storage_config': {
            'storage_dir': app.config['ONTSERVE_STORAGE_DIR']
        },
        'cache_dir': app.config['ONTSERVE_CACHE_DIR'],
        'log_level': 'INFO'
    }
    app.ontology_manager = OntologyManager(ontology_config)

    # Initialize OntologyMergerService
    app.ontology_merger = OntologyMergerService(logger=logging.getLogger('ontology_merger'))

    # Initialize Wolfram AgentOne service
    app.wolfram_service = WolframService(
        api_key=os.environ.get("WOLFRAM_API_KEY"),
        timeout=int(os.environ.get("WOLFRAM_TIMEOUT", "120")),
    )

    # Initialize the SPARQL service over the PostgreSQL graph: every current
    # OntologyVersion of a collection that is public on this deployment, or of
    # no collection, in one rdflib graph. The ontologies of a private
    # collection stay out of /sparql (web/collection_access.py).
    try:
        from storage.postgresql_storage import PostgreSQLStorage
        from services.sparql_service import SPARQLService

        pg_storage = PostgreSQLStorage({'db_url': app.config['SQLALCHEMY_DATABASE_URI']})
        app.sparql_service = SPARQLService(db_storage=pg_storage, public_only=True)
        status = app.sparql_service.get_service_status()
        logging.info(
            "SPARQL service ready: %d ontologies from %s, %d triples",
            status.get('ontology_count', 0),
            status.get('load_source', 'unknown'),
            status.get('total_triples', 0),
        )
    except Exception as exc:
        logging.warning("SPARQL service init failed (non-fatal): %s", exc)
        app.sparql_service = None

    # Setup logging
    if not app.debug:
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )

    # Initialize Flask-Login
    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Please log in to access this page.'
    login_manager.login_message_category = 'info'

    @login_manager.user_loader
    def load_user(user_id):
        """Load user by ID for Flask-Login"""
        return db.session.get(User, int(user_id))

    # Register blueprints
    from web.auth_routes import auth_bp
    from web.main_routes import main_bp
    from web.ontology_routes import ontology_bp
    from web.api_routes import api_bp
    from web.draft_routes import draft_bp
    from web.uri_resolution import uri_bp
    from web.wolfram_routes import wolfram_bp

    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(main_bp)
    app.register_blueprint(ontology_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(draft_bp)
    app.register_blueprint(uri_bp)
    app.register_blueprint(wolfram_bp)

    # Register enhanced editor blueprint
    storage_backend = FileStorage({'storage_dir': app.config['ONTSERVE_STORAGE_DIR']})
    editor_config = {
        # Auth for the /editor URL space is enforced app-level; see
        # _guard_editor_space below.
        'storage': {'storage_dir': app.config['ONTSERVE_STORAGE_DIR']}
    }
    editor_blueprint = create_editor_blueprint(storage_backend, editor_config)
    app.register_blueprint(editor_blueprint)

    # The /editor URL space requires login, enforced here at APP level because
    # several blueprints (ontology_editor, ontology, api, draft) register
    # routes under /editor paths and a blueprint-scoped guard would miss the
    # foreign ones (the pre-fix hole: ontology.extract_entities_editor, an
    # unauthenticated write). Public exceptions: the read-only visualization
    # surface (the visualize page is linked from the ProEthica homepage; its
    # reasoning endpoint is strictly read-only) and the documented ProEthica
    # integration contract for entity listing.
    EDITOR_PUBLIC_ENDPOINTS = {
        'ontology_editor.visualize_ontology',
        'ontology_editor.enhanced_get_visualization',
        'ontology_editor.hierarchy_visualization',
        'ontology_editor.simple_reasoning',
        'ontology_editor.search_entities',
        'ontology_editor.get_similar_entities',
        'api.api_ontology_entities',
    }

    @app.before_request
    def _guard_editor_space():
        from flask import request, jsonify, redirect, url_for
        if not request.path.startswith('/editor'):
            return None
        if app.config.get('LOGIN_DISABLED'):
            return None
        if request.endpoint in EDITOR_PUBLIC_ENDPOINTS:
            return None
        from flask_login import current_user
        if current_user.is_authenticated:
            return None
        if '/api/' in request.path:
            return jsonify({'success': False, 'error': 'Authentication required'}), 401
        return redirect(url_for('auth.login', next=request.url))

    # An anonymous request for an ontology of a private collection, an entity
    # or a version of it is refused (web/collection_access.py). Registered
    # after the editor guard, which answers first in the /editor URL space.
    from web import collection_access
    app.before_request(collection_access.guard)

    # Add custom template filters for safe URI handling
    @app.template_filter('extract_name')
    def extract_name_filter(uri):
        """Safely extract a name from a URI, handling lists and None values."""
        if not uri:
            return 'Unknown'

        # Handle case where uri might be a list
        if isinstance(uri, list):
            if not uri:
                return 'Unknown'
            uri = uri[0] if uri[0] else 'Unknown'

        # Ensure uri is a string
        uri = str(uri)

        # Extract the last part after # or /
        if '#' in uri:
            return uri.split('#')[-1]
        elif '/' in uri:
            return uri.split('/')[-1]
        else:
            return uri

    @app.template_filter('from_json')
    def from_json_filter(json_str):
        """Parse JSON string into Python object, returning empty dict on error."""
        if not json_str:
            return {}
        try:
            if isinstance(json_str, str):
                return json.loads(json_str)
            return json_str
        except (json.JSONDecodeError, TypeError):
            return {}

    @app.template_filter('render_entity_props')
    def render_entity_props_filter(properties, parent_uri=None):
        """Render entity properties using display configuration."""
        from web.entity_display import render_entity_properties
        if not properties:
            return {'badges': [], 'fields': [], 'extra': []}
        # Handle both dict and JSON string
        if isinstance(properties, str):
            try:
                properties = json.loads(properties)
            except (json.JSONDecodeError, TypeError):
                return {'badges': [], 'fields': [], 'extra': []}
        return render_entity_properties(properties, parent_uri)

    # Make config available in templates
    @app.context_processor
    def inject_config():
        """Make app config available in templates."""
        return {'config': app.config}

    # The navbar follows the collection of the current page (services.collections).
    # The ProEthica stack drives the navbar and the page headers of the ProEthica
    # pages: its levels in stack order and the cases category are globals (macros
    # see them too). The scope of the current page, its collection and its navbar
    # item come from the context processor.
    from services import collections as coll
    from services import proethica_stack
    from services.ontology_categories import case_id_from_name
    app.jinja_env.globals['STACK_LEVELS'] = proethica_stack.LEVELS
    app.jinja_env.globals['CASES_CATEGORY'] = proethica_stack.CASES_CATEGORY

    NAV_PROETHICA, NAV_COLLECTION, NAV_SERVER = 'proethica', 'collection', 'server'
    INDEX_FILTERS = ('source', 'type', 'category', 'subcategory')

    def _shown(collection):
        """A collection that is not public shows to signed-in users only."""
        from flask_login import current_user
        return collection.public or current_user.is_authenticated

    def _nav_scope():
        """The navbar scope of the current page and, on the pages of a
        collection other than ProEthica, that collection.

        The landing page of a collection, its graph page, its case index, its
        case map, the adaptation pages of its cases, the pages of its
        ontologies and the flat list of a category it owns belong to the
        collection. The pages of the ProEthica collection keep the
        levels and the cases of the stack in the navbar, and so do the pages
        of an ontology of no collection and the flat lists that no collection
        owns. Every other page, such as the collections index and the search,
        belongs to the server, and its navbar has the collections index and
        the search alone. A collection that is not public counts for
        signed-in users only."""
        from flask import request
        config = coll.get_config()
        args = request.view_args or {}
        name = args.get('ontology_name')
        if not name and request.endpoint == 'uri.resolve_uri_path':
            # /ontology/<name>/settings and /ontology/<name>/case-section/<id>
            # arrive at the catch-all of web/uri_resolution.py, which calls
            # their views directly, so the name is the first segment of its path.
            name = (args.get('ontology_path') or '').split('/')[0]
        if request.endpoint in ('main.collection_landing', 'main.collection_graph', 'main.collection_cases',
                                'main.collection_about', 'main.collection_map', 'main.collection_adaptation',
                                'main.collection_adaptation_draft'):
            key = args.get('key')
            if config.get(key) is None:
                return NAV_SERVER, None
        elif name:
            from sqlalchemy import select
            from web.models import Ontology
            row = db.session.execute(select(Ontology).where(Ontology.name == name)).scalars().first()
            if row is None:
                return NAV_SERVER, None
            key = coll.resolve(row)
        elif request.endpoint == 'main.index' and any(request.args.get(k) for k in INDEX_FILTERS):
            key = coll.collection_for_category(request.args.get('category') or '')
        elif request.endpoint == 'main.index' and config.home == coll.HOME_DEFAULT:
            key = config.default_collection
        else:
            return NAV_SERVER, None
        collection = config.get(key)
        if collection is None or collection.landing == 'proethica_stack':
            return NAV_PROETHICA, None
        return (NAV_COLLECTION, collection) if _shown(collection) else (NAV_SERVER, None)

    def _nav_active(scope):
        from flask import request
        if scope == NAV_COLLECTION:
            return 'collection'
        if scope == NAV_PROETHICA:
            name = (request.view_args or {}).get('ontology_name')
            if name:
                level = proethica_stack.level_for(name)
                if level:
                    return level.key
                return 'cases' if case_id_from_name(name) else None
            if request.endpoint == 'main.index' and request.args.get('category') == proethica_stack.CASES_CATEGORY:
                return 'cases'
            return None
        if request.endpoint == 'main.collections_index':
            return 'collections'
        if request.endpoint == 'main.index' and not any(request.args.get(k) for k in INDEX_FILTERS):
            return 'collections'
        if request.endpoint == 'main.search':
            return 'search'
        return None

    @app.context_processor
    def inject_stack():
        from flask import has_request_context
        from web.main_routes import collections_index_url
        if not has_request_context():
            return {'nav_scope': NAV_SERVER, 'nav_active': None, 'page_collection': None,
                    'collections_url': None}
        scope, page_collection = _nav_scope()
        return {'nav_scope': scope,
                'nav_active': _nav_active(scope),
                'page_collection': page_collection,
                'collections_url': collections_index_url()}

    # The images that depict an entity (foaf:depiction), for the entity page
    from web.ontology_routes.helpers import depiction_images
    app.jinja_env.globals['depiction_images'] = depiction_images

    # Add render_props as a Jinja global (available in macros too)
    from web.entity_display import render_entity_properties
    app.jinja_env.globals['render_props'] = render_entity_properties

    # Add custom filter to format camelCase/snake_case to Title Case
    def format_property_key(key):
        """Convert camelCase or snake_case to Title Case with spaces."""
        # Replace underscores with spaces
        result = key.replace('_', ' ')
        # Insert space before uppercase letters (camelCase)
        result = re.sub(r'([a-z])([A-Z])', r'\1 \2', result)
        # Title case and clean up
        return ' '.join(word.capitalize() for word in result.split())

    app.jinja_env.filters['format_key'] = format_property_key

    # Shared, human-readable property-key labels for case cards + detail page,
    # and the PascalCase fragment splitter (module-level in web/property_labels
    # so the display helpers can call it outside a request).
    from web.property_labels import humanize_key, qualify_predicate, split_pascal_case
    app.jinja_env.filters['split_pascal'] = split_pascal_case
    app.jinja_env.filters['pretty_key'] = humanize_key
    app.jinja_env.filters['qualify_pred'] = qualify_predicate

    # Class display text: the rdfs:label from a per-request label index when the
    # route supplies one, else the split fragment. A fragment such as
    # SafetyWithdrawalandNotificationObligation has no capital where the label
    # has a word break, so the label is preferred wherever it is known.
    from web.case_display import type_display_label
    app.jinja_env.globals['type_label'] = type_display_label

    # Concept-type badge metadata (abbrev / colour / icon / name) sourced from
    # config/case_display.yaml, so the 9-concept colour coding is consistent
    # across the formalism filter row, the cards, and the entity detail page.
    from web.case_display import component_meta, concept_type_meta
    app.jinja_env.globals['concept_meta'] = concept_type_meta
    app.jinja_env.globals['component_meta'] = component_meta

    # The individual's materialized direct core category (one of the nine D-tuple
    # categories), read from its rdf:type proeth-core:<Category> assertion (CMT-1).
    # Templates use it for the nine-concept badge/chip now that the conceptCategory
    # property is retired.
    from web.case_display import materialized_category
    app.jinja_env.globals['materialized_category'] = materialized_category

    # The case page groups its ordered blocks into parts, prints a summary line
    # of counts and the type counts of the sections that load on demand.
    from web.case_display import build_case_summary, group_blocks, section_type_counts
    app.jinja_env.globals['group_case_blocks'] = group_blocks
    app.jinja_env.globals['case_summary'] = build_case_summary
    app.jinja_env.globals['section_type_counts'] = section_type_counts

    # Single source of truth for the front-end Bootstrap version, referenced by
    # base.html and the two standalone editor pages (editor/edit.html,
    # editor/visualize.html). Bumping the version here updates every page.
    # 5.1.3 -> 5.3.8 on 2026-08-16 after a per-page-type screenshot pass
    # (index, ontology, case, entity, search, drafts, import, settings, editor
    # index/edit/visualize, login); 5.3 supplies text-bg-*, bg-*-subtle,
    # text-*-emphasis and colour modes.
    _bootstrap_version = '5.3.8'
    _bootstrap_icons_version = '1.13.1'
    _cdn = 'https://cdn.jsdelivr.net/npm'
    app.jinja_env.globals['BOOTSTRAP_CSS_URL'] = f'{_cdn}/bootstrap@{_bootstrap_version}/dist/css/bootstrap.min.css'
    app.jinja_env.globals['BOOTSTRAP_JS_URL'] = f'{_cdn}/bootstrap@{_bootstrap_version}/dist/js/bootstrap.bundle.min.js'
    app.jinja_env.globals['BOOTSTRAP_ICONS_CSS_URL'] = f'{_cdn}/bootstrap-icons@{_bootstrap_icons_version}/font/bootstrap-icons.css'
    # The D3 build that the case map of a collection draws with (collection_map.html). The
    # integrity value is the SHA-384 digest of dist/d3.min.js of the package d3 7.9.0, so a
    # browser runs the file only where the CDN serves these bytes. A new version needs both lines.
    app.jinja_env.globals['D3_JS_URL'] = f'{_cdn}/d3@7.9.0/dist/d3.min.js'
    app.jinja_env.globals['D3_JS_INTEGRITY'] = 'sha384-CjloA8y00+1SDAUkjs099PVfnY2KmDC2BZnws9kh8D/lX1s46w6EPhpXdqMfjK6i'

    # Every url_for('static', ...) carries ?v=<content hash>: nginx serves
    # /static/ with a 7-day max-age and Cloudflare caches it at the edge, so a
    # stylesheet or script changed by a deploy needs a new URL (2026-10-23: the
    # interface deploy served the August style.css from the Cloudflare cache).
    from web.static_assets import asset_version

    @app.url_defaults
    def version_static_urls(endpoint, values):
        if endpoint == 'static' and 'filename' in values:
            version = asset_version(app.static_folder, values['filename'])
            if version:
                values.setdefault('v', version)

    # Initialize CLI commands
    from web.cli import init_cli
    init_cli(app)

    return app


def _maybe_listen_debugpy():
    """Opt-in debugger endpoint: set DEBUGPY_PORT (e.g. 5679) and a debugpy
    socket opens for VS Code's 'Attach: OntServe' configuration. Attach AFTER
    the app is warm, so breakpoints never fire during startup or page-assembly
    churn; explicit debugpy.breakpoint() markers are no-ops until a client
    attaches. Under the Werkzeug reloader only the serving CHILD listens; each
    reload restarts the child, so re-attach after an edit. Set
    DEBUGPY_NO_RELOADER=1 when running with the reloader disabled."""
    port = os.environ.get('DEBUGPY_PORT')
    if not port:
        return
    serving_process = (os.environ.get('WERKZEUG_RUN_MAIN') == 'true'
                       or os.environ.get('DEBUGPY_NO_RELOADER') == '1')
    if not serving_process:
        return
    try:
        import debugpy
        debugpy.listen(('127.0.0.1', int(port)))
        print(f"debugpy listening on 127.0.0.1:{port} -- attach from VS Code any time")
    except Exception as e:  # never let the debug convenience break a start
        print(f"debugpy listen skipped: {e}")


if __name__ == '__main__':
    app = create_app()
    _maybe_listen_debugpy()

    # Create database tables if they don't exist
    with app.app_context():
        db.create_all()

    # Run the application
    host = app.config.get('HOST', '0.0.0.0')
    port = int(os.environ.get('ONTSERVE_PORT', app.config.get('PORT', 5003)))
    debug = app.config.get('DEBUG', False)

    print(f"Starting OntServe Flask Web Server on {host}:{port} (debug={debug})")

    app.run(
        host=host,
        port=port,
        debug=debug
    )
else:
    # Create app instance for WSGI servers (like gunicorn) and VSCode launch tasks
    app = create_app()
