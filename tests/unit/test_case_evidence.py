"""Case templates use the asserted class and the reviewed subject of each fact."""
from hashlib import sha256

import pytest
from rdflib import Graph, Literal, Namespace, RDF, RDFS
from rdflib.namespace import OWL, SKOS

from web import case_evidence as evidence

NS = Namespace("http://proethica.org/ontology/case/19#")


def test_provision_links_preserve_qualifications_in_the_current_case():
    graph = Graph()
    graph.add((NS.P, RDF.type, evidence.CASES.CodeProvisionReference))
    graph.add((NS.Rules_In_Force, RDFS.label, Literal("Board’s assumption about procurement rules")))
    graph.add((NS.Discovery, RDFS.label, Literal("Discovery of alteration")))
    graph.add((NS.Discovery, SKOS.prefLabel, Literal("Owners report conflicting findings")))
    other = Namespace("http://proethica.org/ontology/case/91#")
    graph.add((other.Discovery, SKOS.prefLabel, Literal("Different findings")))
    targets = [str(node) for node in (NS.Rules_In_Force, NS.Discovery, other.Discovery, NS.Missing)]
    refs = [('appliesTo', targets)]
    assert evidence.case_target_labels(graph, 19, str(NS.P), refs) == {
        str(NS.Rules_In_Force): "Board’s assumption about procurement rules",
        str(NS.Discovery): "Owners report conflicting findings",
    }
    assert not evidence.case_target_labels(graph, 19, str(NS.Other), refs)
    assert not evidence.case_target_labels(graph, 19, str(NS.P), [('referencesProvision', targets)])


def test_decision_target_label_comes_from_its_own_case():
    graph = Graph()
    graph.add((NS.DP1, RDF.type, evidence.CASES.DecisionPoint))
    graph.add((NS.Firm_AER, RDFS.label, Literal("Firm AE&R")))
    other = "http://proethica.org/ontology/case/91#Firm_AER"
    graph.add((evidence.URIRef(other), RDFS.label, Literal("Firm AE&R in another case")))
    refs = [('involvesConstraint', [str(NS.Firm_AER), other, str(NS.Missing)])]
    assert evidence.case_target_labels(graph, 19, str(NS.DP1), refs) == {
        str(NS.Firm_AER): "Firm AE&R"}
    assert not evidence.case_target_labels(graph, 19, str(NS.Other), refs)
    assert not evidence.case_target_labels(graph, 19, str(NS.DP1), [('citesProvision', [str(NS.Firm_AER)])])


def test_role_links_use_the_current_label_even_when_the_identifier_is_older():
    graph = Graph()
    role = NS.Plaintiff_Injured_Party
    other = Namespace("http://proethica.org/ontology/case/91#")
    label = "Plaintiff in the Personal Injury Case"
    for node in (role, other.Plaintiff, NS.Unlabelled):
        graph.add((node, RDF.type, evidence.CORE.Role))
    graph.add((role, RDFS.label, Literal(label)))
    graph.add((other.Plaintiff, RDFS.label, Literal("Another plaintiff")))
    graph.add((NS.Unlabelled, RDFS.label, Literal(" ")))
    graph.add((NS.NotARole, RDFS.label, Literal("Not a role")))
    targets = [str(node) for node in (role, other.Plaintiff, NS.Unlabelled, NS.NotARole)]
    for predicate in ("hasClient", "hasRole"):
        refs = [(predicate, targets)]
        assert evidence.case_target_labels(graph, 19, str(NS.B), refs) == {str(role): label}
        assert not evidence.case_target_labels(graph, 19, str(other.B), refs)
        assert not evidence.case_target_labels(None, 19, str(NS.B), refs)


@pytest.fixture
def case(monkeypatch):
    graph = Graph()
    for node, cls in [(NS.C, evidence.CASES.EthicalConclusion),
                      (NS.R, evidence.CASES.ResolutionPattern),
                      (NS.Testimony, evidence.CORE.Action), (NS.P, evidence.CORE.Principle)]:
        graph.add((node, RDF.type, OWL.NamedIndividual))
        graph.add((node, RDF.type, cls))
    graph.add((NS.R, evidence.CASES.describesResolutionOf, NS.C))
    graph.add((NS.C, evidence.PROETH.conclusionType, Literal("board_explicit")))
    graph.add((NS.C, evidence.PROETH.conclusionText, Literal("Finding")))
    graph.add((NS.R, RDFS.comment, Literal("Analysis")))
    graph.add((NS.P, RDFS.label, Literal("Care")))
    graph.add((NS.Testimony, RDFS.label, Literal("Testimony")))
    facts = {text: dict(fragment="Testimony", label="Testimony", quote="Source text", anchor="fact-"+i*16)
             for i, text in [("1", "A testified."), ("2", "A agreed.")]}
    row = dict(resolution="R", principles=[dict(fragment="P", label="Care")], facts=facts,
               basis=sha256(b"Finding\nAnalysis").hexdigest())
    monkeypatch.setattr(evidence, "_index", lambda cid: {"answers": {"C": row}})
    return graph


def test_displays_matching_class_and_both_passages(case):
    for node in [NS.C, NS.R]:
        result = evidence.individual_view(case, 19, node)
        assert result["template"] == "partials/case_analysis.html"
        assert result["analysis"]["text"] == "Finding"
    result = evidence.individual_view(case, 19, NS.Testimony)
    assert result["template"] == "partials/case_evidence.html"
    facts = result["uses"][0]["facts"]
    assert [f["text"] for f in facts] == ["A testified.", "A agreed."]
    assert len({f["anchor"] for f in facts}) == 2
    assert evidence.individual_view(case, 19, NS.P)["uses"][0]["principle"]


def test_missing_or_stale_evidence_preserves_the_standard_page(case):
    assert evidence.individual_view(case, 20, NS.Testimony) is None
    case.remove((NS.Testimony, RDF.type, evidence.CORE.Action))
    assert evidence.individual_view(case, 19, NS.Testimony) is None
    case.set((NS.R, RDFS.comment, Literal("A new analysis")))
    assert evidence.individual_view(case, 19, NS.P) is None
    assert evidence.individual_view(case, 19, NS.C)["analysis"]["facts"] == []


def test_generated_answer_or_ambiguous_resolution_never_selects_a_board_template(case):
    case.add((NS.R2, RDF.type, evidence.CASES.ResolutionPattern))
    case.add((NS.R2, evidence.CASES.describesResolutionOf, NS.C))
    assert not evidence.board_analyses(case, 19)
    case.remove((NS.R2, None, None))
    case.set((NS.C, evidence.PROETH.conclusionType, Literal("analytical_extension")))
    assert not evidence.board_analyses(case, 19)
