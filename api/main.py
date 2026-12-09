"""API de la app (FastAPI). No calcula: recibe datos, llama a core/ y guarda en la base de sitios.

Correr:  .venv\\Scripts\\python.exe -m uvicorn api.main:app --port 8000
"""
from __future__ import annotations

import dataclasses
import re
from typing import Dict, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from api.db import Base
from core.carga import carga_vacia, evaluar_carga
from core.decision.config import cargar_decision
from core.exportes import textos_de, validar_textos
from core.exportes.excel import excel_bytes
from core.exportes.word import word_bytes
from core.linea_base.energeticos import cargar_energeticos
from core.linea_base.sitio import CAMPOS_SITIO, SEGMENTOS
from core.medidas.lector import CLASES, UNIDADES
from core.origen import CONFIANZAS, ORIGENES
from core.parametros import cargar as cargar_parametros
from core.resumen import desvio, resumen, versiones
from core.textos.validador import TextoProhibido

app = FastAPI(title="Pre-ingeniería ESCO", version="H6")
TIPOS_ARCHIVO = {"facturas_csv": "facturas_ute.csv", "consumos_csv": "consumos.csv", "otro": None}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def base() -> Base:
    return Base()


def _sitio(b: Base, sitio_id: int) -> dict:
    s = b.sitio(sitio_id)
    if s is None:
        raise HTTPException(404, f"No existe el sitio {sitio_id}")
    return s


def _estimacion(b: Base, eid: int) -> dict:
    e = b.estimacion(eid)
    if e is None:
        raise HTTPException(404, f"No existe la estimación {eid}")
    return e


class NuevoSitio(BaseModel):
    nombre: str


class Relevamiento(BaseModel):
    reales: Dict[str, float]          # medida -> ahorro real USD/año, misma base de IVA que la estimación
    fuente: str = "relevamiento in situ"


@app.get("/catalogo")
def catalogo():
    """Lo que la pantalla necesita para armar los formularios (sin datos de clientes)."""
    medidas = {}
    for tipo, cls in CLASES.items():
        medidas[tipo] = {"descripcion": (cls.__doc__ or "").strip().split("\n")[0],
                         "campos": [{"nombre": f.name, "unidad": UNIDADES.get(f.name, "")}
                                    for f in dataclasses.fields(cls) if f.name != "id"]}
    cfg = cargar_decision()
    pp = cargar_parametros()
    return {"campos_sitio": CAMPOS_SITIO, "segmentos": SEGMENTOS, "origenes": ORIGENES, "confianzas": CONFIANZAS,
            "energeticos": {k: e.nombre for k, e in cargar_energeticos().items()},
            "datos": {k: d["nombre"] for k, d in cfg["datos"].items() if k != "facturas_12"},
            "medidas": medidas, "tipos_archivo": list(TIPOS_ARCHIVO),
            "parametros": {"pct_csi_tope": pp.pct_csi_tope, "plazo_anios": pp.plazo_anios, "tasa_van": pp.tasa_van,
                           "version": pp.version}}


@app.get("/sitios")
def listar_sitios():
    return base().sitios()


@app.post("/sitios")
def crear_sitio(n: NuevoSitio):
    if not n.nombre.strip():
        raise HTTPException(422, "El sitio necesita un nombre")
    sid = base().crear_sitio(n.nombre.strip(), carga_vacia(n.nombre.strip()))
    return {"id": sid}


@app.get("/sitios/{sitio_id}")
def ver_sitio(sitio_id: int):
    return _sitio(base(), sitio_id)


@app.put("/sitios/{sitio_id}")
def guardar_sitio(sitio_id: int, carga: dict):
    b = base()
    _sitio(b, sitio_id)
    if not (carga.get("sitio") or {}).get("nombre"):
        raise HTTPException(422, "La carga necesita sitio.nombre")
    b.guardar_carga(sitio_id, carga)
    return {"ok": True}


@app.post("/sitios/{sitio_id}/archivos")
async def subir_archivo(sitio_id: int, tipo: str = Form(...), archivo: UploadFile = File(...)):
    """facturas_csv y consumos_csv quedan enganchados a la carga; 'otro' (PDF, Excel, fotos, planos)
    se guarda con el sitio para leerlo después."""
    b = base()
    s = _sitio(b, sitio_id)
    if tipo not in TIPOS_ARCHIVO:
        raise HTTPException(422, f"tipo debe ser uno de {list(TIPOS_ARCHIVO)}")
    nombre = TIPOS_ARCHIVO[tipo] or b.ruta_libre(sitio_id, "otros",
                                                 re.sub(r"[^\w.\- ]", "_", archivo.filename or "archivo"))
    destino = b.carpeta_sitio(sitio_id) / nombre
    destino.write_bytes(await archivo.read())
    b.agregar_archivo(sitio_id, archivo.filename or nombre, tipo, nombre)
    carga = s["carga"]
    if tipo == "facturas_csv":
        carga["facturas_ute"] = nombre
    elif tipo == "consumos_csv":
        carga["consumos"] = nombre
    b.guardar_carga(sitio_id, carga)
    return {"guardado": nombre}


