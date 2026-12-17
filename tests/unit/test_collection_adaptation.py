"""Unit tests for web.collection_adaptation, which builds the adaptation page of
a case from an RDF index without a database.

The tests use the collection ``nested`` of test_collection_cases with a scheme
of the adaptation. Its case Omega task has the cases Alpha pickup, Beta
closure and Gamma approach below it. The case base states three reuse scopes
in one order, Task, Design and Unit, and the scope of each task, record, rule
and assessment of these cases, apart from the assessment of the case Gamma
approach, which states none. The scheme has the groups Tasks and Rules, each
with a replacement relation, the groups Records and Assessments without one,
and the group Unit cases of the kind case.
"""

import logging

import pytest
from rdflib import Graph, Literal, OWL, RDF, RDFS, URIRef

import web.collection_adaptation as ca
from tests.unit.test_collection_cases import (
    B, COLLECTION, HEADER, NESTED, NESTED_BANK, NESTED_SCHEMA, T, collection, key)
from web.collection_adaptation import ADAPT, APPLIES, PLACEHOLDER, UNSTATED, adaptation, adaptation_view
from web.collection_cases import Step, declarations

ADAPTING = HEADER + ' ;\n    c:caseAdaptation c:case-adaptation'
SCOPE_TERMS = '''
    t:Scope a owl:Class ; rdfs:label "reuse scope" ; rdfs:subClassOf ref:Content .
    t:scope a owl:ObjectProperty ; rdfs:label "has reuse scope" .
    t:wider a owl:ObjectProperty ; rdfs:label "has next wider scope" .
    t:adapts a owl:ObjectProperty ; rdfs:label "adapts case" ; rdfs:subPropertyOf t:derivedFrom .
    t:revisionOf a owl:ObjectProperty ; rdfs:label "revision of" .
'''
SCOPES = '''
    b:scope-task a owl:NamedIndividual, t:Scope ; rdfs:label "Task" ; rdfs:comment "The same task. More." .
    b:scope-design a owl:NamedIndividual, t:Scope ; rdfs:label "Design" ; rdfs:comment "The same design." ;
        t:wider b:scope-task .
    b:scope-unit a owl:NamedIndividual, t:Scope ; rdfs:label "Unit" ; rdfs:comment "The same unit." ;
        t:wider b:scope-design .
    b:task-20 t:scope b:scope-task .
    b:task-10 t:scope b:scope-design .
    b:task-2 t:scope b:scope-task .
    b:rec-a t:scope b:scope-design .
    b:rec-b t:scope b:scope-design .
    b:rec-c t:scope b:scope-design .
    b:rec-d t:scope b:scope-unit .
    b:rec-e t:scope b:scope-task .
    b:r1 t:scope b:scope-unit ; rdfs:comment "The grasp rule of the unit. A second sentence." .
    b:r2 t:scope b:scope-design .
    b:as-a1 t:scope b:scope-unit .
    b:as-a2 t:scope b:scope-design .
    b:as-b t:scope b:scope-unit .
'''


def group(name, key, position, label, paths, extra=''):
    listed = ', '.join(f'"{path}"' for path in paths)
    return f'''
    c:{name} a skos:Concept ; skos:topConceptOf c:case-adaptation ; skos:notation "{key}" ;
        c:categoryOrder {position} ; rdfs:label "{label}"@en ; rdfs:comment "The {label.lower()} of a case."@en ;
        c:partPath {listed} ; c:adaptationNote "An adapted case has {label.lower()} of its own."@en{extra} .'''


SCHEME = '''
    c:case-adaptation a skos:ConceptScheme ; rdfs:label "Adaptation of an example case"@en ;
        rdfs:comment "A component states its reuse scope."@en ;
        c:scopeRelation t:scope ; c:scopeOrder t:wider ; c:adaptationRelation t:adapts .'''
