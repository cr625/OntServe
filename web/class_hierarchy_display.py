"""Browse asserted OWL classes, restrictions and named instances across one hosted collection."""
from collections import defaultdict
from functools import lru_cache
import re

from rdflib import BNode, Graph, Literal, OWL, RDF, RDFS, URIRef
from rdflib.namespace import DCTERMS

# A type declaration for a class, property or axiom isn't a domain individual.
META = {OWL.Class, RDFS.Class, OWL.NamedIndividual, OWL.Ontology, RDF.Property, RDFS.Datatype,
        OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty, OWL.Restriction,
        OWL.FunctionalProperty, OWL.InverseFunctionalProperty, OWL.TransitiveProperty,
        OWL.AsymmetricProperty, OWL.IrreflexiveProperty, OWL.SymmetricProperty,
        OWL.AllDisjointClasses, OWL.AllDifferent, OWL.Axiom}
PREVIEW, PAGE_SIZE = 6, 24
QUANTIFIERS = (
    (OWL.qualifiedCardinality, 'exactly'), (OWL.minQualifiedCardinality, 'at least'),
    (OWL.maxQualifiedCardinality, 'at most'), (OWL.cardinality, 'exactly'),
    (OWL.minCardinality, 'at least'), (OWL.maxCardinality, 'at most'),
    (OWL.someValuesFrom, 'some'), (OWL.allValuesFrom, 'only'), (OWL.hasValue, 'fixed value'),
)


def local_name(node):
    return str(node).rsplit('#', 1)[-1].rstrip('/').rsplit('/', 1)[-1]


