#!/usr/bin/env python3
"""
Pellet validation pipeline (library module).

Differs from editor.reasoning_service in two critical ways:
  1. Merges proethica-core and proethica-intermediate from local disk into the
     case graph BEFORE reasoning, so the AllDisjointClasses axiom and the
     BFO/IAO superclass chain are actually present for Pellet to check.
  2. Strips owl:imports triples for EXTERNAL vocabularies (BFO, IAO, RO,
     OWL-Time) so owlready2 does not attempt to fetch them over the network.

Usage (as library):
    from pellet_validate import validate_case
    result = validate_case("proethica-case-72")
"""
import hashlib
import logging
import os
import sys
import tempfile
import time
from dataclasses import dataclass, field, asdict
from functools import lru_cache
from pathlib import Path
from typing import Optional

import rdflib
from rdflib import Graph, OWL, RDF, RDFS, URIRef, Literal

ONTSERVE_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ONTSERVE_ROOT / "web"
sys.path.insert(0, str(ONTSERVE_ROOT))
sys.path.insert(0, str(WEB_DIR))

FOUNDATION_TTL = ONTSERVE_ROOT / "ontologies" / "proethica-foundation.ttl"
CORE_TTL = ONTSERVE_ROOT / "ontologies" / "proethica-core.ttl"
INTERMEDIATE_TTL = ONTSERVE_ROOT / "ontologies" / "proethica-intermediate.ttl"
# proethica-cases added to the merge 2026-07-04 (user decision): the analysis-layer
# classes (EthicalQuestion, EthicalConclusion, DecisionPoint, QuestionEmergence, ...)
# type hundreds of individuals per case; without this they passed validation by
# invisibility. Safe post the DecisionPoint re-anchoring (all eight classes are IAO
# information content entities; the former ICE-vs-occurrent trap is defused) and post
# the v3.0.0 slim (8 classes, no properties, no LangExtract residue).
CASES_TTL = ONTSERVE_ROOT / "ontologies" / "proethica-cases.ttl"
# The NSPE Code ontology (DB id 246, exported to disk 2026-07-06 so the reasoner merge
# can type the nspe: CodeProvision individuals the establishedBy/citesProvision edges
# target; before this the objects were untyped in every Pellet/SHACL run).
NSPE_TTL = ONTSERVE_ROOT / "ontologies" / "NSPE Code of Ethics.ttl"
EXTENDED_TTL = ONTSERVE_ROOT / "ontologies" / "proethica-intermediate-extended.ttl"
ROLE = URIRef("http://proethica.org/ontology/core#Role")

# Never merge the whole discovered vocabulary. It contains examples from
# unrelated cases and axioms outside the role hierarchy.

log = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    ontology_name: str
    consistent: bool
    runtime_seconds: float
    triples_merged: int
    classes_loaded: int
    properties_loaded: int
    individuals_loaded: int
    inferred_type_assertions: int = 0
    inferred_subclass_assertions: int = 0
    disjointness_violations: int = 0
    error: Optional[str] = None
    error_explanation: Optional[str] = None


def _fetch_case_content_from_db(ontology_name: str) -> str:
    """Load case TTL from ontology_versions (current)."""
    from config.config_loader import load_ontserve_config
    load_ontserve_config()
    from flask import Flask
    from web.app_config import config as flask_config
    from web.models import db, init_db, Ontology, OntologyVersion

    app = Flask(__name__)
    app.config.from_object(flask_config[os.environ.get("FLASK_CONFIG", "development")])
    init_db(app)
    with app.app_context():
        ont = Ontology.query.filter_by(name=ontology_name).first()
        if not ont:
            raise RuntimeError(f"ontology {ontology_name} not found")
        ver = OntologyVersion.query.filter_by(
            ontology_id=ont.id, is_current=True
        ).first()
        if not ver:
            raise RuntimeError(f"no current version for {ontology_name}")
        return ver.content


CATEGORY_TO_CORE = {
    "Role": URIRef("http://proethica.org/ontology/core#Role"),
    "Principle": URIRef("http://proethica.org/ontology/core#Principle"),
    "Obligation": URIRef("http://proethica.org/ontology/core#Obligation"),
    "State": URIRef("http://proethica.org/ontology/core#State"),
    "Resource": URIRef("http://proethica.org/ontology/core#Resource"),
    "Action": URIRef("http://proethica.org/ontology/core#Action"),
    "Event": URIRef("http://proethica.org/ontology/core#Event"),
    "Capability": URIRef("http://proethica.org/ontology/core#Capability"),
    "Constraint": URIRef("http://proethica.org/ontology/core#Constraint"),
}
RDFS_SUBCLASSOF = URIRef("http://www.w3.org/2000/01/rdf-schema#subClassOf")
# Inverse of CATEGORY_TO_CORE: a materialized direct core class -> its category
# name. The category an individual belongs to is read from its materialized direct
# rdf:type proeth-core:<Category> (CMT-1), not the retired conceptCategory literal.
CORE_TO_CATEGORY = {v: k for k, v in CATEGORY_TO_CORE.items()}


