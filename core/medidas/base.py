"""Piezas comunes de las medidas: contexto del sitio, interacciones entre medidas y resultado.

Unidades: el ahorro de cada medida va en $ por año SIN IVA (como el pliego). El IVA se agrega una
sola vez, en el paquete, según R5. CAPEX y OPEX van en USD sin IVA, como vienen las cotizaciones.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import yaml

from core.origen import CONFIANZAS, Dato
from core.parametros import RAIZ, Parametros
from core.tarifa.factura_ute import FacturaUTE
from core.tarifa.pliego import pliego_vigente, tarifa
from core.medidas.ficha import Ficha

ARCHIVO_MEDIDAS = RAIZ / "config" / "medidas.yaml"
TRAMOS = ("punta", "llano", "valle")


def cargar_config(ruta: Path | str = ARCHIVO_MEDIDAS) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return yaml.safe_load(f)


def dato_config(d: dict, unidad: str) -> Dato:
    if d is None or d.get("valor") is None:
        return Dato.a_confirmar(unidad, "sin valor en config/medidas.yaml")
    return Dato(float(d["valor"]), unidad, d["origen"], d["confianza"], d.get("fuente", ""))


def peor(*datos: Dato) -> str:
    return max((d.confianza for d in datos), key=CONFIANZAS.index)


@dataclass
class Contexto:
    fecha: dt.date                    # fecha del pliego con que se valoriza
    parametros: Parametros
    iva_aplica: Optional[bool]        # True: el cliente no recupera IVA -> ahorro con IVA (R5)
    tarifa_ute: Optional[str] = None
    facturas: Sequence[FacturaUTE] = ()
    config: dict = field(default_factory=cargar_config)

    @property
    def pliego(self) -> dict:
        return pliego_vigente(self.fecha)

    def precio_energia(self, tramo: str) -> Dato:
        if not self.tarifa_ute:
            return Dato.a_confirmar("$/kWh", "falta la tarifa UTE del sitio")
        p = self.pliego
        return Dato(tarifa(p, self.tarifa_ute)["e"][tramo], "$/kWh", "externo", "alta",
                    f"{p['_archivo']}, {self.tarifa_ute}, energía {tramo}")

    def precio_ponderado(self, horas: Dict[str, float]) -> Dato:
        """Precio medio de la energía según las horas de uso en cada tramo."""
        total = sum(horas.get(t, 0) for t in TRAMOS)
        if not self.tarifa_ute or not total:
            return Dato.a_confirmar("$/kWh", "falta la tarifa UTE o las horas de uso")
        e = tarifa(self.pliego, self.tarifa_ute)["e"]
        valor = sum(horas.get(t, 0) * e[t] for t in TRAMOS) / total
        return Dato(valor, "$/kWh", "calculado", "alta",
                    f"{self.pliego['_archivo']}, {self.tarifa_ute}, ponderado por horas {horas}")


def misma_cuenta(a: Optional[str], b: Optional[str]) -> bool:
    """Igual como texto, o igual sin los ceros iniciales (cuenta escrita como número)."""
    return a is not None and b is not None and (a == b or a.lstrip("0") == b.lstrip("0"))


@dataclass
class Interacciones:
    """Lo que unas medidas le cambian a otras (se acumula en el orden del paquete)."""
    kw_adicional: Dict[str, float] = field(default_factory=dict)      # potencia nueva por tramo horario
    kwh_adicional: Dict[str, float] = field(default_factory=dict)     # consumo eléctrico nuevo por año
    kwh_generado: Dict[str, float] = field(default_factory=dict)      # generación propia por año (FV)
    # (id de la medida, cuenta UTE a la que se conecta o None, kW, kWh generados): para sitios con varias cuentas
    aportes: List[tuple] = field(default_factory=list)

    def para_cuenta(self, cuenta: Optional[str], cuentas_sitio, que: str) -> Tuple[Dict[str, float], List[str]]:
        """kW ('kw') o kWh generados ('gen') que le tocan a una cuenta, y las medidas cuya cuenta falta.
        cuenta None (medida de todo el sitio) o sitio con una sola cuenta: se aplica todo."""
        idx = 2 if que == "kw" else 3
        if not self.aportes:          # armadas a mano, sin el origen de cada aporte: valen para todo el sitio
            return dict(self.kw_adicional if que == "kw" else self.kwh_generado), []
        total: Dict[str, float] = {}
        falta: List[str] = []
        una_sola = len(set(cuentas_sitio)) <= 1
        for mid, c, *valores in self.aportes:
            v = valores[idx - 2]
            if not any(v.values()):
                continue
            if cuenta is None or misma_cuenta(c, cuenta) or (c is None and una_sola):
                for t, x in v.items():
                    total[t] = total.get(t, 0.0) + x
            elif c is None:
                falta.append(mid)
        return total, falta

    def sumar(self, r: "Resultado") -> None:
        if r.kw_adicional or r.kwh_generado:
            self.aportes.append((r.ficha.id, r.cuenta_ute, dict(r.kw_adicional), dict(r.kwh_generado)))
        for destino, origen in ((self.kw_adicional, r.kw_adicional), (self.kwh_adicional, r.kwh_adicional),
                                (self.kwh_generado, r.kwh_generado)):
            for t, v in origen.items():
                destino[t] = destino.get(t, 0.0) + v


@dataclass
class Resultado:
    ficha: Ficha
    ahorro: Dato                       # $/año sin IVA, gravado con IVA
    ahorro_no_gravado: Dato = field(default_factory=lambda: Dato(0.0, "$/año", "calculado", "alta"))
    ahorro_min: Optional[Dato] = None  # $/año sin IVA (gravado + no gravado); None = [A CONFIRMAR]
    ahorro_max: Optional[Dato] = None
    kw_adicional: Dict[str, float] = field(default_factory=dict)
    kwh_adicional: Dict[str, float] = field(default_factory=dict)
    kwh_generado: Dict[str, float] = field(default_factory=dict)
    recurrente: bool = True
    grupo_no_suma: Optional[str] = None
    notas: List[str] = field(default_factory=list)
    cuenta_ute: Optional[str] = None   # tarifarias: cuenta de las facturas usadas; físicas: cuenta a la que se conectan
    falta_cuenta_de: List[str] = field(default_factory=list)   # medidas que interactúan y no se sabe su cuenta

    @property
    def ahorro_total(self) -> Dato:
        """Gravado + no gravado, $/año sin IVA."""
        a, b = self.ahorro, self.ahorro_no_gravado
        if a.falta or b.falta:
            return Dato.a_confirmar("$/año", a.fuente if a.falta else b.fuente)
        return Dato(a.valor + b.valor, "$/año", "calculado", peor(a, b), self.ficha.id)


class Medida:
    """Base de todas las medidas. fase: 1 físicas, 2 potencia, 3 reactiva (orden de las interacciones).
    estimacion: cómo se estima el ahorro, para la regla de certeza v1 (core/decision/certeza.py)."""
    clave = ""
    fase = 1
    estimacion = "fisica_datos"

    def calcular(self, ctx: Contexto, inter: Interacciones) -> Resultado:
        raise NotImplementedError
