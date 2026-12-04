# Banking System

A small banking model in Python: clients, several account types, and a `Bank` that ties them together with authentication, a night-time ban, a transfer queue, a risk analyzer, an audit journal, and reports with charts. All money is stored as `Decimal`.

## Project layout

```
src/banking_sys/
  utils.py    # enums, exceptions, Client, AbstractAccount, AuditEvent, AuditLog, AuditReport
  models.py   # Transaction, TransactionQueue, RiskAnalyzer, TransactionProcessor
  main.py     # account types, Bank, and a self-check of the risk analyzer
  reports.py  # Report, ClientReport, BankReport, RiskReport, ReportBuilder
  charts.py   # chart drawing for the reports (matplotlib)
  demo.py     # the whole system in action: a simulated period, then its reports
tests/
  conftest.py       # import path + a small bank with a known history
  test_reports.py   # report generation, the export formats, saving the charts
logs/         # audit journals written by the demo (not in git)
reports/      # reports written by the demo (not in git)
docs/         # algorithm notes (not written yet)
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

Operations that move money also store the balance after them, each in its own account's currency: `balance_after` (the account of the operation, or the sender of a transfer) and `counterparty_balance_after` (the recipient). They are set for `OPEN_ACCOUNT` (0), `DEPOSIT`, `WITHDRAW` and `TRANSFER_COMPLETED`. The journal alone couldn't rebuild balances: an account's own fees (premium) and the amount after currency conversion aren't in it. The balance charts of the reports are drawn from these fields. Interest added by `SavingsAccount.apply_monthly_interest()` goes past the bank and isn't logged.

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

**Saving to a file**: the journal is kept in memory and, if a path is given, in a [JSON Lines](https://jsonlines.org/) file too, one event per line:

```python
bank = Bank(audit_path="logs/audit.jsonl")   # or AuditLog("logs/audit.jsonl")
```

- Every event is appended to the file the moment it is added, so the journal survives the end of the program.
- If the file already exists, it is read first and the journal goes on from there.
- `AuditLog.load(path)` reads a file for reports only; `save(path)` writes the whole journal to a file (e.g. to export an in-memory one).
- Amounts are stored as strings, so `Decimal` keeps every digit; levels and risk by name; time in ISO format. `AuditEvent.to_dict()` / `from_dict()` convert one event, and an event read back is equal to the original.
- A broken line is an error with its line number, not skipped silently.

**Reading the journal**:

- `AuditLog` filters: `filter_by_level()`, `filter_by_client()`, `filter_by_account()` (either side of a transfer), `filter_by_action("TRANSFER_")` (by prefix), `filter_by_tx()`, `filter_by_period()`, `failed_events()`; `report(min_level)` gives a text report, one event per line.
- `Bank` shortcuts: `get_log(suspicious_only=True)` and `get_transfer_log(errors_only=True)`.
- `AuditReport(bank.audit_log)` builds reports as plain dicts and lists:
  - `suspicious_operations(client_id=None)`: events at WARNING and above.
  - `client_risk_profile(client_id)`: overall risk (the client's worst transfer), number of transfers by risk level, which rules fired how often, blocked transfers, failed logins, night attempts.
  - `transaction_stats()`: transfers by outcome (completed / failed / blocked / pending), share of successful ones, number by risk level, volume, average and largest transfer and fees in RUB.
  - `error_stats()`: every unsuccessful event grouped by action and message, with counts and shares.

### Reports (`reports.py`)

```
Report                  abstract parent: the period, and every output format written once
├── ClientReport        one client
├── BankReport          the whole bank
└── RiskReport          results of the risk analyzer
ReportBuilder           facade: knows the bank, makes the reports, exports all of them at once
```

A subclass says **what** is in the report: `build()` (the whole report as a dict), `tables()` (its flat parts, for CSV) and `charts()`. `Report` says **how** it is written, once for every kind of report:

| Method | Output |
|---|---|
| `to_text()` | a readable summary, section by section (long tables are cut to 15 rows) |
| `export_to_json(path)` | the whole report; amounts as strings, so `Decimal` keeps every digit |
| `export_to_csv(folder)` | one file per table; a report has lists inside lists, which one flat CSV table can't hold. `utf-8-sig`, so Excel opens it correctly |
| `save_charts(folder)` | every chart as PNG |
| `export(folder)` | all of the above: `<name>.txt`, `<name>.json`, `*.csv`, `charts/*.png` |

**Period.** Every report takes `start` and `end` (both included; `None` means no limit). Events are taken from the period only, and balances are taken **at its end**, from `balance_after` in the journal: a report for 01.03 shows the money as it was that evening, not as it is now. Account statuses aren't in the journal, so they are always the current ones.

**Sections of each report:**

| Report | Sections (methods) | CSV | Charts |
|---|---|---|---|
| `ClientReport(bank, client)` | `client()`, `accounts()`, `operations()` (incoming transfers included, with the client's own balance after), `ranking()` (place in the bank), `risk()`, `balance_history()` | accounts, operations | 🥧 money by account, 📈 balance over time |
| `BankReport(bank, top_n=5)` | `overview()`, `by_currency()`, `by_account_type()`, `ranking()` (top-N), `transactions()`, `errors()`, `balance_history()` | ranking, by_currency, by_account_type, errors | 🥧 currencies, 🥧 transfer outcomes, 📊 top clients, 📊 errors, 📈 bank balance |
| `RiskReport(bank, min_level=WARNING, top_n=5)` | `summary()`, `rules()`, `blocking_combinations()`, `risky_clients()`, `blocked_transfers()`, `suspicious_operations()`, `security_events()`, `by_time()` | suspicious_operations, blocked_transfers, risky_clients, rules | 🥧 risk levels, 📊 rules, 📊 risky clients, 📊 risk per day (stacked) |

Risk levels are set only for transfers, so `summary()`, `rules()` and `by_time()` are about transfers; `suspicious_operations()` and `security_events()` cover the rest as well (large deposits, wrong passwords, night attempts).

A balance chart is drawn in steps, not a sloped line: a balance jumps at an operation and stays flat until the next one. Every series is converted to RUB, so accounts in different currencies share one axis. A chart with nothing to show (e.g. no transfers in the period) is left out, and a pie leaves out accounts in overdraft.

**Masking.** Account numbers are shown as `****1234` and phone numbers by their last 4 digits in every output, since reports get passed around.

**ReportBuilder:**

```python
builder = ReportBuilder(bank, output_dir="reports")
builder.client_report(client, start, end)   # -> ClientReport
builder.bank_report(start, end)             # -> BankReport
builder.risk_report(start, end)             # -> RiskReport

report = builder.risk_report()
builder.export_to_json(report)              # -> reports/risk/risk.json
builder.export_to_csv(report)               # -> reports/risk/*.csv
builder.save_charts(report)                 # -> reports/risk/charts/*.png
builder.export_all(start, end)              # bank + risk + every client, each into its own folder
```

The builder's `export_to_json` / `export_to_csv` / `save_charts` pass the report on to its own method of the same name. A path is optional: without it, the files go where `export_all()` puts them.

Charts are made with `matplotlib.figure.Figure` directly, not with `pyplot`: no window is ever opened (tests and servers are fine), and figures don't have to be closed.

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

Python 3.10+. The banking model itself uses only the standard library; the reports need matplotlib, the tests need pytest:

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux / macOS: source .venv/bin/activate
pip install -r requirements.txt
```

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
5. **Audit file**: the journal of the whole run is saved to `logs/audit_demo.jsonl` (created anew on every run). The demo prints one stored event, reads the file back and checks that it holds every event, that the events equal the ones in memory, that the reports built from the file are the same, and that a new bank started on the same file continues the journal.
6. **Reports (day 7)**: prints the risk report as text, a bank report for one day (01.03) and Dmitry's place in the ranking, then writes every report into `reports/`: `bank/`, `risk/` and a `client_<id>/` folder per client, each with txt, json, csv and `charts/*.png`. The folder is emptied first, because client ids are new on every run.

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

### Tests

```bash
python -m pytest tests
```

The report tests build a small bank with a known history (3 clients, transfers in two currencies, an external and a premium transfer, a wrong password, a night attempt and a blocked transfer) and check:

- every section of every report, and that the numbers agree with the bank (the sum by currency and by account type equals the total balance; the last point of a balance chart equals the current balance);
- the period: a report up to the end of the first day sees only the deposits;
- JSON reads back with exact amounts; CSV has one file per table with as many rows as the table; charts are real PNG files;
- `export_all()` writes a folder per report; no exported file holds a full account number or phone;
- an empty bank still gets its reports, just without charts.
