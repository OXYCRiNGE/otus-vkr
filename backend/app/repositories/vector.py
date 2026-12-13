"""Qdrant 1.13 REST adapter; no unrestricted user-facing read or write."""
from app.telemetry import observed
import math
from uuid import UUID
import httpx
from pydantic import Field, FiniteFloat, model_validator
from app.graph_models import Contract, Key, Positive, Revision, VersionGraph
from app.security.authorization import AccessDenied


class VectorUnavailable(Exception):
    """Upstream unavailable or inconsistent; never expose upstream details."""


class VectorHit(Contract):
    chunk_id: UUID
    document_id: UUID
    version: Positive
    score: FiniteFloat


class PointPayload(Contract):
    chunk_id: UUID
    project_id: Key
    document_id: UUID
    version: Positive
    acl_revision: Revision
    allowed_roles: tuple[Key, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def check_roles(self):
        if len(set(self.allowed_roles)) != len(self.allowed_roles):
            raise ValueError("duplicate role")
        return self


INDEXES = {"project_id":"keyword", "document_id":"keyword", "version":"integer",
           "acl_revision":"integer", "allowed_roles":"keyword", "chunk_id":"keyword"}
MAX_SCOPE_VERSIONS = 2000


def match(key, value):
    return {"key": key, "match": {"value": value}}


def version_filter(project, document_id, version):
    return {"must": [match("project_id", project),
                     match("document_id", str(document_id)), match("version", version)]}


def access_filter(scope):
    if not scope.roles or not scope.documents:
        raise AccessDenied()
    if len(scope.documents) > MAX_SCOPE_VERSIONS:
        raise VectorUnavailable("Access scope exceeds MVP limit")
    versions = [{"must": [match("document_id", str(d.document_id)),
                          match("version", d.version), match("acl_revision", d.acl_revision)]}
                for d in scope.documents]
    return {"must": [match("project_id", scope.project_id),
                     {"key":"allowed_roles", "match":{"any":list(scope.roles)}},
                     {"should":versions}]}


def checked_vector(value, dimension):
    if not isinstance(value, (tuple, list)) or len(value) != dimension:
        raise ValueError("embedding dimension mismatch")
    if any(type(x) not in (float, int) or not math.isfinite(x) or abs(x)>1e15 for x in value):
        raise ValueError("invalid vector coordinate")
    result = [float(x) for x in value]
    if math.hypot(*result) < 1e-12:
        raise ValueError("zero or near-zero cosine vector")
    return result


class VectorRepository:
    def __init__(self, settings, authorization=None, transport=None):
        self.settings = settings
        self.authorization = authorization
        self.transport = transport
        self.collection = "/collections/" + settings.qdrant_collection
        self.dimension = settings.embedding_dimension

    def _request(self, method, path, body=None, *, missing_ok=False):
        try:
            with httpx.Client(base_url=self.settings.qdrant_url.rstrip("/"),
                              headers={"api-key":self.settings.qdrant_api_key.get_secret_value()},
                              timeout=self.settings.dependency_timeout,
                              trust_env=False, transport=self.transport) as client:
                response = client.request(method, path, json=body)
                if missing_ok and response.status_code == 404:
                    return None
                response.raise_for_status()
                data = response.json()
                if data.get("status") != "ok" or "result" not in data:
                    raise ValueError("unexpected response")
                return data["result"]
        except Exception as exc:
            raise VectorUnavailable() from exc

    def initialize(self):
        """Explicit administration; never replace or drop an existing collection."""
        info = self._request("GET", self.collection, missing_ok=True)
        if info is None:
            self._request("PUT", self.collection,
                          {"vectors":{"size":self.dimension,"distance":"Cosine"}})
            info = self._request("GET", self.collection)
        self._verify_vectors(info)
        for field, kind in INDEXES.items():
            existing = info.get("payload_schema", {}).get(field)
            if existing is None:
                self._request("PUT", self.collection + "/index?wait=true",
                              {"field_name":field,"field_schema":kind})
            elif existing.get("data_type") != kind:
                raise VectorUnavailable("Payload index type mismatch")
        info = self._request("GET", self.collection)
        self._verify_vectors(info)
        if any(info.get("payload_schema", {}).get(k, {}).get("data_type") != v
               for k,v in INDEXES.items()):
            raise VectorUnavailable("Payload indexes not ready")

    def _verify_vectors(self, info):
        try:
            vectors = info["config"]["params"]["vectors"]
            if vectors.get("size") != self.dimension or vectors.get("distance") != "Cosine":
                raise ValueError("collection configuration mismatch")
        except Exception as exc:
            raise VectorUnavailable("Collection configuration mismatch") from exc

    def stage_version(self, batch: VersionGraph, embeddings: dict[int,list[float]]):
        """Privileged staging. Caller verifies pending version and serializes writes."""
        if set(embeddings) != {c.ordinal for c in batch.chunks}:
            raise ValueError("each chunk requires exactly one embedding")
        points = []
        for chunk in batch.chunks:
            cid = batch.chunk_ref(chunk.ordinal).key
            payload = PointPayload(chunk_id=cid,project_id=batch.project_id,
                document_id=batch.document_id,version=batch.version,
                acl_revision=batch.acl_revision,allowed_roles=tuple(sorted(batch.allowed_roles)))
            points.append({"id":cid,"vector":checked_vector(embeddings[chunk.ordinal],self.dimension),
                           "payload":payload.model_dump(mode="json")})
        for offset in range(0,len(points),64):
            result = self._request("PUT", self.collection+"/points?wait=true",
                                   {"points":points[offset:offset+64]})
            if result.get("status") != "completed":
                raise VectorUnavailable("Upsert not completed")

    def verify_version(self, batch: VersionGraph, embeddings):
        """Privileged readback: exact point set, ACL, IDs and cosine-normalized vectors."""
        expected = {batch.chunk_ref(c.ordinal).key: c.ordinal for c in batch.chunks}
        seen = set()
        offset = None
        try:
            while True:
                body = {"filter": version_filter(batch.project_id,batch.document_id,batch.version),
                        "limit":64,"with_payload":True,"with_vector":True}
                if offset is not None:
                    body["offset"] = offset
                result = self._request("POST",self.collection+"/points/scroll",body)
                for row in result["points"]:
                    cid = str(row["id"])
                    p = PointPayload.model_validate(row["payload"])
                    if (cid not in expected or cid in seen or str(p.chunk_id) != cid
                        or p.project_id != batch.project_id or p.document_id != batch.document_id
                        or p.version != batch.version or p.acl_revision != batch.acl_revision
                        or set(p.allowed_roles) != set(batch.allowed_roles)):
                        raise ValueError("Point metadata mismatch")
                    actual = checked_vector(row["vector"], self.dimension)
                    wanted = checked_vector(embeddings[expected[cid]], self.dimension)
                    a, b = math.hypot(*actual), math.hypot(*wanted)
                    if abs(a-1.0) > 1e-4 or sum((x/a-y/b)**2 for x,y in zip(actual,wanted)) > 1e-6:
                        raise ValueError("Vector readback mismatch")
                    seen.add(cid)
                next_offset = result["next_page_offset"]
                if next_offset is None:
                    break
                if next_offset == offset or not result["points"] or len(seen) >= len(expected):
                    raise ValueError("Unexpected scroll continuation")
                offset = next_offset
            if seen != set(expected):
                raise ValueError("Missing points")
        except Exception:
            raise VectorUnavailable("Version readback mismatch") from None

    def purge_version(self, project, document_id, version):
        """Privileged cleanup after authoritative deactivation."""
        result = self._request("POST",self.collection+"/points/delete?wait=true",
                               {"filter":version_filter(project,document_id,version)})
        if result.get("status") != "completed":
            raise VectorUnavailable("Deletion not completed")

    @observed("retrieval", "vector_search")
    def search(self, identity, project, vector, limit=10):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit outside 1..100")
        query = checked_vector(vector,self.dimension)
        if self.authorization is None:
            raise AccessDenied()
        scope = self.authorization.current_scope(identity,project)
        if scope.project_id != project or not scope.roles:
            raise AccessDenied()
        if not scope.documents:
            return []
        result = self._request("POST",self.collection+"/points/query",{
            "query":query,"filter":access_filter(scope),"limit":limit,
            "with_payload":list(INDEXES),"with_vector":False})
        permitted = {(d.document_id,d.version,d.acl_revision) for d in scope.documents}
        hits = []
        try:
            rows = result["points"]
            if not isinstance(rows,list) or len(rows)>limit:
                raise ValueError("invalid result")
            seen = set()
            for row in rows:
                p = PointPayload.model_validate(row["payload"])
                if (p.project_id != project
                    or (p.document_id,p.version,p.acl_revision) not in permitted
                    or not set(scope.roles).intersection(p.allowed_roles)
                    or UUID(str(row["id"])) != p.chunk_id or p.chunk_id in seen):
                    raise ValueError("unauthorized or duplicate point")
                seen.add(p.chunk_id)
                hits.append(VectorHit(chunk_id=p.chunk_id,document_id=p.document_id,
                                      version=p.version,score=row["score"]))
        except Exception as exc:
            raise VectorUnavailable("Invalid search response") from exc
        if self.authorization.current_scope(identity,project) != scope:
            raise AccessDenied()
        return hits


if __name__ == "__main__":
    from app.config import get_settings
    VectorRepository(get_settings()).initialize()
    print("Qdrant collection and 6 payload indexes verified")
