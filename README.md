# Banking System

A small banking model in Python: clients, several account types, and a `Bank` that ties them together with authentication, a night-time ban and an operations journal. All money is stored as `Decimal`.

## Project layout

```
src/banking_sys/
  utils.py   # enums, exceptions, Client, AbstractAccount
  main.py    # account types, Bank, OperationRecord, demo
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

### Accounts

All accounts have an 8-character number (generated if you don't supply one), a single currency (`RUB`, `USD`, `EUR`, `KZT`, `CNY`) and a status (`ACTIVE`, `FROZEN`, `CLOSED`).

| Class | What's special |
|---|---|
| `BankAccount` | Basic account: `deposit()`, `withdraw()`, `freeze()`, `unfreeze()`, `close()`. Withdrawal limit 1 000 000 per operation. |
| `SavingsAccount` | Minimum balance (default 1000) that a withdrawal can't go below; `apply_monthly_interest()` with a configurable rate (default 1%). |
| `PremiumAccount` | Overdraft (default 1000), fee of 10 on every withdrawal, withdrawal limit 5 000 000. |
| `InvestmentAccount` | `invest()` moves money into `STOCK`, `BOND` or `ETF`; `project_yearly_growth()` estimates the value in a year (10% / 4% / 7%). |

`get_account_info()` and `str()` mask the account number (and, in `get_account_info()`, the phone number), showing only the last 4 characters.

### Bank (`Bank`)

- **Clients**: `add_client()`, `authenticate_client()`, `search_accounts()`.
- **Accounts**: `open_account()`, `close_account()`, `freeze_account()`, `unfreeze_account()`.
- **Money**: `deposit()`, `withdraw()`.
- **Reports**: `get_total_balance()` sums all accounts in RUB using fixed rates (USD 90, EUR 100, KZT 0.18, CNY 12.5).
- **Journal**: every operation is written to an `OperationRecord`. `get_log(suspicious_only=True)` returns only suspicious ones: wrong passwords, unknown client IDs, operations at night, and amounts of 100 000 or more.
- **Night ban**: operations are forbidden from 00:00 to 05:00, except `freeze_account()`, so a client can freeze a stolen card at any time. The clock is passed in as `Bank(now=...)`, so tests can simulate any time.

### Exceptions

`AccountError` is the base class, with `AccountFrozenError`, `AccountClosedError`, `InvalidOperationError` and `InsufficientFundsError` below it.

## Rules

| Action | Fails when |
|---|---|
| any `Bank` operation | client isn't added to the bank, is blocked, or isn't authenticated |
| any `Bank` operation except freeze | it's between 00:00 and 05:00 |
| any operation on an account | the account belongs to another client or doesn't exist |
| `deposit` / `withdraw` | account is frozen or closed, or amount ≤ 0 |
| `withdraw` | not enough funds (minimum balance for savings, overdraft + fee for premium), or amount is above the limit |
| `close` | balance isn't zero |
| `freeze` / `unfreeze` | account is closed |
| `authenticate_client` | client is blocked (even with the correct password) |

## Usage

No dependencies beyond the standard library (Python 3.10+). Run the demo:

```bash
python src/banking_sys/main.py
```

The demo creates two clients, opens three accounts for each, and walks through the edge cases: a client under 18, logging in with a wrong password until the client is blocked, actions by a blocked client, depositing to a frozen account, and finally prints the suspicious journal records and the total bank balance.
