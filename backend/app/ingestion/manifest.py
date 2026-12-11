"""Trusted synthetic corpus loader, not an arbitrary user upload endpoint."""
import json
from pathlib import Path
from app.ingestion.contracts import Source, MAX_SOURCE_BYTES

ROLE_MAP = {"development": ("developer",), "project": ("developer", "employee")}


def read_limited(path):
    with path.open("rb") as stream:
        content = stream.read(MAX_SOURCE_BYTES + 1)
    if len(content) > MAX_SOURCE_BYTES:
        raise ValueError("source exceeds size limit")
    return content


def task_sources(raw, common, external_prefix):
    obj = json.loads(raw)
    tasks = obj["result"]["tasks"]
    if not isinstance(tasks,list) or not tasks or type(obj.get("total")) is not int or obj["total"] != len(tasks):
        raise ValueError("invalid or incomplete Bitrix24 export")
    seen = set()
    for task in tasks:
        if not isinstance(task,dict):
            raise ValueError("invalid task")
        tid = task.get("id")
        if not isinstance(tid,str) or not tid.isascii() or not tid.isdecimal() or tid in seen:
            raise ValueError("invalid or duplicate task id")
        if not isinstance(task.get("title"),str) or not task["title"].strip() or not isinstance(task.get("description",""),str):
            raise ValueError("invalid task fields")
        seen.add(tid)
        canonical = json.dumps(task,ensure_ascii=False,sort_keys=True,separators=(",",":"),
                               allow_nan=False).encode("utf-8")
        yield Source(**common, external_id=f"{external_prefix}:{tid}",
                     filename=f"task-{tid}.json",content=canonical)


def load_demo(root: Path) -> tuple[Source,...]:
    root = root.resolve(strict=True)
    manifest = json.loads(read_limited(root/"manifest.json"))
    if (manifest.get("project_id") != "reporthub" or manifest.get("synthetic") is not True
        or manifest.get("index_only_manifest_paths") is not True):
        raise ValueError("expected trusted ReportHub demo manifest")
    sources = []
    seen = set()
    for entry in manifest["documents"]:
        relative = Path(entry["path"])
        if relative.is_absolute() or ".." in relative.parts or relative.parts[0] not in ("documents","mocks"):
            raise ValueError("invalid corpus path")
        path = (root/relative).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("invalid corpus path")
        if path in seen:
            raise ValueError("duplicate manifest path")
        seen.add(path)
        groups = entry["allowed_groups"]
        # Exact mapping: ambiguous/unrecognized permissions never widen access.
        if not isinstance(groups,list) or len(groups)!=1 or groups[0] not in ROLE_MAP:
            raise ValueError("unsupported manifest ACL")
        common = dict(project_id="reporthub",source_type=entry["source_type"],
                      source_instance="reporthub-demo",allowed_roles=ROLE_MAP[groups[0]])
        raw = read_limited(path)
        if entry["source_type"]=="bitrix24_mock":
            sources.extend(task_sources(raw,common,entry["id"]))
        else:
            sources.append(Source(**common,external_id=entry["id"],filename=path.name,content=raw))
    keys = [(s.source_type,s.source_instance,s.external_id) for s in sources]
    if not sources or len(keys)!=len(set(keys)):
        raise ValueError("empty corpus or duplicate logical source")
    return tuple(sources)
