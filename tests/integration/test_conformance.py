"""Tests for the SHACL+OWL-RL conformance gate (Phase C).

Exercises the full mechanism end-to-end on tiny synthetic case content (merged with the
REAL core+intermediate from disk, then OWL-RL-expanded), so it is self-contained (no DB)
but still proves that the OWL-RL closure + the disjoint-core-category shape catch the
F2-class clash via BOTH a type chain AND a property-domain inference.

Needs pyshacl + owlrl (no Java/Pellet).
"""
import sys
from pathlib import Path

import pytest

ONTSERVE_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ONTSERVE_ROOT))
sys.path.insert(0, str(ONTSERVE_ROOT / "web"))
sys.path.insert(0, str(ONTSERVE_ROOT / "validation"))

pytest.importorskip("pyshacl")

from conformance import validate_conformance_content  # noqa: E402

CORE = "http://proethica.org/ontology/core#"
INT = "http://proethica.org/ontology/intermediate#"
CASE = "http://proethica.org/ontology/case/test#"

_HDR = f"""
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix core: <{CORE}> .
@prefix int:  <{INT}> .
@prefix case: <{CASE}> .
"""


def test_flags_cross_category_via_chain_and_property_domain():
    # Ind1 is typed to a class that chains to Principle, AND carries
    # derivedFromPrinciple (an OBJECT property, rdfs:domain core:Obligation --
    # promoted intermediate -> core in v2.8.0; the deprecated intermediate twin
    # was deleted 2026-07-04, 3e66802). OWL-RL infers both Principle and
    # Obligation -> the disjoint-core-category shape must flag it.
    # (The fixture formerly used the DATATYPE property obligatedparty; its domain
    # was removed by ee0fab8 under the leak-safe datatype-property convention, so
    # the property-domain channel now exists only for curated object properties.)
    content = _HDR + """
    case:FooObligation a owl:Class ; rdfs:subClassOf core:Principle .
    case:Ind1 a owl:NamedIndividual ; a case:FooObligation ;
        core:derivedFromPrinciple case:P1 .
    """
    r = validate_conformance_content("synthetic-cross-category", content)
    assert r.error is None, r.error
    assert r.conforms is False
    assert any(v.source_shape == "DisjointCoreCategoryShape"
               and "Ind1" in v.focus_node for v in r.violations), \
        [(v.source_shape, v.focus_node) for v in r.violations]


def test_clean_single_category_conforms():
    # Ind2 is an Obligation by chain; obligatedparty (datatype, domain-free since
    # ee0fab8) is carried verbatim and implies nothing -> agreement, no clash.
    content = _HDR + """
    case:BarObligation a owl:Class ; rdfs:subClassOf core:Obligation .
    case:Ind2 a owl:NamedIndividual ; a case:BarObligation ;
        int:obligatedparty "Engineer Y" .
    """
    r = validate_conformance_content("synthetic-clean", content)
    assert r.error is None, r.error
    assert r.conforms is True, [(v.source_shape, v.focus_node, v.message) for v in r.violations]


def test_datatype_property_does_not_retype_leak_safety():
    # Regression guard for ee0fab8 (2026-06-06): a datatype property landing on an
    # individual of ANY category must not re-type it. Before ee0fab8,
    # obligatedparty carried rdfs:domain core:Obligation, so this exact fixture
    # went OWL-inconsistent from one string property on a mis-resolved subject.
    # Under the domain-free datatype-property convention it must CONFORM.
    content = _HDR + """
    case:FooPrinciple a owl:Class ; rdfs:subClassOf core:Principle .
    case:Ind3 a owl:NamedIndividual ; a case:FooPrinciple ;
        int:obligatedparty "Engineer X" .
    """
    r = validate_conformance_content("synthetic-leak-safety", content)
    assert r.error is None, r.error
    assert r.conforms is True, [(v.source_shape, v.focus_node, v.message) for v in r.violations]


