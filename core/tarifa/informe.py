"""Tabla factura por factura (real contra reconstruida) en Markdown. Solo formatea, no calcula."""
from __future__ import annotations

from typing import Iterable, List, Optional

from core.tarifa.ahorro import AnalisisPotencia, AnalisisReactiva
from core.tarifa.reconstruccion import Reconstruccion


def _n(x: Optional[float], dec: int = 2) -> str:
    if x is None:
        return "-"
    return f"{x:,.{dec}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _cant(x: Optional[float]) -> str:
    return "-" if x is None else _n(x, 2 if x != int(x) else 0)


def resumen(recs: Iterable[Reconstruccion]) -> str:
    filas = ["| Factura | Período | Tarifa | Pliego | Total real | Total reconstruido | Diferencia | "
             "Suma impresa vs total | Cierra |",
             "|---|---|---|---|---:|---:|---:|---:|:---:|"]
    for r in recs:
        f = r.factura
        filas.append(f"| {f.id} | {f.periodo_ini:%d/%m/%Y} a {f.periodo_fin:%d/%m/%Y} | {f.tarifa} | {r.pliego} | "
                     f"{_n(r.total_real)} | {_n(r.total_reconstruido)} | {_n(r.diferencia_total)} | "
                     f"{_n(r.diferencia_suma_impresa)} | {'sí' if r.cierra else '**NO**'} |")
    return "\n".join(filas)


def detalle(r: Reconstruccion) -> str:
    f = r.factura
    out: List[str] = [f"### {f.id} ({f.tarifa}, {f.periodo_fin:%m/%Y}, origen: {f.origen})", "",
                      f"Pliego {r.pliego}. Reactiva: {r.regimen_reactiva}.", "",
                      "| Concepto | Cant. real | Precio real | Importe real | Cant. pliego | Precio pliego | "
                      "Importe reconstruido | Diferencia | Nota |",
                      "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for l in r.lineas:
        real = l.real
        out.append(f"| {l.concepto} | {_cant(real.cantidad) if real else '-'} | "
                   f"{_n(real.precio, 3) if real and real.precio is not None else '-'} | "
                   f"{_n(real.importe) if real else 'no impreso'} | {_cant(l.cantidad)} | "
                   f"{_n(l.precio, 3) if l.precio is not None else '-'} | {_n(l.importe)} | "
                   f"{_n(l.diferencia) if l.diferencia is not None else '**sin par**'} | {l.nota} |")
    out.append(f"| **Total conceptos** | | | {_n(r.total_real)} | | | {_n(r.total_reconstruido)} | "
               f"{_n(r.diferencia_total)} | impreso: {_n(f.total_conceptos)} |")
    if f.otros:
        out += ["", "Fuera de la reconstrucción (no son cargos del pliego): " +
                "; ".join(f"{k} {_n(v)}" for k, v in f.otros.items())]
    if r.avisos:
        out += [""] + [f"- Aviso: {a}" for a in r.avisos]
    return "\n".join(out)


def potencia_y_reactiva(a: AnalisisPotencia, rx: AnalisisReactiva) -> str:
    tramos = list(a.pc_actual)
    out = [f"### Cuenta {a.cuenta} ({a.tarifa}, {a.pliego})", "", f"- {a.motivo}", "",
           "| Tramo | PC actual | Máximos mensuales | Mediana | Máximo + 2% | Control: costo mínimo |",
           "|---|---:|---|---:|---:|---:|"]
    for tr in tramos:
        out.append(f"| {tr} | {_cant(a.pc_actual[tr])} | {' / '.join(_cant(x) for x in a.maximos[tr])} | "
                   f"{a.pc_mediana[tr]} | {a.pc_conservadora[tr]} | {a.pc_costo_minimo[tr]} |")
    out += ["", f"- Ahorro potencia (mediana): {_n(a.ahorro_mediana.valor, 0)} {a.ahorro_mediana.unidad} "
                f"[{a.ahorro_mediana.origen}, confianza {a.ahorro_mediana.confianza}]",
            f"- Ahorro potencia (conservadora): {_n(a.ahorro_conservadora.valor, 0)} {a.ahorro_conservadora.unidad}",
            f"- Ahorro reactiva: {_n(rx.ahorro.valor, 0)} {rx.ahorro.unidad} ({rx.ahorro.fuente})"]
    out += [f"- Aviso: {x}" for x in a.avisos]
    return "\n".join(out)
