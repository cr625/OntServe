"""Generated questions must not cross from the case store to the public graph."""
from rdflib import Graph, Namespace, RDF

from services.case_visibility import CASE, reader_content

NS = Namespace('http://proethica.org/ontology/case/7#')
TTL = f"""
@prefix : <{NS}> .
@prefix c: <{CASE}> .
@prefix e: <http://proethica.org/ontology/intermediate#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
:Question_101 a c:EthicalQuestion ; e:questionType "board_explicit" .
:Question_1 a c:EthicalQuestion ; e:questionType "implicit" .
:Conclusion_1 a c:EthicalConclusion ; c:answersQuestion :Question_101, :Question_1 .
:Conclusion_201 a c:EthicalConclusion ; e:conclusionNumber 201 .
:DP1 c:addressesQuestion :Question_1, :Question_101 .
:QuestionEmergence_2 a c:QuestionEmergence ; c:explainsQuestion :Question_1 .
:ResolutionPattern_8 a c:ResolutionPattern ; c:describesResolutionOf :Conclusion_1 .
:Edge a prov:Derivation ; prov:wasDerivedFrom :DP1, :Question_1 ; prov:value "case-7#Question_1" .
"""


def test_case_download_follows_origin_and_analysis_targets():
    content = reader_content('proethica-case-7', TTL)
    graph = Graph().parse(data=content, format='turtle')
    assert set(graph.subjects(RDF.type, CASE.EthicalQuestion)) == {NS.Question_101}
    assert set(graph.subjects(RDF.type, CASE.EthicalConclusion)) == {NS.Conclusion_1}
    assert (NS.ResolutionPattern_8, CASE.describesResolutionOf, NS.Conclusion_1) in graph
    assert set(graph.objects(NS.DP1, CASE.addressesQuestion)) == {NS.Question_101}
    assert set(graph.objects(NS.Conclusion_1, CASE.answersQuestion)) == {NS.Question_101}
    assert not list(graph.triples((NS.QuestionEmergence_2, None, None)))
    assert not list(graph.triples((NS.Edge, None, None)))
    assert 'case-7#Question_1"' not in content
    assert reader_content('physical-case-library', TTL) == TTL
