"""Days 6-7: the whole banking system in action, then its reports.

One simulated period on a hand-moved clock:
  setup (day 0)  -> clients, accounts, deposits
  day 1          -> normal transfers, errors, a burst of frequent transfers, large / new-account transfers
  night          -> a rejected night attempt, a scheduled transfer moved to the morning
  day 2          -> dangerous transfers are blocked, the queue is drained
then user scenarios, statistics, the audit file and (day 7) the reports with charts.
"""
import json
import shutil
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from main import Bank, SavingsAccount, PremiumAccount, InvestmentAccount
from models import TransactionStatus
from reports import ReportBuilder
from utils import AccountError, AuditLog, AuditReport, Currency

# the journal is kept in memory and in this file; banking_sys/logs/ is next to src/
AUDIT_FILE = Path(__file__).resolve().parents[2] / "logs" / "audit_demo.jsonl"
# day 7 reports: txt, json, csv and png charts, one folder per report
REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports"

MARKS = {  # how each transfer event is shown in the log
    "TRANSFER_CREATED": "[queue] ",
    "TRANSFER_COMPLETED": "[done]  ",
    "TRANSFER_POSTPONED": "[wait]  ",
    "TRANSFER_FAILED": "[FAIL]  ",
    "TRANSFER_BLOCKED": "[BLOCK] ",
    "TRANSFER_REJECTED": "[REJECT]",  # refused before it got into the queue
}


class FakeClock:
    """A clock moved by hand: the bank asks it for the time instead of datetime.now(),
    so the demo can jump to the night, an hour later for a retry, the next morning."""

    def __init__(self, start: datetime):
        self._now = start

    def now(self) -> datetime:
        return self._now

    def set(self, moment: datetime):
        self._now = moment


def check(description, condition):
    print(f"  {'OK' if condition else 'FAIL'}: {description}")


