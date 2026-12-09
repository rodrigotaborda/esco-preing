"""Hallazgo 2 de la revisión de H6: la cuenta UTE se compara siempre como texto, sin espacios ni ceros perdidos.

Datos sintéticos: cuentas inventadas y facturas de tests/fabrica_facturas.py.
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tests.test_api import csv_facturas  # noqa: E402
from tests.fabrica_facturas import serie_gc2  # noqa: E402

NOTA_CEROS = "cuenta escrita sin los ceros iniciales: se usó 0012345670"


@pytest.fixture
def cli(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    from api.main import app
    return TestClient(app, raise_server_exceptions=False)


def _evaluar(cli, cuentas_facturas, cuenta_medida, tipo="potencia"):
    """Sitio con 12 facturas por cada cuenta de 'cuentas_facturas' y una medida con 'cuenta_medida'."""
    sid = cli.post("/sitios", json={"nombre": "Sintético"}).json()["id"]
    facturas = [f for c in cuentas_facturas for f in serie_gc2(cuenta=c, pmax=100, pc=200)]
    r = cli.post(f"/sitios/{sid}/archivos", data={"tipo": "facturas_csv"},
                 files={"archivo": ("f.csv", csv_facturas(facturas))})
    assert r.status_code == 200, r.text
    carga = cli.get(f"/sitios/{sid}").json()["carga"]
    carga.update(fecha_pliego="2026-06-30", medidas=[{"tipo": tipo, "id": "M", "cuenta": cuenta_medida}])
    assert cli.put(f"/sitios/{sid}", json=carga).status_code == 200
    r = cli.post(f"/sitios/{sid}/evaluar")
    assert r.status_code == 200, r.text
    (m,) = r.json()["resultado"]["medidas"]
    return m, r.json()["estimacion_id"]


@pytest.fixture
def ahorro_texto(cli):
    m, _ = _evaluar(cli, ["7301234000"], "7301234000")
    assert m["ahorro"]["valor"] > 0
    return m["ahorro"]["valor"]


@pytest.mark.parametrize("escrita", [7301234000, " 7301234000 ", "7301 234 000", 7301234000.0])
def test_cuenta_como_numero_o_con_espacios_da_el_mismo_ahorro(cli, ahorro_texto, escrita):
    m, eid = _evaluar(cli, ["7301234000"], escrita)
    assert m["ahorro"]["valor"] == ahorro_texto
    assert m["cuenta_ute"] == "7301234000"
    for fmt in ("excel", "word"):
        assert cli.get(f"/estimaciones/{eid}/{fmt}").status_code == 200


def test_facturas_con_espacios_en_la_cuenta(cli, ahorro_texto):
    m, _ = _evaluar(cli, [" 7301234000 "], "7301234000")
    assert m["ahorro"]["valor"] == ahorro_texto


def test_cuenta_que_perdio_los_ceros_usa_la_de_las_facturas_y_lo_avisa(cli):
    referencia, _ = _evaluar(cli, ["0012345670"], "0012345670")
    m, eid = _evaluar(cli, ["0012345670"], 12345670)
    assert m["ahorro"]["valor"] == referencia["ahorro"]["valor"] > 0
    assert m["cuenta_ute"] == "0012345670"
    assert NOTA_CEROS in m["notas"]
    from openpyxl import load_workbook
    import io
    from docx import Document
    wb = load_workbook(io.BytesIO(cli.get(f"/estimaciones/{eid}/excel").content))
    xl = " ".join(str(c.value) for ws in wb for fila in ws.iter_rows() for c in fila if c.value is not None)
    doc = Document(io.BytesIO(cli.get(f"/estimaciones/{eid}/word").content))
    wd = " ".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for f in t.rows for c in f.cells])
    assert NOTA_CEROS in xl and NOTA_CEROS in wd


def test_cuenta_que_no_esta_en_las_facturas_lo_dice(cli):
    m, eid = _evaluar(cli, ["111", "222"], "999")
    assert m["ahorro"]["valor"] == 0
    assert "no hay facturas de la cuenta 999 (en las facturas hay: 111, 222)" in " ".join(m["notas"])
    assert "sin facturas" not in " ".join(m["notas"])
    assert cli.get(f"/estimaciones/{eid}/excel").status_code == 200


def test_sin_ceros_y_dos_cuentas_posibles_no_elige(cli):
    m, _ = _evaluar(cli, ["0123", "00123"], 123)
    assert m["ahorro"]["valor"] == 0
    assert "más de una cuenta" in " ".join(m["notas"])


def test_reactiva_tambien_normaliza(cli):
    ref, _ = _evaluar(cli, ["7301234000"], "7301234000", tipo="reactiva")
    m, _ = _evaluar(cli, ["7301234000"], 7301234000, tipo="reactiva")
    assert m["ahorro"]["valor"] == ref["ahorro"]["valor"] and m["cuenta_ute"] == "7301234000"
    assert m["notas"] == ref["notas"] and "sin facturas" not in " ".join(m["notas"])


def test_la_pantalla_muestra_la_nota_y_guarda_la_cuenta_como_texto(cli, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from tests.conftest import RAIZ
    import httpx
    monkeypatch.setenv("ESCO_API", "http://api-prueba")
    monkeypatch.setattr(httpx, "request",
                        lambda metodo, url, timeout=None, **kw: cli.request(metodo, url.replace("http://api-prueba", ""), **kw))
    _, eid = _evaluar(cli, ["0012345670"], 12345670)
    sid = cli.get(f"/estimaciones/{eid}").json()["sitio_id"]
    at = AppTest.from_file(str(RAIZ / "ui" / "app.py"), default_timeout=60)
    at.session_state["sitio_id"] = sid
    at.run()
    assert not at.exception
    assert NOTA_CEROS in str([d.value.to_dict() for d in at.dataframe])
    # el casillero de la cuenta guarda texto: con ceros y sin convertir a número
    (caja,) = [t for t in at.text_input if t.label.startswith("cuenta UTE")]
    caja.set_value("0012345670").run()
    (b,) = [b for b in at.button if b.label == "Agregar medida"]
    b.click().run()
    cuentas = [m.get("cuenta") for m in cli.get(f"/sitios/{sid}").json()["carga"]["medidas"]]
    assert cuentas[-1] == "0012345670"
