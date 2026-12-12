"""Read-only live check from the backend container."""
from app.config import get_settings
from app.graph_models import Contract
from app.models import ModelClients
from app.ingestion.originals import pending_sources
from app.ingestion.contracts import normalize
from app.ingestion.parsers import parse_source
from app.ingestion.visual import prepare_visual, observe


class Answer(Contract):
    answer: str


def main():
    settings = get_settings()
    clients = ModelClients.from_settings(settings)
    for transport in (clients.llm.transport, clients.vision.llm.transport,
                      clients.embedding.transport, clients.reranker.transport):
        if not transport.check_ready():
            raise RuntimeError("Configured model not available")
    print("Model endpoints ready")
    answer = clients.llm.structured(
        [{"role": "user", "content": "Return the sum of 2 and 2 as a string."}], Answer, 128)
    if answer.answer.strip() != "4":
        raise RuntimeError("Unexpected structured answer")
    print("LLM structured output PASSED")
    v = clients.embedding.embed_query("RabbitMQ")
    docs = clients.embedding.embed_documents(["RabbitMQ is a message broker.", "Paris is in France."])
    if len(v) != settings.embedding_dimension or len(docs) != 2:
        raise RuntimeError("Embedding mismatch")
    print("Embedding PASSED:", len(v))
    ranked = clients.reranker.rerank("What is RabbitMQ?", [
        "RabbitMQ is a message broker.", "Paris is in France."], 2)
    if len(ranked) != 2 or ranked[0].index != 0 or ranked[0].score <= ranked[1].score:
        raise RuntimeError("Unexpected ranking")
    print("Reranker PASSED")
    for registered, source in pending_sources(settings, "reporthub"):
        if source.filename != "architecture.png":
            continue
        doc = normalize(registered, parse_source(source))
        block = next(b for b in doc.blocks if b.kind == "visual")
        image = prepare_visual(source, doc, block)
        observation = observe(image, clients.vision)
        if observation.block_id != block.block_id:
            raise RuntimeError("Visual provenance mismatch")
        print("VLM observation PASSED (description not quality-graded)")
        print(observation.result.model_dump_json())
        break
    else:
        raise RuntimeError("Pending architecture.png fixture not found")
    print("Model clients smoke PASSED (read-only)")


if __name__ == "__main__":
    main()
