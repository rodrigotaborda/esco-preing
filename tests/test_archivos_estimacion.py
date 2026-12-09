"""Hallazgo 9 de la revisión de H6: un archivo "otro" podía pisar la planilla de facturas, dos "otro" con el
mismo nombre se pisaban, y una estimación vieja no se podía reproducir si se volvía a subir el CSV.
Datos sintéticos."""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tests.test_api import _sitio_cargado, csv_facturas  # noqa: E402
from tests.fabrica_facturas import serie_gc2  # noqa: E402


@pytest.fixture
def cli(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    from api.main import app
    return TestClient(app)


def _subir(cli, sid, tipo, nombre, contenido: bytes):
    r = cli.post(f"/sitios/{sid}/archivos", data={"tipo": tipo}, files={"archivo": (nombre, contenido)})
    assert r.status_code == 200, r.text
    return r.json()


def test_otro_archivo_no_pisa_las_facturas(cli):
    sid = _sitio_cargado(cli)
    antes = cli.post(f"/sitios/{sid}/evaluar").json()["resultado"]
    _subir(cli, sid, "otro", "facturas_ute.csv", b"cualquier cosa")
    despues = cli.post(f"/sitios/{sid}/evaluar")
    assert despues.status_code == 200, despues.text
    assert despues.json()["resultado"]["medidas"] == antes["medidas"]


def test_dos_otros_con_el_mismo_nombre_se_guardan_los_dos(cli):
    sid = _sitio_cargado(cli)
    a = _subir(cli, sid, "otro", "plano.pdf", b"version 1")["guardado"]
    b = _subir(cli, sid, "otro", "plano.pdf", b"version 2")["guardado"]
    assert a != b
    rutas = [x["ruta"] for x in cli.get(f"/sitios/{sid}/archivos").json() if x["tipo"] == "otro"]
    assert sorted(rutas) == sorted([a, b])


def test_estimacion_vieja_se_reproduce_aunque_se_vuelva_a_subir_el_csv(cli):
    sid = _sitio_cargado(cli)
    eid = cli.post(f"/sitios/{sid}/evaluar").json()["estimacion_id"]
    # otro CSV de facturas: el sitio cambia, la estimación vieja no
    _subir(cli, sid, "facturas_csv", "f2.csv", csv_facturas(serie_gc2(cuenta="111", pmax=180, pc=200)))
    nueva = cli.post(f"/sitios/{sid}/evaluar").json()["resultado"]
    vieja = cli.get(f"/estimaciones/{eid}").json()["resultado"]
    assert nueva["medidas"] != vieja["medidas"]
    r = cli.post(f"/estimaciones/{eid}/reproducir")
    assert r.status_code == 200, r.text
    assert r.json()["igual"] is True
