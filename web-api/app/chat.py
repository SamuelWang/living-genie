import json
import uuid
from datetime import date
from typing import Callable, Iterator

from opentelemetry import trace

from app.embeddings import get_ollama_client
from app.models import Message
from app.observability import get_logger
from app.settings import get_settings
from app.todo_tools import TODO_TOOLS

logger = get_logger(__name__)
tracer = trace.get_tracer(__name__)

_NO_CONTEXT_MARKER = "No relevant diary excerpts were found for this message."
_NO_HISTORY_MARKER = "(no earlier messages in this conversation)"


def build_system_prompt() -> str:
    today = date.today()
    return (
        "You are the Living Genie personal assistant. You help the user with their own diary "
        "entries and todos, and with how to use the Living Genie app.\n"
        f"Today's date is {today.isoformat()} ({today.strftime('%A')}).\n"
        "Answer using the retrieved excerpts below. If they don't contain the answer, say so.\n"
        "Only help with the user's diary, todos, and the Living Genie app; politely decline "
        "other topics.\n"
        "Always reply in the language the user wrote in."
    )


def build_user_prompt(
    question: str, retrieved_chunks: list[dict], recent_turns: list[Message]
) -> str:
    if retrieved_chunks:
        excerpts = "\n\n".join(
            f"[{chunk['date']}] {chunk['chunk_text']}" for chunk in retrieved_chunks
        )
    else:
        excerpts = _NO_CONTEXT_MARKER

    if recent_turns:
        history = "\n".join(f"{turn.role}: {turn.content}" for turn in recent_turns)
    else:
        history = _NO_HISTORY_MARKER

    return (
        f"Retrieved excerpts:\n{excerpts}\n\n"
        f"Recent conversation:\n{history}\n\n"
        f"User's message:\n{question}"
    )


def run_chat_with_tools(
    system_prompt: str,
    user_prompt: str,
    execute_tool_call: Callable[[str, dict], dict],
) -> tuple[list[tuple[str, uuid.UUID]], Iterator[str]]:
    """Runs the tool-calling loop eagerly (blocking), then returns the todos mutated
    during that loop plus a lazy iterator for the final streamed reply.

    Split into an eager phase + a lazy iterator rather than a single generator: the
    caller needs the mutated-references list before streaming starts (to emit the SSE
    references event ahead of tokens), so that part of the work must run synchronously
    — a generator's body wouldn't execute until the caller's first next().
    """
    settings = get_settings()
    client = get_ollama_client()
    # Deciding whether to call a tool is a structured yes/no choice, not creative
    # writing — a low, near-deterministic temperature makes that decision far more
    # reliable. The persona-driven final reply keeps the higher, more expressive
    # temperature separately (reply_options below).
    tool_options = {
        "temperature": settings.ollama_tool_temperature,
        "repeat_penalty": settings.ollama_chat_repeat_penalty,
    }
    reply_options = {
        "temperature": settings.ollama_chat_temperature,
        "repeat_penalty": settings.ollama_chat_repeat_penalty,
    }
    messages: list[dict] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    mutated: list[tuple[str, uuid.UUID]] = []

    for iteration in range(1, settings.chat_tool_max_iterations + 1):
        with tracer.start_as_current_span("chat.ollama_call") as span:
            span.set_attribute("chat.iteration", iteration)
            response = client.chat(
                model=settings.ollama_chat_model,
                messages=messages,
                tools=TODO_TOOLS,
                stream=False,
                think=settings.ollama_chat_think,
                options=tool_options,
            )
        message = response.message
        if not message.tool_calls:
            break

        messages.append(
            {
                "role": "assistant",
                "content": message.content or "",
                "tool_calls": [
                    {
                        "function": {
                            "name": tool_call.function.name,
                            "arguments": dict(tool_call.function.arguments),
                        }
                    }
                    for tool_call in message.tool_calls
                ],
            }
        )
        for tool_call in message.tool_calls:
            name = tool_call.function.name
            arguments = dict(tool_call.function.arguments)
            result = execute_tool_call(name, arguments)
            todo_id = result.get("todo_id")
            if todo_id:
                ref = ("todo", uuid.UUID(todo_id))
                if ref not in mutated:
                    mutated.append(ref)
            messages.append(
                {"role": "tool", "tool_name": name, "content": json.dumps(result)}
            )
    else:
        logger.warning(
            "chat_tool_max_iterations reached with tool calls still pending; "
            "forcing a plain-text reply"
        )

    def _stream_final_reply() -> Iterator[str]:
        stream = client.chat(
            model=settings.ollama_chat_model,
            messages=messages,
            stream=True,
            think=settings.ollama_chat_think,
            options=reply_options,
        )
        for chunk in stream:
            if chunk.message.content:
                yield chunk.message.content

    return mutated, _stream_final_reply()
