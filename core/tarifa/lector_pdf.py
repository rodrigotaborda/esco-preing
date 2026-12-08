"""Lee e-Facturas UTE en PDF (texto de `pdftotext -layout`).

Portado de ref/preing_esco/scripts/parse_facturas_ute.py (validado con 12 facturas GC3 reales).
El formato de Medianos Consumidores (MC) solo está probado con texto sintético armado a partir de
fotos: [A CONFIRMAR] con el primer PDF MC real.

Dos pasos: texto -> diccionario con lo impreso (parsear_texto) -> FacturaUTE (factura_desde_dict).
El diccionario usa los nombres del script original, así también se pueden cargar sus salidas JSON.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from core.tarifa.factura_ute import Concepto, FacturaUTE

TRAMOS_IMPRESOS = ("Punta", "Valle", "Llano")


def num(s: Optional[str]) -> Optional[float]:
    """Número con formato uruguayo: 1.234,56 -> 1234.56."""
    if s is None:
        return None
    s = s.strip().replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def extraer_texto(pdf: Path | str) -> str:
    exe = shutil.which("pdftotext")
    if exe is None:
        raise RuntimeError("Falta pdftotext (poppler) para leer PDFs")
    return subprocess.run([exe, "-layout", str(pdf), "-"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True).stdout


def _buscar(patron: str, texto: str, flags=re.S) -> Optional[str]:
    m = re.search(patron, texto, flags)
    return m.group(1).strip() if m else None


def codigo_tarifa(nombre: Optional[str], tension: Optional[str]) -> Optional[str]:
    """'Gran Consumidor' + '31,5 kV' -> GC3. Devuelve None si no la reconoce."""
    if not nombre:
        return None
    n = nombre.lower()
    familia = "GC" if "gran" in n else "MC" if "mediano" in n else None
    kv = num(_buscar(r"([\d,]+)\s*kV", tension or "", 0))
    if familia is None or kv is None:
        return None
    if kv < 1:
        nivel = 1
    elif kv < 30:
        nivel = 2
    else:
        nivel = 3
    return f"{familia}{nivel}"


def parsear_texto(texto: str, archivo: str = "") -> dict:
    """Datos impresos en una factura (un bloque de texto por factura)."""
    t = texto
    d = {"archivo": archivo}
    d["acuerdo"] = _buscar(r"Acuerdo de [Ss]ervicio:?\s*(\d{6,})", t)
    per = re.search(r"(\d{2}/\d{2}/\d{4})\s*a\s*(\d{2}/\d{2}/\d{4})", t)
    d["periodo_ini"], d["periodo_fin"] = (per.group(1), per.group(2)) if per else (None, None)
    d["tarifa"] = _buscar(r"Tarifa Aplicada\s+([A-Za-zÀ-ÿ ]+?)\s{2,}", t, 0)
    d["tension"] = _buscar(r"Tensi[oó]n\s+([\d,]+\s*kV[^\n]*?)\s{2,}", t, 0)
    m = re.search(r"(\d[\d.]*)\s*-\s*(\d[\d.]*)\s*\n[^\n]*Punta\s*[–-]\s*Llano", t)
    if m:
        d["pc_punta"], d["pc_llano"] = num(m.group(1)), num(m.group(2))
    else:
        pc = num(_buscar(r"Potencia Contratada \(kW\):\s*([\d.]+)", t, 0))
        d["pc_punta"], d["pc_llano"] = pc, pc
    mv = re.search(r"Potencia Contratada\s*\n\s*(\d[\d.]*)\s*\n[^\n]*Valle \(kW\)", t)
    d["pc_valle"] = num(mv.group(1)) if mv else d["pc_llano"]
    for clave, etiqueta in [("pmax_gral", r"Potencia\s+"), ("pmax_punta", r"Potencia Punta\s+"),
                            ("pmax_valle", r"Potencia Valle\s+"), ("pmax_llano", r"Potencia Llano\s+"),
                            ("kwh_punta", r"Energ[ií]a Punta\s+"), ("kwh_valle", r"Energ[ií]a Valle\s+"),
                            ("kwh_llano", r"Energ[ií]a Llano\s+"), ("kvarh_q1", r"Energ[ií]a Reactiva\s+"),
                            ("kvarh_q4", r"Energ[ií]a Reactiva Q4\s+")]:
        mm = re.search(etiqueta + r"([\d.,]+)\s+([\d.,]+)\s+([\d.,]+)\s+([\d.,]+)\s+Regular", t)
        d[clave] = num(mm.group(4)) if mm else None
    for tr in TRAMOS_IMPRESOS:
        mm = re.search(tr + r"\s+([\d.,]+)\s*kWh x \$([\d.,]+)\s+([\d.,]+)", t)
        d[f"precio_e_{tr.lower()}"] = num(mm.group(2)) if mm else None
        d[f"cargo_e_{tr.lower()}"] = num(mm.group(3)) if mm else None
    # Cargos de potencia: "Cargo por Potencia <tramo> 100,00 kW x $20,00  2.000,00" (MC) o
    # sin tramo, en orden Punta, Valle, Llano (GC, script original).
    con_tramo = re.findall(r"Potencia (Punta - Llano|Punta|Valle|Llano)\s+([\d.,]+)\s*kW x \$([\d.,]+)\s+([\d.,]+)", t)
    if con_tramo:
        for tr, kw, precio, imp in con_tramo:
            clave = tr.lower().replace(" - ", "_")
            d[f"kw_p_{clave}"], d[f"precio_p_{clave}"], d[f"cargo_p_{clave}"] = num(kw), num(precio), num(imp)
    else:
        for tr, (kw, precio, imp) in zip(("punta", "valle", "llano"),
                                         re.findall(r"([\d.,]+)\s*kW x \$([\d.,]+)\s+([\d.,]+)", t)[:3]):
            d[f"kw_p_{tr}"], d[f"precio_p_{tr}"], d[f"cargo_p_{tr}"] = num(kw), num(precio), num(imp)
    d["cargo_fijo"] = num(_buscar(r"CARGO FIJO\s+([\d.,]+)", t, 0))
    rea = re.findall(r"Potencia Reactiva (Punta - Llano|Punta|Valle|Llano)\s+(-?[\d,]+)%\s*x\s*\$([\d.,]+)\s+(-?[\d.,]+)", t)
    d["reactiva_k2_tramos"] = [(tr.lower().replace(" - ", "_"), num(k), num(base), num(imp)) for tr, k, base, imp in rea]
    k1 = re.search(r"Energ[ií]a Reactiva\s+(-?[\d,]+)%\s*x\s*\$([\d.,]+)\s+(-?[\d.,]+)", t)
    d["reactiva_k1"] = (num(k1.group(1)), num(k1.group(2)), num(k1.group(3))) if k1 else None
    d["total_conceptos_energ"] = num(_buscar(r"Total de Conceptos Energ[eé]ticos\s+([\d.,]+)", t, 0))
    d["fidelizacion"] = num(_buscar(r"Fideli[zs]aci[oó]n de Clientes\s+(-?[\d.,]+)", t, 0)) or 0.0
    d["iva"] = num(_buscar(r"IVA Tasa B[aá]sica 22%\s+([\d.,]+)", t, 0))
    d["total_mes"] = num(_buscar(r"TOTAL CARGOS DEL MES\s+([\d.,]+)", t, 0))
    return d


def _fecha(s: str) -> dt.date:
    return dt.datetime.strptime(s, "%d/%m/%Y").date()


def factura_desde_dict(d: dict, origen: str = "pdf", tarifa: Optional[str] = None) -> FacturaUTE:
    """Arma la FacturaUTE desde lo impreso. Acepta también el JSON del script original
    (reactiva sumada en 'ajuste_reactiva', 'reactiva_k_pct', 'reactiva_base_medida')."""
    codigo = tarifa or codigo_tarifa(d.get("tarifa"), d.get("tension"))
    if codigo is None:
        raise ValueError(f"No se reconoce la tarifa '{d.get('tarifa')}' / '{d.get('tension')}': indicarla a mano")
    mc1 = codigo == "MC1"
    if mc1:
        pc = {"punta_llano": d["pc_punta"], "valle": d["pc_valle"]}
        pmax = {"punta_llano": max(x for x in (d.get("pmax_punta"), d.get("pmax_llano"), d.get("pmax_punta_llano"))
                                   if x is not None),
                "valle": d.get("pmax_valle")}
        tramos_p = ("punta_llano", "valle")
    else:
        pc = {tr: d[f"pc_{tr}"] for tr in ("punta", "llano", "valle")}
        pmax = {tr: d.get(f"pmax_{tr}") for tr in ("punta", "llano", "valle")}
        tramos_p = ("punta", "llano", "valle")
    conceptos = {}
    if d.get("cargo_fijo") is not None:
        conceptos["cargo_fijo"] = Concepto(d["cargo_fijo"])
    for tr in tramos_p:
        if d.get(f"cargo_p_{tr}") is not None:
            kw = d.get(f"kw_p_{tr}")
            if kw is None and d.get(f"precio_p_{tr}"):
                kw = round(d[f"cargo_p_{tr}"] / d[f"precio_p_{tr}"], 2)
            conceptos[f"potencia_{tr}"] = Concepto(d[f"cargo_p_{tr}"], kw, d.get(f"precio_p_{tr}"))
    for tr in ("punta", "llano", "valle"):
        if d.get(f"cargo_e_{tr}") is not None:
            conceptos[f"energia_{tr}"] = Concepto(d[f"cargo_e_{tr}"], d.get(f"kwh_{tr}"), d.get(f"precio_e_{tr}"))
    if d.get("reactiva_k1"):
        k, base, imp = d["reactiva_k1"]
        conceptos["reactiva_k1"] = Concepto(imp, k, base)
    if d.get("reactiva_k2_tramos"):
        for tr, k, base, imp in d["reactiva_k2_tramos"]:
            conceptos[f"reactiva_k2_{tr}"] = Concepto(imp, k, base)
    elif d.get("reactiva_k_pct") is not None:
        conceptos["reactiva_k2"] = Concepto(round(d.get("ajuste_reactiva") or 0.0, 2), d["reactiva_k_pct"],
                                            d.get("reactiva_base_medida"))
    otros = {"fidelización de clientes": d["fidelizacion"]} if d.get("fidelizacion") else {}
    return FacturaUTE(
        id=f"{d.get('acuerdo') or ''}-{d['periodo_fin']}", cuenta=d.get("acuerdo") or "", tarifa=codigo,
        periodo_ini=_fecha(d["periodo_ini"]), periodo_fin=_fecha(d["periodo_fin"]),
        pc=pc, pmax=pmax, kwh={tr: d[f"kwh_{tr}"] for tr in ("punta", "llano", "valle") if d.get(f"kwh_{tr}") is not None},
        kvarh_q1=d.get("kvarh_q1"), kvarh_q4=d.get("kvarh_q4"), conceptos=conceptos,
        total_conceptos=d.get("total_conceptos_energ"), origen=origen, fuente=d.get("archivo", ""), otros=otros,
    )


def leer_pdf(pdf: Path | str, tarifa: Optional[str] = None) -> FacturaUTE:
    pdf = Path(pdf)
    return factura_desde_dict(parsear_texto(extraer_texto(pdf), pdf.name), "pdf", tarifa)
