"""Token instruction layouts.

Serialized with the standard library ``struct`` module. The layout objects
keep the ``parse``/``build`` interface (and byte-for-byte wire format) of the
previous ``construct`` layouts: ``parse`` returns an object with attribute
access to each field and ignores trailing bytes, and ``build`` takes a
mapping of field names to values.
"""

from __future__ import annotations

import struct
from enum import IntEnum
from types import SimpleNamespace
from typing import Any

# A field is a (name, kind) pair. Kinds are struct format characters for
# little-endian unsigned integers ("B"/"H"/"I"/"Q"), "pubkey" (32 bytes),
# "greedy" (all remaining bytes), ("opt", option_field) for a pubkey present
# only when the named option field is non-zero, ("switch", type_field, cases)
# for a nested layout selected by the named field, or a nested _Layout.
_Field = tuple[str, Any]

_INT_FORMATS = {"B": "<B", "H": "<H", "I": "<I", "Q": "<Q"}
_PUBKEY_SIZE = 32


class InstructionType(IntEnum):
    """Token instruction types."""

    INITIALIZE_MINT = 0
    INITIALIZE_ACCOUNT = 1
    INITIALIZE_MULTISIG = 2
    TRANSFER = 3
    APPROVE = 4
    REVOKE = 5
    SET_AUTHORITY = 6
    MINT_TO = 7
    BURN = 8
    CLOSE_ACCOUNT = 9
    FREEZE_ACCOUNT = 10
    THAW_ACCOUNT = 11
    TRANSFER2 = 12
    APPROVE2 = 13
    MINT_TO2 = 14
    BURN2 = 15
    INITIALIZE_ACCOUNT2 = 16
    SYNC_NATIVE = 17
    INITIALIZE_ACCOUNT3 = 18
    INITIALIZE_MULTISIG2 = 19
    INITIALIZE_MINT2 = 20
    GET_ACCOUNT_DATA_SIZE = 21
    INITIALIZE_IMMUTABLE_OWNER = 22
    AMOUNT_TO_UI_AMOUNT = 23
    UI_AMOUNT_TO_AMOUNT = 24
    TRANSFER_FEE_EXTENSION = 26


class TransferFeeInstructionType(IntEnum):
    """Transfer fee extension instruction types."""

    INITIALIZE_TRANSFER_FEE_CONFIG = 0
    TRANSFER_CHECKED_WITH_FEE = 1
    WITHDRAW_WITHHELD_TOKENS_FROM_MINT = 2
    WITHDRAW_WITHHELD_TOKENS_FROM_ACCOUNTS = 3
    HARVEST_WITHHELD_TOKENS_TO_MINT = 4
    SET_TRANSFER_FEE = 5


def _get(values: Any, name: str) -> Any:
    return values[name] if isinstance(values, dict) else getattr(values, name)


