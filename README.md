# banking_sys

A simple bank account model in Python. It covers account statuses, currencies, deposits and withdrawals, and domain-specific errors.

## Features

- **Account owners**: an immutable `Owner` with a name and phone number.
- **Account numbers**: 8-character IDs, generated automatically if you don't supply one.
- **Statuses**: `ACTIVE`, `FROZEN`, `CLOSED`, with `freeze()`, `unfreeze()` and `close()`.
- **Currencies**: `RUB`, `USD`, `EUR`, `KZT`, `CNY`. Each account holds a single currency.
- **Operations**: `deposit()` and `withdraw()`, validated against status, amount, balance and currency.
- **Safe output**: `get_account_info()` masks the account number and phone number, showing only the last 4 characters.
- **Exceptions**: `AccountError` is the base class, with `AccountFrozenError`, `AccountClosedError`, `InvalidOperationError` and `InsufficientFundsError` below it.

## Project structure

```
banking_sys/
├── src/banking_sys/
│   ├── main.py      # Account model, enums, exceptions, demo
│   ├── models.py
│   └── utils.py
├── tests/
│   └── test_main.py
├── docs/
│   └── algorithm.md
└── requirements.txt
```

## Requirements

- Python 3.10+
- [`attrs`](https://pypi.org/project/attrs/)

```bash
pip install attrs
```

## Usage

Run the demo:

```bash
python src/banking_sys/main.py
```

Example:

```python
from banking_sys.main import BankAccount, Owner, Currency

owner = Owner(name="John Doe", phone_number="+1234567890")
account = BankAccount(owner=owner, currency=Currency.USD)

account.deposit(100, Currency.USD)
account.withdraw(30, Currency.USD)
print(account.get_account_info())
# {'account_number': '****XXXX', 'owner': 'John Doe', 'phone_number': '*******7890',
#  'balance': '70', 'currency': 'USD', 'status': 'active'}
```

## Rules

| Action | Fails when |
|---|---|
| `deposit` / `withdraw` | account is frozen or closed, amount ≤ 0, or currency doesn't match |
| `withdraw` | balance is lower than the amount |
| `close` | balance isn't zero |
| `freeze` / `unfreeze` | account is closed |

## Tests

```bash
pytest tests/
```
