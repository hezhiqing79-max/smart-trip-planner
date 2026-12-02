"""Export the OpenAPI document of every service into docs/api/<service>.json."""
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for svc in sorted(p.name for p in (ROOT / "services").iterdir() if p.is_dir()):
    sys.path.insert(0, str(ROOT / "services" / svc))
    for mod in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    app = importlib.import_module("app.main").app
    out = ROOT / "docs" / "api" / f"{svc}.json"
    out.write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
    print(f"{svc:16} {len(app.openapi()['paths'])} paths -> {out.relative_to(ROOT)}")
    sys.path.pop(0)
