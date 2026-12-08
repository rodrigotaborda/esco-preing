"""Pliego UTE oficial versionado por fecha, con cambios de mitad de año."""
import datetime as dt
import json

import pytest

from core.tarifa.pliego import SinPliegoVigente, cargar_pliegos, pliego_vigente, regla_reactiva, tarifa

FRANJAS = ("valle", "llano", "punta")


def test_pliegos_2025_y_2026_oficiales():
    archivos = [p["_archivo"] for p in cargar_pliegos()]
    assert archivos == ["pliego_ute_2025.json", "pliego_ute_2026.json"]
    for p in cargar_pliegos():
        assert "ute.com.uy" in p["fuente"]  # sale del PDF oficial, no de una factura


def test_vigente_hoy_es_2026_y_tiene_las_tarifas_de_hospitales():
    p = pliego_vigente(dt.date(2026, 12, 8))
    assert p["_archivo"] == "pliego_ute_2026.json"
    for nombre in ("MC1", "MC2", "MC3", "GC1", "GC2", "GC3"):
        tarifa(p, nombre)


def test_antes_de_cualquier_pliego_da_error():
    with pytest.raises(SinPliegoVigente):
        pliego_vigente(dt.date(2020, 1, 1))


def test_tarifa_inexistente_da_error():
    with pytest.raises(SinPliegoVigente):
        tarifa(pliego_vigente(dt.date(2026, 1, 1)), "XX9")


def test_estructura_y_precios_coherentes():
    for p in cargar_pliegos():
        assert p["tramos_horarios"]["todos_los_dias"] is True  # MC/GC: punta también fines de semana
        for nombre, t in p["tarifas"].items():
            e = [t["e"][f] for f in FRANJAS]
            assert all(x > 0 for x in e) and e == sorted(e), f"{p['_archivo']} {nombre}: energía"
            assert set(t["p"]) == set(t["tramos_potencia"])
            p_orden = [t["p"][tr] for tr in reversed(t["tramos_potencia"])]
            assert p_orden == sorted(p_orden), f"{p['_archivo']} {nombre}: potencia"
            assert t["fijo"] > 0
            assert t["minimo_facturable_pc"] == (0.5 if nombre == "MC1" else 1.0)
            assert t["nivel"] in p["reactiva"]["A_por_nivel"]


def test_cambio_de_julio_2025_en_potencia_valle_mc1():
    assert tarifa(pliego_vigente(dt.date(2025, 6, 30)), "MC1")["p"]["valle"] == 10.3
    assert tarifa(pliego_vigente(dt.date(2025, 7, 1)), "MC1")["p"]["valle"] == 20.0
    # el cambio no toca el archivo cargado de nuevo
    assert tarifa(pliego_vigente(dt.date(2025, 1, 1)), "MC1")["p"]["valle"] == 10.3


@pytest.mark.parametrize("fecha, tarifa_, ratio, umbral, k1", [
    (dt.date(2026, 6, 30), "GC2", "QI", 0.426, True),
    (dt.date(2026, 7, 1), "GC2", "QI+QIV", 0.329, True),
    (dt.date(2026, 12, 1), "GC2", "QI+QIV", 0.329, False),
    (dt.date(2026, 12, 1), "MC2", "QI+QIV", 0.329, False),
    (dt.date(2026, 12, 1), "MC1", "QI", 0.426, True),
    (dt.date(2025, 3, 1), "GC3", "QI+QIV", 0.329, False),
])
def test_regimen_de_reactiva_por_fecha(fecha, tarifa_, ratio, umbral, k1):
    r = regla_reactiva(pliego_vigente(fecha), tarifa_)
    assert (r["ratio"], r["umbral"], r["k1"]) == (ratio, umbral, k1)


def test_A_del_k1_segun_tension():
    p = pliego_vigente(dt.date(2026, 7, 1))
    assert regla_reactiva(p, "MC1")["A"] == 23
    assert regla_reactiva(p, "GC2")["A"] == 18
    assert regla_reactiva(p, "MC3")["A"] == 12


def test_elige_el_pliego_correcto_por_fecha(tmp_path):
    for anio, precio in ((2026, 2.0), (2027, 3.0)):
        (tmp_path / f"pliego_ute_{anio}.json").write_text(json.dumps({
            "vigencia": f"{anio}-01-01", "fuente": "prueba",
            "tarifas": {"GC2": {"e": {"valle": precio, "llano": precio, "punta": precio}}},
            "cambios": [{"desde": f"{anio}-07-01", "tarifas": {"GC2": {"e": {"valle": precio + 0.5}}}}]}),
            encoding="utf-8")
    assert pliego_vigente(dt.date(2026, 12, 31), tmp_path)["tarifas"]["GC2"]["e"]["valle"] == 2.5
    assert pliego_vigente(dt.date(2027, 1, 1), tmp_path)["tarifas"]["GC2"]["e"]["valle"] == 3.0
    assert pliego_vigente(dt.date(2027, 1, 1), tmp_path)["tarifas"]["GC2"]["e"]["llano"] == 3.0
