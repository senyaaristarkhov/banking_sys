import heapq
from datetime import datetime, timedelta
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Callable
from uuid import uuid4

from utils import AccountError, AccountFrozenError, Currency, InsufficientFundsError, InvalidOperationError, convert, to_cents, validate_amount


class TransactionType(Enum):
    DEPOSIT = "deposit"
    WITHDRAW = "withdraw"
    TRANSFER = "transfer"                    # between accounts of this bank
    EXTERNAL_TRANSFER = "external_transfer"  # to an account outside the bank, charged with a fee


class TransactionStatus(Enum):
    PENDING = "pending"        # waiting in the queue
    SCHEDULED = "scheduled"    # waiting for scheduled_at
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# which statuses a transaction may move to from each status
_ALLOWED_TRANSITIONS: dict[TransactionStatus, set[TransactionStatus]] = {
    TransactionStatus.PENDING: {TransactionStatus.PROCESSING, TransactionStatus.CANCELLED},
    TransactionStatus.SCHEDULED: {TransactionStatus.PROCESSING, TransactionStatus.CANCELLED},
    # back to PENDING / SCHEDULED is a retry after a temporary error
    TransactionStatus.PROCESSING: {TransactionStatus.COMPLETED, TransactionStatus.FAILED,
                                   TransactionStatus.PENDING, TransactionStatus.SCHEDULED},
    TransactionStatus.COMPLETED: set(),
    TransactionStatus.FAILED: set(),
    TransactionStatus.CANCELLED: set(),
}


class Transaction:
    def __init__(self, type: TransactionType, amount: Decimal, currency: Currency,
                 sender: str | None = None, recipient: str | None = None,
                 priority: int = 0, scheduled_at: datetime | None = None,
                 created_at: datetime | None = None):
        """sender / recipient are account numbers; priority: bigger is processed earlier;
        scheduled_at=None means "as soon as possible"."""
        self._id = uuid4().hex
        self._type = type
        self._amount = validate_amount(amount)
        self._currency = currency
        self._sender = sender
        self._recipient = recipient
        self._validate_route()

        self._priority = priority
        self._scheduled_at = scheduled_at
        self._created_at = created_at or datetime.now()

        self._fee = Decimal("0")  # set by the processor
        self._status = TransactionStatus.SCHEDULED if scheduled_at else TransactionStatus.PENDING
        self._failure_reason = ""
        self._attempts = 0
        self._processed_at: datetime | None = None

    def _validate_route(self):
        needs_sender = self._type is not TransactionType.DEPOSIT
        needs_recipient = self._type is not TransactionType.WITHDRAW
        if needs_sender != (self._sender is not None):
            raise InvalidOperationError(f"{self._type.value}: sender is {'required' if needs_sender else 'not allowed'}.")
        if needs_recipient != (self._recipient is not None):
            raise InvalidOperationError(f"{self._type.value}: recipient is {'required' if needs_recipient else 'not allowed'}.")
        if self._sender is not None and self._sender == self._recipient:
            raise InvalidOperationError("Sender and recipient must be different accounts.")

    # --- read-only data ---

    @property
    def id(self) -> str:
        return self._id

    @property
    def type(self) -> TransactionType:
        return self._type

    @property
    def amount(self) -> Decimal:
        return self._amount

    @property
    def currency(self) -> Currency:
        return self._currency

    @property
    def sender(self) -> str | None:
        return self._sender

    @property
    def recipient(self) -> str | None:
        return self._recipient

    @property
    def priority(self) -> int:
        return self._priority

    @property
    def scheduled_at(self) -> datetime | None:
        return self._scheduled_at

    @property
    def created_at(self) -> datetime:
        return self._created_at

    @property
    def fee(self) -> Decimal:
        return self._fee

    @property
    def status(self) -> TransactionStatus:
        return self._status

    @property
    def failure_reason(self) -> str:
        return self._failure_reason

    @property
    def attempts(self) -> int:
        return self._attempts

    @property
    def processed_at(self) -> datetime | None:
        return self._processed_at

    # --- state ---

    def is_ready(self, now: datetime) -> bool:
        """Can be taken from the queue right now."""
        if self._status is TransactionStatus.PENDING:
            return True
        return self._status is TransactionStatus.SCHEDULED and self._scheduled_at <= now

    @property
    def is_final(self) -> bool:
        return not _ALLOWED_TRANSITIONS[self._status]

    @property
    def total_debit(self) -> Decimal:
        """How much leaves the sender's account: amount plus fee."""
        return self._amount + self._fee

    def set_fee(self, fee: Decimal):
        """Only the processor sets the fee, and only while the transaction is being processed."""
        if self._status is not TransactionStatus.PROCESSING:
            raise InvalidOperationError("Fee can only be set while the transaction is processing.")
        if isinstance(fee, bool) or not isinstance(fee, (int, Decimal)) or fee < 0:
            raise InvalidOperationError("Fee must be a non-negative int or Decimal.")
        self._fee = Decimal(fee)

    # --- transitions ---

    def _move_to(self, new_status: TransactionStatus):
        if new_status not in _ALLOWED_TRANSITIONS[self._status]:
            raise InvalidOperationError(
                f"Transaction {self._id[:8]}: cannot go from {self._status.value} to {new_status.value}.")
        self._status = new_status

    def start(self):
        self._move_to(TransactionStatus.PROCESSING)
        self._attempts += 1

    def complete(self, now: datetime):
        self._move_to(TransactionStatus.COMPLETED)
        self._processed_at = now

    def fail(self, reason: str, now: datetime):
        self._move_to(TransactionStatus.FAILED)
        self._failure_reason = reason
        self._processed_at = now

    def retry_later(self, at: datetime | None = None):
        """Return to the queue after a temporary error; at=None means retry as soon as possible.
        The transaction has not failed, so failure_reason stays empty; the processor logs why it was postponed."""
        self._move_to(TransactionStatus.SCHEDULED if at else TransactionStatus.PENDING)
        self._scheduled_at = at

    def cancel(self):
        self._move_to(TransactionStatus.CANCELLED)


    def __str__(self):
        route = f"{self._sender or '-'} -> {self._recipient or '-'}"
        fee = f" (+fee {self._fee})" if self._fee else ""
        reason = f" [{self._failure_reason}]" if self._failure_reason else ""
        return (f"Tx {self._id[:8]} {self._type.value} {self._amount} {self._currency.value}{fee} "
                f"{route} | {self._status.value}{reason}")


