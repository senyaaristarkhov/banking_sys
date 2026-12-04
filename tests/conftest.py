"""Shared test setup: the modules import each other as `from utils import ...`, so src/banking_sys
goes on the import path; and one small bank with a known history for the report tests."""
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "banking_sys"))

from main import Bank, PremiumAccount, SavingsAccount  # noqa: E402
from utils import Currency  # noqa: E402

SETUP = datetime(2026, 3, 1, 10, 0)
TRANSFERS = datetime(2026, 3, 2, 12, 0)
NIGHT = datetime(2026, 3, 3, 3, 0)
MORNING = datetime(2026, 3, 3, 9, 0)


class Clock:
    def __init__(self, moment: datetime):
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


@pytest.fixture(scope="module")
def world():
    """3 clients, 5 accounts in 2 currencies. A day of transfers (one external, one from a premium account),
    a wrong password, a night attempt and then a transfer blocked by the risk analyzer.
    Module scope: reports only read the bank, so it is built once per test file."""
    clock = Clock(SETUP)
    bank = Bank(now=clock)
    alice = bank.register_client("Alice Ivanova", "alice_pass1", "1990-05-10", "+79001112233", "alice@example.com")
    bob = bank.register_client("Bob Smith", "bob_pass1", "1985-11-20", "+12025550123", "bob@example.com")
    carol = bank.register_client("Carol King", "carol_pass1", "1992-02-14", "+447700900123", "carol@example.com")
    for client, password in ((alice, "alice_pass1"), (bob, "bob_pass1"), (carol, "carol_pass1")):
        bank.authenticate_client(client.client_id, password)

    accounts = {
        "a_rub": bank.create_account(alice),
        "a_usd": bank.create_account(alice, currency=Currency.USD),
        "a_prem": bank.create_account(alice, PremiumAccount),
        "b_rub": bank.create_account(bob),
        "c_sav": bank.create_account(carol, SavingsAccount),
    }
    for key, amount in (("a_rub", 300000), ("a_usd", 1000), ("a_prem", 5000), ("b_rub", 50000), ("c_sav", 20000)):
        bank.deposit(accounts[key].client, accounts[key].account_number, amount)

    clock.moment = TRANSFERS
    a, b = accounts["a_rub"].account_number, accounts["b_rub"].account_number
    bank.transfer(alice, a, b, 1000)
    bank.transfer(alice, accounts["a_usd"].account_number, b, 10)                    # USD -> RUB
    bank.transfer(alice, accounts["a_prem"].account_number, b, 500)                  # premium takes its own fee
    bank.transfer(bob, b, "EXT-40817810", 2000, external=True)                        # fee 50 RUB
    bank.process_transfers()
    bank.authenticate_client(carol.client_id, "wrong")                               # a failed login

    clock.moment = NIGHT
    with pytest.raises(Exception):
        bank.transfer(bob, b, a, 100)                                                 # rejected at night
    clock.moment = MORNING
    blocked = bank.transfer(bob, b, a, 120000)                                       # large + night: blocked
    bank.process_transfers()

    return {"bank": bank, "clock": clock, "alice": alice, "bob": bob, "carol": carol,
            "accounts": accounts, "blocked": blocked}
