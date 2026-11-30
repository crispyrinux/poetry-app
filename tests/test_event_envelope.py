import pytest

pytest.importorskip("pika")
from common.poetry_common.events import create_event


def test_event_envelope_has_required_fields():
    event = create_event("poem.created", {"poem_id": "poem-1"}, correlation_id="req-1")

    assert event["event_type"] == "poem.created"
    assert event["correlation_id"] == "req-1"
    assert event["data"]["poem_id"] == "poem-1"
    assert event["event_id"]
    assert event["occurred_at"]
    assert isinstance(event["trace_context"], dict)
