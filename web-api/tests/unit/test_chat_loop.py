"""run_chat_with_tools against a stand-in chat model — no DB, no TestClient."""

import json
import uuid

from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

import app.chat as chat


class _Model:
    def __init__(self, turns: list[AIMessage], chunks: list[AIMessageChunk]):
        self.turns = turns
        self.chunks = chunks
        self.invoke_calls = 0
        self.streamed_messages: list = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.invoke_calls += 1
        if self.turns:
            return self.turns.pop(0)
        return AIMessage(content="")

    def stream(self, messages):
        self.streamed_messages = list(messages)
        yield from self.chunks


def _tool_turn(name: str, args: dict, call_id: str = "call_1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def test_streams_text_from_content_block_chunks(monkeypatch):
    # Anthropic/Gemini stream content as a list of blocks rather than a plain string.
    model = _Model(
        turns=[],
        chunks=[
            AIMessageChunk(content=[{"type": "text", "text": "Hel", "index": 0}]),
            AIMessageChunk(content=[]),
            AIMessageChunk(content=[{"type": "text", "text": "lo", "index": 0}]),
        ],
    )
    monkeypatch.setattr(chat, "get_chat_model", lambda: model)

    mutated, tokens = chat.run_chat_with_tools("sys", "user", lambda name, args: {})
    assert mutated == []
    assert "".join(tokens) == "Hello"


def test_tool_result_goes_back_to_the_model_and_mutation_is_reported(monkeypatch):
    todo_id = uuid.uuid4()
    model = _Model(
        turns=[_tool_turn("complete_todo", {"title": "Errand"})],
        chunks=[AIMessageChunk(content="Done.")],
    )
    monkeypatch.setattr(chat, "get_chat_model", lambda: model)
    calls: list = []

    def execute(name, args):
        calls.append((name, args))
        return {"ok": True, "message": "Marked 'Errand' as completed.", "todo_id": str(todo_id)}

    mutated, tokens = chat.run_chat_with_tools("sys", "user", execute)
    assert calls == [("complete_todo", {"title": "Errand"})]
    assert mutated == [("todo", todo_id)]
    assert "".join(tokens) == "Done."

    tool_messages = [m for m in model.streamed_messages if isinstance(m, ToolMessage)]
    assert len(tool_messages) == 1
    assert tool_messages[0].tool_call_id == "call_1"
    assert json.loads(tool_messages[0].content)["todo_id"] == str(todo_id)


def test_failed_tool_result_is_not_replaced_by_a_fixed_reply(monkeypatch):
    model = _Model(
        turns=[_tool_turn("delete_todo", {"title": "Nope"})],
        chunks=[AIMessageChunk(content="I couldn't find that todo.")],
    )
    monkeypatch.setattr(chat, "get_chat_model", lambda: model)

    mutated, tokens = chat.run_chat_with_tools(
        "sys", "user", lambda name, args: {"ok": False, "message": "No todo found with title 'Nope'."}
    )
    assert mutated == []
    assert "".join(tokens) == "I couldn't find that todo."


def test_stops_after_max_iterations_and_still_replies(monkeypatch):
    settings = chat.get_settings()
    turns = [
        _tool_turn("create_todo", {"title": f"t{i}"}, f"call_{i}")
        for i in range(settings.chat_tool_max_iterations + 2)
    ]
    model = _Model(turns=turns, chunks=[AIMessageChunk(content="ok")])
    monkeypatch.setattr(chat, "get_chat_model", lambda: model)

    _, tokens = chat.run_chat_with_tools("sys", "user", lambda name, args: {"ok": True})
    assert "".join(tokens) == "ok"
    assert model.invoke_calls == settings.chat_tool_max_iterations
