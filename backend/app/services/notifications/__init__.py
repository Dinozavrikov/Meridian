"""Центр уведомлений: реестр видов и провайдеры. Проект: backend/docs/NOTIFICATIONS.md."""
from app.services.notifications.registry import (  # noqa: F401
    ITEMS_PER_KIND, NotificationItem, collect, collect_counts, kinds, register, unregister,
)
from app.services.notifications import providers  # noqa: F401  регистрирует встроенные виды
