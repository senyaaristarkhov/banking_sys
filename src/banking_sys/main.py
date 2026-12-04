from decimal import Decimal
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable
from enum import Enum
from dataclasses import dataclass
from models import Transaction, TransactionQueue, TransactionProcessor, TransactionStatus, TransactionType
from utils import AccountError, InvalidOperationError, InsufficientFundsError, AccountFrozenError, AccountClosedError, Client, Currency, AccountStatus, AssetType, ClientStatus, AbstractAccount, DEFAULT_GROWTH_RATES, validate_amount, convert, to_asset_type, is_night, AuditEvent, AuditLog, ImportanceLevels, RiskLevel, AuditReport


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

    def _restore_balance(self, balance: Decimal):
        """Compensation only: put the balance back to a snapshot taken before a failed transfer.
        Bypasses status checks on purpose: a rollback must succeed even if the account
        was frozen in between. Not for regular operations."""
        self._balance = balance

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

    def invest(self, asset_type: AssetType | str, amount):
        self.account_freezed_or_closed_check()
        amount = validate_amount(amount)
        asset_type = to_asset_type(asset_type)

        if self.available_balance() < amount:
            raise InsufficientFundsError("Insufficient funds for investment.")

        # _balance is not changed: money only moves from free funds to assets
        self._assets[asset_type] = self._assets.get(asset_type, Decimal("0")) + amount

    def get_assets(self):
        return {asset.value: str(amount) for asset, amount in self._assets.items()}

    def withdraw(self, amount):
        return super().withdraw(amount)

    def project_yearly_growth(self, growth_rates: dict[AssetType | str, Decimal] = DEFAULT_GROWTH_RATES) -> Decimal:
        """Expected portfolio growth in a year.
        Keys may be AssetType or official names ("stocks", "bonds", "etf"); an unknown key is an error.
        Assets without a rate in growth_rates grow by 0."""
        # normalize all keys first, so that "stocks" and AssetType.STOCK can't both be counted
        rates: dict[AssetType, Decimal] = {}
        for key, rate in growth_rates.items():
            asset_type = to_asset_type(key)
            if asset_type in rates:
                raise InvalidOperationError(f"Growth rate for {asset_type.value} is given twice.")
            if isinstance(rate, bool) or not isinstance(rate, (int, float, Decimal)):
                raise InvalidOperationError(f"Growth rate for {asset_type.value} must be a number.")
            rates[asset_type] = Decimal(str(rate))

        total_growth = Decimal("0")
        for asset_type, rate in rates.items():
            total_growth += self._assets.get(asset_type, Decimal("0")) * rate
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


