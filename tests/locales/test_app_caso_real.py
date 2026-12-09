"""La app (API) de punta a punta con un caso real: alta, carga, archivos, evaluación y los dos exportes.

Solo en la PC; en GitHub se saltea (regla 15). Rutas y esperados en tests/locales/esperados_app.yaml (no se sube).
Con SALIDA_EXPORTES=1 deja el Excel y el Word en la carpeta del caso para abrirlos.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from tests.conftest import RAIZ

pytestmark = pytest.mark.locales
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

ESPERADOS = Path(__file__).with_name("esperados_app.yaml")


@pytest.fixture(scope="module")
def caso():
    if not ESPERADOS.exists():
        pytest.skip("Falta tests/locales/esperados_app.yaml (datos reales: solo en la PC)")
    c = yaml.safe_load(ESPERADOS.read_text(encoding="utf-8"))["caso_app"]
    if not (RAIZ / c["carpeta"]).exists():
        pytest.skip(f"Falta {c['carpeta']} (datos reales: solo en la PC)")
    return c


def test_caso_real_de_punta_a_punta(caso, tmp_path, monkeypatch):
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    from api.main import app
    cli = TestClient(app)
    carpeta = RAIZ / caso["carpeta"]

    sid = cli.post("/sitios", json={"nombre": caso["nombre"]}).json()["id"]
    r = cli.post(f"/sitios/{sid}/archivos", data={"tipo": "facturas_csv"},
                 files={"archivo": (caso["facturas"], (carpeta / caso["facturas"]).read_bytes())})
    assert r.status_code == 200, r.text
    carga = cli.get(f"/sitios/{sid}").json()["carga"]
    s = yaml.safe_load((carpeta / caso["sitio"]).read_text(encoding="utf-8"))
    carga["sitio"].update({k: s.get(k) for k in ("segmento", "iva_aplica", "datos", "horarios", "no_usa")})
    carga.update(fecha_pliego=caso["fecha_pliego"], facturas_origen=caso["facturas_origen"],
                 medidas=caso["medidas"], financiero=caso["financiero"])
    assert cli.put(f"/sitios/{sid}", json=carga).status_code == 200

    r = cli.post(f"/sitios/{sid}/evaluar")
    assert r.status_code == 200, r.text
    res, eid = r.json()["resultado"], r.json()["estimacion_id"]
    esp = caso["esperado"]
    assert res["nivel"] == esp["nivel"]
    assert res["semaforo"]["color"] == esp["semaforo"]
    assert esp["accion_contiene"] in res["semaforo"]["accion"]
    assert {m["id"] for m in res["medidas"]} == {m["id"] for m in caso["medidas"]}
    assert all(m["ahorro"]["valor"] == esp["ahorro_medidas"] for m in res["medidas"])
    assert all(m["cuenta_ute"] for m in res["medidas"])

    for fmt in ("excel", "word"):
        x = cli.get(f"/estimaciones/{eid}/{fmt}")
        assert x.status_code == 200, x.text
        assert x.content[:2] == b"PK"
        if os.environ.get("SALIDA_EXPORTES"):
            nombre = x.headers["content-disposition"].split('filename="')[1].rstrip('"')
            (carpeta / nombre).write_bytes(x.content)
