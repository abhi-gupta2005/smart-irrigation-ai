"""Smart Irrigation backend package.

The AI engine lives next to the backend in the monorepo (SMART_IRRIGATION_AI/ai_engine).
Make it importable no matter how the backend is started (uvicorn, pytest, alembic).
"""
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if (_REPO_ROOT / "ai_engine").is_dir() and str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
