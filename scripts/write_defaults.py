"""Writes build/defaults.json: the openrouteservice key the built app starts with (from .env)."""
import json, os, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
key = ""
env = root / ".env"
if env.exists():
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("ORS_API_KEY="):
            key = line.split("=", 1)[1].strip()
key = os.environ.get("ORS_API_KEY", key)
(root / "build").mkdir(exist_ok=True)
(root / "build" / "defaults.json").write_text(json.dumps({"ors_api_key": key}), encoding="utf-8")
print("defaults.json written, key included:", bool(key))
