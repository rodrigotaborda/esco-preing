"""Medidas tarifarias: potencia contratada, reactiva y ofertas de oportunidad (R6: 12 facturas)."""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.origen import Dato
from core.tarifa import potencia as pot
from core.tarifa.ahorro import analizar_potencia, analizar_reactiva, costo_anual_potencia, r6
from core.tarifa.factura_ute import FacturaUTE, normalizar_cuenta
from core.tarifa.pliego import tarifa
from core.medidas.base import Contexto, Interacciones, Medida, Resultado, dato_config
from core.medidas.capex import capex_medida
from core.medidas.ficha import Ficha, Riesgo

CERO_CAPEX = Dato(0.0, "USD", "calculado", "alta", "sin inversión")


@dataclass
class FacturasCuenta:
    facturas: List[FacturaUTE]
    tarifa: Optional[str]
    cuenta: Optional[str] = None       # cuenta de las facturas usadas
    nota: Optional[str] = None         # p. ej. la cuenta se escribió sin los ceros iniciales
    motivo: Optional[str] = None       # por qué no hay facturas de esa cuenta (ahorro 0)


def _facturas_y_tarifa(ctx: Contexto, cuenta) -> FacturasCuenta:
    """Facturas de la cuenta (todas si no se indica) y tarifa: la de las facturas de esa cuenta o la del sitio.
    Un sitio con varias cuentas analiza potencia y reactiva cuenta por cuenta (R6 no mezcla cuentas).
    La cuenta se compara como texto sin espacios; si se escribió sin los ceros iniciales y coincide con una
    sola cuenta de las facturas, se usa esa y se avisa."""
    c = normalizar_cuenta(cuenta)
    if c is None:
        return FacturasCuenta(list(ctx.facturas), ctx.tarifa_ute)
    hay = sorted({f.cuenta for f in ctx.facturas})
    nota = None
    if c not in hay:
        parecidas = [h for h in hay if h.lstrip("0") == c.lstrip("0")]
        if len(parecidas) == 1:
            c, nota = parecidas[0], f"cuenta escrita sin los ceros iniciales: se usó {parecidas[0]}"
        elif parecidas:
            return FacturasCuenta([], ctx.tarifa_ute, c, motivo=(
                f"R6: la cuenta {c} coincide con más de una cuenta de las facturas si se le agregan ceros "
                f"({', '.join(parecidas)}): escribir la cuenta completa; ahorro = 0"))
        else:
            return FacturasCuenta([], ctx.tarifa_ute, c, motivo=(
                f"R6: no hay facturas de la cuenta {c} (en las facturas hay: {', '.join(hay) or 'ninguna'}); "
                "ahorro = 0"))
    fs = [f for f in ctx.facturas if f.cuenta == c]
    tarifas = {f.tarifa for f in fs}
    return FacturasCuenta(fs, tarifas.pop() if len(tarifas) == 1 else ctx.tarifa_ute, c, nota)


def _sin_cuenta(ficha: Ficha, notas: List[str], falta: List[str], efecto: str, cuenta: Optional[str]) -> Resultado:
    """Sitio con varias cuentas y una medida que interactúa sin cuenta: no se sabe en qué cuenta aplicarla.
    El ahorro queda [A CONFIRMAR] (regla 14): no se descuenta en todas las cuentas ni en ninguna."""
    motivo = (f"falta saber a qué cuenta UTE se conecta {', '.join(falta)} ({efecto}): sin ese dato no se sabe "
              f"si cambia el ahorro de la cuenta {cuenta}")
    nada = Dato.a_confirmar("$/año", motivo)
    return Resultado(ficha, nada, ahorro_min=None, ahorro_max=None, notas=notas + [motivo], cuenta_ute=cuenta,
                     falta_cuenta_de=list(falta))


def _r6(fc: FacturasCuenta):
    return (False, fc.motivo, []) if fc.motivo else r6(fc.facturas)


