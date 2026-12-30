from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from app.extensions import api  # noqa: E402


def main() -> None:
    app = create_app()
    with app.app_context():
        spec = api.spec.to_dict()
    target = ROOT / "openapi.json"
    target.write_text(
        json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"openapi.json 已生成：{target}")


if __name__ == "__main__":
    main()