GROUPS = ''.join([
    group('assessments-group', 'assessments', 4, 'Assessments', [T + 'hasAssessment']),
    group('tasks-group', 'tasks', 1, 'Tasks', [T + 'hasTask'], ' ; c:replacementRelation t:derivedFrom'),
    group('rules-group', 'rules', 2, 'Rules', [f'{T}hasAssessment {T}appliesRule'],
          ' ; c:replacementRelation t:revisionOf'),
    group('records-group', 'records', 3, 'Run records', [T + 'hasRecord']),
    group('units-group', 'units', 5, 'Unit cases', [T + 'hasSubCase'], ' ; c:partValue "case"'),
])
DESIGN, UNIT, TASK = (key('scope-' + name) for name in ('design', 'unit', 'task'))
EX = PLACEHOLDER


def adapting(declared=NESTED + SCHEME + GROUPS, header=ADAPTING, bank=NESTED_BANK + SCOPES):
    return collection(declared, header=header, bank=bank, schema=NESTED_SCHEMA + SCOPE_TERMS)


@pytest.fixture(scope='module')
def index():
    return adapting()


@pytest.fixture(scope='module')
def cases(index):
    return declarations(index, COLLECTION)


@pytest.fixture(scope='module')
def declared(index, cases):
    return adaptation(index, cases)


def view_of(index, cases, declared, case, scope=None):
    return adaptation_view(index, cases, declared, key(case), scope)


def group_of(view, name):
    return next(entry for entry in view['groups'] if entry['key'] == name)


def statuses(view):
    """Each component of a view with its status, by group."""
    return {entry['key']: [(row['key'].split('.')[1], row['status']) for row in entry['components']]
            for entry in view['groups']}


def parsed(view):
    return Graph().parse(data=view['draft'], format='turtle')


def b(name):
    return URIRef(B + name)


def t(name):
    return URIRef(T + name)


def ex(name):
    return URIRef(EX + name)


# --- Declarations ---

def test_source_case_links_follow_the_declared_adaptation_relation(index, declared):
    case, root, immediate = (URIRef(B + name) for name in ("gamma", "omega", "alpha"))
    index.g.add((case, URIRef(declared.relation), root))
    index.g.add((case, URIRef(declared.relation), immediate))
    assert {row["iri"] for row in ca.adaptation_sources(index, declared, case)} == {str(root), str(immediate)}
    assert ca.adaptation_sources(index, declared, root) == []
    assert ca.adaptation_sources(index, None, case) == []


def test_the_scheme_with_its_relations_and_its_groups_in_their_order(declared):
    assert (declared.label, declared.comment) == ('Adaptation of an example case',
                                                  'A component states its reuse scope.')
    assert (declared.ontology, declared.iri) == (COLLECTION, COLLECTION + '#case-adaptation')
    assert (declared.scope_relation, declared.scope_order, declared.relation) == (T + 'scope', T + 'wider',
                                                                                  T + 'adapts')
    assert [g.key for g in declared.groups] == ['tasks', 'rules', 'records', 'assessments', 'units']
    assert [g.kind for g in declared.groups] == ['individual'] * 4 + ['case']
    rules = declared.groups[1]
    assert (rules.label, rules.comment, rules.note) == ('Rules', 'The rules of a case.',
                                                        'An adapted case has rules of its own.')
    assert rules.paths == ((Step(T + 'hasAssessment', False), Step(T + 'appliesRule', False)),)
    assert [g.replacement for g in declared.groups] == [T + 'derivedFrom', T + 'revisionOf', None, None, None]


def test_the_adaptation_is_read_once_per_index(index, cases, declared):
    assert adaptation(index, cases) is declared


def test_no_adaptation_without_case_declarations_or_without_a_scheme(index):
    assert adaptation(index, None) is None
    assert adaptation(None, None) is None
    built = adapting(header=HEADER)
    assert adaptation(built, declarations(built, COLLECTION)) is None


@pytest.mark.parametrize('name', ['scopeRelation', 'scopeOrder', 'adaptationRelation'])
def test_no_adaptation_without_one_of_the_three_relations(caplog, name):
    relations = {'scopeRelation': 't:scope', 'scopeOrder': 't:wider', 'adaptationRelation': 't:adapts'}
    scheme = SCHEME.replace(f' c:{name} {relations[name]} ;', '').replace(f' ; c:{name} {relations[name]} .', ' .')
    assert name not in scheme
    built = adapting(NESTED + scheme + GROUPS)
    with caplog.at_level(logging.WARNING, logger='web.collection_adaptation'):
        assert adaptation(built, declarations(built, COLLECTION)) is None
    assert f'states no {name}' in caplog.text


