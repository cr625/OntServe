"""
Redirects for the entity pages of terms that a revision of a collection
renamed or moved.

A collection can name an IRI table (config/collections.yaml, ``iri_map``): a
tab-separated file with the columns earlier_iri, iri, kind, earlier_module,
module and change, and one row for each term of the earlier revision. The
page of an earlier term, /entity/<earlier_module>/<local name>, answers with
a redirect to /entity/<module>/<local name> of the term. A row without an
IRI names a retired term, which has no page.

Nothing here touches Flask or the database.
"""

import csv
from pathlib import Path
from typing import Dict, Optional, Tuple

from services import collections as coll

COLUMNS = ('earlier_iri', 'iri', 'earlier_module', 'module')
Page = Tuple[str, str]      # ontology name and local name of a term

_CACHE: Dict[str, Tuple[Optional[float], Dict[Page, Page]]] = {}


def local_name(iri: str) -> str:
    return iri.rsplit('#', 1)[-1].rstrip('/').rsplit('/', 1)[-1]


def read_table(path: Path) -> Dict[Page, Page]:
    """The earlier page of each term whose page differs from it, with the
    page of the term."""
    moved: Dict[Page, Page] = {}
    with Path(path).open(encoding='utf-8', newline='') as handle:
        rows = csv.DictReader(handle, delimiter='\t')
        missing = [column for column in COLUMNS if column not in (rows.fieldnames or ())]
        if missing:
            raise ValueError(f"{path}: missing columns {', '.join(missing)}")
        for row in rows:
            if not (row['iri'] and row['module'] and row['earlier_iri'] and row['earlier_module']):
                continue
            earlier = (row['earlier_module'], local_name(row['earlier_iri']))
            page = (row['module'], local_name(row['iri']))
            if earlier != page:
                moved[earlier] = page
    return moved


def table(path: Path) -> Dict[Page, Page]:
    """read_table, read again when the modification time of the file changes.
    A file that does not exist gives an empty table."""
    path = Path(path)
    mtime = path.stat().st_mtime if path.exists() else None
    cached = _CACHE.get(str(path))
    if cached is None or cached[0] != mtime:
        _CACHE[str(path)] = (mtime, read_table(path) if mtime is not None else {})
    return _CACHE[str(path)][1]


def target(ontology_name: str, fragment: str,
           config: Optional[coll.CollectionsConfig] = None, base: Optional[Path] = None) -> Optional[Page]:
    """The page of the term that /entity/<ontology_name>/<fragment> named in an
    earlier revision, or None. The tables of the collections are read in file
    order, and their paths are relative to the directory of the collections file."""
    config = config or coll.get_config()
    base = Path(base) if base else coll.CONFIG_PATH.parent
    for collection in config.collections:
        if collection.iri_map:
            found = table(base / collection.iri_map).get((ontology_name, fragment))
            if found:
                return found
    return None
