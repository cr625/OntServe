"""register_detail_routes."""
import logging
from datetime import datetime, timezone

from flask import Blueprint, render_template, request, jsonify, flash, redirect, url_for, current_app, abort, make_response
from flask_login import login_required, current_user
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
import rdflib

from web.models import db, Ontology, OntologyEntity, OntologyVersion
from services import collections as coll
from services.case_visibility import reader_content
from services import ontology_categories as categories
from services import proethica_stack as stack
from services import term_redirects
from services.ontology_credit import credit_for
from web import collection_scope
from web import level_views
from web.collection_access import hides_collection
from web.ontology_stats import build_stats_context
from web.shacl_display import shacl_view
from web.collection_graph import definition_source_tags
from web.physical_collection import class_source_relationships, reviewed_case_url
from web.evidence_downloads import case_scene_downloads, evidence_downloads
from web.physical_validation import class_validation, executable_shape
from web.class_hierarchy_display import family_index
from web.collection_adaptation import adaptation, adaptation_sources
from web.collection_cases import case_view, declarations, occurrent_parts, term_cases
from web.collection_values import value_table, values_view
from web.collection_taxonomy import (
    bridge_statements, bridge_view, ontology_view, relation_view, scheme_of, term_category)
from web.case_base_display import hosted_case_base
from web.entity_extraction import extract_entities_from_content
from web.ontology_routes.helpers import (
    definitional_entity_for_uri,
    entity_semantic_links,
    entity_using_cases,
    categorize_entity_properties,
    find_entity_by_fragment,
    uri_ends_with_fragment,
    get_entity_children,
    generate_entity_ttl_display,
    extract_entity_from_ttl,
    class_property_schema,
    class_hierarchy,
    entity_disjoint_classes,
    entity_secondary_parents,
    entity_equivalent_class,
    entity_incoming_edges,
    entity_case_provenance,
    natural_label_key,
)


# The level pages that render from the entity rows (web/level_views.py). Core
# ('framework') keeps the generic page, which adds the D-tuple grid.
LEVEL_TEMPLATES = {
    'taxonomy': 'level_taxonomy.html',
    'catalog': 'level_catalog.html',
    'standards': 'level_standards.html',
}


def _render_level_page(ontology, level):
    context = {'ontology': ontology, 'level': level}
    if level.view == 'taxonomy':
        context['taxonomy'] = level_views.build_taxonomy(db.session)
    elif level.view == 'catalog':
        context['catalog'] = level_views.build_catalog(db.session, case=request.args.get('case', type=int))
    else:
        context['standards'] = level_views.build_standards(db.session)
    return render_template(LEVEL_TEMPLATES[level.view], **context)


def _family(ontology):
    """The RDF index that serves the class pages of an ontology, with the
    categories of its collection, as ``(index, scheme)``. The index is None
    for an ontology outside the collections that have one
    (services.collections.family_key). The scheme is None unless the
    collection of the ontology names a collection ontology whose categories
    the index holds (web.collection_taxonomy)."""
    key = coll.resolve(ontology)
    family = coll.family_key(key)
    # The index of a private family holds the terms of its collection, so an
    # anonymous request reads the pages of an ontology that the family imports
    # from a public collection without it (web.collection_access)
    if family and family != key and hides_collection(family):
        family = None
    index = family_index(family) if family else None
    if index is None or ontology.name not in index.docs:
        return None, None
    scheme = scheme_of(index, coll.get_config().get(key).collection_ontology) if key == family else None
    return index, scheme


def _cases(ontology, index):
    """The facets and the parts that the collection ontology of the
    collection of an ontology declares (web.collection_cases), with the
    collection, as ``(declarations, collection)``. The declarations are None
    where ``index``, the index that ``_family`` gives, is None or the
    collection declares none."""
    key = coll.resolve(ontology)
    collection = coll.get_config().get(key) if key else None
    if index is None or collection is None or coll.family_key(key) != key:
        return None, collection
    return declarations(index, collection.collection_ontology), collection


def _value_table(ontology, index):
    """The value table that the collection ontology of the collection of an
    ontology declares (web.collection_values), or None where ``index``, the
    index that ``_family`` gives, is None or the collection declares none."""
    key = coll.resolve(ontology)
    collection = coll.get_config().get(key) if key else None
    if index is None or collection is None or coll.family_key(key) != key:
        return None
    return value_table(index, collection.collection_ontology)


def _cases_link(ontology, index):
    """The address and the title of the case index of the collection of an
    ontology, where its collection ontology declares facets, else None."""
    declared, collection = _cases(ontology, index)
    if declared is None:
        return None
    return {'url': url_for('main.collection_cases', key=collection.key), 'title': f'{collection.title} cases'}


def _bridge_index(ontology):
    """The RDF index of the collection of an ontology, where the index holds
    the ontology as a bridge (services.bridge_documents), else None."""
    key = coll.resolve(ontology)
    index = family_index(key) if key and coll.family_key(key) == key else None
    return index if index is not None and ontology.name in index.bridges else None