def test_no_datatype_property_carries_core_category_domain():
    # Locks the ee0fab8 invariant at the ontology layer: no owl:DatatypeProperty in
    # core or intermediate may declare rdfs:domain on one of the nine disjoint core
    # categories. A reintroduced domain would silently restore the leak (one
    # mis-resolved subject flips a whole case OWL-inconsistent).
    from rdflib import Graph, RDF, RDFS, OWL, URIRef
    g = Graph()
    g.parse(ONTSERVE_ROOT / "ontologies" / "proethica-core.ttl", format="turtle")
    g.parse(ONTSERVE_ROOT / "ontologies" / "proethica-intermediate.ttl", format="turtle")
    nine = {URIRef(CORE + c) for c in (
        "Role", "Principle", "Obligation", "State", "Resource",
        "Action", "Event", "Capability", "Constraint")}
    offenders = [
        str(p)
        for p in g.subjects(RDF.type, OWL.DatatypeProperty)
        for d in g.objects(p, RDFS.domain)
        if d in nine
    ]
    assert offenders == [], offenders


# --- engineering-shapes.ttl: RoleArchetypeShape -----------------------------

def test_role_archetype_shape_flags_unmapped_tail():
    """A role typed straight to core:Role (no occupational archetype) is flagged
    as a WARNING by the engineering RoleArchetypeShape; it does not fail the gate."""
    content = _HDR + """
    case:FreshRole a owl:Class ; rdfs:subClassOf core:Role .
    case:UnmappedTailRole a owl:NamedIndividual, case:FreshRole ;
        int:conceptCategory "Role" .
    """
    r = validate_conformance_content("synthetic-role-tail", content, domain="engineering")
    assert r.error is None, r.error
    warns = [v for v in r.violations if v.source_shape == "RoleArchetypeShape"]
    assert any("UnmappedTailRole" in v.focus_node for v in warns), \
        [(v.source_shape, v.severity, v.focus_node) for v in r.violations]
    assert all(v.severity == "Warning" for v in warns), warns
    # A Warning must not flip conformance to False.
    assert r.conforms is True, [(v.source_shape, v.severity, v.focus_node) for v in r.violations]


def test_role_archetype_shape_passes_archetyped_role():
    """A role facet typed through an occupational archetype (EngineerRole) and an
    Agent (core:Agent, not core:Role) are both left unflagged."""
    content = _HDR + """
    case:EngineerADesignEngineer a owl:NamedIndividual, int:EngineerRole ;
        int:conceptCategory "Role" .
    case:Agent_EngineerA a owl:NamedIndividual, core:Agent ;
        core:hasRole case:EngineerADesignEngineer .
    """
    r = validate_conformance_content("synthetic-role-archetyped", content, domain="engineering")
    assert r.error is None, r.error
    bad = [v for v in r.violations
           if v.source_shape == "RoleArchetypeShape"
           and ("EngineerADesignEngineer" in v.focus_node or "Agent_EngineerA" in v.focus_node)]
    assert not bad, [(v.severity, v.focus_node) for v in bad]


def _role_warnings(patterns: str):
    result = validate_conformance_content("role-classification", _HDR + patterns)
    assert result.error is None, result.error
    assert result.conforms, result.violations
    warnings = [v for v in result.violations if v.source_shape == "RoleArchetypeShape"]
    assert all(v.severity == "Warning" for v in warnings)
    # A participant can hold several roles. Keep every finding for that person.
    by_node = {}
    for warning in warnings:
        node = warning.focus_node.removeprefix(CASE)
        by_node.setdefault(node, []).append(warning.message)
    return {node: "\n".join(sorted(messages)) for node, messages in by_node.items()}


def test_function_participation_and_joint_responsibility_need_no_occupation():
    """Case 118. The agency procures services and two bidders share a duty."""
    assert _role_warnings("""
    int:ProcurementAuthorityRole a owl:Class ; rdfs:subClassOf int:ParticipantRole .
    int:CompetitorRole a owl:Class ; rdfs:subClassOf core:Role .
    case:Bidder a owl:Class ; rdfs:subClassOf int:CompetitorRole .
    case:Procurement a int:ProcurementAuthorityRole ;
        core:isRoleOf case:Agency ; int:textReferences "The agency solicited proposals." .
    case:Bidding a case:Bidder ; int:textReferences "Firm B submitted a proposal." .
    case:Protest a int:PublicResponsibilityRole ;
        int:textReferences "The two firms protested on public safety grounds."@en .
    case:FirmB core:hasRole case:Bidding, case:Protest .
    case:FirmC core:hasRole case:Protest .
    """) == {}


