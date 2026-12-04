"""Locate a vault and read or write its files without leaving it."""

from __future__ import annotations

import os
from pathlib import Path

from fleet_brain.errors import VaultError
from fleet_brain.rules import PROJECT_RE

MARKER = ".fleet-brain"
DECISIONS = "DECISIONS.md"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    """Atomic replace so a crash mid-write cannot empty a status file."""
    if not text.endswith("\n"):
        text += "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def is_vault(path: Path) -> bool:
    return (path / MARKER).is_file() and (path / DECISIONS).is_file()


def resolve_vault(explicit: Path | None = None) -> Path:
    if explicit is not None:
        vault = explicit.expanduser().resolve()
        if not is_vault(vault):
            raise VaultError(
                f"{explicit} is not a fleet vault (needs {MARKER} and {DECISIONS}). "
                "Create one with `fleet init`."
            )
        return vault
    env = os.environ.get("FLEET_VAULT", "").strip()
    if env:
        return resolve_vault(Path(env))
    current = Path.cwd().resolve()
    for candidate in [current, *current.parents]:
        if is_vault(candidate):
            return candidate
    raise VaultError(
        "No fleet vault found. Run `fleet init <dir>` or pass --vault, or set FLEET_VAULT."
    )


def rel(vault: Path, path: Path) -> str:
    return path.resolve().relative_to(vault.resolve()).as_posix()


def projects_root(vault: Path) -> Path:
    root = vault / "projects"
    if root.is_symlink():
        raise VaultError("Refusing to follow a symlinked projects directory.")
    return root


def list_projects(vault: Path) -> list[str]:
    root = vault / "projects"
    if not root.is_dir() or root.is_symlink():
        return []
    names: list[str] = []
    for child in root.iterdir():
        if child.is_dir() and not child.is_symlink() and PROJECT_RE.fullmatch(child.name):
            names.append(child.name)
    return sorted(names)


def symlink_projects(vault: Path) -> list[str]:
    root = vault / "projects"
    if not root.is_dir() or root.is_symlink():
        return []
    return sorted(child.name for child in root.iterdir() if child.is_symlink())


def project_dir(vault: Path, name: str) -> Path:
    vault = vault.resolve()
    if not PROJECT_RE.fullmatch(name):
        raise VaultError(
            "Project names use lowercase letters, numbers, and hyphens, and start with a letter."
        )
    raw = projects_root(vault) / name
    if not raw.exists():
        raise VaultError(f"No project {name!r}. Create it with `fleet new {name}`.")
    resolved = raw.resolve()
    if resolved.parent != (vault / "projects").resolve():
        raise VaultError("Refusing to leave the vault.")
    return resolved


def require_file(path: Path, label: str) -> str:
    if not path.is_file():
        raise VaultError(f"Missing {label}.")
    return read_text(path)
