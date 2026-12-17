#!/usr/bin/env python3
"""Publish one registered Physical Systems ontology from the clone of the Physical Systems repository
and verify its Turtle export."""
import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import requests
from dotenv import dotenv_values
from flask import Flask
from rdflib import Graph, OWL, RDF, URIRef
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
# The clone of the private repository of the collection (README.md)
CLONE = ROOT / "ontologies" / "external" / "physical-systems"
sys.path.insert(0, str(ROOT))

from services import collections
from web.entity_extraction import replace_entities_from_graph
from web.models import Ontology, OntologyVersion, db


def git(root, *args, data=None):
    return subprocess.run(
        ["git", "-C", str(root), *args], input=data, capture_output=True, check=True
    ).stdout


def update_database(root, name):
    """Update an existing registration from the file <name>.ttl at the top of the Git
    checkout ``root``. Version, current flag and entity index commit together."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name):
        raise ValueError(f"Invalid ontology name: {name!r}")
    if not (root / ".git").exists():
        raise ValueError(f"{root} is no clone of the Physical Systems repository (README.md).")
    path = f"{name}.ttl"
    commit = git(root, "rev-parse", "--verify", "HEAD").decode().strip()
    if not (root / path).is_file():
        raise ValueError(f"No hosted Physical Systems file at {root / path}")
    raw = git(root, "show", f"{commit}:{path}")
    if raw != (root / path).read_bytes():
        raise ValueError(f"{path} differs from Git HEAD. Commit or reconcile the file first.")
    digest = hashlib.sha256(raw).hexdigest()
    content = raw.decode("utf-8")
    graph = Graph()
    try:
        graph.parse(data=content, format="turtle")
    except Exception as exc:
        raise ValueError(f"Invalid Turtle in {path}: {exc}") from exc

    with db.session.begin():
        ontology = db.session.execute(
            select(Ontology).where(Ontology.name == name).with_for_update()
        ).scalar_one_or_none()
        if ontology is None or collections.resolve(ontology) != "physical-systems":
            raise ValueError(f"{name} must already be registered in the Physical Systems collection.")
        if (URIRef(ontology.base_uri), RDF.type, OWL.Ontology) not in graph:
            raise ValueError(f"{path} must declare the registered ontology IRI {ontology.base_uri}.")

        current = ontology.current_version
        if current is None:
            raise ValueError(f"{name} has no current version to update.")
        previous = current.content.encode("utf-8")
        if hashlib.sha256(previous).hexdigest() != current.content_hash:
            raise ValueError(f"{name} has inconsistent stored content and checksum.")
        if previous == raw:
            return current.version_number, "already current", digest

        # A droplet can skip multiple Git releases. Accept a prior blob only at this exact path.
        old_blob = git(root, "hash-object", "--stdin", data=previous).decode().strip()
        history = git(root, "rev-list", "--objects", "--full-history", commit, "--", path).decode().splitlines()
        if f"{old_blob} {path}" not in history:
            raise ValueError(f"Current database content for {name} differs from the history of {path}. "
                             "Reconcile the independent change before publishing.")

        latest = db.session.scalar(select(func.max(OntologyVersion.version_number)).where(
            OntologyVersion.ontology_id == ontology.id))
        number = latest + 1
        current.is_current = False
        db.session.add(OntologyVersion(
            ontology_id=ontology.id, version_number=number, content=content, content_hash=digest,
            change_summary=f"Updated {path} from Git {commit}", created_by="update_ontology",
            is_current=True, is_draft=False, workflow_status="published",
            meta_data={**(current.meta_data or {}), "git_commit": commit, "git_path": path},
        ))
        namespace = ontology.base_uri.rstrip("#") + "#"
        replace_entities_from_graph(ontology, graph, local_label_namespace=namespace)
    return number, "updated", digest


def verify_export(url, expected_hash):
    response = requests.get(url, headers={"Accept": "text/turtle", "Cache-Control": "no-cache"},
                            timeout=30, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f"{url} returned HTTP {response.status_code}")
    actual = hashlib.sha256(response.content).hexdigest()
    if actual != expected_hash:
        raise ValueError(f"{url} returned SHA-256 {actual}, expected {expected_hash}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="registered ontology name, e.g. physical-mechanics")
    parser.add_argument("--env-file", type=Path,
                        help="environment file that sets ONTSERVE_DB_URL "
                             "(default: the ONTSERVE_DB_URL environment variable)")
    parser.add_argument("--database", default="ontserve",
                        help="PostgreSQL database that ONTSERVE_DB_URL must select (default: %(default)s)")
    parser.add_argument("--base-url", default="http://localhost:5003",
                        help="OntServe origin whose export is checked (default: %(default)s)")
    parser.add_argument("--no-verify", action="store_true",
                        help="skip the check of the Turtle export")
    args = parser.parse_args(argv)
    try:
        if args.env_file:
            with args.env_file.open(encoding="utf-8") as settings:
                uri = dotenv_values(stream=settings, interpolate=False).get("ONTSERVE_DB_URL")
        else:
            uri = os.environ.get("ONTSERVE_DB_URL")
        if not uri:
            raise ValueError("Set ONTSERVE_DB_URL in the environment or name an --env-file that sets it.")
        address = make_url(uri)
        if address.database != args.database or address.get_backend_name() != "postgresql":
            raise ValueError(f"ONTSERVE_DB_URL must select PostgreSQL database {args.database}.")
        app = Flask(__name__)
        app.config["SQLALCHEMY_DATABASE_URI"] = uri
        db.init_app(app)
        with app.app_context():
            number, action, digest = update_database(CLONE, args.name)
    except subprocess.CalledProcessError as exc:
        print(f"Git failed: {exc.stderr.decode(errors='replace').strip()}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(f"Database update failed ({type(exc).__name__}). Check the service database configuration "
              "and version history.", file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(f"{args.name} version {number} ({action} in the database).", flush=True)
    if args.no_verify:
        return 0
    url = f"{args.base_url.rstrip('/')}/ontology/{args.name}.ttl"
    try:
        verify_export(url, digest)
    except (requests.RequestException, ValueError) as exc:
        print(f"Live verification failed: {exc}. The database has version {number}. "
              "Rerun the same command to verify it again.", file=sys.stderr)
        return 2
    print(f"Verified {url} against Git (SHA-256 {digest}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
