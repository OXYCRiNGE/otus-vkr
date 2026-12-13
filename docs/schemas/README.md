# C4 — фактическая архитектура MVP

Согласованные исходники: [Structurizr DSL](workspace.dsl) и [Draw.io](workspace.drawio).
Обе версии сформированы из одной модели; шесть представлений: L1, L2, L3 Query Backend,
L3 Ingestion, L4 EvidenceAgent, дополнительные контракты безопасности.

Основание: main 9218edb3d93e3e0fcf2e9cabcddc96cf8ff8206c; infra/compose.demo.yaml, frontend/app.js и nginx.conf,
backend/app/api, query_service.py, security, retrieval/search.py, agent/workflow.py,
ingestion/registration.py, batch.py, publication.py, infra/demo/bootstrap.py,
infra/observability/prometheus.yaml.

- L1: developer и employee — разные области ACL; оператор готовит локальный корпус. Битрикс24 и Confluence представлены учебными экспортами, ERP и корпоративные каналы — цель.
- L2: Nginx объединён с frontend, не отдельный продукт API Gateway. Keycloak с собственной PostgreSQL. HTTP API только чтение; ingestion — часть логического Backend и выполняется доверенным операторским CLI. Control Plane — Backend; Data Plane — хранилища и модельные серверы. Prometheus собирает метрики Collector и всех трёх vLLM.
- L3: реальные AuthenticationAdapter, AuthorizationService, QueryService, EvidenceAgent, RetrievalService, repositories и ModelClients. Отдельное представление L3 того же Backend описывает Ingestion Pipeline, SourceRegistry, BatchBuilder и Publisher. В Compose операторский CLI выполняется в отдельном одноразовом процессе из того же образа Backend, а не через пользовательский HTTP API. Вспомогательные механизмы подготовки демостенда исключены из архитектурных схем.
- L4: реальные классы и функции; AgentState — память запроса, без персистентного LangGraph checkpointer. Guardrails реализованы в контрактах, проверках ACL, verify/coverage и границе QueryResponse, не отдельный сервис.

C4 не является deployment или sequence diagram. TLS, Vault, DMZ, внешние API, балансировка и HA относятся к целевому production, не реализованному стенду. Автономный runtime спроектирован, фактический тест отключения сети отложен.

Draw.io — редактируемый XML; компоновка автоматическая по группам/рядам, может требовать ручного разведения линий при открытии. DSL основан на ранее использованном синтаксисе; визуальное открытие в Structurizr/Draw.io не выполнялось в авторской среде.

## Deployment

[deployment.drawio](deployment.drawio) — две редактируемые страницы:

- **Локальный MVP:** одна рабочая станция (i7-12700K, 32 GB DDR4, RTX 4070 12 GB), Windows 11 / Docker Desktop WSL2. Фактические runtime-сервисы, loopback-порты, сетевые принадлежности, внутренние сети и тома; три vLLM на общей GPU, значения gpu-memory-utilization — параметры запуска, не измерение потребления. Collector принимает OTLP, Jaeger хранит ограниченный объём трейсов в памяти, Prometheus собирает Collector и vLLM, Grafana читает Prometheus. Operator UI указан в панели host-портов и на соответствующих контейнерах; это не отдельный gateway. Подготовительные задачи намеренно не изображены.
- **Целевой корпоративный контур:** DMZ с reverse proxy/LB, внутренняя сеть приложений, отдельные зоны данных, inference и observability, Vault и защищённый административный доступ. Проектное представление, не подтверждение реализованной HA, TLS/mTLS, Vault или сетевых политик. Число реплик и GPU требует sizing; локальные нагрузочные тесты не доказывают production SLA.

Источник: infra/compose.demo.yaml, frontend/nginx.conf, infra/observability/{otel-collector,jaeger,prometheus}.yaml и [результаты нагрузки](../load-test-results.md). Offline runtime acceptance отложена. Диаграммы описывают рабочие компоненты, а не шаги подготовки окружения. Схема построена в XML с фиксированными координатами; проверены идентификаторы и endpoints связей, визуальное открытие в Draw.io не выполнялось.

## Sequence Diagram

[sequence-graphrag.drawio](sequence-graphrag.drawio) — две страницы: полный пользовательский запрос и ACL-aware retrieval. Фактический POST /api/v1/query, OIDC Authorization Code + PKCE, JWT и current_scope до агента; plan → initial → assess → select_evidence → verify → coverage, условные refine/followup (до двух), final_recheck и citations. Возвращается проверенный draft, без новой генерации после verify/coverage. При insufficient_evidence — фиксированный текст и пустой sources; JWT — 401, запрет доступа — 403, технический сбой — 503, валидация тела — 422. Вторая страница: embedding, Qdrant prefilter, Neo4j bounded BFS с provenance, rerank и бюджет контекста. Повторяющиеся ACL-проверки сгруппированы, телеметрия асинхронна.

