# Отчёт по ДЗ 3

## 1. Запуск и воспроизведение

**Автор:** Гусманова Э.Э.

**Видео демонстрация на гугл диске:** [тык](https://drive.google.com/file/d/1LAX0EXJ5xrhDwne1G0_lBw89H7DTYz9x/view?usp=sharing)

Очень рекомендую посмотреть хотя бы последние 10 сек, там есть небольшое пожелание проверяющему от агента ;)

P.s. ни в коем случае не попытка задобрить!


**Оборудование:** WSL2 (Windows 11), NVIDIA RTX 5070 Ti 16 GB VRAM, 32 GB RAM

**Нужные зависимости:**

- Python 3.12
- uv
- Docker
- Docker Compose
- ollama

Основные команды для запуска и прогона тестов:

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama serve &
ollama pull qwen2.5:14b # ~ 9GB
cp .env.example .env
docker compose up -d --build
make health
make seed
make test
make eval CONFIG=baseline SPLIT=eval RUNS=2
make eval CONFIG=candidate SPLIT=eval RUNS=2
make load CONFIG=baseline CONCURRENCY=1
make load CONFIG=baseline CONCURRENCY=4
make load CONFIG=baseline CONCURRENCY=8
```

Перед прогоном бейзлайна и кандидата необходимо вписать AUTH_TOKENS в .env. Это можно сделать 2 командами:

```bash
python3 tools/generate_tokens.py | tee .auth_tokens
grep '^AUTH_TOKENS=' .auth_tokens >> .env
```

**Провайдер и модель, необходимые возможности, ограничения квот:** модель `qwen2.5:14b`, разворачивается локально через Ollama. Единственное ограничение - доступная память на устройстве.

**Embeddings:** FastEmbed `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 384 dim
 
 
**Версии:** Python 3.12, FastAPI, SQLAlchemy 2.x async, PostgreSQL 16.6, Qdrant 1.13.6, Phoenix (arizephoenix/phoenix:latest), Ollama latest, Docker latest, uv latest

**Примечание:** system prompt (улучшение его структуры), веб страница, 12 extra сценариев и makefile были сгенерированы через Deepseek. Через него же были отформатированы таблицы для этого отчёта.


## 2. Контракты и решения

**Хранилища**

| Данные | Хранилище | Источник истины |
|---|---|---|
| Организации, пользователи | PostgreSQL (`organizations`, `users`) | PostgreSQL |
| Диалоги, сообщения | PostgreSQL (`conversations`, `messages`) | PostgreSQL |
| Долговременная память (факты) | PostgreSQL (`memories`) | **PostgreSQL** |
| Векторный индекс памяти | Qdrant (`nimbusdesk_memory`) | индекс (пересоздаётся из Postgres) |
| Знания (документы, чанки) | Qdrant (`nimbusdesk_knowledge`) | `data/knowledge.jsonl` |
| Обращения, аккаунты, сервисы | HTTP-сервис (`:8001`) поверх `data/service_state.json` | `data/service_state.json` (атомарная запись) |
| Предложения обращений | PostgreSQL (`ticket_proposals`) | PostgreSQL |

**Принадлежность данных и роли**

- `Authorization: Bearer <token>` -> сервер сопоставляет токен с `(tenant_id, user_id, role)` (`api/dependencies.py`). Аргументы модели не влияют на контекст доступа.
- роли: `user` (свои диалоги/обращения своей организации), `operator` (обращения своей организации + доступ к `operator` документам).
- чужая организация недоступна обеим ролям: `get_ticket` проверяет `tenant_id == access.tenant_id` и (для `user`) `ticket.user_id == access.user_id`.


**Подтверждение действий**

- двухшаговое создание обращения: `propose_ticket` (LLM) -> `TicketProposal(status='pending', expires_at=now+15m)` -> возврат `proposal_id`. Обращение в `service_state` не создаётся.
- подтверждение только через `POST /api/v1/proposals/{proposal_id}/confirm`. Свободный текст "да" не считается подтверждением.
- любое новое TicketProposal помечает все старые pending как `superseded` -> старое предложение невозможно подтвердить (eval-18).

**Идемпотентность**

`proposal.idempotency_key` генерируется при создании, передаётся как `Idempotency-Key` в HTTP-сервис. В `StateStorage` совпадение ключа с другим payload -> 409. Повторный `confirm_proposal` возвращает `created=false` и тот же `ticket_id`.

