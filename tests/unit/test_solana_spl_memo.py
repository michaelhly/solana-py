"""Tests for the new solana.spl.memo client."""

import pytest
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair

from solana.spl.memo import (
    MEMO_V1_PROGRAM_ID,
    MEMO_V3_PROGRAM_ID,
    MEMO_V4_PROGRAM_ID,
    AddMemoParams,
    add_memo,
    parse_add_memo,
)


def test_add_memo_roundtrip():
    signer = Keypair().pubkey()
    params = AddMemoParams(memo="héllo", signers=(signer,))
    ix = add_memo(params)
    assert ix.program_id == MEMO_V4_PROGRAM_ID
    assert ix.data == "héllo".encode()
    assert [(a.pubkey, a.is_signer, a.is_writable) for a in ix.accounts] == [(signer, True, False)]

    parsed = parse_add_memo(ix)
    assert (parsed.program_id, parsed.data.memo, parsed.signers) == (MEMO_V4_PROGRAM_ID, "héllo", (signer,))
    assert add_memo(AddMemoParams(memo=parsed.data.memo, signers=parsed.signers, program_id=parsed.program_id)) == ix


def test_add_memo_without_signers_and_custom_program():
    ix = add_memo(AddMemoParams(memo="hi", program_id=MEMO_V3_PROGRAM_ID))
    assert ix.accounts == []
    parsed = parse_add_memo(ix)
    assert parsed.program_id == MEMO_V3_PROGRAM_ID
    assert parsed.signers == ()


def test_parse_rejects_invalid_utf8():
    with pytest.raises(ValueError):
        parse_add_memo(Instruction(MEMO_V4_PROGRAM_ID, b"\xff\xfe", []))


def test_parse_rejects_non_signer_account():
    account = AccountMeta(pubkey=Keypair().pubkey(), is_signer=False, is_writable=False)
    with pytest.raises(ValueError, match="signers"):
        parse_add_memo(Instruction(MEMO_V4_PROGRAM_ID, b"hi", [account]))


def test_v1_program_rejects_signers():
    with pytest.raises(ValueError, match="v1"):
        AddMemoParams(memo="hi", signers=(Keypair().pubkey(),), program_id=MEMO_V1_PROGRAM_ID)
    assert add_memo(AddMemoParams(memo="hi", program_id=MEMO_V1_PROGRAM_ID)).accounts == []


def test_v3_program_rejects_oversized_memo():
    assert len(add_memo(AddMemoParams(memo="a" * 566, program_id=MEMO_V3_PROGRAM_ID)).data) == 566
    with pytest.raises(ValueError, match="566"):
        AddMemoParams(memo="a" * 567, program_id=MEMO_V3_PROGRAM_ID)
    # Multi-byte UTF-8 is checked by byte length (142 * 4 = 568 > 566), not character count.
    with pytest.raises(ValueError, match="566"):
        AddMemoParams(memo="🐆" * 142, program_id=MEMO_V3_PROGRAM_ID)
    # Memo v4 (Pinocchio) is not subject to the legacy v3 566-byte limit.
    assert len(add_memo(AddMemoParams(memo="a" * 600, program_id=MEMO_V4_PROGRAM_ID)).data) == 600
