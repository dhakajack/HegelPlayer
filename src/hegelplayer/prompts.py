"""Versioned prompt discovery and hashing."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re


@dataclass(frozen=True)
class Prompt:
    role: str
    version: str
    text: str
    sha256: str
    path: Path


class PromptRepository:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def load(self, role: str, version: str = "v1") -> Prompt:
        if not re.fullmatch(r"[a-z][a-z0-9-]*", role) or not re.fullmatch(r"v[1-9][0-9]*", version):
            raise ValueError("invalid prompt role or version")
        path = self.directory / f"{role}-{version}.system.txt"
        text = path.read_text(encoding="utf-8")
        return Prompt(role, version, text, hashlib.sha256(text.encode("utf-8")).hexdigest(), path)