@app.get("/sitios/{sitio_id}/archivos")
def listar_archivos(sitio_id: int):
    b = base()
    _sitio(b, sitio_id)
    return b.archivos(sitio_id)


@app.post("/sitios/{sitio_id}/evaluar")
def evaluar_sitio(sitio_id: int):
    """Corre todo con core/ y guarda la estimación con sus versiones."""
    b = base()
    s = _sitio(b, sitio_id)
    try:
        dec, lb = evaluar_carga(s["carga"], b.carpeta_sitio(sitio_id))
    except (ValueError, KeyError, FileNotFoundError) as e:
        raise HTTPException(422, f"No se pudo evaluar: {e}")
    res = resumen(dec, lb, {m.get("id"): m.get("cuenta") for m in s["carga"].get("medidas") or []})
    try:
        validar_textos(textos_de(res))        # R11: tampoco la pantalla muestra términos prohibidos
    except TextoProhibido as err:
        raise HTTPException(422, str(err))
    eid = b.guardar_estimacion(sitio_id, versiones(), s["carga"], res)
    b.archivar_planillas(sitio_id, eid, [s["carga"].get("facturas_ute"), s["carga"].get("consumos")])
    return {"estimacion_id": eid, "resultado": res}


@app.post("/estimaciones/{eid}/reproducir")
def reproducir(eid: int):
    """Vuelve a calcular una estimación con su carga y sus planillas archivadas y dice si da lo mismo.
    Si la configuración cambió desde entonces, puede no dar igual: lo dice versiones_actuales_iguales."""
    b = base()
    e = _estimacion(b, eid)
    try:
        dec, lb = evaluar_carga(e["carga"], b.carpeta_estimacion(e["sitio_id"], eid))
    except (ValueError, KeyError, FileNotFoundError) as err:
        raise HTTPException(422, f"No se pudo reproducir: {err}")
    res = resumen(dec, lb, {m.get("id"): m.get("cuenta") for m in e["carga"].get("medidas") or []})
    return {"igual": res == e["resultado"], "versiones_actuales_iguales": e["versiones"] == versiones()}


@app.get("/estimaciones")
def listar_estimaciones(sitio_id: Optional[int] = None):
    return base().estimaciones(sitio_id)


@app.get("/estimaciones/{eid}")
def ver_estimacion(eid: int):
    b = base()
    e = _estimacion(b, eid)
    e["relevamiento"] = b.relevamiento(eid)
    e["versiones_actuales_iguales"] = e["versiones"] == versiones()
    return e


@app.put("/estimaciones/{eid}/relevamiento")
def cargar_relevamiento(eid: int, r: Relevamiento):
    b = base()
    e = _estimacion(b, eid)
    ids = {m["id"] for m in e["resultado"]["medidas"]}
    desconocidas = set(r.reales) - ids
    if desconocidas:
        raise HTTPException(422, f"Medidas que no están en la estimación: {sorted(desconocidas)}")
    b.guardar_relevamiento(eid, r.reales, r.fuente)
    return {"ok": True}


@app.get("/estimaciones/{eid}/desvio")
def ver_desvio(eid: int):
    b = base()
    e = _estimacion(b, eid)
    return desvio(e["resultado"], b.relevamiento(eid))


def _exporte(eid: int, fn, extension: str, media: str):
    b = base()
    e = _estimacion(b, eid)
    try:
        datos = fn(e["resultado"], e["sitio"], e["fecha"], e["versiones"])
    except TextoProhibido as err:
        raise HTTPException(422, str(err))
    nombre = f"preingenieria_{re.sub(r'[^A-Za-z0-9]+', '_', e['sitio']).strip('_')}_{eid}.{extension}"
    (b.carpeta_sitio(e["sitio_id"]) / nombre).write_bytes(datos)
    return Response(datos, media_type=media, headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.get("/estimaciones/{eid}/excel")
def exportar_excel(eid: int):
    return _exporte(eid, excel_bytes, "xlsx", XLSX)


@app.get("/estimaciones/{eid}/word")
def exportar_word(eid: int):
    return _exporte(eid, word_bytes, "docx", DOCX)
