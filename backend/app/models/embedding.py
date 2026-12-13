"""Document and instructed query embeddings."""
import math
from app.models.transport import ModelResponseError, ModelTransport


class EmbeddingClient:
    INSTRUCTION = "Given a search query, retrieve relevant passages that answer the query"

    def __init__(self, transport: ModelTransport, dimension=768, batch_size=16, *, send_dimensions=True, query_style="qwen"):
        if type(dimension) is not int or dimension < 1 or type(batch_size) is not int or batch_size < 1:
            raise ValueError("Invalid embedding configuration")
        self.transport = transport
        self.dimension = dimension
        self.batch_size = batch_size
        self.send_dimensions=send_dimensions
        if query_style not in ("qwen","plain"):
            raise ValueError("Invalid embedding query style")
        self.query_style=query_style

    def _embed_batch(self, texts):
        payload={"model":self.transport.model,"input":texts,"encoding_format":"float"}
        if self.send_dimensions:
            payload["dimensions"]=self.dimension
        result=self.transport.request("POST","/v1/embeddings",payload)
        try:
            rows = result["data"]
            if not isinstance(rows, list) or any(type(r["index"]) is not int for r in rows):
                raise ValueError()
            rows = sorted(rows, key=lambda r: r["index"])
            if [r["index"] for r in rows] != list(range(len(texts))):
                raise ValueError()
            vectors = []
            for row in rows:
                v = row["embedding"]
                if not isinstance(v, list) or len(v) != self.dimension or any(
                    type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 1e15
                    for x in v
                ) or math.hypot(*v) < 1e-12:
                    raise ValueError()
                vectors.append([float(x) for x in v])
            return vectors
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ModelResponseError("Invalid embedding response") from None

    def embed_documents(self, texts: list[str]):
        if not isinstance(texts, list) or any(not isinstance(t, str) or not t.strip() for t in texts):
            raise ValueError("Invalid embedding input")
        vectors = []
        for offset in range(0, len(texts), self.batch_size):
            vectors.extend(self._embed_batch(texts[offset:offset + self.batch_size]))
        return vectors

    def embed_query(self, query: str):
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Empty query")
        text=f"Instruct: {self.INSTRUCTION}\nQuery:{query}" if self.query_style=="qwen" else query
        return self.embed_documents([text])[0]
