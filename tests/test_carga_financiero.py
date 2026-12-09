"""Hallazgo 11 de la revisión de H6: una clave desconocida en el bloque financiero daba error 500.
Ahora el mensaje dice cuál es y cuáles valen (422). Datos sintéticos."""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tests.test_api import _sitio_cargado  # noqa: E402


def test_clave_desconocida_en_financiero_da_mensaje_claro(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    from api.main import app
    cli = TestClient(app, raise_server_exceptions=False)
    sid = _sitio_cargado(cli)
    carga = cli.get(f"/sitios/{sid}").json()["carga"]
    carga["financiero"] = {"pct_csi": None, "plazo": 10, "tasa": 0.2}
    cli.put(f"/sitios/{sid}", json=carga)
    r = cli.post(f"/sitios/{sid}/evaluar")
    assert r.status_code == 422, r.text
    assert "tasa" in r.text and "pct_csi" in r.text            # nombra la clave mala y las que valen


def test_claves_validas_siguen_andando(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    from api.main import app
    cli = TestClient(app)
    sid = _sitio_cargado(cli)
    carga = cli.get(f"/sitios/{sid}").json()["carga"]
    carga["financiero"] = {"pct_csi": None, "plazo": 10, "pct_iva_incluido": False, "anio_inicio": None}
    cli.put(f"/sitios/{sid}", json=carga)
    assert cli.post(f"/sitios/{sid}/evaluar").status_code == 200
