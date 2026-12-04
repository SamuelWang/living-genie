# Execution plan: Switchable chat LLM provider & simplified chat flow

- PRD: [prd/llm-provider-switch.md](../prd/llm-provider-switch.md)
- Design: [design/llm-provider-switch.md](../design/llm-provider-switch.md)
- Branch: `feature/llm-provider-switch` (from `develop`)

Sections are in implementation order. Each ends with the backend test suite passing
(`uv run pytest` in `web-api/`) before moving on.

## 1. Remove time ordering (FR-6)

- [x] `app/vector_store.py`: `search()` queries Qdrant with `limit=top_k` and returns the points
      as ranked; delete `_recency_bonus`, `_hybrid_score`.
- [x] `app/settings.py`: remove `retrieval_candidate_pool_size`, `retrieval_recency_weight`,
      `retrieval_recency_half_life_days`.
- [x] `app/chat.py`: remove `_build_date_reference`, `_WEEKDAY_NAMES`, and the "prefer the
      latest date" rule.
- [x] Delete `tests/unit/test_vector_store_ranking.py`; update the `fake_vector_store.search`
      in `tests/conftest.py` if it depends on the removed settings.

## 2. Remove the confirmation mechanism (FR-5)

- [x] `app/todo_tools.py`: remove `user_confirmed` from the tool schemas, `update_todo` /
      `complete_todo` / `delete_todo` signatures, and `execute_tool`; remove the
      `needs_confirmation` result; update tool descriptions.
- [x] `app/chat.py`: remove `pending_action_reply`, `pending_action_is_confirmed`,
      `_CONFIRMATION_SCHEMA`, `hard_failures` / `_deterministic_failure_reply`;
      `run_chat_with_tools` returns `(mutated_refs, token_iterator)`.
- [x] `app/routers/conversations.py`: remove the pending-action branch and its imports.
- [x] `app/models.py`: remove `Conversation.pending_action`.
- [x] Alembic migration `drop_pending_action_from_conversations` (downgrade re-adds nullable
      `jsonb`); run `upgrade` / `downgrade` / `upgrade` on the test DB.
- [x] Delete `tests/unit/test_chat_pending_action.py`; update
      `tests/integration/test_chat_todo_tools.py` so update/complete/delete run in one turn.

## 3. Simplify the system prompt (FR-7)

- [x] `build_system_prompt()` → the short prompt from the design (role, today's date line,
      answer from excerpts, scope, reply language).
- [x] Update `tests/unit/test_chat_prompt.py`.

## 4. Provider abstraction with LangChain (FR-1 – FR-4)

- [x] `pyproject.toml`: add `langchain`, `langchain-core`, `langchain-ollama`,
      `langchain-anthropic`, `langchain-openai`, `langchain-google-genai`; `uv lock`.
- [x] `app/settings.py`: add `chat_provider` (default `ollama`), `chat_model`
      (default `gemma4:e2b-it-qat`), `chat_temperature` (default `0.3`); remove
      `ollama_chat_model`, `ollama_chat_temperature`, `ollama_tool_temperature`,
      `ollama_chat_repeat_penalty`, `ollama_chat_think`; add a `model_validator` that checks the
      provider is supported and `CHAT_API_KEY` is set when needed
      (`CHAT_PROVIDERS_NEEDING_API_KEY`); add `chat_api_key: SecretStr`.
- [x] New `app/llm.py`: `get_chat_model()` (`lru_cache`, `init_chat_model`, `base_url` only for
      Ollama).
- [x] `app/chat.py`: rewrite `run_chat_with_tools` on LangChain messages —
      `bind_tools(TODO_TOOLS).invoke()` loop, `ToolMessage(tool_call_id=...)`, final
      `model.stream()` reading `chunk.text`.