class TransactionQueue:
    """ _queue - Queue of all transactions. _ready, _waiting - heaps of ready and scueduled transactions
    Cancellation is lazy: a cancelled transaction stays in a heap and is skipped when it surfaces.
    """

    def __init__(self, now: Callable[[], datetime] = datetime.now):
        self._now = now
        self._ready: list[tuple[int, int, Transaction]] = []          # (-priority, seq, tx)
        self._waiting: list[tuple[datetime, int, Transaction]] = []   # (scheduled_at, seq, tx)
        self._queued: dict[str, Transaction] = {}  # id -> tx, only transactions currently in the queue
        self._seq = 0  # insertion counter: keeps FIFO for equal keys and avoids comparing Transactions

    def add(self, tx: Transaction):
        """Put a transaction into the queue. Also used to return a transaction after retry_later()."""
        if tx.status not in (TransactionStatus.PENDING, TransactionStatus.SCHEDULED):
            raise InvalidOperationError(f"Cannot queue a transaction with status {tx.status.value}.")
        if tx.id in self._queued:
            raise InvalidOperationError(f"Transaction {tx.id[:8]} is already in the queue.")
        self._queued[tx.id] = tx
        self._seq += 1
        if tx.is_ready(self._now()):
            heapq.heappush(self._ready, (-tx.priority, self._seq, tx))
        else:
            heapq.heappush(self._waiting, (tx.scheduled_at, self._seq, tx))

    def cancel(self, tx_id: str) -> Transaction:
        tx = self._queued.pop(tx_id, None)
        if tx is None:
            raise InvalidOperationError("Transaction is not in the queue.")
        tx.cancel()  # stays in its heap, skipped on pop
        return tx

    def _promote_due(self):
        """Move deferred transactions whose time has come to the ready heap."""
        now = self._now()
        while self._waiting and self._waiting[0][0] <= now:
            _, seq, tx = heapq.heappop(self._waiting)
            if tx.id in self._queued:
                heapq.heappush(self._ready, (-tx.priority, seq, tx))

    def pop_ready(self) -> Transaction | None:
        """Take the most important transaction that can run now, or None if there is none.
        The returned transaction is already PROCESSING: leaving the queue means it is being executed."""
        self._promote_due()
        while self._ready:
            _, _, tx = heapq.heappop(self._ready)
            if self._queued.pop(tx.id, None) is not None:  # skip cancelled ones
                tx.start()
                return tx
        return None

    def get(self, tx_id: str) -> Transaction | None:
        return self._queued.get(tx_id)

    def pending(self) -> list[Transaction]:
        """Transactions still in the queue (ready and deferred)."""
        return list(self._queued.values())

    def __len__(self):
        return len(self._queued)


