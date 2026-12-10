workspace "DevKnowledge AI" "Защищённая мультимодальная платформа корпоративных знаний. Проектная архитектура MVP и обозначенные целевые интеграции." {
    !impliedRelationships false

    model {
        employee = person "Участник проекта" "Разработчик, аналитик, архитектор: задаёт вопросы и проверяет источники."
        curator = person "Ответственный за знания" "Загружает документы, управляет актуальностью и ACL."
        operator = person "DevOps / ИБ" "Эксплуатация, наблюдаемость и аудит безопасности."

        bitrix = softwareSystem "Битрикс24" "Корпоративные задачи и требования. В MVP — учебный JSON-экспорт." "External"
        confluence = softwareSystem "Confluence" "Документация продукта. В MVP — экспорт Markdown." "External"
        corporateFiles = softwareSystem "Файловое хранилище организации" "Исходные PDF, DOCX, PNG и Markdown." "External"

        platform = softwareSystem "DevKnowledge AI" "Защищённый GraphRAG: поиск корпоративных знаний, ответы и ссылки на разрешённые источники; внутренний IAM Keycloak." {
            group "User Access" {
                gateway = container "API Gateway" "HTTPS, маршрутизация и ограничение внешнего доступа." "Reverse proxy" "Access"
                frontend = container "Web UI" "Вопросы, ссылки на источники, управление документами." "Web frontend" "Access"
            }
            group "Identity and Access" {
                keycloak = container "Keycloak" "Внутренний IdP: OIDC, вход, токены, учётные записи и сессии." "Keycloak" "Access"
                identityDb = container "Identity Database" "Учётные записи и состояние IAM, отдельный том и credentials." "PostgreSQL" "Data,Database"
            }
            group "Control Plane" {
                backend = container "Backend" "JWT validation, RBAC/ACL, LangGraph, GraphRAG, ingestion, guardrails и жизненный цикл документов." "Python / FastAPI" "Control" {
                    api = component "API Controllers" "REST API: вопросы, загрузка, просмотр, изменение ACL; формирует доверенный контекст." "FastAPI" "Control"
                    auth = component "Authorization Service" "Проверка JWT, issuer/audience/JWKS; актуальные проектные роли, активные версии и ACL; default deny." "Python" "Control"
                    agent = component "Agent Runtime" "LangGraph State, маршрутизация, лимиты, условные переходы и завершение." "LangGraph" "Control"
                    planner = component "Query Planner / Context Assessor" "Типизированные цели поиска, оценка достаточности, выбор разрешённого действия." "Python / LLM" "Control"
                    tools = component "Tool Dispatcher" "Валидирует аргументы; вызывает только read-only инструменты из allowlist." "Python / Pydantic" "Control"
                    retrieval = component "Knowledge Retrieval" "Векторный и точный поиск, Bounded BFS с проверкой каждого hop, объединение чанков." "Python" "Control"
                    context = component "Context Builder" "Повторная авторизация, reranking, бюджет токенов, проверяемые ссылки." "Python" "Control"
                    guard = component "Guardrails" "Входная и выходная проверка, проверка источников; блокировка небезопасного ответа." "Python" "Control"
                    docs = component "Document Lifecycle" "Создание, версии, ACL, удаление, идемпотентный повтор, публикация готовой версии." "Python" "Control"
                    ingestion = component "Ingestion Pipeline" "Парсинг, VLM, chunking, извлечение и проверка знаний, индексация." "Python" "Control"
                    memory = component "Session Repository" "Изолированные сессии и метаданные; без автоматического повторного использования закрытых ответов." "Python" "Control"
                    models = component "Model Clients" "Внутренние API генерации, VLM, embedding и reranker; таймауты." "Python" "Control"
                    telemetry = component "Telemetry Adapter" "Метрики, трассировка узлов и инструментов без закрытого текста." "OpenTelemetry SDK" "Control"
                }
            }
            group "Data Plane" {
                registry = container "Document Registry" "Реестр идентификаторов issuer/sub, проектных ролей, ACL, активных версий и сессий." "PostgreSQL" "Data,Database"
                graph = container "Knowledge Graph" "Сущности, отношения, тексты чанков и provenance." "Neo4j" "Data,Database"
                vectors = container "Vector Index" "Эмбеддинги, chunk_id, версии и фильтры ACL." "Qdrant" "Data,Database"
                originals = container "Хранилище оригиналов" "Защищённые исходные файлы для просмотра и повторной обработки." "Local volume" "Data,Storage"
                llm = container "LLM / VLM Serving" "Генерация, извлечение знаний, анализ изображений; без доступа к БД." "Self-hosted OpenAI-compatible API" "Data,Model"
                embeddings = container "Embedding Serving" "Векторизация запросов и фрагментов." "Self-hosted" "Data,Model"
                reranker = container "Reranker Serving" "Ранжирование только разрешённых фрагментов." "Self-hosted" "Data,Model"
            }
            group "Observability" {
                collector = container "Telemetry Collector" "Принимает и маршрутизирует безопасную телеметрию." "OpenTelemetry Collector" "Observability"
                jaeger = container "Trace Storage / UI" "Хранение и просмотр трассировок." "Jaeger" "Observability"
                prometheus = container "Metrics Storage" "Сбор и хранение метрик." "Prometheus" "Observability"
                grafana = container "Dashboards" "Визуализация метрик." "Grafana" "Observability"
            }
        }

        // L1: явные связи, не выводятся автоматически из L2.
        employee -> platform "Задаёт вопросы, получает ответы и ссылки" "HTTPS"
        curator -> platform "Загружает документы, управляет ACL" "HTTPS"
        operator -> platform "Эксплуатация и аудит" "Защищённый доступ"
        curator -> corporateFiles "Получает исходные файлы"
        bitrix -> curator "Передаёт JSON-экспорт для ручного импорта" "JSON"
        confluence -> curator "Передаёт экспорт документации" "Markdown"
        platform -> bitrix "Целевой API-импорт; не в MVP" "REST API" "Target"
        platform -> confluence "Целевой API-импорт; не в MVP" "REST API" "Target"

        // L2: frontend обращается к API через gateway, не к БД.
        employee -> gateway "Открывает UI и задаёт вопросы" "HTTPS"
        curator -> gateway "Загружает документы и управляет доступом" "HTTPS"
        gateway -> frontend "Отдаёт интерфейс" "HTTP / internal"
        frontend -> gateway "Отправляет запросы API" "HTTPS"
        gateway -> backend "Маршрутизирует запросы API" "HTTP / internal"
        backend -> bitrix "Целевой API-импорт; не в MVP" "REST API" "Target"
        backend -> confluence "Целевой API-импорт; не в MVP" "REST API" "Target"
        gateway -> keycloak "Маршрутизирует вход OIDC (целевая схема)" "HTTPS"
        frontend -> keycloak "Вход через Authorization Code + PKCE" "OIDC"
        backend -> keycloak "Получает JWKS по доверенному внутреннему адресу" "HTTPS / local HTTP"
        keycloak -> identityDb "Хранит учётные записи и сессии" "SQL"
        operator -> keycloak "Управляет IAM через защищённую панель" "HTTPS"
        backend -> registry "Проверяет актуальные права и версии; управляет реестром" "SQL"
        backend -> graph "Обходит разрешённый граф; читает и записывает чанки" "Bolt / Cypher"
        backend -> vectors "Индексирует и ищет с ACL-фильтрами" "REST / gRPC"
        backend -> originals "Читает и сохраняет исходные файлы после авторизации" "Filesystem"
        backend -> llm "Передаёт разрешённый контекст или материал ingestion" "Internal API"
        backend -> embeddings "Получает эмбеддинги" "Internal API"
        backend -> reranker "Ранжирует разрешённые чанки" "Internal API"
        backend -> collector "Отправляет безопасные traces и metrics" "OTLP"
        collector -> jaeger "Передаёт трассировки" "OTLP"
        prometheus -> collector "Собирает опубликованные метрики" "HTTP scrape"
        grafana -> prometheus "Запрашивает метрики" "HTTP API"
        operator -> grafana "Просматривает метрики" "Защищённый доступ"
        operator -> jaeger "Просматривает трассировки" "Защищённый доступ"

        // L3: компоненты backend; все обращения к защищённым данным проходят через authorization.
        gateway -> api "Передаёт запросы" "HTTP"
        api -> auth "Проверяет access token и определяет доступ"
        api -> agent "Запускает запрос с доверенным контекстом"
        api -> docs "Вызывает операции с документами"
        api -> memory "Управляет сессией"
        memory -> auth "Проверяет владельца и права"
        memory -> registry "Читает и пишет метаданные сессий" "SQL"
        auth -> keycloak "Получает JWKS; проверяет актуальность сессии согласно политике" "OIDC"
        auth -> registry "Читает актуальные ACL, роли и active_version" "SQL"
        agent -> guard "Валидирует вход и выход"
        agent -> planner "Планирует запрос и оценивает контекст"
        agent -> tools "Выполняет начальный и дополнительный поиск"
        agent -> context "Получает разрешённый контекст и ссылки"
        agent -> models "Генерирует ответ на разрешённом контексте"
        agent -> telemetry "Записывает безопасные события выполнения"
        planner -> models "Анализ вопроса и разрешённых знаний"
        planner -> context "Получает проверенный контекст для оценки"
        tools -> retrieval "Вызывает vector_search, lookup_entity, graph_search"
        tools -> telemetry "Фиксирует вызовы и время"
        retrieval -> auth "Проверяет ACL и версию до каждого перехода"
        retrieval -> vectors "Поиск с фильтрами разрешённых версий" "REST / gRPC"
        retrieval -> graph "Параметризованные запросы, только разрешённые пути" "Bolt"
        retrieval -> models "Получает embedding запроса"
        context -> retrieval "Получает чанки по ID"
        context -> auth "Перепроверяет актуальные права перед моделью"
        context -> models "Ранжирует доступные тексты"
        guard -> auth "Проверяет актуальность всех источников перед выдачей"
        docs -> auth "Проверяет право управлять документом"
        docs -> registry "Регистрирует версии, ACL, состояния; переключает active_version" "SQL"
        docs -> originals "Сохраняет и читает оригиналы" "Filesystem"
        docs -> ingestion "Индексирует подготовленную версию"
        docs -> graph "Удаляет устаревшие подтверждения" "Bolt"
        docs -> vectors "Удаляет устаревшие векторы" "REST / gRPC"
        ingestion -> originals "Читает файл зарегистрированной версии"
        ingestion -> models "VLM, extraction, judge, embeddings"
        ingestion -> graph "Записывает валидированные знания и provenance" "Bolt"
        ingestion -> vectors "Записывает эмбеддинги и метаданные" "REST / gRPC"
        ingestion -> telemetry "Метрики и статус индексации"
        models -> llm "Генерация и мультимодальный анализ" "Internal API"
        models -> embeddings "Векторизация" "Internal API"
        models -> reranker "Ранжирование" "Internal API"
        telemetry -> collector "Безопасные traces и metrics" "OTLP"

        // L4: проектные Python-контракты, не reverse engineering готового кода.
        codeState = element "AgentState" "TypedDict" "question, search_targets, candidate_ids, next_action, iteration, answer, citations" "Code"
        codeCtx = element "AgentContext" "TypedDict" "user_id, session_id, project_id, limits; доверенный backend" "Code"
        codeRuntime = element "AgentRuntime" "Python module" "Компилирует StateGraph, исполняет условные переходы" "Code"
        codeDispatch = element "ToolDispatcher" "Python class" "Allowlist, typed args, budgets, execution" "Code"
        codeArgs = element "SearchArgs" "Pydantic models" "VectorSearchArgs, LookupEntityArgs, GraphSearchArgs" "Code"
        codeRetrieval = element "RetrievalService" "Python class" "vector_search, lookup_entity, graph_search, get_chunk" "Code"
        codeAuth = element "AuthorizationService" "Python class" "validate_token, authorize_source, authorize_hop, current_scope" "Code"
        codeEvidence = element "EvidenceRef" "Data class" "chunk_id, document_id, version, retrieval_methods" "Code"
        codeBuilder = element "ContextBuilder" "Python class" "authorize, rerank, fit_budget, citations" "Code"
        codeRuntime -> codeState "Читает и обновляет"
        codeRuntime -> codeCtx "Получает доверенный контекст"
        codeRuntime -> codeDispatch "Вызывает разрешённый инструмент"
        codeRuntime -> codeBuilder "Готовит контекст"
        codeDispatch -> codeArgs "Валидирует"
        codeDispatch -> codeRetrieval "Вызывает"
        codeRetrieval -> codeAuth "Проверяет доступ и версии"
        codeRetrieval -> codeEvidence "Возвращает ссылки на evidence"
        codeBuilder -> codeEvidence "Использует"
        codeBuilder -> codeAuth "Перепроверяет права"
    }

    views {
        systemContext platform "C4_L1_Context" "Контекст системы: ручной импорт MVP и целевые API-интеграции (пунктир)." {
            include employee curator operator platform bitrix confluence corporateFiles
            autoLayout lr
            title "C4 L1 — System Context | DevKnowledge AI"
        }
        container platform "C4_L2_Container" "Контейнеры MVP; физическое размещение и конкретные технологии serving уточняются на Deployment." {
            include employee curator operator gateway frontend keycloak identityDb backend registry graph vectors originals llm embeddings reranker collector jaeger prometheus grafana
            autoLayout lr
            title "C4 L2 — Container | DevKnowledge AI"
        }
        component backend "C4_L3_Agent" "Backend: агент, retrieval, авторизация и безопасный контекст." {
            include gateway keycloak api auth agent planner tools retrieval context guard memory models telemetry registry graph vectors llm embeddings reranker collector
            autoLayout lr
            title "C4 L3 — Agent and Retrieval"
        }
        component backend "C4_L3_Ingestion" "Backend: жизненный цикл и обработка источников." {
            include gateway keycloak api auth docs ingestion models telemetry registry graph vectors originals llm embeddings collector
            autoLayout lr
            title "C4 L3 — Ingestion and Document Lifecycle"
        }
        custom "C4_L4_Code" {
            title "C4 L4 — Agent Python contracts (design)"
            include codeState codeCtx codeRuntime codeDispatch codeArgs codeRetrieval codeAuth codeEvidence codeBuilder
            autoLayout lr
        }
        styles {
            element "Element" {
                shape RoundedBox
                background #e6eef8
                color #17365d
                stroke #315b89
                fontSize 24
            }
            element "Person" {
                shape Person
                background #dce7f6
            }
            element "Software System" {
                background #d7e8f7
                stroke #1d4e89
            }
            element "External" {
                background #eeeeee
                color #333333
                stroke #777777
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
                shape RoundedBox
                background #f1e9f7
                color #47315a
                stroke #745093
            }
            element "Group" {
                color #64748b
                stroke #94a3b8
            }
            relationship "Relationship" {
                color #64748b
                style solid
                thickness 2
                fontSize 20
            }
            relationship "Target" {
                color #64748b
                style dashed
            }
        }
    }
}
