"""Decisión en Markdown: semáforo, nivel, rango por medida y datos faltantes. Solo formatea."""
from __future__ import annotations

from typing import Optional

from core.decision.evaluacion import Decision


def _n(x: Optional[float]) -> str:
    return "[A CONFIRMAR]" if x is None else f"{x:,.0f}".replace(",", ".")


def _pct(x: Optional[float]) -> str:
    return "-" if x is None else f"{x:.0%}"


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
    if d.fichas_incompletas:
        out += ["", "## Fichas incompletas (no se cotizan)", ""]
        out += [f"- {k}: faltan {', '.join(v)}" for k, v in d.fichas_incompletas.items()]
    if s.avisos:
        out += ["", "## Avisos", ""] + [f"- {a}" for a in s.avisos]
    return "\n".join(out) + "\n"