Основание: backend/app/api/query.py, security/dependencies.py, query_service.py, agent/workflow.py, retrieval/search.py, telemetry.py, frontend/app.js, nginx.conf. Визуальное открытие в Draw.io не выполнялось.

## ER Diagram

[er-model.drawio](er-model.drawio) — две страницы, физическая реляционная схема и межхранилищная модель.

- PostgreSQL: десять таблиц из миграции 0001 (включая schema_migrations), PK/FK, составное членство проекта и роли, ACL документа, версии, active/pending FK и вычисляемое представление authorized_document_versions. Активная версия может ссылаться только на READY; ACL берётся из актуального реестра. Роли читаются из project_member_roles в запросе SCOPE_SQL, а не из колонок самого представления. Sessions хранит только метаданные; в текущем query API нет сохранения истории сообщений.
- Neo4j: Document идентифицируется проектом, документом и версией; Chunk — проектом и chunk_id; Component/Decision — проектом и entity_id. Шесть типов отношений, каждое имеет provenance и ACL metadata. Видимость канонических сущностей определяется разрешёнными доказательствами, а не самим наличием узла.
- Qdrant: knowledge_chunks_v1, UUID точки = chunk_id, 768-мерный embedding, Cosine, шесть индексируемых полей payload. Текст хранится в Neo4j, не в payload. Связи с PostgreSQL и Neo4j логические, без физических межбазовых FK; публикация и проверки Backend обеспечивают согласованность. При staging наличие точки или ребра не означает доступность версии.
- Оригиналы связаны через file_ref. Telemetry хранится вне registry (Prometheus/Jaeger). Таблицы messages и audit_logs отсутствуют; не выдаём их за реализованные.

Основание: infra/migrations/0001_registry.sql, backend/app/graph_models.py, repositories/{registry,graph,vector}.py и config.py. Визуальное открытие в Draw.io не выполнялось; связи проверены на наличие целевых элементов.

## Data Flow Diagram

[data-flow.drawio](data-flow.drawio) — две страницы, отражающие фактические потоки данных.

- **Ingestion / публикация:** доверенная операторская регистрация исходника и ACL, сохранение оригинала, детерминированный parse/normalize, отдельные текстовая и визуальная ветви, extraction/resolution, проверка FactJudge, VersionGraph и embeddings. Только поддержанные факты публикуются; текстовые чанки сохраняются как evidence, visual chunks формируются из подтверждённых фактов. Publisher блокирует pending snapshot, очищает частичный staging этой версии, пишет и проверяет Neo4j/Qdrant, сохраняет отчёт. PostgreSQL transaction (READY + active_version) — точка видимости. Ошибка оставляет FAILED pending version невидимой. Реализована первичная публикация, не полноценный автоматический lifecycle обновления/удаления.
- **Query / GraphRAG:** OIDC, JWT и входной контракт, актуальный scope, план, embedding, vector prefilter, ACL-aware exact/BFS, rerank разрешённых passages, evidence verification и coverage, до двух follow-up, final ACL и citation lookup. JWT не передаётся моделям; контекст ограничен 2560 UTF-8 bytes. Телеметрия асинхронна, без закрытого содержимого. Пунктирные обмены с ↔ обозначают объединённые request/response flows; это DFD, а не порядок отдельных вызовов (см. Sequence).

Основание: backend/app/ingestion/{registration,parsers,visual,batch,publication}.py, agent/workflow.py, retrieval/search.py, query_service.py, repositories и telemetry.py. Подготовительные задачи окружения исключены. Проверены endpoints связей; визуальное открытие в Draw.io не выполнялось.

## Knowledge Ontology и LangGraph State Machine

- [knowledge-ontology.drawio](knowledge-ontology.drawio): четыре фактических типа узлов, шесть отношений, идентификаторы, provenance и ACL. Document идентифицируется проектом, документом и версией; Chunk — проектом и chunk_id; Component/Decision — проектом и entity_id. Канонические узлы видимы только при разрешённом подтверждении. Источник истины — PostgreSQL.
- [langgraph-state-machine.drawio](langgraph-state-machine.drawio): восемь реализованных узлов StateGraph, все условные переходы, приоритет stop_reason, до двух follow-up, guard и cooperative deadline. JWT/входной контракт и финальная проверка QueryService находятся вне StateGraph. Технические исключения прерывают выполнение, а не переходят в вымышленный узел safe_response. AgentState не сохраняется между запросами.

Основание: backend/app/graph_models.py, repositories/graph.py, agent/workflow.py, query_service.py. Проверены идентификаторы и endpoints; визуальное открытие Draw.io не выполнялось.
