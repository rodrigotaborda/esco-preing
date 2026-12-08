"""Pliego tarifario UTE versionado por fecha de vigencia (config/pliegos/pliego_ute_AAAA-MM.json).

Cada enero se agrega un archivo nuevo; el código elige el vigente para la fecha de cada factura.
Precios sin IVA, en pesos.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import List

from core.parametros import RAIZ

CARPETA_PLIEGOS = RAIZ / "config" / "pliegos"


class SinPliegoVigente(LookupError):
    """No hay pliego cargado para esa fecha."""


def cargar_pliegos(carpeta: Path | str = CARPETA_PLIEGOS) -> List[dict]:
    """Todos los pliegos de la carpeta, ordenados del más viejo al más nuevo."""
    pliegos = []
    for archivo in sorted(Path(carpeta).glob("pliego_ute_*.json")):
        with open(archivo, encoding="utf-8") as f:
            d = json.load(f)
        d["_vigencia"] = dt.date.fromisoformat(d["vigencia"])
        d["_archivo"] = archivo.name
        pliegos.append(d)
    return sorted(pliegos, key=lambda d: d["_vigencia"])


def pliego_vigente(fecha: dt.date, carpeta: Path | str = CARPETA_PLIEGOS) -> dict:
    """El pliego más nuevo cuya vigencia empezó en o antes de la fecha."""
    candidatos = [p for p in cargar_pliegos(carpeta) if p["_vigencia"] <= fecha]
    if not candidatos:
        raise SinPliegoVigente(f"No hay pliego UTE cargado vigente al {fecha.isoformat()}")
    return candidatos[-1]
