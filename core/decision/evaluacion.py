"""Evaluación completa de un sitio: paquete, nivel, rangos, datos faltantes, financiero y semáforo."""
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
from core.decision.semaforo import ResumenFinanciero, Semaforo, semaforo
from core.financiero.corrida import ResultadoFinanciero, correr
from core.financiero.entrada import armar_caso
from core.financiero.sensibilidad import Escenario, EscenarioBajo, escenario_bajo, sensibilidad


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
    financiero: Optional[ResultadoFinanciero] = None
    sensibilidad: List[Escenario] = field(default_factory=list)
    escenario_bajo: Optional[EscenarioBajo] = None


def evaluar(medidas: Sequence[Medida], ctx: Contexto, costos_fijos: Sequence[CostoFijo] = (),
            otros_datos: Iterable[str] = (), cfg: Optional[dict] = None,
            financiero: Optional[dict] = None) -> Decision:
    """otros_datos: claves de config/decision.yaml 'datos' que el cliente ya mandó (las 12 facturas
    se comprueban con las facturas del contexto).
    financiero: si se pasa, corre el motor. Claves: gasto_base (USD/año sin IVA por energético, Dato),
    y opcionales pct_csi, anio_inicio {id: año}, plazo, pct_iva_incluido, lectura_r7."""
    cfg = cfg or cargar_decision()
    p = calcular_paquete(medidas, ctx, costos_fijos)
    presentes = datos_presentes(ctx.facturas, otros_datos)
    n = nivel(presentes, cfg)
    rangos = rangos_paquete(medidas, p.lineas, cfg, ctx.parametros)
    a_min, a_max = suma_rango(list(rangos.values()))
    falt = datos_faltantes(presentes, n, medidas, p.lineas, rangos, cfg)
    fin, sens, bajo, resumen = None, [], None, None
    if financiero is not None:
        opc = dict(financiero)
        pct = opc.pop("pct_csi", None)
        ent = armar_caso(p, medidas, ctx, opc.pop("gasto_base"), **opc)
        fin = correr(ent, pct)
        if fin.ok:
            sens = sensibilidad(fin)
            if not a_min.falta and not p.ahorro.falta and p.ahorro.valor > 0:
                frac, fuente = a_min.valor / p.ahorro.valor, "ahorro mínimo del paquete"
            else:
                frac = cfg["semaforo"]["escenario_bajo"]["fraccion_si_falta_minimo"]
                fuente = "ahorro mínimo [A CONFIRMAR], se usa la fracción de config"
            bajo = escenario_bajo(fin, frac)
            bajo.detalle = f"{bajo.detalle} ({fuente})"
            resumen = ResumenFinanciero(True, cierra=not (fin.buscador and not (fin.buscador["existe"] and
                                                                               fin.buscador["cumple_tope"])),
                                        pct_csi=fin.pct_csi, payback=fin.payback, plazo=fin.caso.params.plazo,
                                        cierra_bajo=bajo.cierra, fraccion_bajo=frac, detalle_bajo=bajo.detalle)
        else:
            motivo = "; ".join(fin.entrada.bloqueos) or f"fallan {', '.join(fin.fallas)}"
            resumen = ResumenFinanciero(False, motivo)
    sem = semaforo(n, p, rangos, falt, cfg, resumen)
    incompletas = {l.resultado.ficha.id: l.resultado.ficha.campos_faltantes() for l in p.lineas
                   if l.resultado.ficha.campos_faltantes()}
    return Decision(n, presentes, p, rangos, a_min, a_max, falt, sem, incompletas, cfg.get("version", ""),
                    fin, sens, bajo)
