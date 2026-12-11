"""Memo program instructions."""

from __future__ import annotations

from pydantic import model_validator
from solders.instruction import AccountMeta, Instruction
from solders.pubkey import Pubkey

from solana._pydantic import PydanticModel
from solana.spl.memo.programs import (
    MEMO_V1_PROGRAM_ID,
    MEMO_V3_PROGRAM_ID,
    MEMO_V4_PROGRAM_ID,
)

_MAX_MEMO_V3_BYTES = 566


class AddMemoParams(PydanticModel):
    """Input for `add_memo`."""

    memo: str
    """Memo text, written to the transaction log as UTF-8.

    Memo v3 is limited to 566 UTF-8 bytes (and fewer with signers) under the default
    compute budget. Memo v4 (Pinocchio) has no fixed byte cap in the program, though
    top-level transactions are still bounded by Solana's 1232-byte packet size and
    transaction log limits.
    """
    signers: tuple[Pubkey, ...] = ()
    """Accounts that must sign the transaction to attest the memo."""
    program_id: Pubkey = MEMO_V4_PROGRAM_ID
    """Memo program to invoke."""

    @model_validator(mode="after")
    def _check_v1_has_no_signers(self) -> AddMemoParams:
        # Memo v1 takes no accounts, so the program fails if any signer is passed.
        if self.program_id == MEMO_V1_PROGRAM_ID and self.signers:
            raise ValueError("The Memo v1 program does not accept signers.")
        return self

    @model_validator(mode="after")
    def _check_v3_memo_length(self) -> AddMemoParams:
        # Memo v3 exceeds the default compute budget past 566 UTF-8 bytes even without signers.
        if (
            self.program_id == MEMO_V3_PROGRAM_ID
            and len(self.memo.encode("utf-8")) > _MAX_MEMO_V3_BYTES
        ):
            raise ValueError(
                f"Memo v3 instructions cannot exceed {_MAX_MEMO_V3_BYTES} UTF-8 bytes."
            )
        return self


class AddMemoInstructionData(PydanticModel):
    """Decoded data of an add-memo instruction."""

    memo: str
    """Memo text."""


class ParsedAddMemoInstruction(PydanticModel):
    """Result of `parse_add_memo`."""

    program_id: Pubkey
    data: AddMemoInstructionData
    signers: tuple[Pubkey, ...] = ()
    """Signer accounts that attested the memo."""


def add_memo(params: AddMemoParams) -> Instruction:
    """Build an instruction that writes a memo to the transaction log.

    Example:
        >>> from solders.pubkey import Pubkey
        >>> signer = Pubkey.from_bytes(bytes([1] * 32))
        >>> ix = add_memo(AddMemoParams(memo="hello", signers=(signer,)))
        >>> ix.data
        b'hello'
        >>> parsed = parse_add_memo(ix)
        >>> parsed.data.memo
        'hello'
        >>> parsed.signers == (signer,)
        True
    """
    accounts = [
        AccountMeta(pubkey=s, is_signer=True, is_writable=False) for s in params.signers
    ]
    return Instruction(
        program_id=params.program_id,
        data=params.memo.encode("utf-8"),
        accounts=accounts,
    )


def parse_add_memo(instruction: Instruction) -> ParsedAddMemoInstruction:
    """Decode an add-memo instruction.

    The program id is not checked, so custom deployments can be parsed.

    Raises:
        ValueError: If any account is not a signer or the data is not valid UTF-8.
    """
    if any(not a.is_signer for a in instruction.accounts):
        raise ValueError("All accounts in a memo instruction must be signers.")
    return ParsedAddMemoInstruction(
        program_id=instruction.program_id,
        data=AddMemoInstructionData(memo=instruction.data.decode("utf-8")),
        signers=tuple(a.pubkey for a in instruction.accounts),
    )
