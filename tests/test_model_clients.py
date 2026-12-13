import base64
import json
import unittest
from uuid import uuid4

import httpx
from app.graph_models import Contract
from app.ingestion.visual import VisualInput, observe
from app.models.transport import ModelTransport, ModelConfigurationError, ModelUnavailable, ModelResponseError
from app.models.llm import LLMClient
from app.models.vision import VLMClient
from app.models.embedding import EmbeddingClient
from app.models.reranker import RerankerClient


class Answer(Contract):
    answer: str


def transport(handler):
    return ModelTransport("http://llm:8000", "test", transport=httpx.MockTransport(handler))


def completion(content, finish="stop"):
    return {"choices": [{"message": {"content": content}, "finish_reason": finish}]}


class ModelClientTest(unittest.TestCase):
    def test_endpoint_and_ready(self):
        for url in ("", "ftp://host", "http://u:p@host", "http://host/path", "http://host:bad"):
            with self.assertRaises(ModelConfigurationError):
                ModelTransport(url, "test")
        t = transport(lambda r: httpx.Response(200, json={"data": [{"id": "test"}]}))
        self.assertTrue(t.check_ready())
        with self.assertRaises(ModelConfigurationError):
            t.request("GET", "http://other/v1/models")

    def test_http_error_redacted(self):
        for status in (302, 400, 503):
            t = transport(lambda r: httpx.Response(status, text="sensitive"))
            with self.assertRaises(ModelUnavailable) as err:
                t.check_ready()
            self.assertNotIn("sensitive", str(err.exception))

    def test_timeout(self):
        def handler(r):
            raise httpx.ReadTimeout("private data", request=r)
        with self.assertRaises(ModelUnavailable):
            transport(handler).check_ready()

    def test_invalid_json(self):
        with self.assertRaises(ModelResponseError):
            transport(lambda r: httpx.Response(200, text="bad")).check_ready()

    def test_structured(self):
        def handler(r):
            p = json.loads(r.content)
            self.assertEqual(r.url.path, "/v1/chat/completions")
            self.assertFalse(p["chat_template_kwargs"]["enable_thinking"])
            self.assertTrue(p["response_format"]["json_schema"]["strict"])
            return httpx.Response(200, json=completion('{"answer":"4"}'))
        self.assertEqual(LLMClient(transport(handler)).structured(
            [{"role":"user","content":"2+2"}], Answer).answer, "4")

    def test_invalid_completion(self):
        for content, finish in [('{"answer":"4"}', "length"), ('{}', "stop"),
                                ('{"answer":"4","extra":1}', "stop"), ("", "stop")]:
            client = LLMClient(transport(lambda r: httpx.Response(200, json=completion(content, finish))))
            with self.assertRaises(ModelResponseError):
                client.structured([{"role":"user","content":"test"}], Answer)

    def test_generation_length_diagnostics(self):
        response=completion("private unfinished draft","length")
        response["usage"]={"prompt_tokens":100,"completion_tokens":768,"total_tokens":868,
                           "secret":"never include"}
        client=LLMClient(transport(lambda r:httpx.Response(200,json=response)))
        with self.assertRaises(ModelResponseError) as err:
            client.structured([{"role":"user","content":"test"}],Answer,max_tokens=768)
        self.assertEqual(err.exception.code,"incomplete_generation")
        self.assertEqual(err.exception.details,{"max_tokens":768,"finish_reason":"length",
                         "prompt_tokens":100,"completion_tokens":768,"total_tokens":868})
        self.assertNotIn("private",str(err.exception))

    def test_schema_diagnostics_redacted(self):
        client=LLMClient(transport(lambda r:httpx.Response(200,json=completion(
            '{"answer":"ok","private_field":"secret"}'))))
        with self.assertRaises(ModelResponseError) as err:
            client.structured([{"role":"user","content":"test"}],Answer)
        self.assertEqual(err.exception.code,"schema_validation")
        self.assertEqual(err.exception.details["validation_types"],"extra_forbidden")
        self.assertEqual(err.exception.details["error_count"],1)
        self.assertNotIn("private_field",repr(err.exception.details))
        self.assertNotIn("secret",repr(err.exception.details))

    def test_http_status_diagnostics(self):
        t=transport(lambda r:httpx.Response(400,text="private body"))
        with self.assertRaises(ModelUnavailable) as err:
            t.check_ready()
        self.assertEqual(err.exception.code,"http_status")
        self.assertEqual(err.exception.details,{"status":400})

    def test_read_timeout_diagnostics(self):
        def handler(r):
            raise httpx.ReadTimeout("private data",request=r)
        with self.assertRaises(ModelUnavailable) as err:
            transport(handler).check_ready()
        self.assertEqual(err.exception.code,"read_timeout")
        self.assertEqual(err.exception.details,{})

    def test_remote_auth_and_v1_normalization(self):
        def handler(r):
            self.assertEqual(str(r.url),"https://inference.example.invalid/v1/chat/completions")
            self.assertEqual(r.headers["Authorization"],"Bearer test-key")
            self.assertNotIn("chat_template_kwargs",json.loads(r.content))
            return httpx.Response(200,json=completion('{"answer":"4"}'))
        tr=ModelTransport("https://inference.example.invalid/v1/","remote",
            api_key="test-key",allow_remote=True,transport=httpx.MockTransport(handler))
        self.assertEqual(LLMClient(tr,vllm_extensions=False).structured(
            [{"role":"user","content":"test"}],Answer).answer,"4")

    def test_remote_opt_in_and_tls(self):
        with self.assertRaises(ModelConfigurationError):
            ModelTransport("https://inference.example.invalid","remote")
        with self.assertRaises(ModelConfigurationError):
            ModelTransport("http://inference.example.invalid","remote",
                api_key="test-key",allow_remote=True)

    def test_remote_rerank_route(self):
        def handler(r):
            self.assertEqual(r.url.path,"/v1/rerank")
            self.assertNotIn("instruction",json.loads(r.content))
            return httpx.Response(200,json={"results":[{"index":0,"relevance_score":0.9}]})
        tr=ModelTransport("https://inference.example.invalid/v1","remote",
            allow_remote=True,rerank_path="/v1/rerank",transport=httpx.MockTransport(handler))
        self.assertEqual(RerankerClient(tr,send_instruction=False).rerank(
            "q",["a"],instruction="Find evidence")[0].index,0)

    def test_remote_embedding_plain_query(self):
        def handler(r):
            payload=json.loads(r.content)
            self.assertEqual(payload["input"],["q"])
            self.assertNotIn("dimensions",payload)
            return httpx.Response(200,json={"data":[{"index":0,"embedding":[1,2]}]})
        client=EmbeddingClient(transport(handler),dimension=2,send_dimensions=False,query_style="plain")
        self.assertEqual(client.embed_query("q"),[1,2])

    def test_vision_provenance(self):
        img = VisualInput(block_id=uuid4(), location="image:0", original_ref="fixture",
            png=b"fixture", width=1, height=1, image_sha256="test")
        def handler(r):
            p = json.loads(r.content)
            url = p["messages"][1]["content"][0]["image_url"]["url"]
            self.assertEqual(url, "data:image/png;base64," + base64.b64encode(img.png).decode())
            return httpx.Response(200, json=completion('{"description":"test","uncertainties":[]}'))
        obs = observe(img, VLMClient(LLMClient(transport(handler))))
        self.assertEqual(obs.block_id, img.block_id)
        self.assertEqual(obs.original_ref, img.original_ref)

    def test_embeddings_order_and_batch(self):
        calls = []
        def handler(r):
            p = json.loads(r.content)
            calls.append(p["input"])
            self.assertEqual(p["dimensions"], 2)
            rows = [{"index": i, "embedding": [i+1, 1]} for i in range(len(p["input"]))]
            return httpx.Response(200, json={"data": rows[::-1]})
        client = EmbeddingClient(transport(handler), dimension=2, batch_size=2)
        self.assertEqual(client.embed_documents(["a","b","c"]), [[1,1],[2,1],[1,1]])
        client.embed_query("RabbitMQ")
        self.assertIn("Query:RabbitMQ", calls[-1][0])
        self.assertEqual(len(calls), 3)

    def test_invalid_vectors(self):
        for vector in ([0,0], [1], [True,1], ["1",1], [1e100,1]):
            client = EmbeddingClient(transport(lambda r: httpx.Response(200,
                json={"data":[{"index":0,"embedding":vector}]})), dimension=2)
            with self.assertRaises(ModelResponseError):
                client.embed_documents(["a"])

    def test_rerank(self):
        rows = [{"index":1,"relevance_score":0.1},{"index":0,"relevance_score":0.9}]
        c = RerankerClient(transport(lambda r: httpx.Response(200, json={"results":rows})))
        self.assertEqual([r.index for r in c.rerank("q", ["a","b"], 2)], [0,1])

    def test_rerank_instruction(self):
        def handler(r):
            payload=json.loads(r.content)
            self.assertEqual(payload["instruction"],"Find evidence")
            return httpx.Response(200,json={"results":[{"index":0,"relevance_score":0.5}]})
        c=RerankerClient(transport(handler))
        self.assertEqual(c.rerank("q",["a"],instruction="Find evidence")[0].index,0)
        with self.assertRaises(ValueError):
            c.rerank("q",["a"],instruction=" ")

    def test_invalid_rerank(self):
        for idx in (0, 2, True):
            rows = [{"index":0,"relevance_score":0.9},{"index":idx,"relevance_score":0.1}]
            c = RerankerClient(transport(lambda r: httpx.Response(200, json={"results":rows})))
            with self.assertRaises(ModelResponseError):
                c.rerank("q", ["a","b"], 2)


if __name__ == "__main__":
    unittest.main()
