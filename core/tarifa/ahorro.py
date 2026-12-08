"""Ahorro de potencia contratada y de reactiva (regla R6).

R6: solo con 12 facturas consecutivas de la misma cuenta y el pliego vigente. Si no, ahorro = 0
y se dice por qué. El ahorro se valoriza con el pliego vigente a la fecha de cálculo, sin IVA.

  Potencia: costo anual con la PC actual - costo anual con la PC propuesta (mediana o conservadora),
            sobre los 12 máximos medidos.
  Reactiva: suma de los recargos positivos del año, recalculados con la fórmula vigente.
            Criterio conservador: la compensación elimina el recargo; la bonificación que podría
            ganarse no se cuenta.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from core.origen import Dato
from core.tarifa import potencia, reactiva
from core.tarifa.factura_ute import FacturaUTE
from core.tarifa.pliego import CARPETA_PLIEGOS, pliego_vigente, regla_reactiva, tarifa
from core.tarifa.reactiva import centesimos
from core.tarifa.reconstruccion import fuera_de_rango

FACTURAS_R6 = 12
UNIDAD = "UYU/año sin IVA"


def _meses_consecutivos(a: dt.date, b: dt.date) -> bool:
    return (b.year * 12 + b.month) - (a.year * 12 + a.month) == 1


def r6(facturas: Sequence[FacturaUTE]) -> Tuple[bool, str, List[FacturaUTE]]:
    """(habilitado, motivo, últimas 12 facturas). Exige una sola cuenta y meses consecutivos."""
    if not facturas:
        return False, "R6: sin facturas, ahorro de potencia y reactiva = 0", []
    cuentas = {f.cuenta for f in facturas}
    if len(cuentas) > 1:
        return False, f"R6: facturas de {len(cuentas)} cuentas mezcladas; analizar cada cuenta por separado", []
    orden = sorted(facturas, key=lambda f: f.periodo_fin)
    ultimas = orden[-FACTURAS_R6:]
    if len(ultimas) < FACTURAS_R6:
        faltan = FACTURAS_R6 - len(ultimas)
        return False, f"R6: hay {len(ultimas)} facturas, faltan {faltan} para 12; ahorro de potencia y reactiva = 0", []
    for a, b in zip(ultimas, ultimas[1:]):
        if not _meses_consecutivos(a.periodo_fin, b.periodo_fin):
            return False, f"R6: falta la factura entre {a.periodo_fin} y {b.periodo_fin}; ahorro = 0", []
    return True, "R6: 12 facturas consecutivas", ultimas


def _confianza(facturas: Sequence[FacturaUTE]) -> str:
    return "alta" if all(f.origen == "pdf" for f in facturas) else "media"


def _cero(motivo: str) -> Dato:
    return Dato(0.0, UNIDAD, "calculado", "alta", motivo)


@dataclass
class AnalisisPotencia:
    cuenta: str
    tarifa: str
    pliego: str
    habilitado: bool
    motivo: str
    pc_actual: Dict[str, float]
    maximos: Dict[str, List[float]]
    pc_mediana: Dict[str, float]
    pc_conservadora: Dict[str, float]
    pc_costo_minimo: Dict[str, float]
    costo_actual: Optional[float]
    costo_mediana: Optional[float]
    costo_conservadora: Optional[float]
    ahorro_mediana: Dato
    ahorro_conservadora: Dato
    avisos: List[str] = field(default_factory=list)


def costo_anual_potencia(maximos: Dict[str, List[float]], pc: Dict[str, float], t: dict, excedente: dict) -> float:
    return centesimos(sum(potencia.costo_tramo(maximos[tr], pc[tr], t["p"][tr], t["minimo_facturable_pc"], excedente)
                          for tr in t["tramos_potencia"]))


def analizar_potencia(facturas: Sequence[FacturaUTE], fecha: Optional[dt.date] = None,
                      carpeta: Path | str = CARPETA_PLIEGOS) -> AnalisisPotencia:
    fecha = fecha or dt.date.today()
    ok, motivo, ultimas = r6(facturas)
    base = ultimas or sorted(facturas, key=lambda f: f.periodo_fin)
    ref = base[-1]
    p = pliego_vigente(fecha, carpeta)
    t = tarifa(p, ref.tarifa)
    tramos = t["tramos_potencia"]
    maximos = potencia.maximos_por_tramo([f.pmax for f in base], tramos)
    pc_med = potencia.ordenar({tr: potencia.mediana_maximos(maximos[tr]) for tr in tramos}, tramos)
    pc_con = potencia.ordenar({tr: potencia.conservadora(maximos[tr]) for tr in tramos}, tramos)
    pc_min = potencia.ordenar({tr: potencia.pc_costo_minimo(maximos[tr], t["p"][tr], t["minimo_facturable_pc"],
                                                              p["excedente"]) for tr in tramos}, tramos)
    avisos = fuera_de_rango(pc_med, t, ref.tarifa)
    costo_med = costo_anual_potencia(maximos, pc_med, t, p["excedente"])
    costo_min = costo_anual_potencia(maximos, pc_min, t, p["excedente"])
    if costo_min < costo_med - 0.5:
        dif = f"{costo_med - costo_min:,.0f}".replace(",", ".")
        avisos.append(f"Con estos máximos la PC de menor costo es {pc_min}, no la mediana {pc_med} "
                      f"(diferencia {dif} $ en el período) [A CONFIRMAR criterio]")
    a = AnalisisPotencia(ref.cuenta, ref.tarifa, p["_archivo"], ok, motivo, dict(ref.pc), maximos, pc_med, pc_con,
                         pc_min, None, None, None, _cero(motivo), _cero(motivo), avisos)
    if not ok:
        return a
    a.costo_actual = costo_anual_potencia(maximos, ref.pc, t, p["excedente"])
    a.costo_mediana = costo_med
    a.costo_conservadora = costo_anual_potencia(maximos, pc_con, t, p["excedente"])
    fuente = f"12 facturas, {p['_archivo']} al {fecha.isoformat()}"
    conf = _confianza(ultimas)
    a.ahorro_mediana = Dato(round(a.costo_actual - a.costo_mediana, 2), UNIDAD, "calculado", conf, fuente)
    a.ahorro_conservadora = Dato(round(a.costo_actual - a.costo_conservadora, 2), UNIDAD, "calculado", conf, fuente)
    return a


@dataclass
class AnalisisReactiva:
    cuenta: str
    habilitado: bool
    motivo: str
    regimen: str
    recargo_por_mes: Dict[str, float]
    ahorro: Dato


def recargo_reactiva(f: FacturaUTE, p: dict) -> float:
    """Recargo (+) o bonificación (-) de reactiva de la factura con la fórmula y precios del pliego dado."""
    t = tarifa(p, f.tarifa)
    regla = regla_reactiva(p, f.tarifa)
    k = reactiva.coeficientes(regla, reactiva.ratio_reactiva(regla, f.kwh_total, f.kvarh_q1, f.kvarh_q4))
    total = 0.0
    if k.k1_pct is not None:
        total += reactiva.importe(k.k1_pct, centesimos(f.kwh.get("punta", 0.0) * t["e"]["punta"]))
    for tr in t["tramos_potencia"]:
        total += reactiva.importe(k.k2_pct, centesimos(f.pmax[tr] * t["p"][tr]))
    return round(total, 2)


def analizar_reactiva(facturas: Sequence[FacturaUTE], fecha: Optional[dt.date] = None,
                      carpeta: Path | str = CARPETA_PLIEGOS) -> AnalisisReactiva:
    fecha = fecha or dt.date.today()
    ok, motivo, ultimas = r6(facturas)
    p = pliego_vigente(fecha, carpeta)
    cuenta = facturas[0].cuenta if facturas else ""
    if not ok:
        return AnalisisReactiva(cuenta, False, motivo, "", {}, _cero(motivo))
    por_mes = {f.periodo_fin.isoformat(): recargo_reactiva(f, p) for f in ultimas}
    ahorro = round(sum(max(0.0, v) for v in por_mes.values()), 2)
    return AnalisisReactiva(cuenta, True, motivo, regla_reactiva(p, ultimas[-1].tarifa)["regimen"], por_mes,
                            Dato(ahorro, UNIDAD, "calculado", _confianza(ultimas),
                                 f"12 facturas, {p['_archivo']} al {fecha.isoformat()}, recargo positivo eliminado"))