def _sumar_kw(f: FacturaUTE, kw: Dict[str, float], tramos_potencia) -> FacturaUTE:
    """Factura con la potencia medida aumentada por las medidas que suman kW (bomba de calor, bombeo)."""
    pmax = dict(f.pmax)
    for tp in tramos_potencia:
        extra = max(kw.get(t, 0.0) for t in tp.split("_"))
        if tp in pmax:
            pmax[tp] = pmax[tp] + extra
    return dataclasses.replace(f, pmax=pmax)


@dataclass
class PotenciaContratada(Medida):
    id: str = "potencia"
    cuenta: Optional[str] = None          # cuenta UTE; None = todas las facturas del sitio
    reserva_kw: Dict[str, float] = field(default_factory=dict)   # reserva estratégica por tramo
    capex: Optional[Dato] = None
    clave = "potencia"
    fase = 2
    estimacion = "tarifaria"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        fc = _facturas_y_tarifa(ctx, self.cuenta)
        notas: List[str] = [fc.nota] if fc.nota else []
        ok, motivo, ultimas = _r6(fc)
        t = tarifa(ctx.pliego, fc.tarifa) if fc.tarifa else None
        capex = capex_medida(self.capex, None) if self.capex else CERO_CAPEX
        ficha = Ficha(
            id=self.id, categoria="directa", driver="potencia contratada por tramo contra máximos medidos",
            driver_fuente="12 facturas UTE y pliego vigente", verificable_por_cliente=True,
            linea_base="potencia contratada vigente por tramo", linea_base_cerrada=ok,
            formula="suma por tramo de (costo con PC actual - costo con PC propuesta), con max(medida, PC) y excedente",
            constantes={}, tope=None, variables_ajuste=["equipos nuevos de gran consumo", "cambios de pliego"],
            capex=capex, opex=Dato(0.0, "USD/año", "calculado", "alta", "sin operación"), cobro_sin_piso=True,
            riesgo_dominante=Riesgo("instalación de equipos nuevos de gran consumo", "cliente",
                                    "cláusula en contrato"), tipo="A",
            vida_util=dato_config(ctx.config["vida_util"].get("potencia"), "años"))
        if not ok or t is None:
            cero = Dato(0.0, "$/año", "calculado", "alta", motivo if not ok else "falta tarifa UTE")
            ficha.tope = cero
            return Resultado(ficha, cero, ahorro_min=cero, ahorro_max=cero, notas=notas + [cero.fuente],
                             cuenta_ute=fc.cuenta)
        kw_extra, falta = inter.para_cuenta(fc.cuenta, {f.cuenta for f in ctx.facturas}, "kw")
        if falta:
            return _sin_cuenta(ficha, notas, falta, "suman kW a la potencia", fc.cuenta)
        tramos = t["tramos_potencia"]
        facturas = [_sumar_kw(f, kw_extra, tramos) for f in ultimas]
        if any(kw_extra.values()):
            notas.append(f"Se suman {kw_extra} kW de otras medidas a la potencia medida antes de optimizar")
        a = analizar_potencia(facturas, ctx.fecha)
        reserva = {tr: self.reserva_kw.get(tr, 0.0) for tr in tramos}
        prop = pot.ordenar({tr: max(a.pc_mediana[tr], reserva[tr]) for tr in tramos}, tramos)
        cons = pot.ordenar({tr: max(a.pc_conservadora[tr], reserva[tr]) for tr in tramos}, tramos)
        exc = ctx.pliego["excedente"]
        actual = costo_anual_potencia(a.maximos, a.pc_actual, t, exc)
        conf = a.ahorro_mediana.confianza
        fuente = f"mediana de 12 máximos, {a.pliego}; PC propuesta {prop}"
        esperado = Dato(round(actual - costo_anual_potencia(a.maximos, prop, t, exc), 2), "$/año", "calculado", conf, fuente)
        minimo = Dato(round(actual - costo_anual_potencia(a.maximos, cons, t, exc), 2), "$/año", "calculado", conf,
                      f"máximo + 2%; PC {cons}")
        ficha.tope = Dato(actual, "$/año", "calculado", conf, "costo de potencia actual")
        ficha.constantes = {"pc_propuesta_" + tr: Dato(prop[tr], "kW", "calculado", conf, "mediana / reserva")
                            for tr in tramos}
        if any(reserva.values()):
            notas.append(f"Reserva estratégica {self.reserva_kw} kW (pedido del cliente)")
        notas += [f"Aviso: {x}" for x in a.avisos]
        return Resultado(ficha, esperado, ahorro_min=minimo, ahorro_max=esperado, notas=notas, cuenta_ute=fc.cuenta)


