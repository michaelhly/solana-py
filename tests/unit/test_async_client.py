"""Test async client."""

import json
from inspect import signature
from unittest.mock import patch

from httpx2 import ReadError, ReadTimeout
import httpx2
import pytest
from pydantic import BaseModel, Field, ValidationError
from solders.account_decoder import UiAccountEncoding, UiDataSliceConfig
from solders.commitment_config import CommitmentLevel
from solders.hash import Hash
from solders.message import MessageV0
from solders.pubkey import Pubkey
from solders.rpc.config import (
    RpcAccountInfoConfig,
    RpcBlockConfig,
    RpcProgramAccountsConfig,
    RpcSignaturesForAddressConfig,
    RpcTokenAccountsFilterProgramId,
)
from solders.rpc.errors import (
    MinContextSlotNotReachedMessage,
    NodeUnhealthyMessage,
    SendTransactionPreflightFailureMessage,
)
from solders.rpc.filter import Memcmp
from solders.rpc.requests import (
    GetAccountInfo,
    GetBlock,
    GetMultipleAccounts,
    GetProgramAccounts,
    GetSignaturesForAddress,
    GetTokenAccountsByOwner,
)
from solders.signature import Signature
from solders.system_program import TransferParams, transfer
from solders.transaction import VersionedTransaction
from solders.transaction_status import TransactionDetails, UiTransactionEncoding

from solana.constants import SYSTEM_PROGRAM_ID
from solana._pydantic import PydanticModel
from solana.exceptions import SolanaRpcException
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed, Finalized, Processed
from solana.rpc.core import RPCException
from solana.rpc.async_http_provider import AsyncHTTPProvider
from solana.rpc.jsonrpc import JsonRpcErrorObject, JsonRpcRequest, SolanaJsonRpcError
from solana.rpc.models import DataSliceOpts, MemcmpOpts, TokenAccountOpts


class _TestRpcRequest(JsonRpcRequest):
    """Test JSON-RPC request."""

    method: str = "testMethod"


class _TypedRpcParams(PydanticModel):
    """Test typed JSON-RPC params."""

    value: int


class _AliasedRpcParams(PydanticModel):
    """Test typed JSON-RPC params with a serialization alias."""

    model_alias: int = Field(serialization_alias="modelAlias")


class _AliasedRpcRequest(JsonRpcRequest):
    """Test JSON-RPC request with aliased typed params."""

    method: str = "aliasedMethod"
    params: list[_AliasedRpcParams] | None = None


class _TypedRpcRequest(JsonRpcRequest):
    """Test JSON-RPC request with typed params."""

    method: str = "typedMethod"
    params: list[_TypedRpcParams] | None = None


class _LooseRpcRequest(BaseModel):
    """Test request that does not inherit the JSON-RPC request base."""

    method: str = "testMethod"

    def to_json(self) -> str:
        """Serialize the request to JSON."""
        return self.model_dump_json(exclude_none=True)


class _TestRpcResult(PydanticModel):
    """Test JSON-RPC result."""

    value: int


class _CustomRpcError(SolanaJsonRpcError):
    """Test custom JSON-RPC error."""

    def __init__(self, code: int, message: str, request_id: str | int, method: str | None) -> None:
        """Initialize test custom JSON-RPC error."""
        super().__init__(code, message, request_id=request_id, method=method)


def _mock_response(text: str) -> httpx2.Response:
    return httpx2.Response(200, text=text, request=httpx2.Request("POST", "http://localhost:8899"))


def test_jsonrpc_request_to_json_forwards_model_dump_json_kwargs():
    model_dump_json_parameters = list(signature(BaseModel.model_dump_json).parameters)
    to_json_parameters = list(signature(JsonRpcRequest.to_json).parameters)
    assert to_json_parameters == model_dump_json_parameters

    dumped = _TestRpcRequest().to_json(exclude_none=False, indent=2)
    assert "\n" in dumped
    assert json.loads(dumped) == {
        "jsonrpc": "2.0",
        "id": "1",
        "method": "testMethod",
        "params": None,
    }


def test_jsonrpc_request_params_are_untyped_by_default():
    request = JsonRpcRequest.model_validate({"method": "testMethod", "params": {"value": 2}})

    assert request.params == {"value": 2}
    assert json.loads(request.to_json()) == {
        "jsonrpc": "2.0",
        "id": "1",
        "method": "testMethod",
        "params": {"value": 2},
    }


def test_jsonrpc_request_to_json_uses_aliases_by_default():
    request = JsonRpcRequest(
        method="testMethod",
        params=[_AliasedRpcParams(model_alias=2)],
    )

    assert json.loads(request.to_json()) == {
        "jsonrpc": "2.0",
        "id": "1",
        "method": "testMethod",
        "params": [{"modelAlias": 2}],
    }
    assert json.loads(request.to_json(by_alias=False))["params"] == [{"model_alias": 2}]