def test_an_unreadable_group_is_left_out_with_a_warning(caplog):
    extra = ''.join([
        group('upper', 'Upper', 6, 'Upper', [T + 'hasTask']),
        group('again', 'tasks', 7, 'Tasks again', [T + 'hasTask']),
        group('odd', 'odd', 8, 'Odd', [T + 'hasTask'], ' ; c:partValue "colour"'),
        group('pathless', 'pathless', 9, 'Pathless', ['no path']),
    ])
    built = adapting(NESTED + SCHEME + GROUPS + extra)
    with caplog.at_level(logging.WARNING, logger='web.collection_adaptation'):
        found = adaptation(built, declarations(built, COLLECTION))
    assert [g.key for g in found.groups] == ['tasks', 'rules', 'records', 'assessments', 'units']
    for reason in ("its key 'Upper' is not a key of a group", "an earlier group has the key 'tasks'",
                   "its kind 'colour' is not individual or case", 'it has no readable path',
                   "'no path', which is no path"):
        assert reason in caplog.text, reason


def test_no_adaptation_without_a_group_of_the_kind_individual(caplog):
    only = group('units-group', 'units', 5, 'Unit cases', [T + 'hasSubCase'], ' ; c:partValue "case"')
    built = adapting(NESTED + SCHEME + only)
    with caplog.at_level(logging.WARNING, logger='web.collection_adaptation'):
        assert adaptation(built, declarations(built, COLLECTION)) is None
    assert 'no readable group of the kind individual' in caplog.text


def test_a_group_without_a_notation_has_the_fragment_of_its_iri_as_its_key():
    plain = '''
    c:runs a skos:Concept ; skos:topConceptOf c:case-adaptation ; rdfs:label "Run records"@en ;
        c:partPath "https://example.org/cases/terms#hasRecord" ; c:replacementRelation t:revisionOf .
    c:case-adaptation skos:hasTopConcept c:tasks-group .'''
    tasks = group('tasks-group', 'tasks', 1, 'Tasks', [T + 'hasTask']).replace(
        ' skos:topConceptOf c:case-adaptation ;', '')
    built = adapting(NESTED + SCHEME + tasks + plain)
    found = adaptation(built, declarations(built, COLLECTION))
    # A group that the scheme names with skos:hasTopConcept is read as well, and a group without a
    # position follows the groups with one
    assert [(g.key, g.note, g.replacement) for g in found.groups] == [
        ('tasks', 'An adapted case has tasks of its own.', None), ('runs', '', T + 'revisionOf')]


# --- Scopes ---

def test_the_scopes_from_the_widest_to_the_narrowest(index, cases, declared):
    view = view_of(index, cases, declared, 'omega')
    assert [(s['key'], s['label'], s['depth']) for s in view['scopes']] == [
        (TASK, 'Task', 0), (DESIGN, 'Design', 1), (UNIT, 'Unit', 2)]
    assert view['scopes'][0]['comment'] == 'The same task. More.'
    assert view['scopes'][1]['term']['fragment'] == 'scope-design'
    assert view['chosen'] is None and not any(s['selected'] for s in view['scopes'])


def test_each_scope_counts_the_components_that_state_it_and_those_that_apply(index, cases, declared):
    view = view_of(index, cases, declared, 'omega')
    # Of the thirteen components one states no scope. Two state the scope Task, six the scope
    # Design and four the scope Unit, and a component applies for its scope and each narrower one.
    assert view['total'] == 13
    assert [(s['label'], s['stated'], s['applies']) for s in view['scopes']] == [
        ('Task', 2, 2), ('Design', 6, 8), ('Unit', 4, 12)]


