"""
The pages of a collection that declares categories, generated from the
contents of its ontologies.

A collection names a collection ontology (config/collections.yaml,
``collection_ontology``), which imports the modules of the collection and
declares the categories of their terms (web/term_categories.py). The views
read the RDF index of the collection (web/class_hierarchy_display.py):

    landing_view     the modules in the order that the collection ontology
                     states (moduleOrder, web/term_categories.py) with their counts
                     per category, the categories of the collection, and the
                     ontologies of the collection outside the imports
    ontology_view    one ontology: its header, the path of its imports, and
                     its classes, individuals and relations
    term_category    the category of a class or of an individual, for its page
    relation_view    one relation, for its page
    bridge_view      one bridge of the collection: the ontologies that it
                     names and its statements with their rationales
    bridge_statements  what the bridges of the collection state of one term,
                     for its page

A class belongs to the category of the nearest anchor among its asserted
superclasses (web.taxonomy_views.nearest_anchor), and an individual to the
categories of its most specific asserted classes. The page of an ontology
lists the classes and the relations that the ontology defines
(``Hierarchy.defined``) and the individuals that it declares. The page of the
collection ontology lists the classes of the modules it imports.

A bridge of the collection (services/bridge_documents.py) relates terms of
the modules to terms of other ontologies. The index keeps it outside the
merged graph, so the path of a class has the parents that its module states,
and the page of the class names what a bridge states of it on a line of its
own. A target of a bridge can be a term of an ontology that the index does
not hold. A view names such a term through ``lookup``, which gives the label
of a term and the name of the ontology that hosts its page for an IRI, and an
ontology through ``document``, which gives the name and the title of a hosted
ontology for an IRI.

A view holds plain data, and the templates build the links
(collection_stack.html, ontology_taxonomy.html, ontology_bridge.html).
Nothing here touches Flask or the database.
"""

import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Tuple

from rdflib import OWL, RDFS, URIRef
from rdflib.namespace import SKOS, XSD

from services.bridge_documents import CONSIDERED, Bridge, Statement
from web.taxonomy_views import primary_forest, tree
from web.term_categories import Category, Scheme, read_scheme

PREVIEW = 6     # individuals named under a class
OTHER = 'other'
# The definition of a term: IAO, SKOS, the natural language definition of the IOF
# annotation vocabulary, then the comment
_DEFINITION = (URIRef('http://purl.obolibrary.org/obo/IAO_0000115'), SKOS.definition,
               URIRef('https://spec.industrialontologies.org/ontology/core/meta/AnnotationVocabulary/'
                      'naturalLanguageDefinition'), RDFS.comment)
_KINDS = (('object', 'Object properties'), ('data', 'Data properties'),
          ('annotation', 'Annotation properties'), ('property', 'Other properties'))
_SENTENCE = re.compile(r'(.+?[.!?])(?=\s+[A-Z(]|\s*$)', re.S)
_DOI = ('https://doi.org/', 'http://doi.org/', 'https://dx.doi.org/', 'http://dx.doi.org/')
# For the IRI of a term, its label and the name of the ontology that hosts its
# page. For the IRI of an ontology, its name and its title. Each gives None
# where OntServe hosts no such page.
TermLookup = Callable[[str], Optional[Tuple[Optional[str], str]]]
DocumentLookup = Callable[[str], Optional[Tuple[str, Optional[str]]]]


def first_sentence(text: str) -> str:
    """The first sentence of a text, or the text when no sentence ends in it."""
    found = _SENTENCE.match(text or '')
    return found.group(1) if found else (text or '')


def scheme_of(index, ontology_iri: Optional[str]) -> Optional[Scheme]:
    """The categories that the collection ontology declares, read once per index."""
    if index is None or not ontology_iri:
        return None
    key = ('scheme', ontology_iri)
    if key not in index.derived:
        index.derived[key] = read_scheme(index.g, ontology_iri)
    return index.derived[key]


def document_of(index, ontology_iri: str) -> Optional[str]:
    """The name of the document whose header has this IRI."""
    wanted = ontology_iri.rstrip('/#')
    return next((name for name, header in index.headers.items() if header['iri'].rstrip('/#') == wanted), None)


