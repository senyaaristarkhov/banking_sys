"""Chart drawing for the reports.

Every function returns a matplotlib Figure and saves nothing: Report.save_charts() decides where it goes.
Figures are made with Figure() directly, not with pyplot: no window is ever opened (works in tests and
on a server), and nothing has to be closed, because pyplot's list of open figures is not used.
"""
from datetime import datetime
from decimal import Decimal

from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

# one look for every chart
PALETTE = ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3",
           "#937860", "#DA8BC3", "#8C8C8C", "#CCB974", "#64B5CD"]
RISK_COLORS = {"LOW": "#55A868", "MEDIUM": "#DD8452", "HIGH": "#C44E52"}
SIZE = (8, 5)
DPI = 120

money = FuncFormatter(lambda value, _: f"{value:,.0f}".replace(",", " "))  # 1 234 567


def _figure(title: str):
    fig = Figure(figsize=SIZE, dpi=DPI, layout="constrained")
    ax = fig.add_subplot()
    ax.set_title(title, fontsize=12, fontweight="bold")
    return fig, ax


def _colors(labels, colors: dict | None):
    """Fixed colors for known labels (risk levels), the palette for the rest."""
    colors = colors or {}
    return [colors.get(label, PALETTE[i % len(PALETTE)]) for i, label in enumerate(labels)]


def pie(title: str, labels, values, colors: dict | None = None) -> Figure:
    """Shares of a whole. Labels go to the legend, so small slices don't overlap."""
    values = [float(v) for v in values]
    fig, ax = _figure(title)
    total = sum(values)
    wedges, _, _ = ax.pie(values, colors=_colors(labels, colors), startangle=90, counterclock=False,
                          autopct=lambda pct: f"{pct:.1f}%" if pct >= 3 else "",
                          pctdistance=0.75, wedgeprops={"edgecolor": "white", "linewidth": 1})
    fig.legend(wedges, [f"{label}: {value:,.2f}".replace(",", " ") for label, value in zip(labels, values)],
               loc="outside right center", frameon=False)
    ax.set_aspect("equal")
    if total == 0:
        ax.text(0, 0, "no data", ha="center")
    return fig


def bar(title: str, labels, values, *, horizontal: bool = False, xlabel: str = "", colors: dict | None = None,
        is_money: bool = False) -> Figure:
    """Comparison of a few values. horizontal: for long labels (client names, error messages)."""
    values = [float(v) for v in values]
    fig, ax = _figure(title)
    bar_colors = _colors(labels, colors) if colors else PALETTE[0]
    if horizontal:
        bars = ax.barh(labels, values, color=bar_colors)
        ax.invert_yaxis()  # the first (biggest) on top
        axis = ax.xaxis
    else:
        bars = ax.bar(labels, values, color=bar_colors)
        axis = ax.yaxis
    if is_money:
        axis.set_major_formatter(money)
        ax.bar_label(bars, labels=[f"{v:,.0f}".replace(",", " ") for v in values], padding=3, fontsize=8)
    else:
        ax.bar_label(bars, fmt="%g", padding=3, fontsize=8)
        axis.set_major_locator(MaxNLocator(integer=True))  # counts: no 0.5 errors
    if xlabel:
        (ax.set_xlabel if horizontal else ax.set_ylabel)(xlabel)
    ax.margins(x=0.15) if horizontal else ax.margins(y=0.15)
    ax.spines[["top", "right"]].set_visible(False)
    return fig


def stacked_bar(title: str, labels, series: dict[str, list], *, colors: dict | None = None, ylabel: str = "") -> Figure:
    """Several parts in one column, e.g. LOW / MEDIUM / HIGH transfers per day."""
    fig, ax = _figure(title)
    bottom = [0.0] * len(labels)
    for name, color in zip(series, _colors(list(series), colors)):
        values = [float(v) for v in series[name]]
        ax.bar(labels, values, bottom=bottom, label=name, color=color)
        bottom = [b + v for b, v in zip(bottom, values)]
    ax.legend(frameon=False)
    ax.margins(y=0.1)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    if ylabel:
        ax.set_ylabel(ylabel)
    ax.spines[["top", "right"]].set_visible(False)
    return fig


def balance_steps(title: str, series: dict[str, list[tuple[datetime, Decimal]]], *, ylabel: str = "RUB",
                  highlight: str | None = None) -> Figure:
    """Balance over time. Steps, not a sloped line: a balance jumps at an operation and stays flat in between.
    highlight: the name of a series to draw thicker (e.g. the total)."""
    fig, ax = _figure(title)
    for i, (name, points) in enumerate(series.items()):
        if not points:
            continue
        times = [t for t, _ in points]
        values = [float(v) for _, v in points]
        thick = name == highlight
        ax.step(times, values, where="post", label=name, linewidth=2.5 if thick else 1.3,
                color="black" if thick else PALETTE[i % len(PALETTE)], zorder=3 if thick else 2)
    locator = AutoDateLocator()
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(ConciseDateFormatter(locator))
    ax.yaxis.set_major_formatter(money)
    ax.set_ylabel(ylabel)
    ax.grid(alpha=0.3)
    if len(series) > 1:
        fig.legend(frameon=False, fontsize=8, loc="outside right center")
    ax.spines[["top", "right"]].set_visible(False)
    return fig
