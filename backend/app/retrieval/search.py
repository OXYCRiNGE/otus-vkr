"""Bounded retrieval with trusted identity and scope, no agent-generated queries."""
from app.telemetry import observed
from collections import deque
from dataclasses import dataclass, field
from time import monotonic
from uuid import UUID
from typing import Literal
from app.graph_models import Contract, Key, NodeRef, GraphHop, StoredChunk
from app.ingestion.resolution import normalized_name, REPORTHUB_ALIASES
from app.security.authorization import AccessDenied
from app.repositories.graph import TYPES
from app.retrieval.contextual_ranking import INSTRUCTION, contextual_passage


class SearchTarget(Contract):
    entity_type: Literal["Component", "Decision", "Document", "Chunk"]
    identifier: Key


class RetrievalError(RuntimeError):
    pass


@dataclass(frozen=True)
class SearchLimits:
    vector_top_k: int = 10
    graph_max_depth: int = 3
    graph_max_nodes: int = 100
    graph_max_edges: int = 300
    graph_max_chunks: int = 20
    rerank_top_k: int = 5
    context_bytes: int = 2560
    timeout_seconds: float = 120

    def __post_init__(self):
        for value, cap in ((self.vector_top_k,10),(self.graph_max_depth,3),
                           (self.graph_max_nodes,100),(self.graph_max_edges,300),
                           (self.graph_max_chunks,20),(self.rerank_top_k,5),
                           (self.context_bytes,2560)):
            if type(value) is not int or not 1 <= value <= cap:
                raise ValueError("Invalid retrieval budget")
        if not 0 < self.timeout_seconds <= 120:
            raise ValueError("Invalid timeout")


@dataclass
class Candidate:
    chunk: StoredChunk
    retrieval_methods: set[str] = field(default_factory=set)
    vector_score: float | None = None
    graph_distance: int | None = None
    paths: list[tuple[GraphHop, ...]] = field(default_factory=list)
    rerank_score: float | None = None


@dataclass(frozen=True)
class RetrievalResult:
    candidates: tuple[Candidate, ...]
    context: tuple[Candidate, ...]
    nodes: int
    edges: int
    # Internal authorization snapshot only. Never serialize as a client response.
    scope: object


EDGE_PRIORITY = {"EXPLAINS":0,"HAS_DECISION":1,"DEPENDS_ON":2,
                 "REFERENCES":3,"MENTIONS":4,"HAS_CHUNK":5}
SHAPES = {"EXPLAINS":("Chunk","Decision"),"REFERENCES":("Chunk","Decision"),
          "MENTIONS":("Chunk","Component"),"HAS_DECISION":("Component","Decision"),
          "DEPENDS_ON":("Component","Component"),"HAS_CHUNK":("Document","Chunk")}


