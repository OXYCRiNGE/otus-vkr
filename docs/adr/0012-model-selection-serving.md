# ADR-012 — Model selection and serving strategy (proposed; local experiment)

## Context
The platform requires local multimodal extraction, text generation, embeddings and reranking, with no external inference API. The existing application stack is independent from model serving.

## Decision
Evaluate one Qwen3.5-9B multimodal model for LLM/VLM (separate client contracts), Qwen3-Embedding-0.6B with 768 dimensions and Qwen3-Reranker-0.6B. Compared with independent LLM/VLM servers this reduces model instances and potential memory duplication at the expense of workload isolation and independent tuning. vLLM provides continuous batching, paged cache management, HTTP APIs and metrics. Ollama is an alternative for development, not the selected serving target.

Experimental artifact: cyankiwi/Qwen3.5-9B-AWQ-4bit (third-party compressed-tensors checkpoint, approximately 9.09 GB repository; validate provenance, actual quantization and vision quality before acceptance). Official Qwen pooling checkpoints. vLLM image v0.35.0, configurable for driver compatibility. Pin final image digest and model snapshot revisions after verification. No trust-remote-code flag. Model files are cached in a dedicated volume; provisioning is online, inference has HF/Transformers offline flags and telemetry opt-outs. These flags are NOT a network isolation guarantee. Lab ports bind to loopback, no API keys configured, synthetic inputs only. Production deployment must enforce network egress controls and backend-only access. No corpus mounted. No backend change in this increment.

Start with eager execution, one LLM sequence, context 4096, automatic KV-cache dtype, disabled prefix reuse and multimodal processor cache. This is a conservative bring-up profile, not measured throughput or proof of FP8 optimization. Evaluate FP8 KV cache and larger context after baseline; GPU memory and driver compatibility are not yet verified. Embedding and reranker use FP16 for initial GPU tests.

## Local PowerShell procedure
From repository root, cd infra. The file compose.models.yaml defines a separate Compose project (devknowledge-models); always specify -f explicitly. Do not change passwords or remove application volumes.

1. Check GPU: nvidia-smi; wsl --status; docker run --rm --gpus all ubuntu nvidia-smi.
2. Pull image: docker compose -f compose.models.yaml --profile llm pull llm.
3. Download one checkpoint: docker compose -f compose.models.yaml run --rm download llm.
4. Start: docker compose -f compose.models.yaml up -d llm.
5. Inspect logs: docker compose -f compose.models.yaml logs -f llm.
6. When server is ready: docker compose -f compose.models.yaml exec llm python /opt/dk-models/smoke.py llm.
7. Stop llm before testing embedding; repeat download, up, logs, exec, stop for embedding and reranker. Do not run all three on an unmeasured GPU. Named cache persists after stop. Host ports 8001, 8002, 8003 respectively.
8. Record GPU usage (nvidia-smi), snapshot hashes, actual model startup and smoke results. If OOM, inspect logs and memory before reducing context or enabling CPU offload. No deletion of weights or database volumes required.

Smoke: synthetic text/structured JSON, red image as data URL, embeddings dimension 768, Russian rerank ranking. Real hardware execution and accuracy checks pending. Backend connection, air-gapped network enforcement, metrics integration and full lifecycle remain separate tasks.

## References
- https://docs.docker.com/desktop/features/gpu/
- https://docs.vllm.ai/en/stable/deployment/docker/
- https://huggingface.co/cyankiwi/Qwen3.5-9B-AWQ-4bit
- https://huggingface.co/Qwen/Qwen3-Embedding-0.6B
- https://huggingface.co/Qwen/Qwen3-Reranker-0.6B
- https://docs.vllm.ai/en/stable/examples/pooling/score/
- https://docs.vllm.ai/en/stable/models/pooling_models/embed/