- [x] `app/main.py`: call `get_chat_model()` at startup (import time; there's no lifespan hook) so
      bad config fails at boot.
- [x] `tests/conftest.py`: add `FakeChatModel` (`bind_tools` / `invoke` / `stream`) and patch
      `get_chat_model`; keep the fake Ollama `embed()`; make sure tests don't need real keys.
- [x] Update `test_chat_sse_stream.py`, `test_chat_retrieval_scoping.py`,
      `test_chat_todo_tools.py` to the new fake.
- [x] New `tests/unit/test_llm_settings.py`: unknown provider fails; missing key fails;
      `ollama` needs no key; `get_chat_model()` passes `base_url` only for Ollama.

## 5. Observability (FR-8)

- [x] Span `chat.ollama_call` → `chat.llm_call` with `chat.iteration`, `chat.provider`.
- [x] Span `chat.tool_call`: drop `tool.user_confirmed`, `tool.gated`.
- [x] `living_genie_tool_calls_total`: labels `tool_name` only.
- [x] `grafana/dashboards/overview.json`: update the tool-calls panel query and legend.
- [x] Update `test_chat_tracing.py`, `test_metrics.py`.

## 6. Config, containers, scripts

- [x] `web-api/.env.example`: `CHAT_PROVIDER`, `CHAT_MODEL`, `CHAT_TEMPERATURE`, `CHAT_API_KEY`;
      remove the old settings. (The root `.env.example` lists none of them.)
- [x] `docker-compose.yaml`: `ollama-init` always pulls `OLLAMA_EMBEDDING_MODEL`, and pulls
      `CHAT_MODEL` only when `CHAT_PROVIDER=ollama`.
- [x] `scripts/eval_todo_tool_reliability.py`: remove the confirmation steps (it had none; only its
      wording about the Ollama model was updated).

## 7. Docs

- [x] `docs/architecture.md`: AI / RAG pipeline (provider switch, cosine ranking), Tool-calling
      section (no confirmation), Data model (`conversations`), Observability (span/metric),
      Containerization (`ollama-init`, env vars), overview diagram label.
- [x] `docs/ollama-model-evaluation.md`: `OLLAMA_CHAT_MODEL` → `CHAT_MODEL` (+ `CHAT_PROVIDER=ollama`).
- [x] `web-api/README.md` / root `README.md`: provider setup and API key notes.
- [x] `docs/roadmap.md`: add v0.6.0 with this PRD.
- [ ] Tick all checklists here; open the PR to `develop`. (PR only when the user asks.)

## Test plan

- **Unit:** settings validation and `get_chat_model()` (§4), system prompt (§3), todo tools
  without `user_confirmed` (§2), title matching (unchanged).
- **Integration (fake chat model, `living_genie_test` DB):** SSE stream order
  (`references` → `token`* → `done`), retrieval scoping per user with cosine order, each todo
  tool runs in one turn and its todo appears in references, tool error goes back to the model
  (no hard-coded reply), max-iteration fallback, migration up/down, chat spans and tool metric
  labels.
- **No real provider calls in CI.** Real-provider checks are manual (below).
- **Frontend:** no code change expected; run `pnpm test` / `pnpm build` in `web/` to confirm.

## Verification walkthrough

On the scratch stack only (`living_genie_scratch`, ports 8090 / 5183 — see root `CLAUDE.md`):

1. `CHAT_PROVIDER=ollama`: ask about a diary entry → answer with references; "新增明天看牙醫"
   → todo created with tomorrow's date; "把看牙醫標為完成" → done in the same turn, no
   confirmation question.
2. `CHAT_PROVIDER=anthropic` (or `openai` / `google_genai`) with its key: repeat step 1 with no
   code change, only env + restart. (Needs the user's API key; skipped if none is available.)
3. `CHAT_PROVIDER=foo`, or a closed-source provider without its key → backend fails at startup
   with a clear message.
4. In the browser and the SSE/API responses, check there's no provider or model name.
5. `psql`: `\d conversations` shows no `pending_action` column.

### Walkthrough results (implementation session)

Run in a cloud container whose network can't reach Ollama's or Qdrant's download hosts, so no
live model was available:

- Step 1–2 (live chat on Ollama / a closed-source provider): **not run** — no Ollama or Qdrant,
  and no API key. Covered by integration tests with a fake chat model; still to be checked
  manually on a machine with the full stack.
- Step 3: **passed** — `CHAT_PROVIDER=foo` and `CHAT_PROVIDER=anthropic` without a key both stop
  `app.main` at import with a clear message (no raw env values echoed);
  `CHAT_PROVIDER=openai` + a dummy key starts. The scratch backend boots with
  `CHAT_PROVIDER=ollama` and `/health` returns ok.
- Step 4: **passed (automated)** — `test_responses_do_not_reveal_the_chat_provider_or_model`.
- Step 5: **passed** — after `init_scratch_db.py`, `\d conversations` has no `pending_action`.