def _categoriser(index, scheme: Scheme) -> Callable[[URIRef], Optional[Category]]:
    cache = index.derived.setdefault(('categories', scheme.iri), {})
    anchors = scheme.anchors

    def category(cls: URIRef) -> Optional[Category]:
        if cls not in cache:
            cache[cls] = scheme.category_of(cls, lambda node: index.parents.get(node, ()), anchors)
        return cache[cls]
    return category


def _ref(index, node: URIRef) -> Dict[str, Any]:
    """A term for a link: its page when an ontology of the index has a row for
    it, else its IRI. ``reference`` marks a term of a reference ontology. A
    datatype of XML Schema is named as xsd:name."""
    if str(node).startswith(str(XSD)):
        return {'label': 'xsd:' + str(node)[len(str(XSD)):], 'ontology': None, 'fragment': None,
                'external': None, 'iri': str(node), 'reference': False}
    term = index.term(node)
    return {'label': term['label'], 'ontology': term['owner'], 'fragment': term['fragment'],
            'external': term['external'], 'iri': term['iri'], 'reference': term['owner'] in index.references}


def _definition(index, node: URIRef) -> str:
    return next((text for text in (index.text(node, p) for p in _DEFINITION) if text), '')


def _modules(index, scheme: Scheme) -> List[str]:
    """The modules of the collection: the documents that the collection
    ontology imports, without the reference documents. A module with a stated
    position (``Scheme.modules``) comes at that position. A module without one
    follows, in the order in which the stored text of the collection ontology
    imports the modules."""
    root = document_of(index, scheme.ontology)
    names = [name for name in index.doc_imports.get(root, ()) if name not in index.references]
    stated = {iri: position for position, iri in enumerate(scheme.modules)}

    def rank(item):
        position, name = item
        iri = index.headers[name]['iri'].rstrip('/#')
        return (iri not in stated, stated.get(iri, position))
    return [name for _, name in sorted(enumerate(names), key=rank)]


def _own_classes(index) -> set:
    """Every class that a document of the collection defines."""
    if 'own classes' not in index.derived:
        index.derived['own classes'] = set().union(
            *(index.defined(name)[0] for name in index.docs if name not in index.references))
    return index.derived['own classes']


def _census(index, scheme: Scheme, name: str) -> Dict[str, Any]:
    """What the page of one document lists: its classes by category, and its
    individuals by category and class. The collection ontology has the classes
    of its modules and no individuals. An individual whose classes reach no
    category is counted under ``unplaced`` unless a document of the collection
    defines one of those classes."""
    key = ('census', scheme.iri, name)
    if key in index.derived:
        return index.derived[key]
    category = _categoriser(index, scheme)
    whole = document_of(index, scheme.ontology) == name
    if whole:
        classes = set().union(*(index.defined(module)[0] for module in _modules(index, scheme)))
        members: set = set()
    else:
        classes = index.defined(name)[0]
        members = index.doc_members.get(name, set())
    by_category: Dict[Optional[Category], set] = defaultdict(set)
    for cls in classes:
        by_category[category(cls)].add(cls)
    individuals: Dict[Optional[Category], Dict[URIRef, set]] = defaultdict(lambda: defaultdict(set))
    placed = set()
    for member in members:
        for cls in index.specific_types(member):
            found = category(cls)
            if found is not None or cls in _own_classes(index):
                individuals[found][cls].add(member)
                placed.add(member)
    census = {'whole': whole, 'classes': dict(by_category),
              'individuals': {found: dict(rows) for found, rows in individuals.items()},
              'placed': len(placed), 'unplaced': len(members) - len(placed)}
    index.derived[key] = census
    return census


def counted(number: int, one: str, many: str) -> str:
    """A number with its noun, such as "1 class" and "3,095 individuals"."""
    return f'{number:,} {one if number == 1 else many}'


def _counts(census: Dict[str, Any], category: Optional[Category]) -> Dict[str, Any]:
    """The classes and the individuals of one category on a page. ``count`` is
    their sum and ``detail`` names both numbers."""
    classes = len(census['classes'].get(category, ()))
    members = len(set().union(*census['individuals'].get(category, {}).values()))
    detail = [counted(classes, 'class', 'classes')] if classes else []
    detail += [counted(members, 'individual', 'individuals')] if members else []
    return {'classes': classes, 'individuals': members, 'count': classes + members, 'detail': ' · '.join(detail)}


