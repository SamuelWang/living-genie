# PRD: Switchable chat LLM provider & simplified chat flow

## Background / problem

Genie's chat runs only on a local Ollama model, called directly through the `ollama` SDK. We want
to run the same chat on a closed-source API model (e.g. Claude, GPT, Gemini) or on a local model,
and move between them, or between closed-source vendors, by changing config only.

The chat flow also has several control layers that were added to work around small local models:

- a `conversations.pending_action` column plus a confirmation step (`user_confirmed`, an extra LLM
  call that checks for "yes", and a direct execution path) before update/complete/delete todo;
- a hard-coded failure reply that skips the LLM when a tool fails;
- time ordering: recency-weighted re-ranking of retrieved chunks, a "prefer the latest date"
  prompt rule, and a this-week/next-week date table in the prompt.

We want to remove these and go back to the simplest Q&A chat, and only add control back later if
it's needed.

## Target version

v0.6.0

## Goals

- Run chat generation on one configurable provider: local (Ollama) or a closed-source API.
- Switch providers (including between closed-source vendors) by config, with no code change.
- Only one provider is active at a time. Users can't see or choose it.
- Remove the pending-action/confirmation mechanism and the time-ordering logic.

## Non-goals

- Switching the embedding model. Embeddings stay on local Ollama; no re-indexing.
- Using more than one provider at once, fallback between providers, or per-user choice.
- Any UI change. No provider/model name appears in the UI or API responses.
- Re-adding guard rails for tool calling (may come later as a separate requirement).

## Functional requirements

1. **FR-1 Provider config.** Settings choose the chat provider and model (e.g. `CHAT_PROVIDER`,
   `CHAT_MODEL`). Supported: `ollama`, and at least the closed-source providers `anthropic`,
   `openai`, `google`. Adding another vendor should only need a new dependency and config.
2. **FR-2 Credentials.** API keys come from environment variables only and are never logged or
   returned by the API.
3. **FR-3 Single active provider.** The backend starts with exactly one chat provider. A wrong or
   incomplete config (unknown provider, missing key) fails at startup with a clear error.
4. **FR-4 Same behaviour on every provider.** RAG Q&A, SSE streaming, references, and todo tool
   calls work the same no matter which provider is active.
5. **FR-5 Tools without confirmation.** The four todo tools stay. When the model calls a tool, it
   runs right away. Remove `user_confirmed`, `pending_action` (column dropped by migration), the
   confirmation-check LLM call, the direct-execution path, and the hard-coded failure reply.
6. **FR-6 No time ordering.** Retrieval returns top-k by plain cosine similarity. Remove the
   recency settings (`RETRIEVAL_RECENCY_WEIGHT`, `RETRIEVAL_RECENCY_HALF_LIFE_DAYS`,
   `RETRIEVAL_CANDIDATE_POOL_SIZE`), the "prefer latest date" prompt rule, and the weekday date
   table.
7. **FR-7 Simple prompt.** The system prompt only sets the role, the scope (diary, todos, app), and
   "reply in the user's language". Rules that exist only to control tool calling are removed.
8. **FR-8 Observability.** Existing chat spans/metrics keep working. Spans and logs don't show the
   provider name to users (backend-only telemetry may include it).

## Acceptance criteria

- [ ] With `CHAT_PROVIDER=ollama`, chat Q&A and todo tools work as before (minus confirmation).
- [ ] With a closed-source provider and a valid key, the same chat works, with no code change.
- [ ] Changing provider only needs env changes and a restart.
- [ ] A bad provider config stops startup with a clear error message.
- [ ] Asking Genie to update/complete/delete a todo runs it in the same turn, without asking to
      confirm.
- [ ] `conversations.pending_action` is gone (Alembic migration, with downgrade).
- [ ] Retrieval ranking is pure cosine; recency code, settings, and tests are removed.
- [ ] The frontend and API responses show no provider/model info.
- [ ] `docs/architecture.md`, `.env.example`, and READMEs are updated.
- [ ] Unit and integration tests pass.

## Open questions

1. Implementation: use LangChain (`init_chat_model` + provider packages) as the abstraction, or a
   small in-house adapter per provider? (Proposed: LangChain, details in the design doc.)
2. Keep a single "Today's date is …" line in the prompt so the model can fill `due_date` for
   "tomorrow"? (Proposed: keep this one line; remove only the weekday table.)
3. The Ollama-only settings `OLLAMA_CHAT_THINK` and `OLLAMA_CHAT_REPEAT_PENALTY`: drop them, or
   keep them as Ollama-only options? (Proposed: drop, use provider defaults.)
4. Keep separate tool/reply temperatures, or use one `CHAT_TEMPERATURE`? (Proposed: one.)
