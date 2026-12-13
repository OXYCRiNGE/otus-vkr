"""Prepare a complete, still unpublished document version.

Model output and diagnostics stay in the trusted operator process.
No storage writes or publication occur here.
"""
from app.telemetry import ingestion_step
from dataclasses import dataclass
import re
from app.graph_models import ChunkInput, Fact, NodeRef, VersionGraph
from app.ingestion.contracts import Source, RegisteredSource, normalize
from app.ingestion.parsers import parse_source
from app.ingestion.chunking import chunk_document, byte_count, ChunkPolicy
from app.ingestion.visual import prepare_visual, observe
from app.ingestion.extraction import FactExtractor, AcceptedCandidate
from app.ingestion.judge import FactJudge
from app.ingestion.resolution import ResolutionError
from app.repositories.vector import checked_vector


class BatchError(ValueError):
    pass


@dataclass(frozen=True)
class PreparedBatch:
    graph: VersionGraph
    embeddings: dict[int, list[float]]
    # Protected provenance/review material; persist before publishing in lifecycle.
    reports: tuple[dict, ...]


def review_report(result, resolved, judged):
    return {
        "extraction_rejected": [
            {"candidate": x.candidate.model_dump(mode="json"), "reason": x.reason}
            for x in result.diagnostics],
        "resolution_unresolved": [
            {"fact": x.original.fact.model_dump(mode="json"), "quote": x.original.evidence,
             "origin": x.original.origin, "reason": x.reason} for x in resolved.unresolved],
        "review": [
            {"fact": x.candidate.fact.model_dump(mode="json"),
             "original_fact": x.candidate.original.fact.model_dump(mode="json"),
             "quote": x.candidate.original.evidence, "origin": x.candidate.original.origin,
             "result": x.result.model_dump(mode="json"), "method": x.method,
             "supporting_relation": (x.supporting_relation.fact.model_dump(mode="json")
                                     if x.supporting_relation else None)}
            for x in judged],
    }


def visual_fact_text(fact):
    """Only render the reviewed proposition; never embed the full raw VLM description."""
    if fact.kind == "MENTIONS":
        return f"На схеме указан компонент {fact.target.key}."
    if fact.kind == "REFERENCES":
        return f"На схеме указано решение {fact.target.key}."
    if fact.kind == "EXPLAINS":
        return f"На схеме представлено объяснение решения {fact.target.key}."
    if fact.kind == "HAS_DECISION":
        return f"На схеме компонент {fact.subject.key} связан с решением {fact.target.key}."
    verbs = {
        "calls": "вызывает", "publishes_to": "публикует сообщения в",
        "writes_to": "записывает данные в", "reads_from": "читает данные из",
        "consumes_from": "потребляет сообщения из", "unknown": "зависит от",
    }
    return f"На схеме {fact.subject.key} {verbs[fact.interaction_type]} {fact.target.key}."


def unique_facts(facts):
    return tuple({f.model_dump_json(): f for f in facts}.values())


def adr_identity(source, parsed):
    """Exact registered ID plus matching title, never guess a missing OCR digit."""
    identifier = source.external_id
    if (source.source_type != "file" or not re.fullmatch(r"ADR-[0-9]+", identifier)
        or source.filename not in (identifier+".pdf", identifier+".md", identifier+".docx")):
        return None
    first = next((b for b in parsed.blocks if b.kind in ("heading", "text")), None)
    if first is None:
        return None
    title = first.text.splitlines()[0].strip()
    if not re.match(r"^(?:#{1,6}\s+)?"+re.escape(identifier)+r"(?=$|[\s:–—])", title):
        return None
    return identifier, first.location, title


def contextual_explanation_allowed(chunk):
    """Precision-first: explicit consequences sections are not auto-promoted.
    Their text remains searchable. Other explicit extracted facts are unaffected.
    This conservative MVP policy can omit a genuine rationale in that section.
    """
    if chunk.kind not in ("text", "table"):
        return False
    first = chunk.text.splitlines()[0].strip().casefold().rstrip(":")
    return first not in ("section: последствия", "section: consequences",
                         "section: результаты", "section: outcomes")


