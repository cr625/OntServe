"""Serve the private Physical AI snapshot without running the experiment server."""
from contextlib import closing
import gzip
import json
from pathlib import Path
import sqlite3

from flask import abort, current_app, jsonify, request
from flask_login import current_user


DEFAULT = Path(__file__).resolve().parents[1] / "data/physical-case-browser/current/reader.sqlite"


def _content(db, kind, key):
    return db.execute("SELECT mime, payload FROM content WHERE kind=? AND key=?",
                      (kind, key)).fetchone()


def _browse(db):
    args = request.args
    parts, params = [], []
    if args.get("scope") == "cases":
        parts.append("is_case=1")
    if term := args.get("q", "").casefold():
        parts.append("(instr(label, ?) OR instr(fold(iri), ?))")
        params.extend((term, term))
        db.create_function("fold", 1, str.casefold)
    for kind in ("type", "module"):
        if value := args.get(kind):
            parts.append("EXISTS (SELECT 1 FROM tags t WHERE t.iri=i.iri AND t.kind=? AND t.value=?)")
            params.extend((kind, value))
    query = " FROM individuals i" + (" WHERE " + " AND ".join(parts) if parts else "")
    total = db.execute("SELECT count(*)" + query, params).fetchone()[0]
    page = max(0, min(args.get("page", 0, type=int), (total - 1) // 30))
    rows = db.execute("SELECT item" + query + " ORDER BY label, iri LIMIT 30 OFFSET ?",
                      [*params, page * 30])
    facets = json.loads(gzip.decompress(_content(db, "data", "facets")[1]))
    return jsonify(**facets, page=page, total=total, size=30,
                   items=[json.loads(row[0]) for row in rows])


def _lookup(db, path):
    if path in ("", "records"):
        return _content(db, "file", "index")
    if path.startswith("named/"):
        if db.execute("SELECT 1 FROM slugs WHERE slug=?", (path[6:],)).fetchone():
            return _content(db, "file", "index")
    if path.startswith("assets/"):
        return _content(db, "file", path)
    if path in ("api/case-map", "api/catalog-version"):
        return _content(db, "data", path[4:])
    if path == "api/case":
        iri = request.args.get("iri", "")
        if "slug" in request.args:
            row = db.execute("SELECT iri FROM slugs WHERE slug=?", (request.args["slug"],)).fetchone()
            if not row:
                return None
            iri = row[0]
        if request.args.get("view") == "template":
            template = _content(db, "template", iri)
            if template:
                return template
        return _content(db, "record", iri)
    return None


def serve(path):
    """Return None only for an unconfigured installation. Fail closed otherwise."""
    snapshot = Path(current_app.config.get("PHYSICAL_CASE_SNAPSHOT", DEFAULT))
    if not snapshot.is_file():
        return None
    if not current_user.is_authenticated:
        abort(404)
    with closing(sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro&immutable=1",
                                 uri=True)) as db:
        if path == "api/browse":
            response = _browse(db)
        else:
            entry = _lookup(db, path)
            if entry is None:
                abort(404)
            mime, data = entry
            compress = request.accept_encodings["gzip"] > 0
            response = current_app.response_class(data if compress else gzip.decompress(data),
                                                  content_type=mime)
            if compress:
                response.headers["Content-Encoding"] = "gzip"
            response.vary.add("Accept-Encoding")
    response.vary.add("Cookie")
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
