"""Hallazgo 14: un relevamiento guardado tiene que poder corregirse y borrarse.

Guardar reemplaza el relevamiento entero de la estimación: lo que no se manda se borra.
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
from tests.test_api import _sitio_cargado, cliente  # noqa: E402,F401

try:
    from tests.test_ui import _app, _boton, cli  # noqa: F401
except pytest.skip.Exception:   # sin streamlit: solo corre el test de la API
    @pytest.fixture
    def cli():
        pytest.skip("sin streamlit")


def _medidas(c, eid):
    return [m["id"] for m in c.get(f"/estimaciones/{eid}").json()["resultado"]["medidas"]]


def test_guardar_reemplaza_y_vacio_borra(cliente):  # noqa: F811
    sid = _sitio_cargado(cliente)
    eid = cliente.post(f"/sitios/{sid}/evaluar").json()["estimacion_id"]
    a, b = _medidas(cliente, eid)[:2]
    put = lambda reales: cliente.put(f"/estimaciones/{eid}/relevamiento", json={"reales": reales})  # noqa: E731
    assert put({a: 100.0, b: 200.0}).status_code == 200
    assert cliente.get(f"/estimaciones/{eid}").json()["relevamiento"] == {a: 100.0, b: 200.0}
    assert put({a: 150.0}).status_code == 200                       # se destildó b
    assert cliente.get(f"/estimaciones/{eid}").json()["relevamiento"] == {a: 150.0}
    assert put({}).status_code == 200                                # se destildó todo
    assert cliente.get(f"/estimaciones/{eid}").json()["relevamiento"] == {}
    assert cliente.get(f"/estimaciones/{eid}/desvio").json() == []


def test_pantalla_destildar_y_guardar_borra(cli):  # noqa: F811
    c = cli
    sid = _sitio_cargado(c)
    eid = c.post(f"/sitios/{sid}/evaluar").json()["estimacion_id"]
    a = _medidas(c, eid)[0]
    assert c.put(f"/estimaciones/{eid}/relevamiento", json={"reales": {a: 100.0}}).status_code == 200
    at = _app(sid)
    (caja,) = [x for x in at.checkbox if x.key == f"r_{eid}_{a}"]
    caja.uncheck().run()
    _boton(at, "Guardar relevamiento").click().run()
    assert not at.exception
    assert c.get(f"/estimaciones/{eid}").json()["relevamiento"] == {}