class BatchBuilder:
    def __init__(self, models, resolver, dimension=768):
        self.models = models
        self.resolver = resolver
        self.dimension = dimension
        self.extractor = FactExtractor(models.llm)
        self.judge = FactJudge(models.llm, models.vision.llm)

    def build(self, registered: RegisteredSource, source: Source):
        if (registered.project_id != source.project_id
            or registered.source_type != source.source_type
            or registered.content_hash != source.content_hash
            or set(registered.allowed_roles) != set(source.allowed_roles)):
            raise BatchError("Source snapshot mismatch")
        blocks = ingestion_step("parse", parse_source, source)
        parsed = ingestion_step("normalize", normalize, registered, blocks)
        adr = adr_identity(source, parsed)
        prefix = ""
        if adr:
            try:
                self.resolver.resolve_ref(registered.project_id, NodeRef(kind="Decision", key=adr[0]))
            except ResolutionError:
                adr = None
        if adr:
            prefix = f"Document ADR: {adr[0]}\n"
        plan = ingestion_step("chunk", chunk_document, parsed,
                              policy=ChunkPolicy(limit=ChunkPolicy().limit-byte_count(prefix)))
        chunks, facts, reports = [], [], []
        for chunk in plan.chunks:
            original = chunk.graph_input()
            result = ingestion_step("extract", self.extractor.extract, original.text, original.ordinal)
            resolved = ingestion_step("resolve", self.resolver.resolve, registered.project_id, result.accepted)
            judged = ingestion_step("review", self.judge.review_text, resolved.resolved, original.text, original.ordinal)
            item = original
            context = None
            if adr:
                # Prefix is trusted document metadata, not a fabricated source quotation.
                item = ChunkInput(ordinal=original.ordinal, text=prefix+original.text,
                                  locator=original.locator)
                context = {"identifier": adr[0], "title_locator": adr[1],
                           "title": adr[2], "prefix": prefix}
                if contextual_explanation_allowed(chunk):
                    candidate = AcceptedCandidate(
                        Fact(kind="EXPLAINS", source_ordinal=item.ordinal,
                             target=NodeRef(kind="Decision", key=adr[0])),
                        original.text, "adr_document_context")
                    contextual = ingestion_step("resolve", self.resolver.resolve, registered.project_id, [candidate])
                    for row in contextual.resolved:
                        judged += (ingestion_step("review", self.judge.adr_text, row, original.text, item.ordinal,
                                                       adr[0], adr[2]),)
            chunks.append(item)
            facts.extend(row.candidate.fact for row in judged if row.result.verdict == "SUPPORTED")
            reports.append({"kind": "text", "ordinal": item.ordinal, "locator": item.locator,
                            "block_id": str(chunk.block_id), "original_ref": chunk.original_ref,
                            "document_context": context,
                            **review_report(result, resolved, judged)})

        for block in parsed.blocks:
            if block.kind != "visual":
                continue
            image = ingestion_step("visual_prepare", prepare_visual, source, parsed, block)
            observation = ingestion_step("visual_observe", observe, image, self.models.vision)
            temporary = len(chunks)
            result = ingestion_step("extract", self.extractor.extract, observation.result.description, temporary,
                uncertain_visual=bool(observation.result.uncertainties))
            resolved = ingestion_step("resolve", self.resolver.resolve, registered.project_id, result.accepted)
            judged = ingestion_step("review", self.judge.review_image, resolved.resolved, image, observation, temporary)
            supported = unique_facts(row.candidate.fact for row in judged
                                     if row.result.verdict == "SUPPORTED")
            # Relations already generate their own endpoint identity evidence.
            endpoints = {ref for f in supported if f.subject is not None
                         for ref in (f.subject, f.target)}
            selected = sorted((f for f in supported
                if f.kind not in ("MENTIONS", "REFERENCES") or f.target not in endpoints),
                key=lambda f: f.model_dump_json())
            mapping = []
            for index, fact in enumerate(selected):
                text = visual_fact_text(fact)
                if byte_count(text) > ChunkPolicy().limit:
                    raise BatchError("Visual fact exceeds chunk budget")
                ordinal = len(chunks)
                item = ChunkInput(ordinal=ordinal, text=text,
                                  locator=f"{block.location}:fact:{index}")
                chunks.append(item)
                published = Fact.model_validate({**fact.model_dump(), "source_ordinal": ordinal})
                facts.append(published)
                mapping.append({"ordinal": ordinal, "fact": fact.model_dump(mode="json")})
            reports.append({"kind": "visual", "locator": block.location,
                "block_id": str(block.block_id), "original_ref": block.original_ref,
                "image_sha256": image.image_sha256,
                "observation": observation.result.model_dump(mode="json"),
                "mapping": mapping, **review_report(result, resolved, judged)})

        if not chunks:
            raise BatchError("No indexable chunks; keep original for operator review")
        batch = VersionGraph(project_id=registered.project_id,
            document_id=registered.document_id, version=registered.version,
            acl_revision=registered.acl_revision, allowed_roles=registered.allowed_roles,
            chunks=tuple(chunks), facts=unique_facts(facts))
        vectors = ingestion_step("embed", self.models.embedding.embed_documents, [c.text for c in batch.chunks])
        if len(vectors) != len(batch.chunks):
            raise BatchError("Embedding count mismatch")
        embeddings = {c.ordinal: checked_vector(v, self.dimension)
                      for c, v in zip(batch.chunks, vectors)}
        return PreparedBatch(batch, embeddings, tuple(reports))
