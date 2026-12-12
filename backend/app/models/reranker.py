"""Rerank passages by index; never trust model-generated identity or ACL."""
import math
from dataclasses import dataclass
from app.models.transport import ModelResponseError, ModelTransport


@dataclass(frozen=True)
class RankedPassage:
    index: int
    score: float


class RerankerClient:
    def __init__(self, transport: ModelTransport):
        self.transport = transport

    def rerank(self, query: str, documents: list[str], top_n=4):
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Empty query")
        if type(top_n) is not int or top_n < 1:
            raise ValueError("Invalid top_n")
        if not isinstance(documents, list) or any(
            not isinstance(d, str) or not d.strip() for d in documents
        ):
            raise ValueError("Invalid passages")
        if not documents:
            return []
        limit = min(top_n, len(documents))
        result = self.transport.request("POST", "/rerank", {
            "model": self.transport.model, "query": query,
            "documents": documents, "top_n": limit})
        try:
            rows = result["results"]
            if not isinstance(rows, list) or len(rows) != limit:
                raise ValueError()
            ranked, seen = [], set()
            for row in rows:
                index, score = row["index"], row["relevance_score"]
                if (type(index) is not int or not 0 <= index < len(documents)
                    or index in seen or type(score) not in (int, float)
                    or not math.isfinite(score)):
                    raise ValueError()
                seen.add(index)
                ranked.append(RankedPassage(index, float(score)))
            return sorted(ranked, key=lambda item: item.score, reverse=True)
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ModelResponseError("Invalid reranker response") from None
