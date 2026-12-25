"""Browse asserted OWL classes, restrictions and named instances across one hosted collection.

``Hierarchy`` is the RDF index of a collection: the merged graph of its
documents and of the reference documents they import, with the classes, the
properties and the individuals of each document. The entity pages read the
path of a class and the values of an individual from it, and the pages of a
collection that declares categories (web/collection_taxonomy.py) read the
header, the imports and the own terms of each document.

A bridge of the collection (services/bridge_documents.py) stays outside the
merged graph unless a document of the collection imports it. A class then
keeps the parents that its module states, and ``bridges`` holds what each
bridge states.
"""
from collections import defaultdict
from functools import lru_cache
import re

from rdflib import BNode, Graph, Literal, OWL, RDF, RDFS, URIRef
from rdflib.namespace import DCTERMS

from services import bridge_documents

# A type declaration for a class, property or axiom isn't a domain individual.
META = {OWL.Class, RDFS.Class, OWL.NamedIndividual, OWL.Ontology, RDF.Property, RDFS.Datatype,
        OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty, OWL.Restriction,
        OWL.FunctionalProperty, OWL.InverseFunctionalProperty, OWL.TransitiveProperty,
        OWL.AsymmetricProperty, OWL.IrreflexiveProperty, OWL.SymmetricProperty,
        OWL.AllDisjointClasses, OWL.AllDifferent, OWL.Axiom}
PREVIEW, PAGE_SIZE = 6, 24
# The kinds of property, the most specific first
PROPERTY_KINDS = ((OWL.ObjectProperty, 'object'), (OWL.DatatypeProperty, 'data'),
                  (OWL.AnnotationProperty, 'annotation'), (RDF.Property, 'property'))
QUANTIFIERS = (
    (OWL.qualifiedCardinality, 'exactly'), (OWL.minQualifiedCardinality, 'at least'),
    (OWL.maxQualifiedCardinality, 'at most'), (OWL.cardinality, 'exactly'),
    (OWL.minCardinality, 'at least'), (OWL.maxCardinality, 'at most'),
    (OWL.someValuesFrom, 'some'), (OWL.allValuesFrom, 'only'), (OWL.hasValue, 'fixed value'),
)


def local_name(node):
    return str(node).rsplit('#', 1)[-1].rstrip('/').rsplit('/', 1)[-1]


def import_order(content, imports):
    """The imported IRIs of a Turtle document in the order in which its text
    lists them after the first ``owl:imports``. An IRI that the text does not
    write in full comes last, by name. A parsed graph does not keep the order
    of the statements, and a collection ontology lists its modules from the
    core to the case bases."""
    start = max(content.find('owl:imports'), 0)

    def position(iri):
        at = content.find(f'<{iri}>', start)
        return (at < 0, at, str(iri))
    return sorted(imports, key=position)


