"""Regression checks for publishing a single registered ontology from a Git checkout."""
import hashlib
import subprocess
from unittest.mock import Mock

import pytest
from flask import Flask
from sqlalchemy import select

from tools import update_ontology as publish
from web.models import Ontology, OntologyEntity, OntologyVersion, db


IRI = "https://example.test/arm"
OLD = f"<{IRI}> a <http://www.w3.org/2002/07/owl#Ontology> .\r\n"
NEW = OLD + f'<{IRI}#named_check> <{IRI}#value> "1.000000000012345"^^<http://www.w3.org/2001/XMLSchema#double> .\r\n'


def sha(content):
    return hashlib.sha256(content.encode()).hexdigest()


def commit(root, path, content):
    path.write_bytes(content.encode())
    subprocess.run(["git", "-C", root, "add", "--", path], check=True)
    subprocess.run(["git", "-C", root, "-c", "user.name=Test", "-c", "user.email=test@example.test",
                    "-c", "commit.gpgsign=false", "commit", "-qm", "Update fixture"], check=True)


@pytest.fixture
def checkout(tmp_path):
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    path = tmp_path / "ontologies/external/physical-systems/arm.ttl"
    path.parent.mkdir(parents=True)
    commit(tmp_path, path, OLD)
    commit(tmp_path, path, OLD + "# intermediate release\n")
    commit(tmp_path, path, NEW)
    return tmp_path, path


@pytest.fixture
def database():
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    db.init_app(app)
    with app.app_context():
        db.create_all()
        for name in ("arm", "neighbour"):
            ontology = Ontology(name=name, base_uri=IRI, meta_data={"collection": "physical-systems"})
            db.session.add(ontology)
            db.session.flush()
            db.session.add(OntologyVersion(ontology_id=ontology.id, version_number=1, content=OLD,
                                           content_hash=sha(OLD), is_current=True, is_draft=False))
            db.session.add(OntologyEntity(ontology_id=ontology.id, entity_type="individual",
                                          uri=IRI + "#old-index-row", label="Old"))
        db.session.commit()
        yield


def test_update_and_retry(checkout, database):
    root, _ = checkout
    assert publish.update_database(root, "arm") == (2, "updated", sha(NEW))
    assert publish.update_database(root, "arm") == (2, "already current", sha(NEW))
    arm, neighbour = db.session.scalars(select(Ontology).order_by(Ontology.id)).all()
    assert arm.current_content == NEW
    assert [(v.version_number, v.content) for v in sorted(arm.versions, key=lambda v: v.version_number)] == [
        (1, OLD), (2, NEW)]
    assert [(e.uri, e.label) for e in arm.entities] == [(IRI + "#named_check", "named check")]
    assert neighbour.current_version.version_number == 1
    assert neighbour.current_content == OLD
    assert [e.uri for e in neighbour.entities] == [IRI + "#old-index-row"]


def test_independent_database_edit(checkout, database):
    root, _ = checkout
    version = db.session.scalar(select(Ontology).where(Ontology.name == "arm")).current_version
    version.content = OLD + "# edit made on dev\n"
    version.content_hash = sha(version.content)
    db.session.commit()
    with pytest.raises(ValueError, match="independent change"):
        publish.update_database(root, "arm")
    assert version.is_current and version.version_number == 1


def test_dirty_file_and_wrong_iri(checkout, database):
    root, path = checkout
    path.write_bytes(OLD.encode())
    with pytest.raises(ValueError, match="differs from Git"):
        publish.update_database(root, "arm")
    commit(root, path, NEW.replace(IRI, "https://example.test/other"))
    with pytest.raises(ValueError, match="registered ontology IRI"):
        publish.update_database(root, "arm")


def test_failed_index_rolls_back(checkout, database, monkeypatch):
    root, _ = checkout

    def fail(ontology, graph, **kwargs):
        db.session.delete(ontology.entities[0])
        db.session.flush()
        raise RuntimeError("index failed")

    monkeypatch.setattr(publish, "replace_entities_from_graph", fail)
    with pytest.raises(RuntimeError, match="index failed"):
        publish.update_database(root, "arm")
    arm = db.session.scalar(select(Ontology).where(Ontology.name == "arm"))
    assert [v.version_number for v in arm.versions] == [1]
    assert arm.current_content == OLD
    assert [e.uri for e in arm.entities] == [IRI + "#old-index-row"]


def test_live_export_must_match(monkeypatch):
    response = Mock(status_code=200, content=OLD.encode())
    monkeypatch.setattr(publish.requests, "get", lambda *a, **kw: response)
    with pytest.raises(ValueError, match="SHA-256"):
        publish.verify_export("https://example.test/ontology/arm.ttl", sha(NEW))
    response.content = NEW.encode()
    publish.verify_export("https://example.test/ontology/arm.ttl", sha(NEW))
    response.status_code = 302
    with pytest.raises(ValueError, match="HTTP 302"):
        publish.verify_export("https://example.test/ontology/arm.ttl", sha(NEW))
