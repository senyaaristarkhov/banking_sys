from abc import ABC, abstractmethod
from decimal import Decimal
from enum import Enum
import uuid
from dataclasses import dataclass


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

# Assets types
class AssetType(Enum):
    STOCK = "stock"
    BOND = "bond"
    ETF = "etf"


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
        self._account_status = self.validate_account_status(account_status)
    # --- validatores --- 
    def validate_account_number(self, account_number):
        if account_number is None:
            return None
        if not isinstance(account_number, str) or len(account_number) != 8:
            raise InvalidOperationError("Account number must be an 8-character string.")
        return account_number

    def validate_account_holder(self, owner: Owner):
        if owner is None:
            raise InvalidOperationError("Account holder cannot be empty.")
        if not isinstance(owner, Owner):
            raise InvalidOperationError("Account holder must be an Owner instance.")
        return owner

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


class BankAccount(AbstractAccount):
    def __init__(self, owner: Owner, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE, currency: Currency = Currency.RUB):
        super().__init__(owner, account_number, account_status=account_status)
        self._currency = self.validate_currency(currency)
        if account_number is None:
            self._account_number = self.gen_uuid()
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

    @staticmethod
    def gen_uuid() -> str:
        return uuid.uuid4().hex[:8].upper() 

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
            "owner": self._owner.name,
            "phone_number": self.mask_all_but_last(self._owner.phone_number, 4),
            "balance": str(self._balance),
            "currency": self._currency.value,
            "status": self._account_status.value
        }
    def get_balance(self):
        return self._balance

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
            f"{self._owner.name}, "
            f"{self._owner.phone_number}, "
            f"{self._balance}, "
            f"{self._currency.value}, "
            f"{self._account_status.value})"
        )

class SavingsAccount(BankAccount):
    def __init__(self, owner: Owner, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE, currency: Currency = Currency.RUB, interest_rate: Decimal = Decimal("0.01")):
        super().__init__(owner, account_number, account_status=account_status, currency=currency)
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
            f"{self._owner.name}, "
            f"{self._owner.phone_number}, "
            f"{self._balance}, "
            f"{self._currency.value}, "
            f"{self._account_status.value}, "
            f"interest_rate={self._interest_rate}, "
            f"min_balance={self._min_balance})"
        )

class PremiumAccount(BankAccount):
    def __init__(self, owner: Owner, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE, currency: Currency = Currency.RUB, overdraft_limit: Decimal = Decimal("1000")):
        super().__init__(owner, account_number, account_status=account_status, currency=currency)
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
            f"{self._owner.name}, "
            f"{self._owner.phone_number}, "
            f"{self._balance}, "
            f"{self._currency.value}, "
            f"{self._account_status.value}, "
            f"overdraft_limit={self._overdraft_limit})"
        )

class InvestmentAccount(BankAccount):
    def __init__(self, owner: Owner, account_number: str | None = None, account_status: AccountStatus = AccountStatus.ACTIVE, currency: Currency = Currency.RUB):
        super().__init__(owner, account_number, account_status=account_status, currency=currency)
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
            f"{self._owner.name}, "
            f"{self._owner.phone_number}, "
            f"{self._balance}, "
            f"{self._currency.value}, "
            f"{self._account_status.value}, "
            f"assets={self.get_assets()})"
        )



def main():
    # first, create some owners and accounts, 1st task
    owner1 = Owner(name="John Doe", phone_number="+1234567890")
    owner2 = Owner(name="Jane Smith", phone_number="+0987654321")
    account1 = BankAccount(owner=owner1, currency=Currency.USD, account_status=AccountStatus.ACTIVE)
    account2 = BankAccount(owner=owner2, currency=Currency.EUR, account_status=AccountStatus.FROZEN)
    print(str(account1))
    print(str(account2))

    try:
        account2.deposit(100)
        print(str(account2))
    except (AccountFrozenError) as e:
        print(f"Error occurred: {e}")

    try:
        account1.withdraw(50)
    except (InsufficientFundsError) as e:
        print(f"Error occurred: {e}")
    try:
        account1.deposit(-50)
    except (InvalidOperationError) as e:
        print(f"Error occurred: {e}")

    account1.deposit(50)
    print(str(account1))
    account1.withdraw(50)
    print(str(account1))

    # polymorphic usage through the AbstractAccount interface
    accounts: list[AbstractAccount] = [
        BankAccount(owner=owner1, currency=Currency.USD),
        SavingsAccount(owner=owner1, currency=Currency.RUB),
        PremiumAccount(owner=owner2, currency=Currency.EUR),
        InvestmentAccount(owner=owner2, currency=Currency.CNY),
    ]
    for acc in accounts:
        acc.deposit(1500)
        acc.withdraw(100)
        print(acc)
    # additional tests for SavingsAccount, PremiumAccount, and InvestmentAccount can be added here
    # savings account test
    savings_account1 = SavingsAccount(owner=owner1, currency=Currency.USD, account_status=AccountStatus.ACTIVE, interest_rate=Decimal("0.02"))
    savings_account1.deposit(2000)
    print(str(savings_account1))
    savings_account1.apply_monthly_interest()
    print(str(savings_account1))
    try:
        savings_account1.withdraw(1700)
    except (InsufficientFundsError) as e:
        print(f"Error occurred: {e}")
    print(str(savings_account1))
    # premium account test
    premium_account1 = PremiumAccount(owner=owner2, currency=Currency.EUR, account_status=AccountStatus.ACTIVE, overdraft_limit=Decimal("500"))
    premium_account1.deposit(1000)
    print(str(premium_account1))
    premium_account1.set_fee(Decimal("5"))
    print(premium_account1.available_balance())
    premium_account1.withdraw(1200)  # This should be allowed
    print(str(premium_account1))
    try:
        premium_account1.withdraw(295)  # This should raise InsufficientFundsError
    except (InsufficientFundsError) as e:
        print(f"Error occurred: {e}")
    # investment account test
    investment_account1 = InvestmentAccount(owner=owner1, currency=Currency.USD, account_status=AccountStatus.ACTIVE)
    investment_account1.deposit(5000)
    investment_account1.invest(AssetType.STOCK, Decimal("2000"))
    investment_account1.invest(AssetType.BOND, Decimal("1000"))
    print(str(investment_account1))

    print(investment_account1.project_yearly_growth())
if __name__ == "__main__":
    main()