class Hierarchy:
    """Schema is shared across documents; instance assertions retain their document of origin.

    ``documents`` holds ``(name, iri, content)`` of the stored Turtle documents
    and ``indexed`` holds ``(name, uri, label)`` of their entity rows. The
    documents named in ``reference_names`` enter the index only when a
    document outside that set imports them, directly or through another. The
    same holds for a bridge among the other documents, and ``bridges`` has
    each bridge that no document imports, by its name."""
    def __init__(self, documents, indexed, reference_names=()):
        self.g = Graph()
        self.docs, self.doc_classes, self.doc_members = {}, defaultdict(set), defaultdict(set)
        self.owners, self.labels = defaultdict(set), {}
        self.classes, self.types, self.instances = set(), defaultdict(set), defaultdict(set)
        self.parents, self.children, self.local_fields = defaultdict(set), defaultdict(set), defaultdict(list)
        self.references = set(reference_names)
        self.declaring = defaultdict(set)
        self.equivalents = defaultdict(set)
        # Per document: the header (IRI, label, comment, version, subjects), the
        # documents it imports in the order of its text, the properties it
        # declares with their kind, the terms that name it with rdfs:isDefinedBy
        # and the classes and properties that it declares with a label
        self.headers, self.doc_imports = {}, {}
        self.doc_properties, self.doc_named, self.doc_labelled = defaultdict(dict), {}, {}
        self.import_targets = {}    # header IRI and version IRI of a document to its name
        self.derived = {}           # what a view computes once per index (web.collection_taxonomy)
        self.bridges = {}           # name of a bridge outside the merged graph to what it states
        graphs, contents, bridges = {}, {}, {}
        for name, iri, content in documents:
            doc = Graph().parse(data=content, format='turtle')
            graphs[name], contents[name] = (iri, doc), content
            for header in doc.subjects(RDF.type, OWL.Ontology):
                for key in (header, *doc.objects(header, OWL.versionIRI)):
                    self.import_targets[key] = name
            bridge = bridge_documents.read(doc) if name not in self.references else None
            if bridge is not None:
                bridges[name] = bridge
        # Follow the versioned imports of the collection. Other reference documents
        # in the hub, even ones using the same class fragments, stay outside it,
        # and so does a bridge, whose axioms would give a class a second parent.
        selected = set(graphs) - self.references - set(bridges)
        pending = list(selected)
        while pending:
            _, doc = graphs[pending.pop()]
            imports = {self.import_targets[i] for i in doc.objects(None, OWL.imports) if i in self.import_targets}
            pending.extend(imports - selected)
            selected.update(imports)
        self.bridges = {name: bridge for name, bridge in sorted(bridges.items()) if name not in selected}
        kinds = dict(PROPERTY_KINDS)
        ranks = {key: position for position, (_, key) in enumerate(PROPERTY_KINDS)}
        for name in sorted(selected):
            iri, doc = graphs[name]
            self.docs[name] = iri
            header = self._header(iri, doc)
            self.headers[name] = {
                'iri': str(header), 'label': self._text(doc, header, RDFS.label),
                'comment': self._text(doc, header, RDFS.comment),
                'version': self._text(doc, header, OWL.versionInfo),
                'subjects': sorted(s for s in doc.objects(header, DCTERMS.subject) if isinstance(s, URIRef))}
            targets = [i for i in import_order(contents[name], set(doc.objects(header, OWL.imports)))
                       if i in self.import_targets]
            self.doc_imports[name] = list(dict.fromkeys(self.import_targets[i] for i in targets))
            self.doc_named[name] = {s for s in doc.subjects(RDFS.isDefinedBy, header) if isinstance(s, URIRef)}
            for subject, kind in doc.subject_objects(RDF.type):
                if not isinstance(subject, URIRef) or not isinstance(kind, URIRef):
                    continue
                if kind in (OWL.Class, RDFS.Class):
                    self.classes.add(subject)
                    self.declaring[subject].add(name)
                    self.doc_classes[name].add(subject)
                elif kind in kinds:
                    known = self.doc_properties[name].get(subject)
                    if known is None or ranks[kinds[kind]] < ranks[known]:
                        self.doc_properties[name][subject] = kinds[kind]
                elif kind not in META:
                    self.doc_members[name].add(subject)
                    self.types[subject].add(kind)
                    self.instances[kind].add(subject)
            self.doc_labelled[name] = {t for t in self.doc_classes[name] | set(self.doc_properties[name])
                                       if (t, RDFS.label, None) in doc}
            for prefix, uri in doc.namespaces():
                self.g.bind(prefix, uri)
            self.g += doc
        for name, uri, label in indexed:
            node = URIRef(uri)
            if name not in self.docs:
                continue
            self.owners[node].add(name)
            if label and node not in self.labels:
                self.labels[node] = label
        for child, parent in self.g.subject_objects(RDFS.subClassOf):
            if isinstance(child, URIRef):
                self._class_expression(child, parent)
        for child, expression in self.g.subject_objects(OWL.equivalentClass):
            if isinstance(child, URIRef):
                if isinstance(expression, BNode):
                    self._class_expression(child, expression)
                elif isinstance(expression, URIRef) and child != expression:
                    self.equivalents[child].add(expression)
                    self.equivalents[expression].add(child)
        for prop, domain in self.g.subject_objects(RDFS.domain):
            if isinstance(domain, URIRef) and isinstance(prop, URIRef):
                ranges = list(self.g.objects(prop, RDFS.range))
                for target in ranges or [None]:
                    self.local_fields[domain].append((prop, 'domain', target))
        # Restriction rows subsume plain domain/range rows for the same property on a class.
        for cls, rows in self.local_fields.items():
            restricted = {p for p, constraint, _ in rows if constraint != 'domain'}
            self.local_fields[cls] = sorted({r for r in rows if r[1] != 'domain' or r[0] not in restricted},
                                            key=lambda r: (self.sort_key(r[0]), r[1], str(r[2])))

    @staticmethod
    def _header(iri, doc):
        """The ontology node of a document: the one that its IRI names, else its only one."""
        wanted = str(iri).rstrip('/#')
        headers = sorted(h for h in doc.subjects(RDF.type, OWL.Ontology) if isinstance(h, URIRef))
        named = next((h for h in headers if str(h).rstrip('/#') == wanted), None)
        return named or (headers[0] if len(headers) == 1 else URIRef(iri))

    @staticmethod
    def _text(doc, node, predicate):
        """One literal value with its white space collapsed, the English one first."""
        values = sorted((v for v in doc.objects(node, predicate) if isinstance(v, Literal)),
                        key=lambda v: (v.language not in ('en', None), str(v)))
        return ' '.join(str(values[0]).split()) if values else ''

    def text(self, node, predicate):
        """One literal value of a term in the merged graph, as ``_text`` gives it."""
        return self._text(self.g, node, predicate)

    def _class_expression(self, cls, expression, seen=frozenset()):
        if expression in seen:
            return
        if isinstance(expression, URIRef) and expression != cls:
            self.parents[cls].add(expression)
            self.children[expression].add(cls)
            return
        for head in self.g.objects(expression, OWL.intersectionOf):
            for member in self.g.items(head):
                if member != expression:
                    self._class_expression(cls, member, seen | {expression})
        prop = self.g.value(expression, OWL.onProperty)
        if isinstance(prop, URIRef):
            for predicate, label in QUANTIFIERS:
                for value in self.g.objects(expression, predicate):
                    if label in ('some', 'only', 'fixed value'):
                        self.local_fields[cls].append((prop, label, value))
                    else:
                        target = self.g.value(expression, OWL.onClass) or self.g.value(expression, OWL.onDataRange)
                        self.local_fields[cls].append((prop, f'{label} {value}', target))

    def label(self, node):
        if isinstance(node, Literal):
            return str(node)
        return str(self.g.value(node, RDFS.label) or self.labels.get(node) or local_name(node))

    def sort_key(self, node):
        return [int(p) if p.isdigit() else p for p in re.split(r'(\d+)', self.label(node).casefold())]

    def term(self, node):
        if node is None:
            return None
        if not isinstance(node, URIRef):
            return {'label': self.label(node) if isinstance(node, Literal) else 'class expression'}
        owners = self.owners[node]
        declared = self.declaring.get(node, set())
        if declared & owners:
            owners = declared & owners
        owner = next((name for name in sorted(owners) if URIRef(self.docs[name]) in self.g.objects(node, RDFS.isDefinedBy)), None)
        if not owner:
            owner = next((name for name in sorted(owners) if str(node).startswith(self.docs[name].rstrip('/#') + '#')), None)
        if not owner and owners & self.references:
            # Imported terms can also be declared as stubs in an authored module.
            # Prefer the publisher's hosted document for that exact IRI.
            owner = next(iter(sorted(owners & self.references)))
        owner = owner or next(iter(sorted(owners)), None)
        return {'label': self.label(node), 'iri': str(node), 'owner': owner, 'fragment': local_name(node),
                'external': str(node) if not owner and str(node).startswith(('http://', 'https://')) else None}

    def ancestors(self, classes):
        todo = list(classes)
        found = set()
        while todo:
            cls = todo.pop()
            if cls not in found:
                found.add(cls)
                todo.extend(self.parents[cls])
        return found

    def fields(self, cls):
        return [{'property': self.term(prop), 'constraint': constraint, 'target': self.term(target)}
                for prop, constraint, target in self.local_fields.get(cls, ())]

    def asserted_groups(self, subject, types, omitted_values=()):
        # An asserted predicate can be declared by multiple direct types or by none.
        # Group it once, independently of how many domain or restriction axioms apply.
        declarations = defaultdict(set)
        for cls in types:
            for prop, _, _ in self.local_fields.get(cls, ()):
                declarations[prop].add(cls)
        groups = defaultdict(list)
        metadata = {RDF.type, RDFS.label, RDFS.comment, RDFS.isDefinedBy}
        for prop in sorted(set(self.g.predicates(subject)) - metadata, key=self.sort_key):
            owners = tuple(cls for cls in types if cls in declarations[prop])
            values = sorted((v for v in self.g.objects(subject, prop) if (prop, v) not in omitted_values),
                            key=self.sort_key)
            if not values:
                continue
            groups[owners].append({'property': self.term(prop), 'count': len(values),
                                   'values': [self.term(v) for v in values[:PREVIEW]]})
        return [{'classes': [self.term(cls) for cls in owners], 'properties': groups[owners]}
                for owners in sorted(groups, key=lambda group: (not group, [self.sort_key(c) for c in group]))]

    def subclass_members(self, cls, allowed):
        pending, seen, members = list(self.children[cls] & allowed), {cls}, set()
        while pending:
            child = pending.pop()
            if child not in seen:
                seen.add(child)
                members.update(self.instances.get(child, ()))
                pending.extend(self.children[child] & allowed)
        return members

    def defined(self, name):
        """The classes and the properties that a document defines, as two sets.
        A term with rdfs:isDefinedBy belongs to the document that the statement
        names. A term without the statement belongs to the document that
        declares it with a label. A term declared without a label, as
        sh:NodeShape is where a module declares it for an OWL tool, belongs to
        another vocabulary."""
        if name not in self.derived.setdefault('defined', {}):
            named, labelled = self.doc_named.get(name, set()), self.doc_labelled.get(name, set())

            def own(terms):
                return {t for t in terms
                        if t in named or (t in labelled and (t, RDFS.isDefinedBy, None) not in self.g)}
            self.derived['defined'][name] = (own(self.doc_classes.get(name, set())),
                                             own(set(self.doc_properties.get(name, {}))))
        return self.derived['defined'][name]

    def specific_types(self, node):
        """The asserted classes of an individual without those that are an
        ancestor of another asserted class of it."""
        direct = self.types.get(node, set()) & self.classes
        above = {t: self.ancestors(self.parents[t]) for t in direct}
        return {t for t in direct if not any(t in above[u] for u in direct if u != t)}

    def class_paths(self, node, seen=frozenset()):
        """Root-first paths. Each row carries the relation from that node to its parent."""
        if node in seen:
            return []
        if node == OWL.Thing:
            return [((node, None),)]
        parents = self.parents.get(node, set())
        # A class may be an alias for another class with a definition. Keep that
        # equivalence visibly distinct from an asserted subclass relationship.
        if parents:
            next_steps = [(p, 'subclass') for p in parents]
        else:
            next_steps = [(p, 'equivalent') for p in self.equivalents.get(node, ())
                          if self.parents.get(p) and p not in seen]
        if not next_steps:
            if node in self.classes:
                return [((OWL.Thing, None), (node, 'universal'))]
            # The parent IRI is referenced but no imported definition is available.
            return [((node, None),)]
        result = []
        for parent, edge in sorted(next_steps, key=lambda step: self.sort_key(step[0])):
            result.extend(path + ((node, edge),) for path in self.class_paths(parent, seen | {node}))
        return result

    def native_card(self, subject, types):
        is_class = subject in self.classes
        paths = []
        for cls in sorted(types, key=self.sort_key):
            for path in self.class_paths(cls):
                paths.append(path if is_class else path + ((subject, 'instance'),))
        # Lead with the most complete source-backed path. Additional parents keep
        # their own complete paths; the shared card discloses them on demand.
        def display_path(path):
            rows = []
            for depth, (uri, edge) in enumerate(path):
                info = self.term(uri)
                root = uri == OWL.Thing
                owner = None if root else info['owner']
                rows.append({'uri': str(uri), 'label': 'Thing' if root else info['label'],
                             'ontology': owner, 'fragment': info['fragment'], 'depth': depth,
                             'is_current': uri == subject, 'is_individual': edge == 'instance',
                             'relation': edge, 'linkable': bool(owner),
                             'source_uri': str(uri) if owner in self.references else None,
                             'external': info['external'] if not root else None})
            return rows
        paths = sorted(set(paths), key=lambda path: (path[0][0] != OWL.Thing, -len(path), path))
        rows = display_path(paths[0]) if paths else []
        child_terms = sorted(self.children.get(subject, set()) & self.classes, key=self.sort_key) if is_class else []
        children = []
        for term in child_terms[:25]:
            child = self.term(term)
            # The merged graph already groups direct children by full IRI.
            # Only link other declarations with a hosted class page.
            sources = self.declaring.get(term, set()) & self.owners.get(term, set())
            children.append(dict(label=child['label'], fragment=child['fragment'], ontology=child['owner'],
                                 uri=str(term), other_sources=sorted(sources - {child['owner']}),
                                 external=child['external']))
        return {'chain': rows, 'alternatives': [display_path(p) for p in paths[1:]], 'children': children, 'children_overflow': len(child_terms) > 25,
                'child_depth': rows[-1]['depth'] + 1 if rows else 0}

    def entity(self, node, page=1, *, omitted_values=()):
        cls = node in self.classes
        direct = {node} if cls else self.types.get(node, set()) & self.classes
        if not direct:
            return None
        if not cls:
            # When both a superclass and its subclass are explicitly asserted, the
            # latter's ancestry already shows the superclass.
            paths = {t: {p for path in self.class_paths(t) for p, _ in path[:-1]} for t in direct}
            direct = {t for t in direct if not any(
                (t in ancestors or self.equivalents[t] & ancestors)
                and u not in paths[t] for u, ancestors in paths.items() if u != t)} or direct
        direct = sorted(direct, key=lambda c: (self.sort_key(c), str(c)))
        members = sorted(self.instances.get(node, set()) | self.subclass_members(node, self.classes),
                         key=self.sort_key) if cls else []
        pages = max(1, (len(members)+PAGE_SIZE-1)//PAGE_SIZE)
        page = min(max(page, 1), pages)
        return {'is_class': cls, 'hierarchy': self.native_card(node, direct), 'term': self.term(node),
                'direct_types': [self.term(t) for t in direct],
                'superclasses': [self.term(c) for c in sorted(self.parents[node] & self.classes, key=self.sort_key)],
                'subclasses': [self.term(c) for c in sorted(self.children[node] & self.classes, key=self.sort_key)],
                'fields': self.fields(node) if cls else [],
                'members': [self.term(n) for n in members[(page-1)*PAGE_SIZE:page*PAGE_SIZE]],
                'count': len(members), 'page': page, 'pages': pages,
                'asserted': [] if cls else self.asserted_groups(node, direct, omitted_values)}


@lru_cache(maxsize=2)
def _current_family(binding, versions):
    from sqlalchemy import select
    from web.models import db, Ontology, OntologyEntity, OntologyVersion
    version_ids = [v for _, v, _ in versions]
    ontology_ids = [o for o, _, _ in versions]
    docs = db.session.execute(select(Ontology.name, Ontology.base_uri, OntologyVersion.content)
                              .join(OntologyVersion, OntologyVersion.ontology_id == Ontology.id)
                              .where(OntologyVersion.id.in_(version_ids))).all()
    indexed = db.session.execute(select(Ontology.name, OntologyEntity.uri, OntologyEntity.label)
                                 .join(OntologyEntity, OntologyEntity.ontology_id == Ontology.id)
                                 .where(Ontology.id.in_(ontology_ids)).execution_options(all_collections=True)).all()
    return Hierarchy(docs, indexed, reference_names=[name for _, _, name in versions if name])


def family_index(key):
    """The index of the collection ``key`` (services.collections.family_key):
    the current versions of its ontologies, and those of the collections it
    imports from as reference documents. None for an unknown collection. The
    index is kept until a current version of the family changes."""
    from sqlalchemy import select
    from services import collections as coll
    from web.models import db, Ontology, OntologyVersion
    config = coll.get_config()
    collection = config.get(key)
    if collection is None:
        return None
    rows = {}
    for ontology in db.session.execute(select(Ontology)).scalars():
        member = coll.resolve(ontology, config)
        if member == key or member in collection.imports_from:
            rows[ontology.id] = (ontology.name, member != key)
    if not rows:
        return None
    current = db.session.execute(
        select(OntologyVersion.ontology_id, OntologyVersion.id)
        .where(OntologyVersion.is_current.is_(True), OntologyVersion.ontology_id.in_(list(rows)))
        .order_by(OntologyVersion.ontology_id)).all()
    versions = tuple((oid, vid, rows[oid][0] if rows[oid][1] else None) for oid, vid in current)
    return _current_family(str(db.engine.url), versions)