def test_jsonrpc_request_subclasses_can_override_params():
    request = _TypedRpcRequest.model_validate({"params": [{"value": 2}]})

    assert request.params == [_TypedRpcParams(value=2)]
    assert json.loads(request.to_json()) == {
        "jsonrpc": "2.0",
        "id": "1",
        "method": "typedMethod",
        "params": [{"value": 2}],
    }


def test_jsonrpc_request_typed_params_must_be_list():
    with pytest.raises(ValidationError):
        _TypedRpcRequest.model_validate({"params": {"value": 2}})


def test_solana_jsonrpc_error_to_json():
    error = SolanaJsonRpcError.from_error_object(
        JsonRpcErrorObject(code=-32602, message="Invalid params"),
        request_id="1",
        method="testMethod",
    )

    assert json.loads(error.to_json()) == {
        "code": -32602,
        "message": "Invalid params",
        "data": None,
        "request_id": "1",
        "method": "testMethod",
        "name": "INVALID_PARAMS",
    }
    assert json.loads(error.to_json(exclude_none=True)) == {
        "code": -32602,
        "message": "Invalid params",
        "request_id": "1",
        "method": "testMethod",
        "name": "INVALID_PARAMS",
    }


def test_async_http_provider_uses_httpx2_defaults():
    """Test AsyncHTTPProvider leaves timeout and limits at httpx2 defaults."""
    with patch("httpx2.AsyncClient") as client_mock:
        AsyncHTTPProvider()
    client_mock.assert_called_once_with(http2=True)


def test_async_http_provider_passes_explicit_http_options():
    """Test AsyncHTTPProvider passes explicit transport configuration."""
    with patch("httpx2.AsyncClient") as client_mock:
        AsyncHTTPProvider(
            timeout=3.0,
            proxy="http://localhost:8899",
            max_connections=8,
            max_keepalive_connections=4,
            keepalive_expiry=2.0,
            http2=False,
        )
    client_mock.assert_called_once_with(
        http2=False,
        timeout=httpx2.Timeout(3.0),
        proxy="http://localhost:8899",
        limits=httpx2.Limits(
            max_connections=8,
            max_keepalive_connections=4,
            keepalive_expiry=2.0,
        ),
    )


def test_async_http_provider_keeps_unset_default_limits():
    """Test AsyncHTTPProvider keeps httpx2 defaults for limits that are not set."""
    with patch("httpx2.AsyncClient") as client_mock:
        AsyncHTTPProvider(max_connections=8)
    assert client_mock.call_args.kwargs["limits"] == httpx2.Limits(
        max_connections=8, max_keepalive_connections=20, keepalive_expiry=5.0
    )


def test_async_client_passes_explicit_http_options():
    """Test AsyncClient forwards explicit HTTP options to the provider."""
    with patch("solana.rpc.async_http_provider.AsyncHTTPProvider") as provider_mock:
        AsyncClient(
            timeout=3.0,
            max_connections=8,
            max_keepalive_connections=4,
            keepalive_expiry=2.0,
            http2=False,
            max_transport_retries=2,
        )
    provider_mock.assert_called_once_with(
        None,
        timeout=3.0,
        extra_headers=None,
        proxy=None,
        rate_limit=0,
        max_connections=8,
        max_keepalive_connections=4,
        keepalive_expiry=2.0,
        http2=False,
        max_transport_retries=2,
    )


@pytest.mark.parametrize("header_name", ["Content-Type", "content-type", "CONTENT-TYPE"])
async def test_async_http_provider_overrides_content_type_case_insensitively(header_name):
    headers = {header_name: "application/json; charset=utf-8", "X-Client": "test-client"}
    requests = []

    def handle_request(request):
        requests.append(request)
        return httpx2.Response(200, json={"jsonrpc": "2.0", "id": "1", "result": 42})

    session = httpx2.AsyncClient(transport=httpx2.MockTransport(handle_request))
    with patch("httpx2.AsyncClient", return_value=session):
        async with AsyncHTTPProvider(extra_headers=headers) as provider:
            await provider.make_request_unparsed(_TestRpcRequest())

    assert requests[0].headers.get_list("content-type") == ["application/json; charset=utf-8"]
    assert requests[0].headers["x-client"] == "test-client"
    assert headers == {header_name: "application/json; charset=utf-8", "X-Client": "test-client"}


async def test_async_client_http_exception(unit_test_http_client_async):
    """Test AsyncClient raises native Solana-py exceptions."""
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.side_effect = ReadTimeout("placeholder")
        with pytest.raises(SolanaRpcException) as exc_info:
            await unit_test_http_client_async.get_epoch_info()
        assert exc_info.type == SolanaRpcException
        assert exc_info.value.error_msg == "<class 'httpx2.ReadTimeout'> raised in \"GetEpochInfo\" endpoint request"


