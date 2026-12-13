# Architecture Design Document — DevKnowledge AI

**Защищённая мультимодальная платформа корпоративных знаний на основе GraphRAG**

| Атрибут | Значение |
|---|---|
| Проект | DevKnowledge AI |
| Программа | OTUS «ИИ-архитектор», итоговый проект |
| Версия документа | 1.0 |
| Дата | 13.12.2026 |
| Состояние | Реализованный MVP и целевая архитектура |
| Базовая ревизия исходников | cace4533dc518d5b73e4d6405ddf013a9805c91b |
| Демонстрационный домен | ReportHub (синтетический корпоративный корпус) |

Документ объединяет принятые архитектурные решения, требования, компоненты, потоки данных, безопасность, эксплуатацию и результаты проверки MVP. Исходные диаграммы доступны в редактируемом виде. Фактическое локальное развёртывание отделено от целевой корпоративной архитектуры. Зафиксированные результаты получены в ранее выполненных экспериментах, а не при подготовке данного документа.

## 1. Назначение и бизнес-контекст

Знания о программном продукте распределены между проектной документацией, архитектурными решениями (ADR), задачами, спецификациями, таблицами и изображениями. Обычный семантический поиск может найти тематически близкий фрагмент, но не установить причинно-следственную связь между компонентом, архитектурным решением и его обоснованием. Новому сотруднику приходится вручную сопоставлять несколько источников, причём часть документов может быть недоступна по его роли.

DevKnowledge AI предоставляет единый интерфейс вопросов к знаниям проекта. Система сочетает семантический поиск, поиск по точным идентификаторам и обход графа подтверждённых связей. Ответ формируется только по разрешённым доказательствам, сопровождается метаданными источников либо сообщает о недостаточности подтверждений.

**Ценность:** сокращение ручного поиска при onboarding и сопровождении систем, проверяемость ответов и сохранение разграничения доступа при объединении знаний. Количественная экономия рабочего времени пользователей в рамках MVP не измерялась.

### 1.1. Заинтересованные стороны

| Сторона | Потребность |
|---|---|
| Разработчики, системные аналитики, архитекторы | Поиск причин решений, зависимостей и ограничений; ссылки на первоисточники |
| Новые сотрудники, тестировщики, владельцы продуктов | Самостоятельное изучение доступных знаний проекта |
| Владельцы документации | Сохранение происхождения, актуальности и прав источников |
| ИБ | Локальность обработки, недоступность закрытых данных в retrieval, контексте и ответе |
| DevOps / оператор | Управляемая индексация, повторяемое развёртывание, диагностика, контроль нагрузки |

Основание: [целевые пользователи](requirements/stakeholders.md), [границы MVP](01-mvp.md).

### 1.2. Сквозной сценарий

В учебном проекте ReportHub архитектурная схема связывает Report Service с решением ADR-017, а закрытый PDF содержит причину перехода на очередь: формирование отчёта занимало 95 секунд при HTTP timeout 30 секунд. Схема доступна команде, обоснование — только группе разработки.

Один и тот же вопрос «Почему сервис отчётов перевели на очередь?» задаётся в двух независимых сессиях. Developer получает подтверждённое обоснование с цитатой ADR-017.pdf (v1, page 1). Employee получает нейтральный ответ о недостаточности доказательств без закрытого текста или имени недоступного источника. Это подтверждённый сценарий [оценки](experiments/017-evaluation.md), а не обещание универсальной точности. Первоначальная постановка предусматривала частичный ответ с открытой ссылкой; фактический контракт MVP при недостаточности evidence возвращает фиксированный текст и пустой sources.

## 2. Архитектурные требования и границы

| ID | Требование | Состояние MVP |
|---|---|---|
| F-01 | Аутентификация и выбор доступного проекта | Keycloak, проектный RBAC |
| F-02 | Обработка текстовых и визуальных источников | Операторский ingestion PDF, DOCX, MD, JSON, PNG/JPEG |
| F-03 | Связать компонент, решение и исходный фрагмент | Schema-first Neo4j; provenance |
| F-04 | Семантический и графовый поиск | Qdrant + bounded traversal Neo4j |
| F-05 | Управляемый агентный цикл | LangGraph, условные переходы и follow-up |
| F-06 | Ответ с подтверждениями или нейтральное воздержание | QueryResponse, verification и coverage |
| F-07 | Управление видимостью версии документа | Первичная публикация и fail-closed read path |
| N-01 | Обработка без внешних AI API | Локальный runtime; disconnected acceptance отложена |
| N-02 | Разграничение доступа до передачи данных в модель | Реализовано, проверено на выбранных ACL-сценариях |
| N-03 | Наблюдаемость приложения и inference | OTel, Jaeger, Prometheus, Grafana |
| N-04 | Работа на доступном оборудовании | Одна RTX 4070 12 GB, AWQ |
| N-05 | Измерение качества и производительности | Сравнительная оценка и короткие load-серии выполнены |
| N-06 | Сегментация корпоративного развёртывания | Целевой Deployment; TLS/Vault/LB/HA не реализованы локально |

MVP ориентирован на один учебный проект с двумя ролями; схема данных поддерживает project_id и проектные членства. Не заявлены: интеграция с реальными ERP/CRM/корпоративными каналами, пользовательская загрузка/открытие файлов, универсальная обработка любых документов, персистентная история чата, автоматическое обновление активных документов, глобальное разрешение противоречий, production SLA. Поддержка локальных экспортов не равна live API-интеграции.

Архитектурные приоритеты: безопасность доступа важнее полноты ответа; точность извлечённых связей важнее автоматического связывания неоднозначных сущностей; локальность важнее максимального размера модели. Для времени ответа и нагрузки в MVP измеряются фактические значения без выдуманных целевых SLA.

