"""Semáforo: relevar (verde), relevar con foco o pedir más datos (amarillo), no relevar (rojo).

Solo criterios técnicos; los financieros (payback, escenario bajo, plazo mínimo) entran en H5.
Un umbral null en config/decision.yaml no decide: se muestra [A CONFIRMAR].
Sin 12 facturas el semáforo no pasa de amarillo: la potencia no está estimada, hay que pedirlas.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.medidas.paquete import ResultadoPaquete
from core.decision.certeza import RangoMedida
from core.decision.faltantes import DatoFaltante

COLORES = ("verde", "amarillo", "rojo")


def _num(x: float, dec: int = 0) -> str:
    """Número con punto de miles y coma decimal."""
    return f"{x:,.{dec}f}".replace(",", "_").replace(".", ",").replace("_", ".")
ACCIONES = {"verde": "Relevar", "amarillo": "Relevar con foco o pedir más datos", "rojo": "No relevar"}


@dataclass
class Criterio:
    nombre: str
    color: Optional[str]          # None: no decide (sin dato, sin umbral o pendiente)
    valor: Optional[float]
    detalle: str
    fuente: str = ""


@dataclass
class Semaforo:
    color: str
    accion: str
    criterios: List[Criterio] = field(default_factory=list)
    avisos: List[str] = field(default_factory=list)


def fraccion_con_rango(p: ResultadoPaquete, rangos: Dict[str, RangoMedida], cotizable: bool) -> Optional[float]:
    """Fracción del ahorro esperado que viene de medidas con rango (y ficha completa si cotizable)."""
    if p.ahorro.falta or p.ahorro.valor <= 0:
        return None
    ok = 0.0
    for l in p.lineas:
        rg = rangos.get(l.resultado.ficha.id)
        if l.cuenta and rg is not None and rg.definido and (not cotizable or not l.resultado.ficha.campos_faltantes()):
            ok += rg.esperado.valor
    return ok / p.ahorro.valor


def semaforo(nivel: Optional[str], p: ResultadoPaquete, rangos: Dict[str, RangoMedida],
             faltantes: List[DatoFaltante], cfg: dict) -> Semaforo:
    s = cfg["semaforo"]
    crit: List[Criterio] = []

    if nivel is None:
        crit.append(Criterio("Nivel de información", "amarillo", None,
                             "No llega a N1: faltan las 12 facturas UTE. Potencia y reactiva no se estiman (R6)",
                             "requerimientos: pedir las 12 facturas antes de mandar ingenieros"))
    else:
        crit.append(Criterio("Nivel de información", None, None, f"{nivel} ({cfg['niveles'][nivel]['clase']})"))

    c = s["capex_sobre_ahorro"]
    if c["verde_hasta"] is None or c["rojo_desde"] is None:
        crit.append(Criterio("CAPEX / ahorro", None, None, "[A CONFIRMAR] umbral sin definir", c["fuente"]))
    elif p.capex.falta or p.ahorro.falta:
        crit.append(Criterio("CAPEX / ahorro", None, None, "[A CONFIRMAR] falta CAPEX o ahorro", c["fuente"]))
    elif p.ahorro.valor <= 0:
        crit.append(Criterio("CAPEX / ahorro", "rojo", None, "el paquete no tiene ahorro", c["fuente"]))
    else:
        v = p.capex.valor / p.ahorro.valor
        color = "verde" if v < c["verde_hasta"] else ("rojo" if v > c["rojo_desde"] else "amarillo")
        extra = " (amarillo exige %CSI de 70% o más y plazo de 10 años o más)" if color == "amarillo" else ""
        crit.append(Criterio("CAPEX / ahorro", color, v,
                             f"{_num(v, 2)}; verde < {_num(c['verde_hasta'], 1)}, rojo > {_num(c['rojo_desde'], 1)}{extra}", c["fuente"]))

    c = s["ahorro_neto_minimo_usd"]
    if c["valor"] is None or p.ahorro.falta or p.opex.falta:
        crit.append(Criterio("Ahorro neto mínimo", None, None, "[A CONFIRMAR] falta umbral, ahorro u OPEX", c["fuente"]))
    else:
        neto = p.ahorro.valor - p.opex.valor
        crit.append(Criterio("Ahorro neto mínimo", "verde" if neto >= c["valor"] else "rojo", neto,
                             f"ahorro - OPEX = {_num(neto)} USD/año; mínimo {_num(c['valor'])}", c["fuente"]))

    c = s["ahorro_creible"]
    f = fraccion_con_rango(p, rangos, cotizable=True)
    if c["minimo"] is None or f is None:
        crit.append(Criterio("Ahorro creíble", None, f, "[A CONFIRMAR] falta umbral o ahorro", c["fuente"]))
    else:
        crit.append(Criterio("Ahorro creíble", "verde" if f >= c["minimo"] else "amarillo", f,
                             f"{f:.0%} del ahorro en medidas cotizables con rango; mínimo {c['minimo']:.0%}",
                             c["fuente"]))

    c = s["certeza_minima"]
    f = fraccion_con_rango(p, rangos, cotizable=False)
    if c["valor"] is None:
        crit.append(Criterio("Certeza mínima", None, f, "[A CONFIRMAR] umbral sin definir por Dirección", c["fuente"]))
    else:
        crit.append(Criterio("Certeza mínima", "verde" if f is not None and f >= c["valor"] else "amarillo", f,
                             "fracción del ahorro con rango", c["fuente"]))

    crit.append(Criterio("Financieros (payback, escenario bajo, plazo mínimo)", None, None,
                         "pendiente: H5 (motor ESCO)"))

    colores = [x.color for x in crit if x.color]
    color = max(colores, key=COLORES.index) if colores else "amarillo"
    avisos = []
    if nivel is None and color == "rojo":
        color = "amarillo"
        avisos.append("Rojo bajado a amarillo: sin 12 facturas la potencia no está estimada")
    if not colores:
        avisos.append("Ningún criterio pudo decidir: amarillo por defecto")
    avisos += [a for a in p.avisos if a.startswith("Concentración")]
    avisos.append("Umbrales propuestos, a validar por Dirección (config/decision.yaml)")
    accion = ACCIONES[color]
    if color == "amarillo" and faltantes:
        accion += f": primero, {faltantes[0].nombre[0].lower()}{faltantes[0].nombre[1:]}"
    return Semaforo(color, accion, crit, avisos)
