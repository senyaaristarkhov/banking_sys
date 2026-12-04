"""Day 7: report generation, the export formats and saving the charts."""
import csv
import json
from datetime import datetime
from decimal import Decimal

import pytest

from conftest import MORNING, SETUP, TRANSFERS
from main import Bank
from models import TransactionStatus
from reports import BankReport, ClientReport, ReportBuilder, RiskReport
from utils import Currency, ImportanceLevels, convert

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


# ------------------------------------------------------------------ the scenario itself


def test_scenario_went_as_planned(world):
    """The reports below rely on this history."""
    assert world["blocked"].status is TransactionStatus.FAILED
    assert world["accounts"]["b_rub"].get_balance() == Decimal("50000") + 1000 + 900 + 500 - 2000 - 50


# ------------------------------------------------------------------ client report


def test_client_report_has_every_section(world):
    report = ClientReport(world["bank"], world["alice"]).build()
    assert list(report) == ["client", "ranking", "accounts", "risk", "operations"]
    assert report["client"]["name"] == "Alice Ivanova"
    assert report["client"]["phone"].endswith("2233") and "+7900" not in report["client"]["phone"]


def test_client_accounts_show_real_balances(world):
    accounts = ClientReport(world["bank"], world["alice"]).accounts()
    real = {a.account_number[-4:]: a.get_balance() for a in world["bank"].search_accounts(world["alice"].client_id)}
    assert len(accounts) == 3
    for row in accounts:
        assert row["balance"] == real[row["account"][-4:]]
    usd = next(row for row in accounts if row["currency"] == "USD")
    assert usd["balance_rub"] == convert(usd["balance"], Currency.USD, Currency.RUB)


def test_client_ranking_place(world):
    ranking = ClientReport(world["bank"], world["alice"]).ranking()
    assert ranking == {"place": 1, "of": 3, "total_rub": world["bank"].get_total_balance(world["alice"])}


def test_client_operations_include_incoming_transfers(world):
    """Bob's history has the transfers Alice sent him, with HIS balance after each of them."""
    rows = ClientReport(world["bank"], world["bob"]).operations()
    incoming = [r for r in rows if r["action"] == "TRANSFER_COMPLETED" and r["client_id"] == world["alice"].client_id]
    assert len(incoming) == 3
    assert incoming[-1]["balance_after"] == Decimal("50000") + 1000 + 900 + 500


def test_client_balance_history_ends_at_the_current_balance(world):
    history = ClientReport(world["bank"], world["alice"]).balance_history()
    assert history["total"][-1][1] == world["bank"].get_total_balance(world["alice"])
    for account in world["bank"].search_accounts(world["alice"].client_id):
        series = next(points for name, points in history.items() if name.endswith(account.account_number[-4:]))
        assert series[-1][1] == convert(account.get_balance(), account.currency, Currency.RUB)
        assert series[-1][0] == history["total"][-1][0]  # every line is drawn up to the same end


# ------------------------------------------------------------------ bank report


def test_bank_totals_add_up(world):
    report = BankReport(world["bank"])
    total = world["bank"].get_total_balance()
    assert report.overview()["total_balance_rub"] == total
    assert sum(g["balance_rub"] for g in report.by_currency()) == total
    assert sum(g["balance_rub"] for g in report.by_account_type()) == total
    assert report.balance_history()[-1][1] == total


def test_bank_ranking_is_sorted_and_limited(world):
    ranking = BankReport(world["bank"], top_n=2).ranking()
    assert [r["place"] for r in ranking] == [1, 2]
    assert ranking[0]["total_rub"] >= ranking[1]["total_rub"]


def test_bank_transactions(world):
    stats = BankReport(world["bank"]).transactions()
    assert stats["by_outcome"] == {"completed": 4, "failed": 0, "blocked": 1, "pending": 0}
    assert stats["fees_rub"] == Decimal("50.00")  # external transfer; the premium fee isn't a transfer fee


# ------------------------------------------------------------------ risk report


def test_risk_report(world):
    report = RiskReport(world["bank"])
    summary = report.summary()
    assert summary["transfers_assessed"] == 5
    assert summary["by_level"]["HIGH"] == 1
    assert summary["blocked"] == 1 and summary["blocked_amount_rub"] == Decimal("120000")
    assert report.blocking_combinations() == [{"rules": "large amount + night attempts", "count": 1}]
    security = report.security_events()
    assert (security["failed_logins"], security["night_attempts"]) == (1, 1)
    assert report.risky_clients()[0]["client_id"] == world["bob"].client_id


def test_risk_min_level(world):
    warning = RiskReport(world["bank"]).suspicious_operations()
    critical = RiskReport(world["bank"], min_level=ImportanceLevels.CRITICAL).suspicious_operations()
    assert 0 < len(critical) < len(warning)
    assert all(row["level"] == "CRITICAL" for row in critical)


# ------------------------------------------------------------------ period


def test_period_before_transfers(world):
    """At the end of the setup day only deposits had happened."""
    end = datetime(2026, 3, 1, 23, 59)
    bank_report = BankReport(world["bank"], end=end)
    assert bank_report.overview()["total_balance_rub"] == Decimal("300000") + 90000 + 5000 + 50000 + 20000
    assert bank_report.transactions()["transfers"] == 0
    assert RiskReport(world["bank"], end=end).summary()["transfers_assessed"] == 0


