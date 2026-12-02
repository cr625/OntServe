"""Project case-base assertions onto the ontology detail page."""

from collections import defaultdict
from functools import lru_cache

from rdflib import Graph, Namespace, OWL, RDF, RDFS, URIRef
from rdflib.namespace import PROV

PHYS = Namespace("https://ontserve.ontorealm.net/ontology/physical-systems#")


def case_base_view(content, base_uri, resolve, load_import=None):
    """Read the documented case sets and any case-base imports supplied by the local store.

    resolve(iri, label) supplies the public label and URL for a linked resource.
    Only the explicit cases in a set count towards the summary. Cases can belong
    to multiple retrieval categories and adaptations can share a run.
    """
    if not content or not base_uri or "organizesCaseSet" not in content:
        return None
    graph = Graph().parse(data=content, format="turtle")
    ontology = next((node for node in graph.subjects(RDF.type, OWL.Ontology)
                     if str(node).rstrip("/#") == base_uri.rstrip("/#")), None)
    if ontology is None:
        return None
    sets = sorted(graph.objects(ontology, PHYS.organizesCaseSet))
    if not sets:
        return None

    # Only case data belongs in the view. The caller supplies same-collection
    # stored RDF; no ontology IRI is handed to a network parser.
    pending = list(graph.objects(ontology, OWL.imports))
    loaded = {ontology}
    while pending and load_import:
        imported = pending.pop()
        if imported in loaded:
            continue
        loaded.add(imported)
        blob = load_import(str(imported))
        if not blob or "organizesCaseSet" not in blob:
            continue
        data = Graph().parse(data=blob, format="turtle")
        if not any(data.objects(imported, PHYS.organizesCaseSet)):
            continue
        graph += data
        pending.extend(data.objects(imported, OWL.imports))
    set_docs = {root: doc for doc, root in graph.subject_objects(PHYS.organizesCaseSet)}

    @lru_cache(maxsize=None)
    def term(node):
        label = graph.value(node, RDFS.label)
        return resolve(str(node), str(label) if label is not None else None)

    def terms(nodes):
        return sorted((term(node) for node in set(nodes)), key=lambda row: row["label"].casefold())

    def related(subjects, prop):
        return {obj for subject in subjects for obj in graph.objects(subject, prop)
                if isinstance(obj, URIRef)}

    def build_tree(node, ancestors=frozenset()):
        children = []
        inherited = set()
        complete = any(graph.predicate_objects(node))
        included_sets = {node}
        for child in sorted(related([node], PHYS.hasCaseSubset), key=lambda n: term(n)["label"].casefold()):
            if child in ancestors or child == node:
                continue
            subtree, child_cases, child_sets = build_tree(child, ancestors | {node})
            children.append(subtree)
            complete = complete and subtree["complete"]
            inherited.update(child_cases)
            included_sets.update(child_sets)
        direct = related([node], PHYS.hasCase)
        leaves = [{"case": term(case), "sources": terms(related([case], PHYS.adaptsCase)),
                   "revisions": terms(related([case], PROV.wasRevisionOf))}
                  for case in sorted(direct - inherited, key=lambda n: term(n)["label"].casefold())]
        members = direct | inherited
        doc = set_docs.get(node)
        return {"set": term(node), "document": term(doc) if doc else None,
                "children": children, "entries": leaves, "count": len(members), "complete": complete}, members, included_sets

    details = []
    for case_set in sets:
        tree, cases, included_sets = build_tree(case_set)
        runs = related(cases, PHYS.hasRecord)
        setups = related(cases, PHYS.hasSetup)
        observations = related(included_sets, PHYS.hasContextObservation)
        categories = defaultdict(list)
        adapted = 0
        for case in sorted(cases, key=lambda node: term(node)["label"].casefold()):
            sources = related([case], PHYS.adaptsCase)
            adapted += bool(sources)
            entry = {"case": term(case), "sources": terms(sources)}
            for category in related([case], PHYS.caseCategory) or {None}:
                categories[category].append(entry)
        groups = [{"category": term(category) if category else None, "entries": entries}
                  for category, entries in categories.items()]
        groups.sort(key=lambda group: (
            group["category"] is None, group["category"]["label"].casefold() if group["category"] else ""
        ))
        simulated = sum((case, RDF.type, PHYS.SimulationCase) in graph for case in cases)
        simulated_runs = sum((run, RDF.type, PHYS.SimulationRunRecord) in graph for run in runs)
        details.append({
            "tree": tree, "set": term(case_set), "case_count": len(cases), "run_count": len(runs),
            "adapted_count": adapted, "simulation_count": simulated,
            "simulation_type": term(PHYS.SimulationCase) if simulated else None,
            "simulation_run_count": simulated_runs,
            "simulation_run_type": term(PHYS.SimulationRunRecord) if simulated_runs else None,
            "models": terms(related(setups, PHYS.equipmentModelType)), "setups": terms(setups),
            "context": [{"review": term(review), "episodes": terms(related([review], PHYS.documentsExecution))}
                        for review in sorted(observations)],
            "groups": groups,
        })
    definitions = (PHYS.Case, PHYS.CaseBundle, PHYS.SpecifiedCase, PHYS.CaseComponent,
                   PHYS.CaseSet, PHYS.CaseTemplate)
    return {"documents": {str(doc) for doc in set_docs.values()},
            "description": graph.value(ontology, RDFS.comment),
            "sets": details, "definitions": [term(t) for t in definitions]}


def root_case_documents(graph):
    """The IRIs of the documents that organize a case set which is the subset
    of no other case set. Such a document is the entry of a case library."""
    subsets = set(graph.objects(None, PHYS.hasCaseSubset))
    return sorted({str(doc) for doc, root in graph.subject_objects(PHYS.organizesCaseSet)
                   if isinstance(doc, URIRef) and root not in subsets})


def hosted_case_base(ontology, indexed_uris=()):
    """Build the view using native term routes and approved local collection data."""
    from flask import url_for
    from sqlalchemy import select
    from services import collections as coll
    from web.models import db, Ontology
    from web.ontology_routes.helpers import definitional_entity_for_uri

    documents = {ontology.base_uri.rstrip('/#'): ontology}

    def load_import(iri):
        row = db.session.execute(select(Ontology).where(Ontology.base_uri == iri)).scalars().first()
        if row is None or coll.resolve(row) != coll.resolve(ontology):
            return None
        documents[iri] = row
        return row.current_content

    def resolve(iri, label):
        if iri in documents:
            owner = documents[iri]
            href = url_for('ontology.ontology_detail_or_uri_resolution', ontology_name=owner.name)
            return {'label': label or owner.name, 'href': href + '#case-base', 'name': owner.name}
        fragment = iri.rsplit('#', 1)[-1].rsplit('/', 1)[-1]
        if iri.startswith(ontology.base_uri.rstrip('/#') + '#') and iri in indexed_uris:
            href = url_for('ontology.entity_detail', ontology_name=ontology.name, fragment=fragment)
            return {'label': label or fragment, 'href': href}
        entity = definitional_entity_for_uri(iri)
        if entity is not None and entity.ontology:
            href = url_for('ontology.entity_detail', ontology_name=entity.ontology.name, fragment=fragment)
            return {'label': label or entity.label or fragment, 'href': href}
        return {'label': label or fragment, 'href': iri if iri.startswith(('https://', 'http://')) else None}

    return case_base_view(ontology.current_content, ontology.base_uri, resolve, load_import)
