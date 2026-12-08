"""Corrida del motor ESCO con controles C1-C12. Si un control falla, no se muestra el número.

C1-C8 los calcula el motor. C9-C12 se agregan acá, con la definición de la planilla espejo del
motor (ref/motor_esco/build_excel.py): %CSI entre 0 y 100%, plazo entre 1 y 20 años, TC solo desde
config/parametros.yaml, ninguna medida arranca después del plazo.
%CSI: el dato si viene; si no, el buscador del motor (R12: solo se busca el %CSI, tope 70%).
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.financiero._motor.esco_motor import Caso, buscar_pct_minimo, calcular
from core.financiero.entrada import EntradaFinanciera


def _pcts(caso: Caso) -> List[float]:
    p = caso.pct_csi
    return [float(p)] * caso.params.plazo if isinstance(p, (int, float)) else [float(x) for x in p]


def precontroles(caso: Caso, tc_esperado: float) -> Dict[str, bool]:
    """C9-C12: se miran antes de correr (el motor rechaza un %CSI fuera de rango)."""
    plazo = caso.params.plazo
    return {
        "C9 %CSI entre 0 y 100%": all(0.0 <= x <= 1.0 for x in _pcts(caso)),
        "C10 plazo entre 1 y 20 años": 1 <= plazo <= 20,
        "C11 TC solo desde config/parametros.yaml": caso.params.tc == tc_esperado,
        "C12 ninguna medida arranca después del plazo": all(m.anio_inicio <= plazo for m in caso.medidas),
    }


def correr_caso(caso: Caso, tc_esperado: float):
    """(resultado del motor o None, controles C1-C12). None si falla un control previo."""
    pre = precontroles(caso, tc_esperado)
    if not all(pre.values()):
        return None, pre
    res = calcular(caso)
    return res, {**res["controles"], **pre}


@dataclass
class ResultadoFinanciero:
    entrada: EntradaFinanciera
    caso: Optional[Caso] = None
    pct_csi: Optional[float] = None
    pct_buscado: bool = False
    buscador: Optional[dict] = None
    resultado: Optional[dict] = None
    controles: Dict[str, bool] = field(default_factory=dict)
    avisos: List[str] = field(default_factory=list)

    @property
    def fallas(self) -> List[str]:
        return [k for k, v in self.controles.items() if not v]

    @property
    def ok(self) -> bool:
        return self.resultado is not None and not self.fallas

    def _num(self, clave: str):
        return self.resultado[clave] if self.ok else None

    @property
    def tir(self):
        return self._num("tir_csi")

    @property
    def van(self):
        return self._num("van_csi")

    @property
    def payback(self):
        return self._num("payback_csi")


def correr(ent: EntradaFinanciera, pct_csi: Optional[float] = None) -> ResultadoFinanciero:
    out = ResultadoFinanciero(ent)
    if not ent.ok:
        out.avisos += ent.bloqueos
        return out
    p = ent.parametros
    caso = ent.caso
    if pct_csi is None:
        b = buscar_pct_minimo(caso)
        out.buscador, out.pct_buscado = b, True
        if b["existe"] and b["cumple_tope"]:
            pct_csi = b["pct"]
        else:
            pct_csi = p.pct_csi_tope
            out.avisos.append(f"No cierra: {b['mensaje']}. Se muestra con el tope {p.pct_csi_tope:.0%}")
    out.pct_csi = pct_csi
    out.caso = dataclasses.replace(caso, pct_csi=pct_csi)
    out.resultado, out.controles = correr_caso(out.caso, p.tipo_cambio)
    if out.fallas:
        out.avisos.append(f"Controles que fallan (no se muestran TIR, VAN ni payback): {', '.join(out.fallas)}")
    if out.resultado:
        out.avisos += out.resultado["alertas"]
    return out
