"""The real Claude client against a mocked HTTP transport: request shape and response handling."""
import json

import httpx2 as httpx
import pytest

from app.ai.client import AIUnavailable, ClaudeClient
from app.ai.prompts import DraftSet
from app.services.errors import ServiceError

DRAFT = {"questions": [{"q_type": "mcq", "body": "What is a semaphore?", "options": ["A", "B", "C", "D"],
                        "answer": "B", "solution": "Because.", "difficulty": "easy", "marks": 1,
                        "chapter": "Synchronization", "topics": ["Semaphores"]}]}


def message(text: str, stop: str = "end_turn") -> dict:
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}], "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 120, "output_tokens": 80}}


def client(handler) -> tuple[ClaudeClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return ClaudeClient("sk-test", "claude-opus-5-5", http_client=httpx.Client(transport=httpx.MockTransport(wrapped))), seen


def test_request_shape_and_parsed_output():
    c, seen = client(lambda r: httpx.Response(200, json=message(json.dumps(DRAFT))))
    out, usage = c.structured(system="SYSTEM", content="make questions", output=DraftSet, effort="low")
    assert isinstance(out, DraftSet) and out.questions[0].answer == "B"
    assert (usage.input_tokens, usage.output_tokens) == (120, 80)
    req = seen[0]
    body = json.loads(req.content)
    assert body["model"] == "claude-opus-5-5"
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "questions" in body["output_config"]["format"]["schema"]["properties"]
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in req.headers["anthropic-beta"]
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "temperature" not in body and "thinking" not in body


def test_refusal_and_truncation_are_explained():
    c, _ = client(lambda r: httpx.Response(200, json=message("", stop="refusal")))
    with pytest.raises(ServiceError, match="declined"):
        c.structured(system="S", content="x", output=DraftSet)
    c, _ = client(lambda r: httpx.Response(200, json=message('{"questions": [', stop="max_tokens")))
    with pytest.raises(ServiceError, match="cut off"):
        c.structured(system="S", content="x", output=DraftSet)


def test_bad_key_and_outage():
    err = {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}
    c, _ = client(lambda r: httpx.Response(401, json=err))
    with pytest.raises(AIUnavailable, match="rejected"):
        c.structured(system="S", content="x", output=DraftSet)
    over = {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}
    c, seen = client(lambda r: httpx.Response(529, json=over))
    with pytest.raises(ServiceError) as exc:
        c.structured(system="S", content="x", output=DraftSet)
    assert exc.value.status_code == 503 and len(seen) == 3  # two SDK retries first


# --- Streaming (chatbot) ----------------------------------------------------------------------------------------------

def sse_body(chunks: list[str], stop: str = "end_turn") -> bytes:
    def ev(name, data):
        return f"event: {name}\ndata: {json.dumps(data)}\n\n"
    out = [ev("message_start", {"type": "message_start", "message": {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 200, "output_tokens": 1}}}),
        ev("content_block_start", {"type": "content_block_start", "index": 0,
                                   "content_block": {"type": "text", "text": ""}})]
    out += [ev("content_block_delta", {"type": "content_block_delta", "index": 0,
                                       "delta": {"type": "text_delta", "text": c}}) for c in chunks]
    out += [ev("content_block_stop", {"type": "content_block_stop", "index": 0}),
            ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                                 "usage": {"output_tokens": 9}}),
            ev("message_stop", {"type": "message_stop"})]
    return "".join(out).encode()


def streaming(chunks, stop="end_turn"):
    return lambda r: httpx.Response(200, content=sse_body(chunks, stop), headers={"content-type": "text/event-stream"})


def test_stream_text_yields_pieces_then_usage():
    from app.ai.client import StreamEnd
    c, seen = client(streaming(["Your next ", "class is CSE-301."]))
    items = list(c.stream_text(system="SYS", messages=[{"role": "user", "content": "next class?"}]))
    assert items[:2] == ["Your next ", "class is CSE-301."]
    end = items[-1]
    assert isinstance(end, StreamEnd) and end.stop_reason == "end_turn"
    assert (end.usage.input_tokens, end.usage.output_tokens) == (200, 9)
    body = json.loads(seen[0].content)
    assert body["stream"] is True and body["output_config"] == {"effort": "low"}
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in seen[0].headers["anthropic-beta"]
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert body["messages"] == [{"role": "user", "content": "next class?"}]


def test_stream_refusal_and_errors():
    from app.ai.client import AIRefused
    c, _ = client(streaming(["Partial"], stop="refusal"))
    with pytest.raises(AIRefused):
        list(c.stream_text(system="S", messages=[{"role": "user", "content": "x"}]))
    err = {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}
    c, _ = client(lambda r: httpx.Response(401, json=err))
    with pytest.raises(AIUnavailable):
        list(c.stream_text(system="S", messages=[{"role": "user", "content": "x"}]))