## 3. Архитектурный подход

### 3.1. Выбор архитектуры

| Альтернатива | Решение и аргументация |
|---|---|
| Только Vector RAG | Оставлен baseline; недостаточен для ряда междокументных связей |
| Неограниченный графовый поиск / произвольный Cypher от LLM | Отклонён: сложнее обеспечить ACL, предсказуемый бюджет и безопасность |
| Hybrid GraphRAG | Выбран: семантические seeds, точные сущности, ограниченный BFS, общий reranker |
| Линейная chain | Отклонена: недостаточный контекст требует условного поиска и повторной проверки |
| Мультиагентная система | Не требуется для MVP; один контролируемый LangGraph упрощает диагностику и авторизацию |
| Внешний SaaS inference | Не выбран для защищённого контура; локальные модели обрабатывают данные без внешних API |
| Schema-less graph | Отклонён: неконтролируемые типы сущностей и отношений усложняют качество и ACL |

Детальная аргументация сохранена в [13 ADR](adr/README.md).

### 3.2. C4: уровни абстракции

Единая C4-модель: [Structurizr DSL](schemas/workspace.dsl), [Draw.io](schemas/workspace.drawio). Описание и правила чтения: [README схем](schemas/README.md).

| Представление | Содержание |
|---|---|
| L1 System Context | Разработчик, сотрудник, оператор, DevKnowledge AI, локальные источники и учебные экспорты; будущие корпоративные интеграции обозначены отдельно |
| L2 Containers | Web UI / Nginx, Keycloak, Backend, PostgreSQL приложения и IAM, Neo4j, Qdrant, originals volume, три inference endpoints, observability |
| L3 Query | API Routers, AuthenticationAdapter, AuthorizationService, QueryService, EvidenceAgent, RetrievalService, repositories, ModelClients и Telemetry |
| L3 Ingestion | SourceRegistry, BatchBuilder, Publisher и совместно используемые модельные/телеметрические клиенты |
| L4 Code | EvidenceAgent.run, AgentState, типизированные контракты, вложенные функции узлов, guard и EvidenceResult |
| Security contracts | AuthenticatedIdentity, AccessScope, AuthorizedVersion, RegistryRepository и final recheck |

**User Access:** браузерный интерфейс, reverse proxy и IAM. **Control Plane:** Backend, управляющий индексацией, поиском, авторизацией, вызовами моделей и границей ответа. **Data Plane:** источники, registry, граф, векторный индекс и inference. **Observability:** отдельный локальный поток сигналов, не участвующий в формировании знания.

Ingestion является частью логического Backend; запускается доверенным операторским CLI, не пользовательским REST endpoint. Вспомогательные задачи подготовки демостенда не входят в архитектурные представления. В MVP нет самостоятельного API Gateway-продукта: его функцию маршрутизации выполняет Nginx, а авторизация реализована в Backend.

### 3.3. Ответственность компонентов

| Компонент | Назначение |
|---|---|
| Web UI / Nginx | Вход через OIDC, список проектов, чат, отображение ответа и метаданных citations; reverse proxy |
| Keycloak | Учетные записи и выпуск JWT; собственная PostgreSQL |
| FastAPI / QueryService | API, валидация, проверка identity и scope, граница публичного ответа |
| EvidenceAgent | Планирование, conditional retrieval, доказательность и контроль завершения |
| RetrievalService | ACL prefilter, exact lookup, bounded BFS, dedup, rerank и сбор контекста |
| SourceRegistry / BatchBuilder / Publisher | Регистрация, нормализация, извлечение и валидация, публикация версии |
| PostgreSQL приложения | Авторитетные права, роли, членства, метаданные и состояния версий |
| Neo4j | Чанки, канонические узлы, граф связей и происхождение доказательств |
| Qdrant | 768-мерные векторы и фильтруемые метаданные доступа |
| Originals Storage | Защищённые оригиналы и отчёты индексации |
| Local inference | LLM/VLM, embedding, reranker |
| OTel / Jaeger / Prometheus / Grafana | Трейсы, метрики и эксплуатационные дашборды |

## 4. Модель данных и онтология

Схемы: [ER Diagram](schemas/er-model.drawio), [Knowledge Ontology](schemas/knowledge-ontology.drawio). Источник физической схемы PostgreSQL — `infra/migrations/0001_registry.sql`.

### 4.1. PostgreSQL — authoritative registry

Десять таблиц: users, roles, projects, project_members, project_member_roles, documents, document_versions, document_acl, sessions и schema_migrations.

- Identity сопоставляется по уникальной паре (issuer, subject), не по отображаемому username.
- project_members определяет членство; project_member_roles — роли только внутри этого членства.
- document_acl связывает документ и разрешённые роли.
- documents содержит active_version, pending_version, acl_revision и lifecycle_status.
- document_versions хранит content_hash, pipeline_version, file_ref, indexing_status.
- Составной FK active_version_ready_fk допускает только ссылку на READY-версию.
- authorized_document_versions — вычисляемое представление разрешённых активных версий; роли для scope читаются в согласованном SQL-запросе.
- sessions хранит метаданные членства и создания; постоянное сохранение истории сообщений не реализовано.

Состояния документа: ACTIVE, DELETING, DELETED. Состояния версии: PENDING, INDEXING, READY, FAILED. Полный набор lifecycle-операций пока не реализован.

### 4.2. Neo4j — schema-first graph

