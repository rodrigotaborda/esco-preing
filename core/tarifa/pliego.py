"""Pliego tarifario UTE versionado por fecha (config/pliegos/pliego_ute_AAAA.json).

Cada archivo es el pliego que UTE publica en enero, copiado del PDF oficial (campo "fuente").
Los cambios que el mismo pliego anuncia a mitad de año van en "cambios" (precios) y en
"reactiva.regimenes" (fórmula de reactiva), cada uno con su fecha "desde".
Precios sin IVA, en pesos.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
from pathlib import Path
from typing import List

from core.parametros import RAIZ

CARPETA_PLIEGOS = RAIZ / "config" / "pliegos"
TRAMOS_ENERGIA = ("punta", "llano", "valle")


class SinPliegoVigente(LookupError):
    """No hay pliego cargado para esa fecha, o la tarifa no está en el pliego."""


def cargar_pliegos(carpeta: Path | str = CARPETA_PLIEGOS) -> List[dict]:
    """Todos los pliegos de la carpeta, ordenados del más viejo al más nuevo (sin aplicar cambios)."""
    pliegos = []
    for archivo in sorted(Path(carpeta).glob("pliego_ute_*.json")):
        with open(archivo, encoding="utf-8") as f:
            d = json.load(f)
        d["_vigencia"] = dt.date.fromisoformat(d["vigencia"])
        d["_archivo"] = archivo.name
        pliegos.append(d)
    return sorted(pliegos, key=lambda d: d["_vigencia"])


def _mezclar(base: dict, cambio: dict) -> None:
    for k, v in cambio.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _mezclar(base[k], v)
        else:
            base[k] = v


def pliego_vigente(fecha: dt.date, carpeta: Path | str = CARPETA_PLIEGOS) -> dict:
    """El pliego más nuevo cuya vigencia empezó en o antes de la fecha, con los cambios de
    mitad de año ya aplicados hasta esa fecha. "_fecha" guarda la fecha pedida."""
    candidatos = [p for p in cargar_pliegos(carpeta) if p["_vigencia"] <= fecha]
    if not candidatos:
        raise SinPliegoVigente(f"No hay pliego UTE cargado vigente al {fecha.isoformat()}")
    p = copy.deepcopy(candidatos[-1])
    for c in sorted(p.get("cambios", []), key=lambda c: c["desde"]):
        if dt.date.fromisoformat(c["desde"]) <= fecha:
            _mezclar(p["tarifas"], c.get("tarifas", {}))
    p["_fecha"] = fecha
    return p


def tarifa(pliego: dict, nombre: str) -> dict:
    """Precios y reglas de una tarifa (MC1, GC2, ...)."""
    if nombre not in pliego["tarifas"]:
        raise SinPliegoVigente(f"La tarifa {nombre} no está cargada en {pliego['_archivo']}")
    return pliego["tarifas"][nombre]


def regla_reactiva(pliego: dict, nombre_tarifa: str) -> dict:
    """Fórmula de reactiva que aplica a la tarifa en la fecha del pliego (pliego["_fecha"]).

    Devuelve ratio ("QI" o "QI+QIV"), umbral, k1 (si hay recargo sobre energía punta),
    A (% del K1 según tensión), coeficientes del K2 y el texto del régimen.
    """
    rx = pliego["reactiva"]
    fecha = pliego["_fecha"]
    vigentes = [r for r in rx["regimenes"] if dt.date.fromisoformat(r["desde"]) <= fecha]
    if not vigentes:
        raise SinPliegoVigente(f"No hay régimen de reactiva vigente al {fecha.isoformat()}")
    regimen = max(vigentes, key=lambda r: r["desde"])
    for regla in regimen["reglas"]:
        if nombre_tarifa in regla["tarifas"]:
            nivel = tarifa(pliego, nombre_tarifa)["nivel"]
            return {
                "ratio": regla["ratio"], "umbral": regla["umbral"], "k1": regla["k1"],
                "A": rx["A_por_nivel"][nivel] if regla["k1"] else None,
                "coef_k2": rx["coef_k2"], "coef_k2_adicional": rx["coef_k2_adicional"],
                "umbral_adicional": rx["umbral_adicional"],
                "regimen": f"desde {regimen['desde']}: {regimen['nota']}",
            }
    raise SinPliegoVigente(f"La tarifa {nombre_tarifa} no tiene regla de reactiva en {pliego['_archivo']}")
