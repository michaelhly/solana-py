"""Offline regression tests that execute cookbook examples."""

import base64
import json
import re
from pathlib import Path
from unittest.mock import AsyncMock

import httpx2
import pytest
from solders.compute_budget import set_compute_unit_limit
from solders.hash import Hash
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.system_program import TransferParams, transfer
from solders.transaction import VersionedTransaction

from solana.rpc.async_api import AsyncClient


@pytest.mark.parametrize("additional_signer", [False, True])
async def test_compute_estimate_simulates_without_signing(monkeypatch, additional_signer):
    """The cookbook reaches simulation and uses the reported units, including multiple signers."""
    path = Path(__file__).parents[2] / "docs/cookbook/transaction-operations/optimize-compute-requested.md"
    code = re.search(r"```python\n(.*?)```", path.read_text(), re.DOTALL)
    assert code is not None
    namespace = {"__name__": "cookbook_example"}
    exec(compile(code.group(1), str(path), "exec"), namespace)

    payer = Pubkey.new_unique()
    owner = Pubkey.new_unique() if additional_signer else payer
    instruction = transfer(TransferParams(from_pubkey=owner, to_pubkey=Pubkey.new_unique(), lamports=1))

    async def post(endpoint, *, content, headers):
        request = json.loads(content)
        if request["method"] == "getLatestBlockhash":
            result = {
                "context": {"slot": 123},
                "value": {"blockhash": str(Hash.default()), "lastValidBlockHeight": 456},
            }
        elif request["method"] == "simulateTransaction":
            transaction = VersionedTransaction.from_bytes(base64.b64decode(request["params"][0]))
            transaction.sanitize()
            assert len(transaction.signatures) == (2 if additional_signer else 1)
            assert all(signature == Signature.default() for signature in transaction.signatures)
            assert request["params"][1]["sigVerify"] is False
            result = {"context": {"slot": 123}, "value": {"err": None, "logs": [], "unitsConsumed": 12345}}
        else:
            pytest.fail(f"Unexpected RPC method: {request['method']}")
        return httpx2.Response(
            200,
            json={"jsonrpc": "2.0", "id": request["id"], "result": result},
            request=httpx2.Request("POST", endpoint),
        )

    mocked = AsyncMock(side_effect=post)
    monkeypatch.setattr("httpx2.AsyncClient.post", mocked)
    async with AsyncClient("http://rpc.invalid") as client:
        units = await namespace["get_simulation_compute_units"](client, [instruction], payer)

    assert units == 12345
    assert [json.loads(call.kwargs["content"])["method"] for call in mocked.await_args_list] == [
        "getLatestBlockhash",
        "simulateTransaction",
    ]


async def test_compute_limit_covers_compute_budget_instructions(monkeypatch):
    """The limit in the built transaction covers every instruction in it, not only the caller's."""
    path = Path(__file__).parents[2] / "docs/cookbook/transaction-operations/optimize-compute-requested.md"
    code = re.search(r"```python\n(.*?)```", path.read_text(), re.DOTALL)
    assert code is not None
    namespace = {"__name__": "cookbook_example"}
    exec(compile(code.group(1), str(path), "exec"), namespace)

    units_per_builtin = 150  # What the System and Compute Budget programs use for each instruction
    signer = Keypair()
    instruction = transfer(TransferParams(from_pubkey=signer.pubkey(), to_pubkey=Pubkey.new_unique(), lamports=1))

    async def post(endpoint, *, content, headers):
        request = json.loads(content)
        if request["method"] == "getLatestBlockhash":
            value = {"blockhash": str(Hash.default()), "lastValidBlockHeight": 456}
        else:
            simulated = VersionedTransaction.from_bytes(base64.b64decode(request["params"][0]))
            units = units_per_builtin * len(simulated.message.instructions)
            value = {"err": None, "logs": [], "unitsConsumed": units}
        return httpx2.Response(
            200,
            json={"jsonrpc": "2.0", "id": request["id"], "result": {"context": {"slot": 123}, "value": value}},
            request=httpx2.Request("POST", endpoint),
        )

    monkeypatch.setattr("httpx2.AsyncClient.post", AsyncMock(side_effect=post))
    async with AsyncClient("http://rpc.invalid") as client:
        transaction = await namespace["build_optimal_transaction"](client, [instruction], signer)

    instructions = transaction.message.instructions
    assert len(instructions) == 3
    assert bytes(instructions[0].data) == bytes(set_compute_unit_limit(units_per_builtin * 3).data)