def test_two_next_wider_scopes_and_a_cycle_of_the_order(caplog):
    extra = '''
    b:scope-task t:wider b:scope-unit .
    b:scope-unit t:wider b:scope-task .
    b:scope-odd a owl:NamedIndividual, t:Scope ; rdfs:label "Odd" ; t:wider b:scope-odd .
    b:task-20 t:scope b:scope-odd .
'''
    built = adapting(bank=NESTED_BANK + SCOPES + extra)
    stated = declarations(built, COLLECTION)
    with caplog.at_level(logging.WARNING, logger='web.collection_adaptation'):
        scopes = ca._scopes(built, adaptation(built, stated))
    assert 'names 2 next wider scopes' in caplog.text
    # Of two next wider scopes the first in the order of the IRIs counts, and a chain ends before
    # the scope from which it started. A scope that names itself has no wider scope.
    assert scopes.wider[b('scope-unit')] == (b('scope-design'), b('scope-task'))
    assert scopes.wider[b('scope-task')] == (b('scope-unit'), b('scope-design'))
    assert scopes.wider[b('scope-design')] == (b('scope-task'), b('scope-unit'))
    assert scopes.wider[b('scope-odd')] == ()
    # A component with two scopes applies where each of them is the chosen scope or a wider one
    assert scopes.status(b('task-20'), b('scope-odd')) == ADAPT
    assert scopes.status(b('task-10'), b('scope-task')) == APPLIES
    assert scopes.status(b('as-c'), b('scope-task')) == UNSTATED


def test_two_scopes_with_one_key_have_their_iris_as_keys():
    other = 'https://example.org/cases/other#scope-task'
    extra = f'''
    <{other}> a owl:NamedIndividual, t:Scope ; rdfs:label "Task of another base" .
    b:task-20 t:scope <{other}> .
'''
    built = adapting(bank=NESTED_BANK + SCOPES + extra)
    stated = declarations(built, COLLECTION)
    scopes = ca._scopes(built, adaptation(built, stated))
    assert scopes.key_of[b('scope-task')] == B + 'scope-task' and scopes.key_of[URIRef(other)] == other
    assert scopes.key_of[b('scope-design')] == DESIGN
    assert adaptation_view(built, stated, adaptation(built, stated), key('omega'), other)['chosen']['label'] == (
        'Task of another base')


# --- Cases and components ---

def test_the_cases_of_a_page_are_the_case_and_the_cases_below_it(index, cases, declared):
    view = view_of(index, cases, declared, 'omega')
    assert [(m['key'], m['depth'], m['components']) for m in view['members']] == [
        (key('omega'), 0, 2), (key('gamma'), 1, 4), (key('alpha'), 1, 6), (key('beta'), 1, 4)]
    assert view['below'] == 3 and view['case_label'] == 'Omega task' and view['summary'] == 'The whole task.'
    assert view['listings'] == [{'key': 'units', 'label': 'Unit cases',
                                 'note': 'An adapted case has unit cases of its own.'}]
    assert all(m['needs'] is None and (m['applies'], m['adapt'], m['unstated']) == (0, 0, 0)
               for m in view['members'])
    alone = view_of(index, cases, declared, 'alpha')
    assert [(m['key'], m['depth']) for m in alone['members']] == [(key('alpha'), 0)]
    assert alone['below'] == 0 and alone['within'][0]['key'] == key('omega')


def test_a_component_is_listed_once_in_its_group_with_the_cases_that_have_it(index, cases, declared):
    view = view_of(index, cases, declared, 'omega')
    assert [g['key'] for g in view['groups']] == ['tasks', 'rules', 'records', 'assessments']
    assert {name: [row for row, _ in rows] for name, rows in statuses(view).items()} == {
        'tasks': ['task-2', 'task-10', 'task-20'],
        'rules': ['r1', 'r2'],
        'records': ['rec-a', 'rec-b', 'rec-d', 'rec-c'],
        'assessments': ['as-a1', 'as-a2', 'as-b', 'as-c'],
    }
    task = group_of(view, 'tasks')['components'][1]
    assert [entry['key'] for entry in task['cases']] == [key('alpha'), key('beta')]
    assert task['term']['label'] == 'Task 10: lift the brick' and task['classes'][0]['label'] == 'task'
    assert [(s['key'], s['label']) for s in task['scopes']] == [(DESIGN, 'Design')]
    assert (task['status'], task['replaced']) == (None, False)
    rule = group_of(view, 'rules')['components'][0]
    assert rule['summary'] == 'The grasp rule of the unit.'
    assert [entry['key'] for entry in rule['cases']] == [key('alpha'), key('beta')]
    assert group_of(view, 'assessments')['components'][3]['scopes'] == []
    assert group_of(view, 'rules')['replacement']['label'] == 'revision of'
    assert group_of(view, 'records')['replacement'] is None
    assert group_of(view, 'records')['note'] == 'An adapted case has run records of its own.'


