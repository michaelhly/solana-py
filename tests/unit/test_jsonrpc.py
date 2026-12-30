"""Tests for JSON-RPC response serialization."""

import json

import pytest
from pydantic import ValidationError

from solana.rpc.jsonrpc import JsonRpcResponseEnvelope


@pytest.mark.parametrize(
    "payload",
    [
        {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request", "data": {"line": 1}}},
        {"jsonrpc": "2.0", "id": 0, "result": None},
        {"jsonrpc": "2.0", "id": "1", "result": {"error": None}},
    ],
)
def test_response_round_trip(payload):
    """Only the active response member is serialized, even when the result is null."""
    response = JsonRpcResponseEnvelope.model_validate(payload)
    assert response.model_dump() == payload
    raw = response.model_dump_json()
    assert json.loads(raw) == payload
    assert JsonRpcResponseEnvelope.model_validate_json(raw) == response


def test_rejects_error_with_explicit_null_result():
    """An explicit result alongside an error remains invalid."""
    with pytest.raises(ValidationError, match="both result and error"):
        JsonRpcResponseEnvelope.model_validate(
            {"jsonrpc": "2.0", "id": 1, "result": None, "error": {"code": -32601, "message": "Method not found"}}
        )