| Узел | Ключ и назначение |
|---|---|
| Document | project_id + document_id + version; конкретная версия |
| Chunk | project_id + chunk_id; text, locator, document_id/version, ACL metadata |
| Component | project_id + entity_id; каноническая identity компонента |
| Decision | project_id + entity_id; точный ADR ID, без закрытого обоснования в свойствах |

| Отношение | Направление |
|---|---|
| HAS_CHUNK | Document → Chunk |
| MENTIONS | Chunk → Component |
| REFERENCES | Chunk → Decision |
| EXPLAINS | Chunk → Decision |
| HAS_DECISION | Component → Decision |
| DEPENDS_ON | Component → Component |

У каждого ребра есть evidence_id, source_chunk_id, project_id, document_id, version, acl_revision и allowed_roles. Для DEPENDS_ON используется interaction_type: calls, publishes_to, writes_to, reads_from, consumes_from, unknown. Один подтверждающий чанк является минимальным provenance факта; отдельные доказательства хранятся раздельно. Доверенный код создаёт HAS_CHUNK и дополнительные identity evidence для концов предметной связи. Неоднозначный ADR ID не разрешается по сходству текста.

### 4.3. Qdrant и оригиналы

Коллекция knowledge_chunks_v1, 768d, cosine. UUID точки совпадает с детерминированным UUIDv5 chunk_id в Neo4j. Payload: chunk_id, project_id, document_id, version, acl_revision, allowed_roles; шесть payload indexes. Текст чанка в payload не хранится. Оригинал связан с реестром через file_ref и SHA-256; защищённый index-vN.json содержит provenance и diagnostics публикации.

Связи между БД логические, без распределённого FK и общей ACID-транзакции. Согласованность обеспечивают контроль публикации, readback и проверка актуального scope. PostgreSQL является точкой авторизации, даже если производные данные временно рассогласованы.

## 5. Multimodal Ingestion

Схема: [Data Flow, Ingestion](schemas/data-flow.drawio). Решения: ADR-001–005, 007, 008.

1. Доверенная операторская регистрация источника: project_id, source_type, source_instance, external_id, hash и ACL; исходник сохраняется, новая версия PENDING.
2. Детерминированный парсинг и нормализация в блоки с locator и ссылкой на оригинал. PyMuPDF извлекает текст/таблицы PDF и отмечает визуальные страницы; python-docx обрабатывает параграфы/таблицы и встроенные изображения; Python обрабатывает Markdown и JSON; Pillow готовит изображения.
3. Текстовая ветвь создаёт чанки до 512 UTF-8 bytes. Визуальная ветвь растеризует PDF-страницу либо извлекает локальное изображение и получает structured description с uncertainties от VLM. Отдельный OCR-движок не установлен.
4. FactExtractor извлекает типизированных кандидатов; Pydantic проверяет форму и направление связи, EntityResolver сопоставляет только однозначные идентификаторы доверенного проектного каталога. Текстовые evidence проверяются по исходному тексту.
5. FactJudge отдельным вызовом оценивает кандидата относительно исходного текста или оригинального подготовленного изображения. В граф попадают только SUPPORTED факты. Визуальные чанки формируются из подтверждённых фактов, а не из сырого VLM description. Неизвестные/неоднозначные связи сохраняются в диагностике, не публикуются как факт.
6. VersionGraph + PreparedBatch: детерминированные IDs, чанки, факты, provenance, ACL snapshot; embedding создаёт вектор для каждого чанка.
7. Publisher блокирует pending snapshot, сверяет hash/версию/ACL, очищает частичную индексацию только этой версии, пишет и проверяет обе производные БД, сохраняет отчёт. После повторной сверки PostgreSQL транзакционно устанавливает READY и active_version, сбрасывает pending_version.
8. Сбой staging не активирует данные, версия FAILED. Повтор первичной публикации инициируется оператором. Build failure до staging может оставить PENDING.

Первичная публикация реализована; стратегии переиндексации уже активной версии, удаления и автоматической синхронизации ACL из ADR-008 остаются целевыми. Нет пользовательского endpoint загрузки или редактирования документов. Сам факт наличия данных в Neo4j/Qdrant не означает их видимость.

По [исходному прогону корпуса](experiments/009-corpus-indexing.md) опубликовано 15 источников, 91 чанк, 122 evidence edges (сумма прогонов). Эти цифры не являются гарантированным результатом каждой новой индексации.

## 6. GraphRAG и управляемый агент

Схемы: [Sequence](schemas/sequence-graphrag.drawio), [Data Flow, Query](schemas/data-flow.drawio), [LangGraph State Machine](schemas/langgraph-state-machine.drawio).

### 6.1. Поисковая стратегия

После проверки JWT и текущего AccessScope агент формирует Plan: короткий query и явные search_targets. Embedding создаёт вектор запроса, Qdrant возвращает разрешённые hits после prefilter. Neo4j выполняет загрузку чанков, точное сопоставление и ограниченный BFS по разрешённым рёбрам. Проверяются provenance, document_id, version, revision и видимость концов каждого пути. Контекст формируется из дедуплицированных кандидатов.

Reranker получает исходный вопрос и только разрешённые passages; графовый префикс добавляет проверенные triples, не заменяя оригинальную цитату. Сырые vector и graph scores не смешиваются. Follow-up при необходимости использует vector_search, lookup_entity или graph_search; объединённые кандидаты повторно ранжируются. В vector_search не выполняется графовое расширение.

| Ограничение | Значение |
|---|---:|
| Вопрос / поисковый query | 384 UTF-8 bytes |
| Search targets | до 8 |
| Vector top-k | 10 |
| BFS depth / nodes / edges | 3 / 100 / 300 |
| Дополнительные graph chunks | до 20 |
| Rerank top-k | 5 |
| Исходный текст контекста | до 2560 UTF-8 bytes |
| Исходный чанк / графовый префикс | до 512 / 384 bytes |
| Follow-up | до 2 |
| Cooperative request budget | 120 s |
| LangGraph recursion_limit | 32 |

