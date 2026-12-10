# DevKnowledge AI

Защищённая мультимодальная платформа корпоративных знаний. OTUS AI Architect.

## Состояние реализации

Первый инкремент: FastAPI, конфигурация, liveness/readiness и Docker Compose для PostgreSQL, Neo4j, Qdrant и Keycloak с собственной БД. Схема данных, ACL, ingestion, LangGraph, модели, frontend, gateway, Vault и observability ещё не реализованы. Health endpoints проверяют только базовую инфраструктуру; READY не означает готовность GraphRAG.

## Запуск bootstrap (из корня проекта)

1. Скопировать `infra/.env.example` в `infra/.env`. Указать пять разных случайных секретов (не менее 12 символов). Например, `python -c "import secrets; print(secrets.token_hex(24))"` пять раз. Не коммитить `.env`.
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
PYTHONPATH=backend python -m pytest tests/test_bootstrap.py -q
# PowerShell
$env:PYTHONPATH="backend"; python -m pytest tests/test_bootstrap.py -q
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
- JWT-валидация и защита API будут реализованы отдельным шагом. Пока доступны только health endpoints. Пользователи и роли не созданы автоматически.
