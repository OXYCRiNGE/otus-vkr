"""Configured synchronous model clients."""
from dataclasses import dataclass
from app.config import Settings
from app.models.transport import ModelTransport
from app.models.llm import LLMClient
from app.models.vision import VLMClient
from app.models.embedding import EmbeddingClient
from app.models.reranker import RerankerClient


@dataclass(frozen=True)
class ModelClients:
    llm: LLMClient
    vision: VLMClient
    embedding: EmbeddingClient
    reranker: RerankerClient

    @classmethod
    def from_settings(cls, settings: Settings):
        return cls(
            llm=LLMClient(ModelTransport(settings.llm_base_url, settings.llm_model)),
            vision=VLMClient(LLMClient(ModelTransport(settings.vlm_base_url, settings.vlm_model))),
            embedding=EmbeddingClient(
                ModelTransport(settings.embedding_base_url, settings.embedding_model),
                dimension=settings.embedding_dimension),
            reranker=RerankerClient(ModelTransport(settings.reranker_base_url, settings.reranker_model)),
        )
