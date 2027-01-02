# Changelog

## [Unreleased]

### Added

- Address lookup table program instructions in `solana.address_lookup_table_program`: `create_lookup_table()` (returning the derived table address), `extend_lookup_table()`, `freeze_lookup_table()`, `deactivate_lookup_table()` and `close_lookup_table()`, with `derive_lookup_table_address()` and parameter models in `solana.models`. Versioned transactions could already reference lookup tables, but there was no way to create or manage one without hand-assembling the instructions.
- `recover_nested_associated_token_account()` builds the associated token account program's `RecoverNested` instruction, which moves tokens out of an associated token account that was mistakenly created with another associated token account as its owner and closes the nested account. The nested, destination and owner accounts are derived from the wallet and the two mints, as in the Rust `recover_nested` builder; mints under different token programs and multisig wallets are supported. Previously the instruction had to be assembled by hand.
- `AsyncClient.is_blockhash_valid()`, `get_blocks_with_limit()`, `get_stake_minimum_delegation()` and `get_block_production()`. These standard RPC methods had no client wrapper, so callers had to hand-roll raw JSON-RPC requests and parse the responses themselves; each now follows the existing pattern of an optional commitment falling back to the client's.
- `transfer_checked_with_fee()`/`decode_transfer_checked_with_fee()` and `set_transfer_fee()`/`decode_set_transfer_fee()` for the Token-2022 transfer fee extension. The other transfer fee instructions were already supported, but there was no way to build or decode a transfer that asserts its expected fee, or to update a mint's transfer fee.

### Changed

- `construct-typing` is no longer a dependency. The SPL token layouts in `spl.token._layouts` are now serialized with the standard library `struct` module, keeping the same `parse`/`build` interface and wire format; invalid or truncated data now raises `ValueError`/`struct.error` instead of `construct` exceptions.

### Fixed

- `get_block()`, `get_transaction()` and `block_subscribe()` left `maxSupportedTransactionVersion` out by default, which the node reads as legacy-only, so a default `get_block()` on a recent slot failed with `UnsupportedTransactionVersion` whenever the block held a versioned transaction, and `get_transaction()` failed the same way for a v0 or v1 transaction, even though solders parses both. They now default to `1`, the highest version the client can parse; pass `max_supported_transaction_version=None` for the old legacy-only request.
- `TokenAccountOpts` with both `mint` and `program_id` silently dropped `program_id` and queried by mint alone, returning accounts owned by any token program instead of the one asked for. It now raises `ValueError`, as providing neither already did. The `_json_parsed` token account methods also forwarded `data_slice`, which is only available for `"base58"` or `"base64"` encoding; that now raises `ValueError` instead of sending the unsupported combination to the node.
- `AsyncHTTPProvider.make_request_unparsed(body=...)` raised `IndexError: tuple index out of range` instead of `SolanaRpcException` when the request failed at the transport level, because the exception builder assumed `body` was passed positionally. Passing `body` by keyword now reports the RPC method and chains the original transport error, as the positional call already did.
- `parse_security_txt()` scanned every null-separated segment for a field name instead of walking the key-value pairs, so a value that equals a field name, such as `preferred_languages` set to `expiry`, was also read as that field, with the following field name (`source_code`) as its value. Values are no longer mistaken for field names.
- Subscribing twice with identical parameters on one `SolanaWsClient` connection, such as two `slot_subscribe()` calls, broke the first handle: the node deduplicates identical subscriptions and returns the same subscription id for both, but the client kept only the newest handle, so `unsubscribe()` on the first raised `ValueError: Subscription handle is no longer active`, and unsubscribing the second cancelled the shared subscription while the first handle's owner still believed it was subscribed. Handles sharing a server subscription are now all kept, and the server subscription is cancelled only when its last handle is unsubscribed.
- `SolanaWsClient.unsubscribe()` cancelled the server subscription under a new handle when an identical subscribe was still in flight. The node answers that subscribe with the same subscription id, so the new handle looked active but never got a notification. `unsubscribe()` now waits for in-flight subscribes of the same kind before it decides whether the handle is the last one.
- `confirm_transaction()` reported a transaction that landed but failed on-chain as confirmed, because it only checked the confirmation status and never the status `err`. `send_transaction()` and `send_raw_transaction()` with `TxOpts(skip_confirmation=False)` therefore returned normally for a failed transaction. Confirmation now raises the new `TransactionFailedError`, with the on-chain error on its `err` attribute, once the target commitment is reached; a failed transaction is also reported as failed instead of expired or unconfirmed when polling ends first.
- `is_connected()` raised instead of returning `False`. Since the switch to the `getHealth` RPC method in 0.35.1 an unhealthy node, which answers with a `-32005` error, raised `RPCException`, and a node that can't be reached raised `SolanaRpcException`, so the method could only return `True`. Both cases return `False` again.
- `AsyncHTTPProvider` now merges custom headers case-insensitively, so a lowercase or uppercase `content-type` replaces the default instead of sending duplicate headers.
- `AsyncClient` and `AsyncHTTPProvider` with a `rate_limit` below 1, such as `0.5` for one request every two seconds, raised `ValueError` from aiolimiter on every request, because the limiter's bucket held less than one request. Such limits now allow one request per `1 / rate_limit` seconds.
- `commitment_comparator()` returned `1` instead of `0` for equal commitments when one of them was a plain string, such as `"confirmed"` against `Commitment.CONFIRMED`, because it compared by identity. Plain strings are accepted everywhere else, so `AsyncClient(commitment="confirmed").commitment` compared as more finalized than `Confirmed`. It now compares by value.
- `get_account_info()` and `get_program_accounts()` listed `"jsonParsed"` as an encoding, but their response types can't hold parsed data, so any account the node could parse ended in `SerdeJSONError: data did not match any variant of untagged enum Resp`. That case now raises `ValueError` pointing to `get_account_info_json_parsed()` and `get_program_accounts_json_parsed()`. Accounts without a parser still come back as before.
- `get_multiple_accounts()`, `get_token_accounts_by_owner()` and `get_token_accounts_by_delegate()` hit the same `SerdeJSONError` with `"jsonParsed"`, which `TokenAccountOpts.encoding` even listed as an option. They now raise the same `ValueError` pointing to their `_json_parsed` methods.
- `simulate_transaction()` documented `"jsonParsed"` for `accounts_encoding`, but `SimulateTransactionResp` can't hold parsed account data. The call returned and then reading `.value.accounts` raised `PanicException: Cannot decode JsonParsed here.`, which `except Exception` doesn't catch. It now raises `ValueError` before sending the request.
- The token decoders returned every account after the owner as a multisig signer, including accounts that don't sign. A `Transfer` or `TransferChecked` with a Solana Pay reference, or a Token-2022 `TransferChecked` with transfer hook accounts, decoded with those accounts in `signers`, and building it again demanded their signatures. Only accounts marked as signers are returned now.
- `get_leader_schedule()` named its argument `epoch`, but the RPC method takes a slot and returns the schedule of the epoch that contains it. An epoch number such as `1106` was read as slot 1106 in epoch 0, so mainnet returned `None`. The argument is now `slot`; callers passing `epoch=` by keyword need to pass a slot as `slot=` instead.
- `get_largest_accounts()` with `filter_opt` always failed with `Invalid params: Expected from 0 to 1 parameters.`, because solders' `GetLargestAccounts` sent the filter as a second param. `getLargestAccounts` takes a single config object, so the filter now goes into it next to the commitment.
- `SolanaWsClient` kept the connection open when a `*_subscribe()` or `unsubscribe()` call was cancelled, or its `asyncio.timeout` expired, while `send()` waited for a full write buffer to drain. websockets has already written the request by then, so the server could create a subscription whose ID the client never learned and whose notifications it kept delivering. As documented for requests already on the wire, the client now tears down the connection.
- `signature_subscribe()` closed the connection with `SerdeJSONError` when the transaction failed with a program error, dropping every other subscription on it. solders can't parse the `{"Custom": <code>}` instruction error the node sends in that `signatureNotification`, so the client now reads the error itself and delivers the `SignatureNotification`, with `err` set as in `get_signature_statuses()`.
- RPC errors `-32002`, `-32005` and `-32016` raised `PanicException`, which `except Exception` doesn't catch, when the server left out the optional `data` or sent a layout solders doesn't know, such as a transaction error added after the solders release. They now raise `RPCException` with the code, message and data.
- `SolanaWsClient` closed the connection with `1009 (message too big)`, dropping every subscription on it, when a notification was over 1 MiB, the default limit of websockets. An account can hold 10 MiB, which is 14 MB in base64, and most mainnet blocks are over 1 MiB, so `block_subscribe()` hit the limit almost at once. The limit is now 64 MiB, like the message limit of Solana's Rust client. Pass `max_size` to change it, or `None` to remove it.
- `create_memo()` marked the signer as writable. The memo program only reads its signers, and `build_memo()` of the spl-memo crate passes them as read-only, so the transaction took an unneeded write lock on the signer whenever it was not the fee payer.

