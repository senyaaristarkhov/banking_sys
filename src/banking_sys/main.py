from decimal import Decimal
from datetime import datetime
from typing import Callable
from enum import Enum
from dataclasses import dataclass
from utils import AccountError, InvalidOperationError, InsufficientFundsError, AccountFrozenError, AccountClosedError, Client, Currency, AccountStatus, AssetType, ClientStatus, AbstractAccount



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

    def amount_is_positive_check(self, amount: Decimal):
        if not isinstance(amount, (int, float, Decimal)):
            raise InvalidOperationError("Amount must be a number.")
        if amount <= 0:
            raise InvalidOperationError("Amount cannot be negative.")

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
        self.amount_is_positive_check(amount)
        self._balance += Decimal(amount)

    def withdraw(self, amount):
        self.account_freezed_or_closed_check()
        self.amount_is_positive_check(amount)

        if self.available_balance() < Decimal(amount):
            raise InsufficientFundsError("Insufficient funds for withdrawal.")
        
        if Decimal(amount) > self._limit:
            raise InvalidOperationError(f"Withdrawal amount exceeds the account limit of {self._limit}.")
        
        self._balance -= Decimal(amount)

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
        self.amount_is_positive_check(amount)
        
        if self._balance - Decimal(amount) < self._min_balance:
            raise InsufficientFundsError("Cannot withdraw below the minimum balance requirement.")
    
        if Decimal(amount) > self._limit:
             raise InvalidOperationError(f"Withdrawal amount exceeds the account limit of {self._limit}.")
                
        self._balance -= Decimal(amount)
        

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
        self.amount_is_positive_check(amount)
        if self.available_balance() < Decimal(amount) + self._fee:
            raise InsufficientFundsError("Insufficient funds for withdrawal including fee.")
        if Decimal(amount) > self._limit:
            raise InvalidOperationError(f"Withdrawal amount exceeds the account limit of {self._limit}.")
        
        self._balance -= Decimal(amount) + self._fee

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
        # Dictionary to hold assets and their quantities
        self._assets = {}
        self._growth_rates = {AssetType.STOCK: Decimal("0.10"),
                        AssetType.BOND: Decimal("0.04"),
                        AssetType.ETF: Decimal("0.07"),}  

    def invest(self, asset_type: AssetType, amount: Decimal):
        self.account_freezed_or_closed_check()
        self.amount_is_positive_check(amount)
        
        if self.available_balance() < amount:
            raise InsufficientFundsError("Insufficient funds for investment.")
        
        if asset_type not in self._growth_rates:
            raise InvalidOperationError(f"Invalid asset type: {asset_type}.")
        
        self._balance -= amount

        if asset_type in self._assets:
            self._assets[asset_type] += amount
        else:
            self._assets[asset_type] = amount

    def get_assets(self):
        return {asset.value: str(amount) for asset, amount in self._assets.items()}

    def project_yearly_growth(self):
        projected_assets = {}
        for asset_type, amount in self._assets.items():
            growth_rate = self._growth_rates.get(asset_type, 0)
            projected_amount = amount * ((1 + growth_rate))
            projected_assets[asset_type.value] = str(projected_amount)
        return projected_assets
    

    def get_account_info(self):
        info = super().get_account_info()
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
    RATES_TO_RUB = {  # fixed example rates: 1 unit of currency = N rubles
        Currency.RUB: Decimal("1"),
        Currency.USD: Decimal("90"),
        Currency.EUR: Decimal("100"),
        Currency.KZT: Decimal("0.18"),
        Currency.CNY: Decimal("12.5"),
    }

    def __init__(self, now: Callable[[], datetime] = datetime.now):
        self._clients: dict[str, Client] = {}
        self._accounts: dict[str, AbstractAccount] = {}
        self._log: list[OperationRecord] = []
        self._now = now  # replaceable in tests to simulate night time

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

    def _check_not_night(self, operation, client, account_number=None, amount=None):
        if self._now().hour < self.NIGHT_END_HOUR:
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
        # allowed at night: a client must be able to freeze a stolen account any time
        self._check_client(client)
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

    def get_total_balance(self) -> Decimal:
        return sum((acc.get_balance() * self.RATES_TO_RUB[acc.currency]
                    for acc in self._accounts.values()), Decimal("0"))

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


def expect_error(description, action):
    try:
        action()
    except (AccountError, ValueError) as e:
        print(f"  OK, expected error: {description} -> {type(e).__name__}: {e}")
    else:
        print(f"  FAIL, no error: {description}")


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


if __name__ == "__main__":
    main()