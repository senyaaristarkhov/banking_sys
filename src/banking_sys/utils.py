from enum import Enum
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import uuid
from datetime import datetime

# Status of the account

class ClientStatus(Enum):
    ACTIVE = "active"
    BLOCKED = "blocked"


class AccountStatus(Enum):
    ACTIVE = "active"
    CLOSED = "closed"
    FROZEN = "frozen"

# Curency types
class Currency(Enum):
    RUB = "RUB"
    USD = "USD"
    EUR = "EUR"
    KZT = "KZT"
    CNY = "CNY"

# Assets types
class AssetType(Enum):
    STOCK = "stock"
    BOND = "bond"
    ETF = "etf"


# Default expected yearly growth rates for assets
DEFAULT_GROWTH_RATES: dict[AssetType, Decimal] = {
    AssetType.STOCK: Decimal("0.10"),
    AssetType.BOND: Decimal("0.04"),
    AssetType.ETF: Decimal("0.07"),
}

# fixed example rates: 1 unit of currency = N rubles
RATES_TO_RUB: dict[Currency, Decimal] = {
    Currency.RUB: Decimal("1"),
    Currency.USD: Decimal("90"),
    Currency.EUR: Decimal("100"),
    Currency.KZT: Decimal("0.18"),
    Currency.CNY: Decimal("12.5"),
}


CENT = Decimal("0.01")


def to_cents(value: Decimal) -> Decimal:
    """Round a money amount to kopecks / cents."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def convert(amount: Decimal, from_currency: Currency, to_currency: Currency) -> Decimal:
    """Convert through RUB by the fixed rates, rounded to cents."""
    return to_cents(amount * RATES_TO_RUB[from_currency] / RATES_TO_RUB[to_currency])


# Domein exceptions
class AccountError(Exception):
    """Raised when an operation is attempted on a frozen account."""
    pass

class AccountFrozenError(AccountError):
    """Raised when an operation is attempted on a frozen account."""
    pass

class AccountClosedError(AccountError):
    """Raised when an operation is attempted on a closed account."""
    pass

class InvalidOperationError(AccountError):
    """Raised when an invalid operation is attempted on the account."""
    pass

class InsufficientFundsError(AccountError):
    """Raised when there are insufficient funds for a withdrawal."""
    pass


def validate_amount(amount) -> Decimal:
    """Validates a money amount and returns it normalized to Decimal.
    Shared by accounts and transactions so the rule lives in one place."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float, Decimal)):
        raise InvalidOperationError("Amount must be a number.")
    amount = Decimal(str(amount))  # str() avoids float artifacts like 0.1000000000000000055
    if not amount.is_finite():
        raise InvalidOperationError("Amount must be a finite number.")
    if amount <= 0:
        raise InvalidOperationError("Amount must be positive.")
    return amount



class Client:
    def __init__(self, name: str, password: str, DOB: str, phone_number: str, email: str):
        if self.calculate_age(DOB) < 18:
            raise InvalidOperationError("Client must be at least 18 years old.")
        self.name: str = name
        self._password: str = password
        self.client_id : str = str(uuid.uuid4().hex[:8].upper())
        self._account_numbers: list[str] = []
        self.phone_number: str = phone_number
        self.email: str = email
        self.DOB: str = DOB
        self.wrong_password_attempts: int = 0
        self.is_authenticated = False
        self.client_status: ClientStatus = ClientStatus.ACTIVE

    def is_blocked(self) -> bool:
        return self.client_status == ClientStatus.BLOCKED

    @property
    def account_numbers(self) -> tuple[str, ...]:
        return tuple(self._account_numbers)

    def calculate_age(self, dob: str) -> int:
        birth_date = datetime.strptime(dob, "%Y-%m-%d")
        today = datetime.today()
        age = today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))
        return age

    def set_password(self, password: str):
        if len(password) < 8:
            raise InvalidOperationError("Password must be at least 8 characters long.")
        self._password = password

    def check_password(self, password: str) -> bool:
        if self._password == password:
            return True
        else:
            return False
        
    def checkout(self):
        self.is_authenticated = False  # log out

    def add_account_number(self, account_number: str):
        if not isinstance(account_number, str) or len(account_number) != 8:
            raise InvalidOperationError("Account number must be an 8-character string.")
        if self.client_status != ClientStatus.ACTIVE:
            raise InvalidOperationError("Account is inactive or blocked")
        if account_number not in self._account_numbers:
            self._account_numbers.append(account_number)
        else:
            raise InvalidOperationError("Account number already exists for this client.")

    def remove_account_number(self, account_number: str):
        if self.client_status != ClientStatus.ACTIVE:
            raise InvalidOperationError("Account is inactive or blocked") 
        if account_number in self._account_numbers:
            self._account_numbers.remove(account_number)
        else:
            raise InvalidOperationError("Account number does not exist for this client.")

class AbstractAccount(ABC):
    def __init__(self, client: Client, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE):
        if account_number is None:
            account_number = self.gen_account_number()
        self._account_number = self.validate_account_number(account_number)
        self._client = self.validate_account_holder(client)
        self._balance = Decimal("0")
        self._account_status = self.validate_account_status(account_status)
    # --- validatores --- 
    def validate_account_number(self, account_number):
        if not isinstance(account_number, str):
            raise InvalidOperationError("Account number must be an 8-character string.")
        return account_number

    @staticmethod
    def gen_account_number() -> str:
        return uuid.uuid4().hex[:8].upper()

    @property
    def account_number(self) -> str:
        return self._account_number

    @property
    def client(self) -> Client:
        return self._client

    def validate_account_holder(self, client: Client):
        if client is None:
            raise InvalidOperationError("Account holder cannot be empty.")
        if not isinstance(client, Client):
            raise InvalidOperationError("Account holder must be a Client instance.")
        return client

    def validate_account_status(self, account_status):
        if not isinstance(account_status, AccountStatus):
            raise InvalidOperationError("Account status must be an instance of AccountStatus Enum.")
        return account_status

    

    @abstractmethod
    def deposit(self, amount): ...

    @abstractmethod
    def withdraw(self, amount): ...

    @abstractmethod
    def get_account_info(self): ...

