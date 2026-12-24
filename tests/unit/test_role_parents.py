"""Check the role paths used by both Pellet and SHACL, without automatic repair."""

from pathlib import Path

import pytest
from rdflib import Graph, Namespace, RDF, RDFS, SKOS

from validation import pellet_validate as validation

P = Namespace("http://proethica.org/ontology/intermediate#")
C = Namespace("http://proethica.org/ontology/core#")
REVIEWED = Path(__file__).parents[1] / "fixtures" / "reviewed_roles.ttl"


def test_only_follow_roles_used_by_this_case(tmp_path, monkeypatch):
    path = tmp_path / "extended.ttl"
    extended = Graph().parse(REVIEWED)
    extended.add((P.SiteInspector, RDFS.subClassOf, P.InspectorEngineerRole))
    extended.add((P.Other, RDF.type, P.SiteInspector))
    extended.add((P.SiteInspector, RDFS.subClassOf, C.Action))
    extended.serialize(path, format="turtle")
    monkeypatch.setattr(validation, "EXTENDED_TTL", path)
    monkeypatch.setattr(validation, "_add_missing_subclass_declarations", lambda g: 0)
    case = Graph()
    case.add((P.Local, RDFS.subClassOf, P.SiteInspector))
    case.add((P.person, RDF.type, P.InspectorRole))
    graph = validation._build_merged_graph(case.serialize(format="turtle"))

    def get_parents(term):
        return set(graph.transitive_objects(term, RDFS.subClassOf))

    assert {C.Role, P.EngineerRole, P.ProfessionalRole} <= get_parents(P.Local)
    assert C.Role in get_parents(P.InspectorRole)
    assert P.EngineerRole not in get_parents(P.InspectorRole)
    for role in [P.Local, P.InspectorRole]:
        assert not get_parents(role) & {P.ProviderClientRole, P.RegulatoryAuthorityRole, C.Action}
    assert not list(graph.predicate_objects(P.Other))
    assert not list(graph.objects(P.InspectorRole, SKOS.definition))
    assert not list(graph.objects(P.PublicBodyRole, RDFS.subClassOf))


def test_optional_file_and_new_version(tmp_path, monkeypatch):
    path = tmp_path / "extended.ttl"
    monkeypatch.setattr(validation, "EXTENDED_TTL", path)
    case = Graph()
    case.add((P.individual, RDF.type, P.LocalRole))

    def parents():
        graph = Graph()
        validation._include_role_parents(graph, case)
        return set(graph.objects(P.LocalRole, RDFS.subClassOf))

    assert not parents()
    for parent in [P.EngineerRole, C.Role]:
        Graph().add((P.LocalRole, RDFS.subClassOf, parent)).serialize(path, format="turtle")
        assert parents() == {parent}


def test_current_roles_agree_with_source_review():
    if not validation.EXTENDED_TTL.exists():
        pytest.skip("The local discovered ontology is optional")
    current = Graph().parse(validation.EXTENDED_TTL)
    expected = Graph().parse(REVIEWED)
    for role in expected.subjects(RDFS.subClassOf, None):
        for prop in (RDFS.subClassOf, SKOS.definition, SKOS.scopeNote):
            assert set(current.objects(role, prop)) == set(expected.objects(role, prop)), role
