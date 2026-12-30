from solders.hash import Hash
from solders.instruction import Instruction
from solders.keypair import Keypair
from solders.message import MessageV0
from solders.pubkey import Pubkey
from spl.memo.constants import MEMO_PROGRAM_ID
from spl.memo.instructions import create_memo, decode_create_memo
from spl.memo.models import MemoParams


def test_memo():
    """Test creating a memo instruction."""
    params = MemoParams(signer=Keypair().pubkey(), message=b"test", program_id=MEMO_PROGRAM_ID)
    assert decode_create_memo(create_memo(params)) == params


def test_memo_signer_is_readonly():
    """The signer signs but is not written, as in `build_memo` of the spl-memo crate."""
    signer, payer = Pubkey.new_unique(), Pubkey.new_unique()
    ix = create_memo(MemoParams(signer=signer, message=b"test", program_id=MEMO_PROGRAM_ID))

    assert [(m.pubkey, m.is_signer, m.is_writable) for m in ix.accounts] == [(signer, True, False)]

    msg = MessageV0.try_compile(
        payer=payer,
        instructions=[ix],
        address_lookup_table_accounts=[],
        recent_blockhash=Hash.default(),
    )
    assert not msg.is_maybe_writable(msg.account_keys.index(signer))


def test_memo_without_signer():
    """The memo program does not require a signer, so a signerless memo round-trips."""
    params = MemoParams(message=b"test", program_id=MEMO_PROGRAM_ID)
    ix = create_memo(params)
    assert ix.accounts == []
    assert decode_create_memo(ix) == params

    on_chain = Instruction(accounts=[], program_id=MEMO_PROGRAM_ID, data=b"hello")
    assert decode_create_memo(on_chain).signer is None
