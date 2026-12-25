"""Class-specific views of ProEthica individuals, within their case ontology.

The committed graph supplies the classes, Board answers and resolution text.
The review export records which sentence refers to which individual. An
unordered prov:wasDerivedFrom set cannot establish that correspondence.
"""
from hashlib import sha256
import json
import logging
from pathlib import Path
import re
from urllib.parse import urlsplit

from rdflib import Literal, RDF, RDFS, URIRef, Namespace
from rdflib.namespace import OWL, PROV, SKOS

from web.case_citations import CASES, CORE, PROETH

log = logging.getLogger(__name__)
DIRECTORY = Path(__file__).resolve().parents[1] / "data" / "proethica-case-evidence"

# Template paths are application code. A class IRI can only select a registered view.
_ANALYSIS = "partials/case_analysis.html"
_EVIDENCE = "partials/case_evidence.html"
INDIVIDUAL_TEMPLATES = {
    CASES.EthicalConclusion: _ANALYSIS,
    CASES.ResolutionPattern: _ANALYSIS,
    **{CORE[k]: _EVIDENCE for k in (
        "Action", "Event", "State", "Role", "Principle", "Obligation",
        "Resource", "Capability", "Constraint")},
}


def _index(case_id):
    try:
        doc = json.loads((DIRECTORY / f"{case_id}.json").read_text())
        if isinstance(doc, dict) and doc.get("case") == int(case_id):
            return doc
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        log.warning("Cannot read the display references of case %s", case_id, exc_info=True)
    return {}


def _references(graph, ns, row, basis, fragment):
    """Suppress stale or unresolvable links without hiding the Board's text."""
    if not isinstance(row, dict) or row.get("resolution") != fragment or row.get("basis") != basis:
        return [], []

    def valid(item):
        if not isinstance(item, dict) or not re.fullmatch(r"[\w.-]+", str(item.get("fragment", ""))):
            return False
        ref = ns[item["fragment"]]
        return ((ref, RDF.type, OWL.NamedIndividual) in graph
                and (ref, RDFS.label, Literal(item.get("label", ""))) in graph)

    principles = [p for p in row.get("principles", []) if valid(p)
                  and (ns[p["fragment"]], RDF.type, CORE.Principle) in graph]
    facts = [dict(f, text=text) for text, f in row.get("facts", {}).items()
             if valid(f) and f.get("quote") and re.fullmatch(r"fact-[a-f0-9]{16}", f.get("anchor", ""))]
    return principles, facts


def board_analyses(graph, case_id):
    """Index one case's explicit Board conclusions by their full IRI."""
    if not case_id or graph is None:
        return {}
    ns = Namespace(f"http://proethica.org/ontology/case/{case_id}#")
    doc = _index(case_id)
    source = doc.get("source", "")
    if (not source.startswith("https://") or urlsplit(source).hostname not in ("nspe.org", "www.nspe.org")
            or (None, PROV.wasDerivedFrom, URIRef(source)) not in graph):
        source = None
    views = {}
    for answer in graph.subjects(RDF.type, CASES.EthicalConclusion):
        if not str(answer).startswith(ns) or str(graph.value(answer, PROETH.conclusionType)) != "board_explicit":
            continue
        text = str(graph.value(answer, PROETH.conclusionText) or "")
        records = [r for r in graph.subjects(CASES.describesResolutionOf, answer)
                   if str(r).startswith(ns) and (r, RDF.type, CASES.ResolutionPattern) in graph]
        if not text or len(records) != 1:
            continue
        resolution = records[0]
        narrative = str(graph.value(resolution, RDFS.comment) or "")
        key = str(answer).split("#")[-1]
        fragment = str(resolution).split("#")[-1]
        basis = sha256((text + "\n" + narrative).encode()).hexdigest()
        row = doc.get("answers", {}).get(key)
        principles, facts = _references(graph, ns, row, basis, fragment)
        views[str(answer)] = dict(
            answer=key, text=text, number=str(graph.value(answer, PROETH.conclusionNumber) or ""),
            resolution=fragment, narrative=narrative, facts=facts, principles=principles,
            source=source, case_number=doc.get("number"))
    return views


def case_target_labels(graph, case_id, uri, relationships):
    """Use the current case labels for roles, decisions and Code applications.

    A role's identifier can outlive an earlier interpretation of the
    party's involvement. Other vocabularies retain their own display rules.
    """
    namespace = f"http://proethica.org/ontology/case/{case_id}#"
    if graph is None or not str(uri).startswith(namespace):
        return {}
    decision = (URIRef(uri), RDF.type, CASES.DecisionPoint) in graph
    provision = (URIRef(uri), RDF.type, CASES.CodeProvisionReference) in graph
    labels = {}
    for predicate, targets in relationships:
        application = provision and predicate == 'appliesTo'
        decision_ref = decision and predicate in ('involvesObligation', 'involvesConstraint', 'subject')
        for target in targets:
            if not target.startswith(namespace):
                continue
            node = URIRef(target)
            if application or decision_ref or (node, RDF.type, CORE.Role) in graph:
                # A reviewed action can retain its extraction label for lookup.
                predicates = (SKOS.prefLabel, RDFS.label) if application else (RDFS.label,)
                for field in predicates:
                    label = graph.value(node, field)
                    if isinstance(label, Literal) and str(label).strip():
                        labels[target] = str(label)
                        break
    return labels


def individual_view(graph, case_id, uri):
    """Return extra context for an individual, or let the standard page stand."""
    subject = URIRef(uri)
    ns = f"http://proethica.org/ontology/case/{case_id}#"
    if not str(subject).startswith(ns) or graph is None or (subject, RDF.type, OWL.NamedIndividual) not in graph:
        return None
    types = set(graph.objects(subject, RDF.type))
    template = next((path for cls, path in INDIVIDUAL_TEMPLATES.items() if cls in types), None)
    if not template:
        return None
    fragment = str(subject)[len(ns):]
    uses = []
    for analysis in board_analyses(graph, case_id).values():
        if template == _ANALYSIS and fragment in (analysis["answer"], analysis["resolution"]):
            return dict(template=template, analysis=analysis)
        if template == _EVIDENCE:
            facts = [f for f in analysis["facts"] if f["fragment"] == fragment]
            principle = any(p["fragment"] == fragment for p in analysis["principles"])
            if facts or principle:
                uses.append(dict(analysis=analysis, facts=facts, principle=principle))
    if uses:
        return dict(template=template, uses=sorted(uses, key=lambda x: x["analysis"]["number"]))
    return None