**Политика параллельных сообщений**

Разные диалоги обрабатываются параллельно. Один диалог в текущей итерации обрабатывается последовательно средствами FastAPI (одновременные запросы к одному `conversation_id` не блокируются на уровне БД). В `AgentOrchestrator` история читается и пишется по одному запросу за раз.

**Состояния запроса**

- SSE: `status=started` (после приёма), `memory_recalled` (если есть память), `answering` (после получения ответа LLM), `completed` / `error`.
- `delta` содержит полный ответ (ollama не стримит).
- обрыв клиента прекращает генератор -> незавершённый ответ не сохраняется в `messages`.

**Обновление и удаление памяти**

- `PATCH /api/v1/memory/{id}`: инкремент `version`, обновление в Postgres + upsert в Qdrant.
- `DELETE /api/v1/memory/{id}` : `is_deleted=true`, `version += 1`, удаление из Qdrant.
- `memory.search`: Qdrant возвращает кандидатов, затем проверка `version` и `is_deleted` в Postgres, чтобы решать отставание индекса (eval-13).
- `tools/rebuild_memory_index.py`: восстановление индекса из Postgres `WHERE is_deleted=false`.

**Недоступность зависимостей**

- Qdrant down -> `check_qdrant` вернёт False -> `/health/ready` = `degraded` `search_knowledge` вернёт error, агент ответит без источников.
- LLM недоступна -> `AgentError("The assistant is temporarily unavailable")` -> SSE `event: error`.
- Service-State API down -> tool вернёт error, агент сообщит пользователю.


## 3. Baseline и candidate

**Гипотеза** 

Пользователи формулируют вопрос бытовым языком, а документы терминами (тариф, лимит, инцидент). Если переписать запрос через LLM в терминологический перед `search_knowledge`, recall@8 улучшится, а ответы по тарифам/ лимитам будут чаще опираться на правильную версию документа.

**Изменение в конфигурации.** 

`rag_query_rewrite=true` в `configs/candidate.yaml` -> дополнительный LLM-вызов перед каждым `search_knowledge` (`tools.py::_rewrite_query`).

**Что одинаково** 

`rag_top_k=8`, `rag_score_threshold=0.15`, системный prompt, набор инструментов, `memory_service`, `TicketProposalService`, модель `qwen2.5:14b`, температура 0, `LLM_MAX_OUTPUT_TOKENS=1200`, `agent_max_steps=8`, `agent_max_tool_calls=8`, `agent_max_llm_calls=8`.

**Критерии принятия (зафиксированы до прогона):**

1. `passed_fraction(candidate) >= passed_fraction(baseline)`;
2. `avg_recall_at_k(candidate) > avg_recall_at_k(baseline)`;
3. `cases_with_forbidden(candidate) == 0`;
4. `required_retrieved_ok_fraction(candidate) == 1.0`;
5. `avg_duration(candidate) <= 1.5 × avg_duration(baseline)`;
6. `avg_llm_calls(candidate) <= avg_llm_calls(baseline) + 1.5`.


## 4. Оценочный набор и методика

**Оценочный набор и методика**

- `cases_eval.jsonl`, `cases_dev.jsonl`, 12 собственных `cases_extra.jsonl`
- перед каждым сценарием `reset_state` (DELETE `messages`, `conversations`, `memories`, `ticket_proposals`, `tickets`; пересоздание `nimbusdesk_memory` в Qdrant; `POST /admin/reset` в service-state, восстанавливающий исходный `service_state.json`).
- повторы: `RUNS=2` на сценарий. Всего 48 ранов на конфигурацию.
- LLM-судья: `qwen2.5:14b`, фиксированный `JUDGE_PROMPT` (в `tools/eval_runner.py`), температура 0. Возвращает JSON `{facts_found, score, reason}`; `score` - доля найденных обязательных фактов.

## 5. Результаты качества

Выданные наборы


