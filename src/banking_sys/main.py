from abc import ABC, abstractmethod
from decimal import Decimal
from enum import Enum
import uuid
from attr import dataclass


# Status of the account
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

@dataclass(frozen=True)
class Owner:
    name: str
    phone_number: str

class AbstractAccount(ABC):
    def __init__(self, owner: Owner, account_number: str | None, account_status: AccountStatus = AccountStatus.ACTIVE):
        self._account_number = self.validate_account_number(account_number)
        self._owner = self.validate_account_holder(owner)
        self._balance = Decimal("0")
        self._account_status = account_status
    # --- validatores --- 
    def validate_account_number(self, account_number):
        if account_number is None:
            return None
        if not isinstance(account_number, str) or len(account_number) != 8:
            raise ValueError("Account number must be an 8-character string.")
        return account_number

    def validate_account_holder(self, owner: Owner):
        if owner is None:
            raise ValueError("Account holder cannot be empty.")
        if not isinstance(owner, Owner):
            raise TypeError("Account holder must be an Owner instance.")
        return owner
    

    @abstractmethod
    def deposit(self, amount): ...

    @abstractmethod
    def withdraw(self, amount): ...

    @abstractmethod
    def get_account_info(self): ...


class BankAccount(AbstractAccount):
    def __init__(self, owner: Owner, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE, currency: Currency = Currency.RUB):
        super().__init__(owner, account_number, account_status=account_status)
        self._currency = currency
        if account_number is None:
            self._account_number = self.gen_uuid()

    @staticmethod
    def gen_uuid() -> str:
        return uuid.uuid4().hex[:8].upper() 

    # --- логические статусы ---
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

    def deposit(self, amount, currency):
        if self.is_frozen:
            raise AccountFrozenError("Cannot deposit to a frozen account.")
        if self.is_closed:
            raise AccountClosedError("Cannot deposit to a closed account.")
        if amount <= 0:
            raise InvalidOperationError("Deposit amount must be positive.")
        if currency != self._currency:
            raise InvalidOperationError(f"Deposit currency {currency} does not match account currency {self._currency}.")
        self._balance += Decimal(amount)

    def withdraw(self, amount, currency):
        if self.is_frozen:
            raise AccountFrozenError("Cannot withdraw from a frozen account.")
        if self.is_closed:
            raise AccountClosedError("Cannot withdraw from a closed account.")
        if amount <= 0:
            raise InvalidOperationError("Withdrawal amount must be positive.")
        if self._balance < Decimal(amount):
            raise InsufficientFundsError("Insufficient funds for withdrawal.")
        if currency != self._currency:
            raise InvalidOperationError(f"Withdrawal currency {currency} does not match account currency {self.currency}.")
        self._balance -= Decimal(amount)

    def get_account_info(self):
        return {
            "account_number": self.mask_all_but_last(self._account_number, 4),
            "owner": self._owner.name,
            "phone_number": self.mask_all_but_last(self._owner.phone_number, 4),
            "balance": str(self._balance),
            "currency": self._currency.value,
            "status": self._account_status.value
        }

    @staticmethod
    def mask_all_but_last(s: str, visible: int = 4) -> str:
        hidden = max(len(s) - visible, 0)
        return "*" * hidden + s[-visible:]
    
    def __str__(self):
        return f"{type(self).__name__}({self.mask_all_but_last(self._account_number, 4)}, {self._owner.name}, {self._owner.phone_number}, {self._balance}, {self._currency.value}, {self._account_status.value})"

def main():
    owner1 = Owner(name="John Doe", phone_number="+1234567890")
    owner2 = Owner(name="Jane Smith", phone_number="+0987654321")
    account1 = BankAccount(owner=owner1, currency=Currency.USD, account_status=AccountStatus.ACTIVE)
    account2 = BankAccount(owner=owner2, currency=Currency.EUR, account_status=AccountStatus.FROZEN)
    print(str(account1))
    print(str(account2))

    try:
        account2.deposit(100, Currency.EUR)
        print(str(account2))
    except (AccountFrozenError) as e:
        print(f"Error occurred: {e}")

    try:
        account2.deposit(100, Currency.USD)
        print(str(account2))
    except (AccountFrozenError) as e:
        print(f"Error occurred: {e}")

    try:
        account1.withdraw(50, Currency.USD)
    except (InsufficientFundsError) as e:
        print(f"Error occurred: {e}")
    try:
        account1.deposit(50, Currency.EUR)
    except (InvalidOperationError) as e:
        print(f"Error occurred: {e}")
    
    account1.deposit(50, Currency.USD)
    print(str(account1))
    account1.withdraw(50, Currency.USD)
    print(str(account1))

if __name__ == "__main__":
    main()