def _hosted(ontology):
    """Two lookups for the views of a bridge (web.collection_taxonomy), over
    the ontologies in the scope of the collection of ``ontology``
    (services.collections.scope_of). ``term`` gives the label of a term and
    the name of the ontology that hosts its page. The row of the ontology
    whose IRI is the namespace of the term comes first, since an ontology that
    uses a term of another stores a row for it as well. Among the other rows
    the order of the lookup of /resolve applies (definitional_entity_for_uri).
    ``document`` gives the name and the title of the ontology that has an IRI.
    The ontologies are read at the first call."""
    by_iri = {}

    def ontologies():
        if not by_iri:
            keys = coll.scope_of(ontology)
            for row in db.session.execute(select(Ontology).order_by(Ontology.name)).scalars():
                if row.base_uri and coll.resolve(row) in keys:
                    by_iri.setdefault(row.base_uri.rstrip('/#'), row)
        return by_iri

    def term(iri):
        namespace = (iri.rsplit('#', 1)[0] if '#' in iri else iri.rsplit('/', 1)[0]).rstrip('/')
        home = ontologies().get(namespace)
        entity = db.session.execute(
            select(OntologyEntity).where(OntologyEntity.uri == iri, OntologyEntity.ontology_id == home.id)
        ).scalars().first() if home is not None else None
        entity = entity or definitional_entity_for_uri(iri)
        if entity is None or entity.ontology is None:
            return None
        return entity.label, entity.ontology.name

    def document(iri):
        row = ontologies().get(iri.rstrip('/#'))
        if row is None:
            return None
        return row.name, (row.meta_data or {}).get(categories.DISPLAY_NAME_KEY)

    return term, document


def _relationship_targets(relationships, ontology):
    """Resolve cross-ontology edges by full IRI and keep external evidence URLs."""
    local_namespace = ontology.base_uri.rstrip('/#') + '#'
    iris = {iri for _, values in relationships for iri in values if not iri.startswith(local_namespace)}
    if not iris:
        return {}
    ontology_urls = {
        base_uri: url_for('ontology.ontology_detail_or_uri_resolution', ontology_name=name)
        for base_uri, name in db.session.execute(
            select(Ontology.base_uri, Ontology.name).where(Ontology.base_uri.in_(iris))
        )
    }
    urls = {}
    for iri in iris:
        target = definitional_entity_for_uri(iri)
        if target and target.ontology:
            fragment = iri.rsplit('#', 1)[-1].rsplit('/', 1)[-1]
            urls[iri] = url_for('ontology.entity_detail', ontology_name=target.ontology.name, fragment=fragment)
        else:
            urls[iri] = ontology_urls.get(iri, iri)
    return urls


# Formats of the ontology document that a semantic web client asks for
SEMANTIC_FORMATS = (
    'text/turtle', 'application/rdf+xml', 'application/ld+json',
    'application/n-triples', 'text/n3', 'application/rdf+json',
)


def serves_page(accept_header):
    """True when /ontology/<name> answers an Accept header with the HTML
    page: the header names text/html and no RDF format. Every other request
    receives the document (content negotiation)."""
    return 'text/html' in accept_header and not any(fmt in accept_header for fmt in SEMANTIC_FORMATS)


