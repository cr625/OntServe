"""Download labels and recorded revisions for Physical Systems evidence files."""

import re
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from rdflib import DCTERMS, OWL, URIRef

from web.physical_collection import PHYS


# Use the filename for the role of a JSON document and the format for media.
_FILE_TYPES = {
    '.csv': 'Measurements CSV', '.json': 'JSON', '.md': 'Markdown', '.mp4': 'Video MP4',
    '.parquet': 'Parquet File', '.pdf': 'PDF', '.png': 'Image PNG', '.py': 'Python Script',
    '.toml': 'Configuration TOML', '.ttl': 'Turtle File', '.xml': 'XML',
    '.zip': 'ZIP Archive', '.gz': 'Compressed File', '.jpg': 'JPEG Image',
    '.jpeg': 'JPEG Image', '.webm': 'WebM Video', '.yaml': 'YAML File', '.txt': 'Text File',
}


def evidence_downloads(index, subject):
    """Return direct file targets only. Each caption describes the archived file itself."""
    if PHYS.EvidenceFile not in index.ancestors(index.types.get(subject, ())):
        return []
    sources = set(index.g.objects(subject, DCTERMS.source))
    if not sources and not str(subject).startswith('urn:') and '#' not in str(subject):
        sources.add(subject)  # Some evidence files use their download URL as their IRI.
    recorded_version = index.g.value(subject, OWL.versionInfo)
    label = index.label(subject)
    edition = re.search(r', (Edition [^,]+)$', label)
    version = str(recorded_version or (edition[1] if edition else ''))
    mjcf = any(str(value).upper() == "MJCF" for value in index.g.objects(subject, DCTERMS.format))
    downloads = []
    for source in sorted(sources, key=str):
        if not isinstance(source, URIRef):
            continue
        try:
            url = urlsplit(str(source))
            host = url.hostname
        except ValueError:
            continue
        if url.scheme not in ('http', 'https') or not host:
            continue
        parts = url.path.strip('/').split('/')
        filename = PurePosixPath(unquote(parts[-1]))
        suffix = filename.suffix.lower()
        file_type = _FILE_TYPES.get(suffix)
        revision = version
        archive = 'Hosted by ' + host.removeprefix('www.')
        href = str(source)
        if host == 'huggingface.co':
            # /owner/repo/resolve/ref/file, optionally under /spaces or /datasets.
            repo = parts[1:] if parts[0] in ('spaces', 'datasets') else parts
            if len(repo) < 5 or repo[2] != 'resolve':
                continue
            revision = unquote(repo[3])
            archive = 'Archived on Hugging Face'
            if not url.query and not url.fragment:
                href += '?download=true'
        elif host == 'raw.githubusercontent.com' and len(parts) >= 4:
            revision = unquote(parts[2])
            archive = 'Archived on GitHub'
        elif host == 'github.com' and len(parts) >= 3 and parts[2] in ('blob', 'tree'):
            continue  # These addresses display repository pages.
        elif not file_type:
            continue  # Keep a general citation in the normal source list.
        if mjcf or (suffix == '.xml' and 'scene' in filename.stem.lower().split('-')):
            file_type = 'Scene XML'
        elif suffix == '.json':
            file_type = filename.stem.replace('-', ' ').replace('_', ' ').title() + ' JSON'
        if revision in ('main', 'master', 'latest'):
            revision = 'Mutable ref ' + revision
        downloads.append({'source': str(source), 'url': href, 'filename': filename.name,
                          'label': 'Download ' + (file_type or filename.name), 'file_type': file_type,
                          'archive': archive, 'version': revision or 'Version not recorded',
                          'save_text': host in ('huggingface.co', 'raw.githubusercontent.com')
                                       and suffix in ('.csv', '.json', '.md', '.py', '.toml', '.ttl', '.xml')})
    return downloads


def case_scene_downloads(index, case):
    """Scenes recorded by this case's own runs, grouped by evidence IRI."""
    scenes = []
    evidence = set(index.g.objects(case, PHYS.hasRecord / PHYS.hasEvidence))
    for node in sorted(evidence, key=str):
        downloads = [file for file in evidence_downloads(index, node) if file['file_type'] == 'Scene XML']
        if downloads:
            scenes.append({'record': index.term(node), 'downloads': downloads})
    return scenes
