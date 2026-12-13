# Experimental Qwen3-VL-8B and CPU retrieval

The current Qwen3.5-4B workflow has inconsistent structured output. In the most recent run, all 22 agent unit tests passed; both developer and employee proposed sufficient with empty support, which the backend rejected. Developer had correct rationale; employee cited implementation rather than actual rationale. Unknown tariff correctly stopped no_progress. ACL passed. Do not change assessment prompts, agent contracts, embeddings checkpoint or smoke assertions for this experiment.

Keep one multimodal inference instance for text and vision. Separate Compose file uses the same project name, service aliases, ports, model API IDs, cache and network as the original. Never run the two variants concurrently. Candidate cyankiwi/Qwen3-VL-8B-Instruct-AWQ-4bit on GPU (third-party AWQ checkpoint), initial memory utilization 0.88, context 4096 by default. No reasoning parser for Instruct. Existing Qwen3 embedding and reranker checkpoints on CPU using vllm/vllm-openai-cpu:v0.35.0-x86_64, float32 for CPU portability, same dimension, query prefix and reranking template. CPU runtime support and memory/speed are experimental. Backend remains unchanged except operator disables vLLM thinking template extensions for both LLM and VLM. No reindex or data mutation planned; CPU/GPU numerical variation may affect retrieval, so rerun retrieval smoke first.

From infra, with local inference configuration:

    docker compose -f compose.models.vl8b.yaml --profile download run --rm download llm-vl8b
    docker compose -f compose.models.vl8b.yaml pull embedding reranker
    docker compose -f compose.models.yaml --profile llm --profile embedding --profile reranker stop llm embedding reranker
    docker compose -f compose.models.vl8b.yaml up -d llm
    docker compose -f compose.models.vl8b.yaml logs --tail 80 llm
    docker compose -f compose.models.vl8b.yaml up -d embedding reranker

Set LLM_VLLM_EXTENSIONS=false and VLM_VLLM_EXTENSIONS=false in existing infra/.env (preserve existing credentials, local URL/model IDs and 768 dimension). Recreate backend:

    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.retrieval.smoke
    docker compose -f compose.yaml exec backend python -m app.agent.smoke --diagnostic

Observe GPU memory (nvidia-smi), docker stats, readiness and actual latency. Check structured text and vision separately; existing app.models.smoke requires a pending image and cannot be assumed to pass on fully published corpus. CPU placement plus model change is not a controlled model-only benchmark. Existing GPU stack, original model weights and index preserved. No results yet.

Rollback: stop all experimental services, restore both extensions=true in infra/.env and launch original compose.models.yaml with llm/embedding/reranker; recreate backend. Never use down -v. If GPU model fails initialization, inspect logs before adjusting GPU memory utilization or CPU offload. CPU and GPU image tags are pinned but digest/checkpoint revisions not locked.

References:
- https://huggingface.co/cyankiwi/Qwen3-VL-8B-Instruct-AWQ-4bit
- https://docs.vllm.ai/en/stable/getting_started/installation/cpu/
- https://hub.docker.com/r/vllm/vllm-openai-cpu/tags