def _categories(scheme: Scheme) -> List[Optional[Category]]:
    """The categories in the order of a page, then None for the terms outside them."""
    return list(scheme.categories) + [None]


def _group_head(category: Optional[Category]) -> Dict[str, Any]:
    """What a page shows of a category wherever it names one: the identifier
    of its section, its letter with the colours, its label and its comment."""
    if category is None:
        return {'anchor': f'category-{OTHER}', 'letter': None, 'label': 'Outside the categories', 'meta': None,
                'comment': ''}
    return {'anchor': f'category-{category.key}', 'letter': category.letter, 'label': category.label,
            'meta': category.meta, 'comment': category.comment}


def _anchors(index, category: Optional[Category]) -> List[Dict[str, Any]]:
    """The anchor classes of a category by label."""
    if category is None:
        return []
    nodes = sorted((URIRef(anchor) for anchor in category.anchors), key=lambda n: (index.sort_key(n), str(n)))
    return [_ref(index, node) for node in nodes]


def _individuals(index, members) -> Optional[Dict[str, Any]]:
    """The first individuals of a class by label, with the number of all of them."""
    if not members:
        return None
    ordered = sorted(members, key=lambda node: (index.sort_key(node), str(node)))
    return {'total': len(ordered), 'shown': [_ref(index, node) for node in ordered[:PREVIEW]],
            'more': max(len(ordered) - PREVIEW, 0)}


def _group(index, scheme: Scheme, census: Dict[str, Any], category: Optional[Category],
           name: str) -> Optional[Dict[str, Any]]:
    """One category of a page: the trees of the classes of the document, with
    the individuals of the document under their classes. A class of another
    document appears when the document has individuals of it, and it names the
    document that defines it. A class with several parents is listed under one
    of them: a parent that the group lists, else a parent of the same category,
    and the first by label among those. A root names its parent unless the
    headings above it already identify that parent, which holds for an anchor
    of the formulation and for the anchor of a category that has one anchor."""
    own = census['classes'].get(category, set())
    members = census['individuals'].get(category, {})
    shown = own | set(members)
    if not shown:
        return None
    formulation = scheme.formulation(category.formulation) if category else None
    identified = set(formulation.anchors if formulation else ())
    if category and len(category.anchors) == 1:
        identified |= set(category.anchors)

    placed = _categoriser(index, scheme)

    def order(cls):
        return (index.sort_key(cls), str(cls))

    def primary(cls):
        parents = index.parents.get(cls, set())
        return min(parents, key=lambda p: (p not in shown, placed(p) != category, order(p))) if parents else None

    def describe(cls):
        node = _ref(index, cls)
        above = primary(cls)
        node['definition'] = _definition(index, cls)
        node['also_under'] = [_ref(index, p) for p in sorted(index.parents.get(cls, set()) - {above}, key=order)]
        # The document is named where it differs from that of the page
        node['module'] = node['ontology'] if node['ontology'] != name else None
        node['individuals'] = _individuals(index, members.get(cls))
        return node

    roots, children = primary_forest(sorted(shown, key=order), key=lambda cls: cls, parent=primary, order=order)
    nodes = []
    for root in roots:
        node = tree(root, children, lambda cls: cls, order, describe)
        above = primary(root)
        node['under'] = _ref(index, above) if above is not None and str(above) not in identified else None
        nodes.append(node)
    group = _group_head(category)
    group.update(_counts(census, category))
    group['anchors'] = _anchors(index, category)
    group['nodes'] = nodes
    return group


def _targets(index, prop: URIRef, predicate: URIRef) -> List[Dict[str, Any]]:
    """The domain or the range of a relation. A union gives its members."""
    found = []
    for value in index.g.objects(prop, predicate):
        if isinstance(value, URIRef):
            found.append(value)
        else:
            for head in index.g.objects(value, OWL.unionOf):
                found.extend(member for member in index.g.items(head) if isinstance(member, URIRef))
    return [_ref(index, node) for node in sorted(set(found), key=lambda n: (index.sort_key(n), str(n)))]


