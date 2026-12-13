workspace "DevKnowledge AI" "Фактическая архитектура MVP; целевые интеграции явно отмечены." {
    !impliedRelationships false
    model {
        developer = person "Разработчик" "Вопросы по проекту, доступ к разрешённым ADR и источникам."
        employee = person "Сотрудник" "Вопросы по проекту, ограниченная область доступа."
        operator = person "Оператор / DevOps" "Подготовка корпуса, настройка IAM, эксплуатация и диагностика."
        bitrix = softwareSystem "Битрикс24" "Учебный экспорт задач и требований; живой API не подключён." "External"
        confluence = softwareSystem "Confluence" "Учебный экспорт документации; живой API не подключён." "External"
        files = softwareSystem "Файловые источники" "PDF, DOCX, PNG, Markdown, JSON; локальный учебный корпус." "External"
        erp = softwareSystem "ERP / корпоративные каналы" "Целевая интеграция; отсутствует в MVP." "Target,External"
        platform = softwareSystem "DevKnowledge AI" "Защищённая мультимодальная платформа знаний: GraphRAG, проверяемые источники, локальные модели." {
            group "User Access" {
                frontend = container "Web UI / Reverse Proxy" "Чат, список проектов, источники; keycloak-js 26.2; proxy /api/v1." "Nginx 1.28 + HTML/JS" "Access"
                keycloak = container "Identity Provider" "OIDC Authorization Code + PKCE S256; токены и учётные записи." "Keycloak 26.8.2" "Access"
            }
            group "Control Plane" {
                backend = container "Query Backend" "Read-only HTTP API, JWT, ACL, LangGraph, retrieval и граница ответа." "Python 3.12 / FastAPI" "Control" {
                    api = component "API Routers" "GET me/projects/access; POST query; validation 384 UTF-8 bytes." "app.api.* / FastAPI" "Control"
                    authentication = component "AuthenticationAdapter" "JWKS, RS256, issuer, audience, expiry, Bearer; identity issuer/sub." "app.security.authentication / PyJWT" "Access"
                    authorization = component "AuthorizationService" "current_scope, require_version; актуальные роли, ACL, версии; fail closed." "app.security.authorization" "Control"
                    query = component "QueryService" "Запуск агента, final recheck, подтверждение coverage, ссылки; только публичный QueryResponse." "app.query_service" "Control"
                    agent = component "EvidenceAgent" "Планирование, assessment, выбор evidence, verify, coverage, до 2 follow-ups." "app.agent.workflow / LangGraph" "Control"
                    retrieval = component "RetrievalService" "ACL prefilter, lookup, bounded BFS, dedup, rerank, контекст 2560 bytes." "app.retrieval.search" "Control"
                    repositories = component "Repositories" "Registry, graph, vector: параметризованные запросы и проверки доступа." "app.repositories.*" "Control"
                    models = component "ModelClients" "LLM, VLM, embedding, reranker; фиксированные маршруты; локальный inference." "app.models.* / HTTPX" "Control"
                    telemetry = component "Telemetry Adapter" "Query middleware, фиксированные labels/spans, без промптов/ответов." "app.telemetry / OTel SDK" "Observability"
                }
                bootstrap = container "Ingestion / Bootstrap CLI" "Миграции, регистрация, мультимодальная подготовка, публикация; доверенный оператор." "Python 3.12 / one-shot job" "Control" {
                    boot = component "Bootstrap Orchestration" "Миграции, реальные IAM subject, advisory lock, seed/registered/complete markers." "infra/demo/bootstrap.py" "Control"
                    register = component "SourceRegistry" "Регистрация версий и сохранение оригиналов." "app.ingestion.registration" "Control"
                    batch = component "BatchBuilder" "Парсинг PDF/DOCX/PNG/MD/JSON, chunking, VLM, extraction, resolution, judge, embeddings." "app.ingestion.batch" "Control"
                    publisher = component "Publisher" "Граф, векторы, отчёт; переключение active_version после успешной публикации." "app.ingestion.publication" "Control"
                    ingmodels = component "ModelClients" "Локальные VLM/LLM и embedding при подготовке." "app.models.*" "Control"
                    ingtelemetry = component "Ingestion Telemetry" "Стадии, результаты публикации, preview отдельно." "app.telemetry" "Observability"
                }
            }
            group "Data Plane" {
                identityDb = container "Identity Database" "Отдельная БД Keycloak." "PostgreSQL 16" "Data,Database"
                registry = container "Document Registry" "Источник истины: issuer/sub, роли, ACL, версии и lifecycle." "PostgreSQL 16" "Data,Database"
                graph = container "Knowledge Graph" "Component, Decision, Document, Chunk; связи с provenance и текст чанков." "Neo4j 5.26" "Data,Database"
                vectors = container "Vector Index" "Векторы 768d, метаданные версий и prefilter ACL." "Qdrant 1.13.4" "Data,Database"
                originals = container "Originals Storage" "Оригиналы и артефакты обработки; не публичный файловый API." "Docker volume" "Data,Storage"
                llm = container "LLM / VLM Serving" "Структурированная генерация, извлечение фактов и визуальный анализ." "vLLM 0.35 / Qwen3.5-4B AWQ" "Data,Model"
                embedding = container "Embedding Serving" "Эмбеддинги запросов и чанков." "vLLM / Qwen3-Embedding-0.6B" "Data,Model"
                reranker = container "Reranker Serving" "Ранжирует только разрешённые фрагменты." "vLLM / Qwen3-Reranker-0.6B" "Data,Model"
            }
            group "Observability" {
                collector = container "Telemetry Collector" "OTLP, фильтрация атрибутов, экспорт трасс и метрик." "OpenTelemetry Collector" "Observability"
                jaeger = container "Trace UI" "Локальные трейсы в ограниченной памяти." "Jaeger 2.23" "Observability"
                prometheus = container "Metrics Storage" "Scrape Collector и трёх vLLM, локальная TSDB." "Prometheus 3.17" "Observability"
                grafana = container "Dashboards" "Пять локальных дашбордов, вход оператора." "Grafana 13.4" "Observability"
            }
        }
        codeQuery = element "QueryService.answer" "query_service.py" "Получает identity/project/question; проверяет scope и формирует ответ." "Code"
        codeAgent = element "EvidenceAgent.run" "agent/workflow.py" "Создаёт StateGraph, guard, model/search helpers; invoke без checkpointer." "Code"
        codeState = element "AgentState" "TypedDict" "question, plan, context, assessment, evidence_ids, histories, followups, trace." "Code"
        codeContracts = element "Plan / Assessment / SearchDecision" "Pydantic contracts" "Типизированные данные и разрешённые действия; также Verification и QuestionCoverage." "Code"
        codeNodes = element "plan / assess / select_evidence / verify / coverage" "Вложенные функции" "Структурированные вызовы LLM, выбор и проверка evidence." "Code"
        codeSearch = element "initial / refine / followup" "Вложенные функции" "Начальный и ограниченный дополнительный поиск; refine выбирает действие." "Code"
        codeGuard = element "guard / route" "Вложенные функции" "Повторная проверка scope, cooperative deadline, условное завершение." "Code"
        codeResult = element "EvidenceResult" "Dataclass" "Контекст, scope, sufficient, stop_reason, followups и диагностические histories." "Code"
        codeRetrieval = element "RetrievalService.retrieve" "retrieval/search.py" "Гибридный поиск; SearchLimits и Candidate." "Code"
        codeLLM = element "LLM structured()" "app.models.llm" "Типизированный результат модели через локальный transport." "Code"
        secDep = element "identity_dependency" "security/dependencies.py" "Извлекает bearer и возвращает подтверждённую identity." "Code"
        secAuthn = element "AuthenticationAdapter.authenticate" "security/authentication.py" "Проверяет JWT; возвращает AuthenticatedIdentity." "Code"
        secId = element "AuthenticatedIdentity" "security/identity.py" "Доверенный issuer и subject; без сырого JWT." "Code"
        secAuthz = element "AuthorizationService" "security/authorization.py" "current_scope / require_version." "Code"
        secScope = element "AccessScope / AuthorizedVersion" "security/access_scope.py" "Область доступа, разрешённые версии и ACL revisions." "Code"
        secRegistry = element "RegistryRepository" "repositories/registry.py" "read_scope, read_citation_filename, list_projects." "Code"
        secRetrieval = element "RetrievalService" "retrieval/search.py" "recheck, retrieve, lookup; проверки scope." "Code"
        secQuery = element "QueryService.answer" "query_service.py" "Сверяет scope, пути, ссылки; final recheck." "Code"
        developer -> platform "Вопросы и ссылки"
        employee -> platform "Вопросы в пределах ACL"
        operator -> platform "Подготовка и эксплуатация"
        operator -> bitrix "Получает экспорт"
        operator -> confluence "Получает экспорт"
        operator -> files "Готовит корпус"
        platform -> erp "Будущая интеграция" "API" "Target"
        developer -> frontend "Чат и источники" "HTTP loopback"
        employee -> frontend "Чат и источники" "HTTP loopback"
        operator -> bootstrap "Запускает CLI" "Docker Compose"
        files -> bootstrap "Локальные файлы" "Read-only mount"
        frontend -> keycloak "Вход через браузер" "OIDC / PKCE"
        frontend -> backend "Запросы с Bearer" "HTTP / reverse proxy"
        backend -> keycloak "JWKS" "HTTP"
        keycloak -> identityDb "Учётные записи" "JDBC"
        operator -> keycloak "IAM admin" "HTTP loopback"
        bootstrap -> keycloak "Читает реальные subject" "Admin API"
        backend -> registry "Роли, ACL, версии, ссылки" "SQL"
        backend -> graph "Разрешённые чанки и пути" "Bolt"
        backend -> vectors "Поиск с ACL prefilter" "HTTP"
        backend -> llm "Проверенный контекст" "HTTP"
        backend -> embedding "Вектор запроса" "HTTP"
        backend -> reranker "Разрешённые кандидаты" "HTTP"
        backend -> collector "Безопасные метрики и traces" "OTLP/HTTP"
        bootstrap -> registry "Регистрация и публикация" "SQL"
        bootstrap -> graph "Пишет граф и provenance" "Bolt"
        bootstrap -> vectors "Пишет эмбеддинги" "HTTP"
        bootstrap -> originals "Читает/пишет оригиналы" "Filesystem"
        bootstrap -> llm "VLM, extraction, judge" "HTTP"
        bootstrap -> embedding "Векторы чанков" "HTTP"
        bootstrap -> collector "Стадии ingestion" "OTLP/HTTP"
        collector -> jaeger "Трассы" "OTLP"
        prometheus -> collector "Scrape метрик" "HTTP"
        prometheus -> llm "Scrape /metrics" "HTTP"
        prometheus -> embedding "Scrape /metrics" "HTTP"
        prometheus -> reranker "Scrape /metrics" "HTTP"
        grafana -> prometheus "PromQL" "HTTP"
        operator -> grafana "Дашборды" "HTTP loopback"
        operator -> jaeger "Трейсы" "HTTP loopback"
        operator -> prometheus "Targets / PromQL" "HTTP loopback"
        frontend -> api "REST + bearer" "HTTP"
        api -> authentication "Проверка JWT"
        authentication -> keycloak "JWKS" "HTTP"
        api -> authorization "Проектный доступ"
        api -> repositories "Список проектов"
        api -> query "Запрос"
        query -> authorization "Scope + final recheck"
        query -> agent "run"
        query -> repositories "Имя источника"
        agent -> retrieval "Поиск и recheck"
        agent -> models "Структурированные вызовы"
        retrieval -> authorization "ACL и active_version"
        retrieval -> repositories "Поиск, lookup, BFS"
        retrieval -> models "Embedding / rerank"
        authorization -> repositories "read_scope"
        repositories -> registry "SQL" "SQL"
        repositories -> graph "Разрешённый граф" "Bolt"
        repositories -> vectors "ACL prefilter" "HTTP"
        models -> llm "Генерация" "HTTP"
        models -> embedding "Векторизация" "HTTP"
        models -> reranker "Ранжирование" "HTTP"
        api -> telemetry "HTTP metrics"
        agent -> telemetry "Node spans"
        retrieval -> telemetry "Retrieval spans"
        authorization -> telemetry "ACL metrics"
        models -> telemetry "Model metrics"
        telemetry -> collector "OTLP" "HTTP"
        operator -> boot "Доверенный запуск" "CLI"
        files -> boot "Manifest и файлы" "Filesystem"
        boot -> registry "Миграции, seed, markers" "SQL"
        boot -> keycloak "Получает subject" "Admin API"
        boot -> register "Регистрирует"
        boot -> batch "Готовит"
        boot -> publisher "Публикует"
        register -> registry "Версии" "SQL"
        register -> originals "Оригиналы" "Filesystem"
        batch -> originals "Читает через CLI"
        batch -> ingmodels "Extraction / judge / embedding"
        batch -> publisher "PreparedBatch"
        publisher -> registry "Active version" "SQL"
        publisher -> graph "VersionGraph" "Bolt"
        publisher -> vectors "Embeddings" "HTTP"
        publisher -> originals "Отчёт обработки" "Filesystem"
        ingmodels -> llm "LLM / VLM" "HTTP"
        ingmodels -> embedding "Embeddings" "HTTP"
        batch -> ingtelemetry "Stage metrics"
        publisher -> ingtelemetry "Publication metrics"
        ingtelemetry -> collector "OTLP" "HTTP"
        codeQuery -> codeAgent "run"
        codeAgent -> codeState "StateGraph"
        codeAgent -> codeNodes "Регистрирует"
        codeAgent -> codeSearch "Регистрирует"
        codeAgent -> codeGuard "Маршрутизация и лимиты"
        codeNodes -> codeState "Читает / обновляет"
        codeSearch -> codeState "Читает / обновляет"
        codeNodes -> codeContracts "Валидирует"
        codeSearch -> codeContracts "Валидирует"
        codeNodes -> codeLLM "structured"
        codeSearch -> codeRetrieval "retrieve"
        codeSearch -> codeLLM "refine"
        codeGuard -> codeRetrieval "recheck"
        codeGuard -> codeState "Читает stop_reason"
        codeAgent -> codeResult "Возвращает"
        codeQuery -> codeResult "Проверяет"
        secDep -> secAuthn "authenticate"
        secAuthn -> secId "Возвращает"
        secAuthz -> secId "Принимает"
        secAuthz -> secRegistry "read_scope"
        secAuthz -> secScope "Возвращает"
        secRetrieval -> secAuthz "Проверяет ACL"
        secQuery -> secAuthz "Final recheck"
        secQuery -> secRegistry "read_citation_filename"
        secRetrieval -> secScope "Фильтрует"
        secQuery -> secScope "Сверяет"
    }
    views {
        systemContext platform "C4_L1_Context" "MVP: локальные экспортированные данные; ERP и корпоративные каналы — целевая интеграция." {
            include developer employee operator platform bitrix confluence files erp
            autoLayout lr
            title "C4 L1 — System Context"
        }
        container platform "C4_L2_Container" "Фактический MVP: Nginx в frontend; отдельный one-shot CLI; Control Plane / Data Plane." {
            include developer employee operator files frontend keycloak identityDb backend bootstrap registry graph vectors originals llm embedding reranker collector jaeger prometheus grafana
            autoLayout lr
            title "C4 L2 — Containers"
        }
        component backend "C4_L3_Agent" "Компоненты backend: JWT, предметная авторизация, LangGraph, retrieval, проверка ответа." {
            include frontend keycloak api authentication authorization query agent retrieval repositories models telemetry registry graph vectors llm embedding reranker collector
            autoLayout lr
            title "C4 L3 — Query Backend"
        }
        component bootstrap "C4_L3_Ingestion" "Операторская CLI-подготовка и публикация; нет пользовательского ingestion API." {
            include operator files keycloak boot register batch publisher ingmodels ingtelemetry registry originals graph vectors llm embedding collector
            autoLayout lr
            title "C4 L3 — Ingestion / Bootstrap"
        }
        custom "C4_L4_Code" {
            include codeQuery codeResult codeAgent codeState codeGuard codeNodes codeSearch codeContracts codeLLM codeRetrieval
            autoLayout lr
            title "C4 L4 — EvidenceAgent code"
        }
        custom "Security_Contracts" {
            include secDep secAuthn secId secQuery secAuthz secRetrieval secRegistry secScope
            autoLayout lr
            title "Supplementary — Security contracts"
        }
        styles {
            element "Element" {
                shape RoundedBox
                background #e6eef8
                color #17365d
                stroke #315b89
                fontSize 22
            }
            element "Person" {
                shape Person
                background #dce7f6
            }
            element "External" {
                background #eeeeee
                color #333333
                stroke #777777
            }
            element "Access" {
                background #dce7f6
            }
            element "Control" {
                background #d7e8f7
                stroke #1d4e89
            }
            element "Data" {
                background #e0f2ea
                color #184e40
                stroke #27745c
            }
            element "Database" {
                shape Cylinder
            }
            element "Storage" {
                shape Folder
            }
            element "Observability" {
                background #f1e9f7
                color #47315a
                stroke #745093
            }
            element "Code" {
                background #f1e9f7
                color #47315a
                stroke #745093
            }
            relationship "Relationship" {
                color #64748b
                style solid
                thickness 2
                fontSize 18
            }
            relationship "Target" {
                color #64748b
                style dashed
            }
        }
    }
}