class _Layout:
    """A fixed sequence of named fields with ``parse``/``build``."""

    def __init__(self, *fields: _Field) -> None:
        self._fields = fields

    def parse(self, data: bytes) -> Any:
        """Parse ``data`` into an object with one attribute per field."""
        values, _ = self._parse(data, 0)
        return SimpleNamespace(**values)

    def build(self, values: Any) -> bytes:
        """Serialize a mapping (or object) of field values to bytes."""
        return self._build(values)

    def sizeof(self) -> int:
        """Return the serialized size, if it is fixed."""
        size = 0
        for _, kind in self._fields:
            if isinstance(kind, str) and kind in _INT_FORMATS:
                size += struct.calcsize(_INT_FORMATS[kind])
            elif kind == "pubkey":
                size += _PUBKEY_SIZE
            elif isinstance(kind, _Layout):
                size += kind.sizeof()
            else:
                raise ValueError("layout has no fixed size")
        return size

    def _parse(self, data: bytes, offset: int) -> tuple[dict[str, Any], int]:
        values: dict[str, Any] = {}
        for name, kind in self._fields:
            values[name], offset = self._parse_field(name, kind, data, offset, values)
        return values, offset

    def _parse_field(self, name: str, kind: Any, data: bytes, offset: int, values: dict[str, Any]) -> tuple[Any, int]:
        if isinstance(kind, str) and kind in _INT_FORMATS:
            fmt = _INT_FORMATS[kind]
            size = struct.calcsize(fmt)
            self._require(name, data, offset, size)
            result, offset = struct.unpack_from(fmt, data, offset)[0], offset + size
        elif kind == "pubkey":
            self._require(name, data, offset, _PUBKEY_SIZE)
            result, offset = bytes(data[offset : offset + _PUBKEY_SIZE]), offset + _PUBKEY_SIZE
        elif kind == "greedy":
            result, offset = bytes(data[offset:]), len(data)
        elif isinstance(kind, _Layout):
            nested, offset = kind._parse(data, offset)
            result = SimpleNamespace(**nested)
        else:
            tag, discriminator, *rest = kind
            if tag == "opt":
                if not values[discriminator]:
                    return None, offset
                return self._parse_field(name, "pubkey", data, offset, values)
            # "switch": nested layout selected by an earlier field; unknown or
            # argument-less types parse as None and consume no bytes.
            case = rest[0].get(values[discriminator])
            if case is None:
                return None, offset
            nested, offset = case._parse(data, offset)
            result = SimpleNamespace(**nested)
        return result, offset

    @staticmethod
    def _require(name: str, data: bytes, offset: int, size: int) -> None:
        if len(data) - offset < size:
            raise ValueError(f"cannot parse {name}: expected {size} bytes, found {max(len(data) - offset, 0)}")

    def _build(self, values: Any) -> bytes:
        out = bytearray()
        for name, kind in self._fields:
            out += self._build_field(name, kind, values)
        return bytes(out)

    def _build_field(self, name: str, kind: Any, values: Any) -> bytes:
        if isinstance(kind, str) and kind in _INT_FORMATS:
            result = struct.pack(_INT_FORMATS[kind], _get(values, name))
        elif kind == "pubkey":
            result = bytes(_get(values, name))
            if len(result) != _PUBKEY_SIZE:
                raise ValueError(f"cannot build {name}: expected {_PUBKEY_SIZE} bytes, found {len(result)}")
        elif kind == "greedy":
            result = bytes(_get(values, name))
        elif isinstance(kind, _Layout):
            result = kind._build(_get(values, name))
        else:
            tag, discriminator, *rest = kind
            if tag == "opt":
                result = self._build_field(name, "pubkey", values) if _get(values, discriminator) else b""
            else:
                case = rest[0].get(_get(values, discriminator))
                result = b"" if case is None else case._build(_get(values, name))
        return result


class _BytesLayout:
    """A fixed-length byte string layout."""

    def __init__(self, size: int) -> None:
        self._size = size

    def parse(self, data: bytes) -> bytes:
        """Parse the first ``size`` bytes of ``data``."""
        if len(data) < self._size:
            raise ValueError(f"cannot parse: expected {self._size} bytes, found {len(data)}")
        return bytes(data[: self._size])

    def build(self, value: bytes) -> bytes:
        """Serialize ``value``, which must be exactly ``size`` bytes."""
        value = bytes(value)
        if len(value) != self._size:
            raise ValueError(f"cannot build: expected {self._size} bytes, found {len(value)}")
        return value

    def sizeof(self) -> int:
        """Return the serialized size."""
        return self._size


PUBLIC_KEY_LAYOUT = _BytesLayout(_PUBKEY_SIZE)