def test_function_and_relationship_require_a_bearer_and_case_evidence():
    warnings = _role_warnings("""
    int:GovernmentalDecisionMakerRole a owl:Class ; rdfs:subClassOf core:Role .
    case:Commission a int:GovernmentalDecisionMakerRole ;
        int:textReferences "The commission voted." .
    case:Peer a int:ProfessionalPeerRole ; int:textReferences "   " .
    case:Reviewer a int:RegulatoryAuthorityRole ; int:caseInvolvement "Reviewed a report." .
    case:Person core:hasRole case:Peer, case:Reviewer .
    """)
    assert set(warnings) == {"Commission", "Peer", "Reviewer"}
    assert "agent" in warnings["Commission"]
    for role in ("Peer", "Reviewer"):
        assert "case passage" in warnings[role]
    assert all("occupational parent" not in msg for msg in warnings.values())


def test_unresolved_class_declarations_do_not_erase_a_role_type():
    """A function still needs a bearer and a source when local axioms are absent."""
    warnings = _role_warnings("""
    case:Office a core:Role, int:GovernmentOfficialRole ;
        int:textReferences "The director acted for the city." .
    case:Inspection a core:Role, int:InspectorRole, int:EmployerRelationshipRole ;
        int:textReferences "The city employed an inspector." .
    case:Director core:hasRole case:Office .

    """)
    assert set(warnings) == {"Inspection"}
    assert "InspectorRole" in warnings["Inspection"]
    assert "EmployerRelationshipRole" in warnings["Inspection"]
    assert "Link the role" in warnings["Inspection"]


def test_generic_roles_and_unsupported_occupations_still_warn():
    """A second type or a plausible label cannot supply a missing parent."""
    warnings = _role_warnings("""
    case:UnmappedWitness a owl:Class ; rdfs:subClassOf core:Role .
    case:Witness a case:UnmappedWitness ; int:textReferences "An expert testified." .
    case:Technician a owl:Class ; rdfs:subClassOf core:Role .
    case:UnmappedSpecialty a owl:Class ; rdfs:subClassOf int:ProviderClientRole ;
        int:specializationAxis int:FunctionSpecialization .
    case:Occupation a case:Technician, int:EmployerRelationshipRole ;
        int:textReferences "The firm employed a technician." .
    case:Specialty a case:UnmappedSpecialty ; int:textReferences "The firm designed it." .
    case:Bare a core:Role ; rdfs:label "Procurement Authority Role" .
    case:Participant a int:ParticipantRole ; int:textReferences "A attended." .
    case:Relationship a int:RelationalRole ; int:textReferences "A attended." .
    case:Professional a int:ProfessionalRole .
    case:Person core:hasRole case:Witness, case:Occupation, case:Specialty, case:Bare,
        case:Participant, case:Relationship, case:Professional .
    """)
    assert set(warnings) == {
        "Witness", "Occupation", "Specialty", "Bare", "Participant", "Relationship", "Professional",
    }
    assert "Technician" in warnings["Occupation"]
    assert "occupational parent" in warnings["Specialty"]


# --- Obligation links of a resolution without defeat (proethica-cases v3.9.0) ---------------

def _resolution_violations(patterns: str) -> set:
    content = _HDR + """
    @prefix cases: <http://proethica.org/ontology/cases#> .
    case:AgentA a owl:NamedIndividual, core:Agent .
    case:AgentB a owl:NamedIndividual, core:Agent .
    case:O1 a owl:NamedIndividual, core:Obligation ; core:obligatedParty case:AgentA .
    case:O2 a owl:NamedIndividual, core:Obligation ; core:obligatedParty case:AgentA .
    case:O3 a owl:NamedIndividual, core:Obligation ; core:obligatedParty case:AgentB .
    """ + patterns
    r = validate_conformance_content("synthetic-resolution-links", content)
    assert r.error is None, r.error
    return {(v.source_shape, v.focus_node.rsplit("#", 1)[-1]) for v in r.violations
            if v.source_shape.startswith("Resolution")}


