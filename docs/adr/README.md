# Реестр архитектурных решений — DevKnowledge AI

Ревизия: 2026-12-13. Все 13 решений приняты (Accepted, для области MVP/целевой стратегии). Статус решения не равен полноте реализации или прохождению всех тестов. Исторические формулировки, альтернативы и планы сохранены; раздел «Итоговая ревизия MVP» в каждом ADR имеет приоритет при описании фактической реализации.

| ADR | Решение | Состояние реализации |
|---|---|---|
| [ADR-001](0001-adr-id-matching.md) | Точное сопоставление ADR | Реализовано для известного inventory; ручная модерация отложена |
| [ADR-002](0002-multimodal-processing.md) | Гибридный ingestion | Реализовано; резервный OCR и универсальная вёрстка не подтверждены |
| [ADR-003](0003-minimal-graph-ontology.md) | Schema-first, 4 типа узлов | Реализовано |
| [ADR-004](0004-graph-relationships.md) | 6 отношений с provenance | Реализовано |
| [ADR-005](0005-entity-resolution.md) | Детерминированный resolver | Реализовано для доверенного каталога |
| [ADR-006](0006-provenance-based-access-control.md) | ACL каждого доказательства | Реализовано; проверено на выбранных сценариях |
| [ADR-007](0007-knowledge-extraction-quality.md) | Validation + judge + evaluation | Реализовано; полные corpus F1/Ragas не измерены |
| [ADR-008](0008-data-lifecycle.md) | Версионирование и публикация | Частично: initial publication; update/delete/ACL orchestration отложены |
| [ADR-009](0009-agent-architecture.md) | Controlled LangGraph | Реализовано |
| [ADR-010](0010-graphrag-retrieval.md) | Bounded hybrid retrieval | Реализовано; comparative evaluation выполнена |
| [ADR-011](0011-identity-access-management.md) | Keycloak + project ACL | Реализовано локально |
| [ADR-012](0012-model-selection-serving.md) | Local vLLM / AWQ | Реализовано; bounded load выполнен, air-gap не проверен |
| [ADR-013](0013-observability.md) | OTel / Jaeger / Prometheus / Grafana | Реализовано; часть acceptance отложена |

## Доказательства и ограничения

- [Сравнительная оценка GraphRAG](../experiments/017-evaluation.md): 48 прогонов, основной агрегат 20 на режим, ACL checks 24/24 на режим; status accuracy не является semantic accuracy.
- [Нагрузочные испытания](../load-test-results.md): 38/38 валидных ответов; короткие closed-loop серии на RTX 4070.
- [Observability](../observability.md): локальный транспорт, трассы, дашборды и initial acceptance; оставшиеся проверки перечислены явно.
- [Air-gap](../air-gap-testing.md): отключённый runtime не проверен, PASS отсутствует.
- [Архитектурные схемы](../schemas/README.md): реализованный MVP отделён от целевой production архитектуры.

Ревизия документации выполнена по исходникам и ранее зафиксированным результатам; новый запуск тестов не проводился.
