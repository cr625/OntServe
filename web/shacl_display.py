"""Read SHACL shapes from stored RDF for the ontology browser.

This is a view of the authored graph, not a validator. No imports are fetched
and no graph is serialized back into the stored source. The observed ranges of
a shape are read with the relations of the Physical Systems collection
(usesRange, minimumInclusive, maximumInclusive, positionScale, commandProfile).
"""
from functools import lru_cache
from hashlib import sha256

from rdflib import BNode, Graph, Literal, Namespace, RDF, RDFS, URIRef

from rdflib.namespace import DCTERMS, PROV

from web.case_base_display import PHYS

SH = Namespace('http://www.w3.org/ns/shacl#')


@lru_cache(maxsize=16)
def shacl_view(content, base_uri):
    empty = {'nodes': [], 'standalone': [], 'property_count': 0,
             'entity_kinds': {}, 'observed_ranges': [], 'has_shapes': False, 'sha256': ''}
    if not content or str(SH) not in content:
        return empty
    graph = Graph().parse(data=content, format='turtle')
    nodes = set(graph.subjects(RDF.type, SH.NodeShape)) | set(graph.subjects(SH.property, None))
    properties = set(graph.subjects(RDF.type, SH.PropertyShape)) | set(graph.objects(None, SH.property))
    if not nodes and not properties:
        return empty
    local_prefix = (base_uri or '').rstrip('#') + '#'

    def term(value, seen=frozenset()):
        if isinstance(value, Literal):
            return {'text': str(value), 'iri': None, 'fragment': None}
        if value == RDF.nil:
            return {'text': '()', 'iri': None, 'fragment': None}
        if isinstance(value, BNode):
            if value in seen:
                return {'text': '[recursive reference]', 'iri': None, 'fragment': None}
            visited = seen | {value}
            if (value, RDF.first, None) in graph:
                items, cursor, walked = [], value, set()
                while cursor != RDF.nil and cursor not in walked:
                    walked.add(cursor)
                    first = graph.value(cursor, RDF.first)
                    if first is None:
                        break
                    items.append(term(first, visited)['text'])
                    cursor = graph.value(cursor, RDF.rest)
                if cursor != RDF.nil:
                    items.append('[incomplete list]')
                text = '(' + ' / '.join(items) + ')'
            else:
                text = '[ ' + '; '.join(
                    term(p, visited)['text'] + ' ' + term(o, visited)['text']
                    for p, o in sorted(graph.predicate_objects(value), key=lambda pair: tuple(map(str, pair)))
                ) + ' ]'
            return {'text': text, 'iri': None, 'fragment': None}
        iri = str(value)
        label = graph.value(value, RDFS.label) or graph.value(value, SH.name)
        if label is not None:
            text = str(label)
        else:
            try:
                prefix, _, local = graph.namespace_manager.compute_qname(value, generate=False)
                text = f'{prefix}:{local}'
            except KeyError:
                text = iri
        return {'text': text, 'iri': iri,
                'fragment': iri[len(local_prefix):] if iri.startswith(local_prefix) else None}

    def constraints(subject, excluded):
        return [{'predicate': term(p), 'value': term(o)}
                for p, o in sorted(graph.predicate_objects(subject), key=lambda pair: tuple(map(str, pair)))
                if str(p).startswith(str(SH)) and p not in excluded]

    def property_row(subject):
        return {'term': term(subject), 'path': term(graph.value(subject, SH.path))
                if graph.value(subject, SH.path) is not None else None,
                'constraints': constraints(subject, {SH.path, SH.name, SH.description})}

    def observed_range(shape, observation):
        sources = []
        for source in sorted(graph.objects(observation, PROV.wasDerivedFrom), key=str):
            revision = graph.value(source, DCTERMS.hasVersion)
            url = graph.value(source, DCTERMS.source)
            sources.append({'record': term(source), 'name': str(graph.value(source, DCTERMS.identifier) or term(source)['text']),
                            'version': str(revision) if revision is not None else '',
                            'url': str(url) if isinstance(url, URIRef) and str(url).startswith(('https://', 'http://')) else None})

        def value(predicate):
            result = graph.value(observation, predicate)
            return term(result) if result is not None else None

        return {'range': term(observation), 'shape': term(shape), 'minimum': value(PHYS.minimumInclusive),
                'maximum': value(PHYS.maximumInclusive), 'scale': value(PHYS.positionScale),
                'profile': value(PHYS.commandProfile), 'sources': sources,
                'scope': (str(graph.value(observation, PHYS.commandProfile) or ''),
                          tuple(source['record']['iri'] or source['name'] for source in sources))}

    observed = []
    rows, attached = [], set()
    for subject in sorted(nodes, key=str):
        children = sorted(set(graph.objects(subject, SH.property)), key=str)
        attached.update(children)
        ranges = sorted(graph.objects(subject, PHYS.usesRange), key=str)
        observed.extend(observed_range(subject, obs) for obs in ranges)
        rows.append({'term': term(subject), 'ranges': [term(obs) for obs in ranges],
                     'constraints': constraints(subject, {SH.property, SH.name, SH.description}),
                     'properties': [property_row(child) for child in children]})

    kinds = {str(subject): 'SHACL node shape' for subject in nodes if isinstance(subject, URIRef)}
    kinds.update({str(subject): 'SHACL property shape' for subject in properties if isinstance(subject, URIRef)})
    for subject in set(graph.subjects()):
        if isinstance(subject, URIRef) and str(subject).startswith(local_prefix) and str(subject) not in kinds:
            if any(obj in nodes or obj in properties for obj in graph.objects(subject)):
                kinds[str(subject)] = 'SHACL definition'
    return {'nodes': rows,
            'standalone': [property_row(p) for p in sorted(properties - attached, key=str)],
            'property_count': len(properties), 'entity_kinds': kinds, 'observed_ranges': observed,
            'has_shapes': True, 'sha256': sha256(content.encode('utf-8')).hexdigest()}