@pytest.mark.parametrize("use_make_request", [False, True], ids=["make_request_unparsed", "make_request"])
async def test_async_http_provider_http_exception_with_body_keyword(use_make_request):
    """Passing ``body`` by keyword must not mask a transport error with IndexError."""
    provider = AsyncHTTPProvider(max_transport_retries=0)
    try:
        with patch("httpx2.AsyncClient.post") as post_mock:
            post_mock.side_effect = ReadTimeout("placeholder")
            with pytest.raises(SolanaRpcException) as exc_info:
                if use_make_request:
                    await provider.make_request(body=_TestRpcRequest(), parser=_TestRpcResult)
                else:
                    await provider.make_request_unparsed(body=_TestRpcRequest())
    finally:
        await provider.close()
    assert exc_info.value.error_msg == "<class 'httpx2.ReadTimeout'> raised in \"_TestRpcRequest\" endpoint request"
    assert isinstance(exc_info.value.__cause__, ReadTimeout)


async def test_is_connected_returns_false_for_unhealthy_node(unit_test_http_client_async):
    """An unhealthy node answers getHealth with an error, which is_connected reports as False."""
    raw = '{"jsonrpc":"2.0","error":{"code":-32005,"message":"Node is unhealthy","data":{}},"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        assert await unit_test_http_client_async.is_connected() is False


async def test_is_connected_returns_false_for_unreachable_node(unit_test_http_client_async):
    """A node that can't be reached is not connected."""
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.side_effect = httpx2.ConnectError("placeholder")
        assert await unit_test_http_client_async.is_connected() is False


async def test_is_connected_returns_true_for_healthy_node(unit_test_http_client_async):
    """A healthy node answers getHealth with ok."""
    raw = '{"jsonrpc":"2.0","result":"ok","id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        assert await unit_test_http_client_async.is_connected() is True


async def test_async_http_provider_retries_transport_error_once(
    unit_test_http_client_async,
):
    """Test AsyncHTTPProvider retries transient transport errors once."""
    raw = '{"jsonrpc":"2.0","id":1,"result":{"value":42}}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.side_effect = [ReadError("placeholder"), _mock_response(raw)]
        result = await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), _TestRpcResult)
    assert result == _TestRpcResult(value=42)
    assert post_mock.call_count == 2


async def test_async_http_provider_does_not_retry_http_status_error(
    unit_test_http_client_async,
):
    """Test AsyncHTTPProvider only retries transport errors."""
    response = httpx2.Response(
        500,
        text="server error",
        request=httpx2.Request("POST", "http://localhost:8899"),
    )
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = response
        with pytest.raises(SolanaRpcException) as exc_info:
            await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), _TestRpcResult)
    assert post_mock.call_count == 1
    assert exc_info.value.error_msg == "<class 'httpx2.HTTPStatusError'> raised in \"_TestRpcRequest\" endpoint request"


async def test_async_http_provider_rate_limit_below_one():
    """Test a rate limit under one request per second still lets requests through."""
    provider = AsyncHTTPProvider(rate_limit=0.5)
    raw = '{"jsonrpc":"2.0","id":1,"result":{"value":42}}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        await provider.make_request_unparsed(_TestRpcRequest())
    assert post_mock.call_count == 1


async def test_async_http_provider_can_disable_transport_retries():
    """Test max_transport_retries=0 disables transport retries."""
    provider = AsyncHTTPProvider(max_transport_retries=0)
    try:
        with patch("httpx2.AsyncClient.post") as post_mock:
            post_mock.side_effect = ReadError("placeholder")
            with pytest.raises(SolanaRpcException):
                await provider.make_request_unparsed(_TestRpcRequest())
        assert post_mock.call_count == 1
    finally:
        await provider.close()


async def test_rpc_error_code_without_a_solders_type_raises(unit_test_http_client_async):
    """An error code solders has no type for comes back as a bare int, which must not reach the caller."""
    raw = '{"jsonrpc":"2.0","error":{"code":-32020,"message":"Transaction 1111 not found"},"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        with pytest.raises(RPCException) as exc_info:
            await unit_test_http_client_async.get_signatures_for_address(SYSTEM_PROGRAM_ID, before=Signature.default())
    assert exc_info.value.args[0].code == -32020
    assert exc_info.value.args[0].message == "Transaction 1111 not found"


