# ADR-012 — Model Selection and Serving Strategy

## Status

Accepted for MVP — 2026-12-12; integrated deployment and bounded load series confirmed 2026-12-13.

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
- CPU inference и CPU offloading — возможные резервные варианты; эксперимент с Qwen3-VL-8B и offloading не позволил запустить модель в текущем бюджете памяти.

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


## Уточнение выбора модели после экспериментов агента (2026-12-13)

Рассмотрена Qwen3-VL-8B-Instruct-AWQ-4bit (чекпойнт cyankiwi) как единая LLM/VLM. Для неё создан отдельный экспериментальный Compose-файл, предусматривающий перенос Embedding и Reranker на CPU и выделение GPU основной модели. По результатам локального запуска Qwen3-VL-8B не поместилась в доступную видеопамять, в том числе при попытке CPU offloading с параметром 2 GiB. Точный этап ошибки и измеренный пик памяти не сохранены; совместная работа CPU-моделей в этом профиле не подтверждена.

**Решение:** сохранить исходную конфигурацию Qwen3.5-4B-AWQ для LLM/VLM и Qwen3-Embedding-0.6B / Qwen3-Reranker-0.6B на GPU. Не разносить текстовую и мультимодальную модели на отдельные экземпляры. Не выполнять переиндексацию из-за данного эксперимента. Экспериментальный профиль остаётся альтернативой, но не является рабочей конфигурацией MVP. См. [эксперимент 8B](../experiments/014-vl8b-cpu-retrieval.md) и [результаты агента](../experiments/012-agent-evidence-workflow.md).

Для компенсации наблюдавшихся ограничений модели выбрана декомпозиция агентного процесса (ADR-009), а не увеличение размера модели. Последний локальный smoke-прогон прошёл все три сценария при сохранении исходной модели; это подтверждает работоспособность выбранного MVP на проверенных сценариях, но не гарантирует качество на произвольных вопросах или под нагрузкой.

Опциональный корпоративный inference сохраняется как отдельная возможность настройки внутри согласованного периметра безопасности. Для LLM и VLM в рекомендуемом локальном профиле по-прежнему используется один экземпляр. Реальное подключение к корпоративному серверу не тестировалось.

## Итоговая ревизия MVP — 2026-12-13

**Итоговый runtime:** infra/compose.demo.yaml, три vLLM v0.35.0 на общей RTX 4070 12 GB: Qwen3.5-4B AWQ (LLM/VLM), Qwen3-Embedding-0.6B, Qwen3-Reranker-0.6B. GPU fractions 0.52/0.16/0.16; max model length 4096/4096/1024; max num seqs 1/4/1; reranker KV cache 256 MiB. Используются eager execution и отключённый prefix caching. Таблица host ports выше относится к первоначальному эксперименту: в интегрированном MVP inference endpoints внутренние, без published ports. Offline flags, локальный HF cache и allowlist ModelTransport; ALLOW_REMOTE_INFERENCE=false в demo. Поддержка согласованного корпоративного endpoint опциональна, не включена и не проверена в этом MVP.

**Нагрузка:** [load results](../load-test-results.md) — 38/38 ответов по контракту; developer concurrency 1/2/4/8, RPS 0,0655/0,0967/0,1120/0,1237. Среднее время 15,2781 → 49,0484 с при росте concurrency 1 → 8. Это короткие closed-loop серии, не максимальный sustained throughput и не production SLA. GPU peak и причинный bottleneck по этому тесту не измерены. [Evaluation](../experiments/017-evaluation.md) фиксирует качество и задержку.

**Ограничения:** [air-gap acceptance](../air-gap-testing.md) отложена, PASS не присвоен. Первичная подготовка требует доступных образов/весов; ревизии весов и digest образов не закреплены полностью. Offline runtime не равнозначен сертифицированной изоляции. Production sizing требует отдельного тестирования.