class RetrievalService:
    def __init__(self, authorization, graph, vector, embedding, reranker,
                 limits=SearchLimits(), aliases=REPORTHUB_ALIASES, registry=None):
        self.authorization = authorization
        self.graph = graph
        self.vector = vector
        self.embedding = embedding
        self.reranker = reranker
        self.limits = limits
        self.aliases = tuple(aliases)
        self.registry = registry

    def recheck(self, identity, project, scope):
        if self.authorization.current_scope(identity, project) != scope:
            raise AccessDenied()

    def _lookup(self, identity, project, scope, target):
        name, kind = target.identifier, target.entity_type
        if kind == "Component":
            matches = {e.canonical for e in self.aliases if e.project_id == project
                       and normalized_name(name) in {normalized_name(x) for x in (e.canonical,*e.aliases)}}
            if len(matches) != 1:
                return None
            name = next(iter(matches))
        if kind == "Document":
            try:
                doc = UUID(name)
            except ValueError:
                parts = name.split(":",2)
                if len(parts) != 3 or not all(parts) or self.registry is None:
                    return None
                doc = self.registry.lookup_document_id(identity,project,*parts)
                if doc is None:
                    return None
            versions = [d.version for d in scope.documents if d.document_id == doc]
            if len(versions) != 1:
                return None
            ref = NodeRef(kind=kind,key=str(doc),version=versions[0])
        else:
            try:
                ref = NodeRef(kind=kind,key=name)
            except ValueError:
                return None
        if kind == "Chunk":
            chunk = self.graph.get_chunk(identity,project,ref.key)
            if chunk is None:
                return None
            if chunk.chunk_id != ref.key or not scope.permits(chunk.document_id,chunk.version):
                raise AccessDenied()
            return ref
        return self.graph.lookup_entity(identity,project,ref)

    def lookup(self, identity, project, target):
        scope = self.authorization.current_scope(identity,project)
        ref = self._lookup(identity,project,scope,target)
        self.recheck(identity,project,scope)
        return ref

    @observed("retrieval", "retrieve")
    def retrieve(self, identity, project, question, *, query=None, targets=(),
                 graph_enabled=True, relation_types=None, contextual_ranking=True):
        query = question if query is None else query
        if any(not isinstance(q,str) or not q.strip() or len(q.encode("utf-8"))>384
               for q in (question,query)):
            raise ValueError("Invalid query or question budget")
        targets = tuple(targets)
        if len(targets)>8 or any(not isinstance(t,SearchTarget) for t in targets):
            raise ValueError("Invalid search targets")
        allowed = frozenset(TYPES if relation_types is None else relation_types)
        if not allowed or not allowed <= TYPES:
            raise ValueError("Invalid relationship filter")
        scope = self.authorization.current_scope(identity,project)
        start = monotonic()
        def guard():
            if monotonic()-start >= self.limits.timeout_seconds:
                raise RetrievalError("Retrieval time budget exhausted")
            self.recheck(identity,project,scope)

        candidates = {}
        def load(cid, document_id=None, version=None):
            guard()
            chunk = self.graph.get_chunk(identity,project,cid)
            if (chunk is None or chunk.chunk_id != cid
                or not scope.permits(chunk.document_id,chunk.version)
                or (document_id is not None and (chunk.document_id,chunk.version)!=(document_id,version))):
                raise AccessDenied()
            if cid not in candidates:
                candidates[cid] = Candidate(chunk)
            elif candidates[cid].chunk != chunk:
                raise AccessDenied()
            return candidates[cid]

        if not scope.documents:
            guard()
            return RetrievalResult((),(),0,0,scope)
        guard()
        embedding = self.embedding.embed_query(query)
        guard()
        hits = self.vector.search(identity,project,embedding,self.limits.vector_top_k)
        if len(hits)>self.limits.vector_top_k:
            raise RetrievalError("Unexpected vector result size")
        seeds = []
        for hit in hits:
            cid = str(hit.chunk_id)
            candidate = load(cid,hit.document_id,hit.version)
            candidate.retrieval_methods.add("vector")
            candidate.vector_score = hit.score
            seeds.append(NodeRef(kind="Chunk",key=cid))

        visited, edge_ids, proofs = {}, set(), {}
        if graph_enabled:
            exact = []
            for target in targets:
                guard()
                ref = self._lookup(identity,project,scope,target)
                if ref is not None:
                    exact.append(ref)
            queue = deque()
            def enqueue(ref,path):
                if ref not in visited and len(visited)<self.limits.graph_max_nodes:
                    visited[ref] = len(path)
                    queue.append((ref,path))
            for ref in (*exact,*seeds):
                enqueue(ref,())
                if ref in exact and ref.kind == "Chunk":
                    load(ref.key).retrieval_methods.add("exact")
            while queue and len(edge_ids)<self.limits.graph_max_edges:
                ref,path = queue.popleft()
                if len(path)>=self.limits.graph_max_depth:
                    continue
                guard()
                edges = self.graph.neighbors(identity,project,ref,limit=100,
                                             relation_types=allowed)
                if len(edges)>100:
                    raise RetrievalError("Unexpected graph result size")
                for hop in sorted(edges,key=lambda h:(EDGE_PRIORITY[h.kind],h.evidence_id)):
                    if len(edge_ids)>=self.limits.graph_max_edges:
                        break
                    if (hop.kind not in allowed or ref not in (hop.start,hop.end)
                        or (hop.start.kind,hop.end.kind)!=SHAPES[hop.kind]
                        or not scope.permits(hop.document_id,hop.version)
                        or (hop.kind=="DEPENDS_ON")!=(hop.interaction_type is not None)):
                        raise AccessDenied()
                    if hop.evidence_id in edge_ids:
                        continue
                    other = hop.end if hop.start==ref else hop.start
                    if other not in visited and len(visited)>=self.limits.graph_max_nodes:
                        continue
                    new_path = (*path,hop)
                    edge_ids.add(hop.evidence_id)
                    cid = hop.source_chunk_id
                    proofs.setdefault(cid,[]).append(new_path)
                    enqueue(other,new_path)
            # Prefer subject-matter evidence over document fanout. No score mixing.
            ordered = sorted(proofs,key=lambda cid:(
                min(EDGE_PRIORITY[p[-1].kind] for p in proofs[cid]),
                min(len(p) for p in proofs[cid]),cid))
            # Retain graph provenance for any vector hit; cap new graph chunks.
            extra = 0
            for cid in ordered:
                if cid not in candidates:
                    if extra>=self.limits.graph_max_chunks:
                        continue
                    extra += 1
                paths = proofs[cid]
                final = paths[0][-1]
                candidate = load(cid,final.document_id,final.version)
                if any((p[-1].document_id,p[-1].version)!=(candidate.chunk.document_id,candidate.chunk.version)
                       for p in paths):
                    raise AccessDenied()
                candidate.retrieval_methods.add("graph")
                candidate.graph_distance = min(len(p) for p in paths)
                candidate.paths.extend(paths)

        ordered = tuple(candidates.values())
        guard()
        if not ordered:
            return RetrievalResult((),(),len(visited),len(edge_ids),scope)
        # All candidates and path proofs must still belong to the trusted scope.
        for c in ordered:
            if not scope.permits(c.chunk.document_id,c.chunk.version):
                raise AccessDenied()
            for path in c.paths:
                for hop in path:
                    if not scope.permits(hop.document_id,hop.version):
                        raise AccessDenied()
            if not c.chunk.text.strip() or len(c.chunk.text.encode("utf-8"))>512:
                raise RetrievalError("Chunk outside MVP reranker budget")
        # Only authorized path triples enrich the rerank input. The selected
        # evidence remains the original stored chunk, with its separate provenance.
        # Diagnostic switch is trusted backend configuration, never a model tool argument.
        documents = [contextual_passage(c) if contextual_ranking and graph_enabled
                     else c.chunk.text for c in ordered]
        guard()
        top_n = min(self.limits.rerank_top_k,len(ordered))
        if contextual_ranking:
            # Same instruction for vector-only and hybrid comparisons.
            ranked = self.reranker.rerank(question,documents,top_n,instruction=INSTRUCTION)
        else:
            ranked = self.reranker.rerank(question,documents,top_n)
        guard()
        selected,seen,used = [],set(),0
        for rank in ranked:
            if type(rank.index) is not int or rank.index in seen or not 0<=rank.index<len(ordered):
                raise RetrievalError("Invalid ranking")
            seen.add(rank.index)
            c = ordered[rank.index]
            size = len(c.chunk.text.encode("utf-8"))
            if used+size>self.limits.context_bytes:
                continue
            c.rerank_score = rank.score
            selected.append(c)
            used += size
        guard()
        return RetrievalResult(ordered,tuple(selected),len(visited),len(edge_ids),scope)