class Hierarchy:
    """Schema is shared across documents; instance assertions retain their document of origin."""
    def __init__(self, documents, indexed, reference_names=()):
        self.g = Graph()
        self.docs, self.doc_classes, self.doc_members = {}, defaultdict(set), defaultdict(set)
        self.owners, self.labels = defaultdict(set), {}
        self.classes, self.types, self.instances = set(), defaultdict(set), defaultdict(set)
        self.parents, self.children, self.local_fields = defaultdict(set), defaultdict(set), defaultdict(list)
        self.focus = {}
        self.references = set(reference_names)
        self.declaring = defaultdict(set)
        self.equivalents = defaultdict(set)
        graphs, import_targets = {}, {}
        for name, iri, content in documents:
            doc = Graph().parse(data=content, format='turtle')
            graphs[name] = (iri, doc)
            for header in doc.subjects(RDF.type, OWL.Ontology):
                for key in (header, *doc.objects(header, OWL.versionIRI)):
                    import_targets[key] = name
        # Follow the versioned imports of the collection. Other reference documents
        # in the hub, even ones using the same class fragments, stay outside it.
        selected = set(graphs) - self.references
        pending = list(selected)
        while pending:
            _, doc = graphs[pending.pop()]
            imports = {import_targets[i] for i in doc.objects(None, OWL.imports) if i in import_targets}
            pending.extend(imports - selected)
            selected.update(imports)
        for name in sorted(selected):
            iri, doc = graphs[name]
            self.docs[name] = iri
            self.focus[name] = set(doc.objects(URIRef(iri), DCTERMS.subject))
            for subject, kind in doc.subject_objects(RDF.type):
                if not isinstance(subject, URIRef) or not isinstance(kind, URIRef):
                    continue
                if kind in (OWL.Class, RDFS.Class):
                    self.classes.add(subject)
                    self.declaring[subject].add(name)
                    self.doc_classes[name].add(subject)
                elif kind not in META:
                    self.doc_members[name].add(subject)
                    self.types[subject].add(kind)
                    self.instances[kind].add(subject)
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

    def asserted_groups(self, subject, types):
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
            values = sorted(self.g.objects(subject, prop), key=self.sort_key)
            groups[owners].append({'property': self.term(prop), 'count': len(values),
                                   'values': [self.term(v) for v in values[:PREVIEW]]})
        return [{'classes': [self.term(cls) for cls in owners], 'properties': groups[owners]}
                for owners in sorted(groups, key=lambda group: (not group, [self.sort_key(c) for c in group]))]

    def sample(self, subject, properties):
        item = self.term(subject)
        item['values'] = []
        for prop in properties:
            for value in self.g.objects(subject, prop):
                if isinstance(value, Literal) and isinstance(value.toPython(), (int, float)) and not isinstance(value.toPython(), bool):
                    item['values'].append({'property': self.term(prop), 'value': str(value)})
        return item

    def subclass_members(self, cls, allowed):
        pending, seen, members = list(self.children[cls] & allowed), {cls}, set()
        while pending:
            child = pending.pop()
            if child not in seen:
                seen.add(child)
                members.update(self.instances.get(child, ()))
                pending.extend(self.children[child] & allowed)
        return members

    def overview(self, doc=None):
        # Leaf individuals come from the document being viewed. Schema pages can show
        # use of their own classes in other documents of the same collection.
        focus = self.focus.get(doc, set()) & self.classes
        project_classes = set().union(*(self.doc_classes[n] for n in self.docs if n not in self.references))
        own = self.doc_classes[doc] if doc else project_classes
        scope = self.doc_members[doc] if doc else set().union(*(self.doc_members[n] for n in self.docs if n not in self.references))
        relevant = set(own)
        for member in scope:
            relevant.update(t for t in self.types[member] if t in project_classes)
        if not relevant:
            return []
        visible = self.ancestors(relevant) & self.classes
        if focus:
            visible = self.ancestors(focus) & self.classes
            pending = list(focus)
            expanded = set()
            while pending:
                cls = pending.pop()
                if cls not in expanded:
                    expanded.add(cls)
                    pending.extend(self.children[cls] & self.classes)
            visible.update(expanded)
        if doc not in self.references:
            visible &= project_classes
        roots = {cls for cls in visible if not (self.parents[cls] & visible)}
        seen = set()
        def branch(cls, path):
            if cls in path:
                return None
            if cls in seen:
                return {'term': self.term(cls), 'reference': True}
            seen.add(cls)
            allowed = visible
            explicit = self.instances.get(cls, set())
            local = explicit & scope
            candidates = explicit if not local and cls in own else local
            # Show records once along a branch even if broader types are also asserted.
            members = sorted(candidates - self.subclass_members(cls, allowed), key=self.sort_key)
            props = {p for anc in self.ancestors([cls]) for p, _, _ in self.local_fields.get(anc, ())} if focus else set()
            literal_props = sorted((p for p in props if (p, RDF.type, OWL.DatatypeProperty) in self.g), key=self.sort_key)
            children = self.children[cls] & visible
            return {'term': self.term(cls), 'fields': self.fields(cls), 'total': len(members),
                    'members': [self.sample(n, literal_props[:4]) for n in members[:PREVIEW]],
                    'children': [row for c in sorted(children, key=self.sort_key)
                                 if (row := branch(c, path | {cls}))]}
        return [branch(root, set()) for root in sorted(roots, key=self.sort_key)]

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
            children.append(dict(label=child['label'], fragment=child['fragment'], ontology=child['owner'],
                                 external=child['external']))
        return {'chain': rows, 'alternatives': [display_path(p) for p in paths[1:]], 'children': children, 'children_overflow': len(child_terms) > 25,
                'child_depth': rows[-1]['depth'] + 1 if rows else 0}

    def entity(self, node, page=1):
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
                'asserted': [] if cls else self.asserted_groups(node, direct)}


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


def hosted_hierarchy(name, entity=None, page=1):
    from sqlalchemy import select
    from web.models import db, Ontology, OntologyVersion
    group = Ontology.meta_data['collection'].as_string()
    versions = tuple((oid, vid, name if collection == 'hub' else None) for oid, vid, name, collection in db.session.execute(
        select(Ontology.id, OntologyVersion.id, Ontology.name, group).join(OntologyVersion, OntologyVersion.ontology_id == Ontology.id)
        .where(OntologyVersion.is_current.is_(True), group.in_(('physical-systems', 'hub')))
        .order_by(Ontology.id)))
    index = _current_family(str(db.engine.url), versions)
    if name is not None and name not in index.docs:
        return None
    if entity:
        return index.entity(URIRef(entity), page)
    return index.overview(name)
