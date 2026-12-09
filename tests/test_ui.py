"""Pantallas (Streamlit) contra la API real, en memoria, con datos sintéticos.

Hallazgos 1 y 6 de la revisión de H6: al cambiar de sitio no deben quedar datos ni resultados del anterior.
"""
from __future__ import annotations

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from tests.conftest import RAIZ  # noqa: E402
from tests.test_api import csv_facturas  # noqa: E402
from tests.fabrica_facturas import serie_gc2  # noqa: E402

APP = str(RAIZ / "ui" / "app.py")
API = "http://api-prueba"


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """La pantalla habla con la API por httpx: se redirige a un TestClient con base temporal."""
    monkeypatch.setenv("ESCO_DATOS", str(tmp_path))
    monkeypatch.setenv("ESCO_API", API)
    from api.main import app
    c = TestClient(app)
    import httpx

    def request(metodo, url, timeout=None, **kw):
        return c.request(metodo, url.replace(API, ""), **kw)
    monkeypatch.setattr(httpx, "request", request)
    return c


def _dato(valor, fuente):
    return {"valor": valor, "origen": "real", "confianza": "alta", "fuente": fuente}


def _sitio(c, nombre, superficie, fuente) -> int:
    sid = c.post("/sitios", json={"nombre": nombre}).json()["id"]
    carga = c.get(f"/sitios/{sid}").json()["carga"]
    carga["sitio"]["datos"] = {"superficie_m2": _dato(superficie, fuente)}
    carga["fecha_pliego"] = "2026-06-30"
    assert c.put(f"/sitios/{sid}", json=carga).status_code == 200
    return sid


def _app(sid: int) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["sitio_id"] = sid
    return at.run()


def _boton(at, etiqueta):
    (b,) = [b for b in at.button if b.label == etiqueta]
    return b


def test_cambiar_de_sitio_no_pisa_los_datos_del_nuevo(cli):
    a = _sitio(cli, "Sitio A", 1000, "fA")
    b = _sitio(cli, "Sitio B", 5000, "fB")
    at = _app(a)
    assert not at.exception
    at.sidebar.selectbox[0].set_value(b).run()
    assert not at.exception
    _boton(at, "Guardar datos del sitio").click().run()
    guardado = cli.get(f"/sitios/{b}").json()["carga"]["sitio"]["datos"]["superficie_m2"]
    assert (guardado["valor"], guardado["fuente"]) == (5000, "fB")
    # y A sigue intacto
    assert cli.get(f"/sitios/{a}").json()["carga"]["sitio"]["datos"]["superficie_m2"]["valor"] == 1000


def _textos(at) -> str:
    return " ".join(str(m.value) for m in list(at.markdown) + list(at.info) + list(at.warning) + list(at.caption))


def test_resultado_es_del_sitio_elegido_y_avisa_version(cli, monkeypatch):
    a = _sitio(cli, "Sitio A", 1000, "fA")
    b = _sitio(cli, "Sitio B", 5000, "fB")
    # A con 12 facturas y una medida de potencia -> nivel N1; B sin facturas
    cli.post(f"/sitios/{a}/archivos", data={"tipo": "facturas_csv"},
             files={"archivo": ("f.csv", csv_facturas(serie_gc2(cuenta="111", pmax=100, pc=200)))})
    carga = cli.get(f"/sitios/{a}").json()["carga"]
    carga["medidas"] = [{"tipo": "potencia", "id": "PC-A", "cuenta": "111"}]
    cli.put(f"/sitios/{a}", json=carga)

    at = _app(a)
    _boton(at, "Calcular y guardar estimación").click().run()
    assert not at.exception
    assert "PC-A" in str([d.value for d in at.dataframe])

    at.sidebar.selectbox[0].set_value(b).run()
    assert not at.exception
    assert "PC-A" not in str([d.value for d in at.dataframe])
    assert "Todavía no hay estimación para este sitio" in _textos(at)

    # al volver a A se ve su última estimación guardada; si la configuración cambió, se avisa
    import api.main as m
    monkeypatch.setattr(m, "versiones", lambda: {"parametros": "otra"})
    at.sidebar.selectbox[0].set_value(a).run()
    assert not at.exception
    assert "PC-A" in str([d.value for d in at.dataframe])
    assert "otra versión" in _textos(at)


# ---------- hallazgo 8: lo que no se sabe queda [A CONFIRMAR], nunca 0 ----------

def test_costo_fijo_con_no_se_queda_a_confirmar(cli):
    sid = _sitio(cli, "Sitio A", 1000, "fA")
    at = _app(sid)
    k = lambda n: f"s{sid}_{n}"  # noqa: E731  (misma regla de claves que ui/app.py)
    at.text_input(key=k("fijo_nombre")).set_value("Ingeniería")
    at.checkbox(key=k("ns_fijo_capex")).check()                 # CAPEX: no sé
    at.checkbox(key=k("ns_fijo_opex")).uncheck().run()          # OPEX: se sabe (habilita el número)
    at.number_input(key=k("v_fijo_opex")).set_value(5000.0)
    at.selectbox(key=k("o_fijo_opex")).set_value("externo")
    at.selectbox(key=k("c_fijo_opex")).set_value("alta")
    at.text_input(key=k("f_fijo_opex")).set_value("cotización sintética")
    (b,) = [b for b in at.button if b.label == "Agregar costo fijo"]
    b.click().run()
    assert not at.exception
    (c,) = cli.get(f"/sitios/{sid}").json()["carga"]["costos_fijos"]
    assert c["nombre"] == "Ingeniería"
    assert c["capex"]["valor"] is None                         # nunca 0
    assert (c["opex"]["valor"], c["opex"]["origen"], c["opex"]["confianza"], c["opex"]["fuente"]) == \
        (5000.0, "externo", "alta", "cotización sintética")
    assert "CAPEX [A CONFIRMAR]" in " ".join(m.value for m in at.markdown)


def test_dato_sin_valor_al_destildar_no_se_no_arranca_como_real(cli):
    sid = _sitio(cli, "Sitio A", 1000, "fA")
    at = _app(sid)
    assert at.selectbox(key=f"s{sid}_o_camas").value == "estimado"
    assert at.selectbox(key=f"s{sid}_c_camas").value == "baja"
