"""Del paquete de medidas (H3) y la línea base (H2) al caso del motor ESCO. Solo arma entradas:
TIR, VAN, payback y retribución salen del motor (core/financiero/_motor, sin cambios).

- Cada medida que cuenta y tiene la ficha completa pasa con su ahorro en USD/año SIN IVA (el motor
  agrega el IVA si el cliente no lo recupera, R5), su CAPEX y OPEX (USD sin IVA) y su año de inicio.
- Ahorro no gravado (p. ej. personal de caldera): el motor le sumaría IVA; si el cliente no recupera
  IVA se le pasa dividido por (1 + IVA), así después del motor queda el valor real. Se anota.
- Medida sin presupuesto (R7): CAPEX y OPEX vacíos, los completa el motor con la lectura de R7.
- Costos fijos del proyecto: CAPEX al año 0 y OPEX fijo anual.
Si falta algo que el motor necesita, no se arma el caso: se devuelven los bloqueos.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import yaml

from core.origen import Dato
from core.parametros import RAIZ, Parametros, a_motor
from core.financiero._motor.esco_motor import Caso, Medida as MedidaMotor
from core.linea_base import LineaBaseSitio
from core.medidas.base import Contexto, Medida
from core.medidas.paquete import ResultadoPaquete

ARCHIVO_FINANCIERO = RAIZ / "config" / "financiero.yaml"


def cargar_financiero(ruta: Path | str = ARCHIVO_FINANCIERO) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return yaml.safe_load(f)


@dataclass
class EntradaFinanciera:
    caso: Optional[Caso]
    parametros: Parametros
    excluidas: Dict[str, str] = field(default_factory=dict)    # id de medida -> motivo
    supuestos: List[str] = field(default_factory=list)
    bloqueos: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.caso is not None


def gasto_base_usd(lb: LineaBaseSitio, p: Parametros) -> Dict[str, Dato]:
    """Gasto anual por energético en USD sin IVA, desde la línea base (H2). El agua no entra.
    Los energéticos no informados quedan afuera (no se suponen); los que tienen datos sin importe
    quedan [A CONFIRMAR] y bloquean el financiero."""
    out = {}
    for k, e in lb.energeticos.items():
        if not e.energetico.es_energia:
            continue
        imp = e.importe
        if imp.falta or e.importe_con_iva is None:
            out[k] = Dato.a_confirmar("USD/año", imp.fuente if imp.falta else f"{k}: [A CONFIRMAR] si el importe incluye IVA")
            continue
        v = imp.valor / (1 + p.iva) if e.importe_con_iva else imp.valor
        out[k] = Dato(v / p.tipo_cambio, "USD/año", "calculado", imp.confianza, f"{k}: importe sin IVA / TC")
    return out


def armar_caso(paquete: ResultadoPaquete, medidas: Sequence[Medida], ctx: Contexto, gasto_base: Dict[str, Dato],
               anio_inicio: Optional[Dict[str, int]] = None,
               pct_iva_incluido: bool = False, plazo: Optional[int] = None, lectura_r7: Optional[str] = None,
               nombre: str = "caso", cfg: Optional[dict] = None) -> EntradaFinanciera:
    """El %CSI no se pone acá: lo pone core/financiero/corrida.py (dato o buscador, R12)."""
    p = ctx.parametros
    cfg = cfg or cargar_financiero()
    anio_inicio = anio_inicio or {}
    ent = EntradaFinanciera(None, p)
    if ctx.iva_aplica is None:
        ent.bloqueos.append("[A CONFIRMAR] si el cliente recupera IVA (iva_aplica): sin eso no hay financiero (R5)")
    recupera = not ctx.iva_aplica
    por_id = {m.id: m for m in medidas}
    motor_meds: List[MedidaMotor] = []
    usa_r7 = False
    for l in paquete.lineas:
        r, f = l.resultado, l.resultado.ficha
        if not l.cuenta:
            ent.excluidas[f.id] = l.motivo
            continue
        es_r7 = por_id[f.id].estimacion == "r7"
        faltan = [c for c in f.campos_faltantes() if not (es_r7 and c in ("capex", "opex"))]
        if faltan:
            ent.excluidas[f.id] = f"ficha incompleta, no se cotiza (faltan {', '.join(faltan)})"
            continue
        if r.ahorro.falta or r.ahorro_no_gravado.falta:
            ent.excluidas[f.id] = "ahorro [A CONFIRMAR]"
            continue
        no_grav = r.ahorro_no_gravado.valor
        if no_grav and not recupera:
            no_grav /= 1 + p.iva
            ent.supuestos.append(f"{f.id}: ahorro no gravado pasado / (1 + IVA) para que el motor no le sume IVA")
        ahorro = (r.ahorro.valor + no_grav) / p.tipo_cambio
        if ahorro < 0:
            ent.excluidas[f.id] = "ahorro negativo"
            continue
        if f.id in anio_inicio:
            ini = int(anio_inicio[f.id])
        else:
            ini = int(cfg["anio_inicio_por_defecto"])
            ent.supuestos.append(f"{f.id}: año de inicio sin dato, se supone {ini} (fin de obra)")
        usa_r7 |= es_r7
        tipo = "tarifaria" if por_id[f.id].estimacion == "tarifaria" else "fisica"
        motor_meds.append(MedidaMotor(f.id, tipo, ahorro, None if es_r7 else f.capex.valor,
                                      None if es_r7 else f.opex.valor, ini, f"{f.driver_fuente}".strip()))
    if not motor_meds:
        ent.bloqueos.append("ninguna medida cotizable para el financiero")
    for c in paquete.costos_fijos:
        if c.capex.falta or c.opex.falta:
            ent.bloqueos.append(f"costo fijo '{c.nombre}': CAPEX u OPEX [A CONFIRMAR]")
    faltan_gasto = [k for k, d in gasto_base.items() if d.falta]
    if not gasto_base or faltan_gasto:
        ent.bloqueos.append(f"gasto base del cliente [A CONFIRMAR] ({', '.join(faltan_gasto) or 'sin línea base'}): "
                            "sin eso no se controla que el hospital pague menos que hoy (C4)")
    lectura = lectura_r7 or p.r7.lectura_por_defecto
    if usa_r7 and lectura is None:
        ent.bloqueos.append("hay medidas con R7 y falta elegir la lectura de R7 [A CONFIRMAR]")
    if ent.bloqueos:
        return ent
    if not usa_r7 and lectura is None:
        lectura = "literal"    # sin medidas R7 la lectura no cambia ningún número
    params = a_motor(p, lectura_r7=lectura, plazo=plazo)
    ent.caso = Caso(nombre, motor_meds, {k: d.valor for k, d in gasto_base.items()}, cliente_recupera_iva=recupera,
                    pct_csi=0.0, pct_iva_incluido=pct_iva_incluido,
                    base_reparto="neto", opex_fijo=sum(c.opex.valor for c in paquete.costos_fijos),
                    capex_otros=sum(c.capex.valor for c in paquete.costos_fijos), params=params)
    return ent