def test_a_component_belongs_to_the_first_group_that_gives_it():
    both = group('first-group', 'first', 0, 'First', [f'{T}hasAssessment {T}appliesRule', T + 'hasTask'])
    built = adapting(NESTED + SCHEME + GROUPS + both)
    stated = declarations(built, COLLECTION)
    view = adaptation_view(built, stated, adaptation(built, stated), key('omega'))
    assert [(g['key'], len(g['components'])) for g in view['groups']] == [
        ('first', 5), ('records', 4), ('assessments', 4)]


def test_the_values_of_the_case_in_the_fields_of_the_finder():
    finder = '''
    c:design-facet c:facetFinder 1 .
    c:task-facet c:facetFinder 2 .
'''
    built = adapting(NESTED + SCHEME + GROUPS + finder)
    stated = declarations(built, COLLECTION)
    view = adaptation_view(built, stated, adaptation(built, stated), key('omega'))
    assert [(v['key'], v['label'], [(e['label'], e['params']) for e in v['values']]) for v in view['values']] == [
        ('design', 'Design', [('arm', {'design': 'Arm'})]),
        ('task', 'Task', [('Task 20: move the brick', {'task': key('task-20')})])]


def test_an_unknown_case_and_an_unknown_scope_give_no_view(index, cases, declared):
    assert view_of(index, cases, declared, 'nobody') is None
    assert view_of(index, cases, declared, 'task-20') is None     # a term that is no case
    assert view_of(index, cases, declared, 'omega', key('scope-nothing')) is None
    assert view_of(index, cases, declared, 'omega', 'scope-design') is None
    assert view_of(index, cases, declared, 'omega', '')['chosen'] is None


# --- Status ---

def test_the_status_of_each_component_for_a_chosen_scope(index, cases, declared):
    view = view_of(index, cases, declared, 'omega', DESIGN)
    assert view['chosen'] == {'key': DESIGN, 'label': 'Design', 'term': view['scopes'][1]['term']}
    assert [s['selected'] for s in view['scopes']] == [False, True, False]
    assert statuses(view) == {
        'tasks': [('task-2', APPLIES), ('task-10', APPLIES), ('task-20', APPLIES)],
        'rules': [('r1', ADAPT), ('r2', APPLIES)],
        'records': [('rec-a', APPLIES), ('rec-b', APPLIES), ('rec-d', ADAPT), ('rec-c', APPLIES)],
        'assessments': [('as-a1', ADAPT), ('as-a2', APPLIES), ('as-b', ADAPT), ('as-c', UNSTATED)],
    }
    assert (view['total'], view['applies'], view['adapt'], view['unstated']) == (13, 8, 4, 1)
    assert [(g['key'], g['applies'], g['adapt'], g['unstated']) for g in view['groups']] == [
        ('tasks', 3, 0, 0), ('rules', 1, 1, 0), ('records', 3, 1, 0), ('assessments', 1, 2, 1)]
    # The draft has a new node for a component of a group with a replacement relation alone
    assert [row['key'] for g in view['groups'] for row in g['components'] if row['replaced']] == [key('r1')]
    assert (view['replaced'], view['adapted']) == (1, 4)


def test_a_case_needs_an_adapted_case_where_a_component_or_a_case_below_does_not_apply(index, cases, declared):
    view = view_of(index, cases, declared, 'omega', UNIT)
    assert [(m['key'], m['needs'], m['applies'], m['adapt'], m['unstated']) for m in view['members']] == [
        (key('omega'), True, 2, 0, 0), (key('gamma'), True, 3, 0, 1),
        (key('alpha'), False, 6, 0, 0), (key('beta'), False, 4, 0, 0)]
    assert (view['replaced'], view['adapted']) == (0, 2)
    narrow = view_of(index, cases, declared, 'omega', TASK)
    assert [m['needs'] for m in narrow['members']] == [True, True, True, True]
    assert (narrow['applies'], narrow['adapt'], narrow['unstated']) == (2, 10, 1)


