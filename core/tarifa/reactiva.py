"""Energía reactiva con la fórmula del pliego vigente (sección "Tarifa Reactiva").

  r  = Er / Ea   (Er = QI, o QI + QIV según la tarifa y la fecha)
  K1 = A/100 x (r - umbral) + (100 - A)/100 x (r - 0,7) si r > 0,7   -> sobre el importe de energía Punta
  K2 = 0,62 x (r - umbral) + 0,38 x (r - 0,7) si r > 0,7              -> sobre precio x potencia MEDIDA, por tramo
K negativo es bonificación. UTE redondea K a 2 decimales en % y cada importe al centésimo
(verificado con facturas MC1 y GC3 reales).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional


def centesimos(x: float) -> float:
    """Redondeo comercial al centésimo (mitad hacia arriba), como imprime UTE."""
    return float(Decimal(repr(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class CoeficientesReactiva:
    ratio: float
    k1_pct: Optional[float]   # None si la tarifa no tiene K1
    k2_pct: float


def ratio_reactiva(regla: dict, kwh_total: float, kvarh_q1: Optional[float], kvarh_q4: Optional[float]) -> float:
    if kvarh_q1 is None:
        raise ValueError("Falta la energía reactiva QI de la factura")
    er = kvarh_q1
    if regla["ratio"] == "QI+QIV":
        if kvarh_q4 is None:
            raise ValueError("El pliego usa QI + QIV y la factura no trae QIV")
        er += kvarh_q4
    if kwh_total <= 0:
        raise ValueError("Energía activa nula: no se puede calcular el cociente de reactiva")
    return er / kwh_total


def coeficientes(regla: dict, ratio: float) -> CoeficientesReactiva:
    exceso = max(0.0, ratio - regla["umbral_adicional"])
    k2 = regla["coef_k2"] * (ratio - regla["umbral"]) + regla["coef_k2_adicional"] * exceso
    k1 = None
    if regla["k1"]:
        a = regla["A"] / 100
        k1 = a * (ratio - regla["umbral"]) + (1 - a) * exceso
        k1 = centesimos(100 * k1)
    return CoeficientesReactiva(ratio=ratio, k1_pct=k1, k2_pct=centesimos(100 * k2))


def importe(k_pct: float, base: float) -> float:
    return centesimos(k_pct / 100 * base)