def _relation(index, prop: URIRef) -> Dict[str, Any]:
    """One relation: its definition, its domain, its range and the relations
    of which it is a subproperty."""
    row = _ref(index, prop)
    row['definition'] = _definition(index, prop)
    row['domain'] = _targets(index, prop, RDFS.domain)
    row['range'] = _targets(index, prop, RDFS.range)
    row['parents'] = [_ref(index, p) for p in sorted(index.g.objects(prop, RDFS.subPropertyOf), key=str)
                      if isinstance(p, URIRef)]
    return row


def _relations(index, name: str) -> List[Dict[str, Any]]:
    """The relations that a document defines, by kind."""
    kinds = index.doc_properties.get(name, {})
    by_kind = defaultdict(list)
    for prop in index.defined(name)[1]:
        by_kind[kinds[prop]].append(prop)
    sections = []
    for kind, label in _KINDS:
        rows = [_relation(index, prop)
                for prop in sorted(by_kind.get(kind, ()), key=lambda n: (index.sort_key(n), str(n)))]
        if rows:
            sections.append({'label': label, 'rows': rows})
    return sections


def relation_view(index, iri: str) -> Optional[Dict[str, Any]]:
    """A relation for its own page, with what the page of its ontology states
    of it. None when no document of the index declares the IRI as a property."""
    node = URIRef(iri)
    if not any(node in kinds for kinds in index.doc_properties.values()):
        return None
    return _relation(index, node)


def import_path(index, name: str) -> List[str]:
    """Every document that ``name`` imports, directly or through another
    document, each after the documents that it imports."""
    seen, path = {name}, []

    def visit(doc):
        for target in index.doc_imports.get(doc, ()):
            if target not in seen:
                seen.add(target)
                visit(target)
                path.append(target)
    visit(name)
    return path


def _document(index, name: str) -> Dict[str, Any]:
    header = index.headers[name]
    version = header['version']
    return {'name': name, 'label': header['label'] or name, 'version': version,
            'draft': 'draft' in version.lower(), 'reference': name in index.references}


def imported_documents(index, name: str):
    """Project and reference imports in dependency order."""
    projects, references = [], []
    for imported in import_path(index, name):
        documents = references if imported in index.references else projects
        documents.append(_document(index, imported))
    return projects, references


def ontology_view(index, scheme: Scheme, name: str) -> Optional[Dict[str, Any]]:
    """The page of one ontology of the collection, or None when the index does
    not hold it."""
    if name not in index.docs or name in index.references:
        return None
    census = _census(index, scheme, name)
    groups = {category: group for category in _categories(scheme)
              if (group := _group(index, scheme, census, category, name)) is not None}
    formulations = []
    for formulation in scheme.formulations:
        found = [groups[c] for c in formulation.categories if c in groups]
        if found:
            formulations.append({'key': formulation.key, 'label': formulation.label,
                                 'comment': formulation.comment, 'groups': found})
    loose = [groups[c] for c in _categories(scheme) if c in groups and (c is None or c.formulation is None)]
    if loose:
        formulations.append({'key': OTHER, 'label': None, 'comment': '', 'groups': loose})
    header = index.headers[name]
    imports, references = imported_documents(index, name)
    relations = _relations(index, name)
    return {
        **_document(index, name), 'summary': first_sentence(header['comment']), 'comment': header['comment'],
        'whole': census['whole'],
        'imports': imports, 'references': references,
        'imported_by': [_document(index, n) for n in sorted(index.docs) if name in index.doc_imports.get(n, ())],
        'subjects': [_ref(index, s) for s in header['subjects'] if s in index.classes],
        'formulations': formulations,
        'groups': [group for formulation in formulations for group in formulation['groups']],
        'relations': relations,
        'counts': {'classes': sum(len(v) for v in census['classes'].values()),
                   'relations': sum(len(section['rows']) for section in relations),
                   'individuals': census['placed'], 'unplaced': census['unplaced']},
    }


