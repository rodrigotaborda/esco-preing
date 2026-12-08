"""Reconstrucción de una factura UTE contra el pliego vigente en su período.

Por cada concepto calcula cantidad facturable x precio del pliego (y K de reactiva por fórmula)
y lo compara con lo impreso. No ajusta nada: si no cierra al centésimo, la diferencia queda
listada por concepto.

Reglas de potencia (pliego, Medianos y Grandes Consumidores):
  potencia facturable = max(medida, mínimo x PC)   mínimo = 50% en MC1, 100% en el resto.
  excedente si medida > PC: 100% del precio por kW hasta PC + 30%, 300% por encima.
    No hay banda libre: se cobra desde el primer kW. [A CONFIRMAR: ninguna factura real con
    excedente validó todavía cómo se imprime.]
Precios: los del pliego vigente a la fecha de fin del período (la factura de dic-2025 a ene-2026
se cobra con el pliego 2026; verificado con facturas MC1 reales).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from core.tarifa import reactiva
from core.tarifa.factura_ute import Concepto, FacturaUTE
from core.tarifa.pliego import CARPETA_PLIEGOS, TRAMOS_ENERGIA, pliego_vigente, regla_reactiva, tarifa
from core.tarifa.reactiva import centesimos

TOLERANCIA = 0.005  # medio centésimo


@dataclass(frozen=True)
class Linea:
    concepto: str
    real: Optional[Concepto]
    cantidad: Optional[float]
    precio: Optional[float]
    importe: Optional[float]
    nota: str = ""

    @property
    def diferencia(self) -> Optional[float]:
        """Real menos reconstruido (None si falta uno de los dos)."""
        if self.real is None or self.importe is None:
            return None
        return round(self.real.importe - self.importe, 2)

    @property
    def diferencia_impresa(self) -> Optional[float]:
        """Cantidad x precio impresos contra el importe impreso (en reactiva: K% x base)."""
        r = self.real
        if r is None or r.cantidad is None or r.precio is None:
            return None
        if self.concepto.startswith("reactiva"):
            return round(r.importe - reactiva.importe(r.cantidad, r.precio), 2)
        return round(r.importe - centesimos(r.cantidad * r.precio), 2)

    @property
    def cierra(self) -> bool:
        d = self.diferencia
        return d is not None and abs(d) < TOLERANCIA


@dataclass
class Reconstruccion:
    factura: FacturaUTE
    pliego: str
    regimen_reactiva: str
    lineas: List[Linea]
    avisos: List[str] = field(default_factory=list)

    @property
    def total_real(self) -> float:
        return round(sum(l.real.importe for l in self.lineas if l.real is not None), 2)

    @property
    def total_reconstruido(self) -> float:
        return round(sum(l.importe for l in self.lineas if l.importe is not None), 2)

    @property
    def diferencia_total(self) -> float:
        return round(self.total_real - self.total_reconstruido, 2)

    @property
    def diferencia_suma_impresa(self) -> Optional[float]:
        """Suma de conceptos impresos contra el "Total de conceptos energéticos" impreso."""
        if self.factura.total_conceptos is None:
            return None
        return round(self.factura.total_conceptos - self.total_real, 2)

    @property
    def cierra(self) -> bool:
        suma = self.diferencia_suma_impresa
        return all(l.cierra for l in self.lineas) and (suma is None or abs(suma) < TOLERANCIA)

    def diferencias(self) -> Dict[str, Optional[float]]:
        """Conceptos que no cierran al centésimo, con su diferencia (real - reconstruido)."""
        return {l.concepto: l.diferencia for l in self.lineas if not l.cierra}


def _reconstruir_conceptos(f: FacturaUTE, p: dict, t: dict, avisos: List[str]) -> Dict[str, tuple]:
    """Concepto -> (cantidad, precio, importe, nota) según el pliego."""
    rec: Dict[str, tuple] = {"cargo_fijo": (None, None, t["fijo"], "")}
    ex = p["excedente"]
    for tr in t["tramos_potencia"]:
        precio = t["p"][tr]
        med, pc = f.pmax.get(tr), f.pc.get(tr)
        if med is None or pc is None:
            avisos.append(f"Falta potencia medida o contratada del tramo {tr}")
            continue
        minimo = t["minimo_facturable_pc"] * pc
        fact = max(med, minimo)
        nota = f"{t['minimo_facturable_pc']:.0%} de PC" if fact == minimo and med < minimo else "medida"
        rec[f"potencia_{tr}"] = (fact, precio, centesimos(fact * precio), nota)
        if med > pc:
            exceso = med - pc
            limite = ex["limite"] * pc
            imp = (min(exceso, limite) * precio * ex["recargo_hasta_limite"]
                   + max(0.0, exceso - limite) * precio * ex["recargo_sobre_limite"])
            rec[f"excedente_{tr}"] = (exceso, precio, centesimos(imp), "[A CONFIRMAR] forma de impresión")
    for tr in TRAMOS_ENERGIA:
        if tr in f.kwh:
            rec[f"energia_{tr}"] = (f.kwh[tr], t["e"][tr], centesimos(f.kwh[tr] * t["e"][tr]), "")

    regla = regla_reactiva(p, f.tarifa)
    try:
        r = reactiva.ratio_reactiva(regla, f.kwh_total, f.kvarh_q1, f.kvarh_q4)
    except ValueError as e:
        avisos.append(f"Reactiva no reconstruida: {e}")
        return rec
    k = reactiva.coeficientes(regla, r)
    if k.k1_pct is not None:
        base = rec.get("energia_punta", (None, None, 0.0))[2]
        rec["reactiva_k1"] = (k.k1_pct, base, reactiva.importe(k.k1_pct, base), f"Er/Ea = {r:.4f}")
    for tr in t["tramos_potencia"]:
        if tr in f.pmax:
            base = centesimos(f.pmax[tr] * t["p"][tr])
            rec[f"reactiva_k2_{tr}"] = (k.k2_pct, base, reactiva.importe(k.k2_pct, base), f"Er/Ea = {r:.4f}")
    return rec


def reconstruir(f: FacturaUTE, carpeta: Path | str = CARPETA_PLIEGOS) -> Reconstruccion:
    p = pliego_vigente(f.periodo_fin, carpeta)
    t = tarifa(p, f.tarifa)
    avisos: List[str] = []
    rec = _reconstruir_conceptos(f, p, t, avisos)

    # Si la fuente trae la reactiva K2 sumada (sin tramo), se compara contra la suma.
    if "reactiva_k2" in f.conceptos:
        partes = [k for k in rec if k.startswith("reactiva_k2_")]
        if partes:
            pct = rec[partes[0]][0]
            rec["reactiva_k2"] = (pct, round(sum(rec[k][1] for k in partes), 2),
                                  round(sum(rec[k][2] for k in partes), 2), "suma de tramos")
            for k in partes:
                del rec[k]

    lineas = []
    for concepto, (cant, precio, imp, nota) in rec.items():
        lineas.append(Linea(concepto, f.conceptos.get(concepto), cant, precio, imp, nota))
    for concepto, real in f.conceptos.items():
        if concepto not in rec:
            lineas.append(Linea(concepto, real, None, None, None, "impreso, sin regla en el pliego cargado"))

    avisos.extend(fuera_de_rango(f.pc, t, f.tarifa))
    return Reconstruccion(factura=f, pliego=p["_archivo"], regimen_reactiva=regla_reactiva(p, f.tarifa)["regimen"],
                          lineas=lineas, avisos=avisos)


_CONDICIONES = (("_mayor_o_igual_a", lambda v, l: v >= l), ("_mayor_a", lambda v, l: v > l),
                ("_menor_a", lambda v, l: v < l))


def fuera_de_rango(pc: Dict[str, float], t: dict, nombre: str) -> List[str]:
    """Avisos si la potencia contratada no cumple los límites de la tarifa (pliego, sección 2)."""
    avisos = []
    for clave, limite in t.get("limites_pc", {}).items():
        for sufijo, cumple in _CONDICIONES:
            if clave.endswith(sufijo):
                tramo = clave[: -len(sufijo)]
                if tramo in pc and not cumple(pc[tramo], limite):
                    avisos.append(f"PC {tramo} = {pc[tramo]:g} kW fuera del rango de {nombre} "
                                  f"({sufijo[1:].replace('_', ' ')} {limite:g} kW)")
                break
    return avisos
