"""Generate the original SET/GET grouped bar charts from benchmark results."""

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import StrMethodFormatter

COLORS = ("#1f77b4", "#ff7f0e", "#2ca02c", "#d62728")
METRICS = ("ops_per_s", "avg_ms", "p99_ms")


def load_results(path):
    trials = defaultdict(dict)
    configurations = set()
    with path.open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            nodes, run = int(row["nodes"]), int(row["run"])
            phase = row["phase"]
            pair = trials[nodes, run]
            if phase not in {"set", "get"} or phase in pair:
                raise ValueError(f"Invalid or duplicate phase for nodes={nodes}, run={run}")
            if any(float(row.get(field) or 0) for field in ("error", "mismatch", "error_rate")):
                raise ValueError(f"Failed operations for nodes={nodes}, run={run}")
            if row.get("attempted") and int(row["attempted"]) != int(row["ok"]):
                raise ValueError(f"Incomplete phase for nodes={nodes}, run={run}")
            values = {field: float(row[field]) for field in METRICS}
            if any(not math.isfinite(value) or value <= 0 for value in values.values()):
                raise ValueError(f"Invalid timing for nodes={nodes}, run={run}")
            pair[phase] = values
            configurations.add(tuple(row.get(field) for field in (
                "http_client", "event_loop", "concurrency", "attempted",
            )))

    if not trials or any(len(pair) != 2 for pair in trials.values()):
        raise ValueError("Expected paired SET and GET results for every trial")
    if len(configurations) != 1:
        raise ValueError("The CSV mixes benchmark configurations")
    groups = defaultdict(list)
    for (nodes, _), pair in sorted(trials.items()):
        groups[nodes].append(pair)
    if sorted(groups) != [1, 2, 3] or len({len(runs) for runs in groups.values()}) != 1:
        raise ValueError("Expected equal trial counts for one, two, and three nodes")
    client, loop, concurrency, keys = configurations.pop()
    details = [f"{len(groups[1])} trials per node count"]
    if client:
        details.append(f"{client} client")
    if loop:
        details.append(loop)
    if concurrency:
        details.append(f"concurrency {concurrency}")
    if keys:
        details.append(f"{int(keys):,} requests per phase")
    return groups, " · ".join(details)


def grouped_chart(groups, series, title, subtitle, ylabel, output, precision):
    fig, ax = plt.subplots(figsize=(9, 5.5), layout="constrained")
    fig.suptitle(title, fontsize=18, weight="bold")
    ax.set_title(subtitle, fontsize=9, color="#435262", pad=15)
    width = 0.78 / len(series)
    maximum = 0
    nodes = sorted(groups)
    for i, (label, phase, metric) in enumerate(series):
        values = [mean(run[phase][metric] for run in groups[n]) for n in nodes]
        maximum = max(maximum, *values)
        offset = width * (i - (len(series) - 1) / 2)
        bars = ax.bar([n + offset for n in nodes], values, width,
                      color=COLORS[i], label=label)
        ax.bar_label(bars, labels=[f"{value:,.{precision}f}" for value in values],
                     padding=4, fontsize=9)
    ax.set(xlabel="Number of active nodes", ylabel=ylabel,
           xticks=nodes, ylim=(0, maximum * 1.30))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}" if not precision else "{x:g}"))
    ax.set_axisbelow(True)
    ax.grid(axis="y", alpha=0.2)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(loc="upper left", frameon=False, ncol=2)
    fig.savefig(output, dpi=180)
    plt.close(fig)
    print(f"Wrote {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="?", type=Path, default=Path("results/results.csv"))
    args = parser.parse_args()
    try:
        groups, details = load_results(args.csv)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    grouped_chart(
        groups, [("SET", "set", "ops_per_s"), ("GET", "get", "ops_per_s")],
        "Throughput by number of nodes", details + " · mean of trial rates",
        "Operations per second", args.csv.parent / "throughput.png", 0,
    )
    grouped_chart(
        groups, [("SET average", "set", "avg_ms"), ("GET average", "get", "avg_ms"),
                 ("SET p99", "set", "p99_ms"), ("GET p99", "get", "p99_ms")],
        "Latency by number of nodes", details + " · mean of trial metrics",
        "Milliseconds", args.csv.parent / "latency.png", 3,
    )


if __name__ == "__main__":
    main()
