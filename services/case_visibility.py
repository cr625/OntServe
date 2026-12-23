"""Serve the Board record when readers open historical ProEthica versions."""
import re

from rdflib import Graph, Namespace, RDF
from rdflib.namespace import PROV

from services.ontology_categories import case_id_from_name

CASE = Namespace('http://proethica.org/ontology/cases#')
ETHICS = Namespace('http://proethica.org/ontology/intermediate#')
_RECORD = re.compile(r'#(Question|Conclusion)_(\d+)$')


def _board_record(graph, subject, kind):
    origin = str(graph.value(subject, ETHICS[kind + 'Type']) or '').strip().lower()
    if origin not in ('', 'unknown', 'board'):
        return origin == 'board_explicit'
    number = graph.value(subject, ETHICS[kind + 'Number'])
    if number is None:
        match = _RECORD.search(str(subject))
        number = match.group(2) if match and match.group(1).lower() == kind else None
    return str(number).isdigit() and int(number) < 100


def project_case(graph):
    """Remove retired Q&A from a freshly parsed historical graph."""
    hidden = set()
    for cls, kind in ((CASE.EthicalQuestion, 'question'), (CASE.EthicalConclusion, 'conclusion')):
        hidden.update(s for s in graph.subjects(RDF.type, cls) if not _board_record(graph, s, kind))

    # Analysis numbers are independent of question and conclusion numbers.
    for cls, predicate in ((CASE.QuestionEmergence, CASE.explainsQuestion),
                           (CASE.ResolutionPattern, CASE.describesResolutionOf)):
        for node in graph.subjects(RDF.type, cls):
            if not any(target not in hidden and _RECORD.search(str(target))
                       for target in graph.objects(node, predicate)):
                hidden.add(node)
    # Edge provenance carries a copy of its target in prov:value.
    hidden.update({s for s in graph.subjects(RDF.type, PROV.Derivation)
                   if any(o in hidden for o in graph.objects(s, PROV.wasDerivedFrom))})
    for node in hidden:
        graph.remove((node, None, None))
        graph.remove((None, None, node))
    return graph


def reader_content(name, content):
    if not content or not case_id_from_name(name):
        return content
    return project_case(Graph().parse(data=content, format='turtle')).serialize(format='turtle')