def register_detail_routes(bp):
    @bp.route('/ontology/<ontology_name>')
    def ontology_detail_or_uri_resolution(ontology_name):
        """
    Unified endpoint for ontology detail view and URI resolution.

    - Browser requests (Accept: text/html) -> Detail page
    - Semantic web clients (Accept: text/turtle, etc.) -> Ontology content
    """
        # Check Accept header to determine response type
        accept_header = request.headers.get('Accept', '')

        stmt = select(Ontology).where(Ontology.name == ontology_name)
        ontology = db.one_or_404(stmt)

        # Handle semantic web client requests (content negotiation)
        if not serves_page(accept_header):
            current_app.logger.info(f"URI resolution request for {ontology_name}: Accept={accept_header}")

            # Check if merged ontology is requested
            include_derived = request.args.get('include_derived', 'false').lower() == 'true'
            include_drafts = request.args.get('include_drafts', 'false').lower() == 'true'

            if include_derived and ontology.has_children:
                try:
                    # Use merger service to get combined ontology
                    merged_content, merge_metadata = current_app.ontology_merger.merge_ontology_with_children(
                        ontology, include_drafts=include_drafts
                    )
                    content = merged_content

                    current_app.logger.info(f"Serving merged ontology {ontology_name} with {len(merge_metadata['merged_children'])} children")
                except Exception as e:
                    current_app.logger.error(f"Failed to merge ontology {ontology_name}: {e}")
                    # Fallback to base ontology only
                    content = ontology.current_content
            else:
                content = ontology.current_content

            if content is None:
                return jsonify({
                    'error': 'No content available for this ontology',
                    'ontology': ontology_name,
                    'uri': ontology.base_uri
                }), 404

            # Determine response format based on Accept header
            if 'application/rdf+xml' in accept_header or 'application/xml' in accept_header:
                try:
                    from rdflib import Graph
                    g = Graph()
                    g.parse(data=content, format='turtle')
                    rdf_xml_content = g.serialize(format='xml')

                    response = current_app.response_class(
                        rdf_xml_content,
                        mimetype='application/rdf+xml',
                        headers={
                            'Content-Disposition': f'inline; filename="{ontology_name}.rdf"',
                            'Link': f'<{ontology.base_uri}>; rel="canonical"',
                            'Access-Control-Allow-Origin': '*',
                            'Vary': 'Accept'
                        }
                    )
                    current_app.logger.info(f"Served ontology {ontology_name} as RDF/XML")
                    return response
                except Exception as e:
                    current_app.logger.error(f"Error converting to RDF/XML: {e}")

            elif 'application/ld+json' in accept_header or 'application/json' in accept_header:
                try:
                    from rdflib import Graph
                    g = Graph()
                    g.parse(data=content, format='turtle')
                    jsonld_content = g.serialize(format='json-ld')

                    response = current_app.response_class(
                        jsonld_content,
                        mimetype='application/ld+json',
                        headers={
                            'Content-Disposition': f'inline; filename="{ontology_name}.jsonld"',
                            'Link': f'<{ontology.base_uri}>; rel="canonical"',
                            'Access-Control-Allow-Origin': '*',
                            'Vary': 'Accept'
                        }
                    )
                    current_app.logger.info(f"Served ontology {ontology_name} as JSON-LD")
                    return response
                except Exception as e:
                    current_app.logger.error(f"Error converting to JSON-LD: {e}")

            elif 'application/n-triples' in accept_header:
                try:
                    from rdflib import Graph
                    g = Graph()
                    g.parse(data=content, format='turtle')
                    nt_content = g.serialize(format='nt')

                    response = current_app.response_class(
                        nt_content,
                        mimetype='application/n-triples',
                        headers={
                            'Content-Disposition': f'inline; filename="{ontology_name}.nt"',
                            'Link': f'<{ontology.base_uri}>; rel="canonical"',
                            'Access-Control-Allow-Origin': '*',
                            'Vary': 'Accept'
                        }
                    )
                    current_app.logger.info(f"Served ontology {ontology_name} as N-Triples")
                    return response
                except Exception as e:
                    current_app.logger.error(f"Error converting to N-Triples: {e}")

            # Default to Turtle format for semantic web clients
            response = current_app.response_class(
                content,
                mimetype='text/turtle',
                headers={
                    'Content-Disposition': f'inline; filename="{ontology_name}.ttl"',
                    'Link': f'<{ontology.base_uri}>; rel="canonical"',
                    'Access-Control-Allow-Origin': '*',
                    'Vary': 'Accept'
                }
            )

            current_app.logger.info(f"Served ontology {ontology_name} as Turtle to semantic web client")
            return response

        # Browser request - show detail page
        current_app.logger.info(f"Browser request for {ontology_name}, showing detail page")

        # Entity queries of this page see the collection scope of the ontology
        # (web.collection_scope), and the ProEthica views apply to the ProEthica
        # scope only (services.collections.policy_for)
        collection_scope.activate(ontology)
        policy = coll.policy_for(ontology)

        # ?view=standard requests the generic page (the Schema view) for a
        # level or a case ontology
        view_mode = request.args.get('view', 'auto')

        if (view_mode == 'auto' and ontology_name in ('physical-schema', 'physical-systems')
                and coll.resolve(ontology) == 'physical-systems'):
            response = redirect(url_for('main.collection_landing', key='physical-systems',
                                        layout=request.args.get('layout'), topic=request.args.get('topic')))
            response.vary.add('Accept')
            return response

        level = stack.level_for(ontology.name) if view_mode != 'standard' else None
        if level is not None and level.view in LEVEL_TEMPLATES:
            return _render_level_page(ontology, level)

        # Get all entities for this ontology
        stmt = select(OntologyEntity).where(
            OntologyEntity.ontology_id == ontology.id
        )
        all_entities = db.session.execute(stmt).scalars().all()

        # Check if this is a case ontology (use case view by default for cases)
        from web.case_display import is_case_ontology, organize_entities_for_case, get_domain_from_ontology

        if view_mode != 'standard' and policy.case_view and is_case_ontology(ontology_name, all_entities):
            # Use case view
            current_app.logger.info(f"Using case view for {ontology_name}")
            domain = get_domain_from_ontology(ontology_name)
            case_data = organize_entities_for_case(all_entities, domain)

            # Obligation-competition view model (defeasibility + R->P->O edges grouped
            # per obligation). Read-only; degrades to has_edges=False when absent.
            from web.case_competition import build_competition_clusters
            competition = build_competition_clusters(ontology.current_content)

            # NSPE citation chain: conclusion -> citesProvision -> provision -> establishes
            # -> concept. Joins the case TTL with the NSPE Code of Ethics ontology.
            from web.case_citations import build_citation_chain, build_conclusions
            nspe_ont = db.session.execute(
                select(Ontology).where(Ontology.name == stack.CASES_CODE)
            ).scalars().first()
            citations = build_citation_chain(
                ontology.current_content,
                nspe_ont.current_content if nspe_ont else None,
            )
            # Synthesized conclusions (the "cited by" chip targets) -- gives the chips
            # an on-page anchor + readable text instead of an opaque IRI.
            case_id = categories.case_id_from_name(ontology.name)
            conclusions = build_conclusions(ontology.current_content, case_id=case_id)

            # Single ordered block list shared by the sidebar nav and the body so
            # the two render in identical order (and the redundant YAML conclusions
            # section is dropped in favor of the richer conclusions panel).
            from web.case_display import build_ordered_blocks
            page_blocks = build_ordered_blocks(
                case_data['sections'], competition, citations, conclusions)

            # rdfs:label (and home ontology) of every class the case's rows are
            # typed with, so the cards and the "types used" chips print the
            # declared label rather than a split IRI fragment. One query.
            from web.case_display import case_role_index, class_label_index, type_uris_used
            type_labels = class_label_index(type_uris_used(all_entities))

            # Back-link to the ProEthica case page (the source of this ontology)
            base_url = current_app.config.get('PROETHICA_BASE_URL')
            proethica_case_url = f"{base_url.rstrip('/')}/cases/{case_id}" if base_url and case_id else None

            # The ontologies the case is written in and the code its conclusions cite
            case_vocabulary = {
                'intermediate': stack.LEVEL_BY_KEY['intermediate'].ontology,
                'extended': stack.LEVEL_BY_KEY['extended'].ontology,
                'cases': stack.CASES_VOCABULARY,
                'code': stack.CASES_CODE,
            }

            return render_template('ontology_case.html',
                                 ontology=ontology,
                                 case_id=case_id,
                                 proethica_case_url=proethica_case_url,
                                 case_vocabulary=case_vocabulary,
                                 case_sections=case_data['sections'],
                                 page_blocks=page_blocks,
                                 stats=case_data['stats'],
                                 type_labels=type_labels,
                                 case_roles=case_role_index(all_entities, case_id, type_labels),
                                 competition=competition,
                                 citations=citations,
                                 conclusions=conclusions)

        # A bridge of a collection renders from its contents: the ontologies that
        # it names and its statements with their rationales
        # (web.collection_taxonomy.bridge_view). ?view=standard keeps the generic page.
        bridge_index = _bridge_index(ontology) if view_mode != 'standard' else None
        if bridge_index is not None:
            return render_template('ontology_bridge.html',
                                   ontology=ontology,
                                   view=bridge_view(bridge_index, ontology.name, *_hosted(ontology)),
                                   credit=credit_for(ontology))

        # An ontology of a collection that declares categories renders from its
        # contents by category (web.collection_taxonomy). ?view=standard keeps
        # the generic page as its Schema view.
        rdf_index, scheme = _family(ontology)
        taxonomy = ontology_view(rdf_index, scheme, ontology.name) if scheme else None
        if taxonomy is not None and view_mode != 'standard':
            indexed_uris = {entity.uri for entity in all_entities}
            library_browser = None
            if ontology.name == 'physical-case-library' and coll.resolve(ontology) == 'physical-systems':
                from web.collection_cases import landing_cases, task_library_view

                declared, _ = _cases(ontology, rdf_index)
                if declared:
                    library_browser = {'cases': landing_cases(rdf_index, declared),
                                       'tasks': task_library_view(rdf_index, declared)}
            return render_template('ontology_taxonomy.html', library_browser=library_browser,
                                   ontology=ontology,
                                   view=taxonomy,
                                   case_base=hosted_case_base(ontology, indexed_uris),
                                   cases_link=_cases_link(ontology, rdf_index),
                                   credit=credit_for(ontology),
                                   shacl=shacl_view(ontology.current_content, ontology.base_uri),
                                   shacl_indexed_uris=indexed_uris)

        # Optional case filter: ?case=7 filters classes/individuals by discoveredInCase property
        case_filter = request.args.get('case', type=int)

        if case_filter:
            def matches_case(entity):
                if not entity.properties:
                    return False
                disc = entity.properties.get('discoveredincase') or entity.properties.get('discoveredInCase')
                if disc is None:
                    return False
                if isinstance(disc, list):
                    return str(case_filter) in [str(v) for v in disc]
                return str(disc) == str(case_filter)

            filtered = [e for e in all_entities if matches_case(e) or e.entity_type == 'property']
            all_entities = filtered

        # Standard ontology view - group entities by type
        classes = [e for e in all_entities if e.entity_type == 'class']
        # Label-sorted so the template's per-kind grouping lists alphabetically
        # rather than in DB insertion (extractor-pass) order.
        properties = sorted(
            (e for e in all_entities if e.entity_type == 'property'),
            key=lambda e: (e.label or e.uri or '').lower())
        # SKOS concepts (borrowed vocabulary terms) are listed alongside individuals so
        # they stay browsable; the entity page labels them "Concept", not "Individual".
        individuals = [e for e in all_entities if e.entity_type in ('individual', 'concept')]
        # Outside the ProEthica scope the individuals are listed by label with the
        # numbers in numeric order, so that the individuals of a case follow the
        # case. The ProEthica pages keep the order of the extraction.
        if coll.resolve(ontology) not in coll.proethica_scope():
            individuals.sort(key=lambda e: natural_label_key(e.label or e.uri))

        entities = {
            'classes': classes,
            'properties': properties,
            'individuals': individuals
        }

        # Count relationship instances
        stmt = select(func.count()).select_from(OntologyEntity).where(
            OntologyEntity.ontology_id == ontology.id,
            OntologyEntity.entity_type == 'class',
            OntologyEntity.parent_uri.isnot(None)
        )
        hierarchical_count = db.session.execute(stmt).scalar()

        stmt = select(func.count()).select_from(OntologyEntity).where(
            OntologyEntity.ontology_id == ontology.id,
            OntologyEntity.entity_type == 'property',
            OntologyEntity.domain.isnot(None)
        )
        domain_count = db.session.execute(stmt).scalar()

        stmt = select(func.count()).select_from(OntologyEntity).where(
            OntologyEntity.ontology_id == ontology.id,
            OntologyEntity.entity_type == 'property',
            OntologyEntity.range.isnot(None)
        )
        range_count = db.session.execute(stmt).scalar()

        relationships = {
            'hierarchical': hierarchical_count,
            'domain': domain_count,
            'range': range_count
        }
        relationships['total'] = relationships['hierarchical'] + relationships['domain'] + relationships['range']

        # Get versions
        stmt = select(OntologyVersion).where(
            OntologyVersion.ontology_id == ontology.id
        ).order_by(OntologyVersion.created_at.desc())
        versions = db.session.execute(stmt).scalars().all()

        # Counts, axioms and, on the core level page, the D-tuple grid
        stats = build_stats_context(ontology, entities, relationships, level=level)

        # The Schema view of a level or case ontology, or of an ontology with a
        # page by category, links back to its page
        schema_of = None
        if view_mode == 'standard':
            home = stack.level_for(ontology.name)
            schema_of = home.label if home else ('Case' if categories.case_id_from_name(ontology.name) else
                                                 ('Category' if taxonomy is not None else None))

        # Source and credit panel of the generic page: None for a row without
        # credit data, which covers every ProEthica ontology
        credit = credit_for(ontology) if level is None else None

        indexed_uris = {entity.uri for entity in all_entities}

        return render_template('ontology_detail.html',
                             ontology=ontology,
                             level=level,
                             schema_of=schema_of,
                             paged_individuals=rdf_index is not None,
                             case_base=hosted_case_base(ontology, indexed_uris),
                             cases_link=_cases_link(ontology, rdf_index),
                             credit=credit,
                             proethica_reasoning=policy.reasoning == 'proethica_merged',
                             entities=entities,
                             relationships=relationships,
                             versions=versions,
                             stats=stats,
                             case_filter=case_filter,
                             shacl=shacl_view(ontology.current_content, ontology.base_uri),
                             shacl_indexed_uris=indexed_uris)


    @bp.route('/ontology/<ontology_name>/case-section/<section_id>')
    def case_section(ontology_name, section_id):
        """The body of one section of a case page. The page loads the sections
        configured collapsed in config/case_display.yaml on demand: its script
        asks for ?fragment=1 and inserts the HTML; without JavaScript the link
        opens the same body as a page of its own. Kept out of search indexes."""
        from web.case_display import (is_case_ontology, organize_entities_for_case,
                                      get_domain_from_ontology, case_role_index, class_label_index, type_uris_used)
        ontology = db.one_or_404(select(Ontology).where(Ontology.name == ontology_name))
        collection_scope.activate(ontology)
        all_entities = db.session.execute(
            select(OntologyEntity).where(OntologyEntity.ontology_id == ontology.id)
        ).scalars().all()
        if not (coll.policy_for(ontology).case_view and is_case_ontology(ontology_name, all_entities)):
            abort(404)
        case_data = organize_entities_for_case(all_entities, get_domain_from_ontology(ontology_name))
        section = next((s for s in case_data['sections'] if s['id'] == section_id), None)
        if section is None:
            abort(404)
        members = list(section['entities']) + list(section['types_used'])
        for sub in section.get('subsections') or []:
            members += list(sub['entities']) + list(sub['types_used'])
        case_id = categories.case_id_from_name(ontology_name)
        role_section = section_id in ('agents', 'nine_concepts') and case_id
        type_labels = class_label_index(type_uris_used(all_entities if role_section else members))
        case_roles = case_role_index(all_entities, case_id, type_labels) if role_section else {}
        template = ('case_section_fragment.html' if request.args.get('fragment') == '1'
                    else 'case_section_page.html')
        response = make_response(render_template(template, ontology=ontology, section=section,
                                                 type_labels=type_labels, case_roles=case_roles))
        response.headers['X-Robots-Tag'] = 'noindex'
        return response


    @bp.route('/ontology/<ontology_name>/content')
    def ontology_content(ontology_name):
        """Return raw TTL content of an ontology."""
        stmt = select(Ontology).where(Ontology.name == ontology_name)
        ontology = db.one_or_404(stmt)
        content = ontology.current_content
        if content is None:
            return "No content available for this ontology", 404
        return content, 200, {'Content-Type': 'text/plain; charset=utf-8'}


    @bp.route('/ontology/<ontology_name>/shacl')
    def ontology_shacl_source(ontology_name):
        """Serve the stored shapes graph, including its vocabulary, without reserialization."""
        ontology = db.one_or_404(select(Ontology).where(Ontology.name == ontology_name))
        content = ontology.current_content
        if not shacl_view(content, ontology.base_uri)['has_shapes']:
            abort(404)
        if 'shape' in request.args:
            graph = rdflib.Graph().parse(data=content, format='turtle')
            shape = rdflib.URIRef(request.args['shape'])
            file = executable_shape(graph, shape)
            if not file:
                abort(404)
            content = file[1]
        return content, 200, {
            'Content-Type': 'text/plain; charset=utf-8',
            'X-Content-Type-Options': 'nosniff',
        }


    @bp.route('/entity/<ontology_name>/<fragment>')
    def entity_detail(ontology_name, fragment):
        """Entity detail page showing current state of an entity."""
        moved = term_redirects.target(ontology_name, fragment)
        if moved is term_redirects.PageStatus.GONE:
            abort(410)

        stmt = select(Ontology).where(Ontology.name == ontology_name)
        ontology = db.session.execute(stmt).scalar_one_or_none()

        # Every entity query of the page, the fallback below included, sees the
        # collection scope of the requested ontology (the ProEthica scope when the
        # name is unknown), so a ProEthica link does not land on an ontology of
        # another collection that shares the fragment (DUL and SOMA define Agent,
        # Role, Task and others)
        collection_scope.activate(ontology)

        entity = find_entity_by_fragment(ontology, fragment) if ontology else None
        # An evidence link is scoped to this case. A missing fragment must never
        # select a similarly named individual from a different case.
        case_id = categories.case_id_from_name(ontology_name)
        if case_id and request.args.get('view') == 'case':
            if not ontology:
                abort(404)
            if not entity or entity.uri != f'http://proethica.org/ontology/case/{case_id}#{fragment}':
                return redirect(url_for('ontology.ontology_detail_or_uri_resolution',
                                        ontology_name=ontology_name, _anchor='section-conclusions'))

        # The page of a term that a revision of its collection renamed or moved
        # answers with a redirect to the page of the term (services.term_redirects)
        if not entity and moved:
            return redirect(url_for('ontology.entity_detail', ontology_name=moved[0], fragment=moved[1]), code=301)

        # Cross-ontology fallback: entity may be in a related ontology
        # (e.g., classes targeted to proethica-intermediate are in proethica-intermediate-extended).
        # A shared class exists both in the definitional ontology (intermediate / extended,
        # which carries the provenance) and in each case ontology that uses it. Prefer the
        # definitional copy so the page lands on the one holding firstDiscoveredInCase etc.
        if not entity:
            # The ontologies of the candidates in one query, not one per candidate
            candidates = db.session.execute(
                select(OntologyEntity).options(selectinload(OntologyEntity.ontology))
                .where(uri_ends_with_fragment(fragment))
            ).scalars().all()
            if candidates:
                entity = next(
                    (e for e in candidates
                     if e.ontology and not e.ontology.name.startswith('proethica-case-')),
                    candidates[0])
                ontology = entity.ontology
            else:
                abort(404)

        # The RDF index of the collection comes first: a case of a collection
        # that declares the parts of a case page has that page
        # (web.collection_cases), unless the request asks for ?view=standard
        rdf_index, scheme = _family(ontology)
        declared, collection = _cases(ontology, rdf_index)
        case = case_view(rdf_index, declared, entity.uri) if declared is not None and declared.parts else None
        if case is not None and request.args.get('view') != 'standard':
            physical_case = coll.resolve(ontology) == 'physical-systems'
            scenes = case_scene_downloads(rdf_index, rdflib.URIRef(entity.uri)) if physical_case else []
            reader_case = reviewed_case_url(current_app.config['PHYSICAL_CASE_CATALOG'], entity.uri,
                                            current_app.config['PHYSICAL_CASE_READER_ORIGIN']) if physical_case else None
            adaptation_scheme = adaptation(rdf_index, declared)
            return render_template('collection_case.html', ontology=ontology, collection=collection, case=case,
                                   scene_downloads=scenes, reader_case=reader_case,
                                   source_cases=adaptation_sources(rdf_index, adaptation_scheme, rdflib.URIRef(entity.uri)),
                                   adaptable=adaptation_scheme is not None)
        case_page_url = (url_for('ontology.entity_detail', ontology_name=ontology.name, fragment=fragment)
                         if case is not None else None)

        children = get_entity_children(ontology, entity)
        # Outside the ProEthica scope the children are listed with the numbers of
        # their labels in numeric order, as the individuals of the ontology page are
        if coll.resolve(ontology) not in coll.proethica_scope():
            children = sorted(children, key=lambda e: natural_label_key(e.label or e.uri))
        ttl_content = generate_entity_ttl_display(entity, ontology)
        physical_class = rdf_index is not None and entity.entity_type == 'class' and coll.resolve(ontology) == 'physical-systems'
        subject = rdflib.URIRef(entity.uri)
        downloads = (evidence_downloads(rdf_index, subject) if rdf_index and entity.entity_type == 'individual'
                     and coll.resolve(ontology) == 'physical-systems' else [])
        file_sources = {(rdflib.DCTERMS.source, rdflib.URIRef(link['source'])) for link in downloads}
        semantic_links = entity_semantic_links(entity, ontology, skip_related_match=physical_class,
                                               omitted_values=file_sources)
        using_cases = entity_using_cases(entity)
        # The path of a class and the values of an individual come from the RDF
        # index of the collection where one exists, and its category from the
        # collection ontology
        class_view = (rdf_index.entity(subject, request.args.get('instances_page', 1, type=int),
                                       omitted_values=file_sources)
                      if rdf_index else None)
        category = term_category(rdf_index, scheme, entity.uri) if scheme else None
        lookup = _hosted(ontology)[0] if rdf_index else None
        cls = rdflib.URIRef(entity.uri)
        sources = class_source_relationships(rdf_index, cls, lookup) if physical_class else []
        prop_groups = categorize_entity_properties(entity, focus=class_view, class_sources=sources)
        # A relation of a collection with an RDF index is read from the index, as
        # the page of its ontology reads it. Its definition leads the Definition
        # card, and the comment of the row follows it.
        relation = relation_view(rdf_index, entity.uri) if rdf_index and entity.entity_type == 'property' else None
        if relation and relation['definition'] and not prop_groups['definition']:
            prop_groups['definition'] = [relation['definition']]
        # What the bridges of the collection state of the term stands beside the
        # parents that its module states (web.collection_taxonomy.bridge_statements)
        bridged = bridge_statements(rdf_index, entity.uri, lookup) if rdf_index else []
        # The cases that lead to the term by a declared path, and the occurrent
        # parts of a process in their order
        cases_of_term = term_cases(rdf_index, declared, entity.uri) if declared is not None else []
        parts = occurrent_parts(rdf_index, entity.uri) if rdf_index is not None else []
        # The table of the values of the entity, where the collection ontology
        # declares a value table and a group of the table has a row for the entity
        values = values_view(rdf_index, _value_table(ontology, rdf_index), entity.uri)
        prop_groups['relationship_targets'] = _relationship_targets(prop_groups['relationships'], ontology)
        class_schema = class_property_schema(entity, focus=class_view)
        hierarchy = class_view['hierarchy'] if class_view else class_hierarchy(entity)
        disjoint_classes = entity_disjoint_classes(entity, ontology)
        secondary_parents = entity_secondary_parents(entity)
        equivalent_class = entity_equivalent_class(entity, ontology)
        # Incoming edges for INDIVIDUALS only (classes have the class-page
        # Referenced By section; parsing the full version content per request
        # is reserved for the case-individual pages that need it).
        incoming_edges = (entity_incoming_edges(entity, ontology)
                          if entity.entity_type in ('individual', 'concept') else [])
        # The same discovery markers identify the source case of an individual
        # and the cases in which an extended class was discovered.
        case_provenance = entity_case_provenance(entity)
        # SHACL node shapes: their sh:property rows are blank nodes (the raw
        # ids used to leak onto the page); render the parsed field contract
        # instead via the same cached parser the class pages use.
        shape_fields = []
        if str(entity.parent_uri or '').endswith('shacl#NodeShape'):
            from web.ontology_routes.helpers import shape_attr_schema
            shape_fields = shape_attr_schema(fragment)

        shacl = shacl_view(ontology.current_content, ontology.base_uri)
        validation = None
        tags, superclasses = (), []
        if physical_class:
            validation = class_validation(rdf_index, cls)
            tags = definition_source_tags(rdf_index, cls, collection.graph_source_tags)
            superclasses = [row for row in bridged if row['stated'] and row['relation'] == 'subclass of']
            bridged = [row for row in bridged if row not in superclasses]
        observed_ranges = [row for row in shacl['observed_ranges']
                           if entity.uri in (row['range']['iri'], row['shape']['iri'])]
        individual = classification = None
        case_roles = {}
        if (case_id and ontology.name == ontology_name and coll.policy_for(ontology).case_view
                and entity.entity_type == 'individual'):
            from web.case_display import case_individual_classification, case_role_index
            classification = case_individual_classification(entity, case_id, hierarchy)
            from web.case_evidence import case_target_labels, individual_view
            from web.ontology_routes.helpers.graphs import current_graph
            graph = current_graph(ontology)
            if graph is not None:
                from rdflib import URIRef
                from web.case_citations import CORE
                node = URIRef(entity.uri)
                neighbours = {str(o) for o in graph.objects(node, CORE.hasRole)}
                neighbours.update(str(s) for s in graph.subjects(CORE.hasRole, node))
                if neighbours:
                    related = db.session.execute(select(OntologyEntity).where(
                        OntologyEntity.ontology_id == ontology.id,
                        OntologyEntity.uri.in_(neighbours))).scalars().all()
                    case_roles = case_role_index([entity, *related], case_id)
            prop_groups['target_labels'] = case_target_labels(
                graph, case_id, entity.uri, prop_groups['relationships'])
            if request.args.get('view') != 'standard':
                individual = individual_view(graph, case_id, entity.uri)
        return render_template('entity_detail.html',
                             individual=individual,
                             case_classification=classification,
                             case_roles=case_roles,
                             ontology=ontology,
                             entity=entity,
                             class_view=class_view,
                             term_category=category,
                             relation=relation,
                             bridge_statements=bridged,
                             embeddings=coll.embeddings_allowed(ontology),
                             validation=validation, observed_ranges=observed_ranges,
                             class_sources=sources, definition_tags=tags, bridge_superclasses=superclasses,
                             fragment=fragment,
                             children=children,
                             hierarchy=hierarchy,
                             disjoint_classes=disjoint_classes,
                             secondary_parents=secondary_parents,
                             equivalent_class=equivalent_class,
                             incoming_edges=incoming_edges,
                             case_provenance=case_provenance,
                             shape_fields=shape_fields,
                             ttl_content=ttl_content,
                             prop_groups=prop_groups,
                             semantic_links=semantic_links, evidence_downloads=downloads,
                             using_cases=using_cases,
                             term_cases=cases_of_term,
                             cases_collection=collection.key if collection is not None else None,
                             occurrent_parts=parts,
                             value_table=values,
                             case_page_url=case_page_url,
                             class_schema=class_schema,
                             version_tag=None,
                             version_date=None,
                             shacl_kind=shacl['entity_kinds'].get(entity.uri))


    @bp.route('/entity/<ontology_name>/version/<version_tag>/<fragment>')
    def entity_detail_versioned(ontology_name, version_tag, fragment):
        """Entity detail page showing entity at a specific tagged version."""
        stmt = select(Ontology).where(Ontology.name == ontology_name)
        ontology = db.one_or_404(stmt)

        # Find the tagged version
        version_stmt = select(OntologyVersion).where(
            OntologyVersion.ontology_id == ontology.id,
            OntologyVersion.version_tag == version_tag
        )
        version = db.session.execute(version_stmt).scalar_one_or_none()
        if not version:
            from flask import abort
            abort(404)

        # Parse entity from the version's TTL content
        entity_data = extract_entity_from_ttl(reader_content(ontology.name, version.content), ontology, fragment)
        if not entity_data:
            from flask import abort
            abort(404)

        version_date = version.created_at.strftime('%Y-%m-%d') if version.created_at else None

        return render_template('entity_detail.html',
                             ontology=ontology,
                             entity=entity_data,
                             fragment=fragment,
                             children=[],
                             ttl_content=entity_data.get('_ttl', ''),
                             version_tag=version_tag,
                             version_date=version_date)
    @bp.route('/ontology/<ontology_name>.<format_ext>')
    def ontology_format_specific(ontology_name, format_ext):
        """
    Format-specific ontology endpoints for explicit format requests.

    Examples:
    - /ontology/w3c-prov-o.ttl -> Turtle
    - /ontology/w3c-prov-o.rdf -> RDF/XML
    - /ontology/w3c-prov-o.jsonld -> JSON-LD
    """
        stmt = select(Ontology).where(Ontology.name == ontology_name)
        ontology = db.one_or_404(stmt)
        content = ontology.current_content

        if content is None:
            return jsonify({
                'error': 'No content available for this ontology',
                'ontology': ontology_name
            }), 404

        # Format mapping
        format_mapping = {
            'ttl': ('turtle', 'text/turtle'),
            'rdf': ('xml', 'application/rdf+xml'),
            'xml': ('xml', 'application/rdf+xml'),
            'jsonld': ('json-ld', 'application/ld+json'),
            'json': ('json-ld', 'application/ld+json'),
            'nt': ('nt', 'application/n-triples'),
            'n3': ('n3', 'text/n3')
        }

        if format_ext not in format_mapping:
            return jsonify({'error': f'Unsupported format: {format_ext}'}), 400

        rdf_format, mime_type = format_mapping[format_ext]

        try:
            from rdflib import Graph
            g = Graph()
            g.parse(data=content, format='turtle')

            if rdf_format == 'turtle':
                output_content = content  # Already in turtle
            else:
                output_content = g.serialize(format=rdf_format)

            response = current_app.response_class(
                output_content,
                mimetype=mime_type,
                headers={
                    'Content-Disposition': f'attachment; filename="{ontology_name}.{format_ext}"',
                    'Link': f'<{ontology.base_uri}>; rel="canonical"',
                    'Access-Control-Allow-Origin': '*'
                }
            )

            current_app.logger.info(f"Served ontology {ontology_name} as {format_ext} format")
            return response

        except Exception as e:
            current_app.logger.error(f"Error converting ontology to {format_ext}: {e}")
            return jsonify({
                'error': f'Error converting to {format_ext} format',
                'details': str(e)
            }), 500
    @bp.route('/ontology/<ontology_name>/version/<version_id>')
    def get_ontology_version(ontology_name, version_id):
        """Get a specific version of an ontology."""
        version = db.get_or_404(OntologyVersion, version_id)
        if version.ontology.name != ontology_name:
            abort(404)

        return jsonify({
            'content': reader_content(ontology_name, version.content),
            'version': version.version_number,
            'commit_message': version.change_summary,
            'created_at': version.created_at.isoformat() if version.created_at else None
        })


    @bp.route('/ontology/<ontology_name>/settings')
    @login_required
    def ontology_settings(ontology_name):
        """Ontology settings page."""
        if not current_user.can_perform_action('edit'):
            flash('You do not have permission to edit ontology settings', 'error')
            return redirect(url_for('ontology.ontology_detail_or_uri_resolution', ontology_name=ontology_name))

        stmt = select(Ontology).where(Ontology.name == ontology_name)
        ontology = db.one_or_404(stmt)
        md = ontology.meta_data or {}
        # Subcategory suggestions: every value already in use, so labels stay consistent
        used_subs = sorted({
            (o.meta_data or {}).get(categories.SUBCATEGORY_KEY)
            for o in db.session.execute(select(Ontology)).scalars()
            if (o.meta_data or {}).get(categories.SUBCATEGORY_KEY)
        })
        collections_config = coll.get_config()
        default_collection = collections_config.get(coll.resolve(ontology, explicit=False))
        return render_template('ontology_settings.html', ontology=ontology,
                               explicit_category=md.get(categories.CATEGORY_KEY),
                               explicit_subcategory=md.get(categories.SUBCATEGORY_KEY),
                               default_category=ontology.classification.rule_category,
                               category_options=categories.known_category_keys(),
                               subcategory_options=used_subs,
                               explicit_collection=md.get(categories.COLLECTION_KEY),
                               default_collection=default_collection,
                               collection_options=collections_config.collections)
