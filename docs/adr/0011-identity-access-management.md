# ADR-011 — Identity and Access Management

## Status
Accepted — проектное решение. Инфраструктурный bootstrap подготовлен; запуск Docker и интеграция JWT ещё не подтверждены.

## Context
Защищённая корпоративная платформа требует аутентификации, проверки доступа к проектам, документам, чанкам и отношениям графа. Локальная демонстрация должна работать без внешнего IdP. ADR-006 и ADR-008 сохраняют силу: актуальные проектные права и версии — в PostgreSQL.

## Alternatives
- Собственная аутентификация FastAPI: меньше инфраструктуры, но собственные пароли, токены и сессии, дополнительные риски и трудозатраты.
- Self-hosted Keycloak: стандартный OIDC, готовая панель управления, отдельная эксплуатация.

## Decision
Keycloak — внутренний IAM-компонент платформы. Realm `devknowledge`, публичный клиент `devknowledge-web` с Authorization Code Flow + PKCE S256, ресурс `devknowledge-api` и audience mapper для access token. Не используем password grant, implicit flow и публичную регистрацию. В bootstrap импортируем realm без тестовых паролей; два тестовых пользователя создаются локально через админ-панель. Для локальной разработки Keycloak 26.8.2 запускается через Docker Compose `start-dev`, loopback `127.0.0.1:8080`. Публичный issuer `http://localhost:8080/realms/devknowledge`, внутренний endpoint `http://keycloak:8080/realms/devknowledge`. Backend проверяет ожидаемые issuer, audience, подпись, срок действия, допустимый алгоритм и тип access token; ключи получает только с настроенного доверенного JWKS endpoint. Не доверяет адресу ключей из токена. Не хранит пароль, не выпускает токены. В БД приложения пользователь сопоставляется по уникальной паре (issuer, subject); проектные роли, active flag и ACL хранятся отдельно от Keycloak. При каждом доступе к источнику проверяется актуальная авторизация; при недоступности источника прав — fail closed. Отзыв ролей/ACL приложения действует через PostgreSQL. Отключение аккаунта Keycloak и отзыв сессии не гарантируют мгновенной инвалидизации уже выпущенного JWT при локальной проверке; короткий TTL 300 сек и политика интроспекции для чувствительных операций должны быть проверены отдельно. Не передавать токены в LLM или телеметрию.

Keycloak использует отдельный PostgreSQL-контейнер с собственным томом, credentials и приватной сетью. Это небольшое отклонение от предложения одной инстанции PostgreSQL, выбранное для изоляции и отсутствия миграции bootstrap-тома. Для целевого контура — TLS, штатный режим запуска, reverse proxy, защищённая админ-панель, Vault; start-dev и HTTP только локально. Образы и зависимости должны быть заранее доставлены для air-gapped эксплуатации. LDAP/MFA/кластеризация не входят в MVP.

### Backend component boundaries
Authentication Adapter (Python / OIDC JWT library) validates Keycloak access tokens and returns a verified (issuer, subject). Authorization Service (Python) receives the verified identity, resolves current project roles and ACL in PostgreSQL, and enforces access to active evidence versions and operations. API controllers call both before protected operations; retrieval and context modules recheck authorization, not token issuance. Neither module stores passwords or issues tokens. Tokens are excluded from Agent State and model context. This is a logical component split inside one FastAPI container, not additional microservices. The library and introspection policy remain implementation choices.

## Consequences
Плюсы: меньше собственного кода управления идентичностью; стандартный OIDC, отделение IAM от предметной авторизации. Минусы: два дополнительных контейнера, отдельный том, настройка issuer/JWKS, интеграционные тесты. Аутентификация не заменяет ACL графа.

## Verification
Проверить docker compose config, запуск, discovery с ожидаемым issuer, вход двух пользователей через PKCE, корректный audience, отказ при невалидной подписи/issuer/audience/expiry, отключение пользователя и отзыв ACL в ходе запроса, изоляцию A/B. Bootstrap unit-тесты проверяют readiness с замокированными зависимостями; Docker, реальный вход и JWT пока не протестированы.

Справка: https://www.keycloak.org/getting-started/getting-started-docker ; https://www.keycloak.org/server/hostname ; https://www.keycloak.org/server/containers
