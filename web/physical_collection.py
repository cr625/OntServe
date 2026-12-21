"""Presentation of the Physical Systems imports on the collection landing page."""

from contextlib import closing
import sqlite3
from urllib.parse import quote
from collections import defaultdict
from pathlib import Path

from rdflib import Namespace, SH, SKOS, URIRef

from web.class_hierarchy_display import local_name
from web.collection_taxonomy import _individuals, _ref, term_target

BFO = Namespace('http://purl.obolibrary.org/obo/BFO_')
PHYS = Namespace('https://ontserve.ontorealm.net/ontology/physical-systems#')

PRIMARY = (
    ('physical-core', 'Core', 'States, qualities, observations and values shared across physical systems.', ()),
    ('physical-mechanics', 'Mechanics', 'Bodies, joints, motion and mechanical constraints.',
     (('physical-manipulation', 'Manipulation'),)),
    ('physical-hardware', 'Hardware', 'Equipment, part specifications and calibration records.',
     (('physical-so101', 'SO-101'),)),
    ('physical-policy', 'Policy', 'Control policies, model architectures and training configurations.', ()),
    ('physical-case-schema', 'Case', 'Case types, components, evidence and relationships between cases.', ()),
)

LIBRARIES = (
    ('physical-part-library', 'Parts Library', 'Parts, bills of materials and specified values.'),
    ('physical-policy-library', 'Policy Library', 'Policies, checkpoints and their configurations.'),
    ('physical-case-library', 'Case Library', 'Task cases, experiment sets and reviewed recordings.'),
)

SUPPORTING = (
    ('project-vocabulary', 'Project vocabulary', ('placement-scene',)),
    ('rules', 'Rules and calibration', ('joint-range', 'grasp-occurs', 'progress', 'approach-before-closure', 'guard-rules')),
    ('experiments', 'Experiments and recordings', ('physical-cases', 'shelf-cases', 'imperio-case-reviews',
                                                    'guard-cases', 'guard-cases-v2')),
)


def class_source_relationships(index, cls, lookup):
    """Read each provenance or mapping annotation on this class from the collection RDF."""
    adapted_from = URIRef('https://spec.industrialontologies.org/ontology/annotation/adaptedFrom')
    groups = []
    for predicate, label in ((adapted_from, 'Adapted from'), (SKOS.relatedMatch, 'Related match')):
        targets = []
        for obj in sorted(index.g.objects(cls, predicate), key=str):
            if isinstance(obj, URIRef):
                name = index.g.namespace_manager.normalizeUri(obj)
                target = term_target(index, obj, name, lookup)
                target['source_name'] = name.strip('<>')
                targets.append(target)
            else:
                targets.append({'source_name': str(obj)})
        if targets:
            groups.append({'key': local_name(predicate), 'label': label, 'targets': targets})
    return groups


def module_sections(modules):
    """Place every imported module once, including imports added after the layout was defined."""
    remaining = {module['name']: module for module in modules}
    primary = []
    for name, title, description, extensions in PRIMARY:
        if name in remaining:
            card = remaining.pop(name)
            children = [dict(remaining.pop(slug), title=label) for slug, label in extensions if slug in remaining]
            primary.append(dict(card, title=title, description=description, extensions=children))
    libraries = [dict(remaining.pop(name), title=title, description=description)
                 for name, title, description in LIBRARIES if name in remaining]
    supporting = []
    for key, title, names in SUPPORTING:
        items = [remaining.pop(name) for name in names if name in remaining]
        if items:
            supporting.append({'key': key, 'title': title, 'items': items})
    if remaining:
        supporting.append({'key': 'additional', 'title': 'Additional imports', 'items': list(remaining.values())})
    return {'primary': primary, 'libraries': libraries, 'supporting': supporting}


def reviewed_case_url(catalog, iri, reader_origin=''):
    """Link to a case in the active authenticated snapshot, resolving current on every call.

    The existing collection and entity routes still pass the former catalog arguments.
    """
    from flask import current_app
    from web.physical_case_reader import DEFAULT

    snapshot = Path(current_app.config.get("PHYSICAL_CASE_SNAPSHOT", DEFAULT))
    if not iri or not snapshot.is_file():
        return None
    try:
        url = snapshot.resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(url, uri=True)) as db:
            is_case = db.execute("SELECT 1 FROM individuals WHERE iri=? AND is_case=1", (str(iri),)).fetchone()
    except (OSError, sqlite3.Error):
        return None
    if is_case:
        return "/collections/physical-systems/cases/records?iri=" + quote(str(iri), safe="")
    return None


