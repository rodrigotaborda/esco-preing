"""Hallazgo 10 de la revisión de H6: la pantalla traía escritos %CSI 0,65, plazo 10 y "tope 70%", y el Word los
rangos de la sensibilidad. Ahora salen de config/ (parámetros) y de lo que efectivamente corrió el motor."""
from __future__ import annotations

import dataclasses

import pytest

from core.parametros import cargar

pytest.importorskip("fastapi")
pytest.importorskip("streamlit")


@pytest.fixture
def at_con_parametros(tmp_path, monkeypatch):
    """Pantalla con parámetros distintos de los de hoy: si algo está escrito en el código, se nota."""
    from fastapi.testclient import TestClient
    import httpx
    from tests.test_ui import _app, _sitio
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    monkeypatch.setenv("ESCO_API", "http://api-prueba")
    import api.main as m
    otros = dataclasses.replace(cargar(), pct_csi_tope=0.6, plazo_anios=12)
    monkeypatch.setattr(m, "cargar_parametros", lambda: otros)
    cli = TestClient(m.app)
    monkeypatch.setattr(httpx, "request",
                        lambda metodo, url, timeout=None, **kw: cli.request(metodo, url.replace("http://api-prueba", ""), **kw))
    sid = _sitio(cli, "Sitio A", 1000, "fA")
    at = _app(sid)
    at.checkbox(key=f"s{sid}_usar_fin").check().run()
    return at, sid


def test_pantalla_toma_tope_y_plazo_de_los_parametros(at_con_parametros):
    at, sid = at_con_parametros
    assert not at.exception
    caja = at.checkbox(key=f"s{sid}_buscar_pct")
    assert "tope 60%" in caja.label and "70%" not in caja.label
    assert at.number_input(key=f"s{sid}_plazo").value == 12


def test_pct_csi_sin_dato_no_arranca_en_un_valor_inventado(at_con_parametros):
    at, sid = at_con_parametros
    at.checkbox(key=f"s{sid}_buscar_pct").uncheck().run()
    assert at.number_input(key=f"s{sid}_pct_csi").value is None


def test_word_describe_la_sensibilidad_que_corrio():
    from core.exportes.word import documento
    from tests.test_financiero import GASTO, ctx, medida
    from core.decision.evaluacion import evaluar
    from core.resumen import resumen
    res = resumen(evaluar([medida()], ctx(), financiero={"gasto_base": GASTO}))
    res["sensibilidad"] = [e for e in res["sensibilidad"] if e["grupo"] != "Ahorro realizado" or
                           e["nombre"] in ("100%", "70%")]
    texto = " ".join(p.text for p in documento(res, "Sintético", "2026-12-09", {}).paragraphs)
    assert "Ahorro realizado: 100% a 70%" in texto
    assert "100% a 50%" not in texto and "OPEX: +20% a +50%" in texto
