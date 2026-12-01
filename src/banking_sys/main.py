from decimal import Decimal
from datetime import datetime, timedelta
from typing import Callable
from enum import Enum
from dataclasses import dataclass
from models import Transaction, TransactionQueue, TransactionProcessor, TransactionStatus, TransactionType
from utils import AccountError, InvalidOperationError, InsufficientFundsError, AccountFrozenError, AccountClosedError, Client, Currency, AccountStatus, AssetType, ClientStatus, AbstractAccount, DEFAULT_GROWTH_RATES, validate_amount, convert



class BankAccount(AbstractAccount):
    def __init__(self, client: Client, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE, currency: Currency = Currency.RUB):
        super().__init__(client, account_number, account_status=account_status)
        self._currency = self.validate_currency(currency)
        self._limit = Decimal("1000000")  # Example limit for the account
    

    def validate_currency(self, currency):
        if not isinstance(currency, Currency):
            raise InvalidOperationError("Currency must be an instance of Currency Enum.")
        return currency
    
    def limit(self, limit: Decimal):
        if limit < 0:
            raise InvalidOperationError("Limit cannot be negative.")
        self._limit = limit

    # --- checks ---

    def account_freezed_or_closed_check(self):
        if self.is_frozen:
            raise AccountFrozenError("Operation cannot be performed on a frozen account.")
        if self.is_closed:
            raise AccountClosedError("Operation cannot be performed on a closed account.")


    # --- logic status ---
    @property
    def is_active(self) -> bool:
        return self._account_status == AccountStatus.ACTIVE

    @property
    def is_frozen(self) -> bool:
        return self._account_status == AccountStatus.FROZEN

    @property
    def is_closed(self) -> bool:
        return self._account_status == AccountStatus.CLOSED


    # --- properties --- 
    def freeze(self):
        if self.is_closed:
            raise AccountClosedError("Cannot freeze a closed account.")
        self._account_status = AccountStatus.FROZEN

    def unfreeze(self):
        if self.is_closed:
            raise AccountClosedError("Cannot unfreeze a closed account.")
        self._account_status = AccountStatus.ACTIVE

    def close(self):
        if self._balance != Decimal("0"):
            raise InvalidOperationError("Cannot close account with non-zero balance.")
        self._account_status = AccountStatus.CLOSED

    
    # --- operations ---

    def deposit(self, amount):
        self.account_freezed_or_closed_check()
        amount = validate_amount(amount)
        self._balance += amount

    def withdraw(self, amount):
        self.account_freezed_or_closed_check()
        amount = validate_amount(amount)

        if self.available_balance() < amount:
            raise InsufficientFundsError("Insufficient funds for withdrawal.")

        if amount > self._limit:
            raise InvalidOperationError(f"Withdrawal amount exceeds the account limit of {self._limit}.")

        self._balance -= amount

    def get_account_info(self):
        return {
            "account_number": self.mask_all_but_last(self._account_number, 4),
            "client": self._client.name,
            "phone_number": self.mask_all_but_last(self._client.phone_number, 4),
            "balance": str(self._balance),
            "currency": self._currency.value,
            "status": self._account_status.value
        }
    def get_balance(self):
        return self._balance

    @property
    def currency(self) -> Currency:
        return self._currency

    def available_balance(self) -> Decimal:
        return self._balance
    
    @staticmethod
    def mask_all_but_last(s: str, visible: int = 4) -> str:
        hidden = max(len(s) - visible, 0)
        return "*" * hidden + s[-visible:]
    
    def __str__(self):
        return (
            f"{type(self).__name__}("
            f"{self.mask_all_but_last(self._account_number, 4)}, "
            f"{self._client.name}, "
            f"{self._client.phone_number}, "
            f"{self._balance}, "
            f"{self._currency.value}, "
            f"{self._account_status.value})"
        )

