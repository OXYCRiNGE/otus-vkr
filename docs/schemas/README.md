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
- L3: реальные AuthenticationAdapter, AuthorizationService, QueryService, EvidenceAgent, RetrievalService, repositories и ModelClients. Отдельное представление L3 того же Backend описывает Ingestion Pipeline, SourceRegistry, BatchBuilder и Publisher. Bootstrap демостенда относится только к развёртыванию; в Compose CLI выполняется в отдельном одноразовом процессе из того же образа Backend, а не через пользовательский HTTP API.
- L4: реальные классы и функции; AgentState — память запроса, без персистентного LangGraph checkpointer. Guardrails реализованы в контрактах, проверках ACL, verify/coverage и границе QueryResponse, не отдельный сервис.

C4 не является deployment или sequence diagram. TLS, Vault, DMZ, внешние API, балансировка и HA относятся к целевому production, не реализованному стенду. Автономный runtime спроектирован, фактический тест отключения сети отложен.

Draw.io — редактируемый XML; компоновка автоматическая по группам/рядам, может требовать ручного разведения линий при открытии. DSL основан на ранее использованном синтаксисе; визуальное открытие в Structurizr/Draw.io не выполнялось в авторской среде.