## [0.42.0] - 2026-11-10

### Added

- Support Python 3.15 [(#726)](https://github.com/michaelhly/solana-py/pull/726).

### Changed

- `TxOpts.preflight_commitment` now defaults to `None` instead of `Finalized`, and falls back to the client commitment. Callers who relied on the implicit `Finalized` must pass it explicitly [(#712)](https://github.com/michaelhly/solana-py/issues/712).

### Fixed

- `signature_subscribe()` with `enable_received_notification=True` closed the connection on the server's `"receivedSignature"` notification, which solders can't parse. The client now delivers it as a `SignatureReceivedNotification`, so `recv()` and async iteration can also yield that type, and the subscription stays active until the processed notification [(#706)](https://github.com/michaelhly/solana-py/pull/706).
- `send_transaction()` and `send_raw_transaction()` with `TxOpts(skip_confirmation=False)` ran preflight and waited for confirmation at `Finalized`, ignoring the client commitment, so an already confirmed transaction could end in `UnconfirmedTxError`. Only `opts=None` used the client commitment [(#712)](https://github.com/michaelhly/solana-py/issues/712).
- `confirm_transaction()` raised `TransactionExpiredBlockheightExceededError` without a final status check once the block height passed `last_valid_block_height`, so a transaction that landed between the last status poll and the block height check was reported as expired. It now checks the status once more before raising [(#712)](https://github.com/michaelhly/solana-py/issues/712).
- `cluster_api_url("mainnet")` raised `AttributeError: 'ClusterUrls' object has no attribute 'mainnet'`. The cluster was renamed in 0.40.2, but the lookup still used the cluster name as the field name, and the `ClusterUrls` field is `mainnet_beta`.
- `decode_initialize_multisig()` and `decode_initialize_multisig2()` dropped signers when `m` was less than the number of signers. They kept only the last `m` signer accounts, treating the required-signature count as the signer count, so an M-of-N multisig instruction did not decode back to its params.
- `decode_initialize_mint()`, `decode_initialize_mint2()` and `decode_set_authority()` raised `StreamError` on instructions with no freeze authority or new authority as packed by the token program, where the `None` option is a single `0` byte with no pubkey after it. The encoders now pack it the same way instead of appending 32 zero bytes.
- `parse_security_txt()` dropped the optional `source_release` and `source_revision` fields. `SecurityTxt` now has both, matching the `solana-security-txt` format.
- `decode_sync_native()` did not validate the instruction. Any token instruction, such as a transfer, decoded as `SyncNativeParams`, and one with no accounts raised `IndexError`. It now raises `ValueError` on an instruction type mismatch or a missing account, like the other token decoders.
- `send_rpc_request()` raised a pydantic `ValidationError` on a JSON-RPC error response with `"id": null`, which JSON-RPC 2.0 requires when the server could not read the request id. It now raises `SolanaJsonRpcError` with `request_id=None`, like the websocket client.
- `decode_set_authority()` raised `ValueError: 4 is not a valid AuthorityType` on Token-2022 `SetAuthority` instructions, and `set_authority()` could not build them, because `AuthorityType` stopped at `CLOSE_ACCOUNT`. The transfer fee authorities set by `initialize_transfer_fee_config()` could not be rotated or revoked. `AuthorityType` now has every Token-2022 authority type.
- `account_subscribe()` and `program_subscribe()` left the encoding to the server, whose base58 default sends `"error: data too large for bs58 encoding"` in place of the data of any account over 128 bytes. solders can't parse that, so the first such notification closed the connection with `SerdeJSONError`. They now default to `base64`, like `get_account_info()`.
- RPC errors with a code solders has no type for, such as `-32020` from `get_signatures_for_address()` with a `before` or `until` signature the node can't find, came back as a bare `int` instead of raising, so `.value` failed with `AttributeError` and the server's message was lost. They now raise `RPCException` with the code and message.
- `get_program_accounts()` left the encoding to the server, whose base58 default fails the whole call if any account is over 128 bytes. It now defaults to `base64`, like `get_account_info()` and `get_multiple_accounts()`.
- `AsyncHTTPProvider` and `AsyncClient` passed `None` to `httpx2.Limits` for any of `max_connections`, `max_keepalive_connections` and `keepalive_expiry` left unset once one of them was set, so setting only `max_connections` also removed the keep-alive pool limit and made idle connections never expire. Unset values now keep the httpx2 defaults, as documented.

## [0.41.0] - 2026-10-03

### Changed

- **BREAKING**: Rewrite the websocket client around a typed `Subscription` handle. `solana.rpc.websocket_api.connect()` and `SolanaWsClientProtocol` are replaced by `SolanaWsClient`, which owns its connection instead of subclassing it. Each `*_subscribe()` helper now awaits the server confirmation and returns a `Subscription`; the nine `*_unsubscribe(int)` helpers are replaced by a single `unsubscribe(subscription)`, so request IDs and server-assigned subscription IDs can no longer be confused. `recv()` and async iteration yield notifications only.
- **BREAKING**: A `*_subscribe()`/`unsubscribe()` call whose request already reached the wire tears down the whole connection if its wait ends early — either the `request_timeout` (10s default) expiring or the awaiting task being cancelled. Every other in-flight request fails with the same exception, every `Subscription` is dropped, and the client cannot be reused. The server may have created a subscription whose ID never arrived, and an orphaned subscription cannot be cancelled without it, so the connection is dropped instead. Cancelling `recv()` is still safe, and `close()` is shielded against cancellation. See [Subscribing to Events](https://michaelhly.github.io/solana-py/cookbook/development-guides/subscribing-to-events/) for details.

## [0.40.3] - 2026-08-26

### Changed

- Websocket `*_unsubscribe()` helpers now also accept the request ID returned by the matching `*_subscribe()` helper, translating it to the server-assigned subscription ID once the subscription confirmation has been received. Server-assigned IDs are still resolved first, so passing `recv()[0].result` keeps working unchanged [(#701)](https://github.com/michaelhly/solana-py/pull/701).

## [0.40.2] - 2026-08-16

### Changed

- **BREAKING**: Rename the `mainnet-beta` cluster to `mainnet`. `Cluster` is now `Literal["devnet", "testnet", "mainnet"]` and `cluster_api_url` returns `https://api.mainnet.solana.com/`, so `cluster_api_url("mainnet-beta")` no longer type-checks — use `cluster_api_url("mainnet")` instead [(#699)](https://github.com/michaelhly/solana-py/pull/699).

### Docs

- Add a `get_priority_fee_estimate` cookbook page [(#697)](https://github.com/michaelhly/solana-py/pull/697).
- Update cookbook examples for the new dependency versions [(#696)](https://github.com/michaelhly/solana-py/pull/696).

### Dependencies

- Bump minimum versions of `solders` (>=0.28,<0.30), `websockets` (>=16.0), `httpx2` (>=2.10.0), `construct-typing` (>=0.8.1,<0.9.0), and `aiolimiter` (>=1.2.1) [(#696)](https://github.com/michaelhly/solana-py/pull/696), [(#699)](https://github.com/michaelhly/solana-py/pull/699).

## [0.40.1] - 2026-07-16

### Fixed

- Serialize JSON-RPC requests with `by_alias=True` by default, so field aliases are used on the wire even when `model_dump_json` is called without arguments [(#693)](https://github.com/michaelhly/solana-py/pull/693).

### Removed

- Remove dead `GetStakeActivation` handling from `solana.rpc.core` — the API was removed in `solders` 0.28.0 [(#688)](https://github.com/michaelhly/solana-py/pull/688).

### Docs

- Add a third-party packages section with `django-solana-payments` [(#689)](https://github.com/michaelhly/solana-py/pull/689).
- Add compute budget and priority fee guides, and remove the misleading offline transactions page [(#691)](https://github.com/michaelhly/solana-py/pull/691).
- Fix missing docstrings in `solana.models` and `spl.token.models` [(#690)](https://github.com/michaelhly/solana-py/pull/690).
- Clean up cookbook examples for getting test SOL, delegating/revoking token accounts, wrapped SOL, and priority fees [(#692)](https://github.com/michaelhly/solana-py/pull/692).

### Dependencies

- Relax `solders` to >=0.23,<0.29 [(#688)](https://github.com/michaelhly/solana-py/pull/688).
- Remove the `typing-extensions` dependency [(#686)](https://github.com/michaelhly/solana-py/pull/686).
- Bump `actions/checkout` from 6 to 7 [(#687)](https://github.com/michaelhly/solana-py/pull/687).

## [0.40.0] - 2026-06-27

### Added

- Add `AsyncClient.send_rpc_request(...)` for custom JSON-RPC methods backed by Pydantic request serializers, result models, and an optional custom JSON-RPC error parser hook.
- Add `transaction_details`, `rewards`, and `commitment` parameters to `AsyncClient.get_block` [(#684)](https://github.com/michaelhly/solana-py/pull/684).
- Add an `exclude_non_circulating_accounts_list` parameter to `AsyncClient.get_supply` [(#684)](https://github.com/michaelhly/solana-py/pull/684).

### Removed

- **BREAKING**: Remove deprecated `Client` (sync RPC client) — use `solana.rpc.async_api.AsyncClient` instead.
- **BREAKING**: Remove deprecated `Token` (sync SPL Token client) and `AsyncToken` (async SPL Token client) — use `AsyncClient` with `spl.token.instructions` directly instead.
- **BREAKING**: Remove deprecated `_TokenCore`, `AccountInfo`, and `MintInfo` from `spl.token.core` — use `spl.token.models` instead.
- **BREAKING**: Remove sync HTTP provider (`solana.rpc.providers.http.HTTPProvider`) and sync base provider (`solana.rpc.providers.base.BaseProvider`) — use `solana.rpc.providers.async_http.AsyncHTTPProvider` instead.
- **BREAKING**: Remove deprecated `NamedTuple` compatibility types from `solana.rpc.types`, `solana.vote_program`, `spl.memo.instructions`, and `spl.token.instructions`. Use model types from `solana.rpc.models`, `solana.models`, `spl.memo.models`, and `spl.token.models`.
- **BREAKING**: Remove `PydanticModel.from_namedtuple` and all API boundary coercion paths. RPC and instruction helpers now accept only the Pydantic model params/options types.
- Remove HTTP batch request plumbing from the HTTP provider path; use individual async requests and compose concurrency with `asyncio.gather` when needed.
- Remove integration test `test_http_client.py` and unit test `test_client.py`.
- Remove obsolete documentation pages (`docs/rpc/api.md`, `docs/spl/token/client.md`, `docs/spl/token/async_client.md`, `docs/spl/token/core.md`).
- Remove obsolete `docs/rpc/types.md`.
- Update `random_funded_keypair` fixture to be async.

### Changed

- Simplify `AsyncClient` RPC plumbing by removing unnecessary internal abstractions while preserving the existing `solders` request/response path for built-in RPC methods.
- Rewrite `test_spl_token.py` to use `AsyncClient` with `spl.token.instructions` directly instead of the removed `Token`/`AsyncToken` classes.
- Rewrite `test_spl_memo.py` to use `AsyncClient` with `spl.memo.instructions` directly instead of the removed `Client` class.
- Update `README.md` code examples to use `AsyncClient`.
- Update `mkdocs.yml` navigation to remove deleted doc pages.
- Update `docs/cookbook/token-operations/get-token-mint.md` to import from `spl.token.models` instead of `spl.token.core`.

### Docs

- Add a `Client` to `AsyncClient` migration guide and fix local docs serving [(#683)](https://github.com/michaelhly/solana-py/pull/683).

## [0.39.0] - 2026-06-22

### Changed

- **BREAKING**: Refactor `Commitment` from `NewType("Commitment", str)` to `StrEnum`. The valid values are now `Commitment.PROCESSED`, `Commitment.CONFIRMED`, and `Commitment.FINALIZED`. Module-level aliases (`Processed`, `Confirmed`, `Finalized`) are preserved for backward compatibility.
- **BREAKING**: Remove deprecated commitment constants `Max`, `Root`, `Single`, and `Recent`. These values were never valid on the current Solana wire protocol and have emitted deprecation warnings since earlier versions.
- **BREAKING**: Drop Python 3.10 support — the minimum required Python version is now 3.11.
- Add deprecated marks to `Client`, `Token`, and `AsyncToken`

### Added

- Add `get_commitment_score(commitment)` helper to rank commitment levels (0–2).
- Add `commitment_comparator(a, b)` helper to compare two commitment levels.

### Removed

- **BREAKING**: Remove `make_batch_request`, `make_batch_request_unparsed`, and all batch-related type aliases from `solana.rpc.providers`. Use individual requests with `asyncio.gather` (async) or sequential calls (sync) instead.

## [0.38.0] - 2026-06-21

This release replaces the library's deprecated `NamedTuple` types with Pydantic models. The deprecated types still work, so most code keeps running unchanged — see the migration notes below for the two cases that need attention.

### Pydantic model migration

- Add Pydantic model equivalents of every deprecated `NamedTuple`, under the same names in new `models` modules (`solana.rpc.models`, `solana.models`, `spl.token.models`, `spl.memo.models`). They keep the same field names, defaults, and descriptions, so migrating is just an import-path change [(#656)](https://github.com/michaelhly/solana-py/pull/656).
- Add `PydanticModel.from_namedtuple`, a helper that coerces a deprecated `NamedTuple` (or an existing model) into the new Pydantic model to ease migration at API boundaries [(#656)](https://github.com/michaelhly/solana-py/pull/656).
- Deprecate all `NamedTuple` classes (params/options/info types in `solana` and `spl`). They now emit a `DeprecationWarning` pointing to the new `models` module and are flagged by type checkers, but remain fully functional for backwards compatibility [(#655)](https://github.com/michaelhly/solana-py/pull/655).
- Instruction builders and RPC client methods accept both the deprecated `NamedTuple` and the new Pydantic model for their params/options arguments, so existing call sites keep working [(#659)](https://github.com/michaelhly/solana-py/pull/659), [(#660)](https://github.com/michaelhly/solana-py/pull/660), [(#662)](https://github.com/michaelhly/solana-py/pull/662), [(#664)](https://github.com/michaelhly/solana-py/pull/664), [(#666)](https://github.com/michaelhly/solana-py/pull/666), [(#667)](https://github.com/michaelhly/solana-py/pull/667).
- **BREAKING**: Functions that returned deprecated `NamedTuple` instances now return the new Pydantic models at runtime. This affects all `decode_*` instruction helpers in `spl.token.instructions` and `spl.memo.instructions`, and `Token.get_mint_info()` / `Token.get_account_info()` (sync and async). Pydantic models are **not** tuples, so code relying on tuple behavior — positional unpacking (`a, b = decode_transfer(ix)`), integer indexing (`info[0]`), or `isinstance(x, tuple)` — will break. Access fields by name instead [(#660)](https://github.com/michaelhly/solana-py/pull/660), [(#666)](https://github.com/michaelhly/solana-py/pull/666).
- Migrated internal call sites and documentation off the deprecated `NamedTuple` types to the new Pydantic models [(#668)](https://github.com/michaelhly/solana-py/pull/668).

### Added

- Add a `rate_limit` parameter to `AsyncClient` and `AsyncHTTPProvider` to cap outgoing requests per second. Defaults to `0` (disabled), so existing behavior is unchanged [(#653)](https://github.com/michaelhly/solana-py/pull/653).

### Changed

- **BREAKING**: Remove the remaining legacy `Transaction` / `Message` support from the client API. `Client.send_transaction` / `AsyncClient.send_transaction` and `simulate_transaction` now accept only `VersionedTransaction` (no longer `Union[Transaction, VersionedTransaction]`), and `get_fee_for_message` now takes `MessageV0` instead of `VersionedMessage`. The `SimulateLegacyTransaction` request path was removed, so passing a legacy `Transaction` to `simulate_transaction` no longer works at runtime. Use `MessageV0` / `VersionedTransaction` instead [(#669)](https://github.com/michaelhly/solana-py/pull/669).

### Dependencies

- Add `aiolimiter` (>=1.1.0) for `AsyncClient` rate limiting [(#653)](https://github.com/michaelhly/solana-py/pull/653).

## [0.37.1] - 2026-06-19

### Added

- Add support for the SPL Token transfer fees extension instructions [(#637)](https://github.com/michaelhly/solana-py/pull/637)
- Add recent prioritization fees RPC helper (`get_recent_prioritization_fees`) [(#633)](https://github.com/michaelhly/solana-py/pull/633)
- Add `min_context_slot` parameter to `get_signatures_for_address` [(#632)](https://github.com/michaelhly/solana-py/pull/632)
- Add support for the latest SPL Token instructions [(#609)](https://github.com/michaelhly/solana-py/pull/609)
- Enhance transaction simulation with additional parameters [(#583)](https://github.com/michaelhly/solana-py/pull/583)
- Update `get_vote_accounts` to support all RPC parameters [(#580)](https://github.com/michaelhly/solana-py/pull/580)
- Add support for `getSlotLeaders` [(#551)](https://github.com/michaelhly/solana-py/pull/551)
- Improve Token 2022 support [(#503)](https://github.com/michaelhly/solana-py/pull/503)
- Add proxy support [(#479)](https://github.com/michaelhly/solana-py/pull/479)
- Websocket: return request Id on subscribe [(#647)](https://github.com/michaelhly/solana-py/pull/647)

### Changed

- **BREAKING**: Drop support for Python 3.9
- Migrate to the `httpx2` library
- Mark `make_batch_request` as deprecated [(#648)](https://github.com/michaelhly/solana-py/pull/648)
- Upgrade websockets version [(#642)](https://github.com/michaelhly/solana-py/pull/642)
- Migrate off Poetry to uv for package management and update dependencies [(#638)](https://github.com/michaelhly/solana-py/pull/638), [(#640)](https://github.com/michaelhly/solana-py/pull/640)
- Modernize code style [(#643)](https://github.com/michaelhly/solana-py/pull/643)
- Renovate test framework [(#646)](https://github.com/michaelhly/solana-py/pull/646)
- Add `new_keypair` as a signer when constructing an SPL `create_wrapped_native_account` transaction [(#493)](https://github.com/michaelhly/solana-py/pull/493)

### Fixed

- Fix `UnboundLocalError` for `resp` when `last_valid_block_height` has already expired [(#631)](https://github.com/michaelhly/solana-py/pull/631)
- Preserve Solana exception messages [(#629)](https://github.com/michaelhly/solana-py/pull/629)
- Fix incorrect program ID in `create_associated_token_account` for `TOKEN_2022_PROGRAM_ID` [(#518)](https://github.com/michaelhly/solana-py/pull/518)

### Docs

- Add cookbook [(#567)](https://github.com/michaelhly/solana-py/pull/567)
- Fix mkdocs `gh-deploy` by adding `mkdocstrings-python` dependency
- Fix `send_transaction` example [(#539)](https://github.com/michaelhly/solana-py/pull/539)

### Dependencies

- Bump `solders` (0.23.0 → 0.27.1) [(#515)](https://github.com/michaelhly/solana-py/pull/515), [(#520)](https://github.com/michaelhly/solana-py/pull/520), [(#604)](https://github.com/michaelhly/solana-py/pull/604)
- Bump `websockets` (13.1 → 15.0.1) [(#510)](https://github.com/michaelhly/solana-py/pull/510), [(#521)](https://github.com/michaelhly/solana-py/pull/521), [(#541)](https://github.com/michaelhly/solana-py/pull/541)
- Bump `construct-typing` (0.5.2 → 0.7.0) [(#559)](https://github.com/michaelhly/solana-py/pull/559), [(#600)](https://github.com/michaelhly/solana-py/pull/600)
- Bump `typing-extensions`, `mypy`, `pytest`, and other dev/CI dependencies (various)

## [0.36.0] - 2024-12-11

### Changed

- **BREAKING**: Remove support for legacy transaction [(#477)](https://github.com/michaelhly/solana-py/pull/477)
- **BREAKING**: Bump to `solders` 0.23.0 and remove `GetStakeActivationResp` RPC [(#459)](https://github.com/michaelhly/solana-py/pull/459)
- Add httpx session in `http.py` [(#475)](https://github.com/michaelhly/solana-py/pull/475)
- Use all signers when constructing a SPL transfer transaction [(#476)](https://github.com/michaelhly/solana-py/pull/476)
- Update CI and devtools [(#462)](https://github.com/michaelhly/solana-py/pull/462), [(#465)](https://github.com/michaelhly/solana-py/pull/465)

### Dependencies

- Bump `websockets` to 12.0 [(#469)](https://github.com/michaelhly/solana-py/pull/469)

## [0.35.1] - 2024-11-10

### Added

- Add Token2022 Program ID constant [(#435)](https://github.com/michaelhly/solana-py/pull/435)
- Add `NATIVE_DECIMALS` & solana constants [(#436)](https://github.com/michaelhly/solana-py/pull/436)
- spl-token: Add associated token account `CreateIdempotent` instruction [(#449)](https://github.com/michaelhly/solana-py/pull/449)
- spl-token: Add `token_program_id` parameter to associated token endpoints [(#456)](https://github.com/michaelhly/solana-py/pull/456)

### Changed

- Enhance type hinting for WebSocket connection [(#437)](https://github.com/michaelhly/solana-py/pull/437)
- Better typing hints for `make_request` [(#447)](https://github.com/michaelhly/solana-py/pull/447)
- Deprecate transaction module [(#442)](https://github.com/michaelhly/solana-py/pull/442)
- Add deprecated warning to `get_stake_activation` method [(#455)](https://github.com/michaelhly/solana-py/pull/455)
- Use RPC health check instead of `/health` for `is_connected` [(#460)](https://github.com/michaelhly/solana-py/pull/460)

## [0.34.0] - 2024-04-17

### Added

- Add block subscribe/unsubscribe websocket methods [(#418)](https://github.com/michaelhly/solana-py/pull/418)
- Add getInflationReward RPC method [(#413)](https://github.com/michaelhly/solana-py/pull/413)

## [0.33.0] - 2024-03-29

### Changed

- Relax httpx dependency [(#408)](https://github.com/michaelhly/solana-py/pull/408)
- Remove experimental and flawed BlockhashCache [(#408)](https://github.com/michaelhly/solana-py/pull/408). This was a footgun because it broke a lot.
- Upgrade to Solders 0.21.0 (fixes aarch64 compatibility issues) [(#402)](https://github.com/michaelhly/solana-py/pull/402)

## [0.32.0] - 2024-02-12

### Changed

- Upgrade to Solders 0.20 [(#394)](https://github.com/michaelhly/solana-py/pull/394)

## [0.31.0] - 2024-01-02

### Added

- Add sync_native instruction [(#376)](https://github.com/michaelhly/solana-py/pull/376)

### Changed

- Update to latest Solders version [(#383)](https://github.com/michaelhly/solana-py/pull/383)
- Increase confirmation timeout to 90 seconds [(#382)](https://github.com/michaelhly/solana-py/pull/382)

## [0.30.2] - 2023-06-02

- Use latest Solders [(#363)](https://github.com/michaelhly/solana-py/pull/363)

## [0.30.1] - 2023-05-14

### Changed

- Use latest Solders [(#359)](https://github.com/michaelhly/solana-py/pull/359)
- Relax websockets to allow 11.x [(#355)](https://github.com/michaelhly/solana-py/pull/355)

## [0.30.0] - 2023-05-05

### Changed

Use latest Solders [(#352)](https://github.com/michaelhly/solana-py/pull/352)

## [0.29.2] - 2023-04-24

### Changed

Relaxed websockets dependency [(#347)](https://github.com/michaelhly/solana-py/pull/347)

## [0.29.1] - 2022-02-02

### Fixed

Fix accidentally ignoring tx_opts in `send_transaction` methods [(#343)](https://github.com/michaelhly/solana-py/pull/343)

## [0.29.0] - 2023-01-13

### Added

- Add VersionedTransaction support to `send_transaction` and `simulate_transaction` methods [(#334)](https://github.com/michaelhly/solana-py/pull/334)
- Support VersionedMessage in `get_fee_for_message` methods [(#337)](https://github.com/michaelhly/solana-py/pull/337)

### Changed

- Remove redundant classes and modules ([#329](https://github.com/michaelhly/solana-py/pull/329), [#335](https://github.com/michaelhly/solana-py/pull/335) and [#338](https://github.com/michaelhly/solana-py/pull/338)):
  - Remove `PublicKey`, in favour of `solders.pubkey.Pubkey`.
  - Remove `AccountMeta` in favour of `solders.instruction.AccountMeta`.
  - Remove `TransactionInstruction` in favour of `solders.instruction.Instruction`.
  - Remove `Keypair` in favour of `solders.keypair.Keypair`. Your code will need to change as follows:
    - `my_keypair.public_key` -> `my_keypair.pubkey()`
    - `my_keypair.secret_key` -> `bytes(my_keypair)`
    - `my_keypair.seed` -> `my_keypair.secret()`
    - `my_keypair.sign(msg)` -> `my_keypair.sign_message(msg)`
    - `Keypair.from_secret_key(key)` -> `Keypair.from_bytes(key)`
  - Remove `Message` in favour of `solders.message.Message`.
  - Remove `system_program` in favour of `solders.system_program`. Note: where previously a params object like `AssignParams` called a field `program_id`, it now calls it `owner`.
  - Remove `sysvar` in favour of `solders.sysvar`. The constants in `solders.sysvar` have short names, so instead of `solana.sysvar.SYSVAR_RENT_PUBKEY` you'll use `solders.sysvar.RENT`.
  - Remove `solana.blockhash.Blockhash` in favour of `solders.hash.Hash`. Note: `Blockhash(my_str)` -> `Hash.from_str(my_str)`.
  - Remove `solana.transaction.TransactionSignature` newtype. This was unused - solana-py is already using `solders.signature.Signature`.
  - Remove constant `solana.transaction.SIG_LENGTH` in favour of `solders.signature.Signature.LENGTH`.
  - Remove unused `solana.transaction.SigPubkeyPair`.
- Use latest solders [(#334)](https://github.com/michaelhly/solana-py/pull/334)
- Use new `solders.rpc.requests.SendRawTransaction` in `send_raw_transaction` methods [(#332)](https://github.com/michaelhly/solana-py/pull/332)

## [0.28.1] - 2022-12-29

### Fixed

Fix conversion of MemcmpOpts in `get_program_accounts` methods [(#328)](https://github.com/michaelhly/solana-py/pull/328)

## [0.28.0] - 2022-10-31

### Changed

- Use latest `solders`. Note that the parsed fields of jsonParsed responses are now dicts rather than strings. [(#318)](https://github.com/michaelhly/solana-py/pull/318)
- Remove `requests` dependency [(#315)](https://github.com/michaelhly/solana-py/pull/315)

### Fixed

- Fix flakiness in token client transactions [(#314)](https://github.com/michaelhly/solana-py/pull/314)

## [0.27.2] - 2022-10-15

### Changed

- Use latest `solders` [(#312)](https://github.com/michaelhly/solana-py/pull/312)

## [0.27.1] - 2022-10-14

### Fixed

- Fix incorrect `encoding` arg in `_simulate_transaction_body` [(#311)](https://github.com/michaelhly/solana-py/pull/311)

## [0.27.0] - 2022-10-14

### Changed

- Replace SubscriptionError.code with SubscriptionError.type [(#309)](https://github.com/michaelhly/solana-py/pull/309)

### Fixed

- Fix parsing of RPC error messages [(#309)](https://github.com/michaelhly/solana-py/pull/309)
- Correctly filter by program_id in \_get_token_accounts_convert [(#308)](https://github.com/michaelhly/solana-py/pull/308)

## [0.26.0] - 2022-10-13

### Added

- Added batch request methods `(Async)HTTPProvider.make_batch_request(_unparsed)` [(#304)](https://github.com/michaelhly/solana-py/pull/304)
- Added `make_request_unparsed` to `(Async)HTTPProvider` [(#304)](https://github.com/michaelhly/solana-py/pull/304)

### Changed

- Use solders for parsing RPC requests [(#302)](https://github.com/michaelhly/solana-py/pull/302):
  - **Breaking change**: Every RPC method now returns a strongly typed object instead of a dictionary.
    For example, `client.get_balance` returns `GetBalanceResp`.
  - **Breaking change**: RPC methods now raise `RPCException` if the RPC returns an error result.
    Previously only the transaction sending methods did this.
  - **Breaking change**: RPC methods that can return `jsonParsed` data now have their own dedicated Python
    method you should use. For example, instead of `client.get_account_info(..., encoding="jsonParsed")`
    you should do `client.get_account_info_json_parsed(...)`. This is done for the sake of static typing.
  - **Breaking change**: The `get_accounts` method on the SPL Token client has been split into four separate methods:
    `get_accounts_by_delegate`, `get_accounts_by_owner`, `get_accounts_by_delegate_json_parsed`, and `get_accounts_by_owner_json_parsed`.
  - **Breaking change**: `solana.rpc.responses` has been removed and supplanted by `solders.rpc.responses`.
- Remove unused deps: `apischema`, `based58`, `jsonrpcclient`, `jsonrpcserver`.

- Use Solders for building RPC requests:
  - **Breaking change**: Removed deprecated RPC methods.
  - **Breaking change**: Functions that accepted Union[PublicKey, str] now only accept PublicKey.
  - **Breaking change**: RPC functions that accepted a `str` signature param now expect a `solders.signature.Signature`.

### Fixed

- `send_raw_transaction` now defaults to the client's commitment level if `preflight_commitment` is not otherwise specified.

## [0.25.0] - 2022-06-21

### Fixed

- Use latest Solders version to make objects pickleable again [(#252)](https://github.com/michaelhly/solana-py/pull/252).

### Changed

- Updated httpx to fix critical vulnerability [(#248)](https://github.com/michaelhly/solana-py/pull/248).
- Updated pytest, websockets, pytest-docker, pytest-asyncio to latest. [(#254)](https://github.com/michaelhly/solana-py/pull/254).
- Updated apischema to latest. [(#254)](https://github.com/michaelhly/solana-py/pull/254).

### Added

- Added `get_latest_blockhash` RPC Call. [(#254)](https://github.com/michaelhly/solana-py/pull/254).
- Added `get_fee_for_message` RPC Call. [(#254)](https://github.com/michaelhly/solana-py/pull/254).
- Added confirmation strategy which checks if the transaction has exceeded last valid blockheight. [(#254)](https://github.com/michaelhly/solana-py/pull/254).
- Added `asyncio_mode = auto` in pytest.ini. [(#248)](https://github.com/michaelhly/solana-py/pull/254).
- Added an optional `verify_signature` bool when `transaction.serialize()` is called [(#249)](https://github.com/michaelhly/solana-py/pull/249).
- Added Memo program [(#249)](https://github.com/michaelhly/solana-py/pull/249).

## [0.24.0] - 2022-06-04

### Changed

- Use [solders](https://github.com/kevinheavey/solders) under the hood for keypairs and pubkeys [(#237)](https://github.com/michaelhly/solana-py/pull/237).
- Remove deprecated `Account` entirely [(#238)](https://github.com/michaelhly/solana-py/pull/238).
- Use [solders](https://github.com/kevinheavey/solders) under the hood for `Message` [(#239)](https://github.com/michaelhly/solana-py/pull/239).
- Remove unused and very old instruction.py file [(#240)](https://github.com/michaelhly/solana-py/pull/240).
- Default to client's commitment in confirm_transaction, send_transaction and the `Token` client [(#242)](https://github.com/michaelhly/solana-py/pull/242).
- Use [solders](https://github.com/kevinheavey/solders) under the hood for `Transaction` [(#241)](https://github.com/michaelhly/solana-py/pull/241). BREAKING CHANGES:
  - `Transaction.__init__` no longer accepts a `signatures` argument. If you want to construct a transaction with certain signatures, you can still use `Transaction.populate`.
  - `Transaction.add_signer` has been removed (it was removed from web3.js in September 2020).
  - The `signatures` attribute of `Transaction` has been changed to a read-only property.
  - Where previously a "signature" was represented as `bytes`, it is now expected to be a `solders.signature.Signature`.
    This affects the following properties and functions: `Transaction.signature`, `Transacton.signatures`, `Transaction.add_signature`, `Transaction.populate`
  - The `keypairs` in `Transaction.sign_partial` are now only allowed to be `Keypair` objects. Previously `Union[PublicKey, Keypair]` was allowed.
  - The `.signatures` property of an unsigned transaction is now a list of `solders.signature.Signature.default()` instead
    of an empty list.
- Use [solders](https://github.com/kevinheavey/solders) under the hood for system instructions [(#243)](https://github.com/michaelhly/solana-py/pull/243)

### Added

- Expose `client.commmitment` as a property like in web3.js [(#242)](https://github.com/michaelhly/solana-py/pull/242).

## [0.23.3] - 2022-04-29

### Fixed

- Make transaction message compilation consistent with [@solana/web3.js](https://github.com/solana-labs/solana-web3.js/) ([228](https://github.com/michaelhly/solana-py/pull/228))

## [0.23.2] - 2022-04-17

### Changed

- Relax typing-extensions contraint ([#220](https://github.com/michaelhly/solana-py/pull/220))

## [0.23.1] - 2022-03-31

### Fixed

- Fix str seed input for sp.create_account_with_seed ([#206](https://github.com/michaelhly/solana-py/pull/206))

### Changed

- Update `jsonrpcserver` dependency ([#205](https://github.com/michaelhly/solana-py/pull/205))

## [0.23.0] - 2022-03-06

### Added

- Implement `__hash__` for PublicKey ([#202](https://github.com/michaelhly/solana-py/pull/202))

## [0.22.0] - 2022-03-03

### Added

- Add default RPC client commitment to token client ([#187](https://github.com/michaelhly/solana-py/pull/187))
- Add cluster_api_url function ([#193](https://github.com/michaelhly/solana-py/pull/193))
- Add getBlockHeight RPC method ([#200](https://github.com/michaelhly/solana-py/pulls?q=is%3Apr+is%3Aclosed))

### Changed

- Replace base58 library with based58 [#192](https://github.com/michaelhly/solana-py/pull/192)

## [0.21.0] - 2022-01-13

### Fixed

- Make `program_ids` list deterministic in `compile_message` ([#164](https://github.com/michaelhly/solana-py/pull/164))

### Changed

- Throw more specific Exception in API client on failure to retrieve RPC result ([#166](https://github.com/michaelhly/solana-py/pull/166/files))

### Added

- Add max_retries option to sendTransaction and commitment option to get_transaction ([#165](https://github.com/michaelhly/solana-py/pull/165))
- Add a partial support for vote program ([#167](https://github.com/michaelhly/solana-py/pull/167))

## [0.20.0] - 2021-12-30

### Changed

- Make keypair hashable and move setters out of property functions ([#158](https://github.com/michaelhly/solana-py/pull/158))

### Added

- Optional Commitment parameter to `get_signatures_for_address` ([#157](https://github.com/michaelhly/solana-py/pull/157))
- More SYSVAR constants ([#159](https://github.com/michaelhly/solana-py/pull/159))

## [0.19.1] - 2021-12-21

### Added

- Custom solana-py RPC error handling ([#152](https://github.com/michaelhly/solana-py/pull/152))

## [0.19.0] - 2021-12-02

### Added

- Websockets support ([#144](https://github.com/michaelhly/solana-py/pull/144))
- New client functions ([#139](https://github.com/michaelhly/solana-py/pull/139))
- A timeout param for `Client` and `AsyncClient` ([#146](https://github.com/michaelhly/solana-py/pull/146))

## [0.18.3] - 2021-11-20

### Fixed

- Always return the tx signature when sending transaction (the async method was returning signature status if we were confirming the tx)

### Changed

- Raise OnCurveException instead of generic Exception in `create_program_address`
  ([#128](https://github.com/michaelhly/solana-py/pull/128))

### Added

- Add `until` parameter to `get_signatures_for_address` ([#133](https://github.com/michaelhly/solana-py/pull/133))
- This changelog.

## [0.15.0] - 2021-9-26

### Changed

- To reduce RPC calls from fetching recent blockhashes - allow user-supplied blockhash to `.send_transaction` and dependent fns, and introduce an opt-in blockhash cache ([#102](https://github.com/michaelhly/solana-py/pull/102))
- ReadTheDocs theme and doc changes ([#103](https://github.com/michaelhly/solana-py/pull/103))
- Deprecate `Account` and replace with `Keypair` ([#105](https://github.com/michaelhly/solana-py/pull/105))

### Added

- Implement methods for `solana.system_program` similar to [solana-web3](https://github.com/solana-labs/solana-web3.js/blob/44f32d9857e765dd26647ffd33b0ea0927f73b7a/src/system-program.ts#L743-L771): `create_account_with_seed`, `decode_create_account_with_seed` ([#101](https://github.com/michaelhly/solana-py/pull/101))
- Support for [getMultipleAccounts RPC method](https://docs.solana.com/developing/clients/jsonrpc-api#getmultipleaccounts) ([#103](https://github.com/michaelhly/solana-py/pull/103))
- Support for `solana.rpc.api` methods `get_token_largest_accounts`, `get_token_supply` ([#104](https://github.com/michaelhly/solana-py/pull/104))

## [0.12.1] - 2021-8-28

### Fixed

- Issue with importing `Token` from spl.token.client` ([#91](https://github.com/michaelhly/solana-py/pull/91))
- Packaging fixes ([#85](https://github.com/michaelhly/solana-py/pull/85))

### Added

- Missing `spl.token.async_client` methods - `create_multisig`, `get_mint_info`, `get_account_info`, `approve`, `revoke`, `burn`, `close_account`, `freeze_account`, `thaw_account`, `transfer_checked`, `approve_checked`, `mint_to_checked`, `burn_checked`. Missing `spl.token.client` methods - `create_multisig`, `get_mint_info`, `get_account_info`, `approve`, `revoke`, set_authority`, close_account`, `freeze_account`, `thaw_account`, `transfer_checked`, `approve_checked`, `mint_to_checked`, `burn_checked` ([#89](https://github.com/michaelhly/solana-py/pull/89))

## [0.11.1] - 2021-8-4

### Fixed

- Valid instruction can contain no keys ([#70](https://github.com/michaelhly/solana-py/pull/70))

### Changed

- Commitment levels - deprecated `max`, `root`, `singleGossip`, `recent` and added `processed`, `confirmed`, `finalized` ([#82](https://github.com/michaelhly/solana-py/pull/82))

### Added

- Allocate instruction for system program - `solana.system_program.decode_allocate`, `solana.system_program.decode_allocate_with_seed`, `solana.system_program.allocate` ([#79](https://github.com/michaelhly/solana-py/pull/79))
- Async support - `AsyncClient` and `AsyncToken` classes, refactors sync code, httpx dependency ([#83](https://github.com/michaelhly/solana-py/pull/83))

## [0.10.0] - 2021-7-6

### Fixed

- Valid instruction can contain no keys ([#70](https://github.com/michaelhly/solana-py/pull/70))

### Changed

- Pipenv update
- Use new devnet api endpoint, deprecate `solana.rpc.api.getConfirmedSignaturesForAddress2` and use `solana.rpc.api.getSignaturesForAddress` instead ([#77](https://github.com/michaelhly/solana-py/pull/77))

### Added

- `spl.client.token.set_authority` ([#73](https://github.com/michaelhly/solana-py/pull/73/files))
- `spl.client.token.create_wrapped_native_account` ([#74](https://github.com/michaelhly/solana-py/pull/74))

## [0.9.1] - 2021-5-31

### Fixed

- Integration tests

### Added

- `solana.publickey.create_with_seed` ([#69](https://github.com/michaelhly/solana-py/pull/69))

## [0.9.0] - 2021-5-26

### Fixed

- Mismatch in annotation ([#63](https://github.com/michaelhly/solana-py/pull/63))
- unused imports

### Changed

- Use python-pure25519 curve check util instead of crypto_core_ed25519_is_valid_point

### Added ([#66](https://github.com/michaelhly/solana-py/pull/66))

- python-pure25519 curve check util
- `spl.token.client.create_associated_token_account`
- `spl.token.instructions.get_associated_token_address`
- `spl.token.instructions.create_associated_token_account`
- ATA constant `ASSOCIATED_TOKEN_PROGRAM_ID`
