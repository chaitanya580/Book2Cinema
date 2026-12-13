"""Checks that each configured provider key works, without generating anything (no cost).

    cd backend && python scripts/check_providers.py

Reads the same environment / .env as the API. Exit code 1 if a configured provider rejects its key.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.providers.registry import check_providers, get_providers  # noqa: E402


def main() -> int:
    p = get_providers()
    checks = check_providers(p)
    stages = p.status()["stages"]
    print(json.dumps({"stages": {k: f"{v['provider']} ({'DEMO' if v['simulated'] else v.get('model')})"
                                 for k, v in stages.items()}, "checks": checks}, indent=2))
    return 1 if any(c["ok"] is False for c in checks.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