def test_a_case_whose_components_apply_has_no_draft(index, cases, declared):
    view = view_of(index, cases, declared, 'epsilon', TASK)
    # The task of the case is a blank node, which is no component
    assert statuses(view) == {'records': [('rec-e', APPLIES)]}
    assert [m['needs'] for m in view['members']] == [False]
    assert view['draft'] is None and (view['replaced'], view['adapted']) == (0, 0)
    assert view_of(index, cases, declared, 'alpha', UNIT)['draft'] is None
    assert view_of(index, cases, declared, 'omega')['draft'] is None


# --- Draft ---

def test_the_draft_states_a_node_for_each_case_and_each_replaced_component(index, cases, declared):
    view = view_of(index, cases, declared, 'omega', DESIGN)
    graph = parsed(view)
    new = {ex(name + '-adapted') for name in ('omega', 'gamma', 'alpha', 'beta', 'r1')}
    assert set(graph.subjects()) == new
    assert {subject for subject in graph.subjects(RDF.type, OWL.NamedIndividual)} == new
    # A new node has the asserted classes and the label of its source
    assert set(graph.objects(ex('alpha-adapted'), RDF.type)) == {OWL.NamedIndividual, t('ShelfCase')}
    assert set(graph.objects(ex('r1-adapted'), RDF.type)) == {OWL.NamedIndividual, t('Rule')}
    assert graph.value(ex('omega-adapted'), RDFS.label) == Literal('Omega task, adapted', lang='en')
    # The node of a case names its source with the adaptation relation and with the relation
    # that the adaptation relation states as its superproperty
    for name in ('omega', 'gamma', 'alpha', 'beta'):
        assert set(graph.predicates(ex(name + '-adapted'), b(name))) == {t('adapts'), t('derivedFrom')}
    # The node of a component states the scope of its source and the replacement relation
    assert set(graph.predicate_objects(ex('r1-adapted'))) == {
        (RDF.type, OWL.NamedIndividual), (RDF.type, t('Rule')),
        (RDFS.label, Literal('Grasp rule, adapted', lang='en')),
        (t('scope'), b('scope-unit')), (t('revisionOf'), b('r1'))}


def test_the_draft_restates_the_statements_of_the_groups(index, cases, declared):
    graph = parsed(view_of(index, cases, declared, 'omega', DESIGN))

    def restated(name):
        return {(p, o) for p, o in graph.predicate_objects(ex(name + '-adapted'))
                if p not in (RDF.type, RDFS.label, t('adapts'), t('derivedFrom'))}

    # A component that applies is named, each case below has its new node, and the run record of
    # the unit scope has neither a statement nor a node
    assert restated('omega') == {(t('hasTask'), b('task-20')), (t('hasSubCase'), ex('alpha-adapted')),
                                 (t('hasSubCase'), ex('beta-adapted')), (t('hasSubCase'), ex('gamma-adapted'))}
    assert restated('alpha') == {(t('hasTask'), b('task-10')), (t('hasRecord'), b('rec-a')),
                                 (t('hasAssessment'), b('as-a2'))}
    assert restated('beta') == {(t('hasTask'), b('task-10')), (t('hasRecord'), b('rec-b'))}
    assert restated('gamma') == {(t('hasTask'), b('task-2')), (t('hasRecord'), b('rec-c'))}
    # No node is in the place of an assessment, so no node restates applies rule
    assert not set(graph.subject_objects(t('appliesRule')))


def test_the_draft_names_a_case_below_that_applies_as_it_is(index, cases, declared):
    graph = parsed(view_of(index, cases, declared, 'omega', UNIT))
    assert set(graph.subjects()) == {ex('omega-adapted'), ex('gamma-adapted')}
    assert set(graph.objects(ex('omega-adapted'), t('hasSubCase'))) == {b('alpha'), b('beta'), ex('gamma-adapted')}
    assert set(graph.objects(ex('omega-adapted'), t('hasRecord'))) == {b('rec-d')}