@pytest.mark.parametrize(
    "error",
    [
        {"code": -32002, "message": "Transaction verification failed"},
        {"code": -32002, "message": "Transaction simulation failed", "data": None},
        {"code": -32002, "message": "Transaction simulation failed", "data": {"err": "NotInSolders", "logs": []}},
        {"code": -32005, "message": "Node is unhealthy"},
        {"code": -32016, "message": "Minimum context slot has not been reached"},
        {"code": -32016, "message": "Minimum context slot has not been reached", "data": {}},
    ],
)
async def test_rpc_error_with_data_solders_cannot_read_raises(unit_test_http_client_async, error):
    """Errors that make solders panic, which is not an Exception, still raise RPCException."""
    raw = json.dumps({"jsonrpc": "2.0", "error": error, "id": 0})
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        with pytest.raises(RPCException) as exc_info:
            await unit_test_http_client_async.send_raw_transaction(b"")
    assert exc_info.value.args[0] == JsonRpcErrorObject(**error)


@pytest.mark.parametrize(
    ("error", "error_type"),
    [
        (
            {"code": -32002, "message": "x", "data": {"err": "BlockhashNotFound", "logs": []}},
            SendTransactionPreflightFailureMessage,
        ),
        ({"code": -32005, "message": "x", "data": {"numSlotsBehind": 42}}, NodeUnhealthyMessage),
        ({"code": -32016, "message": "x", "data": {"contextSlot": 1}}, MinContextSlotNotReachedMessage),
    ],
)
async def test_rpc_error_with_data_keeps_its_solders_type(unit_test_http_client_async, error, error_type):
    """Errors solders can read still reach the caller as solders types."""
    raw = json.dumps({"jsonrpc": "2.0", "error": error, "id": 0})
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        with pytest.raises(RPCException) as exc_info:
            await unit_test_http_client_async.get_epoch_info()
    assert isinstance(exc_info.value.args[0], error_type)


async def test_is_connected_returns_false_for_unhealthy_node_without_data(unit_test_http_client_async):
    """An unhealthy node may leave out the optional error data."""
    raw = '{"jsonrpc":"2.0","error":{"code":-32005,"message":"Node is unhealthy"},"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        assert await unit_test_http_client_async.is_connected() is False


async def test_send_rpc_request_success(unit_test_http_client_async):
    """Test sending a Pydantic-owned JSON-RPC request."""
    raw = '{"jsonrpc":"2.0","id":1,"result":{"value":42}}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        result = await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), _TestRpcResult)
    assert result == _TestRpcResult(value=42)
    assert post_mock.call_args.kwargs["content"] == '{"jsonrpc":"2.0","id":"1","method":"testMethod"}'


async def test_send_rpc_request_serializes_params_with_aliases(
    unit_test_http_client_async,
):
    """Test custom JSON-RPC requests use aliases through the provider path."""
    raw = '{"jsonrpc":"2.0","id":1,"result":{"value":42}}'
    request = _AliasedRpcRequest(params=[_AliasedRpcParams(model_alias=2)])
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        result = await unit_test_http_client_async.send_rpc_request(request, _TestRpcResult)
    assert result == _TestRpcResult(value=42)
    assert post_mock.call_args.kwargs["content"] == (
        '{"jsonrpc":"2.0","id":"1","method":"aliasedMethod","params":[{"modelAlias":2}]}'
    )


async def test_send_rpc_request_requires_jsonrpc_request(unit_test_http_client_async):
    """Test send_rpc_request rejects loose serializers."""
    with pytest.raises(TypeError, match="request must be an instance of JsonRpcRequest"):
        await unit_test_http_client_async.send_rpc_request(_LooseRpcRequest(), _TestRpcResult)  # type: ignore[arg-type]


async def test_send_rpc_request_scalar_result(unit_test_http_client_async):
    """Test sending a JSON-RPC request with a scalar result type."""
    raw = '{"jsonrpc":"2.0","id":1,"result":42}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        result = await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), int)
    assert result == 42


async def test_send_rpc_request_string_result(unit_test_http_client_async):
    """Test sending a JSON-RPC request with a string result type."""
    raw = '{"jsonrpc":"2.0","id":1,"result":"testLeader"}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        result = await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), str)
    assert result == "testLeader"


async def test_send_rpc_request_object_result(unit_test_http_client_async):
    """Test sending a JSON-RPC request with an object result type."""
    raw = '{"jsonrpc":"2.0","id":1,"result":{"value":42}}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        result = await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), dict[str, int])
    assert result == {"value": 42}


async def test_send_rpc_request_jsonrpc_error(unit_test_http_client_async):
    """Test JSON-RPC error responses are raised before result parsing."""
    raw = '{"jsonrpc":"2.0","id":"1","error":{"code":-32602,"message":"Invalid params"}}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        with pytest.raises(SolanaJsonRpcError) as exc_info:
            await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), _TestRpcResult)
    assert exc_info.value.code == -32602
    assert exc_info.value.message == "Invalid params"
    assert exc_info.value.data is None
    assert exc_info.value.request_id == "1"
    assert exc_info.value.method == "testMethod"
    assert exc_info.value.name == "INVALID_PARAMS"