def test_resolution_links_of_one_agent_conform():
    """A specification limiting one of two obligations of one agent and a resolution
    without kind or links raise nothing."""
    assert _resolution_violations("""
    case:RP1 a owl:NamedIndividual, cases:ResolutionPattern ; int:resolutionKind "specification" ;
        cases:concernsObligation case:O1, case:O2 ; cases:limitsScopeOf case:O1 .
    case:RP2 a owl:NamedIndividual, cases:ResolutionPattern .
    """) == set()


@pytest.mark.parametrize("pattern, shape", [
    # The two obligations bind different agents.
    ('int:resolutionKind "specification" ; cases:concernsObligation case:O1, case:O3 ; '
     "cases:limitsScopeOf case:O3", "ResolutionSameAgentShape"),
    # A kind with one obligation (limitsScopeOf entails concernsObligation).
    ('int:resolutionKind "specification" ; cases:limitsScopeOf case:O1',
     "ResolutionTwoObligationsShape"),
    # Obligations without a kind.
    ("cases:concernsObligation case:O1, case:O2", "ResolutionTwoObligationsShape"),
    # A specification that limits neither obligation.
    ('int:resolutionKind "specification" ; cases:concernsObligation case:O1, case:O2',
     "ResolutionScopeLimitShape"),
    # A specification that limits both.
    ('int:resolutionKind "specification" ; cases:concernsObligation case:O1, case:O2 ; '
     "cases:limitsScopeOf case:O1, case:O2", "ResolutionScopeLimitShape"),
])
def test_resolution_link_rules(pattern, shape):
    found = _resolution_violations(
        f"case:RP a owl:NamedIndividual, cases:ResolutionPattern ; {pattern} .")
    assert found == {(shape, "RP")}, found


# --- Relations between a Constraint and an Obligation (proethica-core v2.11.0) -------------

def _constraint_link_violations(links: str) -> set:
    content = _HDR + """
    case:AgentA a owl:NamedIndividual, core:Agent .
    case:AgentB a owl:NamedIndividual, core:Agent .
    case:O1 a owl:NamedIndividual, core:Obligation ; core:obligatedParty case:AgentA .
    case:O2 a owl:NamedIndividual, core:Obligation ; core:obligatedParty case:AgentB .
    case:O3 a owl:NamedIndividual, core:Obligation .
    case:C1 a owl:NamedIndividual, core:Constraint ; core:constrainedEntity case:AgentA .
    case:C2 a owl:NamedIndividual, core:Constraint ; core:constrainedEntity case:AgentA, case:AgentB .
    """ + links
    r = validate_conformance_content("synthetic-constraint-links", content)
    assert r.error is None, r.error
    return {(v.source_shape, v.focus_node.rsplit("#", 1)[-1]) for v in r.violations}


def test_constraint_links_of_one_agent_conform():
    """Both relations conform when the two ends share an agent, also when the constraint
    binds a second agent or the obligation names none."""
    assert _constraint_link_violations("""
    case:C1 core:prohibitionFormOf case:O1 ; core:boundsObligation case:O3 .
    case:C2 core:boundsObligation case:O1 ; core:prohibitionFormOf case:O2 .
    """) == set()


@pytest.mark.parametrize("prop", ["prohibitionFormOf", "boundsObligation"])
def test_constraint_link_to_another_agent_is_reported(prop):
    found = _constraint_link_violations(f"case:C1 core:{prop} case:O2 .")
    assert found == {("ConstraintObligationSameAgentShape", "C1")}, found


def test_constraint_link_from_an_obligation_is_reported():
    """The domain of both relations is Constraint, so the closure types the subject as a
    Constraint and the disjointness of the core categories reports the obligation."""
    found = _constraint_link_violations("case:O1 core:boundsObligation case:O3 .")
    assert ("DisjointCoreCategoryShape", "O1") in found, found


# --- A statement field belongs to its component ---------------------------------------------

def _statement_violations(body: str) -> set:
    r = validate_conformance_content("synthetic-statement-fields", _HDR + body)
    assert r.error is None, r.error
    return {(v.source_shape, v.focus_node.rsplit("#", 1)[-1]) for v in r.violations}


def test_statement_fields_on_their_component_conform():
    assert _statement_violations("""
    int:DutyX a owl:Class ; rdfs:subClassOf core:Obligation .
    case:O1 a owl:NamedIndividual, int:DutyX ; int:obligationStatement "The engineer must report." .
    case:C1 a owl:NamedIndividual, core:Constraint ; int:constraintStatement "No report without review." .
    """) == set()