def landing_view(index, scheme: Scheme) -> Dict[str, Any]:
    """The landing page of the collection: one card for each module in the
    order of ``_modules``, the categories by formulation with their anchor
    classes and the number of classes of the collection in each, and the
    ontologies of the collection that the collection ontology does not import.
    ``ordered`` says that the collection ontology states the position of every
    module."""
    root = document_of(index, scheme.ontology)
    modules = _modules(index, scheme)
    stated = set(scheme.modules)
    cards = []
    for name in modules:
        census = _census(index, scheme, name)
        card = _document(index, name)
        card['summary'] = first_sentence(index.headers[name]['comment'])
        card['categories'] = [{**_group_head(c), **counts} for c in _categories(scheme)
                              if (counts := _counts(census, c))['count']]
        card['classes'] = sum(len(v) for v in census['classes'].values())
        card['relations'] = len(index.defined(name)[1])
        card['individuals'] = census['placed']
        cards.append(card)
    whole = _census(index, scheme, root)
    formulations = []
    for formulation in scheme.formulations:
        found = [{**_group_head(c), 'anchors': _anchors(index, c), 'count': len(whole['classes'].get(c, ()))}
                 for c in formulation.categories]
        formulations.append({'key': formulation.key, 'label': formulation.label, 'comment': formulation.comment,
                             'categories': found, 'count': sum(entry['count'] for entry in found)})
    others = []
    for name in sorted(set(index.docs) - index.references - set(modules) - {root}):
        other = _document(index, name)
        other['summary'] = first_sentence(index.headers[name]['comment'])
        others.append(other)
    bridges = [{**_bridge_document(name, bridge), 'summary': first_sentence(bridge.comment),
                'stated': len(bridge.stated), 'considered': len(bridge.considered)}
               for name, bridge in index.bridges.items()]
    return {'ontology': _document(index, root), 'comment': scheme.comment, 'modules': cards,
            'ordered': bool(modules) and all(index.headers[name]['iri'].rstrip('/#') in stated for name in modules),
            'formulations': formulations, 'others': others, 'bridges': bridges,
            'classes': sum(len(v) for v in whole['classes'].values()),
            'outside': len(whole['classes'].get(None, ()))}


def term_category(index, scheme: Scheme, iri: str) -> Optional[Dict[str, Any]]:
    """The category of a class, or the first category in the order of a page
    among those of the classes of an individual. None when the term reaches no
    category."""
    node = URIRef(iri)
    category = _categoriser(index, scheme)
    if node in index.classes:
        found = [category(node)]
    else:
        found = [category(cls) for cls in index.specific_types(node)]
    rank = {c.iri: position for position, c in enumerate(scheme.categories)}
    found = sorted((c for c in found if c is not None), key=lambda c: rank[c.iri])
    return _group_head(found[0]) if found else None


def _bridge_document(name: str, bridge: Bridge) -> Dict[str, Any]:
    """A bridge as ``_document`` gives a document of the index."""
    return {'name': name, 'label': bridge.label or name, 'version': bridge.version,
            'draft': 'draft' in bridge.version.lower(), 'reference': False}


def statement_anchor(statement: Statement) -> str:
    """The identifier of the row of a statement on the page of its bridge."""
    parts = (str(statement.subject).rsplit('#', 1)[-1].rsplit('/', 1)[-1], statement.name)
    return 'statement-' + '-'.join(re.sub(r'[^A-Za-z0-9]+', '-', part).strip('-') for part in parts)


def term_target(index, node: URIRef, name: str, lookup: Optional[TermLookup]) -> Dict[str, Any]:
    """Link to the indexed or hosted term, falling back to its source name and IRI."""
    ref = _ref(index, node)
    if ref['ontology']:
        return ref
    found = lookup(str(node)) if lookup else None
    if found:
        label, ontology = found
        ref.update(label=label or name, ontology=ontology, external=None)
    else:
        ref['label'] = name
    return ref


