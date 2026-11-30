
## Features

- **Account owners**: an immutable `Owner` with a name and phone number.
- **Account numbers**: 8-character IDs, generated automatically if you don't supply one.
- **Statuses**: `ACTIVE`, `FROZEN`, `CLOSED`, with `freeze()`, `unfreeze()` and `close()`.
- **Currencies**: `RUB`, `USD`, `EUR`, `KZT`, `CNY`. Each account holds a single currency.
- **Operations**: `deposit()` and `withdraw()`, validated against status, amount and balance (the currency is stored on the account itself).
- **Safe output**: `get_account_info()` masks the account number and phone number, showing only the last 4 characters.
- **Exceptions**: `AccountError` is the base class, with `AccountFrozenError`, `AccountClosedError`, `InvalidOperationError` and `InsufficientFundsError` below it.

## Usage

Run the demo:

```bash
python src/banking_sys/main.py
```

In the demo it is shown how the programm works around some corner cases like depositing money  to the frozen account, or trying to withdrawl from empty account. 


## Rules

| Action | Fails when |
|---|---|
| `deposit` / `withdraw` | account is frozen or closed, amount ≤ 0, or currency doesn't match |
| `withdraw` | balance is lower than the amount |
| `close` | balance isn't zero |
| `freeze` / `unfreeze` | account is closed |


