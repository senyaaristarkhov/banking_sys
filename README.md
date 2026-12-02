# Banking System

A small banking model in Python: clients, several account types, and a `Bank` that ties them together with authentication, a night-time ban, a transfer queue, a risk analyzer and an audit journal. All money is stored as `Decimal`.

## Project layout

```
src/banking_sys/
  utils.py   # enums, exceptions, Client, AbstractAccount, AuditEvent, AuditLog, AuditReport
  models.py  # Transaction, TransactionQueue, RiskAnalyzer, TransactionProcessor
  main.py    # account types, Bank, and a self-check of the risk analyzer
  demo.py    # the whole system in action: a simulated period with reports
tests/       # tests (not written yet)
docs/        # algorithm notes (not written yet)
```

## Features

### Clients (`Client`)

- Name, password, date of birth (`YYYY-MM-DD`), phone number and email.
- An 8-character `client_id` is generated automatically.
- Must be at least 18 years old; a future birth date or a wrong date format is rejected.
- Statuses: `ACTIVE`, `BLOCKED`. Three wrong passwords in a row block the client.
- `checkout()` logs the client out.
- `history(audit_log)` returns every journal event that concerns the client: their own actions and anything that touched their accounts, incoming transfers included.

### Accounts

All accounts have an 8-character number (generated if you don't supply one), a single currency (`RUB`, `USD`, `EUR`, `KZT`, `CNY`) and a status (`ACTIVE`, `FROZEN`, `CLOSED`).

| Class | What's special |
|---|---|
| `BankAccount` | Basic account: `deposit()`, `withdraw()`, `freeze()`, `unfreeze()`, `close()`. Withdrawal limit 1 000 000 per operation. |
| `SavingsAccount` | Minimum balance (default 1000) that a withdrawal can't go below; `apply_monthly_interest()` with a configurable rate (default 1%). |
| `PremiumAccount` | Overdraft (default 1000), fee of 10 on every withdrawal, withdrawal limit 5 000 000. |
| `InvestmentAccount` | `invest()` moves money into `STOCK`, `BOND` or `ETF`; `project_yearly_growth()` estimates the growth in a year (10% / 4% / 7%). Invested money can't be withdrawn. |

`get_account_info()` and `str()` mask the account number (and, in `get_account_info()`, the phone number), showing only the last 4 characters.

### Bank (`Bank`)

- **Clients**: `register_client()` (creates and adds a client in one step), `add_client()`, `authenticate_client()`, `search_accounts()`.
- **Accounts**: `create_account(client, AccountType, currency=...)` (creates and opens an account in one step), `open_account()`, `close_account()`, `freeze_account()`, `unfreeze_account()`, `find_account()`.
- **Money**: `deposit()`, `withdraw()`.
- **Transfers**: `transfer()`, `cancel_transfer()`, `process_transfers()`, `pending_transfers()` (see below).
- **Reports**: `get_total_balance(client=None)` sums all accounts (or one client's) in RUB using fixed rates (USD 90, EUR 100, KZT 0.18, CNY 12.5); `get_clients_ranking()` sorts clients by that total, richest first.
- **Journal**: `audit_log`, `get_log(suspicious_only=False)`, `get_transfer_log(errors_only=False)` (see [Logs](#logs-audit-journal)).
- **Night ban**: no operation can be started from 00:00 to 05:00. The clock is passed in as `Bank(now=...)`, so tests and the demo can simulate any time.

### Transfers

`bank.transfer(client, from_account, to_account, amount, ...)` doesn't move money: it creates a `Transaction`, puts it into a queue and returns it. Money moves only when `bank.process_transfers()` is called.

- **Queue order**: higher `priority` first, then first come, first served. `scheduled_at=` delays a transfer until that time.
- **Currency conversion**: the amount is converted to the sender's and the recipient's currency through RUB, rounded to cents.
- **External transfers** (`external=True`): money leaves the bank, with a fee of 1% (at least 50 RUB).
- **Retries**: temporary errors (not enough money, frozen account) put the transfer back in the queue. It is retried after 1 hour, then after 2 hours, and fails after 3 attempts. Other errors (unknown or closed recipient) fail the transfer at once.
- **Night**: a transfer that comes due at night is not rejected. It is moved to 05:00, and this doesn't count as an attempt.
- **Safety**: both sides are checked before any money moves; if the deposit still fails, the sender's balance is restored.
- `cancel_transfer()` removes a transfer from the queue (only the owner of the sender account can do it).

### Risk analyzer (`RiskAnalyzer`)

Every transfer is scored right before it is executed (on every attempt), using the history in the audit journal. The analyzer only scores; the transfer processor decides what to do.

| Rule | Fires when |
|---|---|
| `large amount` | the amount is 100 000 RUB or more (after conversion to RUB) |
| `frequent transfers` | the client has created more than 5 transfers in the last hour |
| `new recipient account` | the recipient account was opened less than a day ago (never fires for external transfers) |
| `night attempts` | the client tried an operation at night during the last 24 hours |

The number of rules that fired gives the risk level:

| Rules fired | Risk | What happens |
|---|---|---|
| 0 | `LOW` | executed as usual |
| 1 | `MEDIUM` | executed, but logged at `WARNING` and shown in the suspicious reports |
| 2 or more | `HIGH` | **blocked**: no money moves, it is logged as `TRANSFER_BLOCKED` at `CRITICAL`, and it isn't retried |

The risk level and the names of the rules that fired are saved in the journal event (`risk_level`, `risk_reasons`). The thresholds are class constants (`LARGE_AMOUNT_RUB`, `FREQUENT_LIMIT`, `FREQUENT_WINDOW`, `NEW_ACCOUNT_AGE`, `NIGHT_LOOKBACK`), and you can pass your own analyzer to `TransactionProcessor(risk_analyzer=...)`.

### Logs (audit journal)

The bank and the transfer processor write to one shared journal, `bank.audit_log` (`AuditLog`). Events can only be added, never changed or deleted. Each `AuditEvent` is immutable and holds the action, level, time (from the bank's clock), client, account and counterparty, amount, currency, fee, transfer id, attempt number, risk level and reasons, success flag and a message.

**Importance levels**: `INFO` < `NOTICE` < `WARNING` < `CRITICAL`. Everything from `WARNING` up counts as suspicious.

| Event | Level |
|---|---|
| `ADD_CLIENT`, `LOGIN` (successful), `OPEN_ACCOUNT`, `CLOSE_ACCOUNT`, `FREEZE_ACCOUNT`, `UNFREEZE_ACCOUNT` | INFO |
| `DEPOSIT`, `WITHDRAW` | INFO, or WARNING with "large amount" for 100 000 or more |
| `LOGIN` with a wrong password or an unknown client id | WARNING |
| `CLIENT_BLOCKED` (3 wrong passwords) | CRITICAL |
| `<OPERATION>_REJECTED`, e.g. `TRANSFER_REJECTED`, `DEPOSIT_REJECTED` (attempt at night) | WARNING |
| `TRANSFER_CREATED`, `TRANSFER_COMPLETED` | INFO |
| `TRANSFER_POSTPONED` (retry later, or moved to the morning) | NOTICE |
| `TRANSFER_FAILED` | WARNING |
| `TRANSFER_BLOCKED` (risk HIGH) | CRITICAL |

A risky transfer is logged at least at the level of its risk: `MEDIUM` raises it to WARNING, `HIGH` to CRITICAL.

All the events of one transfer share a `tx_id`, so its whole story can be followed: created, postponed, completed or failed.

**Reading the journal**:

- `AuditLog` filters: `filter_by_level()`, `filter_by_client()`, `filter_by_account()` (either side of a transfer), `filter_by_action("TRANSFER_")` (by prefix), `filter_by_tx()`, `filter_by_period()`, `failed_events()`; `report(min_level)` gives a text report, one event per line.
- `Bank` shortcuts: `get_log(suspicious_only=True)` and `get_transfer_log(errors_only=True)`.
- `AuditReport(bank.audit_log)` builds reports as plain dicts and lists:
  - `suspicious_operations(client_id=None)`: events at WARNING and above.
  - `client_risk_profile(client_id)`: overall risk (the client's worst transfer), number of transfers by risk level, which rules fired how often, blocked transfers, failed logins, night attempts.
  - `transaction_stats()`: transfers by outcome (completed / failed / blocked / pending), share of successful ones, number by risk level, volume, average and largest transfer and fees in RUB.
  - `error_stats()`: every unsuccessful event grouped by action and message, with counts and shares.

### Exceptions

`AccountError` is the base class, with `AccountFrozenError`, `AccountClosedError`, `InvalidOperationError` and `InsufficientFundsError` below it.

## Rules

| Action | Fails when |
|---|---|
| any `Bank` operation | client isn't added to the bank, is blocked, or isn't authenticated |
| any `Bank` operation | it's between 00:00 and 05:00 |
| any operation on an account | the account belongs to another client or doesn't exist |
| `deposit` / `withdraw` | account is frozen or closed, or amount ≤ 0 |
| `withdraw` | not enough funds (minimum balance for savings, overdraft + fee for premium), or amount is above the limit |
| `close` | balance isn't zero (or an investment account still has assets) |
| `freeze` / `unfreeze` | account is closed |
| `authenticate_client` | client is blocked (even with the correct password) |
| `transfer` | sender and recipient are the same account |
| transfer execution | recipient doesn't exist or is closed; sender's client is blocked; risk is HIGH; after 3 attempts with not enough funds or a frozen account |

## Usage

No dependencies beyond the standard library (Python 3.10+).

### Demo

```bash
python src/banking_sys/demo.py
```

The demo runs one simulated period on a clock that is moved by hand (`FakeClock`), so it can jump to the night, an hour later for a retry, or the next morning.

1. **Setup**: 7 clients and 14 accounts of all types and several currencies, with deposits. One account is closed and one is frozen, so that transfers to them fail.
2. **Simulation**: rounds of transfers. After each round the queue is processed and the transfer events are printed:
   - **01.03 09:00, normal transfers**: between clients, with currency conversion (USD → EUR, EUR → RUB), from a premium account, two external transfers (fee 1% and the minimum fee 50 RUB) and one transfer scheduled for 02:00 at night.
   - **11:00, errors**: unknown recipient and closed recipient (fail at once), not enough money, frozen recipient and the savings minimum balance (postponed and retried).
   - **13:00, frequent transfers**: Cate makes 7 transfers within an hour, and all of them get risk MEDIUM. The recipient is unfrozen, so the transfer waiting for it goes through.
   - **15:00, large amounts and a new account**: one rule each, risk MEDIUM, executed. Retries that keep failing give up after 3 attempts.
   - **02.03 02:00, night**: Evlampi's transfer is rejected; the scheduled transfer is moved to 05:00.
   - **09:00, dangerous transfers**: "large + night attempts" and "large + new account" get risk HIGH and are blocked. A small transfer by the same client fires only one rule, so it is marked MEDIUM and executed.
3. **User scenarios**: Dmitry's accounts and history, Evlampi's suspicious operations and risk profile.
4. **Reports**: top-3 clients by balance, transfer statistics, error statistics, and the total bank balance before and after. The total goes down by exactly the money that left the bank: external transfers, their fees and the premium account fee.

Marks in the transfer log:

| Mark | Event |
|---|---|
| `[queue]` | transfer created and put into the queue |
| `[done]` | completed |
| `[wait]` | postponed: will be retried, or waits for the morning |
| `[FAIL]` | failed |
| `[BLOCK]` | blocked by the risk analyzer |
| `[REJECT]` | refused before it got into the queue (night ban) |

`risk=MEDIUM` / `risk=HIGH` is shown for risky transfers, `+fee` for external ones.

### Risk analyzer self-check

```bash
python src/banking_sys/main.py
```

A short scenario that walks through every risk rule, both kinds of blocked transfers and the reports, and prints `OK` or `FAIL` for each check.
