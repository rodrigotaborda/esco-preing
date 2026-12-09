"""Hallazgo 13: el camino 'el financiero cierra' recorrido por la API, con Excel y Word.

Sitio sintético: 12 facturas inventadas, IVA conocido, gasto base dado y una medida declarada
(cotización inventada) que alcanza para que el %CSI buscado quede por debajo del tope.
"""
from __future__ import annotations

import io

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from docx import Document  # noqa: E402

from core.parametros import cargar as cargar_parametros  # noqa: E402
from tests.fabrica_facturas import serie_gc2  # noqa: E402
from tests.test_api import csv_facturas  # noqa: E402


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    from api.main import app
    return TestClient(app)


def _dato(v, origen="real", confianza="alta"):
    return {"valor": v, "origen": origen, "confianza": confianza, "fuente": "sintético"}


def _sitio_que_cierra(c: TestClient) -> int:
    sid = c.post("/sitios", json={"nombre": "Sanatorio Sintético"}).json()["id"]
    r = c.post(f"/sitios/{sid}/archivos", data={"tipo": "facturas_csv"},
               files={"archivo": ("facturas.csv", csv_facturas(serie_gc2(n=12, cuenta="111", pmax=100, pc=200)))})
    assert r.status_code == 200, r.text
    carga = c.get(f"/sitios/{sid}").json()["carga"]
    carga["sitio"]["iva_aplica"] = False
    carga["fecha_pliego"] = "2026-06-30"
    carga["facturas_origen"] = "pdf"
    carga["medidas"] = [
        {"tipo": "potencia", "id": "PC-111", "cuenta": "111"},
        {"tipo": "declarada", "id": "D-1", "nombre": "cotización sintética",
         "ahorro_declarado": _dato(8_000_000), "capex": _dato(300_000), "opex": _dato(5_000),
         "riesgo": {"descripcion": "uso", "duenio": "cliente"}, "verificable_por_cliente": True,
         "linea_base": "consumo", "linea_base_cerrada": True, "tope": _dato(1e12),
         "variables_ajuste": ["clima"]},
    ]
    carga["financiero"] = {"pct_csi": None, "plazo": 10,
                           "gasto_base": {"electricidad": _dato(40_000_000)}}
    assert c.put(f"/sitios/{sid}", json=carga).status_code == 200
    return sid


def test_financiero_que_cierra_por_la_api_y_en_los_exportes(cliente):
    p = cargar_parametros()
    sid = _sitio_que_cierra(cliente)
    r = cliente.post(f"/sitios/{sid}/evaluar")
    assert r.status_code == 200, r.text
    eid, res = r.json()["estimacion_id"], r.json()["resultado"]
    fin = res["financiero"]

    # 1. El financiero corre, cierra y el %CSI buscado da la TIR objetivo (= tasa del VAN, R9).
    assert fin["ok"] is True, fin.get("bloqueos")
    assert fin["cierra"] is True and not fin["no_cierra"]
    assert fin["pct_buscado"] is True and 0 < fin["pct_csi"] <= p.pct_csi_tope
    assert fin["tir"] == pytest.approx(p.tasa_van, abs=1e-4)
    assert all(fin["controles"].values())
    # Cascada R3 año por año: retribución = %CSI × (ahorro − OPEX); hospital = ahorro − retribución.
    for f in fin["filas"]:
        assert f["retribucion_csi"] == pytest.approx(f["pct_csi"] * (f["ahorro"] - f["opex"]), rel=1e-9)
        assert f["al_hospital"] == pytest.approx(f["ahorro"] - f["retribucion_csi"], rel=1e-9)
        assert f["al_hospital"] > 0
    assert len(fin["filas"]) == 10

    # 2. Excel: la hoja Flujo repite año por año lo que dio el motor.
    xl = cliente.get(f"/estimaciones/{eid}/excel")
    assert xl.status_code == 200
    wb = load_workbook(io.BytesIO(xl.content), data_only=True)
    hoja = wb["Flujo"]
    filas_xl = {}
    for fila in hoja.iter_rows(values_only=True):
        if isinstance(fila[0], int) and 1 <= fila[0] <= 10:
            filas_xl[fila[0]] = [v for v in fila[1:] if isinstance(v, (int, float))]
    assert set(filas_xl) == set(range(1, 11))
    for f in fin["filas"]:
        nums = filas_xl[f["anio"]]
        for clave in ("ahorro", "opex", "retribucion_csi", "flujo_csi", "al_hospital"):
            assert any(v == pytest.approx(f[clave], abs=0.01) for v in nums), (f["anio"], clave)
    textos_resumen = [str(v) for fila in wb["Resumen"].iter_rows(values_only=True) for v in fila if v is not None]
    assert not any("NO CIERRA" in t for t in textos_resumen)

    # 3. Word: dice el %CSI buscado y no dice "No cierra".
    wd = cliente.get(f"/estimaciones/{eid}/word")
    assert wd.status_code == 200
    texto = "\n".join(par.text for par in Document(io.BytesIO(wd.content)).paragraphs)
    assert "No cierra" not in texto
    assert "TIR" in texto

    # 4. Reproducir con las mismas versiones da lo mismo.
    rep = cliente.post(f"/estimaciones/{eid}/reproducir").json()
    assert rep["igual"] is True and rep["versiones_actuales_iguales"] is True
