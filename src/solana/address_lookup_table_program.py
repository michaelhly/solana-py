"""Library to interface with the address lookup table program."""

from __future__ import annotations

import struct

from solders.instruction import AccountMeta, Instruction
from solders.pubkey import Pubkey
from solders.system_program import ID as SYS_PROGRAM_ID

from solana import models
from solana.constants import ADDRESS_LOOKUP_TABLE_PROGRAM_ID

# AddressLookupTableInstruction discriminators (u32, little-endian), in the
# order the variants are declared in the program.
_CREATE_LOOKUP_TABLE = 0
_FREEZE_LOOKUP_TABLE = 1
_EXTEND_LOOKUP_TABLE = 2
_DEACTIVATE_LOOKUP_TABLE = 3
_CLOSE_LOOKUP_TABLE = 4


def derive_lookup_table_address(authority: Pubkey, recent_slot: int) -> tuple[Pubkey, int]:
    """Derive the address of a lookup table account from its authority and a recent slot.

    Returns:
        The lookup table address and its bump seed.
    """
    return Pubkey.find_program_address(
        [bytes(authority), struct.pack("<Q", recent_slot)],
        ADDRESS_LOOKUP_TABLE_PROGRAM_ID,
    )


def create_lookup_table(params: models.CreateLookupTableParams) -> tuple[Instruction, Pubkey]:
    """Generate an instruction that creates an address lookup table.

    Example:
        >>> from solders.pubkey import Pubkey
        >>> from solana.models import CreateLookupTableParams
        >>> authority = Pubkey([0] * 31 + [1])
        >>> payer = Pubkey([0] * 31 + [2])
        >>> instruction, lookup_table = create_lookup_table(
        ...     CreateLookupTableParams(authority=authority, payer=payer, recent_slot=123)
        ... )
        >>> type(instruction)
        <class 'solders.instruction.Instruction'>
        >>> lookup_table == derive_lookup_table_address(authority, 123)[0]
        True

    Returns:
        The generated instruction and the derived lookup table address.
    """
    lookup_table, bump_seed = derive_lookup_table_address(params.authority, params.recent_slot)
    data = struct.pack("<IQB", _CREATE_LOOKUP_TABLE, params.recent_slot, bump_seed)
    instruction = Instruction(
        accounts=[
            AccountMeta(pubkey=lookup_table, is_signer=False, is_writable=True),
            AccountMeta(pubkey=params.authority, is_signer=False, is_writable=False),
            AccountMeta(pubkey=params.payer, is_signer=True, is_writable=True),
            AccountMeta(pubkey=SYS_PROGRAM_ID, is_signer=False, is_writable=False),
        ],
        program_id=ADDRESS_LOOKUP_TABLE_PROGRAM_ID,
        data=data,
    )
    return instruction, lookup_table


def freeze_lookup_table(params: models.FreezeLookupTableParams) -> Instruction:
    """Generate an instruction that permanently freezes an address lookup table.

    A frozen table can never be extended or closed again, and an empty table
    cannot be frozen.

    Returns:
        The generated instruction.
    """
    return Instruction(
        accounts=[
            AccountMeta(pubkey=params.lookup_table, is_signer=False, is_writable=True),
            AccountMeta(pubkey=params.authority, is_signer=True, is_writable=False),
        ],
        program_id=ADDRESS_LOOKUP_TABLE_PROGRAM_ID,
        data=struct.pack("<I", _FREEZE_LOOKUP_TABLE),
    )


def extend_lookup_table(params: models.ExtendLookupTableParams) -> Instruction:
    """Generate an instruction that appends addresses to an address lookup table.

    The payer and system program accounts are only included when a payer is
    given; they are required if the table needs additional lamports to cover
    its rent-exempt balance after being extended.

    Returns:
        The generated instruction.
    """
    accounts = [
        AccountMeta(pubkey=params.lookup_table, is_signer=False, is_writable=True),
        AccountMeta(pubkey=params.authority, is_signer=True, is_writable=False),
    ]
    if params.payer is not None:
        accounts.append(AccountMeta(pubkey=params.payer, is_signer=True, is_writable=True))
        accounts.append(AccountMeta(pubkey=SYS_PROGRAM_ID, is_signer=False, is_writable=False))
    data = struct.pack("<IQ", _EXTEND_LOOKUP_TABLE, len(params.new_addresses)) + b"".join(
        bytes(address) for address in params.new_addresses
    )
    return Instruction(accounts=accounts, program_id=ADDRESS_LOOKUP_TABLE_PROGRAM_ID, data=data)


def deactivate_lookup_table(params: models.DeactivateLookupTableParams) -> Instruction:
    """Generate an instruction that deactivates an address lookup table.

    A deactivated table cannot be extended again and becomes eligible for
    closure after a short period of time.

    Returns:
        The generated instruction.
    """
    return Instruction(
        accounts=[
            AccountMeta(pubkey=params.lookup_table, is_signer=False, is_writable=True),
            AccountMeta(pubkey=params.authority, is_signer=True, is_writable=False),
        ],
        program_id=ADDRESS_LOOKUP_TABLE_PROGRAM_ID,
        data=struct.pack("<I", _DEACTIVATE_LOOKUP_TABLE),
    )


def close_lookup_table(params: models.CloseLookupTableParams) -> Instruction:
    """Generate an instruction that closes an address lookup table account.

    The account is deallocated and its lamports are drained to the recipient.
    The table must have been deactivated long enough to be eligible for closure.

    Returns:
        The generated instruction.
    """
    return Instruction(
        accounts=[
            AccountMeta(pubkey=params.lookup_table, is_signer=False, is_writable=True),
            AccountMeta(pubkey=params.authority, is_signer=True, is_writable=False),
            AccountMeta(pubkey=params.recipient, is_signer=False, is_writable=True),
        ],
        program_id=ADDRESS_LOOKUP_TABLE_PROGRAM_ID,
        data=struct.pack("<I", _CLOSE_LOOKUP_TABLE),
    )
