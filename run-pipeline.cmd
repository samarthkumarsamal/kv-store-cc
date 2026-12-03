@echo off
setlocal
cd /d "%~dp0" || exit /b 1
where python > nul 2>&1
if errorlevel 1 (
    echo Activate the project's Python environment before running this launcher.
    exit /b 1
)

if not exist "benchmarks\pipeline_bench.py" (
    echo Add the pipeline benchmark to the benchmarks folder first.
    exit /b 1
)
findstr /C:"key_prefix" "benchmarks\prepared_http.py" > nul 2>&1
if errorlevel 1 (
    echo Add the matching prepared HTTP helper to the benchmarks folder first.
    exit /b 1
)
if not exist "reports\" mkdir "reports" || exit /b 1

set "PROJECT=kv-pipeline-%RANDOM%-%RANDOM%"
set "KV_GATEWAY_PORT=18130"
set "KV_COMMIT_BATCH_SIZE=1"
set "KV_COMMIT_WINDOW_US=0"
set "REPORT=reports\pipeline-rerun-kv-pipeline.txt"
set "CAPTURE=%TEMP%\%PROJECT%.txt"
set "FORMATTED=%TEMP%\%PROJECT%-formatted.txt"

docker build -t key-value-store:local -f deploy/Dockerfile .
if errorlevel 1 exit /b 1

docker compose -p %PROJECT% -f deploy/compose.yaml up -d --wait
if errorlevel 1 goto failed

> "%CAPTURE%" echo Three stores ^| two connections per store ^| 20,000 operations per phase
if errorlevel 1 goto failed

call :run_depth 2 "populate keys"
if errorlevel 1 goto failed
call :run_depth 8 "existing keys"
if errorlevel 1 goto failed
call :run_depth 32 "existing keys"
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

:run_depth
echo Running depth %1 on three stores.
>> "%CAPTURE%" echo(
>> "%CAPTURE%" echo Depth %1 ^| %~2
docker run --rm --network %PROJECT%_default -v "%CD%:/work:ro" -w /work -e PYTHONDONTWRITEBYTECODE=1 --entrypoint python key-value-store:local -m benchmarks.pipeline_bench --depth %1 --connections 2 --keys 20000 --targets http://node1:8080 http://node2:8080 http://node3:8080 >> "%CAPTURE%" 2>&1
exit /b %ERRORLEVEL%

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
import json


NUMBER = r"[\d,.]+"

DEPTH_LINE = re.compile(r"^Depth (\d+) \| (.+)$", re.MULTILINE)

PHASE_LINE = re.compile(
    rf"^(SET|GET): ({NUMBER}) successful, ({NUMBER}) ops/s, "
    rf"({NUMBER}) ms average, ({NUMBER}) ms p99$",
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

def pipeline_report(text):
    headers = list(DEPTH_LINE.finditer(text))
    if [int(match[1]) for match in headers] != [2, 8, 32]:
        raise ValueError("Expected completed runs at depths 2, 8, and 32")
    combined, phases = [], []
    for i, heading in enumerate(headers):
        depth, note = heading.groups()
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        section = text[heading.end():end]
        summaries = [line for line in section.splitlines() if line.startswith("{")]
        rows = PHASE_LINE.findall(section)
        if len(summaries) != 1 or [row[0] for row in rows] != ["SET", "GET"]:
            raise ValueError(f"Incomplete pipeline output at depth {depth}")
        totals = json.loads(summaries[0])
        if totals["successful"] != 40_000 or any(number(row[1]) != 20_000 for row in rows):
            raise ValueError(f"Unexpected successful operation count at depth {depth}")
        combined.append([
            depth, note.capitalize(), f"{totals['successful']:,}",
            f"{totals['throughput']:,.1f}", f"{totals['avg_ms']:.3f}",
            f"{totals['p99_ms']:.3f}",
        ])
        for phase, count, rate, avg, tail in rows:
            phases.append([depth, phase, f"{int(number(count)):,}", rate, avg, tail])
    metrics = ["Successful", "Ops/s", "Mean (ms)", "p99 (ms)"]
    return [
        "THREE STORE PIPELINE BENCHMARK",
        "==============================",
        "Connections per store: 2 | Each run: 20,000 writes and 20,000 verified reads",
        "",
        "Combined results",
        *table(["Depth", "Key state", *metrics], combined, "><>>>>"),
        "",
        "Per phase results",
        *table(["Depth", "Phase", *metrics], phases, "><>>>>"),
    ]

def main(input_file, output_file):
    input_path = Path(input_file)
    output_path = Path(output_file)
    try:
        result = pipeline_report(input_path.read_text(encoding="utf-8-sig"))
        output_path.write_text("\n".join(result) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Could not format benchmark results: {error}") from None


if __name__ == "__main__":
    main(*sys.argv[1:])
