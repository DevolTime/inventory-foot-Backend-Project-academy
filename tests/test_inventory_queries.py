from pathlib import Path
import sys
import time
import json

import httpx

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from auth_helper import auth_headers  # noqa: E402

BASE = "http://127.0.0.1:8000"
results = []
created = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append((state, name, detail))
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


with httpx.Client(base_url=BASE, timeout=10, headers=auth_headers()) as client:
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

    def make(name, quantity, minimum, unit="g"):
        r = client.post("/api/ingredients/", json={
            "name": name,
            "category": "Pruebas",
            "quantity": quantity,
            "unit": unit,
            "minimum_stock": minimum,
        })
        check(f"POST {name}", r.status_code == 200, json.dumps(r.json(), ensure_ascii=False)[:180])
        iid = r.json()["id"]
        created.append(iid)
        return iid

    low_id = make("INV-TEST-BAJO", 5000, 6000)
    out_id = make("INV-TEST-AGOTADO", 0, 0)
    ok_id = make("INV-TEST-NORMAL", 5000, 1000)
    inactive_id = make("INV-TEST-INACTIVO", 100, 1000)
    client.delete(f"/api/ingredients/{inactive_id}")

    r = client.get("/api/inventory/low-stock")
    low_names = [d["name"] for d in r.json()]
    check("low-stock incluye el de 5000/6000 y excluye agotado/normal/inactivo",
          r.status_code == 200 and "INV-TEST-BAJO" in low_names
          and not any(n in low_names for n in ("INV-TEST-AGOTADO", "INV-TEST-NORMAL", "INV-TEST-INACTIVO")),
          json.dumps(low_names, ensure_ascii=False))

    r = client.get("/api/inventory/out-of-stock")
    out_names = [d["name"] for d in r.json()]
    check("out-of-stock incluye el de 0 y excluye los demás",
          r.status_code == 200 and "INV-TEST-AGOTADO" in out_names
          and not any(n in out_names for n in ("INV-TEST-BAJO", "INV-TEST-NORMAL", "INV-TEST-INACTIVO")),
          json.dumps(out_names, ensure_ascii=False))

    r1 = client.get(f"/api/inventory/{low_id}/movements")
    r2 = client.get("/api/inventory-movements/", params={"ingredient_id": low_id})
    check("movements por ingrediente coincide con el filtro existente",
          r1.status_code == 200 and [m["id"] for m in r1.json()] == [m["id"] for m in r2.json()],
          f"{len(r1.json())} vs {len(r2.json())}")

    r = client.get("/api/inventory/no-es-un-id/movements")
    check("ID inválido en movements -> 400", r.status_code == 400, r.text[:150])

    paths = client.get("/openapi.json").json()["paths"]
    expected = ["/api/inventory/out-of-stock", "/api/inventory/low-stock",
                "/api/inventory/{ingredient_id}/movements"]
    check("Swagger documenta las 3 rutas nuevas", all(p in paths for p in expected), json.dumps(sorted(paths)))

    for iid in created:
        client.delete(f"/api/ingredients/{iid}")
    active = client.get("/api/ingredients/").json()
    check("Limpieza: ningún ingrediente de prueba activo",
          not any(d["name"].startswith("INV-TEST") for d in active),
          json.dumps([d["name"] for d in active], ensure_ascii=False))

passed = sum(1 for s, _, _ in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
