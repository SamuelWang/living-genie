from opentelemetry.sdk.trace import ReadableSpan

from tests.conftest import AuthedUser, parse_sse_events


def _send_message(authed_user: AuthedUser, content: str) -> None:
    conversation_id = authed_user.client.post("/conversations").json()["id"]
    resp = authed_user.client.post(
        f"/conversations/{conversation_id}/messages", json={"content": content}
    )
    assert resp.status_code == 200, resp.text
    assert "error" not in [event for event, _ in parse_sse_events(resp.text)]


def _chat_spans(span_exporter) -> dict[str, list[ReadableSpan]]:
    spans: dict[str, list[ReadableSpan]] = {}
    for span in span_exporter.get_finished_spans():
        if span.name.startswith("chat."):
            spans.setdefault(span.name, []).append(span)
    return spans


def test_chat_request_emits_pipeline_spans_with_tool_call(
    authed_user_real_commits: AuthedUser, fake_vector_store, fake_chat_model, span_exporter
):
    authed_user_real_commits.client.post("/todos", json={"title": "Errand"})
    fake_chat_model.tool_call_turns = [
        [{"name": "complete_todo", "arguments": {"title": "Errand"}}]
    ]

    _send_message(authed_user_real_commits, "Mark my errand done.")

    spans = _chat_spans(span_exporter)
    for name in ("chat.embed_query", "chat.qdrant_search", "chat.build_prompt"):
        assert len(spans[name]) == 1, name

    # one iteration that returns the tool call, then one that returns none and ends the loop
    iterations = sorted(span.attributes["chat.iteration"] for span in spans["chat.llm_call"])
    assert iterations == [1, 2]

    (tool_span,) = spans["chat.tool_call"]
    assert tool_span.attributes["tool.name"] == "complete_todo"
    assert "tool.user_confirmed" not in tool_span.attributes
    assert "tool.gated" not in tool_span.attributes

    trace_ids = {span.context.trace_id for group in spans.values() for span in group}
    assert len(trace_ids) == 1



def test_tool_call_metric_is_labelled_by_tool_name_only():
    from app.todo_tools import TOOL_CALL_COUNTER

    assert TOOL_CALL_COUNTER._labelnames == ("tool_name",)
