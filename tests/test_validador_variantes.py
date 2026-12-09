"""Hallazgo 12 de la revisión de H6: el validador dejaba pasar variantes de los términos prohibidos (R11,
regla 13) y no revisaba lo que muestran la pantalla y la API. Datos sintéticos."""
from __future__ import annotations

from pathlib import Path

import pytest

from core.textos.validador import buscar_prohibidos
from tests.conftest import RAIZ


@pytest.mark.parametrize("texto", [
    "plan de medición & verificación", "verificación y medición del ahorro", "un esquema M y V",
    "protocolo I.P.M.V.P.", "según I P M V P", "M+V", "M/V", "MyV", "mediciones y verificaciones",
    "medición e verificación", "measurement and verification", "Measurement & Verification",
    "estándar internacional de verificación", "estandares internacionales de verificacion",
])
def test_detecta_variantes(texto):
    assert buscar_prohibidos(texto), texto


@pytest.mark.parametrize("texto", [
    "metodología de cálculo del ahorro acordada con el cliente", "verificación de la factura UTE",
    "medición del consumo de la bomba", "M3 y V2", "MC1 y GC2", "Mvd y Canelones", "kWh y kVArh",
])
def test_no_marca_textos_normales(texto):
    assert not buscar_prohibidos(texto), texto


@pytest.mark.parametrize("ruta", ["ui/app.py", "api/main.py", "api/db.py", "core/resumen.py", "core/carga.py"])
def test_textos_de_pantalla_y_api_limpios(ruta):
    assert not buscar_prohibidos((RAIZ / ruta).read_text(encoding="utf-8")), ruta


def test_la_api_no_devuelve_resultados_con_terminos_prohibidos(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    from api.main import app
    cli = TestClient(app)
    sid = cli.post("/sitios", json={"nombre": "Sintético"}).json()["id"]
    carga = cli.get(f"/sitios/{sid}").json()["carga"]
    carga.update(fecha_pliego="2026-06-30", medidas=[{
        "tipo": "r7", "id": "R", "nombre": "ahorro según protocolo I.P.M.V.P.",
        "ahorro_estimado": {"valor": 41000, "origen": "estimado", "confianza": "baja", "fuente": "sintético"}}])
    cli.put(f"/sitios/{sid}", json=carga)
    r = cli.post(f"/sitios/{sid}/evaluar")
    assert r.status_code == 422 and "IPMVP" in r.text
    assert cli.get("/estimaciones", params={"sitio_id": sid}).json() == []       # no se guarda
