"""Potencia contratada por tramo a partir de los máximos mensuales medidos.

  Óptimo económico = mediana de los máximos mensuales (redondeada hacia arriba al kW entero).
  Opción conservadora = máximo de los máximos + 2% (redondeada hacia arriba).
  No hay banda libre de 30%: todo kW medido sobre la PC paga excedente.
Se respeta el orden del pliego entre tramos (MC1: Punta-Llano <= Valle; resto: Punta <= Llano <= Valle).

La búsqueda del costo mínimo es solo un control: con potencia facturable = max(medida, PC) y recargo
del 100% el mínimo cae en la mediana; con el piso de 50% de MC1 puede caer más abajo
([A CONFIRMAR] qué criterio usar en MC1 si difieren).
"""
from __future__ import annotations

import math
import statistics
from typing import Dict, Iterable, List, Sequence

MARGEN_CONSERVADOR = 0.02  # criterio del ingeniero (H1): máximo + 2%


def mediana_maximos(maximos: Sequence[float]) -> int:
    return math.ceil(statistics.median(maximos))


def conservadora(maximos: Sequence[float], margen: float = MARGEN_CONSERVADOR) -> int:
    return math.ceil(round(max(maximos) * (1 + margen), 6))


def costo_mes(medida: float, pc: float, precio: float, minimo_pc: float, excedente: dict) -> float:
    """Cargo de potencia de un mes y un tramo, con excedente (sin redondear)."""
    costo = max(medida, minimo_pc * pc) * precio
    if medida > pc:
        exceso = medida - pc
        limite = excedente["limite"] * pc
        costo += (min(exceso, limite) * excedente["recargo_hasta_limite"]
                  + max(0.0, exceso - limite) * excedente["recargo_sobre_limite"]) * precio
    return costo


def costo_tramo(maximos: Iterable[float], pc: float, precio: float, minimo_pc: float, excedente: dict) -> float:
    return sum(costo_mes(m, pc, precio, minimo_pc, excedente) for m in maximos)


def pc_costo_minimo(maximos: Sequence[float], precio: float, minimo_pc: float, excedente: dict) -> int:
    """Control: PC entera de menor costo (si hay empate, la más baja)."""
    tope = math.ceil(max(maximos) / max(minimo_pc, 1e-9)) + 1
    return min(range(1, tope + 1), key=lambda pc: (round(costo_tramo(maximos, pc, precio, minimo_pc, excedente), 6), pc))


def ordenar(pc: Dict[str, float], tramos_potencia: Sequence[str]) -> Dict[str, float]:
    """Sube los tramos siguientes para cumplir el orden del pliego (tramos_potencia va de menor a mayor)."""
    out = dict(pc)
    for anterior, siguiente in zip(tramos_potencia, tramos_potencia[1:]):
        out[siguiente] = max(out[siguiente], out[anterior])
    return out


def maximos_por_tramo(pmax_mensuales: List[Dict[str, float]], tramos_potencia: Sequence[str]) -> Dict[str, List[float]]:
    return {tr: [m[tr] for m in pmax_mensuales] for tr in tramos_potencia}
