"""Read persisted demo credentials, then run the requested application command."""
import os
import sys
from pathlib import Path

for variable, name in (
    ("POSTGRES_PASSWORD", "pg"),
    ("NEO4J_PASSWORD", "neo"),
    ("QDRANT_API_KEY", "qdrant"),
):
    os.environ[variable] = (Path("/secrets") / name / "value").read_text(encoding="ascii").strip()

if len(sys.argv) < 2:
    raise SystemExit("Missing application command")
os.execvp(sys.argv[1], sys.argv[1:])