class Bank:
    LARGE_AMOUNT = Decimal("100000")

    def __init__(self, now: Callable[[], datetime] = datetime.now, audit_path: str | Path | None = None):
        """audit_path: JSON Lines file the journal is saved to as well; None keeps it in memory only."""
        self._clients: dict[str, Client] = {}
        self._accounts: dict[str, AbstractAccount] = {}
        self._log = AuditLog(audit_path)  # one journal for the bank and the transfer processor
        self._now = now  # replaceable in tests to simulate night time
        self._queue = TransactionQueue(now=now)
        self._processor = TransactionProcessor(self, now=now, audit=self._log)

    # --- journal ---

    def _record(self, operation, client_id, account_number=None, amount=None, success=True, reason="", *,
                level=None, counterparty_account=None, currency=None, tx_id=None, balance_after=None):
        """A record with a reason is suspicious (WARNING), a plain one is INFO, unless level is given.
        The time comes from the bank's clock, so tests can move it."""
        if level is None:
            level = ImportanceLevels.WARNING if reason else ImportanceLevels.INFO
        self._log.log(operation, level, message=reason, client_id=client_id,
                      account_number=account_number, counterparty_account=counterparty_account,
                      amount=amount, currency=currency, tx_id=tx_id, success=success,
                      balance_after=balance_after, timestamp=self._now())

    @property
    def audit_log(self) -> AuditLog:
        return self._log

    def get_log(self, suspicious_only: bool = False) -> list[AuditEvent]:
        """All events, or only suspicious ones (WARNING and above)."""
        if suspicious_only:
            return self._log.filter_by_level(ImportanceLevels.WARNING)
        return list(self._log.events)

    # --- checks ---

    def _check_client(self, client: Client):
        if client.client_id not in self._clients:
            raise InvalidOperationError("Client not found.")
        if client.is_blocked():
            raise InvalidOperationError("Client is blocked")
        if not client.is_authenticated:
            raise InvalidOperationError("Client is not authenticated.")

    def is_night(self) -> bool:
        return is_night(self._now())

    def _check_not_night(self, operation, client, account_number=None, amount=None, *, counterparty_account=None):
        if self.is_night():
            # "_rejected": refused before anything was done, e.g. TRANSFER_REJECTED for a transfer
            # that never got into the queue
            self._record(f"{operation}_rejected", client.client_id, account_number, amount,
                         success=False, reason="operation at night", counterparty_account=counterparty_account)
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

    def register_client(self, name: str, password: str, DOB: str, phone_number: str, email: str) -> Client:
        """Create a client and add it to the bank in one step; returns the new client."""
        client = Client(name=name, password=password, DOB=DOB, phone_number=phone_number, email=email)
        self.add_client(client)
        return client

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
            self._record("client_blocked", client_id, reason="3 wrong passwords in a row",
                         level=ImportanceLevels.CRITICAL)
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
        # the starting point of the account's balance history
        self._record("open_account", client.client_id, account.account_number,
                     balance_after=account.get_balance())

    def create_account(self, client: Client, account_type: type[BankAccount] = BankAccount, *,
                       currency: Currency = Currency.RUB, **options) -> BankAccount:
        """Create an account of the given type for the client and open it in the bank; returns the account.
        options go to the account's constructor (e.g. interest_rate, overdraft_limit)."""
        account = account_type(client, currency=currency, **options)
        self.open_account(client, account)  # all the checks (client, night ban) are made here
        return account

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
                     reason="large amount" if amount >= self.LARGE_AMOUNT else "",
                     balance_after=account.get_balance())

    def withdraw(self, client: Client, account_number: str, amount: Decimal):
        self._check_client(client)
        self._check_not_night("withdraw", client, account_number, amount)
        account = self._get_account(client, account_number)
        account.withdraw(amount)
        # balance_after includes the account's own fee (premium), which amount doesn't show
        self._record("withdraw", client.client_id, account_number, amount,
                     reason="large amount" if amount >= self.LARGE_AMOUNT else "",
                     balance_after=account.get_balance())

    # --- transfers: go through the queue and the processor ---

    def transfer(self, client: Client, from_account: str, to_account: str, amount: Decimal, *,
                 external: bool = False, currency: Currency | None = None,
                 priority: int = 0, scheduled_at: datetime | None = None) -> Transaction:
        """Put a transfer into the queue and return it. It is executed by process_transfers().
        currency=None means the currency of the sender's account."""
        self._check_client(client)
        self._check_not_night("transfer", client, from_account, amount, counterparty_account=to_account)
        sender = self._get_account(client, from_account)
        tx = Transaction(TransactionType.EXTERNAL_TRANSFER if external else TransactionType.TRANSFER,
                         amount, currency or sender.currency, from_account, to_account,
                         priority=priority, scheduled_at=scheduled_at, created_at=self._now())
        self._queue.add(tx)
        self._record("transfer_created", client.client_id, from_account, tx.amount,
                     counterparty_account=to_account, currency=tx.currency, tx_id=tx.id)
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

    def get_transfer_log(self, errors_only: bool = False) -> list[AuditEvent]:
        """Every transfer event; errors_only: only the unsuccessful ones."""
        return [e for e in self._log.filter_by_action("TRANSFER") if not errors_only or not e.success]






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
    clock = [datetime(2026, 1, 1, 10, 0)]  # moved by hand: risk rules depend on time
    bank = Bank(now=lambda: clock[0])

    alice = Client(name="Alice Ivanova", password="alice_pass", DOB="1990-05-10", phone_number="+79001112233", email="alice@example.com")
    bob = Client(name="Bob Smith", password="bob_pass1", DOB="1985-11-20", phone_number="+12025550123", email="bob@example.com")
    for client, password in ((alice, "alice_pass"), (bob, "bob_pass1")):
        bank.add_client(client)
        bank.authenticate_client(client.client_id, password)
    # opened a day before the transfers, so they are not "new" accounts
    a_main, a_empty, b_main = BankAccount(alice), BankAccount(alice), BankAccount(bob)
    for client, account in ((alice, a_main), (alice, a_empty), (bob, b_main)):
        bank.open_account(client, account)
    bank.deposit(alice, a_main.account_number, 500000)
    bank.deposit(bob, b_main.account_number, 10000)
    A, B = a_main.account_number, b_main.account_number

    def last_event(tx):
        return [e for e in bank.get_transfer_log() if e.tx_id == tx.id][-1]

    def risk_of(tx):
        e = last_event(tx)
        return e.risk_level, e.risk_reasons

    print("1. Normal transfers")
    clock[0] = datetime(2026, 1, 2, 12, 0)
    normal = [bank.transfer(alice, A, B, 1000), bank.transfer(alice, A, B, 2000), bank.transfer(bob, B, A, 300)]
    bank.process_transfers()
    check("completed with risk LOW", all(tx.status is TransactionStatus.COMPLETED
                                         and risk_of(tx) == (RiskLevel.LOW, ()) for tx in normal))

    print("2. Large amount")
    clock[0] = datetime(2026, 1, 2, 14, 0)
    large = bank.transfer(alice, A, B, 150000)
    bank.process_transfers()
    check("completed with risk MEDIUM: large amount",
          large.status is TransactionStatus.COMPLETED and risk_of(large) == (RiskLevel.MEDIUM, ("large amount",)))

    print("3. Frequent transfers: more than 5 within an hour")
    clock[0] = datetime(2026, 1, 2, 16, 0)
    burst = [bank.transfer(bob, B, A, 10) for _ in range(6)]
    bank.process_transfers()
    check("completed with risk MEDIUM: frequent transfers",
          all(tx.status is TransactionStatus.COMPLETED
              and risk_of(tx) == (RiskLevel.MEDIUM, ("frequent transfers",)) for tx in burst))

    print("4. Transfer to an account opened less than a day ago")
    clock[0] = datetime(2026, 1, 2, 18, 0)
    b_new = BankAccount(bob)
    bank.open_account(bob, b_new)
    to_new = bank.transfer(alice, A, b_new.account_number, 500)
    bank.process_transfers()
    check("completed with risk MEDIUM: new recipient account",
          to_new.status is TransactionStatus.COMPLETED
          and risk_of(to_new) == (RiskLevel.MEDIUM, ("new recipient account",)))

    print("5. Transfer after a night attempt")
    clock[0] = datetime(2026, 1, 3, 3, 0)
    expect_error("transfer at 03:00", lambda: bank.transfer(bob, B, A, 100))
    clock[0] = datetime(2026, 1, 3, 6, 0)
    after_night = bank.transfer(bob, B, A, 100)
    bank.process_transfers()
    check("completed with risk MEDIUM: night attempts",
          after_night.status is TransactionStatus.COMPLETED
          and risk_of(after_night) == (RiskLevel.MEDIUM, ("night attempts",)))

    print("6. Two rules at once: risk HIGH, the transfer is blocked")
    clock[0] = datetime(2026, 1, 3, 8, 0)
    balances_before = (a_main.get_balance(), b_main.get_balance(), b_new.get_balance())
    blocked_new = bank.transfer(alice, A, b_new.account_number, 200000)
    blocked_night = bank.transfer(bob, B, A, 120000)
    bank.process_transfers()
    for tx, reasons in ((blocked_new, ("large amount", "new recipient account")),
                        (blocked_night, ("large amount", "night attempts"))):
        check(f"blocked: {' + '.join(reasons)}",
              tx.status is TransactionStatus.FAILED and last_event(tx).action == "TRANSFER_BLOCKED"
              and risk_of(tx) == (RiskLevel.HIGH, reasons))
        check("  not retried", tx.attempts == 1 and tx not in bank.pending_transfers())
    check("blocked transfers moved no money",
          (a_main.get_balance(), b_main.get_balance(), b_new.get_balance()) == balances_before)

    print("7. Errors for the statistics")
    clock[0] = datetime(2026, 1, 3, 10, 0)
    bank.authenticate_client(bob.client_id, "wrong")
    lost = bank.transfer(alice, A, "NO-SUCH-ACCOUNT", 100)
    no_money = bank.transfer(alice, a_empty.account_number, B, 100)  # postponed twice, then fails
    bank.process_transfers()
    while bank.pending_transfers():
        clock[0] = min(tx.scheduled_at for tx in bank.pending_transfers())
        bank.process_transfers()
    check("unknown recipient fails at once", lost.status is TransactionStatus.FAILED and lost.attempts == 1)
    check("not enough money fails after 3 attempts",
          no_money.status is TransactionStatus.FAILED and no_money.attempts == 3)

    report = AuditReport(bank.audit_log)

    print("8. Report: suspicious operations (WARNING and above)")
    suspicious = report.suspicious_operations()
    for r in suspicious:
        risk = f" risk={r['risk']}{r['risk_reasons']}" if r["risk"] else ""
        print(f"  {r['time']:%m-%d %H:%M} {r['level']:<8} {r['action']:<18} {'OK' if r['success'] else 'FAIL':<4} "
              f"client={r['client_id']} amount={r['amount']}{risk} {r['message']}")
    ids = {r["tx_id"] for r in suspicious}
    check("only WARNING and above", all(r["level"] in ("WARNING", "CRITICAL") for r in suspicious))
    check("risky and blocked transfers are in the report",
          {large.id, to_new.id, after_night.id, blocked_new.id, blocked_night.id} | {tx.id for tx in burst} <= ids)
    check("normal transfers are not in the report", not ids & {tx.id for tx in normal})

    print("9. Report: risk profile of Bob")
    profile = report.client_risk_profile(bob.client_id)
    for key, value in profile.items():
        if key != "suspicious_operations":
            print(f"  {key}: {value}")
    check("9 transfers: 1 LOW, 7 MEDIUM, 1 HIGH",
          profile["transfers"] == 9 and profile["risk_counts"] == {"LOW": 1, "MEDIUM": 7, "HIGH": 1})
    check("overall risk is HIGH (the worst transfer)", profile["risk_level"] == "HIGH")
    check("rules: frequent x6, night x2, large x1",
          profile["rules"] == {"frequent transfers": 6, "night attempts": 2, "large amount": 1})
    check("1 blocked transfer, 1 failed login, 1 night attempt",
          (profile["blocked_transfers"], profile["failed_logins"], profile["night_attempts"]) == (1, 1, 1))
    check("suspicious operations are only Bob's",
          all(r["client_id"] == bob.client_id for r in profile["suspicious_operations"]))

    print("10. Report: error statistics")
    stats = report.error_stats()
    print(f"  events: {stats['events_total']}, errors: {stats['errors_total']} (share {stats['error_share']})")
    for r in stats["errors"]:
        print(f"  {r['count']:>3}  {r['share']:<6} {r['action']:<18} {r['error']}")
    check("8 errors: night attempt, 2 blocked, wrong password, unknown recipient, 2 postponed, gave up",
          stats["errors_total"] == 8 == sum(r["count"] for r in stats["errors"]))
    check("postponed transfers are counted",
          any(r["action"] == "TRANSFER_POSTPONED" and r["count"] == 2 for r in stats["errors"]))


if __name__ == "__main__":
    main()