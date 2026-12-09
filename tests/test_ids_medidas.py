"""Hallazgo 3 de la revisión de H6: dos medidas con el mismo id se pisaban (rango mal armado).
Ahora el id repetido se rechaza con un mensaje claro y la pantalla propone ids que no se repiten. Datos sintéticos."""
from __future__ import annotations

import pytest

from core.medidas.paquete import calcular_paquete
from core.medidas.tarifarias import PotenciaContratada
from tests.fabrica_facturas import serie_gc2
from tests.test_medidas import ctx, declarada


def test_paquete_rechaza_ids_repetidos():
    with pytest.raises(ValueError, match="id de medida repetido: X"):
        calcular_paquete([declarada("X", 1000), declarada("X", 2000)], ctx())


def test_rango_coherente_con_ids_distintos():
    from core.decision.evaluacion import evaluar
    c = ctx(serie_gc2(cuenta="111", pmax=100, pc=200) + serie_gc2(cuenta="222", pmax=100, pc=200))
    dec = evaluar([PotenciaContratada(id="X1", cuenta="111"), PotenciaContratada(id="X2", cuenta="222")], c)
    assert dec.ahorro_min.valor <= dec.paquete.ahorro.valor <= dec.ahorro_max.valor


def test_api_responde_422_con_ids_repetidos(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    from api.main import app
    cli = TestClient(app)
    sid = cli.post("/sitios", json={"nombre": "Sintético"}).json()["id"]
    carga = cli.get(f"/sitios/{sid}").json()["carga"]
    carga.update(fecha_pliego="2026-06-30", medidas=[{"tipo": "potencia", "id": "X"}, {"tipo": "reactiva", "id": "X"}])
    cli.put(f"/sitios/{sid}", json=carga)
    r = cli.post(f"/sitios/{sid}/evaluar")
    assert r.status_code == 422 and "id de medida repetido: X" in r.text


def test_pantalla_propone_un_id_libre_despues_de_quitar(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from tests.test_ui import _app, _sitio, cli as _cli  # noqa: F401
    from fastapi.testclient import TestClient
    import httpx
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    monkeypatch.setenv("ESCO_API", "http://api-prueba")
    from api.main import app
    cli = TestClient(app)
    monkeypatch.setattr(httpx, "request",
                        lambda metodo, url, timeout=None, **kw: cli.request(metodo, url.replace("http://api-prueba", ""), **kw))
    sid = _sitio(cli, "Sitio A", 1000, "fA")
    carga = cli.get(f"/sitios/{sid}").json()["carga"]
    carga["medidas"] = [{"tipo": "potencia", "id": "potencia-2"}]     # quedó la 2 después de quitar la 1
    cli.put(f"/sitios/{sid}", json=carga)
    at = _app(sid)
    (caja,) = [t for t in at.text_input if t.label == "Id de la medida"]
    assert caja.value != "potencia-2"
