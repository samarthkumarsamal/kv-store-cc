import argparse
import csv
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # Generate PNG files without opening a plot window.
import matplotlib.pyplot as plt


REPORTS = Path(__file__).resolve().parents[1] / "reports" / "assignment-3"
LOG_FILES = {
    1: "docker-1-store-benchmark.txt",
    2: "docker-2-store-benchmark.txt",
    3: "docker-3-store-benchmark.txt",
}

PHASE_PATTERN = (
    r"^(SET|GET): ok=(\d+) mismatch=(\d+) error=(\d+) .*?"
    r"throughput=([\d.]+) ops/s avg=([\d.]+) ms p99=([\d.]+) ms$"
)
TOTAL_PATTERN = r"^TOTAL: (\d+) successful ops .*?\(([\d.]+) ops/s\)$"


def read_result(stores, filename, directory=None):
    directory = REPORTS if directory is None else directory
    text = (directory / filename).read_text(encoding="utf-8-sig")
    row = {"stores": stores}
    phases = set()

    for phase, ok, mismatches, errors, rate, average, p99 in re.findall(
        PHASE_PATTERN, text, flags=re.MULTILINE
    ):
        # Only compare complete phases with all 300 operations successful.
        if (int(ok), int(mismatches), int(errors)) != (300, 0, 0):
            raise ValueError(f"{filename} contains a failed or incomplete {phase} phase")

        phases.add(phase)
        prefix = phase.lower()
        row[f"{prefix}_ops_per_sec"] = float(rate)
        row[f"{prefix}_avg_ms"] = float(average)
        row[f"{prefix}_p99_ms"] = float(p99)

    total = re.search(TOTAL_PATTERN, text, flags=re.MULTILINE)
    if phases != {"SET", "GET"} or total is None or int(total[1]) != 600:
        raise ValueError(
            f"{filename} must contain both phases and 600 successful operations"
        )

    # Use the benchmark's combined rate because the printed times are rounded.
    row["combined_ops_per_sec"] = float(total[2])
    return row


def save_plot(rows, series, title, y_label, path):
    stores = [row["stores"] for row in rows]
    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")

    for field, label, color, line_style in series:
        values = [row[field] for row in rows]
        ax.plot(
            stores,
            values,
            color=color,
            linestyle=line_style,
            marker="o",
            linewidth=2,
            label=label,
        )

    ax.set(
        title=title,
        xlabel="Active stores",
        ylabel=y_label,
        xticks=stores,
        ylim=(0, None),
    )
    ax.grid(axis="y", alpha=0.25)
    ax.legend(frameon=False)
    fig.savefig(path, dpi=180)
    plt.close(fig)


def write_results(rows, destination, title="Course benchmark"):
    plots = destination / "plots"
    plots.mkdir(exist_ok=True)

    csv_path = destination / "scaling-summary.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    throughput_path = plots / "throughput.png"
    save_plot(
        rows,
        [
            ("combined_ops_per_sec", "Combined", "#374151", "-"),
            ("set_ops_per_sec", "SET", "#1D70A2", "-"),
            ("get_ops_per_sec", "GET", "#B45309", "-"),
        ],
        f"{title} throughput",
        "Successful operations per second",
        throughput_path,
    )

    latency_path = plots / "latency.png"
    save_plot(
        rows,
        [
            ("set_avg_ms", "SET mean", "#1D70A2", "-"),
            ("get_avg_ms", "GET mean", "#B45309", "-"),
            ("set_p99_ms", "SET p99", "#1D70A2", "--"),
            ("get_p99_ms", "GET p99", "#B45309", "--"),
        ],
        f"{title} latency",
        "Milliseconds",
        latency_path,
    )

    for path in (csv_path, throughput_path, latency_path):
        print(f"Saved {path}")


def main():
    parser = argparse.ArgumentParser(description="Build the Docker scaling CSV and plots.")
    parser.add_argument("--results-dir", type=Path, default=REPORTS)
    directory = parser.parse_args().results_dir
    rows = [read_result(stores, name, directory) for stores, name in LOG_FILES.items()]
    write_results(rows, directory, title="Docker Compose benchmark")


if __name__ == "__main__":
    main()