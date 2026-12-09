"""Поля содержимого записей: то, что автор пишет сам. Источник для сравнения «оригинал изменился» и для слияния.
Расчетные столбцы (сигнал, зрелость, кэши), статус, видимость, лаборатория и собственная уверенность сюда не входят:
у ветки своя проверка с нуля, а расчеты меняются без правки автора.
Список входит в UNDOABLE_FIELDS (services/undo.py): это поля, которые правка записывает простым присваиванием, без
побочных эффектов. Поэтому принятие изменения из оригинала делается присваиванием и обратимо существующим откатом."""
import hashlib
import json

from app.core.entity_registry import ENTITY_MODELS
from app.services.row_snapshot import json_safe

CONTENT_FIELDS: dict[str, tuple[str, ...]] = {
    "observation": ("title", "text", "date", "author", "importance"),
    "hypothesis": ("name", "description", "falsification_criteria"),
    "prediction": ("title", "text", "expected_check_date"),
    "worldview": ("belief", "confirming_data", "refuting_data", "date"),
    "question": ("title", "text", "answer", "priority", "importance"),
    "task": ("name", "description"),
}

_TYPE_OF = {model: etype for etype, model in ENTITY_MODELS.items()}


def content_hash(row) -> str | None:
    """Хеш полей содержимого записи; None для того, что не является записью (лаборатория, результат)."""
    etype = _TYPE_OF.get(type(row))
    fields = CONTENT_FIELDS.get(etype) if etype else None
    if not fields:
        return None
    content = {f: json_safe(getattr(row, f)) for f in fields}
    raw = json.dumps(content, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
