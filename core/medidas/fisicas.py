"""Medidas físicas (tabla "Fórmulas de ahorro por medida" de ref/docs/requerimientos.md).

Cada una calcula el ahorro en $/año sin IVA con los datos del sitio. CAPEX: cotización, rubrado o R7.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.origen import Dato
from core.linea_base.energeticos import cargar_energeticos
from core.tarifa.factura_ute import normalizar_cuenta
from core.medidas.base import TRAMOS, Contexto, Interacciones, Medida, Resultado, dato_config, peor
from core.medidas.capex import Rubrado, capex_medida, r7
from core.medidas.ficha import Ficha, Riesgo


def _falta(*datos: Dato) -> Optional[str]:
    for d in datos:
        if d is None or d.falta:
            return d.fuente if d is not None else "dato faltante"
    return None


def _opex_por_capex(capex: Dato, pct: Dato) -> Dato:
    if capex.falta or pct.falta:
        return Dato.a_confirmar("USD/año", "falta CAPEX o % de OPEX")
    return Dato(capex.valor * pct.valor, "USD/año", "calculado", peor(capex, pct), f"{pct.valor:.1%} del CAPEX ({pct.fuente})")


@dataclass
class FV(Medida):
    """Generación (kWh) x tarifa de Llano. No baja la potencia de Punta: no genera entre 18 y 22 h."""
    id: str = "fv"
    kwp: Optional[Dato] = None
    generacion_kwh: Dato = field(default_factory=lambda: Dato.a_confirmar("kWh/año", "generación FV"))
    capex: Optional[Dato] = None
    rubrado: Optional[Rubrado] = None
    opex: Optional[Dato] = None
    cuenta: Optional[str] = None      # cuenta UTE a la que se conecta (sitios con varias cuentas)
    clave = "fv"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        precio = ctx.precio_energia("llano")
        capex = capex_medida(self.capex, self.rubrado)
        pct = dato_config(ctx.config["fv"]["opex_sobre_capex"], "fracción")
        opex = self.opex or _opex_por_capex(capex, pct)
        falta = _falta(self.generacion_kwh, precio)
        if falta:
            ahorro = Dato.a_confirmar("$/año", falta)
        else:
            ahorro = Dato(self.generacion_kwh.valor * precio.valor, "$/año", "calculado",
                          peor(self.generacion_kwh, precio), "generación x energía Llano del pliego")
        ficha = Ficha(self.id, "con incertidumbre", "generación del inversor", self.generacion_kwh.fuente or "estimación",
                      True, "consumo de la red en Llano", True, "kWh generados x precio de energía Llano",
                      {"precio_llano": precio}, ahorro, ["radiación del año", "sombras", "fallas"], capex, opex, True,
                      Riesgo("tiempo improductivo por fallas o granizo", "CIEMSI", "seguro y repuestos en plaza"),
                      tipo="C", vida_util=dato_config(ctx.config["vida_util"].get("fv"), "años"))
        gen = {} if self.generacion_kwh.falta else {"llano": self.generacion_kwh.valor}
        return Resultado(ficha, ahorro, kwh_generado=gen, cuenta_ute=normalizar_cuenta(self.cuenta),
                         notas=["Valorizada a energía Llano; no se descuenta potencia de Punta",
                                f"OPEX: {opex.fuente}"])


@dataclass
class BombaCalor(Medida):
    """Ce x COP / (PCI x eta) x precio combustible - Ce x precio electricidad + personal de caldera.

    Equivale a: combustible que se deja de quemar x precio - electricidad nueva x precio, con
    energía útil = litros x PCI x eta y electricidad nueva = energía útil / COP.
    """
    id: str = "bomba_calor"
    energetico: str = "fuel_oil"
    cantidad_anual: Dato = field(default_factory=lambda: Dato.a_confirmar("L/año", "consumo de combustible"))
    precio_combustible: Dato = field(default_factory=lambda: Dato.a_confirmar("$/L", "precio del combustible"))
    ahorro_personal: Dato = field(default_factory=lambda: Dato(0.0, "$/año", "calculado", "alta", "sin foguista"))
    kw_adicional: Optional[Dict[str, float]] = None   # si no se da, kWt / COP en los tramos en que opera
    capex: Optional[Dato] = None
    rubrado: Optional[Rubrado] = None
    opex: Optional[Dato] = None
    cuenta: Optional[str] = None      # cuenta UTE a la que se conecta (sitios con varias cuentas)
    clave = "bomba_calor"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        cfg = ctx.config["bomba_calor"]
        cop = dato_config(cfg["cop"], "")
        eta = dato_config(cfg["eficiencia_caldera"], "")
        kwt_mwh = dato_config(cfg["kwt_por_mwh_util"], "kWt/MWh")
        horas = {t: cfg["horas_operacion"].get(t, 0) for t in TRAMOS}
        e = cargar_energeticos()[self.energetico]
        pci = Dato(e.kwh_por_unidad, f"kWh/{e.unidad}", "externo", "alta", e.fuente) if e.kwh_por_unidad \
            else Dato.a_confirmar(f"kWh/{e.unidad}", e.fuente)
        precio_e = ctx.precio_ponderado(horas)
        capex = capex_medida(self.capex, self.rubrado)
        opex = self.opex or _opex_por_capex(capex, dato_config(cfg["opex_sobre_capex"], "fracción"))
        notas = [f"COP {cop.valor:g}, eficiencia de caldera {eta.valor:g} ({eta.fuente})",
                 f"Electricidad a precio ponderado por horas de uso {horas}, sin IVA"]
        falta = _falta(self.cantidad_anual, self.precio_combustible, cop, eta, pci, precio_e, self.ahorro_personal)
        if falta:
            ahorro = Dato.a_confirmar("$/año", falta)
            kw, kwh_nuevo, util = {}, {}, None
        else:
            util = self.cantidad_anual.valor * pci.valor * eta.valor          # kWh útiles por año
            ce = util / cop.valor                                              # kWh eléctricos nuevos
            valor = self.cantidad_anual.valor * self.precio_combustible.valor - ce * precio_e.valor
            ahorro = Dato(valor, "$/año", "calculado", peor(self.cantidad_anual, self.precio_combustible, eta),
                          "combustible evitado - electricidad nueva")
            total_h = sum(horas.values())
            kwh_nuevo = {t: ce * h / total_h for t, h in horas.items() if h}
            kwt = kwt_mwh.valor * util / 1000
            kw = self.kw_adicional or {t: kwt / cop.valor for t, h in horas.items() if h}
            notas.append(f"Energía útil {util:,.0f} kWh/año -> {kwt:,.0f} kWt; electricidad nueva {ce:,.0f} kWh/año")
            notas.append(f"Suma {kw} kW a la potencia medida: se descuentan del ahorro de potencia")
        ficha = Ficha(self.id, "con incertidumbre", "consumo eléctrico medido de la bomba (Ce)", "medidor de la bomba",
                      True, f"consumo de {e.nombre} (línea base)", not self.cantidad_anual.falta,
                      "Ce x COP / (PCI x eta) x precio combustible - Ce x precio electricidad + personal",
                      {"cop": cop, "eficiencia_caldera": eta, "pci": pci}, None,
                      ["uso de calefacción", "camas", "áreas climatizadas", "precio del combustible"], capex, opex, True,
                      Riesgo("menor uso de la calefacción central", "compartido", "anexo técnico con ajuste por factor"),
                      tipo="C", vida_util=dato_config(ctx.config["vida_util"].get("bomba_calor"), "años"))
        if not falta:
            ficha.tope = Dato(self.cantidad_anual.valor * self.precio_combustible.valor + self.ahorro_personal.valor,
                              "$/año", "calculado", ahorro.confianza, "gasto actual en combustible + personal")
        return Resultado(ficha, ahorro, ahorro_no_gravado=self.ahorro_personal, kw_adicional=kw,
                         kwh_adicional=kwh_nuevo, notas=notas, cuenta_ute=normalizar_cuenta(self.cuenta))


@dataclass
class Variadores(Medida):
    """(energía sin variador - energía con variador) x precio de energía."""
    id: str = "variadores"
    equipo: str = "bombas"            # bombas o ventiladores (define el tope)
    potencia_kw: Dato = field(default_factory=lambda: Dato.a_confirmar("kW"))
    horas: Dict[str, float] = field(default_factory=dict)   # horas por año en cada tramo
    reduccion: Dato = field(default_factory=lambda: Dato.a_confirmar("fracción", "reducción por ensayo"))
    capex: Optional[Dato] = None
    rubrado: Optional[Rubrado] = None
    opex: Optional[Dato] = None
    clave = "variadores"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        t = ctx.config["topes"]["variadores_" + self.equipo]
        tope = Dato(t["valor"], "fracción", "externo", "baja", t["fuente"])
        notas = []
        red = self.reduccion
        if not red.falta and red.valor > tope.valor:
            notas.append(f"Reducción {red.valor:.0%} topeada a {tope.valor:.0%} ({tope.fuente})")
            red = Dato(tope.valor, "fracción", "externo", "baja", tope.fuente)
        falta = _falta(self.potencia_kw, red) or (None if self.horas else "faltan horas de uso")
        if falta:
            ahorro = Dato.a_confirmar("$/año", falta)
        else:
            valor = sum(self.potencia_kw.valor * h * red.valor * ctx.precio_energia(tr).valor
                        for tr, h in self.horas.items())
            ahorro = Dato(valor, "$/año", "calculado", peor(self.potencia_kw, red), "kW x horas x reducción x precio")
        capex = capex_medida(self.capex, self.rubrado)
        ficha = Ficha(self.id, "con incertidumbre", "energía del equipo con y sin variador",
                      "ensayo de períodos contiguos de una semana, mismo medidor", True,
                      "energía del equipo sin variador", not falta, "(E apagada - E encendida) x precio de energía",
                      {"reduccion": red}, tope, ["carga térmica", "horas de operación"], capex,
                      self.opex or Dato.a_confirmar("USD/año", "OPEX variadores"), True,
                      Riesgo("la carga real no permite bajar caudal", "CIEMSI", "ensayo antes de firmar"), tipo="B",
                      vida_util=dato_config(ctx.config["vida_util"].get("variadores"), "años"))
        return Resultado(ficha, ahorro, notas=notas)


@dataclass
class LED(Medida):
    """(W actual - W nuevo) x cantidad x horas x precio por tramo."""
    id: str = "led"
    cantidad: Dato = field(default_factory=lambda: Dato.a_confirmar("luminarias", "conteo"))
    w_actual: Dato = field(default_factory=lambda: Dato.a_confirmar("W"))
    w_nuevo: Dato = field(default_factory=lambda: Dato.a_confirmar("W"))
    horas: Dict[str, float] = field(default_factory=dict)
    capex: Optional[Dato] = None
    rubrado: Optional[Rubrado] = None
    opex: Optional[Dato] = None
    clave = "led"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        t = ctx.config["topes"]["iluminacion"]
        tope = Dato(t["valor"], "fracción", "externo", "baja", t["fuente"])
        falta = _falta(self.cantidad, self.w_actual, self.w_nuevo) or (None if self.horas else "faltan horas de uso")
        notas = []
        if falta:
            ahorro = Dato.a_confirmar("$/año", falta)
        else:
            dw = self.w_actual.valor - self.w_nuevo.valor
            if dw > tope.valor * self.w_actual.valor:
                notas.append(f"Reducción {dw / self.w_actual.valor:.0%} topeada a {tope.valor:.0%} ({tope.fuente})")
                dw = tope.valor * self.w_actual.valor
            valor = sum(dw * self.cantidad.valor / 1000 * h * ctx.precio_energia(tr).valor for tr, h in self.horas.items())
            ahorro = Dato(valor, "$/año", "calculado", peor(self.cantidad, self.w_actual, self.w_nuevo),
                          "(W actual - W nuevo) x cantidad x horas x precio")
        ficha = Ficha(self.id, "directa", "potencia de luminarias y horas", "conteo de luminarias y horarios", True,
                      "consumo de iluminación actual", not falta, "(W actual - W nuevo) x horas x precio por tramo",
                      {}, tope, ["horas de encendido", "cantidad de luminarias"], capex_medida(self.capex, self.rubrado),
                      self.opex or Dato.a_confirmar("USD/año", "OPEX LED"), True,
                      Riesgo("cambio de horarios de uso", "cliente"), tipo="B",
                      vida_util=dato_config(ctx.config["vida_util"].get("led"), "años"))
        return Resultado(ficha, ahorro, notas=notas)


@dataclass
class OsmosisPozo(Medida):
    """Volumen x (precio OSE + saneamiento - costo del agua tratada) - energía de bombeo y ósmosis.
    Sitio-específica: no se replica por ratio."""
    id: str = "osmosis"
    volumen_m3: Dato = field(default_factory=lambda: Dato.a_confirmar("m3/año"))
    precio_ose: Dato = field(default_factory=lambda: Dato.a_confirmar("$/m3"))
    saneamiento: Dato = field(default_factory=lambda: Dato.a_confirmar("$/m3"))
    costo_agua_tratada: Dato = field(default_factory=lambda: Dato.a_confirmar("$/m3"))
    kwh_bombeo: Dato = field(default_factory=lambda: Dato.a_confirmar("kWh/año", "consumo de bombeo y ósmosis"))
    kw_bombeo: Dato = field(default_factory=lambda: Dato.a_confirmar("kW"))
    horas: Dict[str, float] = field(default_factory=lambda: {"llano": 1})
    capex: Optional[Dato] = None
    rubrado: Optional[Rubrado] = None
    opex: Optional[Dato] = None
    cuenta: Optional[str] = None      # cuenta UTE a la que se conecta (sitios con varias cuentas)
    clave = "osmosis"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        precio_e = ctx.precio_ponderado(self.horas)
        falta = _falta(self.volumen_m3, self.precio_ose, self.saneamiento, self.costo_agua_tratada, self.kwh_bombeo,
                       self.kw_bombeo, precio_e)
        kw, kwh = {}, {}
        if falta:
            ahorro = Dato.a_confirmar("$/año", falta)
        else:
            agua = self.volumen_m3.valor * (self.precio_ose.valor + self.saneamiento.valor - self.costo_agua_tratada.valor)
            energia = self.kwh_bombeo.valor * precio_e.valor
            ahorro = Dato(agua - energia, "$/año", "calculado",
                          peor(self.volumen_m3, self.costo_agua_tratada, self.kwh_bombeo),
                          "agua OSE evitada - costo del agua tratada - energía de bombeo")
            total = sum(self.horas.values())
            kwh = {t: self.kwh_bombeo.valor * h / total for t, h in self.horas.items()}
            kw = {t: self.kw_bombeo.valor for t in self.horas}
        ficha = Ficha(self.id, "con incertidumbre", "volumen tratado", "caudalímetro de salida", True,
                      "consumo OSE", not self.volumen_m3.falta, "volumen x (OSE + saneamiento - agua tratada) - bombeo",
                      {}, None, ["recurso del pozo", "calidad del agua"], capex_medida(self.capex, self.rubrado),
                      self.opex or Dato.a_confirmar("USD/año", "OPEX ósmosis"), True,
                      Riesgo("recurso de agua insuficiente o con manganeso", "CIEMSI", "ensayo de bombeo"), tipo="C",
                      vida_util=dato_config(ctx.config["vida_util"].get("osmosis"), "años"))
        if not self.volumen_m3.falta and not self.precio_ose.falta and not self.saneamiento.falta:
            ficha.tope = Dato(self.volumen_m3.valor * (self.precio_ose.valor + self.saneamiento.valor), "$/año",
                              "calculado", "media", "gasto OSE actual")
        return Resultado(ficha, ahorro, kw_adicional=kw, kwh_adicional=kwh, cuenta_ute=normalizar_cuenta(self.cuenta),
                         notas=["Bombeo y ósmosis consumen energía: se resta del ahorro y suma kW"])


@dataclass
class Declarada(Medida):
    """Medida con ahorro, CAPEX y OPEX que vienen de una cotización o planilla, sin fórmula en la app
    (p. ej. chiller de invierno, puesta a punto de climatización)."""
    id: str = "declarada"
    nombre: str = ""
    ahorro_declarado: Dato = field(default_factory=lambda: Dato.a_confirmar("$/año"))
    capex: Optional[Dato] = None
    opex: Optional[Dato] = None
    grupo_no_suma: Optional[str] = None
    riesgo: Optional[Riesgo] = None
    verificable_por_cliente: Optional[bool] = None
    linea_base: str = "[A CONFIRMAR]"
    linea_base_cerrada: Optional[bool] = None
    tope: Optional[Dato] = None
    variables_ajuste: List[str] = field(default_factory=list)
    estimacion: str = "fisica_datos"    # o "porcentaje_gasto" (indicador x gasto anual)
    clave = "declarada"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        ficha = Ficha(self.id, "con incertidumbre", self.nombre, self.ahorro_declarado.fuente,
                      self.verificable_por_cliente, self.linea_base, self.linea_base_cerrada,
                      "valor declarado, sin fórmula en la app", {}, self.tope, list(self.variables_ajuste),
                      capex_medida(self.capex, None), self.opex or Dato.a_confirmar("USD/año"), True, self.riesgo,
                      tipo="C", vida_util=dato_config(ctx.config["vida_util"].get("climatizacion"), "años"))
        return Resultado(ficha, self.ahorro_declarado, grupo_no_suma=self.grupo_no_suma,
                         notas=[f"Ahorro declarado: {self.ahorro_declarado.fuente}"])


@dataclass
class MedidaR7(Medida):
    """Medida física sin presupuesto: CAPEX y OPEX por R7, con el rango de ahorro de R7."""
    id: str = "r7"
    nombre: str = ""
    ahorro_estimado: Dato = field(default_factory=lambda: Dato.a_confirmar("$/año"))
    clave = "r7"
    estimacion = "r7"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        p = ctx.parametros
        a = self.ahorro_estimado
        usd = a if a.falta else Dato(a.valor / p.tipo_cambio, "USD/año", a.origen, a.confianza, a.fuente)
        capex, opex, (rmin, rmax) = r7(usd, p)
        ficha = Ficha(self.id, "con incertidumbre", self.nombre, a.fuente, None, "[A CONFIRMAR]", None,
                      "R7: CAPEX = 5,5528 x ahorro; OPEX = 10,13% del ahorro", {}, None, [], capex, opex, True, None)
        amin = None if a.falta else Dato(a.valor * (1 + rmin), "$/año", "estimado", "baja", f"R7 {rmin:+.0%}")
        amax = None if a.falta else Dato(a.valor * (1 + rmax), "$/año", "estimado", "baja", f"R7 {rmax:+.0%}")
        return Resultado(ficha, a, ahorro_min=amin, ahorro_max=amax, notas=[capex.fuente])
