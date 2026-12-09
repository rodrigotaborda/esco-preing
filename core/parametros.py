"""Lee config/parametros.yaml (fuente única de parámetros, R1) y los entrega al resto del núcleo.

Ningún módulo de core/ escribe el tipo de cambio, la tasa o el IVA: los pide acá.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

import yaml

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO_PARAMETROS = RAIZ / "config" / "parametros.yaml"

LECTURAS_R7 = ("literal", "homogenea_iva")


class ParametrosInvalidos(ValueError):
    """El archivo de parámetros tiene un valor faltante o fuera de rango."""


@dataclass(frozen=True)
class R7:
    capex_sobre_ahorro: float
    opex_sobre_ahorro: float
    rango_ahorro: Tuple[float, float]
    lectura_por_defecto: Optional[str]


@dataclass(frozen=True)
class Parametros:
    version: str
    tipo_cambio: float
    iva: float
    tasa_van: float
    plazo_anios: int
    plazo_sensibilidad: Tuple[int, ...]
    pct_csi_tope: float
    r7: R7

    @property
    def tir_objetivo(self) -> float:
        """TIR que busca el buscador de %CSI: la tasa del VAN (R9)."""
        return self.tasa_van


def _exigir(cond: bool, msg: str) -> None:
    if not cond:
        raise ParametrosInvalidos(msg)


def cargar(ruta: Path | str = ARCHIVO_PARAMETROS) -> Parametros:
    """Carga y valida los parámetros. Falla con un mensaje claro si algo no cierra."""
    with open(ruta, encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    requeridos = ("version", "tipo_cambio", "iva", "tasa_van", "plazo_anios", "plazo_sensibilidad",
                  "pct_csi_tope", "r7")
    faltan = [k for k in requeridos if k not in d]
    _exigir(not faltan, f"Faltan parámetros en {ruta}: {', '.join(faltan)}")

    r7d = d["r7"] or {}
    for k in ("capex_sobre_ahorro", "opex_sobre_ahorro", "rango_ahorro"):
        _exigir(k in r7d, f"Falta r7.{k} en {ruta}")
    lectura = r7d.get("lectura_por_defecto")
    _exigir(lectura is None or lectura in LECTURAS_R7,
            f"r7.lectura_por_defecto debe ser {LECTURAS_R7} o vacío; vino {lectura!r}")
    rango = tuple(float(x) for x in r7d["rango_ahorro"])
    _exigir(len(rango) == 2 and rango[0] < 0 < rango[1], "r7.rango_ahorro debe ser [negativo, positivo]")

    p = Parametros(
        version=str(d["version"]),
        tipo_cambio=float(d["tipo_cambio"]),
        iva=float(d["iva"]),
        tasa_van=float(d["tasa_van"]),
        plazo_anios=int(d["plazo_anios"]),
        plazo_sensibilidad=tuple(int(x) for x in d["plazo_sensibilidad"]),
        pct_csi_tope=float(d["pct_csi_tope"]),
        r7=R7(float(r7d["capex_sobre_ahorro"]), float(r7d["opex_sobre_ahorro"]), rango, lectura),
    )
    _exigir(p.tipo_cambio > 0, "tipo_cambio debe ser mayor que 0")
    _exigir(0 <= p.iva < 1, "iva debe estar entre 0 y 1")
    _exigir(0 < p.tasa_van < 1, "tasa_van debe estar entre 0 y 1")
    _exigir(1 <= p.plazo_anios <= 20, "plazo_anios debe estar entre 1 y 20")
    _exigir(p.plazo_anios in p.plazo_sensibilidad, "plazo_sensibilidad debe incluir plazo_anios")
    _exigir(0 < p.pct_csi_tope <= 1, "pct_csi_tope debe estar entre 0 y 1")
    _exigir(p.r7.capex_sobre_ahorro > 0 and 0 < p.r7.opex_sobre_ahorro < 1, "r7 fuera de rango")
    return p


def a_motor(p: Parametros, lectura_r7: Optional[str] = None, plazo: Optional[int] = None):
    """Arma los Parametros del motor ESCO con los valores de config/ (nunca con los valores por defecto del motor).

    lectura_r7: 'literal' o 'homogenea_iva'. Si no se pasa, se usa la del archivo; si tampoco está, da error:
    la lectura de R7 está [A CONFIRMAR] y no se elige en silencio.
    """
    from core.financiero._motor.esco_motor import Parametros as ParametrosMotor

    lectura = lectura_r7 or p.r7.lectura_por_defecto
    if lectura not in LECTURAS_R7:
        raise ParametrosInvalidos("Falta elegir la lectura de R7 ('literal' o 'homogenea_iva') [A CONFIRMAR]")
    literal = lectura == "literal"
    return ParametrosMotor(
        tc=p.tipo_cambio,
        iva=p.iva,
        tasa_descuento=p.tasa_van,
        plazo=plazo if plazo is not None else p.plazo_anios,
        tir_objetivo=p.tir_objetivo,
        pct_csi_max_objetivo=p.pct_csi_tope,
        r1c_capex_ahorro=p.r7.capex_sobre_ahorro,
        r1c_opex_ahorro=p.r7.opex_sobre_ahorro,
        r1c_rango_ahorro=p.r7.rango_ahorro,
        capex_ancla_con_iva=literal,
        opex_ancla_con_iva=literal,
    )