async def test_send_rpc_request_jsonrpc_error_null_id(unit_test_http_client_async):
    raw = '{"jsonrpc":"2.0","id":null,"error":{"code":-32600,"message":"Invalid request"}}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        with pytest.raises(SolanaJsonRpcError) as exc_info:
            await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), _TestRpcResult)
    assert exc_info.value.request_id is None


async def test_send_rpc_request_custom_error_parser(unit_test_http_client_async):
    """Test send_rpc_request accepts a custom JSON-RPC error parser."""

    def parse_error(
        error: JsonRpcErrorObject,
        *,
        request_id: str | int,
        method: str | None = None,
    ) -> Exception:
        return _CustomRpcError(error.code, error.message, request_id, method)

    raw = '{"jsonrpc":"2.0","id":7,"error":{"code":-32603,"message":"Provider-specific failure"}}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        with pytest.raises(_CustomRpcError) as exc_info:
            await unit_test_http_client_async.send_rpc_request(
                _TestRpcRequest(id=7),
                _TestRpcResult,
                error_parser=parse_error,
            )
    assert exc_info.value.code == -32603
    assert exc_info.value.message == "Provider-specific failure"
    assert exc_info.value.request_id == 7
    assert exc_info.value.method == "testMethod"
    assert json.loads(exc_info.value.to_json(exclude_none=True)) == {
        "code": -32603,
        "message": "Provider-specific failure",
        "request_id": 7,
        "method": "testMethod",
    }


async def test_send_rpc_request_malformed_envelope(unit_test_http_client_async):
    """Test malformed JSON-RPC envelopes fail validation."""
    raw = '{"jsonrpc":"2.0","id":1}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        with pytest.raises(ValidationError):
            await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), _TestRpcResult)


async def test_send_rpc_request_http_exception(unit_test_http_client_async):
    """Test send_rpc_request raises native Solana-py transport exceptions."""
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.side_effect = ReadTimeout("placeholder")
        with pytest.raises(SolanaRpcException) as exc_info:
            await unit_test_http_client_async.send_rpc_request(_TestRpcRequest(), _TestRpcResult)
    assert exc_info.value.error_msg == "<class 'httpx2.ReadTimeout'> raised in \"_TestRpcRequest\" endpoint request"


def test_client_address_sig_args_no_commitment(unit_test_http_client_async):
    """Test generating getSignaturesForAddressBody."""
    expected = GetSignaturesForAddress(
        SYSTEM_PROGRAM_ID,
        RpcSignaturesForAddressConfig(
            limit=5,
            before=Signature.default(),
            until=Signature.default(),
            commitment=CommitmentLevel.Processed,
        ),
    )
    actual = unit_test_http_client_async._get_signatures_for_address_body(
        Pubkey([0] * 31 + [0]),
        before=Signature.default(),
        until=Signature.default(),
        limit=5,
        commitment=None,
    )
    assert expected == actual


def test_client_address_sig_args_with_commitment(unit_test_http_client_async):
    expected = GetSignaturesForAddress(
        SYSTEM_PROGRAM_ID,
        RpcSignaturesForAddressConfig(limit=5, commitment=CommitmentLevel.Finalized),
    )
    actual = unit_test_http_client_async._get_signatures_for_address_body(
        Pubkey([0] * 31 + [0]), None, None, 5, Finalized
    )
    assert expected == actual


def test_get_account_info_body(unit_test_http_client_async):
    """Test generating getAccountInfo body with a data slice."""
    pubkey = Pubkey([0] * 31 + [0])
    expected = GetAccountInfo(
        pubkey,
        RpcAccountInfoConfig(
            encoding=UiAccountEncoding.Base64,
            data_slice=UiDataSliceConfig(offset=1, length=2),
            commitment=CommitmentLevel.Processed,
        ),
    )
    actual = unit_test_http_client_async._get_account_info_body(
        pubkey=pubkey,
        commitment=None,
        encoding="base64",
        data_slice=DataSliceOpts(offset=1, length=2),
    )
    assert expected == actual


def test_get_block_body(unit_test_http_client_async):
    """Test generating getBlock body with full block config."""
    expected = GetBlock(
        2,
        RpcBlockConfig(
            encoding=UiTransactionEncoding.Json,
            transaction_details=TransactionDetails.Signatures,
            rewards=False,
            commitment=CommitmentLevel.Finalized,
            max_supported_transaction_version=0,
        ),
    )
    actual = unit_test_http_client_async._get_block_body(
        slot=2,
        encoding="json",
        max_supported_transaction_version=0,
        transaction_details=TransactionDetails.Signatures,
        rewards=False,
        commitment=Finalized,
    )
    assert expected == actual


