"""Generate persistent demo credentials; allow a local Grafana password override."""
import os
import secrets
from pathlib import Path


def valid_grafana(value):
    return (len(value) >= 12 and value == value.strip()
            and not any(c in value for c in ("\r", "\n", "\x00"))
            and not value.upper().startswith("CHANGE_ME"))


def write_secret(target, value):
    temporary = target.with_name(".new")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(0o444)
    os.replace(temporary, target)
    fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


override = os.getenv("GRAFANA_ADMIN_PASSWORD", "")
if override and not valid_grafana(override):
    raise RuntimeError("Grafana password must be at least 12 characters, without surrounding whitespace or placeholders")

for name in ("pg", "neo", "qdrant", "kcdb", "kcadmin", "grafana"):
    target = Path("/secrets") / name / "value"
    if name == "grafana" and override:
        if not target.exists() or target.read_text(encoding="utf-8") != override:
            write_secret(target, override)
        continue
    if target.exists():
        value = target.read_text(encoding="utf-8")
        valid = valid_grafana(value) if name == "grafana" else (
            len(value) == 48 and all(c in "0123456789abcdef" for c in value))
        if not valid:
            raise RuntimeError("Invalid stored demo secret: " + name)
        continue
    write_secret(target, secrets.token_hex(24))

print("Demo credentials ready", flush=True)