def main():
    clock = FakeClock(datetime(2026, 2, 27, 10, 0))  # two days before the transfers
    # a fresh file on every run: an existing one would be loaded and the demo would continue the old journal
    AUDIT_FILE.unlink(missing_ok=True)
    bank = Bank(now=clock.now, audit_path=AUDIT_FILE)
    report = AuditReport(bank.audit_log)

    # ------------------------------------------------------------------ setup
    print("=== Setup: bank, 7 clients, 14 accounts (+1 opened during the day) ===")
    people = {
        "misha": ("Mikhail Sidorov", "1990-05-10", "+79001112233"),
        "irina": ("Irina Gofman", "1985-11-20", "+9952025550123"),
        "cate": ("Cate Wizlepoof", "1992-02-14", "+99547700900123"),
        "dmitry": ("Dmitry Egorov", "1978-07-01", "+79005556677"),
        "elena": ("Elena Elenovna", "1988-09-30", "+79007778899"),
        "evlampi": ("Evlampi Aliyev", "1995-12-05", "+794501234567"),
        "grisha": ("Grisha Eger", "2000-03-21", "+221012345678"),
    }
    c = {}
    for key, (name, dob, phone) in people.items():
        c[key] = bank.register_client(name=name, password=f"{key}_pass1", DOB=dob,
                                      phone_number=phone, email=f"{key}@example.com")
        bank.authenticate_client(c[key].client_id, f"{key}_pass1")

    acc = {
        "m_rub": bank.create_account(c["misha"]),
        "m_usd": bank.create_account(c["misha"], currency=Currency.USD),
        "m_sav": bank.create_account(c["misha"], SavingsAccount),
        "i_rub": bank.create_account(c["irina"]),
        "i_prem": bank.create_account(c["irina"], PremiumAccount),
        "c_rub": bank.create_account(c["cate"]),
        "c_eur": bank.create_account(c["cate"], currency=Currency.EUR),
        "d_rub": bank.create_account(c["dmitry"]),
        "d_inv": bank.create_account(c["dmitry"], InvestmentAccount),
        "e_rub": bank.create_account(c["elena"]),
        "e_cny": bank.create_account(c["elena"], currency=Currency.CNY),
        "v_rub": bank.create_account(c["evlampi"]),
        "g_rub": bank.create_account(c["grisha"]),
        "g_old": bank.create_account(c["grisha"]),
    }
    deposits = {"m_rub": 300000, "m_usd": 2000, "m_sav": 50000, "i_rub": 80000, "i_prem": 5000,
                "c_rub": 40000, "c_eur": 1500, "d_rub": 60000, "d_inv": 200000, "e_rub": 250000,
                "e_cny": 10000, "v_rub": 400000, "g_rub": 20000}
    for key, amount in deposits.items():
        bank.deposit(acc[key].client, acc[key].account_number, amount)
    bank.close_account(c["grisha"], acc["g_old"].account_number)    # recipient that is closed
    bank.freeze_account(c["elena"], acc["e_cny"].account_number)   # recipient that is frozen for a while
    total_start = bank.get_total_balance()
    print(f"  {len(c)} clients, {len(acc)} accounts, total balance {total_start} RUB")

    # ------------------------------------------------------------------ helpers
    def label(account, kind=None):
        kind = kind or type(account).__name__.replace("Account", "")
        currency = f"/{account.currency.value}" if account.currency is not Currency.RUB else ""
        return f"{account.client.name.split()[0]}:{kind}{currency}"

    owner = {a.account_number: label(a) for a in acc.values()}
    shown = [len(bank.audit_log)]  # journal position already printed

    def who(number):
        return owner.get(number, number or "?")

    def transfer(sender_key, to, amount, **kwargs):
        sender = acc[sender_key]
        to_number = acc[to].account_number if to in acc else to
        return bank.transfer(sender.client, sender.account_number, to_number, amount,
                             external=to_number.startswith("EXT-"), **kwargs)

    def show(event):
        fee = f" +fee {event.fee}" if event.fee else ""
        risk = f" risk={event.risk_level.name}" if event.risk_level and event.risk_level.name != "LOW" else ""
        message = f" - {event.message}" if event.message else ""
        print(f"    {event.timestamp:%d.%m %H:%M} {MARKS.get(event.action, event.action)} "
              f"{who(event.account_number)} -> {who(event.counterparty_account)} "
              f"{event.amount} {event.currency.value if event.currency else 'RUB'}{fee}{risk}{message}")

    def run_round(title, at, make_transfers=lambda: None):
        clock.set(at)
        print(f"\n--- {at:%d.%m %H:%M} {title} ---")
        make_transfers()
        bank.process_transfers()
        for event in bank.audit_log.events[shown[0]:]:
            if event.action.startswith("TRANSFER"):
                show(event)
        shown[0] = len(bank.audit_log)

    # ------------------------------------------------------------------ simulation
    print("\n=== Simulation ===")
    tx = {}

    def normal_day():
        tx["m->i"] = transfer("m_rub", "i_rub", 5000)
        tx["i->c"] = transfer("i_rub", "c_rub", 3000)
        tx["c->d"] = transfer("c_rub", "d_rub", 2500)
        tx["d->e"] = transfer("d_rub", "e_rub", 4000)
        tx["e->g"] = transfer("e_rub", "g_rub", 7000)
        tx["g->m"] = transfer("g_rub", "m_rub", 1500)
        tx["usd->eur"] = transfer("m_usd", "c_eur", 100)            # USD -> EUR conversion
        tx["eur->rub"] = transfer("c_eur", "e_rub", 50)             # EUR -> RUB conversion
        tx["premium"] = transfer("i_prem", "m_rub", 1000)           # premium account takes its own fee
        tx["external 1%"] = transfer("v_rub", "EXT-40817810", 20000)  # fee 1% = 200
        tx["external min"] = transfer("e_rub", "EXT-11122233", 3000)  # fee: minimum 50 RUB
        tx["scheduled"] = transfer("g_rub", "i_rub", 500, scheduled_at=datetime(2026, 3, 2, 2, 0))
    run_round("normal transfers", datetime(2026, 3, 1, 9, 0), normal_day)

    def errors():
        tx["no money"] = transfer("g_rub", "i_rub", 50000)           # retried, then fails
        tx["no recipient"] = transfer("m_rub", "NOSUCH01", 1000)      # fails at once
        tx["closed"] = transfer("i_rub", "g_old", 1000)               # fails at once
        tx["frozen"] = transfer("d_rub", "e_cny", 1200)               # retried until unfrozen
        tx["min balance"] = transfer("m_sav", "c_rub", 49500)         # savings keeps 1000: retried, fails
        tx["ok"] = transfer("v_rub", "m_rub", 15000)
    run_round("errors", datetime(2026, 3, 1, 11, 0), errors)

    def burst():
        bank.unfreeze_account(c["elena"], acc["e_cny"].account_number)  # the frozen transfer can go now
        for i in range(7):
            tx[f"burst {i}"] = transfer("c_rub", "m_rub", 200)
    run_round("Cate makes 7 transfers within an hour; retries", datetime(2026, 3, 1, 13, 0), burst)

    clock.set(datetime(2026, 3, 1, 14, 0))
    acc["d_new"] = bank.create_account(c["dmitry"])
    owner[acc["d_new"].account_number] = label(acc["d_new"], "New")

    def risky():
        tx["new account"] = transfer("i_rub", "d_new", 2000)
        tx["large 1"] = transfer("v_rub", "e_rub", 150000)
        tx["large 2"] = transfer("m_rub", "d_rub", 120000)
        tx["normal"] = transfer("e_rub", "i_rub", 900)
    run_round("large amounts and a new account; last retries", datetime(2026, 3, 1, 15, 0), risky)

    def night():
        try:
            transfer("v_rub", "m_rub", 500)
        except AccountError as e:
            print(f"    Evlampi at night: {e}")
    run_round("night: attempt is rejected, the scheduled transfer waits for 05:00",
              datetime(2026, 3, 2, 2, 0), night)

    def dangerous():
        tx["night + large"] = transfer("v_rub", "i_rub", 200000)       # blocked
        tx["new + large"] = transfer("e_rub", "d_new", 110000)         # blocked
        tx["night only"] = transfer("v_rub", "g_rub", 300)             # one rule: marked, not blocked
        tx["d->c"] = transfer("d_rub", "c_rub", 1000)
        tx["rub->usd"] = transfer("i_rub", "m_usd", 9000)              # RUB -> USD conversion
    run_round("dangerous transfers are blocked", datetime(2026, 3, 2, 9, 0), dangerous)

    while bank.pending_transfers():  # nothing should be left, but drain to be sure
        run_round("retries", min(t.scheduled_at for t in bank.pending_transfers()))

    # ------------------------------------------------------------------ user scenarios
    dmitry, evlampi = c["dmitry"], c["evlampi"]
    print("\n=== User scenarios ===")
    print(f"\n{dmitry.name}: accounts")
    for account in bank.search_accounts(dmitry.client_id):
        info = account.get_account_info()
        print(f"    {who(account.account_number):<16} {info['account_number']}  "
              f"{account.get_balance():>12} {account.currency.value}  {info['status']}")

    print(f"\n{dmitry.name}: history")
    history = dmitry.history(bank.audit_log)
    for event in history:
        if event.action.startswith("TRANSFER") and event.action != "TRANSFER_CREATED":
            show(event)
        elif not event.action.startswith("TRANSFER"):
            account = who(event.account_number) if event.account_number else ""
            print(f"    {event.timestamp:%d.%m %H:%M} {event.action:<12} {account} {event.amount or ''} {event.message}")

    print(f"\n{evlampi.name}: suspicious operations")
    for r in report.suspicious_operations(evlampi.client_id):
        reasons = f" ({', '.join(r['risk_reasons'])})" if r["risk_reasons"] else ""
        route = who(r["account"]) + (f" -> {who(r['counterparty'])}" if r["counterparty"] else "")
        print(f"    {r['time']:%d.%m %H:%M} {r['level']:<8} {r['action']:<18} {route} {r['amount']}{reasons} {r['message']}")

    print(f"\n{evlampi.name}: risk profile")
    profile = report.client_risk_profile(evlampi.client_id)
    for key, value in profile.items():
        if key != "suspicious_operations":
            print(f"    {key}: {value}")

    # ------------------------------------------------------------------ reports
    print("\n=== Reports ===")
    print("\nTop-3 clients by total balance (RUB)")
    ranking = bank.get_clients_ranking()
    for place, (client, total) in enumerate(ranking[:3], start=1):
        print(f"    {place}. {client.name:<16} {total:>12}")

    print("\nTransaction statistics")
    stats = report.transaction_stats()
    for key, value in stats.items():
        print(f"    {key}: {value}")

    print("\nError statistics")
    errors_report = report.error_stats()
    print(f"    {errors_report['errors_total']} errors of {errors_report['events_total']} events "
          f"(share {errors_report['error_share']})")
    for r in errors_report["errors"]:
        print(f"    {r['count']:>3}  {r['action']:<18} {r['error']}")

    total_end = bank.get_total_balance()
    print(f"\nTotal bank balance: {total_end} RUB (at start {total_start} RUB)")

    # ------------------------------------------------------------------ audit file
    print("\n=== Audit file ===")
    lines = AUDIT_FILE.read_text(encoding="utf-8").splitlines()
    print(f"  {AUDIT_FILE}")
    print(f"  {len(lines)} lines, {AUDIT_FILE.stat().st_size} bytes; a blocked transfer as it is stored:")
    blocked_line = next(line for line in lines if '"TRANSFER_BLOCKED"' in line)
    print("    " + json.dumps(json.loads(blocked_line), ensure_ascii=False, indent=2).replace("\n", "\n    "))

    print("\n  Read back, as after a restart of the program:")
    loaded = AuditLog.load(AUDIT_FILE)
    check(f"every event is in the file ({len(loaded)} of {len(bank.audit_log)})",
          len(loaded) == len(bank.audit_log) == len(lines))
    check("events read back are equal to the ones in memory (amounts, time, risk)",
          loaded.events == bank.audit_log.events)
    loaded_report = AuditReport(loaded)
    check("reports from the file are the same as from memory",
          loaded_report.transaction_stats() == stats and loaded_report.error_stats() == errors_report
          and loaded_report.client_risk_profile(evlampi.client_id) == profile)
    restarted = Bank(now=clock.now, audit_path=AUDIT_FILE)  # a new bank on the same file goes on with the journal
    check("a bank started on the same file continues the journal",
          restarted.audit_log.events == bank.audit_log.events)

    # ------------------------------------------------------------------ day 7: reports and charts
    print("\n=== Reports (day 7) ===")
    # client ids are new on every run, so old client folders would pile up: start from an empty folder
    shutil.rmtree(REPORTS_DIR, ignore_errors=True)
    builder = ReportBuilder(bank, REPORTS_DIR)

    print("\n" + builder.risk_report().to_text())

    day1 = builder.bank_report(start=datetime(2026, 3, 1, 0, 0), end=datetime(2026, 3, 1, 23, 59))
    overview, transfers = day1.overview(), day1.transactions()
    print(f"\nBank report for one day ({day1.period_label()}):")
    print(f"    balance at the end of the day: {overview['total_balance_rub']} RUB")
    print(f"    transfers: {transfers['by_outcome']}, volume {transfers['volume_rub']} RUB")

    dmitry_report = builder.client_report(dmitry)
    print(f"\n{dmitry.name}: place {dmitry_report.ranking()['place']} of {dmitry_report.ranking()['of']}, "
          f"{len(dmitry_report.operations())} operations")

    paths = builder.export_all()
    print(f"\nFiles written to {REPORTS_DIR}:")
    for folder in sorted({p.parent for p in paths if p.parent.name != "charts"}):
        files = [p for p in paths if folder in (p.parent, p.parent.parent)]
        kinds = ", ".join(f"{sum(p.suffix == ext for p in files)} {ext[1:]}" for ext in (".txt", ".json", ".csv", ".png"))
        print(f"    {folder.name + '/':<18} {kinds}")
    check("every file exists and is not empty", all(p.exists() and p.stat().st_size > 0 for p in paths))
    check("bank report total = bank total", builder.bank_report().overview()["total_balance_rub"] == total_end)

  
if __name__ == "__main__":
    main()
