"""Sensibilidad que la app corre siempre (ref/docs/requerimientos.md). Cada escenario es otra corrida
del motor con las entradas cambiadas; acá no se calcula ningún resultado.

- CAPEX y OPEX de las medidas R7 se fijan en el valor del caso base (si el ahorro baja, el CAPEX
  ya invertido no baja).
- Retraso de obra: el motor es anual; cada medida se parte en dos: el primer año cobra
  (12 - meses) / 12 del ahorro y del OPEX, y desde el segundo el 100%. CAPEX y plazo no cambian.
- Tipo de cambio: el ahorro y el gasto base están en pesos, el CAPEX y el OPEX en USD. Con TC x (1 + v)
  el ahorro y el gasto en USD se dividen por (1 + v) (igual que si se recalculara el paquete).
- "¿El cliente queda peor?": sí si algún año el hospital gasta más que hoy o recibe menos que nada.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import List, Optional

from core.financiero._motor.esco_motor import Caso, Medida, buscar_pct_minimo
from core.financiero.corrida import ResultadoFinanciero, correr_caso
from core.financiero.entrada import cargar_financiero

EPS = 1e-6


@dataclass
class Escenario:
    grupo: str
    nombre: str
    tir: Optional[float] = None
    van: Optional[float] = None
    payback: Optional[float] = None
    cliente_peor: Optional[bool] = None
    fallas: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.fallas


def cliente_peor(res: dict) -> bool:
    return any(f["gasto_total_hospital"] > res["gasto_base_cliente"] + EPS or f["al_hospital"] < -EPS
               for f in res["filas"])


def fijar_capex_opex(caso: Caso, res: dict) -> Caso:
    """Medidas con el CAPEX y OPEX que resolvió el motor en el caso base (incluye los de R7)."""
    meds = [dataclasses.replace(m, capex=r["capex"], opex=r["opex"]) for m, r in zip(caso.medidas, res["medidas"])]
    return dataclasses.replace(caso, medidas=meds)


def correr_escenario(caso: Caso, grupo: str, nombre: str, tc_esperado: float) -> Escenario:
    res, ctrl = correr_caso(caso, tc_esperado)
    e = Escenario(grupo, nombre, fallas=[k for k, v in ctrl.items() if not v])
    if res is not None:
        e.cliente_peor = cliente_peor(res)
        if e.ok:
            e.tir, e.van, e.payback = res["tir_csi"], res["van_csi"], res["payback_csi"]
    return e


def escalar_ahorro(caso: Caso, k: float) -> Caso:
    return dataclasses.replace(caso, medidas=[dataclasses.replace(m, ahorro_sin_iva=m.ahorro_sin_iva * k)
                                              for m in caso.medidas])


def retrasar(caso: Caso, meses: int) -> Caso:
    if not 0 < meses < 12:
        raise ValueError("retraso_obra_meses debe estar entre 1 y 11 (el motor es anual)")
    f = (12 - meses) / 12
    meds: List[Medida] = []
    for m in caso.medidas:
        meds.append(dataclasses.replace(m, nombre=f"{m.nombre} (primer año)", ahorro_sin_iva=m.ahorro_sin_iva * f,
                                        opex=m.opex * f))
        meds.append(dataclasses.replace(m, nombre=f"{m.nombre} (resto)", ahorro_sin_iva=m.ahorro_sin_iva * (1 - f),
                                        capex=0.0, opex=m.opex * (1 - f), anio_inicio=m.anio_inicio + 1))
    return dataclasses.replace(caso, medidas=meds)


def sensibilidad(fin: ResultadoFinanciero, cfg: Optional[dict] = None) -> List[Escenario]:
    if not fin.ok:
        return []
    cfg = (cfg or cargar_financiero())["sensibilidad"]
    p = fin.entrada.parametros
    tc = p.tipo_cambio
    base = fijar_capex_opex(fin.caso, fin.resultado)
    out: List[Escenario] = []
    for k in cfg["ahorro_realizado"]:
        out.append(correr_escenario(escalar_ahorro(base, k), "Ahorro realizado", f"{k:.0%}", tc))
    for x in cfg["capex_aumento"]:
        c = dataclasses.replace(base, medidas=[dataclasses.replace(m, capex=m.capex * (1 + x)) for m in base.medidas],
                                capex_otros=base.capex_otros * (1 + x))
        out.append(correr_escenario(c, "CAPEX", f"+{x:.0%}", tc))
    for x in cfg["opex_aumento"]:
        c = dataclasses.replace(base, medidas=[dataclasses.replace(m, opex=m.opex * (1 + x)) for m in base.medidas],
                                opex_fijo=base.opex_fijo * (1 + x))
        out.append(correr_escenario(c, "OPEX", f"+{x:.0%}", tc))
    meses = cfg["retraso_obra_meses"]
    out.append(correr_escenario(retrasar(base, meses), "Retraso de obra", f"{meses} meses", tc))
    for n in p.plazo_sensibilidad:
        c = dataclasses.replace(base, params=dataclasses.replace(base.params, plazo=n))
        out.append(correr_escenario(c, "Plazo", f"{n} años", tc))
    for v in cfg["tipo_cambio_variacion"]["valores"] or []:
        nuevo = tc * (1 + v)
        c = escalar_ahorro(base, 1 / (1 + v))
        c = dataclasses.replace(c, gasto_base_sin_iva={k: g / (1 + v) for k, g in c.gasto_base_sin_iva.items()},
                                params=dataclasses.replace(c.params, tc=nuevo))
        out.append(correr_escenario(c, "Tipo de cambio", f"{nuevo:g} ({v:+.0%}) [A CONFIRMAR]", nuevo))
    return out


@dataclass
class EscenarioBajo:
    escenario: Escenario
    fraccion: float
    cierra: Optional[bool]          # None: sin número (fallan controles)
    detalle: str


def escenario_bajo(fin: ResultadoFinanciero, fraccion: float) -> EscenarioBajo:
    """¿Cierra con el ahorro bajo (CAPEX y OPEX fijos)?
    %CSI dato: VAN CSI >= 0 con ese %CSI. %CSI buscado: el buscador encuentra un %CSI dentro del tope
    para la TIR objetivo con el ahorro bajo (con el %CSI mínimo del caso base el VAN es 0 por construcción)."""
    if not fin.ok:
        e = Escenario("Escenario bajo", f"{fraccion:.0%}", fallas=fin.fallas or ["sin financiero"])
        return EscenarioBajo(e, fraccion, None, "sin financiero")
    p = fin.entrada.parametros
    caso = escalar_ahorro(fijar_capex_opex(fin.caso, fin.resultado), fraccion)
    e = correr_escenario(caso, "Escenario bajo", f"{fraccion:.0%}", p.tipo_cambio)
    if not e.ok:
        return EscenarioBajo(e, fraccion, None, f"fallan {', '.join(e.fallas)}")
    if not fin.pct_buscado:
        return EscenarioBajo(e, fraccion, e.van >= 0, "VAN CSI " + f"{e.van:,.0f}".replace(",", ".") + f" USD con %CSI {fin.pct_csi:.1%}")
    b = buscar_pct_minimo(caso)
    cierra = bool(b["existe"] and b["cumple_tope"])
    return EscenarioBajo(e, fraccion, cierra, b["mensaje"])
