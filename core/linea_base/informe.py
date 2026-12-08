"""Línea base del sitio en Markdown. Solo formatea, no calcula."""
from __future__ import annotations

from core.origen import Dato
from core.linea_base import LineaBaseSitio


def _v(d: Dato, dec: int = 0) -> str:
    if d.falta:
        return f"{d.etiqueta} ({d.fuente})"
    txt = f"{d.valor:,.{dec}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{txt} {d.unidad} {d.etiqueta} conf. {d.confianza}"


def markdown(lb: LineaBaseSitio) -> str:
    s = lb.sitio
    out = [f"# Línea base: {s.nombre}", "", "## Datos del sitio", "", "| Dato | Valor | Fuente |", "|---|---|---|"]
    for clave, d in s.datos.items():
        out.append(f"| {clave} | {_v(d)} | {d.fuente if not d.falta else ''} |")
    out += ["", "## Consumos por energético", "",
            "| Energético | Cantidad anual | Importe anual | Período | Detalle |", "|---|---|---|---|---|"]
    for e in lb.energeticos.values():
        det = "; ".join(f"{k}: {v:,.0f}".replace(",", ".") for k, v in e.detalle.items())
        out.append(f"| {e.energetico.nombre} | {_v(e.cantidad)} | {_v(e.importe)} | {e.periodo} | {det} |")
    if lb.no_informados:
        out += ["", f"No informados (no se suponen en cero): {', '.join(lb.no_informados)}"]
    out += ["", "## Indicadores", "", "| Indicador | Valor |", "|---|---|"]
    for k, d in lb.indicadores.items():
        out.append(f"| {k} | {_v(d, 3 if d.unidad == 'fracción' else 1)} |")
    if lb.avisos:
        out += ["", "## Avisos", ""] + [f"- {a}" for a in lb.avisos]
    return "\n".join(out) + "\n"
