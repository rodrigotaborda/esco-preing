"""Base de sitios en SQLite. Vive en datos_locales/app/ (nunca se sube a GitHub, regla 15).

Tablas:
  sitios          id, nombre, creado, actualizado, carga (JSON: ver core/carga.py)
  archivos        id, sitio_id, nombre, tipo, ruta, subido
  estimaciones    id, sitio_id, fecha, versiones (JSON), carga (JSON), resultado (JSON)
  relevamientos   estimacion_id, medida_id, ahorro_real_usd, fuente, fecha
Cada estimación guarda la carga, las versiones con que se hizo y una copia de las planillas que usó
(sitios/<id>/estimaciones/<eid>/): se puede reproducir aunque después se suba otro CSV.
Los archivos "otro" van a sitios/<id>/otros/ y nunca pisan las planillas ni a otro archivo.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sqlite3
from pathlib import Path
from typing import List, Optional

from core.parametros import RAIZ

ESQUEMA = """
CREATE TABLE IF NOT EXISTS sitios (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, creado TEXT, actualizado TEXT,
                                   carga TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS archivos (id INTEGER PRIMARY KEY, sitio_id INTEGER NOT NULL REFERENCES sitios(id),
                                     nombre TEXT, tipo TEXT, ruta TEXT, subido TEXT);
CREATE TABLE IF NOT EXISTS estimaciones (id INTEGER PRIMARY KEY, sitio_id INTEGER NOT NULL REFERENCES sitios(id),
                                         fecha TEXT, versiones TEXT, carga TEXT, resultado TEXT);
CREATE TABLE IF NOT EXISTS relevamientos (estimacion_id INTEGER NOT NULL REFERENCES estimaciones(id),
                                          medida_id TEXT NOT NULL, ahorro_real_usd REAL NOT NULL, fuente TEXT,
                                          fecha TEXT, PRIMARY KEY (estimacion_id, medida_id));
"""


def carpeta_datos() -> Path:
    return Path(os.environ.get("ESCO_DATOS", RAIZ / "datos_locales" / "app"))


def ahora() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class Base:
    def __init__(self, carpeta: Optional[Path] = None):
        self.carpeta = Path(carpeta or carpeta_datos())
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.archivo = self.carpeta / "esco.db"
        with self._con() as c:
            c.executescript(ESQUEMA)

    def _con(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.archivo)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def carpeta_sitio(self, sitio_id: int) -> Path:
        p = self.carpeta / "sitios" / str(sitio_id)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def ruta_libre(self, sitio_id: int, subcarpeta: str, nombre: str) -> str:
        """Ruta relativa a la carpeta del sitio que no pisa nada (nombre, nombre_2, nombre_3, ...)."""
        base = self.carpeta_sitio(sitio_id) / subcarpeta
        base.mkdir(parents=True, exist_ok=True)
        stem, suf = Path(nombre).stem, Path(nombre).suffix
        candidato, i = nombre, 1
        while (base / candidato).exists():
            i += 1
            candidato = f"{stem}_{i}{suf}"
        return f"{subcarpeta}/{candidato}"

    def carpeta_estimacion(self, sitio_id: int, eid: int) -> Path:
        return self.carpeta_sitio(sitio_id) / "estimaciones" / str(eid)

    def archivar_planillas(self, sitio_id: int, eid: int, nombres) -> None:
        """Copia las planillas que usó la estimación, para reproducirla tal cual."""
        destino = self.carpeta_estimacion(sitio_id, eid)
        destino.mkdir(parents=True, exist_ok=True)
        for n in nombres:
            if n and (self.carpeta_sitio(sitio_id) / n).exists():
                shutil.copy2(self.carpeta_sitio(sitio_id) / n, destino / n)

    # ---- sitios
    def crear_sitio(self, nombre: str, carga: dict) -> int:
        with self._con() as c:
            cur = c.execute("INSERT INTO sitios (nombre, creado, actualizado, carga) VALUES (?, ?, ?, ?)",
                            (nombre, ahora(), ahora(), json.dumps(carga, ensure_ascii=False)))
            return cur.lastrowid

    def sitios(self) -> List[dict]:
        with self._con() as c:
            return [dict(r) for r in c.execute("SELECT id, nombre, creado, actualizado FROM sitios ORDER BY id")]

    def sitio(self, sitio_id: int) -> Optional[dict]:
        with self._con() as c:
            r = c.execute("SELECT * FROM sitios WHERE id = ?", (sitio_id,)).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["carga"] = json.loads(d["carga"])
        return d

    def guardar_carga(self, sitio_id: int, carga: dict) -> None:
        with self._con() as c:
            c.execute("UPDATE sitios SET carga = ?, nombre = ?, actualizado = ? WHERE id = ?",
                      (json.dumps(carga, ensure_ascii=False), carga["sitio"]["nombre"], ahora(), sitio_id))

    # ---- archivos
    def agregar_archivo(self, sitio_id: int, nombre: str, tipo: str, ruta: str) -> int:
        with self._con() as c:
            return c.execute("INSERT INTO archivos (sitio_id, nombre, tipo, ruta, subido) VALUES (?, ?, ?, ?, ?)",
                             (sitio_id, nombre, tipo, ruta, ahora())).lastrowid

    def archivos(self, sitio_id: int) -> List[dict]:
        with self._con() as c:
            return [dict(r) for r in c.execute("SELECT * FROM archivos WHERE sitio_id = ? ORDER BY id", (sitio_id,))]

    # ---- estimaciones
    def guardar_estimacion(self, sitio_id: int, versiones: dict, carga: dict, resultado: dict) -> int:
        with self._con() as c:
            return c.execute("INSERT INTO estimaciones (sitio_id, fecha, versiones, carga, resultado) "
                             "VALUES (?, ?, ?, ?, ?)",
                             (sitio_id, ahora(), json.dumps(versiones), json.dumps(carga, ensure_ascii=False),
                              json.dumps(resultado, ensure_ascii=False))).lastrowid

    def estimaciones(self, sitio_id: Optional[int] = None) -> List[dict]:
        sql = ("SELECT e.id, e.sitio_id, s.nombre AS sitio, e.fecha, e.versiones, e.resultado FROM estimaciones e "
               "JOIN sitios s ON s.id = e.sitio_id")
        args: tuple = ()
        if sitio_id is not None:
            sql, args = sql + " WHERE e.sitio_id = ?", (sitio_id,)
        with self._con() as c:
            filas = [dict(r) for r in c.execute(sql + " ORDER BY e.id", args)]
        out = []
        for f in filas:
            res = json.loads(f.pop("resultado"))
            f["versiones"] = json.loads(f["versiones"])
            f.update(semaforo=res["semaforo"]["color"], nivel=res["nivel"], ahorro=(res["paquete"]["ahorro"] or {}).get("valor"))
            out.append(f)
        return out

    def estimacion(self, eid: int) -> Optional[dict]:
        with self._con() as c:
            r = c.execute("SELECT e.*, s.nombre AS sitio FROM estimaciones e JOIN sitios s ON s.id = e.sitio_id "
                          "WHERE e.id = ?", (eid,)).fetchone()
        if r is None:
            return None
        d = dict(r)
        for k in ("versiones", "carga", "resultado"):
            d[k] = json.loads(d[k])
        return d

    # ---- relevamiento
    def guardar_relevamiento(self, eid: int, reales: dict, fuente: str) -> None:
        """Reemplaza el relevamiento entero de la estimación: lo que no viene se borra."""
        with self._con() as c:
            c.execute("DELETE FROM relevamientos WHERE estimacion_id = ?", (eid,))
            for mid, v in reales.items():
                c.execute("INSERT OR REPLACE INTO relevamientos VALUES (?, ?, ?, ?, ?)",
                          (eid, mid, float(v), fuente, ahora()))

    def relevamiento(self, eid: int) -> dict:
        with self._con() as c:
            return {r["medida_id"]: r["ahorro_real_usd"]
                    for r in c.execute("SELECT * FROM relevamientos WHERE estimacion_id = ?", (eid,))}
