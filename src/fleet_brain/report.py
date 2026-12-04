"""One finding shape shared by lint and hygiene."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Finding:
    severity: str
    code: str
    path: str
    message: str

    def format(self) -> str:
        return f"{self.severity}: {self.code}: {self.path}: {self.message}"
