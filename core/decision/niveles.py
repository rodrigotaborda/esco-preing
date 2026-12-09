"""Nivel de información del sitio (N1-N4), según los datos que mandó el cliente.

Las 12 facturas (R6) se comprueban con las facturas cargadas; el resto de los datos se declaran
como presentes cuando están cargados. Sin 12 facturas el sitio no llega a N1: potencia y reactiva = 0.
"""
from __future__ import annotations

from typing import Iterable, Optional, Set

from core.tarifa.ahorro import r6
from core.decision.config import NIVELES


def datos_presentes(facturas=(), otros: Iterable[str] = ()) -> Set[str]:
    """Las 12 facturas cuentan como presentes si cada cuenta UTE del sitio tiene sus 12 (R6)."""
    presentes = set(otros) - {"facturas_12"}
    cuentas = {f.cuenta for f in facturas}
    if cuentas and all(r6([f for f in facturas if f.cuenta == c])[0] for c in cuentas):
        presentes.add("facturas_12")
    return presentes


def nivel(presentes: Set[str], cfg: dict) -> Optional[str]:
    """Nivel más alto cuyos datos están todos. None = no llega a N1 (faltan las 12 facturas)."""
    alcanzado = None
    for n in NIVELES:
        if set(cfg["niveles"][n]["requiere"]) <= presentes:
            alcanzado = n
        else:
            break
    return alcanzado


def siguiente(n: Optional[str]) -> Optional[str]:
    if n is None:
        return NIVELES[0]
    i = NIVELES.index(n)
    return NIVELES[i + 1] if i + 1 < len(NIVELES) else None


def nivel_que_pide(dato: str, cfg: dict) -> Optional[str]:
    """Primer nivel que exige ese dato (None si ningún nivel lo exige)."""
    for n in NIVELES:
        if dato in cfg["niveles"][n]["requiere"]:
            return n
    return None
