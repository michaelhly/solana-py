"""Pydantic models for the solana package."""

from __future__ import annotations

from solders.pubkey import Pubkey

from solana._pydantic import PydanticModel


class WithdrawFromVoteAccountParams(PydanticModel):
    """Transfer SOL from vote account to identity."""

    vote_account_from_pubkey: Pubkey
    """Vote account to withdraw from."""
    to_pubkey: Pubkey
    """Recipient of the withdrawn SOL."""
    lamports: int
    """Amount of lamports to withdraw."""
    withdrawer: Pubkey
    """Withdrawer authority."""


class CreateLookupTableParams(PydanticModel):
    """Create an address lookup table."""

    authority: Pubkey
    """Account used to derive and control the new lookup table. It does not need to sign."""
    payer: Pubkey
    """Account that funds the new lookup table."""
    recent_slot: int
    """A recent slot, used in the derivation of the lookup table address."""


class FreezeLookupTableParams(PydanticModel):
    """Permanently freeze an address lookup table, making it immutable."""

    lookup_table: Pubkey
    """Lookup table account to freeze."""
    authority: Pubkey
    """Current authority of the lookup table."""


class ExtendLookupTableParams(PydanticModel):
    """Extend an address lookup table with new addresses."""

    lookup_table: Pubkey
    """Lookup table account to extend."""
    authority: Pubkey
    """Current authority of the lookup table."""
    new_addresses: list[Pubkey]
    """Addresses to append to the lookup table."""
    payer: Pubkey | None = None
    """Account that funds the table reallocation, if additional lamports are needed."""


class DeactivateLookupTableParams(PydanticModel):
    """Deactivate an address lookup table, making it eligible for closure."""

    lookup_table: Pubkey
    """Lookup table account to deactivate."""
    authority: Pubkey
    """Current authority of the lookup table."""


class CloseLookupTableParams(PydanticModel):
    """Close an address lookup table account."""

    lookup_table: Pubkey
    """Lookup table account to close."""
    authority: Pubkey
    """Current authority of the lookup table."""
    recipient: Pubkey
    """Recipient of the closed account's lamports."""