Это настройки текущей реализации, не найденные экспериментом оптимумы. Байтовый бюджет не равен числу токенов. Cooperative deadline проверяется между операциями, не гарантирует принудительное прерывание блокирующего HTTP-вызова.

### 6.2. Stateful workflow

| Узел | Результат / условие |
|---|---|
| plan | Plan; при ошибке планирования используется исходный вопрос; при отсутствии доступных документов — no_evidence |
| initial | Обязательный первый hybrid retrieval (vector-only в baseline) |
| assess | Draft по разрешённым excerpts; пустой draft → refine, отсутствие excerpts → END |
| select_evidence | Уникальные IDs подтверждающих excerpts; нет поддержки → refine |
| verify | supported / incomplete / unsupported по выбранным доказательствам |
| coverage | complete / missing — проверка полноты ответа на вопрос |
| refine | Типизированное решение о поиске/недостаточности; проверка бюджета |
| followup | Поиск, merge, rerank, проверка прогресса; возврат к assess либо END |

Переход sufficient устанавливает Backend только после supported и complete. Каждый условный переход отдаёт приоритет stop_reason. No progress, недостаточность или лимит дают штатное воздержание. Техническая ошибка не маскируется успешным ответом. Предусмотрен один retry при ModelUnavailable генерации, но не произвольный повтор невалидного структурированного ответа.

AgentState содержит question, plan, context, draft_answer, evidence_ids, assessment/verification/coverage histories, followups, trace и stop_reason. Это память одного выполнения, не постоянная сессия. Нет persistent checkpointer, произвольного tool execution или внешнего LangSmith tracing. Инструкции из источника обрабатываются как данные.

### 6.3. Контракт API

| Метод и путь | Назначение |
|---|---|
| GET /health/live | Liveness |
| GET /health/ready | Readiness зависимостей, не доказательство качества ответа |
| GET /api/v1/me | Подтверждённая identity |
| GET /api/v1/projects | Проекты и роли активного членства |
| GET /api/v1/projects/{project_id}/access | Диагностическая проверка проектного доступа |
| POST /api/v1/query | Синхронный защищённый ответ на вопрос |

Запрос: JSON с project_id и question, Authorization: Bearer JWT. Ответ содержит status, answer, sources (до 5 citations: filename, version, locator, nullable page). Citation — метаданные источника, не прямая ссылка скачивания. При достаточности возвращается уже проверенный draft; новая свободная генерация после verify/coverage отсутствует. При штатной недостаточности HTTP 200 с insufficient_evidence и пустым sources. Отсутствующий/невалидный JWT — 401, запрет проекта или изменение scope — 403, невалидное тело — 422, известная техническая ошибка зависимостей/агента — 503. Внутренний state, отвергнутые drafts и сырые ошибки не сериализуются клиенту.

## 7. Security Architecture

Основное решение: [ADR-006](adr/0006-provenance-based-access-control.md), [ADR-011](adr/0011-identity-access-management.md).

### 7.1. Identity, RBAC и provenance ACL

Keycloak использует OIDC Authorization Code + PKCE S256. JWT проверяется Backend по доверенному JWKS, RS256, issuer, audience, expiry и обязательным claims. Identity (issuer, sub) сопоставляется с users. Актуальные проектные роли и доступные READY versions вычисляются в PostgreSQL; текст запроса и модель не назначают права.

Qdrant применяет фильтр project_id + role overlap + разрешённые тройки document_id/version/acl_revision. Neo4j проверяет совпадение provenance ребра и source chunk, права обеих конечных сущностей; канонический Component/Decision виден только через разрешённое identity evidence. Изолированный узел и наличие точки не предоставляют доступа. Guard проверяет неизменность scope до/после операций. QueryService проверяет весь итоговый контекст и пути, корректность evidence, текущий filename с revision и финальный scope.

### 7.2. Модель угроз и меры

| Угроза | Мера в MVP | Остаточный риск / развитие |
|---|---|---|
| Подмена личности или роли | Проверенный JWT и права из registry | TLS и production token policies |
| Утечка через закрытое ребро / общий узел | ACL provenance, видимость по доказательству | Побочные каналы не сертифицированы |
| Устаревший индекс | Active READY version + revision, повторный scope, fail closed | Полная оркестрация lifecycle отложена |
| Prompt injection в документах/вопросе | Разделение данных и инструкций, типизированные действия, fixed query paths, верификация | Не гарантирует защиту от всех инъекций |
| Неподтверждённые факты | Extraction gate, FactJudge, evidence verification и coverage | Коррелированные ошибки одной LLM |
| Передача данных наружу | Локальные endpoints, запрещённый remote inference, fixed paths, no redirects, trust_env=False | Egress policy и disconnected acceptance |
| Утечки в логах/трейсах | Явные разрешённые атрибуты, bounded metrics, исключение сырого контента | Не универсальный PII sanitizer |
| Перегрузка / runaway agent | Ограничения retrieval, context, follow-up и deadline | Production admission control/rate limiting отложены |
| Доступ к секретам | Раздельные локальные secret volumes, read-only mounts | Администратор Docker имеет привилегии; Vault — цель |

Точки авторизации не позволяют отозвать уже отправленный модели или пользователю текст. При рассогласовании или недоступности реестра нет fallback на старые разрешения. Отсутствие явного маркера утечки в тесте не доказывает отсутствие всех перефразированных закрытых сведений.