class SavingsAccount(BankAccount):
    def __init__(self, client: Client, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE, currency: Currency = Currency.RUB, interest_rate: Decimal = Decimal("0.01")):
        super().__init__(client, account_number, account_status=account_status, currency=currency)
        self._interest_rate = interest_rate
        self._min_balance = Decimal("1000")  # Minimum balance requirement for savings account

    def validate_interest_rate(self, interest_rate: Decimal):
        if not isinstance(interest_rate, (int, float, Decimal)):
            raise InvalidOperationError("Interest rate must be a number.")
        if interest_rate < 0:
            raise InvalidOperationError("Interest rate cannot be negative.")
        return interest_rate
    
    def apply_monthly_interest(self):
        self.account_freezed_or_closed_check()
        self._balance += self._balance * Decimal(self._interest_rate)

    def set_interest_rate(self, interest_rate: Decimal):
        self._interest_rate = self.validate_interest_rate(interest_rate)

    def set_min_balance(self, min_balance: Decimal):
        if not isinstance(min_balance, (int, float, Decimal)):
            raise InvalidOperationError("Minimum balance must be a number.")
        if min_balance < 0:
            raise InvalidOperationError("Minimum balance cannot be negative.")
        self._min_balance = min_balance

    def min_balance(self):
        return self._min_balance

    def withdraw(self, amount):
        self.account_freezed_or_closed_check()
        amount = validate_amount(amount)

        if self._balance - amount < self._min_balance:
            raise InsufficientFundsError("Cannot withdraw below the minimum balance requirement.")

        if amount > self._limit:
             raise InvalidOperationError(f"Withdrawal amount exceeds the account limit of {self._limit}.")

        self._balance -= amount
        

    def get_account_info(self):
        info = super().get_account_info()
        info["interest_rate"] = self._interest_rate
        info["min_balance"] = str(self._min_balance)
        return info

    def __str__(self):
        return (
            f"{type(self).__name__}("
            f"{self.mask_all_but_last(self._account_number, 4)}, "
            f"{self._client.name}, "
            f"{self._client.phone_number}, "
            f"{self._balance}, "
            f"{self._currency.value}, "
            f"{self._account_status.value}, "
            f"interest_rate={self._interest_rate}, "
            f"min_balance={self._min_balance})"
        )

class PremiumAccount(BankAccount):
    def __init__(self, client: Client, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE, currency: Currency = Currency.RUB, overdraft_limit: Decimal = Decimal("1000")):
        super().__init__(client, account_number, account_status=account_status, currency=currency)
        self._overdraft_limit = self.validate_overdraft_limit(overdraft_limit)
        self._limit = Decimal("5000000")  # Example limit for the account
        self._fee = Decimal("10")  # Operational fee for each transaction

    def validate_overdraft_limit(self, overdraft_limit: Decimal):
        if not isinstance(overdraft_limit, (int, float, Decimal)):
            raise InvalidOperationError("Overdraft limit must be a number.")
        if overdraft_limit < 0:
            raise InvalidOperationError("Overdraft limit cannot be negative.")
        return overdraft_limit
    
    def available_balance(self) -> Decimal:
        return self._balance + self._overdraft_limit
    
    def set_fee(self, fee: Decimal):
        if not isinstance(fee, (int, float, Decimal)):
            raise InvalidOperationError("Fee must be a number.")
        if fee < 0:
            raise InvalidOperationError("Fee cannot be negative.")
        self._fee = fee
    
    def get_account_info(self):
        info = super().get_account_info()
        info["overdraft_limit"] = str(self._overdraft_limit)
        info["limit"] = str(self._limit)
        return info

    def set_overdraft_limit(self, overdraft_limit: Decimal):
        self._overdraft_limit = self.validate_overdraft_limit(overdraft_limit)

    def withdraw(self, amount):
        self.account_freezed_or_closed_check()
        amount = validate_amount(amount)
        if self.available_balance() < amount + self._fee:
            raise InsufficientFundsError("Insufficient funds for withdrawal including fee.")
        if amount > self._limit:
            raise InvalidOperationError(f"Withdrawal amount exceeds the account limit of {self._limit}.")

        self._balance -= amount + self._fee

    def __str__(self):
        return (
            f"{type(self).__name__}("
            f"{self.mask_all_but_last(self._account_number, 4)}, "
            f"{self._client.name}, "
            f"{self._client.phone_number}, "
            f"{self._balance}, "
            f"{self._currency.value}, "
            f"{self._account_status.value}, "
            f"overdraft_limit={self._overdraft_limit})"
        )

