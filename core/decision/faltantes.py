"""Lista de datos faltantes, ordenada por cuánto suben la certeza.

Orden: 1) los que hacen falta para el nivel siguiente; 2) USD/año de ahorro que hoy no tiene rango
(o es 0 por falta de facturas, o sale de R7) y que ese dato habilita o angosta; 3) lo fácil que es
conseguirlo (esfuerzo en config/decision.yaml).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set

from core.medidas.base import Medida
from core.medidas.paquete import LineaPaquete
from core.decision.certeza import RangoMedida
from core.decision.config import ESFUERZOS, NIVELES
from core.decision.niveles import nivel_que_pide, siguiente

TIPOS_A_MEJORAR = ("tarifaria_sin_facturas", "r7", "porcentaje_gasto")


@dataclass
class DatoFaltante:
    clave: str
    nombre: str
    esfuerzo: str
    sube_a: Optional[str]                     # nivel que exige este dato
    para_nivel_siguiente: bool
    medidas: List[str] = field(default_factory=list)
    ahorro_usd: float = 0.0                   # ahorro esperado de esas medidas (USD/año)


def datos_faltantes(presentes: Set[str], nivel_actual: Optional[str], medidas: Sequence[Medida],
                    lineas: Sequence[LineaPaquete], rangos: Dict[str, RangoMedida], cfg: dict) -> List[DatoFaltante]:
    por_id = {m.id: m for m in medidas}
    prox = siguiente(nivel_actual)
    out = []
    for clave, d in cfg["datos"].items():
        if clave in presentes:
            continue
        afectadas, usd = [], 0.0
        for l in lineas:
            fid = l.resultado.ficha.id
            rg = rangos.get(fid)
            if not l.cuenta or rg is None or por_id[fid].clave not in d["medidas"]:
                continue
            if not rg.definido or rg.tipo in TIPOS_A_MEJORAR or l.resultado.ficha.campos_faltantes():
                afectadas.append(fid)
                usd += 0.0 if rg.esperado.falta else rg.esperado.valor
        sube_a = nivel_que_pide(clave, cfg)
        if sube_a is None and not afectadas and clave != "datos_generales":
            continue
        out.append(DatoFaltante(clave, d["nombre"], d["esfuerzo"], sube_a, sube_a is not None and sube_a == prox,
                                afectadas, usd))
    out.sort(key=lambda f: (not f.para_nivel_siguiente, -f.ahorro_usd, ESFUERZOS.index(f.esfuerzo),
                            NIVELES.index(f.sube_a) if f.sube_a else len(NIVELES)))
    # Cuenta UTE de las medidas que interactúan (sitio con varias cuentas): sin ella el ahorro tarifario de esas
    # cuentas queda [A CONFIRMAR]. Va después de lo que pide el nivel siguiente y antes del resto (esfuerzo bajo).
    cuentas = faltan_cuentas(lineas)
    extra = [DatoFaltante(f"cuenta_ute:{mid}", f"Cuenta UTE a la que se conecta {mid}", "bajo", None, False, afect)
             for mid, afect in cuentas.items()]
    n = sum(1 for f in out if f.para_nivel_siguiente)
    return out[:n] + extra + out[n:]


def faltan_cuentas(lineas: Sequence[LineaPaquete]) -> Dict[str, List[str]]:
    """{medida que interactúa sin cuenta UTE: [medidas tarifarias que quedan [A CONFIRMAR] por eso]}."""
    out: Dict[str, List[str]] = {}
    for l in lineas:
        for mid in l.resultado.falta_cuenta_de:
            out.setdefault(mid, []).append(l.resultado.ficha.id)
    return out
