# DevKnowledge AI

**Защищённая мультимодальная платформа корпоративных знаний на основе GraphRAG.**

Итоговый проект программы OTUS «ИИ-архитектор».

DevKnowledge AI помогает разработчикам, аналитикам и архитекторам находить обоснования технических решений в документации, задачах, таблицах и архитектурных схемах. Платформа объединяет семантический поиск и граф знаний, проверяет права на каждом этапе retrieval и возвращает подтверждённый ответ с метаданными источников.

[Архитектурный документ (ADD)](docs/ADD.md) · [ADR](docs/adr/README.md) · [Диаграммы](docs/schemas/README.md) · [Запуск](#быстрый-запуск) · [Результаты](#результаты-экспериментов)

## Возможности

- Мультимодальный ingestion: PDF, DOCX, Markdown, JSON задач, PNG/JPEG; структурный парсинг и локальная VLM для визуальных фрагментов.
- Schema-first граф знаний: компоненты, архитектурные решения, документы и чанки; шесть типов связей с provenance.
- Hybrid GraphRAG: Qdrant, точный поиск, ограниченный обход Neo4j, reranking.
- Управляемый LangGraph: планирование, выбор доказательств, проверка ответа и до двух дополнительных поисков.
- Keycloak OIDC + PKCE, проектный RBAC и ACL документов, чанков и подтверждающих отношений. Права проверяются до передачи контекста модели и при выдаче ответа.
- Локальный inference на одной RTX 4070 12 GB: AWQ, embeddings и reranker.
- OpenTelemetry, Jaeger, Prometheus и пять Grafana-дашбордов.
- Автоматизированное развёртывание синтетического демостенда через Docker Compose.

## Архитектура

```mermaid
flowchart TB
    U["Пользователь"] --> UI["Web UI / Nginx"]
    U --> IAM["Keycloak"]
    UI --> API

    subgraph CP["Control Plane — Backend"]
        API["FastAPI / Authorization / QueryService"] --> AG["EvidenceAgent / LangGraph"]
        AG --> RET["RetrievalService"]
        ING["Ingestion Pipeline"]
    end

    SRC["Документы / локальные экспорты"] --> ING

    subgraph DP["Data Plane"]
        PG[("PostgreSQL — Registry / ACL")]
        NEO[("Neo4j — Graph / Chunks")]
        QD[("Qdrant — Vectors")]
        FS[("Originals")]
        LLM["vLLM — LLM / VLM"]
        EMB["vLLM — Embedding"]
        RR["vLLM — Reranker"]
    end

    API -->|JWKS| IAM
    API -->|Scope / citations| PG
    RET -->|ACL| PG
    RET --> NEO
    RET --> QD
    RET --> EMB
    RET --> RR
    AG --> LLM
    ING --> PG
    ING --> FS
    ING --> NEO
    ING --> QD
    ING --> LLM
    ING --> EMB

    subgraph OB["Observability"]
        OT["OTel Collector"] --> J["Jaeger"]
        P["Prometheus"] -->|Scrape| OT
        G["Grafana"] --> P
    end

    API -.-> OT
    ING -.-> OT
    P -.->|Metrics| LLM
    P -.-> EMB
    P -.-> RR
```

Упрощённое представление MVP. PostgreSQL — источник истины о правах и активных версиях, Neo4j и Qdrant — производные представления. Ingestion выполняется доверенным операторским CLI из Backend, а не пользовательским HTTP API. Все inference endpoints локальны.

Полная архитектура, включая отдельную БД Keycloak, сетевые зоны и целевое корпоративное развёртывание, представлена в [ADD](docs/ADD.md) и исходных диаграммах:

| Диаграмма | Файл |
|---|---|
| C4 L1–L4 | [Structurizr DSL](docs/schemas/workspace.dsl) / [Draw.io](docs/schemas/workspace.drawio) |
| Deployment | [Локальный MVP и целевая архитектура](docs/schemas/deployment.drawio) |
| Sequence | [Запрос и ACL-aware retrieval](docs/schemas/sequence-graphrag.drawio) |
| ER | [Registry, RBAC и межхранилищная модель](docs/schemas/er-model.drawio) |
| Data Flow | [Ingestion и Query](docs/schemas/data-flow.drawio) |
| Knowledge Ontology | [Узлы, отношения и provenance](docs/schemas/knowledge-ontology.drawio) |
| State Machine | [LangGraph](docs/schemas/langgraph-state-machine.drawio) |

## Технологический стек

| Слой | Технологии |
|---|---|
| Backend | Python, FastAPI, Uvicorn, Pydantic |
| Orchestration | LangGraph 1.0.10 |
| Frontend | HTML/CSS/JavaScript, Nginx, keycloak-js |
| IAM | Keycloak 26.8.2 |
| Storage | PostgreSQL 16, Neo4j 5.26 Community, Qdrant 1.13.4 |
| Parsing | PyMuPDF, python-docx, Pillow |
| Inference | vLLM 0.35.0 |
| Observability | OpenTelemetry, Jaeger 2.23.0, Prometheus 3.17.0, Grafana 13.4.0 |
| Infrastructure | Docker Compose |

### Модельный runtime

| Роль | Модель | Формат весов | GPU memory utilization |
|---|---|---|---:|
| LLM / VLM | cyankiwi/Qwen3.5-4B-AWQ-4bit | AWQ INT4 | 0.52 |
| Embedding | Qwen/Qwen3-Embedding-0.6B | FP16 | 0.16 |
| Reranker | Qwen/Qwen3-Reranker-0.6B | FP16 | 0.16 |

LLM и VLM используют один экземпляр мультимодальной модели. Embedding dimension — 768. Доли GPU memory utilization являются настройками vLLM, а не замерами фактического потребления. Подробности выбора и ограничения — [ADR-012](docs/adr/0012-model-selection-serving.md).

## Быстрый запуск

### Требования

- Docker Compose v2 и Linux-контейнеры; на Windows — Docker Desktop с WSL2.
- NVIDIA GPU с поддержкой контейнерного GPU-доступа. Проверенный стенд: RTX 4070 12 GB, i7-12700K, 32 GB RAM.
- Достаточно места для образов, весов и данных; для первичной подготовки — Интернет или доступ к разрешённым зеркалам.

Если уже запущен другой профиль DevKnowledge AI, остановите его перед запуском demo, чтобы освободить GPU и host-порты. Не удаляйте его тома.

### 1. Запустить стек

```sh
git clone https://github.com/OXYCRiNGE/otus-vkr.git
cd otus-vkr
docker compose -f infra/compose.demo.yaml up -d --build
docker compose -f infra/compose.demo.yaml ps -a
```

Ручное создание `.env`, миграция БД, загрузка моделей и назначение тестовых ролей для demo не требуются. При первом запуске выполняются подготовка моделей и индексация 15 синтетических источников; последующий запуск использует сохранённые данные. Индексация зависит от результатов модели: при недостаточном подтверждении обязательных фактов публикация может завершиться отказом.

Дождитесь успешного завершения одноразовых задач подготовки и запуска Backend/Frontend. Подробности и восстановление после ошибок: [инструкция запуска](docs/demo-bootstrap.md).

### 2. Открыть интерфейс

| Сервис | Адрес |
|---|---|
| DevKnowledge AI | http://localhost:3000 |
| Backend / Swagger | http://localhost:8000/docs |
| Keycloak | http://localhost:8080 |
| Grafana | http://localhost:3001 |
| Jaeger | http://localhost:16686 |
| Prometheus | http://localhost:9090 |

Используйте именно localhost:3000 для Web UI. Все опубликованные порты привязаны к loopback; inference и БД доступны внутри Docker-сетей. Swagger может зависеть от внешних ресурсов; локальный Web UI поставляется без CDN.

### 3. Проверить готовность и остановить

```sh
curl http://localhost:8000/health/live
curl http://localhost:8000/health/ready
docker compose -f infra/compose.demo.yaml logs --tail=80 backend
```

Readiness подтверждает базовые зависимости, не качество ответа и не полную готовность всех моделей. Grafana использует сохранённый локальный пароль; настройка и диагностика описаны в [Observability](docs/observability.md).

Остановка с сохранением данных:

```sh
docker compose -f infra/compose.demo.yaml down
```

Не используйте `down -v` для обычного перезапуска: удаление томов уничтожает данные и кэш моделей.

## Демонстрация разграничения доступа

Учебный проект — **ReportHub**. Открытая архитектурная схема связывает Report Service с ADR-017. Закрытый PDF содержит причину перехода на очередь и доступен только разработчику.

| Тестовая учётная запись | Demo-пароль | Роль |
|---|---|---|
| developer | DeveloperDemo2026! | developer |
| employee | EmployeeDemo2026! | employee |

Пароли выше предназначены исключительно для синтетического локального демостенда. Не используйте их с реальными данными или при публикации сервиса в сеть.

Войдите в Web UI, выберите ReportHub и задайте вопрос:

> Почему сервис отчётов перевели на очередь?

| Пользователь | Ожидаемый результат по проверенному сценарию |
|---|---|
| developer | Обоснование: формирование отчёта занимало 95 секунд при HTTP timeout 30 секунд; citation ADR-017.pdf, версия 1, страница 1 |
| employee | `insufficient_evidence`: нейтральный ответ о недостатке подтверждений, пустой список sources |

Выйдите из первой учётной записи и войдите под второй либо используйте отдельные браузерные профили. ACL проверяется сервером независимо от интерфейса. Fresh indexing может изменить качество извлечения, поэтому результаты не гарантируются для каждого повторного запуска.

### API

`POST /api/v1/query` принимает access token Keycloak в заголовке Authorization: Bearer и JSON:

```json
{
  "project_id": "reporthub",
  "question": "Почему сервис отчётов перевели на очередь?"
}
```

Ответ содержит `status` (`answered` или `insufficient_evidence`), `answer` и `sources` (filename, version, locator, nullable page). Прямое скачивание оригинала через API не реализовано. Отсутствующий/невалидный JWT — 401, запрещённый доступ — 403, невалидное тело — 422, известная техническая ошибка — 503.

## Результаты экспериментов

### Vector RAG vs GraphRAG

Синтетический корпус ReportHub: в исходной индексации 15 источников, 91 чанк, 122 evidence edges. Сравнение — 48 измеренных прогонов, 20 основных наблюдений на режим, дополнительные кейсы учитываются отдельно.

| Метрика | Vector RAG | GraphRAG |
|---|---:|---:|
| Status accuracy | 60% | 100% |
| Lexical fact recall | 33.33% | 77.78% |
| Citation source recall | 33.33% | 66.67% |
| Final-context source recall | 66.67% | 100% |
| ACL checks (включая optional case) | 24/24 | 24/24 |
| Mean latency | 7.13 s | 12.43 s |

GraphRAG увеличил полноту извлечения разрешённых доказательств при росте средней задержки на 74.29%. Ручной разбор пяти основных кейсов: Vector RAG — 3 корректных, GraphRAG — 4 корректных и 1 частичный. Status accuracy не равна семантической точности. Результаты ограничены учебными сценариями.

[Полный отчёт evaluation](docs/experiments/017-evaluation.md) · [Индексация корпуса](docs/experiments/009-corpus-indexing.md)

### Нагрузочное тестирование

RTX 4070 12 GB, локальный Compose, реальные authenticated HTTP-запросы.

| Роль | Параллельные клиенты | Запросы | RPS | Средняя latency |
|---|---:|---:|---:|---:|
| developer | 1 | 8/8 | 0.0655 | 15.28 s |
| developer | 2 | 8/8 | 0.0967 | 19.65 s |
| developer | 4 | 8/8 | 0.1120 | 29.33 s |
| developer | 8 | 8/8 | 0.1237 | 49.05 s |
| employee | 2 | 6/6 | 0.0706 | 25.77 s |

38/38 запросов получили валидные ответы HTTP 200; технических ошибок и тайм-аутов не было. Максимальная наблюдавшаяся задержка — 64.67 s. Это короткие closed-loop серии, не измерение максимальной устойчивой нагрузки или production SLA.

[Отчёт о нагрузке](docs/load-test-results.md) · [Методика](docs/load-testing.md)

## Observability и тестирование

В Grafana доступны пять provisioned dashboards: API, Agent, Inference, Security, Ingestion. Jaeger показывает локальные трейсы HTTP-запросов и агентных операций; Prometheus собирает метрики Collector и трёх vLLM. Проверены транспорт OTLP, отображение дашбордов, 5/5 scrape targets и экспорт application counter. Промпты, ответы и исходные документы не включаются в предусмотренные атрибуты телеметрии.

Проверка транспорта на работающем demo:

```sh
docker compose -f infra/compose.demo.yaml --profile diagnostics run --rm --no-deps telemetry-smoke
```

Пример целевых unit-тестов (PowerShell, из корня, с запущенным Backend):

```powershell
Get-Content -Raw -Encoding UTF8 tests/test_evidence_agent.py | docker compose -f infra/compose.demo.yaml exec -T backend python -
Get-Content -Raw -Encoding UTF8 tests/test_query_api.py | docker compose -f infra/compose.demo.yaml exec -T backend python -
Get-Content -Raw -Encoding UTF8 tests/test_telemetry.py | docker compose -f infra/compose.demo.yaml exec -T backend python -
```

Подробности и оставшиеся проверки — [Observability](docs/observability.md), [evaluation regression](docs/experiments/017-evaluation.md). Тесты не следует запускать с удалением рабочего корпуса.

## Структура репозитория

```text
backend/              FastAPI, security, ingestion, retrieval, agent, telemetry
frontend/             Web UI, Nginx, OIDC
infra/                Docker Compose, migrations, model serving, observability
data/                 Синтетический корпус ReportHub
tests/                Unit, integration, evaluation, security, load
docs/
  ADD.md              Architecture Design Document
  adr/                13 архитектурных решений
  schemas/            Structurizr DSL и Draw.io
  experiments/        Протоколы и результаты экспериментов
  load-test-results.md
  observability.md
  air-gap-testing.md
```

## Документация

| Документ | Содержание |
|---|---|
| [ADD](docs/ADD.md) | Единое описание архитектуры и соответствия заданию |
| [ADR](docs/adr/README.md) | Архитектурные решения, альтернативы, реализация |
| [Архитектурные схемы](docs/schemas/README.md) | C4, Deployment, Sequence, ER, DFD, Ontology, State Machine |
| [Руководство запуска](docs/demo-bootstrap.md) | Подготовка demo, учётные записи, восстановление |
| [Ingestion](docs/ingestion.md) | Контракты обработки документов |
| [Evaluation](docs/experiments/017-evaluation.md) | Сравнение retrieval и качества ответов |
| [Нагрузочный отчёт](docs/load-test-results.md) | RPS, latency, результаты ACL smoke |
| [Observability](docs/observability.md) | Метрики, трейсы, dashboards, проверка |
| [Air-gap](docs/air-gap-testing.md) | Протокол автономного режима |

## Границы MVP

Платформа предназначена для локальной демонстрации на синтетических данных. Реализованы первичная публикация документов и защищённый GraphRAG, но не полный lifecycle обновления/удаления и не персистентная история сообщений. Модели работают локально, однако фактический disconnected runtime и чистый повторный запуск ещё требуют приёмки. Production TLS, Vault, LB, HA, централизованное управление секретами и egress policy представлены как целевая архитектура, а не готовая конфигурация. Часть расширенных проверок безопасности и Observability отложена; точный перечень приведён в ADD.

Не разворачивайте текущий demo-профиль с реальными корпоративными данными и не публикуйте его интерфейсы за пределами localhost.
