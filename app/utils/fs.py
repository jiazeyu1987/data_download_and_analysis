from __future__ import annotations
import os
import json
import re
from typing import Any


def ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def safe_filename(name: str, max_len: int = 120) -> str:
    name = re.sub(r"[\s\t\r\n]+", " ", name).strip()
    name = re.sub(r"[\\/\:*?\"<>|]+", "_", name)
    name = name[:max_len]
    if not name:
        name = "file"
    return name


def write_json(path: str, data: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def append_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)
