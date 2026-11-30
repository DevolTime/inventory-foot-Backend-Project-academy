"""Ejecuta todas las suites de prueba contra un servidor ya iniciado."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent
SUMMARY = re.compile(r"RESUMEN:\s*(\d+)\s+PASS\s*/\s*(\d+)\s+FAIL")

total_pass = 0
total_fail = 0
failed_suites = []

for suite in sorted(TESTS.glob("test_*.py")):
    result = subprocess.run(
        [sys.executable, str(suite)],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    match = None
    for line in result.stdout.splitlines():
        found = SUMMARY.search(line)
        if found:
            match = found
    if match:
        passed, failed = int(match.group(1)), int(match.group(2))
        total_pass += passed
        total_fail += failed
        print(f"{suite.name}: {passed} PASS / {failed} FAIL")
    else:
        total_fail += 1
        failed_suites.append(suite.name)
        print(f"{suite.name}: SIN RESUMEN (exit={result.returncode})")

    if result.returncode != 0 or (match and int(match.group(2)) > 0):
        failed_suites.append(suite.name)
        print("--- salida final ---")
        print("\n".join(result.stdout.splitlines()[-20:]))

print(f"TOTAL: {total_pass} PASS / {total_fail} FAIL")
sys.exit(1 if total_fail or failed_suites else 0)
