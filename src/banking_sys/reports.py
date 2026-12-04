"""Day 7: reports and charts.

    Report                  abstract parent: the period, and every output format written once
    ├── ClientReport        one client: accounts, operations, place in the ranking, risk, balance over time
    ├── BankReport          the whole bank: money by currency and account type, top clients, transfers, errors
    └── RiskReport          risk analyzer results: levels, rules, risky clients, blocked transfers, security
    ReportBuilder           facade: knows the bank, makes the reports, exports all of them at once

A subclass says WHAT is in the report (build, tables, charts); Report says HOW it is written
(text, JSON, CSV, PNG). A new kind of report is one new class; the export code doesn't change.
"""
import csv
import json
from abc import ABC, abstractmethod
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path

import charts
from main import Bank, BankAccount
from utils import (AuditEvent, AuditLog, AuditReport, Client, Currency, ImportanceLevels, RiskLevel,
                   convert, is_night_attempt)

ZERO = Decimal("0")


def mask(number: str | None) -> str | None:
    """Only the last 4 characters of an account number: a report may be passed around."""
    return BankAccount.mask_all_but_last(number, 4) if number else None


def _plain(value):
    """A value as JSON can store it: money as a string (Decimal keeps every digit), time in ISO format."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, Enum):
        return value.name
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError(f"{type(value).__name__} can't be written to a report")


def _cell(value) -> str:
    """A value as one CSV / text cell."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return f"{value:%Y-%m-%d %H:%M}"
    if isinstance(value, (list, tuple)):
        return "; ".join(_cell(v) for v in value)
    if isinstance(value, Enum):
        return value.name
    return str(value)