@dataclass
class ProcessingLogEntry:
    time: datetime
    tx_id: str
    event: str          # "completed", "failed", "postponed"
    attempt: int
    reason: str = ""


class TransactionProcessor:
    EXTERNAL_FEE_RATE = Decimal("0.01")    # 1% of the amount
    EXTERNAL_FEE_MIN_RUB = Decimal("50")   # but not less than 50 RUB
    RETRY_DELAY = timedelta(hours=1)
    # errors that may go away by themselves (money topped up, account unfrozen); the rest fail at once
    RETRYABLE_ERRORS = (InsufficientFundsError, AccountFrozenError)

    def __init__(self, bank, now: Callable[[], datetime] = datetime.now, max_attempts: int = 3):
        self._bank = bank
        self._now = now
        self._max_attempts = max_attempts
        self._log: list[ProcessingLogEntry] = []

    def get_log(self, errors_only: bool = False) -> list[ProcessingLogEntry]:
        return [e for e in self._log if not errors_only or e.event != "completed"]

    def run(self, queue: TransactionQueue) -> list[Transaction]:
        """Process all ready transactions; return those that are finished. Postponed ones go back to the queue."""
        finished = []
        while (tx := queue.pop_ready()) is not None:
            self.process(tx)
            if tx.is_final:
                finished.append(tx)
            else:
                queue.add(tx)
        return finished

    def process(self, tx: Transaction):
        try:
            self._execute(tx)
        except self.RETRYABLE_ERRORS as e:
            if tx.attempts >= self._max_attempts:
                self._fail(tx, f"gave up after {tx.attempts} attempts: {e}")
            else:
                tx.retry_later(self._now() + self.RETRY_DELAY * (2 ** tx.attempts))
                self._write_log(tx, "postponed", str(e))
        except AccountError as e:
            self._fail(tx, str(e))
        else:
            tx.complete(self._now())
            self._write_log(tx, "completed")

    def _execute(self, tx: Transaction):
        sender = self._get_account(tx.sender) if tx.sender else None
        # an external recipient is outside the bank: money just leaves
        recipient = (self._get_account(tx.recipient)
                     if tx.recipient and tx.type is not TransactionType.EXTERNAL_TRANSFER else None)

        # the sender is checked by its own withdraw(), which runs first; the recipient must be checked
        # before money moves, otherwise a frozen recipient would leave the money withdrawn but not delivered
        if recipient is not None:
            recipient.account_freezed_or_closed_check()

        tx.set_fee(self._calculate_fee(tx))

        # withdraw() of each account type decides whether it may go into the red (only premium can)
        if sender is not None:
            sender.withdraw(convert(tx.total_debit, tx.currency, sender.currency))
        if recipient is not None:
            recipient.deposit(convert(tx.amount, tx.currency, recipient.currency))

    def _get_account(self, account_number: str):
        account = self._bank.find_account(account_number)
        if account is None:
            raise InvalidOperationError(f"Account {account_number} not found.")
        return account

    def _calculate_fee(self, tx: Transaction) -> Decimal:
        if tx.type is not TransactionType.EXTERNAL_TRANSFER:
            return Decimal("0")
        min_fee = convert(self.EXTERNAL_FEE_MIN_RUB, Currency.RUB, tx.currency)
        fee = to_cents(tx.amount * self.EXTERNAL_FEE_RATE)
        return max(fee, min_fee)

    def _fail(self, tx: Transaction, reason: str):
        tx.fail(reason, self._now())
        self._write_log(tx, "failed", reason)

    def _write_log(self, tx: Transaction, event: str, reason: str = ""):
        self._log.append(ProcessingLogEntry(self._now(), tx.id, event, tx.attempts, reason))