class InvestmentAccount(BankAccount):
    def __init__(self, client: Client, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE, currency: Currency = Currency.RUB):
        super().__init__(client, account_number, account_status=account_status, currency=currency)
        # Money invested per asset type. It stays part of _balance (the account's total value),
        # but is not available for withdrawal.
        self._assets: dict[AssetType, Decimal] = {}

    @property
    def invested_balance(self) -> Decimal:
        return sum(self._assets.values(), Decimal("0"))

    def available_balance(self) -> Decimal:
        # withdraw() inherited from BankAccount relies on this, so invested money can't be withdrawn
        return self._balance - self.invested_balance

    def invest(self, asset_type: AssetType, amount):
        self.account_freezed_or_closed_check()
        amount = validate_amount(amount)

        if not isinstance(asset_type, AssetType):
            raise InvalidOperationError(f"Invalid asset type: {asset_type}.")

        if self.available_balance() < amount:
            raise InsufficientFundsError("Insufficient funds for investment.")

        # _balance is not changed: money only moves from free funds to assets
        self._assets[asset_type] = self._assets.get(asset_type, Decimal("0")) + amount

    def get_assets(self):
        return {asset.value: str(amount) for asset, amount in self._assets.items()}

    def withdraw(self, amount):
        return super().withdraw(amount)

    def project_yearly_growth(self, growth_rates: dict[AssetType, Decimal] = DEFAULT_GROWTH_RATES) -> Decimal:
        """Expected portfolio growth in a year. Assets without a rate in growth_rates grow by 0."""
        total_growth = Decimal("0")
        for asset_type, amount in self._assets.items():
            rate = growth_rates.get(asset_type, 0)
            if isinstance(rate, bool) or not isinstance(rate, (int, float, Decimal)):
                raise InvalidOperationError(f"Growth rate for {asset_type.value} must be a number.")
            total_growth += amount * Decimal(str(rate))
        return total_growth

    def close(self):
        if self._assets:
            raise InvalidOperationError("Cannot close investment account with assets.")
        super().close()

    def get_account_info(self):
        info = super().get_account_info()
        info["available_balance"] = str(self.available_balance())
        info["assets"] = self.get_assets()
        return info

    def __str__(self):
        return (
            f"{type(self).__name__}("
            f"{self.mask_all_but_last(self._account_number, 4)}, "
            f"{self._client.name}, "
            f"{self._client.phone_number}, "
            f"{self._balance}, "
            f"{self._currency.value}, "
            f"{self._account_status.value}, "
            f"assets={self.get_assets()})"
        )



@dataclass
class OperationRecord:
    time: datetime
    operation: str
    client_id: str | None
    account_number: str | None = None
    amount: Decimal | None = None
    success: bool = True
    suspicious: bool = False
    reason: str = ""


