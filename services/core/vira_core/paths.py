from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("VIRA_ROOT") or Path(__file__).resolve().parents[3])
DATA = Path(os.environ.get("VIRA_DATA") or ROOT / "data")
MODELS = Path(os.environ.get("VIRA_MODELS") or ROOT / "models")
PROMPTS = ROOT / "prompts"
BIN = ROOT / "bin"


def ensure() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
