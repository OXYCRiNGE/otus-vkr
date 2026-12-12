"""Project-scoped exact entity resolution. No model calls or graph writes."""
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from app.graph_models import NodeRef, Fact, Key, Contract
from app.ingestion.extraction import AcceptedCandidate


def normalized_name(value: str) -> str:
    # Deliberately no transliteration, fuzzy matching, or removal of all punctuation.
    return re.sub(r"[\s_-]+", " ", unicodedata.normalize("NFKC", value).casefold()).strip()


class AliasEntry(Contract):
    project_id: Key
    canonical: Key
    aliases: tuple[Key, ...] = ()


@dataclass(frozen=True)
class ResolvedCandidate:
    fact: Fact
    original: AcceptedCandidate


@dataclass(frozen=True)
class UnresolvedCandidate:
    original: AcceptedCandidate
    reason: str


@dataclass(frozen=True)
class ResolutionResult:
    resolved: tuple[ResolvedCandidate, ...]
    unresolved: tuple[UnresolvedCandidate, ...]


class ResolutionError(ValueError):
    pass


class EntityResolver:
    def __init__(self, aliases, decisions):
        """aliases: trusted operator-approved names; decisions: (project, exact ID)
        once per known registered logical ADR source. Duplicate IDs are ambiguous.
        Neither catalog contains facts, ACL grants or user-facing lookup data.
        """
        self._aliases = defaultdict(set)
        for entry in aliases:
            for name in (entry.canonical, *entry.aliases):
                key = normalized_name(name)
                if not key or re.search(r"\badr[-\s]", key):
                    raise ValueError("Invalid component catalog name")
                self._aliases[(entry.project_id, key)].add(entry.canonical)
        self._decisions = Counter()
        for project, identifier in decisions:
            NodeRef(kind="Decision", key=identifier)
            self._decisions[(project, identifier)] += 1

    def resolve_ref(self, project, ref):
        if ref.kind == "Decision":
            count = self._decisions[(project, ref.key)]
            if count != 1:
                raise ResolutionError("Unknown ADR" if count == 0 else "Ambiguous ADR")
            return ref
        if ref.kind != "Component":
            raise ResolutionError("Unexpected entity kind")
        matches = self._aliases.get((project, normalized_name(ref.key)), set())
        if len(matches) != 1:
            raise ResolutionError("Unknown component" if not matches else "Ambiguous component alias")
        return NodeRef(kind="Component", key=next(iter(matches)))

    def resolve(self, project: str, candidates):
        resolved, unresolved = [], []
        for item in candidates:
            f = item.fact
            try:
                subject = self.resolve_ref(project, f.subject) if f.subject else None
                target = self.resolve_ref(project, f.target)
                if subject == target:
                    raise ResolutionError("Self-relation after canonicalization")
                fact = Fact(kind=f.kind, source_ordinal=f.source_ordinal,
                            subject=subject, target=target, interaction_type=f.interaction_type)
                # Retain every original quote, including aliases and duplicates;
                # graph materialization can deduplicate by canonical fact later.
                resolved.append(ResolvedCandidate(fact, item))
            except ResolutionError as exc:
                unresolved.append(UnresolvedCandidate(item, str(exc)))
        return ResolutionResult(tuple(resolved), tuple(unresolved))


# Explicit project-scoped MVP name dictionary. Only names from the synthetic
# project architecture and ADR-005's stated aliases; no semantic relations.
REPORTHUB_ALIASES = (
    AliasEntry(project_id="reporthub", canonical="Report Service",
               aliases=("ReportService", "Сервис отчётов")),
    AliasEntry(project_id="reporthub", canonical="API Gateway"),
    AliasEntry(project_id="reporthub", canonical="RabbitMQ"),
    AliasEntry(project_id="reporthub", canonical="PostgreSQL"),
)


def registered_decisions(sources):
    """Read-only preview inventory from trusted registered source metadata.
    Only matching exact external ID and filename stem count as ADR identity.
    Full lifecycle must use active/pending eligible logical sources under lock,
    not just the pending snapshot used in the preview.
    """
    for registered, source in sources:
        if (source.project_id != registered.project_id
            or source.content_hash != registered.content_hash):
            raise ValueError("Source metadata mismatch")
        if (source.source_type == "file"
            and re.fullmatch(r"ADR-[0-9]+", source.external_id)
            and source.filename in (source.external_id + ".pdf", source.external_id + ".md",
                                    source.external_id + ".docx")):
            yield registered.project_id, source.external_id
