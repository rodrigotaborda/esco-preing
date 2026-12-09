"""Lee un sitio desde YAML (datos generales) y sus consumos desde CSV y facturas UTE.

sitio.yaml:
  nombre, segmento, iva_aplica (true/false/null)
  datos: {superficie_m2: {valor, origen, confianza, fuente}, ...}   lo que falta, no se pone
  horarios: [{area, texto, origen, confianza, fuente}]
  no_usa: [supergas, ...]
  consumos: consumos.csv          (opcional, ruta relativa al yaml)
  facturas_ute: facturas.csv      (opcional, planilla de core/tarifa/lector_csv.py)

consumos.csv: suministro, energetico, periodo_ini, periodo_fin (AAAA-MM-DD), cantidad, importe,
              con_iva (si/no/vacío), origen, confianza, fuente. Vacío es "no informado", nunca cero.
"""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path
from typing import List, Tuple

import yaml

from core.origen import Dato
from core.linea_base.consumos import RegistroConsumo, registros_desde_facturas_ute
from core.linea_base.sitio import CAMPOS_SITIO, Horario, Sitio
from core.tarifa.lector_csv import leer_facturas_csv


def _num(s):
    s = (s or "").strip()
    return float(s) if s else None


def leer_consumos_csv(ruta: Path | str) -> List[RegistroConsumo]:
    iva = {"si": True, "sí": True, "no": False, "": None}
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        return [RegistroConsumo(
            suministro=r["suministro"].strip(), energetico=r["energetico"].strip(),
            periodo_ini=dt.date.fromisoformat(r["periodo_ini"]), periodo_fin=dt.date.fromisoformat(r["periodo_fin"]),
            cantidad=_num(r.get("cantidad")), importe=_num(r.get("importe")),
            con_iva=iva[(r.get("con_iva") or "").strip().lower()], origen=r["origen"].strip(),
            confianza=r["confianza"].strip(), fuente=(r.get("fuente") or "").strip(),
        ) for r in csv.DictReader(f)]


def leer_sitio(ruta: Path | str) -> Tuple[Sitio, List[RegistroConsumo]]:
    ruta = Path(ruta)
    return sitio_desde_dict(yaml.safe_load(ruta.read_text(encoding="utf-8")), ruta.parent, ruta.name)


def sitio_desde_dict(d: dict, carpeta: Path | str, nombre_origen: str = "sitio") -> Tuple[Sitio, List[RegistroConsumo]]:
    """Igual que leer_sitio, con el contenido ya leído; las planillas se buscan en 'carpeta'."""
    carpeta = Path(carpeta)
    datos = {}
    for clave, v in (d.get("datos") or {}).items():
        if clave not in CAMPOS_SITIO:
            raise ValueError(f"{nombre_origen}: dato de sitio desconocido '{clave}'")
        if v is None or v.get("valor") is None:
            continue   # queda [A CONFIRMAR]
        datos[clave] = Dato(float(v["valor"]), CAMPOS_SITIO[clave], v["origen"], v["confianza"], v.get("fuente", ""))
    sitio = Sitio(nombre=d["nombre"], segmento=d.get("segmento"), iva_aplica=d.get("iva_aplica"), datos=datos,
                  horarios=[Horario(**h) for h in d.get("horarios") or []], no_usa=list(d.get("no_usa") or []))
    registros: List[RegistroConsumo] = []
    if d.get("consumos"):
        registros += leer_consumos_csv(carpeta / d["consumos"])
    if d.get("facturas_ute"):
        registros += registros_desde_facturas_ute(leer_facturas_csv(carpeta / d["facturas_ute"]))
    return sitio, registros
