# Design: Switchable chat LLM provider & simplified chat flow

## Context

- PRD: [prd/llm-provider-switch.md](../prd/llm-provider-switch.md)
- Affected parts of [architecture.md](../architecture.md): *AI / RAG pipeline*, *Tool-calling:
  managing todos through chat*, *Data model* (`conversations`), *Observability* (chat spans,
  `living_genie_tool_calls_total`), *Containerization* (`ollama-init`, env vars).

Today `app/chat.py` calls `ollama.Client.chat()` directly. The same Ollama client also does
embeddings (`app/embeddings.py`), which stay unchanged.

## Proposed design

### 1. Chat model factory (`app/llm.py`, new)

```python
@lru_cache
def get_chat_model() -> BaseChatModel:
    s = get_settings()
    kwargs = {"temperature": s.chat_temperature}
    if s.chat_provider == "ollama":
        kwargs["base_url"] = s.ollama_url
    elif s.chat_api_key is not None:
        kwargs["api_key"] = s.chat_api_key
    return init_chat_model(s.chat_model, model_provider=s.chat_provider, **kwargs)
```

- `init_chat_model` (from `langchain.chat_models`) returns a `BaseChatModel` for the given
  provider. All providers share the same interface: `bind_tools()`, `invoke()`, `stream()`, and
  `AIMessage.tool_calls`.
- Supported providers, each a pip extra dependency:

  | `CHAT_PROVIDER` | Package                  | Needs `CHAT_API_KEY` |
  | --------------- | ------------------------ | -------------------- |
  | `ollama`        | `langchain-ollama`       | no (uses `OLLAMA_URL`) |
  | `anthropic`     | `langchain-anthropic`    | yes                  |
  | `openai`        | `langchain-openai`       | yes                  |
  | `google_genai`  | `langchain-google-genai` | yes                  |

  All four packages are installed in the image, so switching needs only env changes and a
  restart. Adding a vendor = add its `langchain-*` package + one entry in `CHAT_PROVIDERS_NEEDING_API_KEY` below.
- The provider value is the LangChain provider id, passed through as-is (no own mapping).

### 2. Settings & startup validation (`app/settings.py`, `app/main.py`)

New / changed settings:

| Setting            | Default             | Note                                   |
| ------------------ | ------------------- | -------------------------------------- |
| `CHAT_PROVIDER`    | `ollama`            | one of the providers above             |
| `CHAT_MODEL`       | `gemma4:e2b-it-qat` | model id for that provider             |
| `CHAT_TEMPERATURE` | `0.3`               | replaces chat + tool temperatures      |
| `CHAT_API_KEY`     | —                   | `SecretStr`; required except for `ollama` |

Removed: `OLLAMA_CHAT_MODEL`, `OLLAMA_CHAT_TEMPERATURE`, `OLLAMA_TOOL_TEMPERATURE`,
`OLLAMA_CHAT_REPEAT_PENALTY`, `OLLAMA_CHAT_THINK`, `RETRIEVAL_CANDIDATE_POOL_SIZE`,
`RETRIEVAL_RECENCY_WEIGHT`, `RETRIEVAL_RECENCY_HALF_LIFE_DAYS`.

Kept: `CHAT_TOOL_MAX_ITERATIONS` (a loop bound, not a behaviour control — it stops an endless
tool loop).

Validation: a pydantic `model_validator` on `Settings` checks that `chat_provider` is in
`CHAT_PROVIDERS_NEEDING_API_KEY` and, if that provider needs one, that `CHAT_API_KEY` is set
(non-empty). The key is one generic setting rather than each SDK's own env var
(`ANTHROPIC_API_KEY`, ...): pydantic-settings reads `web-api/.env` into `Settings` only, not into
`os.environ`, so SDK-native env vars set there would never reach the SDK when running outside
Compose. It's a `SecretStr` (masked in reprs and dumps), passed to the model as `api_key`, and
`Settings` sets `hide_input_in_errors=True` so a validation error never echoes raw env values.
`app/main.py` (which has no lifespan hook) calls `get_chat_model()` once at import, next to its
existing `get_settings()` call, so a bad config (unknown provider, missing package, missing key)
fails at boot with a clear error, not on the first chat request. The worker loads the same
`Settings`, so it validates too (it shares `web-api/.env`).

