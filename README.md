# DevKnowledge AI

Защищённая мультимодальная платформа корпоративных знаний. OTUS AI Architect.

## Быстрый запуск синтетического демостенда

Из корня репозитория: `docker compose -f infra/compose.demo.yaml up -d --build`. Требуется NVIDIA GPU и Docker Compose. Подробности, тестовые учётные записи и диагностика: [Demo Bootstrap](docs/demo-bootstrap.md). Первый чистый запуск подлежит проверке.

Ниже сохранены исторические инструкции по поэтапной разработке; они не отражают весь текущий MVP.

## Состояние реализации

Реализованы FastAPI, конфигурация, liveness/readiness, Docker Compose для PostgreSQL, Neo4j, Qdrant и Keycloak с собственной БД, Authentication Adapter и защищённый GET /api/v1/me. Пользователь подтвердил запуск Keycloak, импорт realm и вход двух пользователей в Account Console. Проверка токенов приложения через Swagger ещё предстоит. Предметная авторизация, схема данных, ACL, ingestion, LangGraph, модели, frontend, gateway, Vault и observability ещё не реализованы. Health endpoints проверяют только базовую инфраструктуру; READY не означает готовность GraphRAG.

## Запуск bootstrap (из корня проекта)

1. Скопировать `infra/.env.example` в `infra/.env`. Указать пять разных непустых секретов (предпочтительно случайных; минимальная длина определяется самим сервисом). Например, `python -c "import secrets; print(secrets.token_hex(24))"` пять раз. Не коммитить `.env`.
2. В терминале:

```sh
cd infra
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

3. Открыть `http://localhost:8000/health/live` и `http://localhost:8000/health/ready`. Первый ожидаемо возвращает HTTP 200; второй возвращает HTTP 200, когда три БД приложения и OIDC discovery Keycloak доступны с настроенными учётными данными, иначе HTTP 503. Swagger: `http://localhost:8000/docs`.

4. Логи: `docker compose logs backend`. Остановка: `docker compose down` (тома сохраняются).

Базы не публикуют порты на хост. Backend опубликован только на loopback; сеть `data` внутренняя. Это локальный bootstrap, не целевое защищённое развертывание. Сеть `entry` допускает исходящие соединения; полная изоляция и сетевые политики будут настроены позже. Для автономного контура образы и зависимости должны быть заранее доставлены во внутреннее хранилище; стандартная сборка может обращаться к публичным реестрам.

## Unit-тесты

Из корня репозитория:

```sh
python -m pip install -r backend/requirements.txt pytest
# Linux/macOS
PYTHONPATH=backend python -m pytest tests/test_bootstrap.py tests/test_authentication.py -q
# PowerShell
$env:PYTHONPATH="backend"; python -m pytest tests/test_bootstrap.py tests/test_authentication.py -q
```

Тесты имитируют ответы зависимостей и проверяют обработку ошибок, а не реальное соединение с БД. Проверка Compose и интеграционные тесты выполняются в окружении с Docker.

## Документация

- `docs/adr/` — архитектурные решения.
- `docs/schemas/` — Structurizr и Draw.io.
- `data/` — учебный корпус.

## Keycloak (локальная разработка)

- Админ-панель: http://localhost:8080/admin — вход с `KEYCLOAK_ADMIN_USERNAME` и `KEYCLOAK_ADMIN_PASSWORD` из локального `.env`.
- Realm `devknowledge` импортируется при первом запуске. В Users создайте две тестовые учётные записи, назначьте им уникальные локальные пароли. Проектные роли будут храниться в БД приложения после реализации ACL.
- Проверка discovery: http://localhost:8080/realms/devknowledge/.well-known/openid-configuration; issuer должен быть `http://localhost:8080/realms/devknowledge`.
- Для backend внутренний адрес получения JWKS — `http://keycloak:8080/realms/devknowledge/protocol/openid-connect/certs`; ожидаемый issuer остаётся внешним.
- `start-dev` и HTTP используются исключительно для локального запуска; не публиковать порты наружу. Обновление realm JSON не меняет уже импортированный realm автоматически.
- JWT-валидация реализована на PyJWT[crypto] с RS256, проверкой issuer, audience, срока, обязательных claims, типа Bearer и subject. JWKS берутся по доверенному внутреннему адресу; ключи кэшируются до 300 секунд. Проектные права реализованы в AuthorizationService; первоначальное назначение ролей выполняется вручную. Пользователи не создаются автоматически.

## Проверка OIDC после обновления backend

Сохранить изменённые файлы в локальную копию репозитория, включая обе папки `backend/app/security` и `backend/app/api` с `__init__.py`. Не заменять локальный `.env`.

```sh
cd infra
docker compose up -d --build --no-deps backend
docker compose logs --tail=80 backend
```

