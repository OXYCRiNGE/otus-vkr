"""Generate persistent, independent demo credentials; never print them."""
import os
import secrets
from pathlib import Path

for name in ("pg", "neo", "qdrant", "kcdb", "kcadmin", "grafana"):
    target = Path("/secrets") / name / "value"
    if target.exists():
        value = target.read_text(encoding="ascii")
        if len(value) != 48 or any(c not in "0123456789abcdef" for c in value):
            raise RuntimeError("Invalid stored demo secret: " + name)
        continue
    temporary = target.with_name(".new")
    with temporary.open("w", encoding="ascii") as stream:
        stream.write(secrets.token_hex(24))
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(0o444)
    os.replace(temporary, target)
    fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
print("Demo credentials ready", flush=True)