async def test_get_block_and_transaction_default_to_supported_tx_version(unit_test_http_client_async):
    """An omitted maxSupportedTransactionVersion is legacy-only to the node.

    Recent blocks and versioned transactions then fail with
    UnsupportedTransactionVersion even though solders parses v0 and v1, so the
    defaults declare the highest version the client can parse. An explicit
    value, including ``None`` for legacy-only, is still sent as given.
    """
    block = {
        "blockhash": "11111111111111111111111111111111",
        "previousBlockhash": "11111111111111111111111111111111",
        "parentSlot": 0,
        "transactions": [],
    }
    responses = [
        _mock_response(json.dumps({"jsonrpc": "2.0", "id": 0, "result": block})),
        _mock_response(json.dumps({"jsonrpc": "2.0", "id": 0, "result": None})),
        _mock_response(json.dumps({"jsonrpc": "2.0", "id": 0, "result": block})),
        _mock_response(json.dumps({"jsonrpc": "2.0", "id": 0, "result": block})),
    ]
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.side_effect = responses
        await unit_test_http_client_async.get_block(123)
        await unit_test_http_client_async.get_transaction(Signature.default())
        await unit_test_http_client_async.get_block(123, max_supported_transaction_version=0)
        await unit_test_http_client_async.get_block(123, max_supported_transaction_version=None)
    sent = [
        json.loads(call.kwargs["content"])["params"][1]["maxSupportedTransactionVersion"]
        for call in post_mock.call_args_list
    ]
    assert sent == [1, 1, 0, None]


def test_get_multiple_accounts_body(unit_test_http_client_async):
    """Test generating getMultipleAccounts body with a data slice."""
    pubkeys = [Pubkey([0] * 31 + [0])]
    expected = GetMultipleAccounts(
        pubkeys,
        RpcAccountInfoConfig(
            encoding=UiAccountEncoding.Base64,
            commitment=CommitmentLevel.Processed,
            data_slice=UiDataSliceConfig(offset=1, length=2),
        ),
    )
    actual = unit_test_http_client_async._get_multiple_accounts_body(
        pubkeys=pubkeys,
        commitment=None,
        encoding="base64",
        data_slice=DataSliceOpts(offset=1, length=2),
    )
    assert expected == actual


def test_get_program_accounts_body(unit_test_http_client_async):
    """Test generating getProgramAccounts body with a data slice and memcmp filters."""
    pubkey = Pubkey([0] * 31 + [0])
    expected = GetProgramAccounts(
        pubkey,
        RpcProgramAccountsConfig(
            RpcAccountInfoConfig(
                encoding=UiAccountEncoding.Base64,
                commitment=CommitmentLevel.Processed,
                data_slice=UiDataSliceConfig(offset=1, length=2),
            ),
            [17, Memcmp(offset=4, bytes_="3Mc6vR")],
        ),
    )
    actual = unit_test_http_client_async._get_program_accounts_body(
        pubkey=pubkey,
        commitment=None,
        encoding="base64",
        data_slice=DataSliceOpts(offset=1, length=2),
        filters=[17, MemcmpOpts(offset=4, bytes="3Mc6vR")],
    )
    assert expected == actual


async def test_get_program_accounts_defaults_to_base64(unit_test_http_client_async):
    """The server's base58 default fails the whole call if any account is over 128 bytes."""
    raw = '{"jsonrpc":"2.0","result":[],"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        await unit_test_http_client_async.get_program_accounts(SYSTEM_PROGRAM_ID)
    assert json.loads(post_mock.call_args.kwargs["content"])["params"][1]["encoding"] == "base64"


async def test_is_blockhash_valid(unit_test_http_client_async):
    """The isBlockhashValid request sends the blockhash with the client commitment and parses the answer."""
    raw = '{"jsonrpc":"2.0","result":{"context":{"slot":123},"value":true},"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        resp = await unit_test_http_client_async.is_blockhash_valid(Hash.default())
    request = json.loads(post_mock.call_args.kwargs["content"])
    assert request["method"] == "isBlockhashValid"
    assert request["params"] == [str(Hash.default()), {"commitment": "processed", "minContextSlot": None}]
    assert resp.value is True


@pytest.mark.parametrize(
    ("client_commitment", "commitment", "config"),
    [
        (Confirmed, None, [{"commitment": "confirmed"}]),
        (Finalized, Confirmed, [{"commitment": "confirmed"}]),
        (Confirmed, Finalized, [{"commitment": "finalized"}]),
        (Processed, None, []),
    ],
)
async def test_get_blocks_commitment(client_commitment, commitment, config):
    """The getBlocks request follows the client commitment, except "processed", which the node rejects."""
    client = AsyncClient(commitment=client_commitment)
    raw = '{"jsonrpc":"2.0","result":[5,6,7],"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        resp = await client.get_blocks(5, commitment=commitment)
    request = json.loads(post_mock.call_args.kwargs["content"])
    assert request["method"] == "getBlocks"
    assert request["params"] == [5, None, *config]
    assert resp.value == [5, 6, 7]


