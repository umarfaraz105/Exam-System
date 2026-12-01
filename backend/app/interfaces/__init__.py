"""Pluggable interfaces. Concrete implementations are selected by config."""

from typing import Any, Protocol


class NotificationProvider(Protocol):
    def send(self, user_id: int, type: str, payload: dict[str, Any]) -> bool: ...


class OcrEngine(Protocol):
    def extract(self, data: bytes) -> list[dict[str, Any]]:
        """PDF bytes -> lines: [{'text': str, 'confidence': float 0..1}]."""
        ...


class PdfRenderer(Protocol):
    def render(self, template: str, context: dict[str, Any]) -> bytes: ...


class Storage(Protocol):
    def save(self, key: str, data: bytes) -> str: ...
    def load(self, key: str) -> bytes: ...


class Rule(Protocol):
    key: str
