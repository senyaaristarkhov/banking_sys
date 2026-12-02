from enum import Enum, IntEnum
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import uuid
from collections import Counter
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
    STOCK = "stocks"
    BOND = "bonds"
    ETF = "etf"


class ImportanceLevels(IntEnum):
    INFO = 10
    NOTICE = 20
    WARNING = 30
    CRITICAL = 40


class RiskLevel(IntEnum):
    """How likely an operation is to be fraud (set by RiskAnalyzer).
    Not the same as ImportanceLevels: that one is how loud a journal record is."""
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    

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

# operations are forbidden from 00:00 to 05:00; one rule for the bank and the transfer processor
NIGHT_END_HOUR = 5


def is_night(moment: datetime) -> bool:
    return moment.hour < NIGHT_END_HOUR


def night_end(moment: datetime) -> datetime:
    """05:00 of the same day: the first moment after the night that contains `moment`."""
    return moment.replace(hour=NIGHT_END_HOUR, minute=0, second=0, microsecond=0)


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


def to_asset_type(value: "AssetType | str") -> AssetType:
    """Normalize an asset type given as AssetType or its official name ("stocks", "bonds", "etf")."""
    try:
        return AssetType(value)  # AssetType(AssetType.STOCK) returns the member itself
    except ValueError:
        allowed = ", ".join(a.value for a in AssetType)
        raise InvalidOperationError(f"Unknown asset type: {value!r}. Allowed: {allowed}.") from None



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

    def history(self, audit: "AuditLog") -> list["AuditEvent"]:
        """Everything in the journal that concerns the client: what they did themselves
        and what touched any of their accounts, incoming transfers included."""
        accounts = set(self._account_numbers)
        return [e for e in audit if e.client_id == self.client_id
                or e.account_number in accounts or e.counterparty_account in accounts]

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

@dataclass(frozen=True)
class AuditEvent:
    """One immutable audit record for both the bank and the transfer processor.
    frozen=True: a written event can't be edited.

    Cheat sheet:
        AuditEvent(
            # required
            action="TRANSFER_COMPLETED",       # str, upper-cased automatically
            level=ImportanceLevels.INFO,       # INFO / NOTICE / WARNING / CRITICAL
            # optional
            message="",                        # str, details or the failure reason
            client_id=None,                    # str | None
            account_number=None,               # str | None, for a transfer: the sender
            counterparty_account=None,         # str | None, for a transfer: the recipient
            amount=None,                       # Decimal | None
            currency=None,                     # Currency | None
            counterparty_currency=None,        # Currency | None, for a transfer: the recipient's currency
            fee=None,                          # Decimal | None, transfer fee in `currency`
            tx_id=None,                       # str | None, links all events of one transfer
            attempt=None,                      # int | None, execution attempt of the transfer
            risk_level=None,                   # RiskLevel | None, set for analyzed transfers
            risk_reasons=(),                   # tuple[str, ...], names of the risk rules that fired
            success=True,                      # bool
            timestamp=self._now(),             # datetime, default datetime.now: pass the bank's clock!
            # event_id is generated automatically, don't pass it
        )
    """
    action: str                      # upper case, e.g. "LOGIN", "DEPOSIT", "TRANSFER_COMPLETED"
    level: ImportanceLevels
    message: str = ""                # human-readable details or the failure reason
    client_id: str | None = None
    account_number: str | None = None        # the account the operation is on; for a transfer, the sender
    counterparty_account: str | None = None  # for a transfer: the recipient
    amount: Decimal | None = None
    currency: Currency | None = None
    counterparty_currency : Currency | None = None
    fee: Decimal | None = None       # transfer fee, in `currency`
    tx_id: str | None = None         # links all events of one transfer: created -> postponed -> completed/failed
    attempt: int | None = None       # execution attempt of the transfer
    risk_level: RiskLevel | None = None  # set by the transfer processor from RiskAnalyzer
    risk_reasons: tuple[str, ...] = ()   # names of the risk rules that fired
    success: bool = True
    # pass the time explicitly from the bank's clock (self._now()): the default is the real time,
    # which breaks the night ban and postponed transfers when the clock is moved by hand
    timestamp: datetime = field(default_factory=datetime.now)
    event_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8].upper())

    def __post_init__(self):
        # one naming style for every action; frozen forbids normal assignment, so object.__setattr__ is used
        object.__setattr__(self, "action", self.action.upper())

    def __str__(self) -> str:
        status = "OK" if self.success else "FAIL"
        who = self.client_id or "-"
        acc = self.account_number or "-"
        if self.counterparty_account:
            acc += f" -> {self.counterparty_account}"
        parts = [f"[{self.timestamp:%Y-%m-%d %H:%M:%S}] {self.level.name:<8} "
                 f"{self.action:<20} {status:<4} client={who} acc={acc}"]
        if self.amount is not None:
            parts.append(f"amount={self.amount}" + (f" {self.currency.value}" if self.currency else ""))
        if self.fee:
            parts.append(f"fee={self.fee}")
        if self.tx_id:
            parts.append(f"tx={self.tx_id}" + (f" attempt={self.attempt}" if self.attempt else ""))
        if self.risk_level is not None:
            parts.append(f"risk={self.risk_level.name}"
                         + (f"({', '.join(self.risk_reasons)})" if self.risk_reasons else ""))
        if self.message:
            parts.append(self.message)
        return " ".join(parts)


