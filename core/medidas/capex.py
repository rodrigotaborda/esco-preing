"""CAPEX de una medida: cotización, rubrado o R7 (en ese orden).

Rubrado: estructura de ref/capex/Rubrado base (plantilla).xlsx: activos fijos, activos intangibles
y obra civil, cada uno con su % de imprevistos (la plantilla trae 10%).
R7 (medida física sin presupuesto): CAPEX = 5,5528 x ahorro anual, OPEX = 10,13% del ahorro,
rango del ahorro según config/parametros.yaml. Lectura "literal": sobre el ahorro sin IVA. Lectura "homogenea_iva":
los mismos cocientes x (1 + IVA), con el CAPEX ancla sin IVA (6,7744 y 12,36%). Mientras la lectura
no se elija en config/parametros.yaml, CAPEX y OPEX quedan [A CONFIRMAR].
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from core.origen import Dato
from core.parametros import Parametros


@dataclass(frozen=True)
class Partida:
    rubro: str
    sub_rubro: str
    unidad: str
    cantidad: float
    precio_unitario: float

    @property
    def total(self) -> float:
        return self.cantidad * self.precio_unitario


@dataclass
class Rubrado:
    activos_fijos: List[Partida] = field(default_factory=list)
    activos_intangibles: List[Partida] = field(default_factory=list)
    obra_civil: List[Partida] = field(default_factory=list)
    imprevistos: float = 0.10       # plantilla: "IMPREVISTOS / CONTINGENCIA 0,1" en cada hoja
    fuente: str = ""

    def total_seccion(self, partidas: List[Partida]) -> float:
        return sum(p.total for p in partidas) * (1 + self.imprevistos)

    @property
    def total(self) -> float:
        return sum(self.total_seccion(s) for s in (self.activos_fijos, self.activos_intangibles, self.obra_civil))


def r7(ahorro_usd_sin_iva: Dato, p: Parametros, lectura: Optional[str] = None) -> Tuple[Dato, Dato, Tuple[float, float]]:
    """(CAPEX, OPEX, rango relativo del ahorro) por R7."""
    lectura = lectura or p.r7.lectura_por_defecto
    rango = p.r7.rango_ahorro
    if ahorro_usd_sin_iva.falta:
        motivo = "R7 sin ahorro estimado"
        return Dato.a_confirmar("USD", motivo), Dato.a_confirmar("USD/año", motivo), rango
    if lectura not in ("literal", "homogenea_iva"):
        motivo = (f"R7: falta elegir la lectura (literal {p.r7.capex_sobre_ahorro:g} / "
                  f"{p.r7.opex_sobre_ahorro:.2%} u homogénea con IVA)")
        return Dato.a_confirmar("USD", motivo), Dato.a_confirmar("USD/año", motivo), rango
    factor = 1.0 if lectura == "literal" else 1 + p.iva
    a = ahorro_usd_sin_iva.valor
    fuente = f"R7 lectura {lectura}: x {p.r7.capex_sobre_ahorro * factor:.4f} y {p.r7.opex_sobre_ahorro * factor:.2%}"
    return (Dato(a * p.r7.capex_sobre_ahorro * factor, "USD", "estimado", "media", fuente),
            Dato(a * p.r7.opex_sobre_ahorro * factor, "USD/año", "estimado", "media", fuente), rango)


def capex_medida(cotizacion: Optional[Dato], rubrado: Optional[Rubrado]) -> Dato:
    """Cotización si la hay; si no, rubrado; si no, [A CONFIRMAR] (la medida decide si aplica R7)."""
    if cotizacion is not None and not cotizacion.falta:
        return cotizacion
    if rubrado is not None and rubrado.total > 0:
        return Dato(rubrado.total, "USD", "calculado", "media", f"rubrado {rubrado.fuente}".strip())
    return Dato.a_confirmar("USD", "sin cotización ni rubrado")