_INITIALIZE_MINT_LAYOUT = _Layout(
    ("decimals", "B"),
    ("mint_authority", "pubkey"),
    ("freeze_authority_option", "B"),
    ("freeze_authority", ("opt", "freeze_authority_option")),
)
_INITIALIZE_MULTISIG_LAYOUT = _Layout(("m", "B"))
_INITIALIZE_ACCOUNT2_LAYOUT = _Layout(("owner", "pubkey"))
_AMOUNT_LAYOUT = _Layout(("amount", "Q"))
_SET_AUTHORITY_LAYOUT = _Layout(
    ("authority_type", "B"), ("new_authority_option", "B"), ("new_authority", ("opt", "new_authority_option"))
)
_AMOUNT2_LAYOUT = _Layout(("amount", "Q"), ("decimals", "B"))
_UI_AMOUNT_LAYOUT = _Layout(("ui_amount", "greedy"))
_PUBKEY_OPTION_LAYOUT = _Layout(("option", "B"), ("pubkey", ("opt", "option")))
_INITIALIZE_TRANSFER_FEE_CONFIG_LAYOUT = _Layout(
    ("transfer_fee_config_authority", _PUBKEY_OPTION_LAYOUT),
    ("withdraw_withheld_authority", _PUBKEY_OPTION_LAYOUT),
    ("transfer_fee_basis_points", "H"),
    ("maximum_fee", "Q"),
)
_TRANSFER_CHECKED_WITH_FEE_LAYOUT = _Layout(("amount", "Q"), ("decimals", "B"), ("fee", "Q"))
_WITHDRAW_WITHHELD_TOKENS_FROM_ACCOUNTS_LAYOUT = _Layout(("num_token_accounts", "B"))
_SET_TRANSFER_FEE_LAYOUT = _Layout(("transfer_fee_basis_points", "H"), ("maximum_fee", "Q"))
_TRANSFER_FEE_EXTENSION_LAYOUT = _Layout(
    ("transfer_fee_instruction_type", "B"),
    (
        "args",
        (
            "switch",
            "transfer_fee_instruction_type",
            {
                TransferFeeInstructionType.INITIALIZE_TRANSFER_FEE_CONFIG: _INITIALIZE_TRANSFER_FEE_CONFIG_LAYOUT,
                TransferFeeInstructionType.TRANSFER_CHECKED_WITH_FEE: _TRANSFER_CHECKED_WITH_FEE_LAYOUT,
                TransferFeeInstructionType.WITHDRAW_WITHHELD_TOKENS_FROM_ACCOUNTS: (
                    _WITHDRAW_WITHHELD_TOKENS_FROM_ACCOUNTS_LAYOUT
                ),
                TransferFeeInstructionType.SET_TRANSFER_FEE: _SET_TRANSFER_FEE_LAYOUT,
            },
        ),
    ),
)

INSTRUCTIONS_LAYOUT = _Layout(
    ("instruction_type", "B"),
    (
        "args",
        (
            "switch",
            "instruction_type",
            {
                InstructionType.INITIALIZE_MINT: _INITIALIZE_MINT_LAYOUT,
                InstructionType.INITIALIZE_MULTISIG: _INITIALIZE_MULTISIG_LAYOUT,
                InstructionType.TRANSFER: _AMOUNT_LAYOUT,
                InstructionType.APPROVE: _AMOUNT_LAYOUT,
                InstructionType.SET_AUTHORITY: _SET_AUTHORITY_LAYOUT,
                InstructionType.MINT_TO: _AMOUNT_LAYOUT,
                InstructionType.BURN: _AMOUNT_LAYOUT,
                InstructionType.TRANSFER2: _AMOUNT2_LAYOUT,
                InstructionType.APPROVE2: _AMOUNT2_LAYOUT,
                InstructionType.MINT_TO2: _AMOUNT2_LAYOUT,
                InstructionType.BURN2: _AMOUNT2_LAYOUT,
                InstructionType.INITIALIZE_ACCOUNT2: _INITIALIZE_ACCOUNT2_LAYOUT,
                InstructionType.INITIALIZE_ACCOUNT3: _INITIALIZE_ACCOUNT2_LAYOUT,
                InstructionType.INITIALIZE_MULTISIG2: _INITIALIZE_MULTISIG_LAYOUT,
                InstructionType.INITIALIZE_MINT2: _INITIALIZE_MINT_LAYOUT,
                InstructionType.AMOUNT_TO_UI_AMOUNT: _AMOUNT_LAYOUT,
                InstructionType.UI_AMOUNT_TO_AMOUNT: _UI_AMOUNT_LAYOUT,
                InstructionType.TRANSFER_FEE_EXTENSION: _TRANSFER_FEE_EXTENSION_LAYOUT,
            },
        ),
    ),
)

MINT_LAYOUT = _Layout(
    ("mint_authority_option", "I"),
    ("mint_authority", "pubkey"),
    ("supply", "Q"),
    ("decimals", "B"),
    ("is_initialized", "B"),
    ("freeze_authority_option", "I"),
    ("freeze_authority", "pubkey"),
)
ACCOUNT_LAYOUT = _Layout(
    ("mint", "pubkey"),
    ("owner", "pubkey"),
    ("amount", "Q"),
    ("delegate_option", "I"),
    ("delegate", "pubkey"),
    ("state", "B"),
    ("is_native_option", "I"),
    ("is_native", "Q"),
    ("delegated_amount", "Q"),
    ("close_authority_option", "I"),
    ("close_authority", "pubkey"),
)
MULTISIG_LAYOUT = _Layout(
    ("m", "B"), ("n", "B"), ("is_initialized", "B"), *[(f"signer{i}", "pubkey") for i in range(1, 12)]
)