def is_night_attempt(event: AuditEvent) -> bool:
    """Every operation at night is rejected, so a failed event at night is a client's attempt.
    TRANSFER_POSTPONED is not: the processor moves a transfer to the morning, the client did nothing."""
    return not event.success and is_night(event.timestamp) and event.action != "TRANSFER_POSTPONED"


class AuditLog:
    """Append-only journal of events: entries can be added and read, but not changed or deleted."""

    def __init__(self):
        self._events: list[AuditEvent] = []

    def add_event(self, event: AuditEvent) -> AuditEvent:
        if not isinstance(event, AuditEvent):
            raise InvalidOperationError("Event must be an AuditEvent instance.")
        self._events.append(event)
        return event

    def log(self, action: str, level: ImportanceLevels = ImportanceLevels.INFO, *,
            message: str = "", client_id: str | None = None,
            account_number: str | None = None, counterparty_account: str | None = None,
            amount: Decimal | None = None, currency: Currency | None = None, fee: Decimal | None = None,
            tx_id: str | None = None, attempt: int | None = None, risk_level: RiskLevel | None = None,
            risk_reasons: tuple[str, ...] = (), success: bool = True, timestamp: datetime | None = None) -> AuditEvent:
        """Shortcut: build an AuditEvent and add it in one call.
        Everything after level is keyword-only, so two account numbers can't be swapped by position."""
        return self.add_event(AuditEvent(
            action=action, level=level, message=message, client_id=client_id,
            account_number=account_number, counterparty_account=counterparty_account,
            amount=amount, currency=currency, fee=fee, tx_id=tx_id, attempt=attempt, risk_level=risk_level,
            risk_reasons=tuple(risk_reasons),
            success=success,
            timestamp=timestamp if timestamp is not None else datetime.now()))

    @property
    def events(self) -> tuple[AuditEvent, ...]:
        return tuple(self._events)  # read-only copy

    def __len__(self) -> int:
        return len(self._events)

    def __iter__(self):
        return iter(self._events)

    # --- filters ---
    def filter_by_level(self, min_level: ImportanceLevels) -> list[AuditEvent]:
        """All events at or above min_level (e.g. WARNING -> WARNING + CRITICAL)."""
        return [e for e in self._events if e.level >= min_level]

    def filter_by_client(self, client_id: str) -> list[AuditEvent]:
        return [e for e in self._events if e.client_id == client_id]

    def filter_by_account(self, account_number: str) -> list[AuditEvent]:
        """Events where the account is on either side: as the main account or as the transfer recipient."""
        return [e for e in self._events
                if account_number in (e.account_number, e.counterparty_account)]

    def filter_by_action(self, prefix: str) -> list[AuditEvent]:
        """Events whose action starts with prefix: "TRANSFER_" gives every transfer event,
        "TRANSFER_FAILED" only the final failures."""
        prefix = prefix.upper()
        return [e for e in self._events if e.action.startswith(prefix)]

    def filter_by_tx(self, tx_id: str) -> list[AuditEvent]:
        """The whole history of one transfer, in the order it happened."""
        return [e for e in self._events if e.tx_id == tx_id]

    def failed_events(self) -> list[AuditEvent]:
        return [e for e in self._events if not e.success]

    def filter_by_period(self, start: datetime, end: datetime) -> list[AuditEvent]:
        return [e for e in self._events if start <= e.timestamp <= end]

    def report(self, min_level: ImportanceLevels = ImportanceLevels.INFO) -> str:
        """Text report, one event per line."""
        return "\n".join(str(e) for e in self.filter_by_level(min_level))


