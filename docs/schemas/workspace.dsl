workspace "DevKnowledge AI" "Защищённая мультимодальная платформа корпоративных знаний. Проектная архитектура MVP и обозначенные целевые интеграции." {
    !impliedRelationships false

    model {
        employee = person "Участник проекта" "Разработчик, аналитик, архитектор: задаёт вопросы и проверяет источники."
        curator = person "Ответственный за знания" "Загружает документы, управляет актуальностью и ACL."
        operator = person "DevOps / ИБ" "Эксплуатация, наблюдаемость и аудит безопасности."

        bitrix = softwareSystem "Битрикс24" "Корпоративные задачи и требования. В MVP — учебный JSON-экспорт." "External"
        confluence = softwareSystem "Confluence" "Документация продукта. В MVP — экспорт Markdown." "External"
        corporateFiles = softwareSystem "Файловое хранилище организации" "Исходные PDF, DOCX, PNG и Markdown." "External"

        platform = softwareSystem "DevKnowledge AI" "Защищённый поиск корпоративных знаний, ответы с проверяемыми источниками и разграничение доступа." {
            group "User Access" {
                gateway = container "API Gateway" "HTTPS, маршрутизация и ограничение внешнего доступа." "Reverse proxy (выбор продукта открыт)" "Access"
                frontend = container "Web UI" "Вопросы, ссылки на источники, управление документами." "Web frontend (выбор технологии открыт)" "Access"
            }
            group "Identity and Access" {
                keycloak = container "Keycloak" "Внутренний IdP: OIDC, вход, токены, учётные записи и сессии." "Keycloak" "Access"
                identityDb = container "Identity Database" "Учётные записи и состояние IAM, отдельный том и credentials." "PostgreSQL" "Data,Database"
            }
            group "Control Plane" {
                backend = container "Backend" "JWT validation, RBAC/ACL, LangGraph, GraphRAG, ingestion, guardrails и жизненный цикл документов." "Python / FastAPI" "Control" {
                    api = component "API Controllers" "REST API: принимает запросы; через IAM-адаптер и сервис прав формирует доверенный контекст для разрешённых операций." "FastAPI" "Control"
                    authentication = component "Authentication Adapter" "Проверяет access token Keycloak: подпись, issuer, audience, expiry и тип; возвращает проверенную identity. Не хранит пароли и не выдаёт токены." "Python / OIDC JWT library (план)" "Control"
                    auth = component "Authorization Service" "По проверенной identity определяет актуальные проектные роли, разрешённые источники, версии и операции; default deny. Не валидирует JWT." "Python" "Control"
                    agent = component "Agent Runtime" "LangGraph State, маршрутизация, лимиты, условные переходы и завершение." "LangGraph" "Control"
                    planner = component "Query Planner / Context Assessor" "Типизированные цели поиска, оценка достаточности, выбор разрешённого действия." "Python / LLM" "Control"
                    tools = component "Tool Dispatcher" "Валидирует аргументы; вызывает только read-only инструменты из allowlist." "Python / Pydantic" "Control"
                    retrieval = component "Knowledge Retrieval" "Векторный и точный поиск, Bounded BFS с проверкой каждого hop, объединение чанков." "Python" "Control"
                    context = component "Context Builder" "Повторная авторизация, reranking, бюджет токенов, проверяемые ссылки." "Python" "Control"
                    guard = component "Guardrails" "Проверяет вход, выход и ссылки на источники; блокирует обнаруженные нарушения." "Python" "Control"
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
        employee -> platform "Задаёт вопросы, получает ответы и ссылки"
        curator -> platform "Загружает документы и управляет доступом"
        operator -> platform "Эксплуатирует систему и проводит аудит"
        curator -> corporateFiles "Получает исходные файлы"
        curator -> bitrix "Получает экспорт задач для ручного импорта"
        curator -> confluence "Получает экспорт документации"
        platform -> bitrix "Целевой автоматизированный импорт; не в MVP" "" "Target"
        platform -> confluence "Целевой автоматизированный импорт; не в MVP" "" "Target"

        // L2: frontend обращается к API через gateway, не к БД.
        employee -> gateway "Открывает UI и задаёт вопросы" "HTTPS"
        curator -> gateway "Загружает документы и управляет доступом" "HTTPS"
        gateway -> frontend "Отдаёт интерфейс" "HTTP / internal"
        frontend -> gateway "Отправляет запросы API" "HTTPS"
        gateway -> backend "Маршрутизирует запросы API" "HTTP / internal"
        backend -> bitrix "Целевой API-импорт; не в MVP" "REST API" "Target"
        backend -> confluence "Целевой API-импорт; не в MVP" "REST API" "Target"
        gateway -> keycloak "Маршрутизирует вход OIDC (целевая схема)" "HTTPS" "Target"
        frontend -> keycloak "Инициирует вход через браузер (Authorization Code + PKCE)" "OIDC / HTTP(S)"
        backend -> keycloak "Получает JWKS по доверенному внутреннему адресу" "OIDC / HTTP(S)"
        keycloak -> identityDb "Хранит учётные записи и сессии" "SQL"
        operator -> keycloak "Управляет IAM через защищённую панель" "HTTP(S)"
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
        api -> authentication "Проверяет access token и получает подтверждённую identity" "Python call"
        api -> auth "Проверяет проектные права по подтверждённой identity" "Python call"
        api -> agent "Запускает запрос с доверенным контекстом" "Python call"
        api -> docs "Вызывает операции с документами" "Python call"
        api -> memory "Управляет сессией" "Python call"
        memory -> auth "Проверяет владельца и права" "Python call"
        memory -> registry "Читает и пишет метаданные сессий" "SQL"
        authentication -> keycloak "Получает JWKS по настроенному адресу; интроспекция при необходимости (план)" "OIDC / HTTP(S)"
        auth -> registry "Читает актуальные ACL, роли и active_version" "SQL"
        agent -> guard "Валидирует вход и выход" "Python call"
        agent -> planner "Планирует запрос и оценивает контекст" "Python call"
        agent -> tools "Выполняет начальный и дополнительный поиск" "Python call"
        agent -> context "Получает разрешённый контекст и ссылки" "Python call"
        agent -> models "Генерирует ответ на разрешённом контексте" "Python call"
        agent -> telemetry "Записывает безопасные события выполнения" "Python call"
        planner -> models "Анализ вопроса и разрешённых знаний" "Python call"
        planner -> context "Получает проверенный контекст для оценки" "Python call"
        tools -> retrieval "Вызывает vector_search, lookup_entity, graph_search" "Python call"
        tools -> telemetry "Фиксирует вызовы и время" "Python call"
        retrieval -> auth "Проверяет ACL и версию до каждого перехода" "Python call"
        retrieval -> vectors "Поиск с фильтрами разрешённых версий" "REST / gRPC"
        retrieval -> graph "Параметризованные запросы, только разрешённые пути" "Bolt"
        retrieval -> models "Получает embedding запроса" "Python call"
        context -> retrieval "Получает чанки по ID" "Python call"
        context -> auth "Перепроверяет актуальные права перед моделью" "Python call"
        context -> models "Ранжирует доступные тексты" "Python call"
        guard -> auth "Проверяет актуальность всех источников перед выдачей" "Python call"
        docs -> auth "Проверяет право управлять документом" "Python call"
        docs -> registry "Регистрирует версии, ACL, состояния; переключает active_version" "SQL"
        docs -> originals "Сохраняет и читает оригиналы" "Filesystem"
        docs -> ingestion "Индексирует подготовленную версию" "Python call"
        docs -> graph "Удаляет устаревшие подтверждения" "Bolt"
        docs -> vectors "Удаляет устаревшие векторы" "REST / gRPC"
        ingestion -> originals "Читает файл зарегистрированной версии" "Python call"
        ingestion -> models "VLM, extraction, judge, embeddings" "Python call"
        ingestion -> graph "Записывает валидированные знания и provenance" "Bolt"
        ingestion -> vectors "Записывает эмбеддинги и метаданные" "REST / gRPC"
        ingestion -> telemetry "Метрики и статус индексации" "Python call"
        models -> llm "Генерация и мультимодальный анализ" "Internal API"
        models -> embeddings "Векторизация" "Internal API"
        models -> reranker "Ранжирование" "Internal API"
        telemetry -> collector "Безопасные traces и metrics" "OTLP"

        // L4: проектная детализация одного компонента Agent Runtime.
        codeState = element "AgentState" "TypedDict" "question, search_targets, candidate_ids, next_action, iteration, answer, citations" "Code"
        codeCtx = element "AgentContext" "TypedDict" "user_id, session_id, project_id, limits; доверенный backend, без JWT и пароля" "Code"
        codeRuntime = element "AgentRuntime" "Python module" "Компилирует StateGraph и запускает запрос" "Code"
        codeRouter = element "route_next" "Python function" "Маршрутизация по достаточности контекста и бюджету; безопасное завершение" "Code"
        codeBudget = element "ExecutionBudget" "Python class" "Лимиты итераций, времени и повторных вызовов" "Code"
        codeNodes = element "AgentNodes" "Python module" "Узлы графа вызывают контракты retrieval, tools, guardrails и models" "Code"
        codeRuntime -> codeState "Читает и обновляет" "Python call"
        codeRuntime -> codeCtx "Получает доверенный контекст" "Python call"
        codeRuntime -> codeRouter "Регистрирует условные переходы" "Python call"
        codeRuntime -> codeNodes "Регистрирует узлы" "Python call"
        codeRouter -> codeState "Читает состояние" "Python call"
        codeRouter -> codeBudget "Проверяет лимиты" "Python call"
        codeNodes -> codeState "Возвращает обновления" "Python call"
        codeNodes -> codeCtx "Использует доверенный контекст" "Python call"
        codeNodes -> codeBudget "Учитывает бюджет выполнения" "Python call"

        // Дополнительная диаграмма интерфейсов безопасности, не отдельный уровень C4.
        codeAuthentication = element "AuthenticationAdapter" "Python class" "validate_access_token; получает JWKS, проверяет claims" "Code"
        codeIdentity = element "VerifiedIdentity" "Data class" "issuer, subject; без пароля и сырого access token" "Code"
        codeAuth = element "AuthorizationService" "Python class" "current_scope, authorize_source, authorize_hop; без validate_token" "Code"
        codeAccess = element "AuthorizationScope" "Data class" "user_id, project_id, разрешённые document_id/version; актуализируется при доступе" "Code"
        codeApi = element "API dependency" "FastAPI function" "Получает токен, вызывает IAM-адаптер и проверку проектного доступа" "Code"
        codeRetrieval = element "RetrievalService" "Python class" "vector_search, lookup_entity, graph_search, get_chunk" "Code"
        codeEvidence = element "EvidenceRef" "Data class" "chunk_id, document_id, version, retrieval_methods" "Code"
        codeBuilder = element "ContextBuilder" "Python class" "authorize, rerank, fit_budget, citations" "Code"
        codeApi -> codeAuthentication "Проверяет токен" "Python call"
        codeAuthentication -> codeIdentity "Возвращает проверенную identity" "Python call"
        codeApi -> codeAuth "Проверяет проектный доступ" "Python call"
        codeAuth -> codeIdentity "Использует проверенную identity" "Python call"
        codeAuth -> codeAccess "Вычисляет актуальную область доступа" "Python call"
        codeRetrieval -> codeAuth "Проверяет доступ и версии" "Python call"
        codeRetrieval -> codeEvidence "Возвращает ссылки на evidence" "Python call"
        codeBuilder -> codeEvidence "Использует" "Python call"
        codeBuilder -> codeAuth "Перепроверяет права" "Python call"
    }

    views {
        systemContext platform "C4_L1_Context" "Контекст системы: ручной импорт MVP и целевые интеграции (пунктир)." {
            include employee curator operator platform bitrix confluence corporateFiles
            autoLayout lr
            title "C4 L1 — System Context | DevKnowledge AI"
        }
        container platform "C4_L2_Container" "Проектные контейнеры MVP и целевой gateway; локальный bootstrap обращается к API и IAM напрямую. Развёртывание — отдельно." {
            include employee curator operator gateway frontend keycloak identityDb backend registry graph vectors originals llm embeddings reranker collector jaeger prometheus grafana
            autoLayout lr
            title "C4 L2 — Container | DevKnowledge AI"
        }
        component backend "C4_L3_Agent" "Backend: аутентификация по токену, предметная авторизация, агент, retrieval и контекст." {
            include gateway keycloak api authentication auth agent planner tools retrieval context guard memory models telemetry registry graph vectors llm embeddings reranker collector
            autoLayout lr
            title "C4 L3 — Agent and Retrieval"
        }
        component backend "C4_L3_Ingestion" "Backend: аутентификация по токену, предметная авторизация, жизненный цикл и обработка источников." {
            include gateway keycloak api authentication auth docs ingestion models telemetry registry graph vectors originals llm embeddings collector
            autoLayout lr
            title "C4 L3 — Ingestion and Document Lifecycle"
        }
        custom "C4_L4_Code" {
            title "C4 L4 — Agent Runtime (projected code)"
            include codeState codeCtx codeRuntime codeRouter codeBudget codeNodes
            autoLayout lr
        }
        custom "Security_Contracts" {
            title "Supplementary — Security interfaces (projected code)"
            include codeApi codeAuthentication codeIdentity codeAuth codeAccess codeRetrieval codeEvidence codeBuilder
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