def bfo_overview(index, modules, sections, topic=None, *, include_individuals=True):
    """Show named subclass paths from BFO entity to the collection's own classes."""
    root = BFO['0000001']
    names = tuple(module['name'] for module in modules)
    key = ('physical BFO overview', names, topic, include_individuals)
    if key in index.derived:
        return index.derived[key]
    defined = set().union(*(index.defined(name)[0] for name in names))
    if topic:
        topic_classes = index.defined(topic)[0]
        defined = {cls for cls in defined if index.ancestors([cls]) & topic_classes}
    documents = defaultdict(list)
    if include_individuals:
        for name in names:
            for member in index.doc_members.get(name, ()):
                documents[member].append(name)

    by_type = defaultdict(lambda: defaultdict(set))
    unplaced = defaultdict(list)
    placed = set()
    validation_shapes = set()
    types = {member: index.specific_types(member) for member in documents}
    candidates = defined.union(*types.values())
    anchored = {cls for cls in candidates if root in index.ancestors([cls])}
    relevant = index.ancestors(anchored)
    if root not in relevant:
        return None

    for member, sources in documents.items():
        classes = types[member] & anchored
        if classes:
            placed.add(member)
        elif index.types[member] and index.types[member] <= {SH.NodeShape, SH.PropertyShape}:
            validation_shapes.add(member)
        for name in sources:
            if not classes and member not in validation_shapes:
                unplaced[name].append(member)
            for cls in classes:
                by_type[cls][name].add(member)

    # Open the two Hardware paths on arrival and show their parallel BFO branches.
    examples = {PHYS.Servo, PHYS.PartSpecification} & defined
    focus = index.ancestors(examples | ({BFO['0000020'], BFO['0000015']} & relevant))
    titles = {module['name']: module.get('label', module['name']) for module in modules}
    titles.update({source['name']: source['title'] for module in sections['primary']
                   for source in [module, *module['extensions']]})
    titles.update({lib['name']: lib['title'] for lib in sections['libraries']})
    titles.update({'bfo-2020': 'BFO', 'iof-core-202603': 'IOF'})

    def node(cls, seen):
        term = _ref(index, cls)
        children = sorted((index.children.get(cls, set()) & relevant) - seen - {cls}, key=index.sort_key)
        preferred = [child for child in children if child in focus]
        # Peers share the same parent. A disclosure keeps long sibling lists out
        # of the opening view, without changing their depth or parentage.
        primary = preferred or children
        others = [child for child in children if child not in primary]
        sources = by_type.get(cls, {})
        declarations = [{'name': name, 'title': titles[name], **_individuals(index, sources[name])}
                        for name in names if name in sources]
        return {
            'sources': declarations, 'individuals': len(set().union(*sources.values())),
            'term': term, 'source': titles.get(term['ontology'], term['ontology']),
            'open': bool(preferred) or cls == root,
            'children': [node(child, seen | {cls}) for child in primary],
            'more': [node(child, seen | {cls}) for child in others],
        }

    tree = node(root, set())
    validation_classes = []
    if validation_shapes:
        from web.physical_validation import validation_index
        targets, commands = validation_index(index)
        validation_classes = [_ref(index, cls) for cls in sorted((targets.keys() | commands.keys()) & defined,
                                                                   key=index.sort_key)]
    outside = []
    for name in names:
        if name in unplaced:
            members = unplaced[name]
            kinds = {kind for member in members for kind in index.types[member]}
            labels = sorted(index.label(kind) for kind in kinds)
            outside.append({'name': name, 'title': titles[name], 'count': len(members), 'types': labels})
    tree['coverage'] = {
        'classes': len(defined & anchored), 'individuals': len(placed),
        'placed_shape_count': len(placed.intersection(index.instances.get(SH.NodeShape, set()) |
                                                      index.instances.get(SH.PropertyShape, set()))),
        'validation_count': len(validation_shapes), 'validation_classes': validation_classes,
        'unplaced_count': len(documents) - len(placed) - len(validation_shapes), 'unplaced_sources': outside,
        'unplaced_classes': [_ref(index, cls) for cls in sorted(defined - anchored, key=index.sort_key)],
    }
    index.derived[key] = tree
    return tree


def bfo_graph(index, hierarchy, source_tags):
    """Deduplicate class cards by IRI while retaining each displayed subclass edge."""
    from web.collection_graph import definition_source_tags

    cards = {}

    def visit(branch, depth):
        term = branch['term']
        iri = term['iri']
        children = branch['children'] + branch['more']
        if iri not in cards:
            cards[iri] = {
                'term': term, 'source': branch['source'], 'children': set(), 'depth': depth,
                'individuals': branch['individuals'],
                'tags': definition_source_tags(index, URIRef(iri), source_tags),
            }
        card = cards[iri]
        card['depth'] = max(depth, card['depth'])
        card['children'].update(child['term']['iri'] for child in children)
        for child in children:
            visit(child, depth + 1)

    visit(hierarchy, 0)
    for card in cards.values():
        card['children'] = sorted(card['children'], key=lambda iri: (cards[iri]['term']['label'], iri))
    root = hierarchy['term']['iri']
    examples = [str(iri) for iri in (PHYS.Servo, PHYS.PartSpecification) if str(iri) in cards]
    return {
        'root': root, 'examples': examples,
        'cards': sorted(cards.values(), key=lambda c: (c['term']['label'].casefold(), c['term']['iri'])),
    }