class AuditReport:
    """Reports over the audit journal. Return plain dicts and lists: easy to print and to check in tests."""
    SUSPICIOUS_LEVEL = ImportanceLevels.WARNING

    def __init__(self, audit: AuditLog):
        self._audit = audit

    @staticmethod
    def _row(e: AuditEvent) -> dict:
        return {
            "time": e.timestamp, "action": e.action, "level": e.level.name, "client_id": e.client_id,
            "account": e.account_number, "counterparty": e.counterparty_account,
            "amount": e.amount, "currency": e.currency.value if e.currency else None, "fee": e.fee,
            "tx_id": e.tx_id, "risk": e.risk_level.name if e.risk_level else None,
            "risk_reasons": list(e.risk_reasons), "success": e.success, "message": e.message,
        }

    def suspicious_operations(self, client_id: str | None = None) -> list[dict]:
        """Events at WARNING and above; of one client if client_id is given."""
        return [self._row(e) for e in self._audit.filter_by_level(self.SUSPICIOUS_LEVEL)
                if client_id is None or e.client_id == client_id]

    def client_risk_profile(self, client_id: str) -> dict:
        events = self._audit.filter_by_client(client_id)
        # a transfer may have several events (postponed -> completed): the last assessment counts
        transfer_risk: dict[str, tuple[RiskLevel, tuple[str, ...]]] = {
            e.tx_id: (e.risk_level, e.risk_reasons) for e in events if e.risk_level is not None}
        levels = [level for level, _ in transfer_risk.values()]
        risky = sum(level > RiskLevel.LOW for level in levels)
        rules = Counter(rule for _, reasons in transfer_risk.values() for rule in reasons)
        suspicious = self.suspicious_operations(client_id)
        return {
            "client_id": client_id,
            "risk_level": max(levels, default=RiskLevel.LOW).name,  # the worst transfer of the client
            "transfers": len(transfer_risk),
            "risk_counts": {level.name: levels.count(level) for level in RiskLevel},
            "risky_share": round(risky / len(levels), 3) if levels else 0.0,
            "blocked_transfers": sum(e.action == "TRANSFER_BLOCKED" for e in events),
            "rules": dict(rules.most_common()),
            "failed_logins": sum(e.action == "LOGIN" and not e.success for e in events),
            "night_attempts": sum(is_night_attempt(e) for e in events),
            "client_blocked": any(e.action == "CLIENT_BLOCKED" for e in events),
            "suspicious_count": len(suspicious),
            "suspicious_operations": suspicious,
        }

    def transaction_stats(self) -> dict:
        """Transfers by their final outcome, plus money figures in RUB for the completed ones."""
        # the last event of a transfer is its current state
        last = {e.tx_id: e for e in self._audit.filter_by_action("TRANSFER_") if e.tx_id}
        outcome_of = {"TRANSFER_COMPLETED": "completed", "TRANSFER_FAILED": "failed",
                      "TRANSFER_BLOCKED": "blocked"}  # CREATED / POSTPONED: still in the queue
        by_outcome = Counter(outcome_of.get(e.action, "pending") for e in last.values())
        completed = [e for e in last.values() if e.action == "TRANSFER_COMPLETED"]
        amounts_rub = [convert(e.amount, e.currency, Currency.RUB) for e in completed]
        volume = sum(amounts_rub, Decimal("0"))
        return {
            "transfers": len(last),
            "by_outcome": {key: by_outcome[key] for key in ("completed", "failed", "blocked", "pending")},
            # a transfer refused before it got into the queue (the night ban)
            "rejected_at_creation": sum(e.action == "TRANSFER_REJECTED" for e in self._audit),
            "success_share": round(len(completed) / len(last), 3) if last else 0.0,
            "by_risk": {level.name: sum(e.risk_level is level for e in last.values()) for level in RiskLevel},
            "volume_rub": volume,
            "average_rub": to_cents(volume / len(completed)) if completed else Decimal("0"),
            "largest_rub": max(amounts_rub, default=Decimal("0")),
            "fees_rub": sum((convert(e.fee, e.currency, Currency.RUB) for e in completed if e.fee),
                            Decimal("0")),
        }

    def error_stats(self) -> dict:
        """Every unsuccessful event, postponed transfers included, grouped by action and message."""
        events = self._audit.events
        errors = [e for e in events if not e.success]
        counts = Counter((e.action, e.message) for e in errors)
        return {
            "events_total": len(events),
            "errors_total": len(errors),
            "error_share": round(len(errors) / len(events), 3) if events else 0.0,
            "errors": [{"action": action, "error": message, "count": count,
                        "share": round(count / len(errors), 3)}
                       for (action, message), count in counts.most_common()],
        }


    