class Bank:
    LARGE_AMOUNT = Decimal("100000")
    NIGHT_END_HOUR = 5  # operations are forbidden from 00:00 to 05:00

    def __init__(self, now: Callable[[], datetime] = datetime.now):
        self._clients: dict[str, Client] = {}
        self._accounts: dict[str, AbstractAccount] = {}
        self._log: list[OperationRecord] = []
        self._now = now  # replaceable in tests to simulate night time
        self._queue = TransactionQueue(now=now)
        self._processor = TransactionProcessor(self, now=now)

    # --- journal ---

    def _record(self, operation, client_id, account_number=None, amount=None, success=True, reason=""):
        self._log.append(OperationRecord(self._now(), operation, client_id, account_number,
                                         amount, success, suspicious=bool(reason), reason=reason))

    def get_log(self, suspicious_only: bool = False) -> list[OperationRecord]:
        return [r for r in self._log if r.suspicious or not suspicious_only]

    # --- checks ---

    def _check_client(self, client: Client):
        if client.client_id not in self._clients:
            raise InvalidOperationError("Client not found.")
        if client.is_blocked():
            raise InvalidOperationError("Client is blocked")
        if not client.is_authenticated:
            raise InvalidOperationError("Client is not authenticated.")

    def is_night(self) -> bool:
        return self._now().hour < self.NIGHT_END_HOUR

    def _check_not_night(self, operation, client, account_number=None, amount=None):
        if self.is_night():
            self._record(operation, client.client_id, account_number, amount,
                         success=False, reason="operation at night")
            raise InvalidOperationError("Operations are not allowed from 00:00 to 05:00.")

    def _get_account(self, client: Client, account_number: str) -> AbstractAccount:
        account = self._accounts.get(account_number)
        if account is None:
            raise InvalidOperationError("Account not found.")
        if account.client is not client:
            raise InvalidOperationError("Account does not belong to this client.")
        return account

    def find_account(self, account_number: str) -> AbstractAccount | None:
        """Any account of the bank by number, or None if the bank has no such account."""
        return self._accounts.get(account_number)

    # --- clients ---

    def add_client(self, client: Client):
        if client.client_id in self._clients:
            raise InvalidOperationError("Client with this ID already exists.")
        self._clients[client.client_id] = client
        self._record("add_client", client.client_id)

    def authenticate_client(self, client_id: str, password: str) -> bool:
        client = self._clients.get(client_id)
        if client is None:
            self._record("login", client_id, success=False, reason="unknown client id")
            raise InvalidOperationError("Client not found.")
        if client.is_blocked():
            raise InvalidOperationError("Client is blocked")
        if client.check_password(password):
            client.wrong_password_attempts = 0
            client.is_authenticated = True
            self._record("login", client_id)
            return True
        client.wrong_password_attempts += 1
        self._record("login", client_id, success=False, reason="wrong password")
        if client.wrong_password_attempts >= 3:
            client.client_status = ClientStatus.BLOCKED
        return False

    # --- accounts ---

    def open_account(self, client: Client, account: AbstractAccount):
        self._check_client(client)
        self._check_not_night("open_account", client, account.account_number)
        if account.client is not client:
            raise InvalidOperationError("Account does not belong to this client.")
        if account.account_number in self._accounts:
            raise InvalidOperationError("Account with this number already exists.")
        client.add_account_number(account.account_number)  # may raise: bank is not touched yet
        self._accounts[account.account_number] = account
        self._record("open_account", client.client_id, account.account_number)

    def close_account(self, client: Client, account_number: str):
        self._check_client(client)
        self._check_not_night("close_account", client, account_number)
        account = self._get_account(client, account_number)
        if account.is_closed:
            raise AccountClosedError("Account is already closed.")
        account.close()  # raises if balance is not zero
        self._record("close_account", client.client_id, account_number)

    def freeze_account(self, client: Client, account_number: str):
        self._check_client(client)
        self._check_not_night("freeze_account", client, account_number)
        account = self._get_account(client, account_number)
        account.freeze()
        self._record("freeze_account", client.client_id, account_number)

    def unfreeze_account(self, client: Client, account_number: str):
        self._check_client(client)
        self._check_not_night("unfreeze_account", client, account_number)
        account = self._get_account(client, account_number)
        account.unfreeze()
        self._record("unfreeze_account", client.client_id, account_number)

    def search_accounts(self, client_id: str) -> list[AbstractAccount]:
        client = self._clients.get(client_id)
        if client is None:
            raise InvalidOperationError("Client not found.")
        return [self._accounts[n] for n in client.account_numbers]

    # --- reports ---

    def _balance_in_rub(self, account: AbstractAccount) -> Decimal:
        return convert(account.get_balance(), account.currency, Currency.RUB)

    def get_total_balance(self, client: Client | None = None) -> Decimal:
        """Total balance in RUB: of the whole bank, or of one client's accounts if client is given."""
        return sum((self._balance_in_rub(acc) for acc in self._accounts.values()
                    if client is None or acc.client is client), Decimal("0"))

    def get_clients_ranking(self) -> list[tuple[Client, Decimal]]:
        """Clients sorted by total balance of all their accounts in RUB, richest first.
        Clients with equal balance keep the order they were added to the bank."""
        return sorted(((client, self.get_total_balance(client)) for client in self._clients.values()),
                      key=lambda pair: pair[1], reverse=True)

    # --- money operations ---

    def deposit(self, client: Client, account_number: str, amount: Decimal):
        self._check_client(client)
        self._check_not_night("deposit", client, account_number, amount)
        account = self._get_account(client, account_number)
        account.deposit(amount)
        self._record("deposit", client.client_id, account_number, amount,
                     reason="large amount" if amount >= self.LARGE_AMOUNT else "")

    def withdraw(self, client: Client, account_number: str, amount: Decimal):
        self._check_client(client)
        self._check_not_night("withdraw", client, account_number, amount)
        account = self._get_account(client, account_number)
        account.withdraw(amount)
        self._record("withdraw", client.client_id, account_number, amount,
                     reason="large amount" if amount >= self.LARGE_AMOUNT else "")

    # --- transfers: go through the queue and the processor ---

    def transfer(self, client: Client, from_account: str, to_account: str, amount: Decimal, *,
                 external: bool = False, currency: Currency | None = None,
                 priority: int = 0, scheduled_at: datetime | None = None) -> Transaction:
        """Put a transfer into the queue and return it. It is executed by process_transfers().
        currency=None means the currency of the sender's account."""
        self._check_client(client)
        self._check_not_night("transfer", client, from_account, amount)
        sender = self._get_account(client, from_account)
        tx = Transaction(TransactionType.EXTERNAL_TRANSFER if external else TransactionType.TRANSFER,
                         amount, currency or sender.currency, from_account, to_account,
                         priority=priority, scheduled_at=scheduled_at, created_at=self._now())
        self._queue.add(tx)
        return tx

    def cancel_transfer(self, client: Client, tx_id: str) -> Transaction:
        self._check_client(client)
        tx = self._queue.get(tx_id)
        if tx is None:
            raise InvalidOperationError("Transfer is not in the queue.")
        self._get_account(client, tx.sender)  # only the owner of the sender account may cancel
        return self._queue.cancel(tx_id)

    def process_transfers(self) -> list[Transaction]:
        """Execute every transfer that is ready now; returns the finished ones."""
        return self._processor.run(self._queue)

    def pending_transfers(self) -> list[Transaction]:
        return self._queue.pending()

    def get_transfer_log(self, errors_only: bool = False):
        return self._processor.get_log(errors_only)

    


