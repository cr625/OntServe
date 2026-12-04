"""
Redirects for the entity pages of terms that a revision of a collection
renamed or moved.

A collection can name an IRI table (config/collections.yaml, ``iri_map``): a
tab-separated file with the columns earlier_iri, iri, kind, earlier_module,
module and change, and one row for each term of the earlier revision. The
page of an earlier term, /entity/<earlier_module>/<local name>, answers with
a redirect to /entity/<module>/<local name> of the term. A row without an
IRI names a retired term, which has no page. Set the optional earlier_page
column to "gone" to withdraw a former page while retaining the IRI history.

``moved_iris`` gives the IRI of each term of a collection under its earlier
IRI. With it the graph page of a collection (web/main_routes.collection_graph)
marks no term as new that the version before of its module declares under an
earlier IRI.

Nothing here touches Flask or the database.
"""

import csv
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple, Union

from services import collections as coll

COLUMNS = ('earlier_iri', 'iri', 'earlier_module', 'module')
Page = Tuple[str, str]      # ontology name and local name of a term


class PageStatus(Enum):
    GONE = 'gone'


Destination = Union[Page, PageStatus]
_CACHE: Dict[str, Tuple[Optional[float], Dict[Page, Destination]]] = {}
_IRI_CACHE: Dict[str, Tuple[Optional[float], Dict[str, str]]] = {}


def local_name(iri: str) -> str:
    return iri.rsplit('#', 1)[-1].rstrip('/').rsplit('/', 1)[-1]


def read_table(path: Path) -> Dict[Page, Destination]:
    """Map each former page to its destination or withdrawal status."""
    moved: Dict[Page, Destination] = {}
    with Path(path).open(encoding='utf-8', newline='') as handle:
        rows = csv.DictReader(handle, delimiter='\t')
        missing = [column for column in COLUMNS if column not in (rows.fieldnames or ())]
        if missing:
            raise ValueError(f"{path}: missing columns {', '.join(missing)}")
        for row in rows:
            if not (row['earlier_iri'] and row['earlier_module']):
                continue
            earlier = (row['earlier_module'], local_name(row['earlier_iri']))
            if not (row['iri'] and row['module']):
                if row.get('earlier_page') == PageStatus.GONE.value:
                    moved[earlier] = PageStatus.GONE
                continue
            page = (row['module'], local_name(row['iri']))
            if earlier != page:
                status = row.get('earlier_page')
                moved[earlier] = PageStatus(status) if status else page
    return moved


def read_iris(path: Path) -> Dict[str, str]:
    """The earlier IRI of each term that has another IRI, with the IRI of the term."""
    with Path(path).open(encoding='utf-8', newline='') as handle:
        rows = csv.DictReader(handle, delimiter='\t')
        missing = [column for column in COLUMNS[:2] if column not in (rows.fieldnames or ())]
        if missing:
            raise ValueError(f"{path}: missing columns {', '.join(missing)}")
        return {row['earlier_iri']: row['iri'] for row in rows
                if row['earlier_iri'] and row['iri'] and row['earlier_iri'] != row['iri']}


def _kept(cache: Dict[str, Tuple[Optional[float], Any]], path: Path, read: Callable[[Path], Any]) -> Any:
    """What ``read`` gives for a file, read again when the modification time
    of the file changes. A file that does not exist gives an empty table."""
    path = Path(path)
    mtime = path.stat().st_mtime if path.exists() else None
    cached = cache.get(str(path))
    if cached is None or cached[0] != mtime:
        cache[str(path)] = (mtime, read(path) if mtime is not None else {})
    return cache[str(path)][1]


def table(path: Path) -> Dict[Page, Destination]:
    """read_table, read again when the modification time of the file changes.
    A file that does not exist gives an empty table."""
    return _kept(_CACHE, path, read_table)


def moved_iris(collection: coll.Collection, base: Optional[Path] = None) -> Dict[str, str]:
    """The earlier IRI of each term of a collection that has another IRI, with
    the IRI of the term. A collection without an IRI table has no such term.
    The path of the table is relative to the directory of the collections file."""
    if not collection.iri_map:
        return {}
    base = Path(base) if base else coll.CONFIG_PATH.parent
    return _kept(_IRI_CACHE, base / collection.iri_map, read_iris)


def target(ontology_name: str, fragment: str,
           config: Optional[coll.CollectionsConfig] = None, base: Optional[Path] = None) -> Optional[Destination]:
    """The redirect destination or withdrawal status of a former page,
    or None for an unlisted page. The tables of the collections are read in file
    order, and their paths are relative to the directory of the collections file."""
    config = config or coll.get_config()
    base = Path(base) if base else coll.CONFIG_PATH.parent
    for collection in config.collections:
        if collection.iri_map:
            found = table(base / collection.iri_map).get((ontology_name, fragment))
            if found:
                return found
    return None