async def test_get_blocks_with_limit(unit_test_http_client_async):
    """The getBlocksWithLimit request sends start slot, limit and an explicit commitment."""
    raw = '{"jsonrpc":"2.0","result":[5,6,7],"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        resp = await unit_test_http_client_async.get_blocks_with_limit(5, 3, commitment=Finalized)
    request = json.loads(post_mock.call_args.kwargs["content"])
    assert request["method"] == "getBlocksWithLimit"
    assert request["params"] == [5, 3, {"commitment": "finalized"}]
    assert resp.value == [5, 6, 7]


async def test_get_stake_minimum_delegation(unit_test_http_client_async):
    """The getStakeMinimumDelegation request sends the client commitment and parses the lamports."""
    raw = '{"jsonrpc":"2.0","result":{"context":{"slot":123},"value":1000000000},"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        resp = await unit_test_http_client_async.get_stake_minimum_delegation()
    request = json.loads(post_mock.call_args.kwargs["content"])
    assert request["method"] == "getStakeMinimumDelegation"
    assert request["params"] == [{"commitment": "processed", "minContextSlot": None}]
    assert resp.value == 1000000000


async def test_get_block_production(unit_test_http_client_async):
    """The getBlockProduction request sends identity, slot range and commitment, and parses byIdentity."""
    identity = Pubkey([0] * 31 + [1])
    raw = (
        '{"jsonrpc":"2.0","result":{"context":{"slot":123},"value":'
        f'{{"byIdentity":{{"{identity}":[7,7]}},"range":{{"firstSlot":10,"lastSlot":15}}}}}}'
        ',"id":0}'
    )
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        resp = await unit_test_http_client_async.get_block_production(identity=identity, first_slot=10, last_slot=15)
    request = json.loads(post_mock.call_args.kwargs["content"])
    assert request["method"] == "getBlockProduction"
    assert request["params"] == [
        {"identity": str(identity), "range": {"firstSlot": 10, "lastSlot": 15}, "commitment": "processed"}
    ]
    assert resp.value.by_identity[identity] == (7, 7)
    assert (resp.value.range.first_slot, resp.value.range.last_slot) == (10, 15)


async def test_get_block_production_rejects_last_slot_without_first_slot(unit_test_http_client_async):
    """A range end without a start has no wire form, so it is rejected before sending."""
    with pytest.raises(ValueError, match="last_slot requires first_slot"):
        await unit_test_http_client_async.get_block_production(last_slot=15)


async def test_get_leader_schedule_takes_a_slot(unit_test_http_client_async):
    """The RPC takes a slot, so an epoch number passed as `epoch` asked for epoch 0 and got null."""
    raw = '{"jsonrpc":"2.0","result":null,"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        await unit_test_http_client_async.get_leader_schedule(slot=478024903)
    assert json.loads(post_mock.call_args.kwargs["content"])["params"][0] == 478024903


@pytest.mark.parametrize("filter_opt", ["circulating", "nonCirculating"])
async def test_get_largest_accounts_sends_filter_in_config(unit_test_http_client_async, filter_opt):
    """The filter belongs in the one config object; a node rejects it as a second param."""
    raw = '{"jsonrpc":"2.0","result":{"context":{"slot":1},"value":[]},"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock:
        post_mock.return_value = _mock_response(raw)
        await unit_test_http_client_async.get_largest_accounts(filter_opt=filter_opt)
    params = json.loads(post_mock.call_args.kwargs["content"])["params"]
    assert len(params) == 1
    assert params[0]["commitment"] == "processed"
    assert params[0]["filter"] == filter_opt


_PARSED_ACCOUNT = (
    '{"data":{"parsed":{"info":{},"type":"mint"},"program":"spl-token","space":82},'
    '"executable":false,"lamports":1,"owner":"TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA","rentEpoch":0,"space":82}'
)


@pytest.mark.parametrize(
    ("method", "result"),
    [
        ("get_account_info", '{"context":{"slot":1},"value":' + _PARSED_ACCOUNT + "}"),
        ("get_program_accounts", '[{"pubkey":"11111111111111111111111111111111","account":' + _PARSED_ACCOUNT + "}]"),
    ],
)
async def test_json_parsed_encoding_points_to_json_parsed_method(unit_test_http_client_async, method, result):
    """Parsed data used to end in a bare SerdeJSONError."""
    raw = '{"jsonrpc":"2.0","result":' + result + ',"id":0}'
    with patch("httpx2.AsyncClient.post") as post_mock, pytest.raises(ValueError, match=f"{method}_json_parsed"):
        post_mock.return_value = _mock_response(raw)
        await getattr(unit_test_http_client_async, method)(SYSTEM_PROGRAM_ID, encoding="jsonParsed")


_PARSED_KEYED = (
    '{"context":{"slot":1},"value":[{"pubkey":"11111111111111111111111111111111","account":' + _PARSED_ACCOUNT + "}]}"
)


