# ADR-012 — Model Selection and Serving Strategy

## Status

Accepted for MVP — 2026-12-12.

## Context

Система DevKnowledge AI требует локального выполнения текстового и мультимодального инференса, векторизации документов и переранжирования результатов поиска без передачи корпоративных данных во внешние inference API.

Необходимо обеспечить совместную работу моделей на одной GPU с 12 ГБ VRAM.

## Decision

Использовать vLLM версии 0.35.0 в качестве единого inference runtime.

| Role | Model | Precision |
|---|---|---|
| LLM | cyankiwi/Qwen3.5-4B-AWQ-4bit | INT4 AWQ |
| VLM | cyankiwi/Qwen3.5-4B-AWQ-4bit | INT4 AWQ |
| Embedding | Qwen/Qwen3-Embedding-0.6B | FP16 |
| Reranker | Qwen/Qwen3-Reranker-0.6B | FP16 |

LLM и VLM используют один экземпляр мультимодальной модели с отдельными клиентскими контрактами.

Размерность эмбедингов — 768.

Первоначально рассматривалась Qwen3.5-9B AWQ, однако при экспериментальном развёртывании модель не смогла инициализировать KV Cache в доступном бюджете видеопамяти. Для MVP выбрана Qwen3.5-4B AWQ.

### Runtime Configuration

| Parameter | LLM/VLM | Embedding | Reranker |
|---|---:|---:|---:|
| GPU memory utilization | 0.52 | 0.16 | 0.16 |
| Max model length | 4096 | 4096 | 1024 |
| Max num sequences | 1 | 4 | 1 |
| Max batched tokens | 1024 | Default | 1024 |
| KV Cache memory | Auto | Auto | 256 MiB |
| CPU offloading | 0 | 0 | 0 |
| Host port | 8001 | 8002 | 8003 |

Для Reranker применяется явное выделение памяти KV Cache, поскольку автоматическое профилирование при совместном запуске моделей завершалось ошибкой.

### Deployment and Security

Модели развёртываются в отдельном Docker Compose project — devknowledge-models.

Веса хранятся в выделенном Docker volume. Скачивание выполняется отдельно от инференса. При инференсе используются offline-флаги Hugging Face и Transformers, а также отключение телеметрии.

Offline-флаги не заменяют сетевую изоляцию. При интеграции с backend необходимо обеспечить внутренний сетевой доступ и ограничение исходящих соединений.

В экспериментальной конфигурации порты доступны только через loopback-интерфейс хоста. Используются синтетические документы.

Для воспроизводимости релизной конфигурации необходимо зафиксировать digest Docker-образа и ревизии чекпойнтов. AWQ-чекпойнт распространяется сторонним автором и требует проверки происхождения.

## Alternatives

- Qwen3.5-9B AWQ — отклонена для текущей аппаратной конфигурации из-за недостаточного бюджета VRAM.
- Отдельные LLM и VLM — увеличивают потребление вычислительных ресурсов.
- Ollama — допустимый инструмент локальной разработки, но не выбранный inference runtime.
- CPU inference и CPU offloading — резервные варианты при недостатке VRAM.

## Consequences

### Positive

- Локальное выполнение всех AI-операций.
- Совместная работа трёх inference-серверов на одной GPU.
- Поддержка мультимодальности и Structured Output.
- Снижение требований к видеопамяти благодаря квантованию.
- HTTP API для интеграции с backend.
- Возможность сбора метрик vLLM.

### Negative

- Ограниченный размер контекста.
- Потенциальное снижение качества относительно модели 9B.
- Общая GPU для нескольких inference-серверов.
- Необходимость проверки извлечённых сущностей, отношений и ссылок на источники.
- Стабильность под параллельной нагрузкой пока не подтверждена.

## Validation

Все модели прошли индивидуальные smoke-тесты и повторные функциональные тесты при совместном запуске.

Сквозное тестирование мультимодального RAG выполнено на документах ReportHub. Подтверждена возможность объединения информации из архитектурной схемы и текстовых документов.

Результаты экспериментов: ../experiments/001-vllm-benchmark.md.

## References

- https://docs.vllm.ai/
- https://huggingface.co/cyankiwi/Qwen3.5-4B-AWQ-4bit
- https://huggingface.co/Qwen/Qwen3-Embedding-0.6B
- https://huggingface.co/Qwen/Qwen3-Reranker-0.6B

## Optional corporate inference (2026-12-13)

Retain local vLLM as default; allow explicitly configured approved corporate inference endpoints inside the security perimeter, independently per role. No automatic external fallback. API keys remain deployment secrets. Compatibility requirements and migration precautions: [remote inference](../experiments/013-remote-inference.md). Remote integration is not yet validated.
