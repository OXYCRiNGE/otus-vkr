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
        def transport(role, **kwargs):
            secret=getattr(settings,role+"_api_key")
            return ModelTransport(getattr(settings,role+"_base_url"),
                getattr(settings,role+"_model"),
                api_key=secret.get_secret_value() if secret else None,
                allow_remote=settings.allow_remote_inference,telemetry_role=role,**kwargs)
        return cls(
            llm=LLMClient(transport("llm"),vllm_extensions=settings.llm_vllm_extensions),
            vision=VLMClient(LLMClient(transport("vlm"),vllm_extensions=settings.vlm_vllm_extensions)),
            embedding=EmbeddingClient(transport("embedding"),
                dimension=settings.embedding_dimension,send_dimensions=settings.embedding_send_dimensions,
                query_style=settings.embedding_query_style),
            reranker=RerankerClient(transport("reranker",rerank_path=settings.reranker_path),
                send_instruction=settings.reranker_send_instruction),
        )