@pytest.mark.parametrize("body, node", [
    # A duty statement on an individual typed as a constraint.
    ('case:X a owl:NamedIndividual, core:Constraint ; int:obligationStatement "The engineer must report." .', "X"),
    # A prohibition statement on an individual typed as an obligation through its class.
    ("int:DutyX a owl:Class ; rdfs:subClassOf core:Obligation . "
     'case:Y a owl:NamedIndividual, int:DutyX ; int:constraintStatement "No report without review." .', "Y"),
])
def test_statement_field_of_another_component_is_reported(body, node):
    assert _statement_violations(body) == {("StatementMatchesComponentShape", node)}


def test_inspection_and_testimony_are_functions_with_evidence(monkeypatch):
    import pellet_validate

    monkeypatch.setattr(pellet_validate, "EXTENDED_TTL",
                        ONTSERVE_ROOT / "tests/fixtures/reviewed_roles.ttl")
    warnings = _role_warnings("""
    case:Bridge a core:Role, int:InspectorRole ;
        int:textReferences "The retired inspector examined the bridge." .
    case:Testimony a int:ExpertWitnessRole ;
        int:textReferences "A considered giving expert testimony." .
    case:Home a int:InspectorEngineerRole .
    case:Missing a int:ExpertWitnessRole .
    case:Inspector core:hasRole case:Bridge .
    case:Engineer core:hasRole case:Home, case:Testimony, case:Missing .
    """)
    assert set(warnings) == {"Missing"}
    assert "Cite the case passage" in warnings["Missing"]


def test_participant_work_requires_a_bearer_and_evidence(monkeypatch):
    """Case 120 establishes directed work without naming a job title."""
    import pellet_validate

    monkeypatch.setattr(pellet_validate, "EXTENDED_TTL",
                        ONTSERVE_ROOT / "tests/fixtures/reviewed_roles.ttl")
    warnings = _role_warnings("""
    case:DrawingPreparation a owl:Class ; rdfs:subClassOf int:TechnicianRole .
    case:Drawing a case:DrawingPreparation ;
        int:textReferences "Others used CADD under B's direction." .
    case:Sampling a int:TechnicianRole, int:EmployerRelationshipRole ;
        int:textReferences "The firm's technician took samples." .
    case:Advice a int:LegalCounselRole ;
        int:textReferences "The attorneys advised T before the deposition." .
    case:Office a int:AdministrativeStaffRole ;
        int:textReferences "The assistant had the envelope." .
    case:Assessment a int:TechnicalSpecialistRole ;
        int:textReferences "The biologist identified a threat to a species." .
    case:Operators core:hasRole case:Drawing .
    case:A core:hasRole case:Sampling .
    case:Counsel core:hasRole case:Advice .
    case:Assistant core:hasRole case:Office .
    case:Biologist core:hasRole case:Assessment .
    case:Uncited a int:TechnicianRole ; int:textReferences "   " .
    case:Person core:hasRole case:Uncited .
    case:NoParty a int:LegalCounselRole ; int:textReferences "Counsel spoke." .
    case:Unknown a owl:Class ; rdfs:subClassOf int:ParticipantRole .
    case:Unclassified a case:Unknown ; int:textReferences "A took part." .
    case:A core:hasRole case:Unclassified .
    """)
    assert set(warnings) == {"Uncited", "NoParty", "Unclassified"}
    assert "Cite the case passage" in warnings["Uncited"]
    assert "Link the role" in warnings["NoParty"]
    assert "occupational parent" in warnings["Unclassified"]


def test_work_name_without_participant_ancestry_still_warns(monkeypatch, tmp_path):
    import pellet_validate

    monkeypatch.setattr(pellet_validate, "EXTENDED_TTL", tmp_path / "absent.ttl")
    warnings = _role_warnings("""
    int:TechnicianRole a owl:Class ; rdfs:subClassOf core:Role .
    case:Assignment a int:TechnicianRole ; int:textReferences "A took samples." .
    case:Person core:hasRole case:Assignment .
    """)
    assert set(warnings) == {"Assignment"}
    assert "occupational parent" in warnings["Assignment"]