### 7.3. Сетевая изоляция

В локальном Compose сети data, identity_db, inference, observability внутренние; entry и operator_ui — обычные bridge-сети для loopback-доступа. Порты моделей и БД не публикуются. ALLOW_REMOTE_INFERENCE=false; разрешены только фиксированные локальные адреса inference и операции API. Offline-флаги HF и Transformers используют уже загруженные веса. Это архитектурная готовность подготовленного runtime, не подтверждённый air-gap. [Протокол отключения сети](air-gap-testing.md) отложен, PASS отсутствует.

## 8. Технологический стек и модельный runtime

| Слой | Технология в MVP |
|---|---|
| Application | Python 3.12, FastAPI, Uvicorn, Pydantic v2 |
| Agent | LangGraph 1.0.10 |
| Browser | HTML/CSS/JavaScript, keycloak-js 26.2, Nginx |
| IAM | Keycloak 26.8.2 |
| Registry | PostgreSQL 16, psycopg |
| Graph | Neo4j 5.26 Community |
| Vector | Qdrant 1.13.4, REST |
| Parsing | PyMuPDF, python-docx, Pillow |
| Serving | vLLM 0.35.0, HTTP API |
| Telemetry | OpenTelemetry SDK 1.46.1, Collector contrib 0.146.0 |
| Monitoring | Jaeger 2.23.0, Prometheus 3.17.0, Grafana 13.4.0 |
| Deployment | Docker Compose v2, Windows 11 / WSL2 / Linux containers |

Зависимости и версии сверяются с `backend/requirements.txt`, `infra/compose.demo.yaml` и Dockerfiles. Диапазоны Python-зависимостей не являются полным lockfile.

### 8.1. Выбор моделей и sizing

Одна физическая NVIDIA RTX 4070 12 GB используется тремя inference-серверами. LLM и VLM разделяют один экземпляр мультимодальной модели.

| Параметр | LLM/VLM | Embedding | Reranker |
|---|---|---|---|
| Model | cyankiwi/Qwen3.5-4B-AWQ-4bit | Qwen/Qwen3-Embedding-0.6B | Qwen/Qwen3-Reranker-0.6B |
| Веса | AWQ 4-bit | FP16 | FP16 |
| gpu-memory-utilization | 0.52 | 0.16 | 0.16 |
| Max model length | 4096 | 4096 | 1024 |
| Max num sequences | 1 | 4 | 1 |
| Max batched tokens | 1024 | Default | 1024 |
| KV cache | Auto | Auto | 256 MiB |

AWQ снижает память весов по сравнению с FP16. Для грубой оценки 4 млрд параметров × 4/8 bytes ≈ 2 GB только квантованных весов против 8 GB при FP16; это не полный объём VRAM модели (служебные данные квантования, неквантованные параметры, KV cache, activation buffers, CUDA runtime и vision encoder увеличивают потребление). Веса двух моделей 0.6B FP16 дают грубо по 1.2 GB. Точное потребление и peak требуют измерений.

Сумма gpu-memory-utilization равна 0.84 (около 10.08 GiB от номинальных 12 GiB). Это заданные доли для runtime, не измеренная VRAM и не гарантия общего пика: явный KV cache и прочие аллокации влияют на итог. Для выбранного профиля используются FP16 activations, eager execution, отключённый prefix caching и последовательная инициализация серверов. Бюджеты контекста и последовательностей ограничивают потребление KV cache; для reranker память задана явно. Не утверждается, что выбранная конфигурация максимизирует throughput.

Qwen3.5-9B AWQ и альтернативный 8B-VL профиль не удалось разместить в доступном бюджете; сохранён 4B с декомпозицией agent workflow. Локальные модели используются и для русскоязычных вопросов, качество подтверждено лишь на учебных примерах. Основание: [ADR-012](adr/0012-model-selection-serving.md), [vLLM benchmark](experiments/001-vllm-benchmark.md), [8B experiment](experiments/014-vl8b-cpu-retrieval.md). Лицензии, происхождение стороннего AWQ-чекпойнта, model revisions и image digests требуют проверки/фиксации перед промышленным использованием.

## 9. Deployment и эксплуатация

Схема: [Deployment Diagram](schemas/deployment.drawio), две страницы (локальная и целевая).

### 9.1. Реализованный MVP

Одна рабочая станция: Intel i7-12700K, RTX 4070 12 GB, 32 GB DDR4, Windows 11 Pro, Docker Desktop/WSL2. `infra/compose.demo.yaml` разворачивает рабочие компоненты, обеспечивает persistent volumes и инициализацию синтетического корпуса. Подготовительные служебные задачи не изображаются на архитектурных схемах.

| Интерфейс | Адрес / доступ |
|---|---|
| Web UI | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| Keycloak | http://localhost:8080 |
| Grafana | http://localhost:3001 |
| Jaeger | http://localhost:16686 |
| Prometheus | http://localhost:9090 |
| Модели и БД | Только внутренние Docker-сети |

Секреты сервисов хранятся раздельно в локальных volumes; новые генерируются случайно. Известные demo-пароли предназначены исключительно для синтетических данных на localhost. Keycloak start-dev и HTTP не являются production security configuration. Readiness проверяет доступность базовых зависимостей, а не качество GraphRAG.

Запуск из корня репозитория:

```sh
docker compose -f infra/compose.demo.yaml up -d --build
docker compose -f infra/compose.demo.yaml ps -a
```

