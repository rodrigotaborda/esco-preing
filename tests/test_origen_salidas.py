"""Hallazgo 7 de la revisión de H6: cada dato lleva origen y confianza (regla 11) también en pantalla y
exportes: ahorro, CAPEX y OPEX por medida y los totales del paquete. Datos sintéticos."""
from __future__ import annotations

import pytest

from core.decision.evaluacion import evaluar
from core.exportes.excel import libro
from core.exportes.word import documento
from core.medidas.fisicas import MedidaR7
from core.resumen import resumen
from tests.test_medidas import ctx, d, declarada


@pytest.fixture(scope="module")
def res():
    r7 = MedidaR7(id="R", nombre="r", ahorro_estimado=d(41_000, origen="estimado", conf="baja"))
    return resumen(evaluar([declarada("A", 41_000), r7], ctx()))


def _fila(texto_tabla, mid):
    (f,) = [f for f in texto_tabla if f and f[0].split(":")[0] == mid]
    return " | ".join(f)


def test_word_medidas_y_totales_con_origen(res):
    doc = documento(res, "Sintético", "2026-12-09", {})
    (t,) = doc.tables
    filas = [[c.text for c in row.cells] for row in t.rows]
    assert "Origen y confianza" in filas[0]
    r = _fila(filas, "R")
    assert "ahorro estimado, confianza baja" in r                 # estimado sigue estimado al pasar a USD
    assert "CAPEX [A CONFIRMAR]" in r                             # R7 sin lectura elegida: no se inventa
    a = _fila(filas, "A")
    # dato real pasado a USD: calculado (no estimado); CAPEX y OPEX reales tal cual
    assert "ahorro calculado, confianza alta" in a and "CAPEX real, confianza alta" in a and "OPEX real" in a
    texto = " ".join(p.text for p in doc.paragraphs)
    p = res["paquete"]
    assert f"ahorro: {p['ahorro']['origen']}, confianza {p['ahorro']['confianza']}" in texto
    assert p["capex"]["valor"] is None and "CAPEX: [A CONFIRMAR]" in texto      # falta el CAPEX de R


def test_excel_medidas_con_origen_de_ahorro_capex_y_opex(res):
    ws = libro(res, "Sintético", "2026-12-09", {})["Medidas"]
    filas = [[str(c.value) for c in fila if c.value is not None] for fila in ws.iter_rows()]
    assert any("Origen y confianza (ahorro / CAPEX / OPEX)" in f for f in filas)
    r = _fila(filas, "R")
    assert "estimado, baja / [A CONFIRMAR] / [A CONFIRMAR]" in r
    assert "calculado, alta / real, alta / real, alta" in _fila(filas, "A")


def test_pantalla_muestra_origen_y_capex_opex_por_medida(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from fastapi.testclient import TestClient
    import httpx
    from tests.test_ui import _app, _boton, _sitio
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    monkeypatch.setenv("ESCO_API", "http://api-prueba")
    from api.main import app
    cli = TestClient(app)
    monkeypatch.setattr(httpx, "request",
                        lambda metodo, url, timeout=None, **kw: cli.request(metodo, url.replace("http://api-prueba", ""), **kw))
    sid = _sitio(cli, "Sitio A", 1000, "fA")
    carga = cli.get(f"/sitios/{sid}").json()["carga"]
    carga["medidas"] = [{"tipo": "r7", "id": "R", "ahorro_estimado": {"valor": 41000, "origen": "estimado",
                                                                    "confianza": "baja", "fuente": "sintético"}}]
    cli.put(f"/sitios/{sid}", json=carga)
    at = _app(sid)
    _boton(at, "Calcular y guardar estimación").click().run()
    assert not at.exception
    (tabla,) = [x.value for x in at.dataframe if "medida" in x.value.columns]
    for col in ("origen ahorro", "CAPEX", "origen CAPEX", "OPEX", "origen OPEX"):
        assert col in tabla.columns
    assert tabla.loc[0, "origen ahorro"] == "estimado, baja"
