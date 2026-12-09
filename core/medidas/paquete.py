"""Paquete de medidas: se calcula junto, no sumando medidas sueltas.

Orden e interacciones obligatorias (ref/docs/requerimientos.md):
  1. Medidas físicas. La bomba de calor, el bombeo y la ósmosis suman kW y consumen energía
     (cada una resta su energía en su propio ahorro); la FV genera kWh.
  2. Potencia contratada, con los kW nuevos sumados a la potencia medida.
  3. Reactiva, después de la FV (la FV empeora Er/Ea: los capacitores se dimensionan después).
  4. Medidas del mismo grupo "no se suman" (puesta a punto de climatización y chiller de invierno):
     cuenta el ahorro mayor; el CAPEX de cada una sí se suma.
  Las medidas eventuales (ofertas de oportunidad) no entran al ahorro recurrente.

Dinero: ahorro de cada medida en $ sin IVA. El paquete lo pasa a USD con el TC único (R1) y le
agrega IVA si el cliente no lo recupera (R5). El ahorro "no gravado" (personal) no lleva IVA.
Si falta un número (CAPEX, OPEX o ahorro de una medida), el total queda [A CONFIRMAR].
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from core.origen import Dato
from core.decision.config import cargar_decision
from core.medidas.base import Contexto, Interacciones, Medida, Resultado, peor


@dataclass(frozen=True)
class CostoFijo:
    """CAPEX u OPEX del proyecto que no es de una medida (ingeniería, instrumentos, ingeniero, ...)."""
    nombre: str
    capex: Dato
    opex: Dato


@dataclass
class LineaPaquete:
    resultado: Resultado
    ahorro_usd: Dato        # USD/año en la base de IVA del cliente, después de interacciones
    cuenta: bool            # False: eventual o no se suma por grupo
    motivo: str = ""
    ahorro_min_usd: Optional[Dato] = None   # rango que calcula la propia medida, en la misma base
    ahorro_max_usd: Optional[Dato] = None


@dataclass
class ResultadoPaquete:
    lineas: List[LineaPaquete]
    costos_fijos: List[CostoFijo]
    capex: Dato
    opex: Dato
    ahorro: Dato
    ahorro_min: Dato
    ahorro_max: Dato
    base_iva: str
    avisos: List[str] = field(default_factory=list)

    @property
    def no_cotizables(self) -> List[str]:
        """Medidas con la ficha incompleta: no se cotizan (no pasan al motor financiero)."""
        return [l.resultado.ficha.id for l in self.lineas if l.resultado.ficha.campos_faltantes()]


def origen_derivado(*datos: Dato) -> str:
    """Origen de un número que sale de otros (regla 11): si alguno es estimado, el resultado sigue siendo
    estimado; si no, calculado. Pasar a USD o sumar no vuelve 'calculada' una estimación."""
    return "estimado" if any(d.origen == "estimado" for d in datos) else "calculado"


def sumar_datos(datos: Sequence[Dato], unidad: str, que: str) -> Dato:
    falta = [d for d in datos if d.falta]
    if falta:
        return Dato.a_confirmar(unidad, f"{que}: falta {falta[0].fuente or falta[0].unidad}")
    return Dato(sum(d.valor for d in datos), unidad, origen_derivado(*datos), peor(*datos) if datos else "alta", que)


def calcular_paquete(medidas: Sequence[Medida], ctx: Contexto,
                     costos_fijos: Sequence[CostoFijo] = ()) -> ResultadoPaquete:
    p = ctx.parametros
    avisos: List[str] = []
    if ctx.iva_aplica is None:
        avisos.append("[A CONFIRMAR] si el cliente recupera IVA: el ahorro se muestra sin IVA")
    con_iva = bool(ctx.iva_aplica)
    f_iva = 1 + p.iva if con_iva else 1.0
    base_iva = f"{'con' if con_iva else 'sin'} IVA, TC {p.tipo_cambio:g}"

    def usd(r: Resultado, gravado: Optional[Dato], no_gravado: Dato) -> Dato:
        if gravado is None or gravado.falta or no_gravado.falta:
            return Dato.a_confirmar("USD/año", (gravado.fuente if gravado is not None else "rango sin definir"))
        return Dato((gravado.valor * f_iva + no_gravado.valor) / p.tipo_cambio, "USD/año",
                    origen_derivado(gravado, no_gravado), peor(gravado, no_gravado), f"{r.ficha.id}, {base_iva}")

    vistos = set()
    for m in medidas:
        if m.id in vistos:
            raise ValueError(f"id de medida repetido: {m.id}. Cada medida necesita un id distinto "
                             "(rangos, cuentas y relevamiento se guardan por id)")
        vistos.add(m.id)
    inter = Interacciones()
    resultados: List[Resultado] = []
    for m in sorted(medidas, key=lambda m: m.fase):
        r = m.calcular(ctx, inter)
        inter.sumar(r)
        resultados.append(r)

    cero = Dato(0.0, "$/año", "calculado", "alta")
    lineas = []
    mejor_de_grupo: Dict[str, Resultado] = {}
    for r in resultados:
        if r.grupo_no_suma and not r.ahorro.falta:
            actual = mejor_de_grupo.get(r.grupo_no_suma)
            if actual is None or r.ahorro.valor > actual.ahorro.valor:
                mejor_de_grupo[r.grupo_no_suma] = r
    for r in resultados:
        a = usd(r, r.ahorro, r.ahorro_no_gravado)
        cuenta, motivo = True, ""
        if not r.recurrente:
            cuenta, motivo = False, "eventual: no entra al ahorro recurrente"
        elif r.grupo_no_suma and mejor_de_grupo.get(r.grupo_no_suma) is not r:
            cuenta, motivo = False, f"grupo '{r.grupo_no_suma}': no se suma, cuenta el ahorro mayor"
        lineas.append(LineaPaquete(r, a, cuenta, motivo,
                                   None if r.ahorro_min is None else usd(r, r.ahorro_min, cero),
                                   None if r.ahorro_max is None else usd(r, r.ahorro_max, cero)))
        r.ficha.ahorro_esperado = r.ahorro_total
        r.ficha.ahorro_min, r.ficha.ahorro_max = r.ahorro_min, r.ahorro_max
        if r.ficha.campos_faltantes():
            avisos.append(f"{r.ficha.id}: no se cotiza, faltan {', '.join(r.ficha.campos_faltantes())}")

    cuentan = [l for l in lineas if l.cuenta]
    capex = sumar_datos([l.resultado.ficha.capex for l in lineas] + [c.capex for c in costos_fijos], "USD", "CAPEX total")
    opex = sumar_datos([l.resultado.ficha.opex for l in lineas] + [c.opex for c in costos_fijos], "USD/año", "OPEX total")
    ahorro = sumar_datos([l.ahorro_usd for l in cuentan], "USD/año", f"ahorro bruto ({base_iva})")
    a_min = sumar_datos([usd(l.resultado, l.resultado.ahorro_min, cero) for l in cuentan], "USD/año", "ahorro mínimo")
    a_max = sumar_datos([usd(l.resultado, l.resultado.ahorro_max, cero) for l in cuentan], "USD/año", "ahorro máximo")
    umbral = cargar_decision()["concentracion_maxima"]["valor"]
    if not ahorro.falta and ahorro.valor > 0 and umbral is not None:
        for l in cuentan:
            if not l.ahorro_usd.falta and l.ahorro_usd.valor / ahorro.valor > umbral:
                avisos.append(f"Concentración: {l.resultado.ficha.id} es el "
                              f"{l.ahorro_usd.valor / ahorro.valor:.0%} del ahorro")
    for l in lineas:
        r = l.resultado
        if l.cuenta and not r.ahorro.falta and r.ahorro.valor <= 0 and not r.ficha.capex.falta and r.ficha.capex.valor > 0:
            avisos.append(f"{r.ficha.id}: CAPEX sin ahorro, no se recomienda")
    return ResultadoPaquete(lineas, list(costos_fijos), capex, opex, ahorro, a_min, a_max, base_iva, avisos)