def _add_missing_subclass_declarations(g: Graph) -> int:
    """For each LLM-generated class used as rdf:type but not declared with
    rdfs:subClassOf, derive the parent core class from the individual's materialized
    direct rdf:type proeth-core:<Category> (CMT-1) and add the missing declaration.

    Returns the number of subClassOf triples added.

    LOAD-BEARING; not made redundant by the foundation stub (verified 2026-06-01).
    Modern staged re-extraction commits (e.g. case-15 run 52) leave a case TTL
    whose compound classes carry no subClassOf-core in the case file itself; that
    declaration lives in proethica-intermediate-extended, which this harness does
    NOT load (it merges foundation + core + intermediate + case only). Without
    this patch those classes are orphan to Pellet and the nine-way disjointness
    cannot fire on their individuals (case-15 needs 43 such patches; older
    corpus cases such as case-72 bake subClassOf-core into the TTL and need none).
    The patch supplies case-class -> core; the foundation stub supplies core ->
    BFO, so together the reconstructed chain reaches BFO and the alignment is
    fully resolved. The retired conceptCategory literal is no longer read; the
    materialized direct type carries the same category one hop away.
    """
    added = 0
    # Collect (class_uri -> category) from the materialized direct type of instances
    class_categories = {}
    for ind in g.subjects(RDF.type, OWL.NamedIndividual):
        types = list(g.objects(ind, RDF.type))
        direct = next((CORE_TO_CATEGORY[t] for t in types if t in CORE_TO_CATEGORY), None)
        if not direct:
            continue
        for cls in types:
            if cls == OWL.NamedIndividual or cls in CORE_TO_CATEGORY:
                continue
            # Check if class already has a subClassOf declaration
            existing = list(g.objects(cls, RDFS_SUBCLASSOF))
            if existing:
                continue
            class_categories.setdefault(cls, direct)

    for cls_uri, cat in class_categories.items():
        core_parent = CATEGORY_TO_CORE.get(cat)
        if core_parent:
            g.add((cls_uri, RDF.type, OWL.Class))
            g.add((cls_uri, RDFS_SUBCLASSOF, core_parent))
            added += 1

    return added


@lru_cache(maxsize=1)
def _role_parents(path: Path, modified_ns: int, size: int) -> dict:
    """Index named role parents once per local version, including cross-file chains."""
    hierarchy = Graph()
    for source in (CORE_TTL, INTERMEDIATE_TTL, path):
        hierarchy.parse(str(source), format="turtle")
    parents = {}
    pending = [ROLE]
    seen = set()
    while pending:
        parent = pending.pop()
        if parent in seen:
            continue
        seen.add(parent)
        for child in hierarchy.subjects(RDFS.subClassOf, parent):
            if isinstance(child, URIRef) and child != parent:
                parents.setdefault(child, set()).add(parent)
                pending.append(child)
    return parents


def _include_role_parents(graph: Graph, case: Graph) -> None:
    """Follow only the named ancestors of roles used by this case.

    These assertions come from the shared vocabulary. Do not infer a
    profession from a label or add a missing parent from another individual.
    Some test and standalone installations have no discovered vocabulary.
    """
    try:
        stat = EXTENDED_TTL.stat()
    except FileNotFoundError:
        return
    parents = _role_parents(EXTENDED_TTL, stat.st_mtime_ns, stat.st_size)
    pending = set(case.objects(None, RDF.type)) | set(case.objects(None, RDFS.subClassOf))
    seen = set()
    while pending:
        child = pending.pop()
        if child in seen:
            continue
        seen.add(child)
        for parent in parents.get(child, ()):
            graph.add((child, RDFS.subClassOf, parent))
            pending.add(parent)


def _build_merged_graph(case_content: str) -> Graph:
    g = Graph()
    # Foundation stub first: the curated BFO/IAO/RO subset core aligns to, declared
    # locally so the alignment is reasoned (branch disjointness + subclass chains) rather
    # than dangling. Replaces reliance on the stripped external bfo.owl/iao.owl/ro.owl.
    g.parse(str(FOUNDATION_TTL), format="turtle")
    g.parse(str(CORE_TTL), format="turtle")
    g.parse(str(INTERMEDIATE_TTL), format="turtle")
    g.parse(str(CASES_TTL), format="turtle")
    g.parse(str(NSPE_TTL), format="turtle")
    case = Graph().parse(data=case_content, format="turtle")
    g += case
    _include_role_parents(g, case)

    # Remove ALL owl:imports triples — we've merged everything we need locally.
    for s, p, o in list(g.triples((None, OWL.imports, None))):
        g.remove((s, p, o))

    # Add missing rdfs:subClassOf for LLM-generated types
    n = _add_missing_subclass_declarations(g)
    if n:
        # R1 self-contained-TTL safety net (2026-06-04): a self-contained case TTL
        # (commit-time subClassOf-core emission) needs ZERO patches here. A non-zero
        # count means this case was persisted WITHOUT its subclass chain and is being
        # validated against a reconstructed graph, not the stored artifact -- WARN so
        # it is visible rather than silently reconstructed.
        log.warning(
            "pellet_validate patched %d missing subClassOf-core declarations from the "
            "materialized direct type -- this case TTL is NOT self-contained (validated "
            "against a reconstructed graph, not the persisted one). Re-commit/backfill "
            "to fix.", n
        )

    return g