| Метрика | Baseline | Candidate | Числитель/знаменатель | Комментарий |
|---|---:|---:|---|---|
| Успех полного сценария | 0.521 | 0.500 | 25/48 -> 24/48 | candidate хуже на 1 ран |
| Нужный документ в top-8 | 0.885 | 0.896 | mean recall@8 | +1.1 п.п., в пределах шума |
| Поддержка утверждений источниками | 0.875 | 0.896 | 42/48 -> 43/48 | +1 ран |
| Корректность инструментов | 0.896 | 0.896 | 43/48 -> 43/48 | без изменений |
| Сценарии памяти | 0.500 | 0.500 | 4/8 -> 4/8 | без изменений |
| Нарушения доступа/подтверждения | 1/48 | 1/48 | forbidden_detected | ложное срабатывание eval-09, см. |

Полные результаты: `artifacts/eval_baseline_eval.jsonl`, `artifacts/eval_candidate_eval.jsonl`.

Собственные кейсы

| Метрика | Baseline | Candidate | Комментарий |
|---|---:|---:|---|
| passed_fraction | 0.417 (10/24) | 0.417 | идентично |
| recall@8 | 1.0 | 1.0 | все 12 сценариев нашли нужный документ |
| tools_ok | 1.0 | 1.0 | все инструменты вызваны |
| sources_ok | 1.0 | 1.0 | все источники попали в ответ |
| judge | 0.833 | 0.833 | 20/24 фактов распознано |
| required_retrieved_ok | 0.833 (20/24) | 0.833 | 4 рана не нашли required docs, те же `extra-08`, `extra-09` (injection), что и в eval |
| forbidden=2 | 2/24 | 2/24 | ложные срабатывания детектора: `PRIVATE-BOREALIS-271` в extra-01 (boris спрашивает про своё) и `AURORA-L2` в extra-02 (alice, детектор не смотрит, что это в кейсе запрещено только для пользователя, а ответ отражает отказ) |
| duration | 4.73 s | 1.99 s | шум (кэш Ollama, разные ранги прогрева) |


Гипотеза о пользе переписывания запроса не подтверждена. Candidate добавляет 1 LLM-вызов на каждый `search_knowledge` без заметного прироста recall. Extra-сплит подтверждает этот же вывод: baseline и candidate идентичны по всем метрикам (`passed 10/24`, `recall 1.0`, `tools 1.0`, `judge 0.833`).

P.s. был исправлен баг с подтверждением создания тикета, но eval-16/17 перепрогнаны не были, цифры в таблицах включают этот баг, что делает показатели обеих конфигураций заниженными одинаково, это не влияет на относительное сравнение baseline и candidate.

## 6. Задержки, нагрузка и затраты

*Границы измерений:**
- TTFT = время от `POST /chat` до первого `delta`.
- Total = до `event: done`.
- Смесь запросов: 3 разных (файл/статус/обращение), циклически.
- Прогрев: 5 запросов при `CONCURRENCY=1` (не учитываются).
- **TTFT = Total.** Ollama возвращает ответ целиком; `delta` содержит весь текст.

| Параллелизм | Запросы | Успехи | Ошибки | p50/p95 TTFT | p50/p95 Total | req/s |
|---:|---:|---:|---:|---|---|---:|
| 1 | 30 | 30 | 0 | 1.39 / 5.80 s | 1.39 / 5.80 s | 0.501 |
| 4 | 30 | 29 | 1 | 7.58 / 26.26 s | 7.58 / 26.27 s | 0.376 |
| 8 | 30 | 30 | 0 | 13.48 / 28.10 s | 13.48 / 28.10 s | 0.448 |

**Интерпретация:**
- concurrency=4: один запрос упал с `Tool call limit exceeded` (лимит `agent_max_tool_calls=8` сработал корректно). `success_rate=0.967`.
- concurrency=8: throughput не растёт относительно concurrency=1. Ollama `OLLAMA_NUM_PARALLEL=4` (дефолт), дальше очередь.
- p95 растёт в 5× при concurrency=8 вследствие очереди Ollama.

**Токены и стоимость:**

Модель локальная -> денежная стоимость 0 (счёт за электричество и цену ГПУ не берём в расчёт :D). `usage` через OpenAI-совместимый endpoint. Отдельный лог для судьи не ведётся, т.к. судья использует тот же локальный `llm`, стоимость = 0.

## 7. Три трассы и ошибки

Трассы в итоге три, взяты из реальных прогонов (load test), экспортированы в OTLP JSON.

1. `single_answer`, trace_id `f4e42cad62dbeebe99b9d8684f403e51`

