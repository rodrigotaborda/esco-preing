"""Indicadores de normalización del sitio: kWh/m2, kWh/cama, USD/m2 y peso de cada energético.

Si falta un dato de entrada, el indicador queda [A CONFIRMAR] diciendo qué falta.
La confianza del indicador es la del dato más débil que usa.
El agua no entra en el gasto energético ni en los pesos.
USD con el tipo de cambio único de config/parametros.yaml (R1).
"""
from __future__ import annotations

from typing import Dict, Sequence

from core.origen import CONFIANZAS, Dato
from core.linea_base.consumos import LineaBaseEnergetico


def _peor(*datos: Dato) -> str:
    return max((d.confianza for d in datos), key=CONFIANZAS.index)


def _cociente(num: Dato, den: Dato, unidad: str, que: str) -> Dato:
    for d in (num, den):
        if d.falta:
            return Dato.a_confirmar(unidad, f"{que}: falta {d.unidad} ({d.fuente})")
    if not den.valor:
        return Dato.a_confirmar(unidad, f"{que}: divisor cero")
    return Dato(num.valor / den.valor, unidad, "calculado", _peor(num, den), que)


def _suma(datos: Sequence[Dato], unidad: str, que: str) -> Dato:
    faltan = [d for d in datos if d.falta]
    if faltan or not datos:
        return Dato.a_confirmar(unidad, f"{que}: {'; '.join(sorted({d.fuente for d in faltan})) or 'sin datos'}")
    return Dato(sum(d.valor for d in datos), unidad, "calculado", _peor(*datos), que)


def calcular_indicadores(lineas: Dict[str, LineaBaseEnergetico], datos_sitio: Dict[str, Dato],
                         tipo_cambio: float) -> Dict[str, Dato]:
    m2, camas = datos_sitio["superficie_m2"], datos_sitio["camas"]
    energia = {k: lb for k, lb in lineas.items() if lb.energetico.es_energia}
    elec = energia["electricidad"].kwh if "electricidad" in energia else Dato.a_confirmar("kWh/año", "sin electricidad")
    kwh_total = _suma([lb.kwh for lb in energia.values()], "kWh/año", "energía final total")
    gasto = _suma([lb.importe for lb in energia.values()], "$/año", "gasto energético total")
    gasto_usd = gasto if gasto.falta else Dato(gasto.valor / tipo_cambio, "USD/año", "calculado", gasto.confianza,
                                               f"gasto total / TC {tipo_cambio:g}")
    ind = {
        "kwh_electrico_m2": _cociente(elec, m2, "kWh/m2/año", "electricidad por m2"),
        "kwh_electrico_cama": _cociente(elec, camas, "kWh/cama/año", "electricidad por cama"),
        "kwh_total_m2": _cociente(kwh_total, m2, "kWh/m2/año", "energía final por m2"),
        "gasto_energetico": gasto,
        "usd_m2": _cociente(gasto_usd, m2, "USD/m2/año", "gasto por m2"),
    }
    for k, lb in energia.items():
        ind[f"peso_energia_{k}"] = _cociente(lb.kwh, kwh_total, "fracción", f"peso de {lb.energetico.nombre} en la energía")
    for k, lb in energia.items():
        ind[f"peso_costo_{k}"] = _cociente(lb.importe, gasto, "fracción", f"peso de {lb.energetico.nombre} en el costo")
    return ind