def expect_error(description, action):
    try:
        action()
    except (AccountError, ValueError) as e:
        print(f"  OK, expected error: {description} -> {type(e).__name__}: {e}")
    else:
        print(f"  FAIL, no error: {description}")


def check(description, condition):
    print(f"  {'OK' if condition else 'FAIL'}: {description}")


def main():
    bank = Bank(now=lambda: datetime(2026, 1, 1, 12, 0))  # fixed daytime, so the night ban doesn't interfere

    print("1. Creating clients")
    alice = Client(name="Alice Ivanova", password="alice_pass", DOB="1990-05-10", phone_number="+79001112233", email="alice@example.com")
    bob = Client(name="Bob Smith", password="bob_pass1", DOB="1985-11-20", phone_number="+12025550123", email="bob@example.com")
    bank.add_client(alice)
    bank.add_client(bob)
    print(f"  created {alice.name} ({alice.client_id}) and {bob.name} ({bob.client_id})")

    expect_error("client younger than 18", lambda: Client(name="Kid", password="kid_pass1", DOB="2015-01-01", phone_number="+79000000001", email="kid@example.com"))
    expect_error("birth date in the future", lambda: Client(name="Future", password="future_pass", DOB="2100-01-01", phone_number="+79000000002", email="future@example.com"))
    expect_error("wrong date format", lambda: Client(name="Typo", password="typo_pass1", DOB="10.05.1990", phone_number="+79000000003", email="typo@example.com"))

    print("2. Opening 3 accounts per client (Alice in RUB, Bob in USD)")
    accounts = {}
    for client, password, currency in ((alice, "alice_pass", Currency.RUB), (bob, "bob_pass1", Currency.USD)):
        bank.authenticate_client(client.client_id, password)  # opening accounts requires login
        accounts[client] = [BankAccount(client, currency=currency),
                            SavingsAccount(client, currency=currency),
                            PremiumAccount(client, currency=currency)]
        for account in accounts[client]:
            bank.open_account(client, account)
        client.checkout()  # log out, so the next step runs without authentication
        print(f"  {client.name}: {[str(a) for a in bank.search_accounts(client.client_id)]}")

    alice_acc = accounts[alice][0].account_number
    bob_acc = accounts[bob][0].account_number

    print("3. Freezing without authentication")
    expect_error("Alice freezes without login", lambda: bank.freeze_account(alice, alice_acc))
    expect_error("Bob freezes without login", lambda: bank.freeze_account(bob, bob_acc))

    print("4. Authentication")
    print(f"  Alice, correct password: {bank.authenticate_client(alice.client_id, 'alice_pass')}")
    for attempt in range(1, 4):
        print(f"  Bob, wrong password, attempt {attempt}: {bank.authenticate_client(bob.client_id, 'wrong')}")
    print(f"  Bob is blocked: {bob.is_blocked()}")

    print("5. Actions by the blocked client")
    expect_error("blocked Bob logs in with the correct password", lambda: bank.authenticate_client(bob.client_id, "bob_pass1"))
    expect_error("blocked Bob deposits", lambda: bank.deposit(bob, bob_acc, Decimal("100")))
    expect_error("blocked Bob freezes", lambda: bank.freeze_account(bob, bob_acc))

    print("6. Freezing Alice's account")
    bank.freeze_account(alice, alice_acc)
    print(f"  {accounts[alice][0]}")

    print("7. Actions with the frozen account")
    expect_error("deposit to a frozen account", lambda: bank.deposit(alice, alice_acc, Decimal("500")))
    expect_error("withdraw from a frozen account", lambda: bank.withdraw(alice, alice_acc, Decimal("100")))

    print("8. Unfreezing and operations")
    bank.unfreeze_account(alice, alice_acc)
    bank.deposit(alice, alice_acc, Decimal("500"))
    bank.withdraw(alice, alice_acc, Decimal("200"))
    print(f"  {accounts[alice][0]}")

    print("9. Journal: suspicious records")
    for r in bank.get_log(suspicious_only=True):
        print(f"  {r.time:%H:%M} {r.operation} client={r.client_id} reason={r.reason}")
    print(f"  total records in the journal: {len(bank.get_log())}")
    print(f"  total bank balance: {bank.get_total_balance()} RUB")

    print("10. Amount normalization")
    acc = accounts[alice][1]  # Alice's savings account
    acc.deposit(0.1)
    acc.deposit(0.2)
    check("float deposits are stored as exact Decimal (0.1 + 0.2 = 0.3)",
          acc.get_balance() == Decimal("0.3") and isinstance(acc.get_balance(), Decimal))
    expect_error("deposit a string", lambda: acc.deposit("100"))
    expect_error("deposit a negative amount", lambda: acc.deposit(-5))

    print("11. Investment account")
    inv = InvestmentAccount(alice)
    bank.open_account(alice, inv)
    bank.deposit(alice, inv.account_number, Decimal("10000"))
    total_before = bank.get_total_balance()
    inv.invest(AssetType.STOCK, 3000.5)  # float is accepted and normalized to Decimal
    inv.invest(AssetType.BOND, Decimal("2000"))
    print(f"  {inv}, available: {inv.available_balance()}")
    check("invest does not change the account balance", inv.get_balance() == Decimal("10000"))
    check("invest reduces the available balance", inv.available_balance() == Decimal("4999.5"))
    check("bank total balance is unchanged after invest", bank.get_total_balance() == total_before)
    # 3000.5 * 0.10 + 2000 * 0.04 = 300.05 + 80 = 380.05
    check("yearly growth with default rates = 380.05",
          inv.project_yearly_growth(DEFAULT_GROWTH_RATES) == Decimal("380.05"))
    check("asset without a rate grows by 0",
          inv.project_yearly_growth({AssetType.STOCK: Decimal("0.10")}) == Decimal("300.05"))
    expect_error("invest into unknown asset type", lambda: inv.invest("gold", Decimal("100")))
    expect_error("invest more than available", lambda: inv.invest(AssetType.ETF, Decimal("5000")))
    expect_error("withdraw invested money", lambda: bank.withdraw(alice, inv.account_number, Decimal("6000")))
    expect_error("close account with assets", lambda: inv.close())

    print("12. Night ban for freezing")
    night_bank = Bank(now=lambda: datetime(2026, 1, 1, 3, 0))
    night_bank._clients[alice.client_id] = alice
    night_bank._accounts[alice_acc] = accounts[alice][0]
    expect_error("freeze account at 03:00", lambda: night_bank.freeze_account(alice, alice_acc))
    check("night attempt is logged as suspicious",
          night_bank.get_log(suspicious_only=True)[-1].operation == "freeze_account")

    print("13. Clients ranking by total balance in RUB")
    ranking = bank.get_clients_ranking()
    for place, (client, total) in enumerate(ranking, start=1):
        print(f"  {place}. {client.name}: {total} RUB")
    check("richest client is first", [c for c, _ in ranking] == [alice, bob])
    check("client total = sum of their accounts", ranking[0][1] == bank.get_total_balance(alice))


    print("14. Transfer queue: 5 good, 3 rejected at once, 2 retried")
    # a fresh bank and clients: Alice from the sections above is already blocked
    clock = [datetime(2026, 1, 1, 12, 0)]  # moved by hand to reach postponed transfers
    tx_bank = Bank(now=lambda: clock[0])
    alice = Client(name="Alice Ivanova", password="alice_pass", DOB="1990-05-10", phone_number="+79001112233", email="alice@example.com")
    bob = Client(name="Bob Smith", password="bob_pass1", DOB="1985-11-20", phone_number="+12025550123", email="bob@example.com")
    for client, password in ((alice, "alice_pass"), (bob, "bob_pass1")):
        tx_bank.add_client(client)
        tx_bank.authenticate_client(client.client_id, password)

    a_rub, a_usd = BankAccount(alice), BankAccount(alice, currency=Currency.USD)
    a_frozen, a_closed = BankAccount(alice), BankAccount(alice)
    b_rub, b_premium = BankAccount(bob), PremiumAccount(bob)
    for client, account in ((alice, a_rub), (alice, a_usd), (alice, a_frozen), (alice, a_closed),
                            (bob, b_rub), (bob, b_premium)):
        tx_bank.open_account(client, account)
    tx_bank.deposit(alice, a_rub.account_number, 10000)
    tx_bank.freeze_account(alice, a_frozen.account_number)
    tx_bank.close_account(alice, a_closed.account_number)

    A, B = a_rub.account_number, b_rub.account_number
    transfers = {
        # good
        "RUB -> RUB": tx_bank.transfer(alice, A, B, 1000),
        "RUB -> USD": tx_bank.transfer(alice, A, a_usd.account_number, 900),
        "external, fee": tx_bank.transfer(alice, A, "EXT-0001", 2000, external=True),
        "priority 10": tx_bank.transfer(alice, A, B, 300, priority=10),
        "premium into overdraft": tx_bank.transfer(bob, b_premium.account_number, B, 500),
        # rejected at once
        "recipient does not exist": tx_bank.transfer(alice, A, "NO-SUCH-ACCOUNT", 100),
        "recipient is closed": tx_bank.transfer(alice, A, a_closed.account_number, 100),
        "sender is closed": tx_bank.transfer(alice, a_closed.account_number, B, 100),
        # retried
        "not enough money": tx_bank.transfer(alice, A, B, 50000),
        "recipient is frozen": tx_bank.transfer(alice, A, a_frozen.account_number, 100),
    }
    label = {tx.id: name for name, tx in transfers.items()}

    round_number = 1
    while True:
        finished = tx_bank.process_transfers()
        left = tx_bank.pending_transfers()
        print(f"  round {round_number} at {clock[0]:%H:%M}: finished {len(finished)}, left in queue {len(left)}")
        if round_number == 1:
            tx_bank.unfreeze_account(alice, a_frozen.account_number)  # so the frozen-recipient transfer succeeds on retry
        if not left:
            break
        clock[0] = min(tx.scheduled_at for tx in left)  # jump to the next postponed transfer
        round_number += 1

    print("  Final statuses:")
    for name, tx in transfers.items():
        reason = f" [{tx.failure_reason}]" if tx.failure_reason else ""
        print(f"    {tx.status.value:9} attempts={tx.attempts}  {name}{reason}")

    print("  Processing log:")
    for entry in tx_bank.get_transfer_log():
        reason = f" - {entry.reason}" if entry.reason else ""
        print(f"    {entry.time:%H:%M}  {entry.event:9} attempt {entry.attempt}  {label[entry.tx_id]}{reason}")

    statuses = [tx.status for tx in transfers.values()]
    check("6 completed (5 good + frozen one after retry)", statuses.count(TransactionStatus.COMPLETED) == 6)
    check("4 failed (3 at once + not enough money after retries)", statuses.count(TransactionStatus.FAILED) == 4)
    check("priority transfer was processed first", tx_bank.get_transfer_log()[0].tx_id == transfers["priority 10"].id)
    check("RUB -> USD converted: 900 / 90 = 10 USD", a_usd.get_balance() == 10)
    check("external fee is 50 RUB minimum", transfers["external, fee"].fee == 50)
    check("sender paid: 10000 - 1000 - 900 - 2050 - 300 - 100 = 5650", a_rub.get_balance() == 5650)
    check("premium went into the red (500 + own fee 10)", b_premium.get_balance() == -510)

    print("15. Transfers and client blocking")
    expect_error("transfer from someone else's account", lambda: tx_bank.transfer(bob, A, B, 10))
    queued = tx_bank.transfer(alice, A, B, 10, scheduled_at=clock[0] + timedelta(hours=1))
    alice.client_status = ClientStatus.BLOCKED  # blocked while the transfer waits in the queue
    expect_error("blocked client creates a transfer", lambda: tx_bank.transfer(alice, A, B, 10))
    clock[0] += timedelta(hours=1)
    tx_bank.process_transfers()
    check("transfer queued before the block fails at execution", queued.status is TransactionStatus.FAILED)
    check("money stayed on the account", a_rub.get_balance() == 5650)

if __name__ == "__main__":
    main()