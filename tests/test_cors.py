from pathlib import Path
import sys
import time

import httpx

BASE = "http://127.0.0.1:8000"
results = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append(state)
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


with httpx.Client(base_url=BASE, timeout=10) as client:
    ready = False
    for _ in range(40):
        try:
            if client.get("/api/health", timeout=1).status_code == 200:
                ready = True
                break
        except Exception:
            pass
        time.sleep(0.25)
    check("Servidor disponible", ready)
    if not ready:
        sys.exit(1)

    r = client.options(
        "/api/ingredients/",
        headers={
            "Origin": "http://localhost:4200",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    check(
        "Preflight desde Angular permitido",
        r.status_code in (200, 204)
        and r.headers.get("access-control-allow-origin")
        == "http://localhost:4200",
        f"status={r.status_code}, origin={r.headers.get('access-control-allow-origin')}",
    )

    r = client.get(
        "/api/health",
        headers={"Origin": "http://127.0.0.1:4200"},
    )
    check(
        "Respuesta normal incluye cabecera CORS",
        r.headers.get("access-control-allow-origin")
        == "http://127.0.0.1:4200",
        r.headers.get("access-control-allow-origin"),
    )

    r = client.options(
        "/api/ingredients/",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    check(
        "Origen ajeno no recibe cabecera CORS",
        not r.headers.get("access-control-allow-origin"),
        r.headers.get("access-control-allow-origin"),
    )

passed = sum(1 for s in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
