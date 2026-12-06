"""Условия использования публичных записей. См. backend/docs/FORKING.md.

Публичное значит CC BY-SA 4.0: выбора нет, кто хочет оставить запись за собой, держит ее приватной.
"""

# копилефт: копия записи несет те же условия; версия лицензии входит в код
PUBLIC_TERMS = "cc-by-sa-4.0"
TERMS: dict[str, dict] = {
    PUBLIC_TERMS: {"url": "https://creativecommons.org/licenses/by-sa/4.0/"},
}
