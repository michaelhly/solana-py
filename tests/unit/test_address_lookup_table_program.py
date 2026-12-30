"""Unit tests for solana.address_lookup_table_program."""

import struct

from solders.pubkey import Pubkey
from solders.system_program import ID as SYS_PROGRAM_ID

import solana.address_lookup_table_program as alt
from solana import models
from solana.constants import ADDRESS_LOOKUP_TABLE_PROGRAM_ID


def _metas(ix):
    return [(m.pubkey, m.is_signer, m.is_writable) for m in ix.accounts]


def test_create_lookup_table_derives_address_and_accounts():
    authority, payer = Pubkey.new_unique(), Pubkey.new_unique()
    recent_slot = 123_456_789
    ix, lookup_table = alt.create_lookup_table(
        models.CreateLookupTableParams(authority=authority, payer=payer, recent_slot=recent_slot)
    )

    expected_table, bump = Pubkey.find_program_address(
        [bytes(authority), struct.pack("<Q", recent_slot)], ADDRESS_LOOKUP_TABLE_PROGRAM_ID
    )
    assert lookup_table == expected_table
    assert alt.derive_lookup_table_address(authority, recent_slot) == (expected_table, bump)
    assert ix.program_id == ADDRESS_LOOKUP_TABLE_PROGRAM_ID
    assert _metas(ix) == [
        (lookup_table, False, True),
        (authority, False, False),
        (payer, True, True),
        (SYS_PROGRAM_ID, False, False),
    ]
    # u32 discriminator 0, u64 recent slot, u8 bump seed, all little-endian.
    assert bytes(ix.data) == struct.pack("<IQB", 0, recent_slot, bump)


def test_extend_lookup_table_with_and_without_payer():
    lookup_table, authority, payer = (Pubkey.new_unique() for _ in range(3))
    new_addresses = [Pubkey.new_unique(), Pubkey.new_unique()]

    ix = alt.extend_lookup_table(
        models.ExtendLookupTableParams(
            lookup_table=lookup_table, authority=authority, new_addresses=new_addresses, payer=payer
        )
    )
    assert ix.program_id == ADDRESS_LOOKUP_TABLE_PROGRAM_ID
    assert _metas(ix) == [
        (lookup_table, False, True),
        (authority, True, False),
        (payer, True, True),
        (SYS_PROGRAM_ID, False, False),
    ]
    # u32 discriminator 2, u64 address count, then the addresses.
    assert bytes(ix.data) == struct.pack("<IQ", 2, 2) + b"".join(bytes(a) for a in new_addresses)

    ix = alt.extend_lookup_table(
        models.ExtendLookupTableParams(lookup_table=lookup_table, authority=authority, new_addresses=[])
    )
    assert _metas(ix) == [(lookup_table, False, True), (authority, True, False)]
    assert bytes(ix.data) == struct.pack("<IQ", 2, 0)


def test_freeze_and_deactivate_lookup_table():
    lookup_table, authority = Pubkey.new_unique(), Pubkey.new_unique()
    expected_metas = [(lookup_table, False, True), (authority, True, False)]

    ix = alt.freeze_lookup_table(models.FreezeLookupTableParams(lookup_table=lookup_table, authority=authority))
    assert ix.program_id == ADDRESS_LOOKUP_TABLE_PROGRAM_ID
    assert _metas(ix) == expected_metas
    assert bytes(ix.data) == struct.pack("<I", 1)

    ix = alt.deactivate_lookup_table(models.DeactivateLookupTableParams(lookup_table=lookup_table, authority=authority))
    assert ix.program_id == ADDRESS_LOOKUP_TABLE_PROGRAM_ID
    assert _metas(ix) == expected_metas
    assert bytes(ix.data) == struct.pack("<I", 3)


def test_close_lookup_table():
    lookup_table, authority, recipient = (Pubkey.new_unique() for _ in range(3))
    ix = alt.close_lookup_table(
        models.CloseLookupTableParams(lookup_table=lookup_table, authority=authority, recipient=recipient)
    )
    assert ix.program_id == ADDRESS_LOOKUP_TABLE_PROGRAM_ID
    assert _metas(ix) == [
        (lookup_table, False, True),
        (authority, True, False),
        (recipient, False, True),
    ]
    assert bytes(ix.data) == struct.pack("<I", 4)