def test_a_replaced_component_restates_what_its_source_names_over_a_path():
    # The rules of an assessment are given by a path of two relations. With a replacement relation
    # for the assessments, the node of an assessment names the node of its rule.
    replaced = ''.join([
        group('tasks-group', 'tasks', 1, 'Tasks', [T + 'hasTask'], ' ; c:replacementRelation t:derivedFrom'),
        group('rules-group', 'rules', 2, 'Rules', [f'{T}hasAssessment {T}appliesRule'],
              ' ; c:replacementRelation t:revisionOf'),
        group('assessments-group', 'assessments', 4, 'Assessments', [T + 'hasAssessment'],
              ' ; c:replacementRelation t:revisionOf'),
    ])
    built = adapting(NESTED + SCHEME + replaced)
    stated = declarations(built, COLLECTION)
    graph = parsed(adaptation_view(built, stated, adaptation(built, stated), key('alpha'), DESIGN))
    assert set(graph.subjects()) == {ex('alpha-adapted'), ex('r1-adapted'), ex('as-a1-adapted')}
    assert set(graph.objects(ex('alpha-adapted'), t('hasAssessment'))) == {ex('as-a1-adapted'), b('as-a2')}
    assert set(graph.objects(ex('as-a1-adapted'), t('appliesRule'))) == {ex('r1-adapted')}
    assert set(graph.objects(ex('as-a1-adapted'), t('revisionOf'))) == {b('as-a1')}


def said(text):
    """The comment lines of a draft as one text."""
    return ' '.join(line.strip()[2:] for line in text.splitlines() if line.strip().startswith('# '))


def test_the_text_of_the_draft(index, cases, declared):
    text = view_of(index, cases, declared, 'omega', DESIGN)['draft']
    lines = text.splitlines()
    assert lines[:2] == ['# Draft of an adapted case', f'# Source case: "Omega task" <{B}omega>']
    for sentence in (
            'Chosen scope: "Design". The other setup agrees with the setup of the source case down to this scope.',
            'Of the 13 components of the source case and of the 3 cases below it, 8 apply as they are and 4 do not '
            'apply. 1 component states no reuse scope.',
            'The draft has a new node in the place of 4 cases and of 1 component.',
            f'A new node is in the placeholder namespace <{EX}>.'):
        assert sentence in said(text), sentence
    # The text declares the prefixes that it uses: the prefix of the placeholder namespace, a
    # prefix of web.collection_adaptation._KNOWN and a prefix that a document of the index declares
    assert [line for line in lines if line.startswith('@prefix')] == [
        f'@prefix b: <{B}> .', f'@prefix ex: <{EX}> .', '@prefix owl: <http://www.w3.org/2002/07/owl#> .',
        '@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .', f'@prefix t: <{T}> .']
    # The node of the case has its classes, its label and its source, and under the label of each
    # group the statements that it restates or a comment line in the place of one. The cases below
    # are in the order of the case index.
    start = lines.index('ex:omega-adapted a owl:NamedIndividual, t:Case ;')
    assert lines[start:start + 16] == [
        'ex:omega-adapted a owl:NamedIndividual, t:Case ;',
        '    rdfs:label "Omega task, adapted"@en ;',
        '    t:adapts b:omega ;',
        '    t:derivedFrom b:omega ;',
        '    # Tasks',
        '    t:hasTask b:task-20 ;',
        '    # Run records',
        '    # "Delta recording" does not apply, so the draft leaves out t:hasRecord b:rec-d. An adapted case',
        '    # has run records of its own.',
        '    # Unit cases',
        '    t:hasSubCase ex:gamma-adapted ;',
        '    t:hasSubCase ex:alpha-adapted ;',
        '    t:hasSubCase ex:beta-adapted ;',
        '    # Statements of the source that the draft does not restate have these relations: t:derivedFrom,',
        '    # t:design.',
        '    .']
    # A component without a stated scope has a comment line without the note of its group
    assert ('"Gamma withdrawal check" states no reuse scope, so the draft leaves out t:hasAssessment b:as-c. '
            'Statements of the source') in said(text)
    # The node of a component has the scope of its source, its source and the note of its group
    rule = lines.index('ex:r1-adapted a owl:NamedIndividual, t:Rule ;')
    assert lines[rule:] == [
        'ex:r1-adapted a owl:NamedIndividual, t:Rule ;',
        '    rdfs:label "Grasp rule, adapted"@en ;',
        '    t:scope b:scope-unit ;',
        '    t:revisionOf b:r1 ;',
        '    # An adapted case has rules of its own.',
        '    .']
    assert all(len(line) <= 100 for line in lines if line.lstrip().startswith('#'))
    # Each node ends with a line of its own, and the text ends with a line end
    assert lines.count('    .') == 5 and text.endswith('    .\n')


