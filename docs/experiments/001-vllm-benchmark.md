# Experiment 001 — Local Model Serving and Multimodal RAG

Дата: 2026-12-12.

## 1. Test Environment

| Parameter | Value |
|---|---|
| GPU | NVIDIA GeForce RTX 4070 |
| VRAM | 12282 MiB |
| Host OS | Windows |
| Container Runtime | Docker Desktop / WSL2 |
| NVIDIA Driver | 621.01 |
| Driver-supported CUDA version | 13.5 |
| Inference Runtime | vLLM 0.35.0 |

## 2. Optimization Experiments

| Experiment | Result |
|---|---|
| Qwen3.5-9B AWQ | Ошибка выделения KV Cache |
| Qwen3.5-4B AWQ | Успешный запуск |
| Индивидуальный запуск Embedding | PASSED |
| Индивидуальный запуск Reranker | PASSED |
| Совместный запуск с автоматическим KV Cache Reranker | Ошибка |
| Уменьшение контекста и batch Reranker | Недостаточно для устранения ошибки |
| Явное выделение 256 МиБ KV Cache Reranker | Успешно |
| Совместный запуск всех моделей | PASSED |

## 3. Resource Consumption

Замеры после совместного запуска и smoke-тестов.

| Metric | Value |
|---|---:|
| Total VRAM | 12282 MiB |
| Used VRAM | 9751 MiB |
| Free VRAM | 2531 MiB |
| VRAM utilization | 79.4% |
| GPU temperature | 40 °C |
| LLM/VLM container RAM | 4.468 GiB |
| Embedding container RAM | 2.765 GiB |
| Reranker container RAM | 2.719 GiB |
| Total container RAM | 9.952 GiB |
| Docker environment RAM limit | 15.48 GiB |

Потребление VRAM включает операционную систему и фоновые приложения. Замеры не являются пиковыми значениями под нагрузкой.

## 4. Functional Testing

| Test | Result |
|---|---|
| Text generation | PASSED |
| Russian language generation | PASSED |
| JSON Schema Structured Output | PASSED |
| Image recognition | PASSED |
| Architecture diagram analysis | Ответ получен |
| Embedding dimension 768 | PASSED |
| Relevant passage reranking | PASSED |
| Simultaneous model serving | PASSED |

## 5. Multimodal RAG Integration Test

Использованы документы корпуса ReportHub:

- architecture.png;
- ADR-019.md;
- confluence_reports.md.

Pipeline:

VLM → Chunking → Embedding → Cosine Similarity → Top 6 → Reranker → Top 4 → LLM.

В тесте использовались восемь текстовых фрагментов, включая описание архитектурной схемы, полученное от VLM.

### Performance

| Operation | Query 1 | Query 2 |
|---|---:|---:|
| VLM | 4.56 s | 4.60 s |
| Query Embedding | 0.04 s | 0.06 s |
| Document Embedding | 0.07 s | 0.07 s |
| Reranking | 0.11 s | 0.13 s |
| LLM generation | 4.53 s | 3.25 s |
| Total pipeline | 9.40 s | 8.13 s |

Среднее время полного pipeline — 8.765 секунды.

Расчётная средняя задержка онлайн-операций моделей без повторной индексации документов — 4.06 секунды. Задержки баз данных, ACL и оркестрации в эту оценку не включены.

### Answer Quality

Первый запрос проверял объединение сведений из архитектурной схемы и ADR-019.

Все четыре ожидаемых факта присутствовали в ответе:

- RabbitMQ — брокер сообщений;
- PostgreSQL — хранилище CSV;
- семь суток — срок хранения;
- HTTP 410 — статус после истечения срока.

Второй запрос проверял получение перечня архитектурных компонентов.

Модель перечислила API Gateway, Report Service, RabbitMQ и PostgreSQL, но ошибочно классифицировала ADR-017 как компонент.

Идентификаторы процитированных источников в обоих ответах валидны.

### Identified Limitations

- Ошибочная классификация архитектурного решения как программного компонента.
- Включение нерелевантных сведений из дополнительных источников.
- Снижение позиции архитектурной схемы при переранжировании первого запроса.
- Необходимость проверки фактической корректности связей, извлечённых VLM.

## 6. Conclusion

Подтверждена функциональная совместимость четырёх ролей моделей при использовании трёх серверов vLLM на одной GPU.

Выбранная конфигурация принята для реализации MVP DevKnowledge AI.

Для уменьшения задержки пользовательских запросов обработка изображений и векторизация документов будут выполняться на этапе индексации.

Для повышения качества ответов предусматриваются типизированная онтология графа знаний, валидация сущностей и отношений, GraphRAG и проверка источников.

Эксперимент не заменяет полноценное нагрузочное тестирование и оценку качества на всём корпусе. Qdrant, Neo4j, LangGraph и ACL в экспериментальном pipeline не использовались.

## 7. Reproduction

Из папки infra:

    docker compose -f compose.models.yaml up -d llm embedding reranker

После готовности серверов:

    docker compose -f compose.models.yaml exec llm python3 /opt/dk-models/smoke.py llm
    docker compose -f compose.models.yaml exec embedding python3 /opt/dk-models/smoke.py embedding
    docker compose -f compose.models.yaml exec reranker python3 /opt/dk-models/smoke.py reranker

Запуск сквозного тестирования:

    python model_pipeline_test.py

Замеры ресурсов:

    nvidia-smi
    docker compose -f compose.models.yaml ps
    docker stats --no-stream