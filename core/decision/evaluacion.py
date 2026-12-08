"""Evaluación completa de un sitio: paquete, nivel, rangos, datos faltantes y semáforo."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set

from core.origen import Dato
from core.medidas.base import Contexto, Medida
from core.medidas.paquete import CostoFijo, ResultadoPaquete, calcular_paquete
from core.decision.certeza import RangoMedida, rangos_paquete, suma_rango
from core.decision.config import cargar_decision
from core.decision.faltantes import DatoFaltante, datos_faltantes
from core.decision.niveles import datos_presentes, nivel
from core.decision.semaforo import Semaforo, semaforo


@dataclass
class Decision:
    nivel: Optional[str]                 # None: no llega a N1
    presentes: Set[str]
    paquete: ResultadoPaquete
    rangos: Dict[str, RangoMedida]
    ahorro_min: Dato
    ahorro_max: Dato
    faltantes: List[DatoFaltante]
    semaforo: Semaforo
    fichas_incompletas: Dict[str, List[str]] = field(default_factory=dict)
    version: str = ""


def evaluar(medidas: Sequence[Medida], ctx: Contexto, costos_fijos: Sequence[CostoFijo] = (),
            otros_datos: Iterable[str] = (), cfg: Optional[dict] = None) -> Decision:
    """otros_datos: claves de config/decision.yaml 'datos' que el cliente ya mandó (las 12 facturas
    se comprueban con las facturas del contexto)."""
    cfg = cfg or cargar_decision()
    p = calcular_paquete(medidas, ctx, costos_fijos)
    presentes = datos_presentes(ctx.facturas, otros_datos)
    n = nivel(presentes, cfg)
    rangos = rangos_paquete(medidas, p.lineas, cfg, ctx.parametros)
    a_min, a_max = suma_rango(list(rangos.values()))
    falt = datos_faltantes(presentes, n, medidas, p.lineas, rangos, cfg)
    sem = semaforo(n, p, rangos, falt, cfg)
    incompletas = {l.resultado.ficha.id: l.resultado.ficha.campos_faltantes() for l in p.lineas
                   if l.resultado.ficha.campos_faltantes()}
    return Decision(n, presentes, p, rangos, a_min, a_max, falt, sem, incompletas, cfg.get("version", ""))
