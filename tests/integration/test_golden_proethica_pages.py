"""The ProEthica pages, rendered from the seeded fixtures and compared with stored copies.

The copies under tests/fixtures/golden/ hold the pages as they were before the taxonomy
components of the level pages became shared code (web/taxonomy_views.py). A change to a
shared component, a macro or a style hook that alters a ProEthica page fails here, with the
first differing lines in the message.

The level ontologies are seeded through the sync service from the TTL files in ontologies/,
and the intermediate-extended layer, BFO and the fixture case from tests/fixtures/level_pages/.
The comparison leaves out what a run cannot repeat: the dates of the seeded versions, the
content versions of the static files and the row ids of the database. An id follows the order
in which the application syncs the files of ontologies/ at its start, which is the order in
which the file system lists that folder.

    ONTSERVE_UPDATE_GOLDEN=1 pytest tests/integration/test_golden_proethica_pages.py

writes the copies anew. Run it only for a change that is meant to alter a ProEthica page, and
review the difference of the copies before the commit.
"""

import difflib
import os
import re
from pathlib import Path

import pytest
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / 'tests' / 'fixtures' / 'level_pages'
GOLDEN = ROOT / 'tests' / 'fixtures' / 'golden'
HTML = {'Accept': 'text/html', 'User-Agent': 'Mozilla/5.0'}
CASE = 'proethica-case-9901'

# The stored copy of each page, by file name
PAGES = {
    'collection-proethica': '/collections/proethica',
    'level-core': '/ontology/proethica-core',
    'level-intermediate': '/ontology/proethica-intermediate',
    'level-extended': '/ontology/proethica-intermediate-extended',
    'level-engineering-ethics': '/ontology/engineering-ethics',
    'schema-core': '/ontology/proethica-core?view=standard',
    'schema-intermediate': '/ontology/proethica-intermediate?view=standard',
    'case-9901': f'/ontology/{CASE}',
    'entity-core-role': '/entity/proethica-core/Role',
    'entity-intermediate-virtue-principle': '/entity/proethica-intermediate/ProfessionalVirtuePrinciple',
    'entity-cases-decision-point': '/entity/proethica-cases/DecisionPoint',
}

_DATE = re.compile(r'\b20\d\d-\d\d-\d\d(?:[ T]\d\d:\d\d(?::\d\d)?)?\b')
_ASSET = re.compile(r'(/static/[^"\'?\s]+)\?v=[0-9a-f]+')
_BLANK = re.compile(r'\n\s*\n+')
# The id of the entity in the API address of an entity page, and the id of a version in the
# buttons of a version table
_ROW_ID = re.compile(r'(/api/entity/|\b(?:viewVersion|makeVersionCurrent)\()\d+')


def normalize(html: str) -> str:
    """The page without the dates of the seeded versions, the content versions of the static
    files, the row ids of the database and the runs of blank lines that the template blocks
    leave."""
    html = _ASSET.sub(r'\1', html)
    html = _DATE.sub('DATE', html)
    html = _ROW_ID.sub(r'\1ID', html)
    html = '\n'.join(line.rstrip() for line in html.splitlines())
    return _BLANK.sub('\n', html).strip() + '\n'


@pytest.fixture(scope='module')
def pages(test_db_url):
    """A test client of an application of its own. The application of the session shares its
    database with every test module, and the rows that those modules leave would alter the pages."""
    from services.ontology_sync_service import OntologySyncService
    from web.app import create_app
    from web.models import db, Ontology
    app = create_app('testing')
    app.config.update(TESTING=True, SECRET_KEY='test-secret-key', WTF_CSRF_ENABLED=False,
                      PROETHICA_BASE_URL='https://proethica.example')
    with app.app_context():
        db.create_all()
        service = OntologySyncService(db.session, ROOT / 'ontologies')
        for name in ('proethica-core', 'proethica-intermediate', 'engineering-ethics', 'proethica-cases'):
            service._sync_single_ontology(ROOT / 'ontologies' / f'{name}.ttl', force=True)
        for name in ('proethica-intermediate-extended', 'bfo', CASE):
            service._sync_single_ontology(FIXTURES / f'{name}.ttl', force=True)
        case = db.session.execute(select(Ontology).where(Ontology.name == 'proethica-case-7')).scalar_one_or_none()
        if case is None:
            db.session.add(Ontology(name='proethica-case-7', base_uri='http://proethica.org/ontology/case/7',
                                    ontology_type='case', source_system='proethica',
                                    meta_data={'display_name': 'Use of Artificial Intelligence in Engineering Practice'}))
        db.session.commit()
    return app.test_client()


@pytest.mark.integration
@pytest.mark.parametrize('name', sorted(PAGES))
def test_page_equals_its_stored_copy(pages, name):
    response = pages.get(PAGES[name], headers=HTML)
    assert response.status_code == 200, PAGES[name]
    page = normalize(response.get_data(as_text=True))
    stored = GOLDEN / f'{name}.html'
    if os.environ.get('ONTSERVE_UPDATE_GOLDEN') == '1':
        GOLDEN.mkdir(parents=True, exist_ok=True)
        stored.write_text(page, encoding='utf-8')
        return
    assert stored.exists(), f'no stored copy of {PAGES[name]}, see the module docstring'
    expected = stored.read_text(encoding='utf-8')
    if page != expected:
        diff = list(difflib.unified_diff(expected.splitlines(), page.splitlines(),
                                         'stored', 'rendered', lineterm='', n=1))
        pytest.fail(f'{PAGES[name]} differs from its stored copy:\n' + '\n'.join(diff[:60]))