def bridge_statements(index, iri: str, lookup: Optional[TermLookup] = None) -> List[Dict[str, Any]]:
    """What the bridges of the collection state of one term, for its page: one
    row for each bridge and relation, with the targets of that relation. The
    relations that a bridge records as considered and does not state follow
    the stated ones. ``anchor`` of a target is the identifier of its row on
    the page of the bridge."""
    node = URIRef(iri)
    rows = []
    for name, bridge in index.bridges.items():
        grouped: Dict[str, List[Statement]] = defaultdict(list)
        for statement in bridge.of(node):
            grouped[statement.relation].append(statement)
        for relation in sorted(grouped, key=lambda found: (found == CONSIDERED, found)):
            rows.append({'bridge': _bridge_document(name, bridge), 'relation': relation,
                         'stated': relation != CONSIDERED,
                         'targets': [{**term_target(index, statement.target, statement.name, lookup), 'anchor': statement_anchor(statement)}
                                     for statement in grouped[relation]]})
    return rows


def _namespace(iri: str) -> str:
    """The IRI of a term without its local name."""
    return (iri.rsplit('#', 1)[0] if '#' in iri else iri.rsplit('/', 1)[0]).rstrip('/')


def _named_document(index, iri: str, document: Optional[DocumentLookup],
                    hosts: Optional[Dict[str, str]] = None, beside: str = '') -> Dict[str, Any]:
    """An ontology, or another source, that a bridge names by its IRI. It has
    a page where a document of the index or an ontology that ``document``
    finds has this IRI, and where ``hosts`` names the ontology that hosts the
    terms of this IRI. Another source is named by its IRI, a DOI as such.
    ``absent`` marks an IRI of the namespace ``beside``, the one of the bridge
    itself, that no hosted ontology has. Its last part is its name, and a
    page shows it without a link, since the link would lead to no page."""
    name = document_of(index, iri)
    if name is not None:
        return {'name': name, 'label': index.headers[name]['label'] or name, 'iri': iri, 'absent': False}
    found = document(iri) if document else None
    if found:
        return {'name': found[0], 'label': found[1] or found[0], 'iri': iri, 'absent': False}
    host = (hosts or {}).get(iri.rstrip('/#'))
    if host:
        return {'name': host, 'label': host, 'iri': iri, 'absent': False}
    if beside and iri.startswith(beside) and '/' not in iri[len(beside):].rstrip('/#'):
        return {'name': None, 'label': iri[len(beside):].rstrip('/#'), 'iri': iri, 'absent': True}
    doi = next((iri[len(prefix):] for prefix in _DOI if iri.startswith(prefix)), None)
    return {'name': None, 'label': f'doi:{doi}' if doi else iri, 'iri': iri, 'absent': False}


def bridge_view(index, name: str, lookup: Optional[TermLookup] = None,
                document: Optional[DocumentLookup] = None) -> Optional[Dict[str, Any]]:
    """The page of a bridge of the collection, or None when the index holds no
    bridge of this name: its header, the ontologies that it names as its
    source and its targets, the relations that it states and the relations
    that it records as considered, each by the label of its subject. The IRI
    of an ontology that no hosted ontology has is linked to the ontology that
    hosts the targets of that namespace. The ontologies with a page come first
    among the ontologies and the sources that a row names."""
    bridge = index.bridges.get(name)
    if bridge is None:
        return None
    beside = bridge.iri.rstrip('/#').rsplit('/', 1)[0] + '/'
    targets = {s: term_target(index, s.target, s.name, lookup) for s in bridge.statements}
    hosts: Dict[str, str] = {}
    for statement, target in sorted(targets.items(), key=lambda item: str(item[0].target)):
        if target['ontology']:
            hosts.setdefault(_namespace(str(statement.target)), target['ontology'])

    def named(iris):
        found = [_named_document(index, iri, document, hosts, beside) for iri in iris]
        return sorted(found, key=lambda doc: (doc['name'] is None, (doc['name'] or doc['label']).casefold()))

    def rows(statements):
        ordered = sorted(statements, key=lambda s: (index.sort_key(s.subject), str(s.subject), s.relation, s.name))
        return [{'anchor': statement_anchor(s), 'subject': _ref(index, s.subject), 'relation': s.relation,
                 'target': targets[s], 'rationale': s.rationale, 'sources': named(s.sources)} for s in ordered]
    return {**_bridge_document(name, bridge), 'iri': bridge.iri,
            'summary': first_sentence(bridge.comment), 'comment': bridge.comment,
            'sources': named(bridge.sources), 'targets': named(bridge.targets),
            'stated': rows(bridge.stated), 'considered': rows(bridge.considered)}
