"""Filesystem and text helpers."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .errors import ValidationError


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_text_auto(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "latin-1"):
        try:
            text = data.decode(encoding)
            return text.replace("\x00", "")
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace").replace("\x00", "")


def write_text(path: Path, content: str) -> None:
    ensure_dir(path.parent)
    path.write_text(content.rstrip("\n") + "\n", encoding="utf-8")


def read_json(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    return json.loads(read_text_auto(path))


def write_json(path: Path, data: Any) -> None:
    ensure_dir(path.parent)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def assert_within(path: Path, root: Path, *, label: str = "path") -> None:
    if not is_relative_to(path, root):
        raise ValidationError(
            f"{label} escapes the allowed root.",
            details={"path": str(path), "root": str(root)},
        )


def safe_relpath(path: Path, root: Path) -> str:
    return str(path.resolve().relative_to(root.resolve()))


def slugify(text: str) -> str:
    stripped = "".join(ch.lower() if ch.isalnum() else "-" for ch in text).strip("-")
    compact = "-".join(filter(None, stripped.split("-")))
    return compact or "workspace"


def unique_suffix(text: str, length: int = 8) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:length]


def truthy_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}