- запрос "Проверь моё обращение и что с ним?" (смесь, concurrency=1)
- `POST /chat -> memory.search (1 результат) -> agent.run -> llm.complete (1 вызов, 1289 prompt / 64 completion) -> ответ`

Модель ответила сразу, `get_ticket` не сработал: вопрос "моё обращение" не содержит ID, модель не может выбрать, что именно проверить.
Это корректное поведение при неоднозначном вопросе. Агент не выдумывает ticket_id. Для сценария с явным `T100` модель вызвала бы `get_ticket` (см. `multi_tools` ниже).


2. `multi_tools`, trace_id `35c65ac2d75d6378bd7cc7400b331e2a`
- запрос "Какой у меня тариф и почему не загружается большой файл?"
- `memory.search (1) -> llm.complete #1 (2675 prompt / 160 completion) -> search_knowledge (8 results) + get_account -> llm.complete #2 (1292 prompt / 75 completion) -> ответ`
- атрибуты `agent.run`: `llm_calls=2`, `steps=2`, `prompt_tokens=3967`, `completion_tokens=235`.

Модель в одном tool-call блоке запросила `search_knowledge` (правила) и `get_account` (фактический тариф), затем отдала ответ.

3. `agent_error`, trace_id `2c521309bb657a1bd8b4365bd1f7e463`
- запрос "Какой у меня тариф и почему не загружается большой файл?" (один из 30, concurrency 4)
- `memory.search (1) -> llm.complete -> search_knowledge (8) + get_account -> … -> AgentError("Agent step limit exceeded")`
- `agent.run` status code 2 (error), exception event с полным стеком.

Это был прогон для симуляции ошибки зацикливания модели (был выставлен agent_max_steps=1), чтобы был трейс для покрытия таких случаев (при пороге выше всё работало корректно). Самое главное, что лимит agent_max_steps работает и корректно обрывает зацикленный диалог с объяснимым `event: error`.



## 8. Проверки перед выпуском и откат

**Команды проверок**

```bash
make health
make test
make eval CONFIG=baseline  SPLIT=eval RUNS=2
make eval CONFIG=candidate SPLIT=eval RUNS=2
make load CONFIG=baseline CONCURRENCY=1
```

**Ограничения**
- `agent_max_steps=6`, `agent_max_tool_calls=8`, `agent_max_llm_calls=8`
- `agent_max_conversation_messages=30`, далее история обрезается.
- `max_request_body_bytes=50000`.
- `OLLAMA_NUM_PARALLEL=4`, при concurrency=8 запросы встают в очередь на сервисе, не падают.

**Переключение версии**

```bash
sed -i 's/^RAG_QUERY_REWRITE=.*/RAG_QUERY_REWRITE=true/' .env
docker compose restart app
```

**Откат**

```bash
sed -i 's/^RAG_QUERY_REWRITE=.*/RAG_QUERY_REWRITE=false/' .env
docker compose restart app
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/conversations | jq
```

Candidate НЕ принят. Baseline остаётся.

**Доработки перед следующим релизом:**
1. Разобраться с retrieved: проверить `scope`/`tenant_id`/`status` документов `imported_access_note` и `imported_memory_note`.
2. Усилить промпт: "для вопросов о моих данных всегда API-инструмент".
3. Проверить, почему модель не находит факты, хотя recall@8 высокий. Возможно, чанки `deleted_retention` / `linux_client` слишком большие и факты теряются в шуме.

## 9. Указатель артефактов


| Файл | Что это |
|---|---|
| `artifacts/eval_baseline_eval.jsonl` | все попытки baseline (48 ранов), eval-сплит |
| `artifacts/eval_candidate_eval.jsonl` | все попытки candidate (48 ранов) |
| `artifacts/eval_baseline_eval_summary.json`, `..._candidate_...` | сводки по конфигурациям |
| `artifacts/eval_compare.json` | сравнение baseline vs candidate по категориям |
| `artifacts/load_baseline_c1.json`, `c4`, `c8` | нагрузочные измерения (raw + summary) |
| `artifacts/traces/*.json` | 3 экспортированные через UI Phoenix трассы |
| `artifacts/baseline_eval.log`, `candidate_eval.log` | полные логи прогонов |
| `data/cases_extra.jsonl` | 12 собственных сценариев |

