"""Paquete de medidas en Markdown y comparación contra una planilla de referencia. Solo formatea y resta."""
from __future__ import annotations

from typing import Dict, List, Optional

from core.medidas.paquete import ResultadoPaquete


def _n(x: Optional[float]) -> str:
    return "[A CONFIRMAR]" if x is None else f"{x:,.0f}".replace(",", ".")


def comparar(r: ResultadoPaquete, referencia: Dict[str, dict]) -> List[dict]:
    """Filas medida por medida (y fijos y total): planilla, app y diferencia (app - planilla)."""
    filas = []
    for l in r.lineas:
        f = l.resultado.ficha
        ref = referencia.get(f.id, {})
        app = {"capex": f.capex.valor, "opex": f.opex.valor, "ahorro": l.ahorro_usd.valor if l.cuenta else 0.0}
        filas.append({"id": f.id, "planilla": ref, "app": app,
                      "notas": list(l.resultado.notas) + ([l.motivo] if l.motivo and l.motivo.lower()
                                                            not in [n.lower() for n in l.resultado.notas] else [])})
    fijos = {"capex": sum(c.capex.valor or 0 for c in r.costos_fijos),
             "opex": sum(c.opex.valor or 0 for c in r.costos_fijos), "ahorro": 0.0}
    filas.append({"id": "fijos", "planilla": referencia.get("fijos", {}), "app": fijos,
                  "notas": [c.nombre for c in r.costos_fijos]})
    filas.append({"id": "total", "planilla": referencia.get("total", {}),
                  "app": {"capex": r.capex.valor, "opex": r.opex.valor, "ahorro": r.ahorro.valor}, "notas": []})
    for fila in filas:
        fila["dif"] = {k: (None if fila["app"].get(k) is None or k not in fila["planilla"]
                           else fila["app"][k] - fila["planilla"][k]) for k in ("capex", "opex", "ahorro")}
    return filas


def markdown(r: ResultadoPaquete, referencia: Optional[Dict[str, dict]] = None, titulo: str = "Paquete de medidas") -> str:
    out = [f"# {titulo}", "", f"Ahorro en USD/año {r.base_iva}. CAPEX y OPEX en USD sin IVA.", ""]
    if referencia:
        out += ["| Medida | CAPEX planilla | CAPEX app | OPEX planilla | OPEX app | Ahorro planilla | Ahorro app | Dif. ahorro |",
                "|---|---:|---:|---:|---:|---:|---:|---:|"]
        filas = comparar(r, referencia)
        for f in filas:
            p, a, d = f["planilla"], f["app"], f["dif"]
            out.append(f"| {f['id']} | {_n(p.get('capex'))} | {_n(a['capex'])} | {_n(p.get('opex'))} | {_n(a['opex'])} | "
                       f"{_n(p.get('ahorro'))} | {_n(a['ahorro'])} | {_n(d['ahorro'])} |")
        out += ["", "## Cómo calculó la app cada medida", ""]
        for f in filas:
            if f["notas"]:
                out += [f"**{f['id']}**", ""] + [f"- {n}" for n in f["notas"]] + [""]
    else:
        out += ["| Medida | CAPEX | OPEX | Ahorro | Cuenta |", "|---|---:|---:|---:|---|"]
        for l in r.lineas:
            f = l.resultado.ficha
            out.append(f"| {f.id} | {_n(f.capex.valor)} | {_n(f.opex.valor)} | {_n(l.ahorro_usd.valor)} | "
                       f"{'sí' if l.cuenta else l.motivo} |")
        out.append(f"| **Total** | {_n(r.capex.valor)} | {_n(r.opex.valor)} | {_n(r.ahorro.valor)} | |")
    out += ["", f"Rango del ahorro: mínimo {_n(r.ahorro_min.valor)} / máximo {_n(r.ahorro_max.valor)} USD/año"
            + (f" ({r.ahorro_min.fuente})" if r.ahorro_min.falta else "")]
    if r.no_cotizables:
        out.append(f"No se cotizan (ficha incompleta): {', '.join(r.no_cotizables)}")
    if r.avisos:
        out += ["", "## Avisos", ""] + [f"- {a}" for a in r.avisos]
    return "\n".join(out) + "\n"