### 3. Simplified chat flow (`app/chat.py`, `app/routers/conversations.py`)

```
user msg → persist → embed (Ollama) → Qdrant top-k (cosine) → build prompt
        → tool loop: model.bind_tools(TODO_TOOLS).invoke(messages)
             for each tool_call: execute_tool → ToolMessage(result, tool_call_id)
          until no tool_calls (max CHAT_TOOL_MAX_ITERATIONS)
        → model.stream(messages) → SSE tokens
```

- `run_chat_with_tools(system_prompt, user_prompt, execute_tool_call)` returns
  `(mutated_refs, token_iterator)`; no pending action.
- Messages use LangChain types: `SystemMessage`, `HumanMessage`, `AIMessage` (with
  `tool_calls`), `ToolMessage`.
- Streaming reads `chunk.text` from each `AIMessageChunk`, which handles both string content
  (Ollama/OpenAI) and content-block lists (Anthropic/Gemini).
- If the loop hits the max iterations, it logs a warning and streams a final reply without tools
  (current behaviour, kept).
- Removed: `pending_action_reply`, `pending_action_is_confirmed`, `_CONFIRMATION_SCHEMA`,
  `_deterministic_failure_reply` / `hard_failures`, `_build_date_reference`,
  `_WEEKDAY_NAMES`. Tool errors go back to the model as the tool result, and the model writes the
  reply.
- Router `send_message`: remove the pending-action branch; always do the RAG + tool loop path.

### 4. Todo tools (`app/todo_tools.py`)

- Remove `user_confirmed` from the schemas, function signatures and `execute_tool`, and remove
  the `needs_confirmation` result. Tool descriptions lose the "requires confirmation" wording.
- `TODO_TOOLS` stays in OpenAI function format; `bind_tools()` accepts this format for every
  provider.
- Title matching / ambiguity errors (`_find_todo_by_title`, `_ambiguous_error`) stay — they're
  how a tool finds its target, not a confirmation control.

### 5. System prompt

```
You are the Living Genie personal assistant. You help the user with their own diary entries
and todos, and with how to use the Living Genie app.
Today's date is {YYYY-MM-DD} ({Weekday}).
Answer using the retrieved excerpts below. If they don't contain the answer, say so.
Only help with the user's diary, todos, and the Living Genie app; politely decline other topics.
Always reply in the language the user wrote in.
```

`build_user_prompt()` is unchanged (excerpts with `[date]` prefix, recent turns, message).

### 6. Retrieval (`app/vector_store.py`)

`search()` returns Qdrant's top-k (`limit=top_k`) as ranked by cosine. Remove `_recency_bonus`,
`_hybrid_score` and the candidate-pool re-ranking.

### 7. Data model

Alembic migration: drop `conversations.pending_action` (downgrade re-adds it as nullable
`jsonb`). Remove the column from `models.Conversation`.

### 8. Hiding the provider from users

- No API schema or SSE event carries provider/model info (none does today; nothing new added).
- Error SSE events keep the generic "Something went wrong generating a reply." message.
- Provider/model may appear in backend logs and traces (operator-only), not in responses.

### 9. Observability

- Span `chat.ollama_call` → `chat.llm_call`, attributes `chat.iteration`, `chat.provider`.
- Span `chat.tool_call`: drop `tool.user_confirmed` and `tool.gated`.
- Metric `living_genie_tool_calls_total`: drop the `user_confirmed` label (labels: `tool_name`).
  Update the Grafana `overview.json` panel query and legend.
