"""Carga de un sitio en un solo documento (lo que la app guarda por sitio) y su evaluación completa.

carga = {
  "sitio": {nombre, segmento, iva_aplica, datos: {campo: <dato> | null}, horarios, no_usa},
  "fecha_pliego": "AAAA-MM-DD", "tarifa_ute": "GC2" | null,
  "facturas_ute": "facturas.csv" | null, "facturas_origen": "pdf" | "foto transcripta" | "manual",
  "consumos": "consumos.csv" | null,
  "datos_presentes": [...], "medidas": [...], "costos_fijos": [...],
  "financiero": {pct_csi, anio_inicio, plazo, pct_iva_incluido, gasto_base} | null
}
<dato> = {valor, origen, confianza, fuente}; "no sé" = valor null (queda [A CONFIRMAR]).
Las planillas (facturas, consumos) se buscan en la carpeta del sitio. Todo número sale de core/.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple

from core.parametros import Parametros, cargar
from core.linea_base import LineaBaseSitio, calcular_linea_base
from core.linea_base.lectores import sitio_desde_dict
from core.medidas.lector import paquete_desde_dict
from core.financiero.entrada import gasto_base_usd
from core.financiero.lector import opciones_financiero
from core.decision.evaluacion import Decision, evaluar


CLAVES_FINANCIERO = {"pct_csi", "anio_inicio", "plazo", "pct_iva_incluido", "lectura_r7", "gasto_base"}


def carga_vacia(nombre: str) -> dict:
    return {"sitio": {"nombre": nombre, "segmento": None, "iva_aplica": None, "datos": {}, "horarios": [],
                      "no_usa": []},
            "fecha_pliego": None, "tarifa_ute": None, "facturas_ute": None, "facturas_origen": "manual",
            "consumos": None, "datos_presentes": [], "medidas": [], "costos_fijos": [], "financiero": None}


def evaluar_carga(carga: dict, carpeta: Path | str, parametros: Optional[Parametros] = None
                  ) -> Tuple[Decision, LineaBaseSitio]:
    p = parametros or cargar()
    carpeta = Path(carpeta)
    if not carga.get("fecha_pliego"):
        raise ValueError("Falta la fecha del pliego con que se valoriza (fecha_pliego)")
    sitio_d = dict(carga["sitio"])
    sitio_d["datos"] = {k: v for k, v in (sitio_d.get("datos") or {}).items() if v and v.get("valor") is not None}
    sitio_d["consumos"] = carga.get("consumos")
    sitio_d["facturas_ute"] = carga.get("facturas_ute")
    sitio, registros = sitio_desde_dict(sitio_d, carpeta, sitio_d["nombre"])
    lb = calcular_linea_base(sitio, registros, p.tipo_cambio)

    paquete_d = {k: carga.get(k) for k in ("fecha_pliego", "tarifa_ute", "facturas_ute", "facturas_origen")}
    paquete_d.update(iva_aplica=sitio.iva_aplica, medidas=carga.get("medidas") or [],
                     costos_fijos=carga.get("costos_fijos") or [])
    medidas, ctx, fijos, _ = paquete_desde_dict(paquete_d, carpeta, p)
    fin = None
    if carga.get("financiero") is not None:
        f = dict(carga["financiero"])
        malas = sorted(set(f) - CLAVES_FINANCIERO)
        if malas:
            raise ValueError(f"claves desconocidas en financiero: {', '.join(malas)}. "
                             f"Valen: {', '.join(sorted(CLAVES_FINANCIERO))}")
        if f.get("gasto_base"):
            fin = opciones_financiero({"financiero": f}, p)
        else:
            fin = {k: v for k, v in f.items() if v is not None and k != "gasto_base"}
            fin["gasto_base"] = gasto_base_usd(lb, p)
    dec = evaluar(medidas, ctx, fijos, carga.get("datos_presentes") or [], financiero=fin)
    return dec, lb
