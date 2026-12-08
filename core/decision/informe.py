"""Decisión en Markdown: semáforo, nivel, rango por medida y datos faltantes. Solo formatea."""
from __future__ import annotations

from typing import Optional

from core.decision.evaluacion import Decision


def _n(x: Optional[float]) -> str:
    return "[A CONFIRMAR]" if x is None else f"{x:,.0f}".replace(",", ".")


def _pct(x: Optional[float]) -> str:
    return "-" if x is None else f"{x:.0%}"


def _pct_o(x: Optional[float]) -> str:
    return "-" if x is None else f"{x:.1%}"


def _financiero(d: Decision) -> list:
    f = d.financiero
    if f is None:
        return []
    out = ["", "## Financiero (motor ESCO)", ""]
    if not f.entrada.ok:
        return out + ["Sin financiero:"] + [f"- {b}" for b in f.entrada.bloqueos]
    origen = "buscado (TIR objetivo, tope 70%)" if f.pct_buscado else "dato"
    out += [f"%CSI {_pct_o(f.pct_csi)} ({origen}). Plazo {f.caso.params.plazo} años. "
            f"Cliente {'recupera' if f.caso.cliente_recupera_iva else 'no recupera'} IVA.", ""]
    if f.ok:
        out += [f"- TIR CSI: {_pct_o(f.tir)}", f"- VAN CSI (tasa {f.caso.params.tasa_descuento:.0%}): {_n(f.van)} USD",
                f"- Payback CSI: {'no recupera' if f.payback is None else f'{f.payback:.1f} años'}".replace(".", ",")]
    out += ["", "| Control | Resultado |", "|---|---|"] + [f"| {k} | {'OK' if v else 'FALLA'} |"
                                                         for k, v in f.controles.items()]
    if f.entrada.excluidas:
        out += ["", "Medidas que no entran al financiero:"] + [f"- {k}: {v}" for k, v in f.entrada.excluidas.items()]
    if f.entrada.supuestos:
        out += ["", "Supuestos:"] + [f"- {x}" for x in f.entrada.supuestos]
    if f.avisos:
        out += ["", "Avisos del motor:"] + [f"- {x}" for x in f.avisos]
    if d.sensibilidad:
        out += ["", "### Sensibilidad", "", "| Escenario | Caso | TIR CSI | VAN CSI | Payback | ¿Cliente peor? |",
                "|---|---|---:|---:|---:|---|"]
        for e in d.sensibilidad:
            if e.ok:
                pb = "-" if e.payback is None else f"{e.payback:.1f}".replace(".", ",")
                cifras = f"{_pct_o(e.tir)} | {_n(e.van)} | {pb}"
            else:
                cifras = f"no se muestra (falla {', '.join(x.split(' ')[0] for x in e.fallas)}) | | "
            peor = "-" if e.cliente_peor is None else ("sí" if e.cliente_peor else "no")
            out.append(f"| {e.grupo} | {e.nombre} | {cifras} | {peor} |")
    return out


def markdown(d: Decision, titulo: str = "Decisión de relevar") -> str:
    s, p = d.semaforo, d.paquete
    out = [f"# {titulo}", "",
           f"**Semáforo: {s.color.upper()}** - {s.accion}", "",
           f"Nivel de información: {d.nivel or 'no llega a N1 (faltan las 12 facturas)'}. "
           f"Ahorro en USD/año {p.base_iva}. Configuración {d.version}.", "",
           "## Criterios", "", "| Criterio | Resultado | Detalle | Fuente |", "|---|---|---|---|"]
    for c in s.criterios:
        out.append(f"| {c.nombre} | {c.color or '-'} | {c.detalle} | {c.fuente} |")
    out += ["", "## Ahorro por medida (regla de certeza v1)", "",
            "| Medida | Tipo de estimación | Mínimo | Esperado | Máximo |", "|---|---|---:|---:|---:|"]
    for r in d.rangos.values():
        out.append(f"| {r.id} | {r.tipo} | {_n(r.minimo.valor)} | {_n(r.esperado.valor)} | {_n(r.maximo.valor)} |")
    out.append(f"| **Paquete** | | {_n(d.ahorro_min.valor)} | {_n(p.ahorro.valor)} | {_n(d.ahorro_max.valor)} |")
    sin_rango = [r for r in d.rangos.values() if not r.definido]
    if sin_rango:
        out += ["", "Sin rango: " + "; ".join(r.minimo.fuente for r in sin_rango)]
    out += ["", "## Datos faltantes (en orden)", "",
            "| # | Dato | Sube a | Medidas | Ahorro afectado | Esfuerzo |", "|---:|---|---|---|---:|---|"]
    for i, f in enumerate(d.faltantes, 1):
        out.append(f"| {i} | {f.nombre} | {f.sube_a or '-'} | {', '.join(f.medidas) or '-'} | "
                   f"{_n(f.ahorro_usd)} | {f.esfuerzo} |")
    out += _financiero(d)
    if d.fichas_incompletas:
        out += ["", "## Fichas incompletas (no se cotizan)", ""]
        out += [f"- {k}: faltan {', '.join(v)}" for k, v in d.fichas_incompletas.items()]
    if s.avisos:
        out += ["", "## Avisos", ""] + [f"- {a}" for a in s.avisos]
    return "\n".join(out) + "\n"