- Closed-source SDKs (`anthropic`, `openai`, `google-genai`) use `httpx`, so the existing
  `HTTPXClientInstrumentor` traces their calls with no extra work.

### 10. Containerization

- `ollama-init` always pulls `OLLAMA_EMBEDDING_MODEL`; it pulls `CHAT_MODEL` only when
  `CHAT_PROVIDER=ollama`.
- `web-api` still depends on `ollama` (embeddings).
- `.env.example`: add `CHAT_PROVIDER`, `CHAT_MODEL`, `CHAT_TEMPERATURE`, and an empty
  `CHAT_API_KEY`.

### 11. Tests

- `conftest.py`: replace the fake `ollama.Client.chat` with a `FakeChatModel` patched in via
  `get_chat_model`. It supports `bind_tools()` (returns self), `invoke()` (returns scripted
  `AIMessage`s with `tool_calls`), and `stream()` (yields `AIMessageChunk`s). The fake Ollama
  `embed()` stays.
- Delete `test_chat_pending_action.py` and `test_vector_store_ranking.py`.
- Update `test_chat_todo_tools.py` (tools run without confirmation), `test_chat_prompt.py`,
  `test_chat_tracing.py`, `test_metrics.py`.
- New unit tests: settings validation (unknown provider, missing key), `get_chat_model()`
  passes `base_url` for Ollama only.
- `scripts/eval_todo_tool_reliability.py`: drop the confirmation steps so it still runs.

## Alternatives considered

1. **Own thin adapter per provider** (an `LLMClient` protocol with Ollama/Anthropic/OpenAI
   implementations). Fewer dependencies and full control, but each new vendor means new code for
   tool-call formats and streaming. Rejected: the PRD asks for painless vendor switching.
2. **OpenAI-compatible API only** (Ollama, and many vendors, expose `/v1/chat/completions`; use
   the `openai` SDK with a different `base_url`). Simple, but Anthropic/Gemini compatibility
   layers are partial (tool calling, streaming details). Rejected.
3. **LiteLLM.** Also unifies vendors, but adds a larger dependency with its own proxy/config
   model. LangChain's chat-model layer is enough for what we need. Rejected.

## Decisions

- **D1 LangChain `init_chat_model`** as the only provider abstraction — one code path for all
  vendors; switching is config-only.
- **D2 One `CHAT_API_KEY` as a `SecretStr` in `Settings`** — works with `web-api/.env` outside
  Compose, is masked in logs/dumps and hidden from validation errors, and keeps switching vendors
  to the same three or four variables. (Revised during implementation; the first draft used each
  SDK's own env var, which `.env` can't reach outside Compose.)
- **D3 Validate at startup** — "only one provider, fails fast" instead of failing on the first
  user message.
- **D4 Embeddings stay on Ollama** — PRD non-goal; avoids re-indexing and vector-size changes.
- **D5 Drop the column, don't just stop using it** — the PRD wants the mechanism gone.

## Consequences

- New dependencies: `langchain`, `langchain-core`, `langchain-ollama`, `langchain-anthropic`,
  `langchain-openai`, `langchain-google-genai`. The image gets bigger.
- The `ollama` package stays (embeddings).
- Without the confirmation step, a model can update/complete/delete a todo from one message,
  including by mistake. This is accepted for now (PRD non-goal); guard rails can come back as a
  separate requirement.
- Small local models may now claim actions they didn't do, or rank old excerpts above recent
  ones. Accepted for now.
- Existing `pending_action` values are dropped by the migration (they're short-lived state; no
  data loss that matters).
- Cost and privacy: with a closed-source provider, retrieved diary excerpts and todos are sent to
  that vendor. Operators choose this by config; it isn't shown to users (PRD goal).
- Follow-up: `docs/ollama-model-evaluation.md` should mention `CHAT_MODEL`/`CHAT_PROVIDER`
  instead of `OLLAMA_CHAT_MODEL`.
