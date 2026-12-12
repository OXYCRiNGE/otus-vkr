"""Local synthetic model smoke checks; run inside each serving container."""
import base64
import io
import json
import math
import sys
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"

def request(path, body=None):
    req = Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=240) as r:
        return json.load(r)

def completion(content):
    payload = {"model":"dk-llm","messages":[{"role":"user","content":content}],
               "temperature":0,"max_tokens":256,
               "chat_template_kwargs":{"enable_thinking":False},
               "response_format":{"type":"json_schema","json_schema":{
                   "name":"smoke","strict":True,"schema":{"type":"object",
                   "properties":{"answer":{"type":"string"}},"required":["answer"],
                   "additionalProperties":False}}}}
    result = request("/v1/chat/completions",payload)
    return json.loads(result["choices"][0]["message"]["content"])["answer"]

def main():
    service = sys.argv[1]
    aliases = {"llm":"dk-llm","embedding":"dk-embedding","reranker":"dk-reranker"}
    assert aliases[service] in {x["id"] for x in request("/v1/models")["data"]}
    if service == "llm":
        answer = completion("Ответь по-русски: сколько будет два плюс два?")
        assert answer.strip()
        print("Text + JSON schema:", answer)
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB",(224,224),(255,0,0)).save(buf,format="PNG")
        url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        answer = completion([{"type":"image_url","image_url":{"url":url}},
                             {"type":"text","text":"What is the dominant color? Reply with one English color word."}])
        assert "red" in answer.casefold(), repr(answer)
        print("Vision + JSON schema:", answer)
    elif service == "embedding":
        result = request("/v1/embeddings",{"model":"dk-embedding",
            "input":["Очередь сообщений RabbitMQ","База данных PostgreSQL"],"dimensions":768,
            "encoding_format":"float"})
        assert len(result["data"]) == 2
        for item in result["data"]:
            v = item["embedding"]
            assert len(v) == 768 and all(math.isfinite(x) for x in v) and math.hypot(*v)>0
        print("Embedding: 2 finite nonzero vectors, dimension 768")
    elif service == "reranker":
        result = request("/rerank",{"model":"dk-reranker",
            "query":"Для чего нужна очередь RabbitMQ?",
            "documents":["RabbitMQ передаёт сообщения между сервисами.","Париж — столица Франции."],
            "top_n":2})
        rows = result["results"]
        assert len(rows)==2 and rows[0]["index"]==0
        assert all(math.isfinite(r["relevance_score"]) for r in rows)
        assert rows[0]["relevance_score"]>rows[1]["relevance_score"]
        print("Reranker: relevant passage ranked first")
    else:
        raise ValueError("unknown service")
    print(service + " smoke PASSED")

if __name__ == "__main__":
    main()
