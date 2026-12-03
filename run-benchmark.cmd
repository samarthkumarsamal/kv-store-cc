@echo off
setlocal
cd /d "%~dp0" || exit /b 1
where python > nul 2>&1
if errorlevel 1 (
    echo Activate the project's Python environment before running this launcher.
    exit /b 1
)
if not exist "reports\" mkdir "reports" || exit /b 1

set "PROJECT=kv-performance-%RANDOM%-%RANDOM%"
set "KV_GATEWAY_PORT=18130"
set "KV_COMMIT_BATCH_SIZE=1"
set "KV_COMMIT_WINDOW_US=0"
if not defined KV_ADMIN_TOKEN set "KV_ADMIN_TOKEN=demo-local-token"
set "REPORT=reports\routing-rerun-kv-performance.txt"
set "CAPTURE=%TEMP%\%PROJECT%.txt"
set "FORMATTED=%TEMP%\%PROJECT%-formatted.txt"

docker build -t key-value-store:local -f deploy/Dockerfile .
if errorlevel 1 exit /b 1

docker compose -p %PROJECT% -f deploy/compose.yaml up -d --wait
if errorlevel 1 goto failed

curl.exe -fsS -X PUT -H "Authorization: Bearer %KV_ADMIN_TOKEN%" --json "[\"http://node1:8080\",\"http://node2:8080\",\"http://node3:8080\"]" http://127.0.0.1:18130/__members
if errorlevel 1 goto failed
echo(

docker run --rm --network %PROJECT%_default -v "%CD%:/work:ro" -w /work --entrypoint sh key-value-store:local -c "pip -q install --no-cache-dir --disable-pip-version-check --target /tmp/kv-deps requests==2.34.2 && PYTHONPATH=/tmp/kv-deps PYTHONDONTWRITEBYTECODE=1 python -m benchmarks.compare_routing --transport requests" > "%CAPTURE%" 2>&1
if errorlevel 1 goto failed

python -c "from pathlib import Path; import sys; sys.argv=sys.argv[1:]; path=Path(sys.argv[0]); code=path.read_text(encoding='utf-8').partition(chr(10)+'# BEGIN REPORT FORMATTER'+chr(10))[2]; exec(compile(code,str(path),'exec'))" "%~f0" "%CAPTURE%" "%FORMATTED%"
if errorlevel 1 goto failed
move /Y "%FORMATTED%" "%REPORT%" > nul
if errorlevel 1 goto failed
type "%REPORT%"
del /q "%CAPTURE%" > nul 2>&1
docker compose -p %PROJECT% -f deploy/compose.yaml down
if errorlevel 1 goto failed
echo Results saved to %REPORT%
exit /b 0

:failed
if exist "%CAPTURE%" (
    type "%CAPTURE%"
    del /q "%CAPTURE%" > nul 2>&1
)
if exist "%FORMATTED%" del /q "%FORMATTED%" > nul 2>&1
echo Check the cluster with: docker compose -p %PROJECT% -f deploy/compose.yaml ps
echo To stop it, run: docker compose -p %PROJECT% -f deploy/compose.yaml down
exit /b 1

# BEGIN REPORT FORMATTER
from pathlib import Path
import re
import sys
from statistics import median


NUMBER = r"[\d,.]+"

ROUTING_LINE = re.compile(
    rf"^Pair (\d+) \| (gateway|direct)\s*\| ({NUMBER}) ops/s "
    rf"\| ({NUMBER}) ms avg \| ({NUMBER})% errors$",
    re.MULTILINE,
)

def number(value):
    return float(value.replace(",", ""))

def table(headings, rows, align):
    widths = [max(len(header), *(len(row[i]) for row in rows))
              for i, header in enumerate(headings)]

    def row_text(row):
        return "  ".join(
            f"{value:{direction}{width}}"
            for value, width, direction in zip(row, widths, align, strict=True)
        ).rstrip()

    return [
        row_text(headings),
        row_text(["-" * width for width in widths]),
        *(row_text(row) for row in rows),
    ]

def routing_report(text):
    pairs = {}
    for trial, route, rate, average, errors in ROUTING_LINE.findall(text):
        key = (int(trial), route)
        if key in pairs:
            raise ValueError(f"Duplicate routing result for pair {trial}, {route}")
        pairs[key] = tuple(map(number, (rate, average, errors)))
    expected = {(trial, route) for trial in range(1, 6) for route in ("gateway", "direct")}
    if set(pairs) != expected:
        raise ValueError("Expected five complete routing pairs")
    summary = []
    rows = []
    for route in ("gateway", "direct"):
        samples = [pairs[trial, route] for trial in range(1, 6)]
        rate, average, errors = (median(column) for column in zip(*samples, strict=True))
        summary.append([route.title(), f"{rate:,.1f}", f"{average:.3f}", f"{errors:.2f}%"])
    for (trial, route), (rate, average, errors) in pairs.items():
        rows.append([str(trial), route.title(), f"{rate:,.1f}", f"{average:.3f}", f"{errors:.2f}%"])
    metrics = ["Ops/s", "Mean (ms)", "Errors"]
    return [
        "THREE STORE ROUTING BENCHMARK",
        "=============================",
        "Client: Requests | Workers: 3 | Workload: 300 writes and 300 verified reads per run",
        "",
        "Median of five measured pairs",
        *table(["Route", *metrics], summary, "<>>>"),
        "",
        "Measured pairs",
        *table(["Pair", "Route", *metrics], rows, "><>>>"),
    ]

def main(input_file, output_file):
    input_path = Path(input_file)
    output_path = Path(output_file)
    try:
        result = routing_report(input_path.read_text(encoding="utf-8-sig"))
        output_path.write_text("\n".join(result) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Could not format benchmark results: {error}") from None


if __name__ == "__main__":
    main(*sys.argv[1:])