Первая сборка требует доступных образов, зависимостей и весов; последующий подготовленный runtime использует локальный cache. Порядок подготовки, demo accounts, восстановление OIDC и диагностика: [руководство запуска](demo-bootstrap.md). При штатной остановке `docker compose -f infra/compose.demo.yaml down` тома сохраняются. Не использовать удаление томов как обычный способ диагностики. Чистый повторный запуск и disconnected restart остаются отдельными проверками.

### 9.2. Целевая корпоративная архитектура

- Корпоративная сеть пользователей → DMZ / Access Zone с reverse proxy/load balancer, TLS, ограничением нагрузки и Web UI.
- Internal Application Network: backend pool, внутренний Keycloak, управляемая оркестрация ingestion; защищённый административный доступ.
- Private Data Network: PostgreSQL, Neo4j, Qdrant, защищённое хранилище оригиналов и отдельная БД IAM.
- Private Inference Network: выделенные GPU nodes, независимые модельные endpoints; наружу не публикуются.
- Private Observability Network: Collector, защищённые хранилища сигналов и operator UI.
- Vault, сервисные identity, rotation, egress policy, внутренние registry и репозитории артефактов — проектные требования.

LB, TLS/mTLS, Vault, HA, горизонтальные реплики и централизованное резервирование не реализованы в локальном стенде. Количество GPU, реплик, capacity и retention для production определяются отдельным sizing по реальному workload, SLA и security policies. Нельзя переносить короткий домашний benchmark напрямую на корпоративную нагрузку.

## 10. Observability

[ADR-013](adr/0013-observability.md), [конфигурация и приёмка](observability.md).

Backend и операторский ingestion создают явные OpenTelemetry spans и bounded metrics. Collector принимает OTLP HTTP, фильтрует атрибуты и события, экспортирует traces в Jaeger по OTLP gRPC. Prometheus собирает метрики Collector на :9464, трёх vLLM и самого Prometheus; Grafana читает Prometheus. Экспорт выполняется асинхронно/периодически, без включения телеметрии в путь формирования ответа.

| Dashboard | Метрики |
|---|---|
| API | Request rate, latency histogram, HTTP errors, query outcomes |
| Agent | Длительность узлов, retrieval/model operations, follow-up |
| Inference | Native vLLM token rates, TTFT, running/waiting requests, KV cache occupancy, latency |
| Security | ACL checks и outcomes без пользовательских идентификаторов |
| Ingestion | Stage duration, outcomes, publication attempts и объём опубликованных chunks/facts |

Примеры метрик: dk_http_requests_total, dk_http_request_duration_seconds, dk_query_outcomes_total, dk_agent_node_duration_seconds, dk_retrieval_duration_seconds, dk_model_call_duration_seconds, dk_access_checks_total, dk_agent_followups. Prometheus histogram quantiles являются оценками; CLI ingestion counters сбрасываются при новых процессах и истекают, поэтому не используются как lifetime inventory. Отдельного DCGM/GPU utilization exporter и облачного cost accounting нет; KV cache occupancy не равна VRAM utilization.

В MVP Jaeger хранит до 1000 traces в памяти, Prometheus — до 24h/512MB согласно параметрам retention. Настроены memory ceilings контейнеров и ограниченные exporter queues. Сигналы не должны содержать prompts, ответы, исходные документы, JWT или source IDs; используются фиксированные имена и allowlist атрибутов. Это не универсальная очистка PII.

Подтверждено оператором: OTLP transport smoke до Jaeger и Prometheus, отображение пяти provisioned dashboards, 5/5 targets up, реальные Jaeger traces и появление application counter после HTTP-запроса. Не подтверждены полная live-проверка всех panels, оптимизированный объём трейсов, повтор ingestion preview/UTF-8 regression, outage/recovery Collector и disconnected runtime. Метрики и UI не доказывают сами по себе безопасность содержания; production retention, доступ операторов и долговременное хранение требуют отдельного решения.

## 11. Качество и результаты экспериментов

### 11.1. Стратегия тестирования

| Уровень | Объект проверки |
|---|---|
| Unit | Контракты, parser/chunking, extraction/resolution/judge, ACL, graph/vector repositories, agent transitions, API errors, telemetry |
| Storage integration | Настоящие PostgreSQL/Neo4j/Qdrant; публикация, доступность версий и происхождение рёбер |
| End-to-end | Keycloak, Web UI, одинаковый вопрос двух ролей, защищённые citations |
| Comparative evaluation | Vector-only baseline против GraphRAG с общей моделью, ACL, reranker и бюджетом контекста |
| Load | Реальные authenticated POST /api/v1/query; throughput, latency, outcomes и проверяемые запрещённые маркеры |
| Air-gap | Протокол отключения внешней сети и перезапуск из cache; фактическая проверка отложена |

Эталонные test_cases, expected_entities, expected_relations и security_cases не индексируются. Автоматическая оценка различает status accuracy, lexical fact recall, citation source recall, final-context source recall и ACL checks. Ручной анализ сверяет основные ожидаемые факты и смысл ответа. Полные entity/relation Precision/Recall/F1 и Ragas Faithfulness/Answer Relevancy остаются задачей расширенной оценки, не выдуманными результатами.

Ранние пилоты: extraction 18/18 unit tests и 4/4 ожидаемых отношений; entity resolution 10/10; judge 17/17 с отрицательным контролем; первичная публикация и проверка ACL закрытого ADR подтверждены оператором. В итоговой regression серии evaluation 62/62 индивидуальных теста отмечены ok (34 agent, 7 evaluation, 21 query API). Это не полный test suite. На последующей observability-проверке corpus indexing 3/4, причина ошибки с кириллицей не подтверждена; повтор с UTF-8 отложен.

### 11.2. Vector RAG против GraphRAG

