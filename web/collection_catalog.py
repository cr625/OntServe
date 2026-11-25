"""Read the class hierarchy and document entries of a locally hosted RDF catalog."""

from functools import lru_cache

from rdflib import Graph, Namespace, RDF, RDFS, URIRef
from rdflib.namespace import DCTERMS

from web.case_base_display import PHYS, hosted_case_base

SCHEMA = Namespace("https://schema.org/")


def catalog_view(content, iri, resolve):
    graph = Graph().parse(data=content, format="turtle")
    catalogs = list(graph.objects(URIRef(iri), PHYS.describesCatalog))
    if len(catalogs) != 1:
        return None
    catalog, = catalogs
    if (catalog, RDF.type, PHYS.OntologyCatalog) not in graph:
        return None
    items = set(graph.objects(catalog, PHYS.hasCatalogEntry))

    @lru_cache(maxsize=None)
    def term(node):
        label = graph.value(node, RDFS.label)
        return resolve(str(node), str(label) if label is not None else None)

    def order(node):
        position = graph.value(node, SCHEMA.position)
        rank = position.toPython() if position is not None else None
        return (rank if isinstance(rank, int) else float("inf"), term(node)["label"].casefold(), str(node))

    parents = {child: set(graph.objects(child, RDFS.subClassOf))
               for child in graph.subjects(RDFS.subClassOf, None) if isinstance(child, URIRef)}

    def below(child, ancestor):
        pending, visited = [child], set()
        while pending:
            current = pending.pop()
            if current == ancestor:
                return True
            if current not in visited:
                visited.add(current)
                pending.extend(parents.get(current, ()))
        return False

    @lru_cache(maxsize=None)
    def entry(item):
        docs = sorted(graph.objects(item, PHYS.catalogedOntology))
        return {"entry": term(item), "documents": [term(doc) for doc in docs],
                "sources": [term(src) for src in sorted(graph.objects(item, DCTERMS.source)) if isinstance(src, URIRef)],
                "terms": [term(node) for node in sorted(graph.objects(item, PHYS.featuredTerm), key=order)]}

    # Explicit types assign entries. A redundant ancestor type needn't list a
    # resource twice, while independent roles (e.g. rule and profile) stay visible.
    direct = {}
    for item in items:
        types = {t for t in graph.objects(item, RDF.type) if below(t, PHYS.OntologyCatalogEntry)}
        direct[item] = {t for t in types if not any(other != t and below(other, t) for other in types)}

    def branch(kind, active):
        children = [t for t, supers in parents.items() if kind in supers and t not in active]
        return {"kind": term(kind), "entries": [entry(i) for i in sorted(items, key=order) if kind in direct[i]],
                "children": [branch(child, active | {child}) for child in sorted(children, key=order)]}

    roots = branch(PHYS.OntologyCatalogEntry, {PHYS.OntologyCatalogEntry})
    library_docs = {doc for item, types in direct.items() if any(below(t, PHYS.CaseLibraryEntry) for t in types)
                    for doc in graph.objects(item, PHYS.catalogedOntology)}
    return {"record": term(catalog), "ontology": term(URIRef(iri)), "count": len(items),
            "hierarchy": roots, "library_iris": sorted(map(str, library_docs))}


def hosted_catalog(iri, members):
    from flask import url_for
    from web.ontology_routes.helpers import definitional_entity_for_uri

    documents = {o.base_uri.rstrip("/#"): o for o in members if o.base_uri}
    source = documents.get(iri)
    if source is None or not source.current_content:
        return None

    def resolve(uri, label):
        if uri in documents:
            doc = documents[uri]
            return {"label": label or (doc.meta_data or {}).get("display_name") or doc.name,
                    "href": url_for('ontology.ontology_detail_or_uri_resolution', ontology_name=doc.name)}
        fragment = uri.rsplit('#',1)[-1].rsplit('/',1)[-1]
        target = definitional_entity_for_uri(uri)
        if target and target.ontology:
            return {"label": label or target.label or fragment,
                    "href": url_for('ontology.entity_detail',ontology_name=target.ontology.name, fragment=fragment)}
        return {"label": label or fragment, "href": uri if uri.startswith(("http://","https://")) else None}

    view = catalog_view(source.current_content, iri, resolve)
    if view is not None:
        view["libraries"] = [base for library in view["library_iris"] if library in documents
                             and (base := hosted_case_base(documents[library]))]
    return view