1. Открыть http://localhost:8000/docs (именно localhost, не 127.0.0.1: redirect URI зарегистрирован с localhost).
2. Вызвать GET /api/v1/me без авторизации: ожидается 401.
3. Нажать Authorize, выбрать scope openid, оставить client_id devknowledge-web, client_secret пустым. Войти в Keycloak через Authorization Code + PKCE, согласиться на вход при необходимости.
4. Вызвать GET /api/v1/me: ожидается 200, поля issuer, subject и username. Для developer и employee subject различается. Не копировать токен в логи или переписку.
5. Для смены пользователя использовать отдельный профиль браузера/новую приватную сессию после закрытия всех приватных окон либо выйти из сессии Keycloak через Account Console. Logout в Swagger сам по себе не завершает SSO-сессию.

401 означает отсутствие/невалидность токена; 503 означает недоступность доверенного JWKS при необходимости получить ключ. При ошибке сообщить HTTP status и безопасное сообщение, без JWT, паролей и секретов.

Unit-тесты используют реальные RSA-подписи с локальными тестовыми ключами, но имитируют ответы JWKS и БД. Проверка Swagger в браузере и реального токена Keycloak не проведена в среде разработки. JWT может оставаться действительным до истечения TTL; немедленный отзыв проектных прав будет обеспечен отдельным Authorization Service. Swagger UI пока использует стандартные CDN-ресурсы FastAPI: для автономного контура нужно включить локальные статические ресурсы или отдельный локальный frontend.

## PostgreSQL: реестр и проектные роли

После подтверждения входа двух пользователей через Swagger применить миграцию в БД **devknowledge** (не keycloak). Из папки `infra`, PowerShell:

```powershell
Get-Content -Raw migrations/0001_registry.sql | docker compose exec -T postgres psql -U devknowledge -d devknowledge -v ON_ERROR_STOP=1
Get-Content -Raw ../tests/test_registry.sql | docker compose exec -T postgres psql -U devknowledge -d devknowledge -v ON_ERROR_STOP=1
```

Миграция однократная, транзакционная; повторное выполнение после успешной установки не требуется. Smoke test выполняется с откатом тестовых строк и должен вывести `Registry smoke test PASSED`. SQL пока не проверялся на реальном PostgreSQL в среде автора.

Для первичного назначения проектных ролей получи `subject` каждого пользователя из `/api/v1/me` в соответствующей сессии. Не используй username вместо subject и не копируй JWT. Подставь два разных значения в следующую команду (PowerShell):

```powershell
Get-Content -Raw migrations/seed-demo.sql | docker compose exec -T postgres psql -U devknowledge -d devknowledge -v ON_ERROR_STOP=1 -v developer_sub="ID_DEVELOPER" -v employee_sub="ID_EMPLOYEE"
```

Seed предназначен только для первоначальной настройки синтетического ReportHub, не для регулярного восстановления ролей после отзыва. Роль привязана к членству в проекте; ACL документа разрешает определённые роли этого же проекта. Представление `authorized_document_versions` возвращает только разрешённые пары документ/активная READY-версия. Документы ещё не импортированы; пустое представление на этом этапе нормально. Backend читает это представление через RegistryRepository и AuthorizationService. Не передавать пользователю результаты запросов по чужим identity; параметры должен брать backend из проверенного JWT.


## Проверка Authorization Service

OIDC-вход и SQL smoke test подтверждены пользователем локально. Новые Python-тесты используют подменённые DB-соединения и аутентификацию; реальное подключение нового репозитория проверяется следующим сценарием.

После `seed-demo.sql` перенесите новые `backend/app/repositories/`, `backend/app/security/access_scope.py`, `backend/app/security/authorization.py`, `backend/app/api/access.py`, обновлённый `backend/app/main.py` и `tests/test_authorization.py` в локальную копию. Другие файлы security и api не удалять. Из infra:

```powershell
docker compose up -d --build --no-deps backend
```

В Swagger (`http://localhost:8000/docs`) авторизуйтесь и вызовите `GET /api/v1/projects/{project_id}/access` с `project_id=reporthub`. Ожидается 200 и `roles: ["developer"]` для developer, `roles: ["employee"]` для employee. Без токена — 401; неизвестный проект или отсутствие членства/ролей — одинаковый 403; недоступный реестр — 503. Для смены пользователя используйте отдельную браузерную сессию. Endpoint `/api/v1/me` по-прежнему возвращает подтверждённую личность даже без проектных ролей.

Внутренний `AccessScope` содержит разрешённые пары document_id/version и acl_revision, но диагностический API возвращает только проект и роли. Snapshot не является постоянным разрешением: перед получением защищённых данных и передачей в модель требуется актуальная проверка. Графовый ACL, фильтрация Qdrant, финальная проверка контекста ещё не реализованы.

```powershell
# Из корня проекта
$env:PYTHONPATH="backend"; python -m pytest tests/test_authorization.py -q
```

## Neo4j schema (14.1)

See [graph storage contract](docs/graph-storage.md) for initialization and the live smoke test. Run after the PostgreSQL registry and OIDC/RBAC checks. No ingestion or graph API is enabled yet.

## Storage ACL integration (14.6–14.7)

See [storage ACL integration](docs/storage-acl-integration.md) for the real three-store smoke test and its scope. Run only in local development after initializing PostgreSQL, Neo4j and Qdrant.