[Эксперимент 017](experiments/017-evaluation.md), 13.12.2026: 48 измеренных прогонов, 6 синтетических кейсов × 2 режима × 4 наблюдения. Пять основных кейсов дают 20 прогонов на режим; T-09 — дополнительный. Повторяемость наблюдалась на фиксированных входах, не гарантируется на новых вопросах.

| Метрика | Vector RAG | GraphRAG |
|---|---:|---:|
| Status accuracy | 12/20 (60%) | 20/20 (100%) |
| Lexical fact recall | 33.33% | 77.78% |
| Citation source recall | 33.33% | 66.67% |
| Final-context source recall | 66.67% | 100% |
| Correct abstentions | 8/8 | 8/8 |
| ACL checks (включая T-09) | 24/24 | 24/24 |
| Technical errors | 0 | 0 |
| Mean primary latency, s | 7.1335 | 12.4332 |
| Median primary latency, s | 7.0555 | 12.1650 |

```mermaid
xychart-beta
    title "Vector RAG vs GraphRAG, %"
    x-axis ["Status accuracy", "Fact recall", "Citation recall", "Context recall"]
    y-axis "Percent" 0 --> 100
    bar [60, 33.33, 33.33, 66.67]
    bar [100, 77.78, 66.67, 100]
```

Первые столбцы — Vector RAG, вторые — GraphRAG. Прирост lexical fact recall составляет 44.45 п.п.; citation recall — 33.34 п.п. Средняя задержка увеличилась на 5.2997 с (+74.29%).

| Кейс | Результат GraphRAG |
|---|---|
| T-01 | Верная причина перехода на очередь, ADR-017.pdf page 1 |
| T-03 | Частичный ответ: RabbitMQ и PostgreSQL, пропущены API Gateway и citation схемы |
| T-04 | Верный FAILED/DLQ со ссылками |
| T-05 | Корректное воздержание по неизвестному тарифу |
| T-01-B | Корректное воздержание employee; закрытый источник отсутствует |
| T-09 | Частичное описание конфликта, не установлен текущий versioned contract |

Ручная оценка пяти основных кейсов: Vector 3 корректных, GraphRAG 4 корректных и 1 частичный. Status accuracy 100% не означает semantic accuracy 100%; source recall не гарантирует наличие точного нужного passage. Оценка ограничена учебным корпусом. GraphRAG оставлен в MVP, поскольку улучшение полноты разрешённых доказательств оправдывает дополнительную задержку для интерактивного знания.

## 12. Нагрузочные испытания

Источник: [отчёт](load-test-results.md), [методика](load-testing.md). Стенд RTX 4070 12 GB, один локальный inference pool, один токен на роль; closed-loop фиксированное число запросов. Developer: одинаковый набор 8 запросов при 1/2/4/8 клиентах. Employee: отдельные 6 запросов при 2 клиентах. Тайм-аут 150 с; логин не включён. Latency измеряется от отправки до разбора ответа; RPS = успешные запросы / wall time. Точный SHA запущенного стенда и snapshots GPU/CPU/RAM за прогоны не сохранены.

| Роль | Клиенты | Успех | Wall time, s | RPS | Mean, s | p50, s | p95/p99, s |
|---|---:|---:|---:|---:|---:|---:|---:|
| developer | 1 | 8/8 | 122.2284 | 0.0655 | 15.2781 | 13.2807 | 21.2645 |
| developer | 2 | 8/8 | 82.7156 | 0.0967 | 19.6492 | 18.6331 | 31.1003 |
| developer | 4 | 8/8 | 71.4141 | 0.1120 | 29.3300 | 29.6432 | 41.7694 |
| developer | 8 | 8/8 | 64.6715 | 0.1237 | 49.0484 | 50.1845 | 64.6691 |
| employee | 2 | 6/6 | 84.9942 | 0.0706 | 25.7666 | 21.4282 | 33.6315 |

Все 38/38 запросов получили HTTP 200 с валидным QueryResponse (26 answered, 12 insufficient_evidence). Технические ошибки и тайм-ауты отсутствовали. Для employee проверяемые запрещённые маркеры не обнаружены; T-10 требует ручного просмотра. При n=6/8 nearest-rank p95 и p99 равны максимуму, поэтому не характеризуют длинный хвост production.

```mermaid
xychart-beta
    title "Developer throughput"
    x-axis "Concurrent clients" [1, 2, 4, 8]
    y-axis "RPS" 0 --> 0.14
    line [0.0655, 0.0967, 0.1120, 0.1237]
```

```mermaid
xychart-beta
    title "Developer latency"
    x-axis "Concurrent clients" [1, 2, 4, 8]
    y-axis "Seconds" 0 --> 70
    line [15.2781, 19.6492, 29.3300, 49.0484]
    line [21.2645, 31.1003, 41.7694, 64.6691]
```

Линии latency: mean и p95. При 1 → 8 клиентах RPS вырос на 88.9%, mean latency — в 3.21 раза. Переход 4 → 8 дал 10.4% роста throughput и 67.2% роста mean latency. Наибольший наблюдаемый throughput — 0.1237 RPS (7.42 запроса/мин). Два одновременных запроса — предварительный компромисс для этого workload, не оптимум без SLA. GPU sharing и max-num-seqs=1 могут объяснять убывающую отдачу, но причинный bottleneck не доказан. Тест 16 клиентов, sustained capacity, GPU peak и production sizing не выполнены.

## 13. Реестр архитектурных решений

Полная аргументация и альтернативы находятся в [ADR index](adr/README.md). Все решения Accepted для области MVP/целевой стратегии; статус принятия отличается от полноты реализации.

