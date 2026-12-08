"""Pliego UTE versionado con vigencia."""
import datetime as dt
import json

import pytest

from core.tarifas.pliego import SinPliegoVigente, cargar_pliegos, pliego_vigente

FRANJAS = ("valle", "llano", "punta")


def test_hay_pliego_2026_y_es_el_vigente_hoy():
    p = pliego_vigente(dt.date(2026, 12, 8))
    assert p["_vigencia"] == dt.date(2026, 1, 1)
    assert "GC2" in p["tarifas"]  # tarifa de los hospitales en media tensión


def test_antes_de_cualquier_pliego_da_error():
    with pytest.raises(SinPliegoVigente):
        pliego_vigente(dt.date(2020, 1, 1))


def test_estructura_y_precios_coherentes():
    for p in cargar_pliegos():
        assert p["vigencia"] and p["fuente"]
        for nombre, t in p["tarifas"].items():
            for tipo in ("e", "p"):
                precios = [t[tipo][f] for f in FRANJAS]
                assert all(x > 0 for x in precios), f"{p['_archivo']} {nombre}: precio no positivo"
                assert precios == sorted(precios), f"{p['_archivo']} {nombre}: {tipo} no cumple Valle <= Llano <= Punta"
            assert t["fijo"] > 0
        assert set(p["reactiva_grupo2"]) >= {"umbral", "coef", "coef_adicional", "umbral_adicional"}


def test_elige_el_pliego_correcto_por_fecha(tmp_path):
    for anio, precio in ((2026, 2.0), (2027, 3.0)):
        (tmp_path / f"pliego_ute_{anio}-01.json").write_text(json.dumps({
            "vigencia": f"{anio}-01-01", "fuente": "prueba",
            "tarifas": {"GC2": {"e": {"valle": precio, "llano": precio, "punta": precio},
                                "p": {"valle": 1, "llano": 1, "punta": 1}, "fijo": 1}},
            "reactiva_grupo2": {}}), encoding="utf-8")
    assert pliego_vigente(dt.date(2026, 12, 31), tmp_path)["tarifas"]["GC2"]["e"]["valle"] == 2.0
    assert pliego_vigente(dt.date(2027, 1, 1), tmp_path)["tarifas"]["GC2"]["e"]["valle"] == 3.0