def test_period_only_shows_its_events(world):
    report = ClientReport(world["bank"], world["bob"], start=TRANSFERS, end=TRANSFERS)
    assert report.operations() and all(row["time"] == TRANSFERS for row in report.operations())
    history = report.balance_history()["total"]
    assert history[0][0] == TRANSFERS and history[-1][0] == TRANSFERS


def test_period_start_after_end_is_an_error(world):
    with pytest.raises(ValueError):
        BankReport(world["bank"], start=MORNING, end=SETUP)


# ------------------------------------------------------------------ formats


def test_text_report(world):
    text = RiskReport(world["bank"]).to_text()
    assert text.startswith("Risk report (all time)")
    for section in ("[summary]", "[rules]", "[blocked_transfers]", "[security]"):
        assert section in text


def test_export_to_json_keeps_exact_amounts(world, tmp_path):
    path = BankReport(world["bank"]).export_to_json(tmp_path / "bank.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["report"] == "Bank report"
    assert Decimal(data["overview"]["total_balance_rub"]) == world["bank"].get_total_balance()


def test_export_to_csv_one_file_per_table(world, tmp_path):
    report = RiskReport(world["bank"])
    paths = report.export_to_csv(tmp_path)
    assert sorted(p.stem for p in paths) == sorted(report.tables())
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == len(report.tables()[path.stem])
    with (tmp_path / "blocked_transfers.csv").open(encoding="utf-8-sig", newline="") as f:
        row = next(csv.DictReader(f))
    assert row["action"] == "TRANSFER_BLOCKED" and row["risk_reasons"] == "large amount; night attempts"


@pytest.mark.parametrize("make, expected", [
    (lambda w: ClientReport(w["bank"], w["alice"]), {"accounts", "balance"}),
    (lambda w: BankReport(w["bank"]), {"currencies", "outcomes", "top_clients", "balance"}),
    (lambda w: RiskReport(w["bank"]), {"risk_levels", "rules", "risky_clients", "risk_by_day"}),
])
def test_save_charts_writes_png_files(world, tmp_path, make, expected):
    paths = make(world).save_charts(tmp_path)
    assert {p.stem for p in paths} >= expected
    for path in paths:
        assert path.read_bytes()[:8] == PNG_SIGNATURE
        assert path.stat().st_size > 5000  # a real picture, not an empty canvas


# ------------------------------------------------------------------ builder


def test_export_all(world, tmp_path):
    paths = ReportBuilder(world["bank"], tmp_path).export_all()
    assert all(p.exists() for p in paths)
    folders = {p.relative_to(tmp_path).parts[0] for p in paths}
    assert folders == {"bank", "risk"} | {f"client_{c.client_id}" for c in (world["alice"], world["bob"], world["carol"])}
    assert (tmp_path / "risk" / "risk.json").exists() and (tmp_path / "bank" / "charts" / "currencies.png").exists()


def test_builder_export_methods_default_paths(world, tmp_path):
    """Without a path the builder puts the files where export_all() would."""
    builder = ReportBuilder(world["bank"], tmp_path)
    report = builder.risk_report()
    assert builder.export_to_json(report) == tmp_path / "risk" / "risk.json"
    csv_paths = builder.export_to_csv(report)
    assert {p.parent for p in csv_paths} == {tmp_path / "risk"} and len(csv_paths) == len(report.tables())
    png_paths = builder.save_charts(report)
    assert {p.parent for p in png_paths} == {tmp_path / "risk" / "charts"}
    assert all(p.read_bytes()[:8] == PNG_SIGNATURE for p in png_paths)


def test_builder_export_methods_given_paths(world, tmp_path):
    builder = ReportBuilder(world["bank"], tmp_path / "unused")
    report = builder.client_report(world["alice"])
    assert builder.export_to_json(report, tmp_path / "alice.json") == tmp_path / "alice.json"
    assert {p.parent for p in builder.export_to_csv(report, tmp_path / "csv")} == {tmp_path / "csv"}
    assert {p.parent for p in builder.save_charts(report, tmp_path / "png")} == {tmp_path / "png"}
    assert not (tmp_path / "unused").exists()


def test_builder_export_methods_need_a_report(world, tmp_path):
    builder = ReportBuilder(world["bank"], tmp_path)
    for method in (builder.export_to_json, builder.export_to_csv, builder.save_charts):
        with pytest.raises(TypeError):
            method({"not": "a report"}, tmp_path / "x")


def test_exported_files_hide_account_numbers_and_phones(world, tmp_path):
    ReportBuilder(world["bank"], tmp_path).export_all()
    secrets = [a.account_number for a in world["accounts"].values()]
    secrets += [world[name].phone_number for name in ("alice", "bob", "carol")]
    for path in tmp_path.rglob("*"):
        if path.suffix in (".txt", ".json", ".csv"):
            text = path.read_text(encoding="utf-8-sig")
            assert not [s for s in secrets if s in text], path.name


def test_reports_of_an_empty_bank(tmp_path):
    """No clients, no events: every report is still built and exported, just without charts."""
    paths = ReportBuilder(Bank(), tmp_path).export_all()
    assert {p.relative_to(tmp_path).parts[0] for p in paths} == {"bank", "risk"}
    assert not list(tmp_path.rglob("*.png"))