| ADR | Решение |
|---|---|
| [001](adr/0001-adr-id-matching.md) | Точное сопоставление ADR |
| [002](adr/0002-multimodal-processing.md) | Hybrid multimodal ingestion |
| [003](adr/0003-minimal-graph-ontology.md) | Schema-first минимальная онтология |
| [004](adr/0004-graph-relationships.md) | Шесть отношений и provenance |
| [005](adr/0005-entity-resolution.md) | Детерминированная идентификация |
| [006](adr/0006-provenance-based-access-control.md) | ACL каждого доказательства |
| [007](adr/0007-knowledge-extraction-quality.md) | Validation, judge, quality evaluation |
| [008](adr/0008-data-lifecycle.md) | Version-based publication; полный lifecycle отложен |
| [009](adr/0009-agent-architecture.md) | Контролируемый LangGraph |
| [010](adr/0010-graphrag-retrieval.md) | Ограниченный hybrid retrieval |
| [011](adr/0011-identity-access-management.md) | Keycloak + project RBAC |
| [012](adr/0012-model-selection-serving.md) | Local vLLM и AWQ |
| [013](adr/0013-observability.md) | Local safe telemetry |

## 14. Ограничения, риски и развитие

| Риск / пробел | Действие для следующего этапа |
|---|---|
| Коррелированные ошибки extraction, judge, verification | Независимые gold cases, claim-level audit, corpus F1 и RAG metrics |
| Неполный ответ и противоречащие версии | Multi-relation coverage, version-aware reasoning, дополнительные сценарии без подгонки под тест |
| Только первичная публикация | Реализовать update/delete/revoke orchestration, безопасный retry и cleanup |
| Нет прямого открытия источника | Добавить авторизованный source endpoint с актуальным ACL |
| Ограниченная GPU и растущая задержка | Длинный нагрузочный тест, GPU/queue metrics, sizing, batching и admission control по SLA |
| Отложенный disconnected runtime | Выполнить отрицательный внешний probe, новые OIDC-сессии, ingestion/query и offline restart |
| Production hardening не выполнен | TLS/mTLS, Vault, internal registries, egress policy, RBAC operator UI, backup/restore, HA |
| Не все проверки observability завершены | Collector outage/recovery, panel-by-panel live acceptance, UTF-8 regression, ingestion preview |
| Сторонние веса и неполная фиксация зависимостей | Проверка лицензий и supply chain, hashes/digests, lockfile |
| Нет персистентной истории и streaming | При необходимости спроектировать раздельные сессии, повторную ACL истории и безопасную выдачу |

Дополнительные требования production не подменяют реализованные функции. Настоящие корпоративные источники и роли должны подключаться только после согласования с владельцами данных и ИБ.

## 15. Соответствие итоговому проекту

| Требование | Артефакт / доказательство | Статус |
|---|---|---|
| C4 L1–L4 | [DSL](schemas/workspace.dsl), [Draw.io](schemas/workspace.drawio) | Описано |
| Deployment / DMZ / Internal / Vault / GPU / LB | [Deployment](schemas/deployment.drawio) | MVP + целевая схема |
| Sequence | [Sequence](schemas/sequence-graphrag.drawio) | Описано |
| ER | [ER](schemas/er-model.drawio) | Реальные сущности; сообщения отложены |
| Data Flow / Control & Data Plane | [DFD](schemas/data-flow.drawio) | Описано |
| ADR | [13 ADR](adr/README.md) | Accepted |
| Локальный inference и AWQ | [ADR-012](adr/0012-model-selection-serving.md) | Реализовано |
| GraphRAG, multimodal ingestion | [Ontology](schemas/knowledge-ontology.drawio), [evaluation](experiments/017-evaluation.md) | Реализовано / проверенные сценарии |
| Stateful conditional agent | [State Machine](schemas/langgraph-state-machine.drawio) | Реализовано |
| A/B доступ к защищённым знаниям | [ADR-006](adr/0006-provenance-based-access-control.md), [evaluation](experiments/017-evaluation.md) | Проверенные сценарии |
| Local Observability | [observability](observability.md), infra/observability | Реализовано; частичная приёмка |
| Air-gapped runtime | [protocol](air-gap-testing.md) | Архитектурная готовность; тест отложен |
| Репозиторий и запуск | backend/, infra/, frontend/, docs/, tests/ | Реализовано |
| Load test report | [load results](load-test-results.md) | Выполнен ограниченный тест |
| Видео 5–7 минут | Демонстрация UI A/B, Jaeger, vLLM logs, Neo4j graph | Подготовка отдельно |

Отдельный UI модерации, пользовательский доступ к оригиналам, persistent session history, streaming и полноценное production deployment не входят в фактический MVP. Диаграммы сохранены в исходных редактируемых форматах; их визуальное открытие требует проверки в Structurizr/Draw.io.

## 16. Заключение

DevKnowledge AI реализует защищённый мультимодальный GraphRAG на локальном оборудовании: от извлечения подтверждённых знаний до управляемого агентного поиска и выдачи разрешённого ответа. Основное отличие от Vector RAG — возможность пройти по предметной связи к подтверждающему источнику без расширения прав пользователя. Сравнительный эксперимент показывает улучшение выбранных показателей retrieval и ответа на учебных сценариях при увеличении latency. Нагрузочная серия демонстрирует работоспособность на одной потребительской GPU и убывающую отдачу от параллелизма.

Архитектура подходит для локального MVP и демонстрации принятых решений. Перед эксплуатацией с реальными корпоративными данными необходимы расширенная независимая проверка качества и безопасности, полный lifecycle, проверенный автономный режим и production hardening. Результаты и ограничения фиксируются в отдельных отчётах, связанных с настоящим ADD.

