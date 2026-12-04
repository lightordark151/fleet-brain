from __future__ import annotations

from pathlib import Path

import pytest

from fleet_brain.scaffold import init_vault


@pytest.fixture
def vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("FLEET_TODAY", "2026-12-04")
    monkeypatch.setenv("FLEET_CLOCK", "1200")
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.delenv("FLEET_VAULT", raising=False)
    monkeypatch.delenv("FLEET_MODEL", raising=False)
    monkeypatch.delenv("FLEET_REASONING_EFFORT", raising=False)
    return init_vault(tmp_path / "vault")