@dataclass
class Reactiva(Medida):
    id: str = "reactiva"
    cuenta: Optional[str] = None
    capex: Optional[Dato] = None
    opex: Dato = field(default_factory=lambda: Dato.a_confirmar("USD/año", "mantenimiento del banco"))
    clave = "reactiva"
    fase = 3
    estimacion = "tarifaria"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        fc = _facturas_y_tarifa(ctx, self.cuenta)
        facturas_c = fc.facturas
        ok, motivo, ultimas = _r6(fc)
        notas = [fc.nota] if fc.nota else []
        facturas = list(ultimas)
        gen, falta = inter.para_cuenta(fc.cuenta, {f.cuenta for f in ctx.facturas}, "gen")
        gen = {t: v for t, v in gen.items() if v}
        if ok and gen:
            # La FV baja la energía activa y empeora Er/Ea: los capacitores se dimensionan después.
            facturas = [dataclasses.replace(f, kwh={t: max(0.0, k - gen.get(t, 0.0) / 12) for t, k in f.kwh.items()})
                        for f in ultimas]
            notas.append(f"Reactiva recalculada con la generación FV descontada ({gen} kWh/año, repartida por mes)")
        rx = analizar_reactiva(facturas if ok else facturas_c, ctx.fecha)
        capex = capex_medida(self.capex, None)
        ficha = Ficha(
            id=self.id, categoria="directa", driver="cociente de energía reactiva sobre activa",
            driver_fuente="12 facturas UTE y fórmula del pliego vigente", verificable_por_cliente=True,
            linea_base="recargo de reactiva del último año móvil", linea_base_cerrada=ok,
            formula="suma de los recargos positivos de reactiva (K1 y K2 del pliego) que la compensación elimina",
            constantes={}, tope=None, variables_ajuste=["equipos nuevos de gran consumo reactivo", "cambios de pliego"],
            capex=capex, opex=self.opex,
            cobro_sin_piso=True, riesgo_dominante=Riesgo("equipos nuevos de gran consumo reactivo", "compartido",
                                                         "dimensionar con margen"), tipo="B",
            vida_util=dato_config(ctx.config["vida_util"].get("reactiva"), "años"))
        if ok and falta:
            return _sin_cuenta(ficha, notas, falta, "su generación cambia la relación reactiva/activa", fc.cuenta)
        ahorro = rx.ahorro if ok else Dato(0.0, "$/año", "calculado", "alta", motivo)
        ficha.tope = Dato(ahorro.valor, "$/año", "calculado", ahorro.confianza, "recargo actual de reactiva")
        if ok and ahorro.valor == 0:
            notas.append("Sin recargo de reactiva para eliminar: la compensación no ahorra (la bonificación extra "
                         "no se cuenta, criterio conservador de H1); no se recomienda invertir")
        if not ok:
            notas.append(motivo)
        return Resultado(ficha, ahorro, ahorro_min=ahorro, ahorro_max=ahorro, notas=notas, cuenta_ute=fc.cuenta)


@dataclass
class OfertasOportunidad(Medida):
    """Se lee de la factura. Eventual: no entra al ahorro recurrente."""
    id: str = "ofertas"
    ahorro_eventual: Dato = field(default_factory=lambda: Dato.a_confirmar("$/año"))
    clave = "ofertas"
    estimacion = "tarifaria"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        ficha = Ficha(self.id, "con incertidumbre", "ofertas puntuales de UTE", "facturas", True,
                      "no hay: es eventual", True, "se lee de la factura", {}, self.ahorro_eventual, ["oferta de UTE"],
                      CERO_CAPEX, Dato(0.0, "USD/año", "calculado", "alta"), True,
                      Riesgo("UTE no repite la oferta", "cliente"), tipo="A")
        return Resultado(ficha, self.ahorro_eventual, recurrente=False,
                         notas=["Eventual: no entra al ahorro recurrente"])
