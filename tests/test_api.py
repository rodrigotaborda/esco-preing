"""API de punta a punta con un sitio sintético (facturas inventadas, dos cuentas)."""
from __future__ import annotations

import csv
import io

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from core.exportes import validar_textos  # noqa: E402
from core.textos.validador import TextoProhibido  # noqa: E402
from tests.fabrica_facturas import serie_gc2  # noqa: E402

TRAMOS = ("punta", "llano", "valle")


def csv_facturas(facturas) -> bytes:
    cols = (["id", "cuenta", "tarifa", "periodo_ini", "periodo_fin"] + [f"pc_{t}" for t in TRAMOS]
            + [f"pmax_{t}" for t in TRAMOS] + [f"kwh_{t}" for t in TRAMOS] + ["kvarh_q1", "kvarh_q4"])
    out = io.StringIO()
    w = csv.DictWriter(out, cols)
    w.writeheader()
    for f in facturas:
        fila = {"id": f.id + f.cuenta, "cuenta": f.cuenta, "tarifa": f.tarifa,
                "periodo_ini": f.periodo_ini.isoformat(), "periodo_fin": f.periodo_fin.isoformat(),
                "kvarh_q1": f.kvarh_q1, "kvarh_q4": f.kvarh_q4}
        for t in TRAMOS:
            fila[f"pc_{t}"], fila[f"pmax_{t}"], fila[f"kwh_{t}"] = f.pc[t], f.pmax[t], f.kwh[t]
        w.writerow(fila)
    return out.getvalue().encode()


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    from api.main import app
    return TestClient(app)


def _sitio_cargado(c: TestClient, n_facturas: int = 12) -> int:
    sid = c.post("/sitios", json={"nombre": "Sanatorio Sintético"}).json()["id"]
    facturas = serie_gc2(n=n_facturas, cuenta="111", pmax=100, pc=200) + serie_gc2(n=n_facturas, cuenta="222", pmax=195, pc=200)
    r = c.post(f"/sitios/{sid}/archivos", data={"tipo": "facturas_csv"},
               files={"archivo": ("facturas.csv", csv_facturas(facturas))})
    assert r.status_code == 200, r.text
    carga = c.get(f"/sitios/{sid}").json()["carga"]
    assert carga["facturas_ute"] == "facturas_ute.csv"
    carga["sitio"]["iva_aplica"] = None                      # "no sé"
    carga["fecha_pliego"] = "2026-06-30"
    carga["facturas_origen"] = "pdf"
    carga["medidas"] = [{"tipo": "potencia", "id": "PC-111", "cuenta": "111"},
                        {"tipo": "potencia", "id": "PC-222", "cuenta": "222"},
                        {"tipo": "reactiva", "id": "Q-111", "cuenta": "111"}]
    carga["financiero"] = {"pct_csi": None, "plazo": 10}
    assert c.put(f"/sitios/{sid}", json=carga).status_code == 200
    return sid


def test_catalogo_sin_datos_de_clientes(cliente):
    cat = cliente.get("/catalogo").json()
    assert {"potencia", "reactiva"} <= set(cat["medidas"])
    assert "facturas_12" not in cat["datos"]


def test_sitio_de_punta_a_punta(cliente):
    sid = _sitio_cargado(cliente)
    r = cliente.post(f"/sitios/{sid}/evaluar")
    assert r.status_code == 200, r.text
    res = r.json()["resultado"]
    assert res["nivel"] == "N1"
    ids = {m["id"]: m for m in res["medidas"]}
    assert ids["PC-111"]["estimacion"] == "tarifaria_facturas" and ids["PC-111"]["cuenta_ute"] == "111"
    assert ids["PC-111"]["ahorro"]["valor"] > 0                # contratada 200, medida 100
    assert ids["PC-222"]["ahorro"]["valor"] < ids["PC-111"]["ahorro"]["valor"]   # cada cuenta con sus facturas
    assert res["financiero"]["ok"] is False                    # IVA "no sé" bloquea el financiero
    assert any("IVA" in b or "iva" in b for b in res["financiero"]["bloqueos"])

    eid = r.json()["estimacion_id"]
    e = cliente.get(f"/estimaciones/{eid}").json()
    assert e["versiones_actuales_iguales"] is True and "parametros" in e["versiones"]

    for fmt, magia in (("excel", b"PK"), ("word", b"PK")):
        x = cliente.get(f"/estimaciones/{eid}/{fmt}")
        assert x.status_code == 200, x.text
        assert x.content[:2] == magia and len(x.content) > 3000


def test_relevamiento_y_desvio(cliente):
    sid = _sitio_cargado(cliente)
    eid = cliente.post(f"/sitios/{sid}/evaluar").json()["estimacion_id"]
    esperado = cliente.get(f"/estimaciones/{eid}").json()["resultado"]["medidas"][0]
    real = esperado["ahorro"]["valor"] * 0.9
    assert cliente.put(f"/estimaciones/{eid}/relevamiento",
                       json={"reales": {esperado["id"]: real}}).status_code == 200
    assert cliente.put(f"/estimaciones/{eid}/relevamiento",
                       json={"reales": {"NO-EXISTE": 1}}).status_code == 422
    (d,) = [x for x in cliente.get(f"/estimaciones/{eid}/desvio").json() if x["id"] == esperado["id"]]
    assert d["real"] == pytest.approx(real)
    assert d["desvio"] == pytest.approx(real - esperado["ahorro"]["valor"])
    assert d["desvio_pct"] == pytest.approx(-0.1)


def test_sin_12_facturas_queda_amarillo_y_exporta(cliente):
    sid = _sitio_cargado(cliente, n_facturas=4)
    r = cliente.post(f"/sitios/{sid}/evaluar").json()
    res = r["resultado"]
    assert res["nivel"] is None and res["semaforo"]["color"] == "amarillo"
    assert all(m["ahorro"]["valor"] == 0 for m in res["medidas"])  # R6: sin 12 facturas, ahorro 0
    for fmt in ("excel", "word"):
        assert cliente.get(f"/estimaciones/{r['estimacion_id']}/{fmt}").status_code == 200


def test_exporte_con_termino_prohibido_no_sale(cliente, monkeypatch):
    sid = _sitio_cargado(cliente)
    eid = cliente.post(f"/sitios/{sid}/evaluar").json()["estimacion_id"]
    import api.main as m
    original = m.Base.estimacion

    def con_texto_prohibido(self, i):
        e = original(self, i)
        e["resultado"]["semaforo"]["avisos"].append("Se aplicará el protocolo IPMVP")
        return e
    monkeypatch.setattr(m.Base, "estimacion", con_texto_prohibido)
    for fmt in ("excel", "word"):
        r = cliente.get(f"/estimaciones/{eid}/{fmt}")
        assert r.status_code == 422 and "IPMVP" in r.text


def test_validador_de_exportes():
    validar_textos([("A1", "metodología de cálculo del ahorro acordada con el cliente")])
    with pytest.raises(TextoProhibido) as e:
        validar_textos([("Resumen!B3", "ok"), ("Word, párrafo 4", "plan de medición y verificación")])
    assert "Word, párrafo 4" in str(e.value)


def test_errores_claros(cliente):
    assert cliente.get("/sitios/999").status_code == 404
    assert cliente.post("/sitios", json={"nombre": "  "}).status_code == 422
    sid = cliente.post("/sitios", json={"nombre": "Vacío"}).json()["id"]
    r = cliente.post(f"/sitios/{sid}/evaluar")
    assert r.status_code == 422 and "fecha_pliego" in r.text
