# Intro

The Memo program is a simple program that validates a string of UTF-8 encoded
characters and verifies that any accounts provided are signers of the
transaction. The program also logs the memo, as well as any verified signer
addresses, to the transaction log, so that anyone can easily observe memos and
know they were approved by zero or more addresses by inspecting the transaction
log from a trusted provider.

## Background

Solana's programming model and the definitions of the Solana terms used in this
document are available at:

- [https://docs.solana.com/apps](https://docs.solana.com/apps)
- [https://docs.solana.com/terminology](https://docs.solana.com/terminology)

## Source

The Memo Program's source is available on
[GitHub (`solana-program/memo`)](https://github.com/solana-program/memo).

## Program Versions

`solana.spl.memo` defaults to Memo v4 and retains v3 and v1 program IDs for historical
transactions:

- **Memo v4 (`MEMO_V4_PROGRAM_ID`)**: `Memo4c2pN8afCj432Lb7RMVKi9PbQnnW7ewFFaV3oAH` — current
  Pinocchio-based (`p-memo`) implementation.
- **Memo v3 (`MEMO_V3_PROGRAM_ID`)**: `MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr` — legacy
  program, wire-compatible with v4.
- **Memo v1 (`MEMO_V1_PROGRAM_ID`)**: `Memo1UhkJRfHyvLMcVucJwxXeuD728EqVDDwQDxFMNo` — legacy
  program that does not accept signer accounts.

## Operational Notes

If zero accounts are provided to a Memo v3 or v4 instruction, the program
succeeds when the memo is valid UTF-8, and logs the memo to the transaction log.

If one or more accounts are provided to a Memo v3 or v4 instruction, all must be
valid signers of the transaction for the instruction to succeed. Memo v1 does not
accept any accounts, so `AddMemoParams` rejects non-empty `signers` when targeting
`MEMO_V1_PROGRAM_ID`.

### Logs

This section details expected log output for memo instructions.

#### Memo v4 (default)

Logging begins with entry into the program:
`Program Memo4c2pN8afCj432Lb7RMVKi9PbQnnW7ewFFaV3oAH invoke [1]`

If signers are present, the program logs a header followed by each verified signer
address on its own line:
```text
Program log: Signed by:
Program log: <BASE_58_ADDRESS>
```

Then the program logs the memo byte length and the UTF-8 text on separate lines:
```text
Program log: Memo (len 4)
Program log: 🐆
```

Logging ends with the status of the instruction, for example:
- `Program Memo4c2pN8afCj432Lb7RMVKi9PbQnnW7ewFFaV3oAH success`
- `Program Memo4c2pN8afCj432Lb7RMVKi9PbQnnW7ewFFaV3oAH failed: missing required signature for instruction`

#### Memo v3 (legacy)

Logging begins with entry into the program:
`Program MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr invoke [1]`

The program includes a separate log for each verified signer:
`Program log: Signed by <BASE_58_ADDRESS>`

Then the program logs the memo byte length and UTF-8 text on one line:
`Program log: Memo (len 4): "🐆"`

If UTF-8 parsing fails, the program logs the failure point:
`Program log: Invalid UTF-8, from byte 4`

Logging ends with the status of the instruction, one of:
- `Program MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr success`
- `Program MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr failed: missing required signature for instruction`
- `Program MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr failed: invalid instruction data`

For more information about exposing program logs on a node, head to the
[developer docs](https://solana.com/docs/core/transactions).

### Size and Compute Limits

Like all programs, the Memo Program is subject to Solana's transaction size, log size,
and compute budget limits:

- **Memo v4 (`p-memo`)**: uses Pinocchio and logs directly via syscalls (`sol_log_` /
  `sol_log_pubkey`), requiring very few compute units (for example, a 600-byte unsigned
  memo uses under 800 CU, and a 32-byte memo with 15 signers uses roughly 2,000 CU). The
  program itself does not enforce a fixed byte limit; in practice, top-level transactions
  are bounded by Solana's 1,232-byte serialized packet size (leaving less space as more
  signers or instructions are added) and the 10 KB transaction log limit.
- **Memo v3 (legacy)**: performs UTF-8 validation and string formatting in BPF, which
  consumes significantly more compute. Under the default compute budget, an unsigned v3
  instruction is capped at 566 UTF-8 bytes (and fewer with signers; e.g. a 32-byte memo
  supports up to 12 signers). `AddMemoParams` rejects memos exceeding 566 UTF-8 bytes when
  `program_id` is `MEMO_V3_PROGRAM_ID`.