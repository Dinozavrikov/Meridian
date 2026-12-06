"""Картинки комментариев: где лежат и какое имя считается серверным. Один источник для ветвления и снимков."""
import re

DIR = "uploads/comments"
URL_PREFIX = "/api/uploads/comments/"
_NAME = r"\d+_[a-f0-9]+\.(?:jpe?g|png|webp)"
# имя, которое выдает загрузка: {id_пользователя}_{uuid}.{ext}; все прочее не читаем (никаких путей)
SERVER_NAME = re.compile(rf"^{_NAME}$")
_IN_TEXT = re.compile(re.escape(URL_PREFIX) + rf"({_NAME})(?![A-Za-z0-9_])")


def names_in(text: str) -> list[str]:
    """Серверные имена картинок, на которые ссылается текст: без повторов, в порядке появления."""
    return list(dict.fromkeys(_IN_TEXT.findall(text or "")))