@pytest.mark.parametrize(
    ("method", "args", "result"),
    [
        (
            "get_multiple_accounts",
            ([SYSTEM_PROGRAM_ID],),
            '{"context":{"slot":1},"value":[' + _PARSED_ACCOUNT + "]}",
        ),
        (
            "get_token_accounts_by_owner",
            (SYSTEM_PROGRAM_ID, TokenAccountOpts(program_id=SYSTEM_PROGRAM_ID, encoding="jsonParsed")),
            _PARSED_KEYED,
        ),
        (
            "get_token_accounts_by_delegate",
            (SYSTEM_PROGRAM_ID, TokenAccountOpts(program_id=SYSTEM_PROGRAM_ID, encoding="jsonParsed")),
            _PARSED_KEYED,
        ),
    ],
)
async def test_json_parsed_encoding_points_to_json_parsed_method_more(
    unit_test_http_client_async, method, args, result
):
    """Same trap as above for the other methods that take an account encoding."""
    raw = '{"jsonrpc":"2.0","result":' + result + ',"id":0}'
    kwargs = {"encoding": "jsonParsed"} if method == "get_multiple_accounts" else {}
    with patch("httpx2.AsyncClient.post") as post_mock, pytest.raises(ValueError, match=f"{method}_json_parsed"):
        post_mock.return_value = _mock_response(raw)
        await getattr(unit_test_http_client_async, method)(*args, **kwargs)


async def test_simulate_transaction_rejects_json_parsed_accounts(unit_test_http_client_async):
    """Parsed accounts used to parse fine and then panic on `.value.accounts`."""
    payer = Pubkey([0] * 31 + [9])
    msg = MessageV0.try_compile(
        payer, [transfer(TransferParams(from_pubkey=payer, to_pubkey=payer, lamports=1))], [], Hash.default()
    )
    txn = VersionedTransaction.populate(msg, [Signature.default()])
    raw = (
        '{"jsonrpc":"2.0","result":{"context":{"slot":1},"value":{"err":null,"logs":[],'
        '"accounts":[' + _PARSED_ACCOUNT + '],"unitsConsumed":150}},"id":0}'
    )
    with patch("httpx2.AsyncClient.post") as post_mock, pytest.raises(ValueError, match="accounts_encoding"):
        post_mock.return_value = _mock_response(raw)
        resp = await unit_test_http_client_async.simulate_transaction(
            txn, accounts_addresses=[SYSTEM_PROGRAM_ID], accounts_encoding="jsonParsed"
        )
        _ = resp.value.accounts
    post_mock.assert_not_called()


def test_get_token_accounts_by_owner_body(unit_test_http_client_async):
    """Test generating getTokenAccountsByOwner body from token account opts."""
    owner = Pubkey([0] * 31 + [0])
    expected = GetTokenAccountsByOwner(
        owner,
        RpcTokenAccountsFilterProgramId(SYSTEM_PROGRAM_ID),
        RpcAccountInfoConfig(
            encoding=UiAccountEncoding.Base64,
            commitment=CommitmentLevel.Processed,
            data_slice=None,
        ),
    )
    actual = unit_test_http_client_async._get_token_accounts_by_owner_body(
        owner, TokenAccountOpts(program_id=SYSTEM_PROGRAM_ID), None
    )
    assert expected == actual


@pytest.mark.parametrize(
    "body_method",
    [
        "_get_token_accounts_by_owner_body",
        "_get_token_accounts_by_delegate_body",
        "_get_token_accounts_by_owner_json_parsed_body",
        "_get_token_accounts_by_delegate_json_parsed_body",
    ],
)
def test_token_account_opts_rejects_both_mint_and_program_id(unit_test_http_client_async, body_method):
    """Both filters used to drop program_id silently and query by mint alone."""
    opts = TokenAccountOpts(mint=SYSTEM_PROGRAM_ID, program_id=SYSTEM_PROGRAM_ID)
    with pytest.raises(ValueError, match="only one of mint or program_id"):
        getattr(unit_test_http_client_async, body_method)(SYSTEM_PROGRAM_ID, opts, None)


@pytest.mark.parametrize(
    "body_method",
    [
        "_get_token_accounts_by_owner_json_parsed_body",
        "_get_token_accounts_by_delegate_json_parsed_body",
    ],
)
def test_token_account_opts_rejects_data_slice_with_json_parsed(unit_test_http_client_async, body_method):
    """data_slice is only available for base58/base64, so jsonParsed must not forward it."""
    opts = TokenAccountOpts(program_id=SYSTEM_PROGRAM_ID, data_slice=DataSliceOpts(offset=0, length=10))
    with pytest.raises(ValueError, match="data_slice is only available"):
        getattr(unit_test_http_client_async, body_method)(SYSTEM_PROGRAM_ID, opts, None)
