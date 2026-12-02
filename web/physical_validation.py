"""Validation links for Physical Systems class pages, read independently of OWL placement."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from rdflib import Graph, RDF, RDFS, SH, URIRef
from rdflib.namespace import PROV

from web.case_base_display import PHYS
from web.collection_taxonomy import _ref


@lru_cache(maxsize=1)
def _shape_files():
    """Index the bundled executable definitions by the checksum in the hosted provenance."""
    files = {}
    folder = Path(__file__).resolve().parents[1] / 'validation/shapes/physical-systems'
    for path in sorted(folder.glob('*.ttl')):
        content = path.read_bytes()
        files[sha256(content).hexdigest()] = (Graph().parse(data=content, format='turtle'), content)
    return files


def executable_shape(graph, shape):
    for source in graph.objects(shape, PROV.wasDerivedFrom):
        for checksum in graph.objects(source, PHYS.sha256):
            file = _shape_files().get(str(checksum))
            if file and (shape, RDF.type, SH.NodeShape) in file[0]:
                return file
    return None


def _property_checks(index, shape):
    graph = index.g
    rows = []
    for field in sorted(graph.objects(shape, SH.property), key=index.sort_key):
        path = graph.value(field, SH.path)
        if not isinstance(path, URIRef):
            continue
        required = graph.value(field, SH.hasValue)
        rows.append({'shape': _ref(index, field), 'path': 'Command value' if path == RDF.value else index.label(path),
                     'required': _ref(index, required) if isinstance(required, URIRef) else None,
                     'minimum': graph.value(field, SH.minInclusive), 'maximum': graph.value(field, SH.maxInclusive)})
    return rows


def validation_index(index):
    """Index explicit class targets and separately the checks selected by a command channel."""
    key = 'physical class validation'
    if key in index.derived:
        return index.derived[key]
    graph = index.g
    targets, commands = defaultdict(list), defaultdict(list)
    for name in sorted(set(index.docs) - index.references):
        for shape in sorted(index.doc_members[name] & index.instances.get(SH.NodeShape, set()), key=index.sort_key):
            file = executable_shape(graph, shape)
            definition = file[0] if file else graph
            checks = set(definition.objects(shape, SH.targetClass)) | set(graph.objects(shape, SH.targetClass))
            rules = sorted(graph.subjects(PHYS.usesShape, shape), key=index.sort_key)
            messages = {str(message) for constraint in (*definition.objects(shape, SH.property),
                                                         *definition.objects(shape, SH.sparql))
                        for message in definition.objects(constraint, SH.message)}
            for target in checks:
                targets[target].append({'term': _ref(index, shape), 'module': name, 'file': bool(file),
                                        'rules': [_ref(index, rule) for rule in rules],
                                        'description': index.text(shape, RDFS.comment), 'messages': sorted(messages)})
            # A channel-bound check requires this type of its focus node (sh:class).
            # Its rule and the check refer to the same observation. No global class target is implied.
            for observation in graph.objects(shape, PHYS.usesRange):
                joint = graph.value(observation, PHYS.forJoint)
                profile = graph.value(observation, PHYS.commandProfile)
                if not joint or not profile:
                    continue
                classes = {cls for rule in graph.subjects(PHYS.usesRange, observation)
                           for cls in graph.objects(rule, PHYS.commandClass)}
                for cls in classes.intersection(graph.objects(shape, SH['class'])):
                    commands[cls].append({'joint': joint, 'profile': profile, 'shape': _ref(index, shape),
                                          'channel': index.text(observation, PHYS.commandChannel),
                                          'fields': _property_checks(index, shape)})
    index.derived[key] = targets, commands
    return targets, commands


def class_validation(index, cls):
    targets, commands = validation_index(index)
    rows = []
    for target in sorted(index.ancestors([cls]), key=lambda t: (t != cls, index.sort_key(t))):
        for row in targets.get(target, ()):
            rows.append(dict(row, inherited=_ref(index, target) if target != cls else None))
    profiles = defaultdict(lambda: defaultdict(list))
    for row in commands.get(cls, ()):
        profiles[row['profile']][row['joint']].append(row)
    groups = []
    for profile in sorted(profiles, key=index.sort_key):
        joints = []
        for joint in sorted(profiles[profile], key=index.sort_key):
            checks = profiles[profile][joint]
            label = index.label(joint)
            other_channels = sorted({row['channel'] for row in checks if row['channel'] and row['channel'] != label})
            joints.append({'label': label.replace('_', ' ').capitalize(), 'channels': other_channels, 'checks': checks})
        groups.append({'profile': _ref(index, profile), 'joints': joints})
    return {'targets': rows, 'profiles': groups} if rows or groups else None