def test_the_summary_of_a_draft_counts_one_component_in_the_singular(index, cases, declared):
    text = view_of(index, cases, declared, 'gamma', TASK)['draft']
    assert ('Of the 4 components of the source case, 1 applies as it is and 2 do not apply. 1 component states no '
            'reuse scope. The draft has a new node in the place of 1 case and of 1 component.') in said(text)
    built = adapting(bank=NESTED_BANK + SCOPES + '\n    b:r1 t:scope b:scope-task .\n')
    stated = declarations(built, COLLECTION)
    # The grasp rule states two scopes, of which the scope Unit is narrower than the chosen scope
    text = adaptation_view(built, stated, adaptation(built, stated), key('beta'), DESIGN)['draft']
    assert 'Of the 4 components of the source case, 2 apply as they are and 2 do not apply. The draft' in said(text)
    assert '    t:scope b:scope-task ;\n    t:scope b:scope-unit ;\n    t:revisionOf b:r1 ;' in text


def test_a_label_with_a_line_break_or_a_quotation_mark_stays_within_its_line():
    extra = '''
    b:rec-d rdfs:label """Delta
ex:injected a owl:Thing .""" .
    b:omega rdfs:label """Omega "whole"
task""" .
'''
    bank = (NESTED_BANK + SCOPES + extra).replace('rdfs:label "Delta recording" ;', '').replace(
        'rdfs:label "Omega task" ;', '')
    built = adapting(bank=bank)
    stated = declarations(built, COLLECTION)
    view = adaptation_view(built, stated, adaptation(built, stated), key('omega'), DESIGN)
    graph = parsed(view)
    assert ex('injected') not in set(graph.subjects())
    assert graph.value(ex('omega-adapted'), RDFS.label) == Literal('Omega "whole" task, adapted', lang='en')
    assert '"Delta ex:injected a owl:Thing ." does not apply, so the draft leaves out' in said(view['draft'])
    assert '# Source case: "Omega "whole" task" <' in view['draft']


def test_two_sources_with_one_fragment_have_two_names():
    other = 'https://example.org/cases/other#'
    extra = f'''
    @prefix ex: <{other}> .
    ex:r1 a owl:NamedIndividual, t:Rule ; rdfs:label "Other grasp rule" ; t:scope b:scope-unit .
    b:as-a2 t:appliesRule ex:r1 .
    <{other}r.2> a owl:NamedIndividual, t:Rule ; rdfs:label "Dotted rule" ; t:scope b:scope-unit .
    b:as-a2 t:appliesRule <{other}r.2> .
'''
    built = adapting(bank=NESTED_BANK + SCOPES + extra)
    stated = declarations(built, COLLECTION)
    view = adaptation_view(built, stated, adaptation(built, stated), key('alpha'), DESIGN)
    graph = parsed(view)
    # Both rules with the fragment r1 have the key cases-bank.r1, so the second name has a number
    assert set(graph.subject_objects(t('revisionOf'))) == {
        (ex('r.2-adapted'), URIRef(other + 'r.2')), (ex('cases-bank.r1-adapted'), b('r1')),
        (ex('cases-bank.r1-adapted-2'), URIRef(other + 'r1'))}
    # The prefix ex is the prefix of the placeholder namespace, so a term of the namespace for
    # which a document declares that prefix is written with its IRI
    lines = view['draft'].splitlines()
    assert f'@prefix ex: <{EX}> .' in lines and not any(other in line for line in lines if line.startswith('@'))
    assert f'    t:revisionOf <{other}r1> ;' in lines and 'ex:r.2-adapted a owl:NamedIndividual, t:Rule ;' in lines