class Report(ABC):
    """Parent of all reports. start / end limit the period (None: no limit, both ends included).

    Balances are taken at the end of the period: from balance_after in the journal, so a report
    for March shows the money as it was on 31.03, not as it is today."""
    title = "Report"
    TEXT_ROWS = 15  # rows of a table shown in the text report; files get all rows

    def __init__(self, bank: Bank, start: datetime | None = None, end: datetime | None = None):
        if start is not None and end is not None and start > end:
            raise ValueError("Period start is after its end.")
        self._bank = bank
        self._start = start
        self._end = end

    @property
    def name(self) -> str:
        """Short name for files and folders."""
        return type(self).__name__.removesuffix("Report").lower()

    # ------------------------------------------------------------ what is in the report: subclasses

    @abstractmethod
    def build(self) -> dict:
        """The whole report: {section: content}."""

    @abstractmethod
    def tables(self) -> dict[str, list[dict]]:
        """{table name: rows}: the flat parts of the report, one CSV file each."""

    @abstractmethod
    def charts(self) -> dict:
        """{file name: Figure}. A chart with nothing to show is left out."""

    # ------------------------------------------------------------ how it is written: once for every report

    def to_text(self) -> str:
        lines = [f"{self.title} ({self.period_label()})", "=" * 60]
        for section, content in self.build().items():
            lines.append("")
            lines.append(f"[{section}]")
            lines.extend(self._text_lines(content, indent=2))
        return "\n".join(lines)

    def export_to_json(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        report = {"report": self.title, "period": self.period(), **self.build()}
        path.write_text(json.dumps(report, default=_plain, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def export_to_csv(self, folder: str | Path) -> list[Path]:
        """One file per table. utf-8-sig: Excel opens it with the right encoding."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        paths = []
        for name, rows in self.tables().items():
            path = folder / f"{name}.csv"
            columns = list(dict.fromkeys(key for row in rows for key in row))  # all keys, in order of appearance
            with path.open("w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=columns)
                writer.writeheader()  # an empty table is a file with no lines at all: no columns are known
                writer.writerows({key: _cell(row.get(key)) for key in columns} for row in rows)
            paths.append(path)
        return paths

    def save_charts(self, folder: str | Path) -> list[Path]:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        paths = []
        for name, figure in self.charts().items():
            path = folder / f"{name}.png"
            figure.savefig(path)
            paths.append(path)
        return paths

    def export(self, folder: str | Path) -> list[Path]:
        """Everything at once: folder/<name>.txt, <name>.json, the CSV tables and charts/*.png."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        text = folder / f"{self.name}.txt"
        text.write_text(self.to_text(), encoding="utf-8")
        return [text, self.export_to_json(folder / f"{self.name}.json"),
                *self.export_to_csv(folder), *self.save_charts(folder / "charts")]

    # ------------------------------------------------------------ period

    def period(self) -> dict:
        return {"start": self._start, "end": self._end}

    def period_label(self) -> str:
        if self._start is None and self._end is None:
            return "all time"
        start = f"{self._start:%d.%m.%Y %H:%M}" if self._start else "beginning"
        end = f"{self._end:%d.%m.%Y %H:%M}" if self._end else "now"
        return f"{start} - {end}"

    def _in_period(self, moment: datetime) -> bool:
        return (self._start is None or moment >= self._start) and (self._end is None or moment <= self._end)

    def _events(self) -> list[AuditEvent]:
        return [e for e in self._bank.audit_log if self._in_period(e.timestamp)]

    def _audit(self) -> AuditReport:
        """The ready-made statistics of AuditReport, but over this period only."""
        return AuditReport(AuditLog.from_events(self._events()))

    # ------------------------------------------------------------ bank data at the end of the period

    def _clients(self) -> list[Client]:
        """Clients that already existed at the end of the period, in the order they were added."""
        added = {e.client_id: e.timestamp for e in self._bank.audit_log.filter_by_action("ADD_CLIENT")}
        clients = [client for client, _ in self._bank.get_clients_ranking()]
        clients.sort(key=lambda c: added.get(c.client_id, datetime.min))
        return [c for c in clients if self._end is None or added.get(c.client_id, datetime.min) <= self._end]

    def _accounts(self, client: Client) -> list[BankAccount]:
        """Accounts of the client that were already open at the end of the period."""
        opened = {e.account_number: e.timestamp for e in self._bank.audit_log.filter_by_action("OPEN_ACCOUNT")}
        return [a for a in self._bank.search_accounts(client.client_id)
                if self._end is None or opened.get(a.account_number, datetime.min) <= self._end]

    def _balance_changes(self, numbers: set[str]):
        """(time, account number, balance after) for every operation that changed one of these accounts."""
        for e in self._bank.audit_log:
            if e.balance_after is not None and e.account_number in numbers:
                yield e.timestamp, e.account_number, e.balance_after
            if e.counterparty_balance_after is not None and e.counterparty_account in numbers:
                yield e.timestamp, e.counterparty_account, e.counterparty_balance_after

    def _balance_at_end(self, account: BankAccount) -> Decimal:
        if self._end is None:
            return account.get_balance()
        balance = ZERO
        for moment, _, after in self._balance_changes({account.account_number}):
            if moment <= self._end:
                balance = after
        return balance

    def _total_rub(self, client: Client) -> Decimal:
        return sum((convert(self._balance_at_end(a), a.currency, Currency.RUB) for a in self._accounts(client)), ZERO)

    def _ranking(self) -> list[tuple[Client, Decimal]]:
        """Clients by their total in RUB at the end of the period, richest first."""
        return sorted(((c, self._total_rub(c)) for c in self._clients()), key=lambda pair: pair[1], reverse=True)

    def _balance_history(self, accounts: list[BankAccount], labels: dict[str, str]) -> dict[str, list]:
        """{series name: [(time, balance in RUB)]}: one series per account and "total".
        Converted to RUB, so accounts in different currencies can be drawn on one axis."""
        currency = {a.account_number: a.currency for a in accounts}
        current: dict[str, Decimal] = {}
        series: dict[str, list] = {labels[n]: [] for n in currency} | {"total": []}

        def add_point(moment, number=None):
            if number is not None:
                series[labels[number]].append((moment, convert(current[number], currency[number], Currency.RUB)))
            total = sum((convert(b, currency[n], Currency.RUB) for n, b in current.items()), ZERO)
            if series["total"] and series["total"][-1][0] == moment:
                series["total"][-1] = (moment, total)  # several operations at the same minute: one point
            else:
                series["total"].append((moment, total))

        changes = sorted(self._balance_changes(set(currency)), key=lambda change: change[0])
        if self._start is not None:  # the line starts with the balances as they were when the period began
            for moment, number, after in changes:
                if moment < self._start:
                    current[number] = after
            for number in current:
                series[labels[number]].append((self._start, convert(current[number], currency[number], Currency.RUB)))
            add_point(self._start)
        for moment, number, after in changes:
            if self._in_period(moment):
                current[number] = after
                add_point(moment, number)
        # every line goes on flat up to the end of the period (or the last operation shown): an account
        # that didn't change after its deposit is a flat line, not a dot where the deposit was
        last = self._end or max((points[-1][0] for points in series.values() if points), default=None)
        for points in series.values():
            if points and points[-1][0] < last:
                points.append((last, points[-1][1]))
        return series

    @staticmethod
    def _account_label(account: BankAccount) -> str:
        kind = type(account).__name__.removesuffix("Account") or "Bank"
        return f"{kind} {account.currency.value} {mask(account.account_number)}"

    @staticmethod
    def _event_row(e: AuditEvent, own: set[str] = frozenset()) -> dict:
        """One journal event as a table row. own: accounts of the client the report is about,
        to show the balance of THEIR side of a transfer."""
        if e.counterparty_account in own and e.account_number not in own:
            balance = e.counterparty_balance_after  # an incoming transfer
        else:
            balance = e.balance_after
        return {
            "time": e.timestamp, "action": e.action, "level": e.level.name, "success": e.success,
            "client_id": e.client_id, "account": mask(e.account_number), "counterparty": mask(e.counterparty_account),
            "amount": e.amount, "currency": e.currency.value if e.currency else None, "fee": e.fee or None,
            "balance_after": balance, "risk": e.risk_level.name if e.risk_level else None,
            "risk_reasons": list(e.risk_reasons), "message": e.message,
        }

    def _text_lines(self, content, indent: int) -> list[str]:
        pad = " " * indent
        if isinstance(content, dict):
            lines = []
            for key, value in content.items():
                if isinstance(value, (dict, list)) and value:
                    lines.append(f"{pad}{key}:")
                    lines.extend(self._text_lines(value, indent + 2))
                else:
                    lines.append(f"{pad}{key}: {_cell(value) if value not in ({}, []) else '-'}")
            return lines
        if isinstance(content, list) and content and all(isinstance(row, dict) for row in content):
            return self._text_table(content, pad)
        return [f"{pad}{_cell(content) or '-'}"]

    def _text_table(self, rows: list[dict], pad: str) -> list[str]:
        columns = [c for c in dict.fromkeys(k for row in rows for k in row)
                   if any(row.get(c) not in (None, "", []) for row in rows)]  # empty columns only take space
        shown = [[_cell(row.get(c))[:40] for c in columns] for row in rows[:self.TEXT_ROWS]]
        widths = [max(len(c), *(len(r[i]) for r in shown)) for i, c in enumerate(columns)]
        lines = [pad + "  ".join(c.ljust(w) for c, w in zip(columns, widths))]
        lines += [pad + "  ".join(v.ljust(w) for v, w in zip(r, widths)) for r in shown]
        if len(rows) > self.TEXT_ROWS:
            lines.append(f"{pad}... {len(rows) - self.TEXT_ROWS} more rows in the CSV / JSON files")
        return lines


class ClientReport(Report):
    title = "Client report"

    def __init__(self, bank: Bank, client: Client, start: datetime | None = None, end: datetime | None = None):
        super().__init__(bank, start, end)
        self._client = client

    @property
    def name(self) -> str:
        return f"client_{self._client.client_id}"

    def client(self) -> dict:
        return {"client_id": self._client.client_id, "name": self._client.name,
                "phone": mask(self._client.phone_number), "status": self._client.client_status.value}

    def accounts(self) -> list[dict]:
        rows = []
        for account in self._accounts(self._client):
            balance = self._balance_at_end(account)
            rows.append({
                "account": mask(account.account_number), "type": type(account).__name__,
                "currency": account.currency.value, "balance": balance,
                "balance_rub": convert(balance, account.currency, Currency.RUB),
                "status": account.get_account_info()["status"],  # statuses are not in the journal: current one
            })
        return rows

    def operations(self) -> list[dict]:
        own = set(self._client.account_numbers)
        return [self._event_row(e, own) for e in self._client.history(self._events())]

    def ranking(self) -> dict:
        ranking = self._ranking()
        place = next((i for i, (c, _) in enumerate(ranking, start=1) if c is self._client), None)
        return {"place": place, "of": len(ranking), "total_rub": self._total_rub(self._client)}

    def risk(self) -> dict:
        profile = self._audit().client_risk_profile(self._client.client_id)
        profile.pop("client_id")
        profile["suspicious_operations"] = [self._event_row(e) for e in self._events()
                                            if e.client_id == self._client.client_id
                                            and e.level >= ImportanceLevels.WARNING]
        return profile

    def balance_history(self) -> dict[str, list]:
        accounts = self._accounts(self._client)
        return self._balance_history(accounts, {a.account_number: self._account_label(a) for a in accounts})

    def build(self) -> dict:
        return {"client": self.client(), "ranking": self.ranking(), "accounts": self.accounts(),
                "risk": self.risk(), "operations": self.operations()}

    def tables(self) -> dict[str, list[dict]]:
        return {"accounts": self.accounts(), "operations": self.operations()}

    def charts(self) -> dict:
        result = {}
        positive = [a for a in self.accounts() if a["balance_rub"] > 0]  # a pie can't show an overdraft
        if positive:
            result["accounts"] = charts.pie(f"{self._client.name}: money by account (RUB)",
                                            [f"{a['type']} {a['currency']} {a['account']}" for a in positive],
                                            [a["balance_rub"] for a in positive])
        history = self.balance_history()
        if any(len(points) > 1 for points in history.values()):
            result["balance"] = charts.balance_steps(f"{self._client.name}: balance over time (RUB)",
                                                     history, highlight="total")
        return result


class BankReport(Report):
    title = "Bank report"

    def __init__(self, bank: Bank, start: datetime | None = None, end: datetime | None = None, top_n: int = 5):
        super().__init__(bank, start, end)
        self._top_n = top_n

    def _all_accounts(self) -> list[BankAccount]:
        return [a for client in self._clients() for a in self._accounts(client)]

    def overview(self) -> dict:
        accounts = self._all_accounts()
        statuses = Counter(a.get_account_info()["status"] for a in accounts)
        return {
            "clients": len(self._clients()),
            "accounts": len(accounts),
            "accounts_by_status_now": dict(statuses),  # statuses are not in the journal: current ones
            "total_balance_rub": sum((convert(self._balance_at_end(a), a.currency, Currency.RUB)
                                      for a in accounts), ZERO),
        }

    def _group(self, key) -> list[dict]:
        groups: dict[str, dict] = {}
        for account in self._all_accounts():
            balance = self._balance_at_end(account)
            group = groups.setdefault(key(account), {"accounts": 0, "balance_rub": ZERO})
            group["accounts"] += 1
            group["balance_rub"] += convert(balance, account.currency, Currency.RUB)
        total = sum((g["balance_rub"] for g in groups.values()), ZERO)
        return [{"name": name, **g, "share": round(float(g["balance_rub"] / total), 3) if total else 0.0}
                for name, g in sorted(groups.items(), key=lambda item: item[1]["balance_rub"], reverse=True)]

    def by_currency(self) -> list[dict]:
        return self._group(lambda a: a.currency.value)

    def by_account_type(self) -> list[dict]:
        return self._group(lambda a: type(a).__name__)

    def ranking(self) -> list[dict]:
        return [{"place": place, "client_id": client.client_id, "name": client.name, "total_rub": total}
                for place, (client, total) in enumerate(self._ranking()[:self._top_n], start=1)]

    def transactions(self) -> dict:
        return self._audit().transaction_stats()

    def errors(self) -> dict:
        return self._audit().error_stats()

    def balance_history(self) -> list[tuple[datetime, Decimal]]:
        accounts = self._all_accounts()
        return self._balance_history(accounts, {a.account_number: a.account_number for a in accounts})["total"]

    def build(self) -> dict:
        return {"overview": self.overview(), "by_currency": self.by_currency(),
                "by_account_type": self.by_account_type(), "top_clients": self.ranking(),
                "transactions": self.transactions(), "errors": self.errors()}

    def tables(self) -> dict[str, list[dict]]:
        return {"ranking": self.ranking(), "by_currency": self.by_currency(),
                "by_account_type": self.by_account_type(), "errors": self.errors()["errors"]}

    def charts(self) -> dict:
        result = {}
        currencies = [g for g in self.by_currency() if g["balance_rub"] > 0]
        if currencies:
            result["currencies"] = charts.pie("Money by currency (RUB)", [g["name"] for g in currencies],
                                              [g["balance_rub"] for g in currencies])
        outcomes = {k: v for k, v in self.transactions()["by_outcome"].items() if v}
        if outcomes:
            result["outcomes"] = charts.pie("Transfers by outcome", list(outcomes), list(outcomes.values()),
                                            colors={"completed": "#55A868", "failed": "#DD8452",
                                                    "blocked": "#C44E52", "pending": "#8C8C8C"})
        top = self.ranking()
        if top:
            result["top_clients"] = charts.bar(f"Top-{len(top)} clients by balance", [r["name"] for r in top],
                                               [r["total_rub"] for r in top], horizontal=True,
                                               xlabel="RUB", is_money=True)
        # by action only: the messages are in errors.csv; the same action with different messages is one bar
        by_action = Counter()
        for r in self.errors()["errors"]:
            by_action[r["action"]] += r["count"]
        if by_action:
            actions = by_action.most_common()
            result["errors"] = charts.bar("Errors by type", [action for action, _ in actions],
                                          [count for _, count in actions], horizontal=True, xlabel="count")
        history = self.balance_history()
        if len(history) > 1:
            result["balance"] = charts.balance_steps("Total bank balance over time (RUB)", {"bank": history},
                                                     highlight="bank")
        return result


class RiskReport(Report):
    """Risk levels are set only for transfers (by RiskAnalyzer): summary, rules and by_time are about transfers.
    Suspicious operations and security events cover everything else as well."""
    title = "Risk report"

    def __init__(self, bank: Bank, start: datetime | None = None, end: datetime | None = None,
                 min_level: ImportanceLevels = ImportanceLevels.WARNING, top_n: int = 5):
        super().__init__(bank, start, end)
        self._min_level = min_level
        self._top_n = top_n

    def _assessed(self) -> list[AuditEvent]:
        """The last risk assessment of every transfer in the period (a retried transfer is assessed again)."""
        last = {e.tx_id: e for e in self._events() if e.risk_level is not None}
        return list(last.values())

    def summary(self) -> dict:
        assessed = self._assessed()
        levels = Counter(e.risk_level.name for e in assessed)
        blocked = [e for e in self._events() if e.action == "TRANSFER_BLOCKED"]
        return {
            "transfers_assessed": len(assessed),
            "by_level": {level.name: levels[level.name] for level in RiskLevel},
            "share": {level.name: round(levels[level.name] / len(assessed), 3) if assessed else 0.0
                      for level in RiskLevel},
            "blocked": len(blocked),
            "blocked_amount_rub": sum((convert(e.amount, e.currency, Currency.RUB) for e in blocked), ZERO),
        }

    def rules(self) -> list[dict]:
        assessed = self._assessed()
        fired = Counter(rule for e in assessed for rule in e.risk_reasons)
        blocking = Counter(rule for e in assessed if e.risk_level is RiskLevel.HIGH for rule in e.risk_reasons)
        return [{"rule": rule, "fired": count, "in_blocked": blocking[rule]} for rule, count in fired.most_common()]

    def blocking_combinations(self) -> list[dict]:
        combos = Counter(" + ".join(e.risk_reasons) for e in self._assessed() if e.risk_level is RiskLevel.HIGH)
        return [{"rules": rules, "count": count} for rules, count in combos.most_common()]

    def risky_clients(self) -> list[dict]:
        audit = self._audit()
        names = {c.client_id: c.name for c in self._clients()}
        rows = []
        for client_id in dict.fromkeys(e.client_id for e in self._events() if e.client_id):
            p = audit.client_risk_profile(client_id)
            risky = p["risk_counts"]["MEDIUM"] + p["risk_counts"]["HIGH"]
            if not (risky or p["failed_logins"] or p["night_attempts"] or p["client_blocked"]):
                continue
            rows.append({"client_id": client_id, "name": names.get(client_id, "?"), "risk_level": p["risk_level"],
                         "transfers": p["transfers"], "risky_transfers": risky, "risky_share": p["risky_share"],
                         "blocked_transfers": p["blocked_transfers"], "failed_logins": p["failed_logins"],
                         "night_attempts": p["night_attempts"], "client_blocked": p["client_blocked"]})
        rows.sort(key=lambda r: (RiskLevel[r["risk_level"]], r["risky_transfers"], r["blocked_transfers"],
                                 r["failed_logins"]), reverse=True)
        return rows[:self._top_n]

    def blocked_transfers(self) -> list[dict]:
        return [self._event_row(e) for e in self._events() if e.action == "TRANSFER_BLOCKED"]

    def suspicious_operations(self) -> list[dict]:
        return [self._event_row(e) for e in self._events() if e.level >= self._min_level]

    def security_events(self) -> dict:
        events = self._events()
        failed_logins = [e for e in events if e.action == "LOGIN" and not e.success]
        blocked_clients = [e for e in events if e.action == "CLIENT_BLOCKED"]
        night = [e for e in events if is_night_attempt(e)]
        return {"failed_logins": len(failed_logins), "clients_blocked": len(blocked_clients),
                "night_attempts": len(night),
                "events": [self._event_row(e) for e in sorted(failed_logins + blocked_clients + night,
                                                               key=lambda e: e.timestamp)]}

    def by_time(self) -> dict:
        per_day: dict[str, Counter] = defaultdict(Counter)
        for e in self._assessed():
            per_day[f"{e.timestamp:%Y-%m-%d}"][e.risk_level.name] += 1
        per_hour = Counter(e.timestamp.hour for e in self._events() if e.level >= self._min_level)
        return {"transfers_by_day": {day: {level.name: per_day[day][level.name] for level in RiskLevel}
                                     for day in sorted(per_day)},
                "suspicious_by_hour": {f"{hour:02d}:00": per_hour[hour] for hour in range(24) if per_hour[hour]}}

    def build(self) -> dict:
        return {"min_level": self._min_level.name, "summary": self.summary(), "rules": self.rules(),
                "blocking_combinations": self.blocking_combinations(), "risky_clients": self.risky_clients(),
                "blocked_transfers": self.blocked_transfers(), "security": self.security_events(),
                "by_time": self.by_time(), "suspicious_operations": self.suspicious_operations()}

    def tables(self) -> dict[str, list[dict]]:
        return {"suspicious_operations": self.suspicious_operations(), "blocked_transfers": self.blocked_transfers(),
                "risky_clients": self.risky_clients(), "rules": self.rules()}

    def charts(self) -> dict:
        result = {}
        levels = {k: v for k, v in self.summary()["by_level"].items() if v}
        if levels:
            result["risk_levels"] = charts.pie("Transfers by risk level", list(levels), list(levels.values()),
                                               colors=charts.RISK_COLORS)
        rules = self.rules()
        if rules:
            result["rules"] = charts.bar("Risk rules fired", [r["rule"] for r in rules],
                                         [r["fired"] for r in rules], horizontal=True, xlabel="transfers")
        clients = [r for r in self.risky_clients() if r["risky_transfers"]]
        if clients:
            result["risky_clients"] = charts.bar("Risky transfers per client (red: has HIGH)", [r["name"] for r in clients],
                                                 [r["risky_transfers"] for r in clients], horizontal=True,
                                                 colors={r["name"]: charts.RISK_COLORS[r["risk_level"]]
                                                         for r in clients}, xlabel="MEDIUM + HIGH transfers")
        days = self.by_time()["transfers_by_day"]
        if days:
            result["risk_by_day"] = charts.stacked_bar(
                "Transfers by risk level per day", list(days),
                {level.name: [days[d][level.name] for d in days] for level in RiskLevel},
                colors=charts.RISK_COLORS, ylabel="transfers")
        return result


class ReportBuilder:
    """Facade over the reports: the bank is given once, and export_all() writes every report in every format.

    export_to_json / export_to_csv / save_charts take a report made here and pass it on to the report's own
    method; without a path the files go where export_all() puts them: <output_dir>/<report name>/."""

    def __init__(self, bank: Bank, output_dir: str | Path = "reports"):
        self._bank = bank
        self._output_dir = Path(output_dir)

    def client_report(self, client: Client, start: datetime | None = None, end: datetime | None = None) -> ClientReport:
        return ClientReport(self._bank, client, start, end)

    def bank_report(self, start: datetime | None = None, end: datetime | None = None, top_n: int = 5) -> BankReport:
        return BankReport(self._bank, start, end, top_n=top_n)

    def risk_report(self, start: datetime | None = None, end: datetime | None = None,
                    min_level: ImportanceLevels = ImportanceLevels.WARNING, top_n: int = 5) -> RiskReport:
        return RiskReport(self._bank, start, end, min_level=min_level, top_n=top_n)

    # --- export of one report ---

    def _folder(self, report: Report) -> Path:
        if not isinstance(report, Report):
            raise TypeError(f"Expected a report, got {type(report).__name__}.")
        return self._output_dir / report.name

    def export_to_json(self, report: Report, path: str | Path | None = None) -> Path:
        """Default path: <output_dir>/<report name>/<report name>.json."""
        default = self._folder(report) / f"{report.name}.json"
        return report.export_to_json(path if path is not None else default)

    def export_to_csv(self, report: Report, folder: str | Path | None = None) -> list[Path]:
        """Default folder: <output_dir>/<report name>/."""
        default = self._folder(report)
        return report.export_to_csv(folder if folder is not None else default)

    def save_charts(self, report: Report, folder: str | Path | None = None) -> list[Path]:
        """Default folder: <output_dir>/<report name>/charts/."""
        default = self._folder(report) / "charts"
        return report.save_charts(folder if folder is not None else default)

    # --- everything ---

    def export_all(self, start: datetime | None = None, end: datetime | None = None,
                   clients: list[Client] | None = None) -> list[Path]:
        """Bank, risk and a report for every client (or the given ones), each into its own folder.
        Returns every file written."""
        if clients is None:
            clients = [client for client, _ in self._bank.get_clients_ranking()]
        reports: list[Report] = [self.bank_report(start, end), self.risk_report(start, end),
                                 *(self.client_report(c, start, end) for c in clients)]
        paths = []
        for report in reports:
            paths += report.export(self._output_dir / report.name)
        return paths