def validate_case(ontology_name: str) -> ValidationResult:
    import owlready2

    t0 = time.time()

    try:
        case_content = _fetch_case_content_from_db(ontology_name)
    except Exception as exc:
        return ValidationResult(
            ontology_name=ontology_name,
            consistent=False,
            runtime_seconds=0.0,
            triples_merged=0,
            classes_loaded=0,
            properties_loaded=0,
            individuals_loaded=0,
            error=f"db-fetch-failed: {exc}",
        )

    return validate_case_from_content(ontology_name, case_content, t0)


def validate_case_from_content(
    ontology_name: str, case_content: str, t_start: Optional[float] = None
) -> ValidationResult:
    import owlready2

    if t_start is None:
        t_start = time.time()

    try:
        merged = _build_merged_graph(case_content)
    except Exception as exc:
        return ValidationResult(
            ontology_name=ontology_name,
            consistent=False,
            runtime_seconds=time.time() - t_start,
            triples_merged=0,
            classes_loaded=0,
            properties_loaded=0,
            individuals_loaded=0,
            error=f"merge-failed: {exc}",
        )

    triples_merged = len(merged)

    # Use N-Triples: simpler format than RDF/XML, and much more robust for
    # IRIs containing em dashes, apostrophes, or other characters that break
    # rdflib's RDF/XML serializer or owlready2's XML parser.
    try:
        serialized = merged.serialize(format="nt")
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".nt", delete=False, encoding="utf-8"
        ) as f:
            f.write(serialized)
            tmp_path = f.name
    except Exception as exc:
        return ValidationResult(
            ontology_name=ontology_name,
            consistent=False,
            runtime_seconds=time.time() - t_start,
            triples_merged=triples_merged,
            classes_loaded=0,
            properties_loaded=0,
            individuals_loaded=0,
            error=f"nt-serialize-failed: {type(exc).__name__}",
            error_explanation=str(exc)[:500],
        )

    try:
        try:
            world = owlready2.World()
            onto = world.get_ontology(f"file://{tmp_path}").load(format="ntriples")
        except Exception as parse_exc:
            return ValidationResult(
                ontology_name=ontology_name,
                consistent=False,
                runtime_seconds=time.time() - t_start,
                triples_merged=triples_merged,
                classes_loaded=0,
                properties_loaded=0,
                individuals_loaded=0,
                error=f"owlready-parse-failed: {type(parse_exc).__name__}",
                error_explanation=str(parse_exc)[:500],
            )

        classes_before = len(list(onto.classes()))
        properties_before = len(list(onto.properties()))
        individuals_before = len(list(onto.individuals()))

        consistent = True
        err = None
        err_explanation = None
        inferred_types = 0
        inferred_subclasses = 0
        disjointness_violations = 0

        # Snapshot: map individual -> set of class IRIs before reasoning
        types_before = {
            str(ind): {str(c) for c in ind.is_a}
            for ind in onto.individuals()
        }
        # Snapshot: map class -> set of parent IRIs before reasoning
        sub_before = {
            str(cls): {str(p) for p in cls.is_a}
            for cls in onto.classes()
        }

        try:
            with onto:
                owlready2.sync_reasoner_pellet(
                    world, infer_property_values=False, debug=0
                )
        except owlready2.OwlReadyInconsistentOntologyError as e:
            consistent = False
            err = "OwlReadyInconsistentOntologyError"
            err_explanation = str(e)[:1000]

        if consistent:
            # Count inferred type assertions: individuals that gained is_a entries
            for ind in onto.individuals():
                after = {str(c) for c in ind.is_a}
                gained = after - types_before.get(str(ind), set())
                inferred_types += len(gained)
            for cls in onto.classes():
                after = {str(p) for p in cls.is_a}
                gained = after - sub_before.get(str(cls), set())
                inferred_subclasses += len(gained)

            # Check for individuals typed as owl:Nothing (soft disjointness violation)
            for ind in onto.individuals():
                if any("Nothing" in str(c) for c in ind.is_a):
                    disjointness_violations += 1

        return ValidationResult(
            ontology_name=ontology_name,
            consistent=consistent,
            runtime_seconds=time.time() - t_start,
            triples_merged=triples_merged,
            classes_loaded=classes_before,
            properties_loaded=properties_before,
            individuals_loaded=individuals_before,
            inferred_type_assertions=inferred_types,
            inferred_subclass_assertions=inferred_subclasses,
            disjointness_violations=disjointness_violations,
            error=err,
            error_explanation=err_explanation,
        )
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    import json
    name = sys.argv[1] if len(sys.argv) > 1 else "proethica-case-72"
    result = validate_case(name)
    print(json.dumps(asdict(result), indent=2))
