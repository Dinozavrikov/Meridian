"""Content hash of a source row at fork time.

Same column values as the laboratory snapshots use (`json_safe` of the mapper columns), without the two
timestamps: they are not content, and `updated_at` is filled by the database on UPDATE, so after an update in
the same session it is expired and reading it would need IO outside the async context."""
import hashlib
import json

from sqlalchemy import inspect as sa_inspect

from app.services.row_snapshot import json_safe

_NOT_CONTENT = ("created_at", "updated_at")


def row_hash(row) -> str:
    content = {
        a.key: json_safe(getattr(row, a.key))
        for a in sa_inspect(type(row)).column_attrs
        if a.key not in _NOT_CONTENT
    }
    raw = json.dumps(content, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
