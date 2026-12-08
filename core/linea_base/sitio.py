"""Datos generales del sitio (tabla "Qué le pide la app al cliente", ref/docs/requerimientos.md).

Cada dato es un Dato con origen y confianza. Lo que el cliente no sabe queda [A CONFIRMAR]:
nunca se rellena con un valor por defecto.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.origen import CONFIANZAS, ORIGENES, Dato

# clave -> unidad. "sí/no" se guarda como 1 / 0.
CAMPOS_SITIO = {
    "superficie_m2": "m2",
    "camas": "camas",
    "egresos_anio": "egresos/año",
    "pacientes_internados": "pacientes",
    "pacientes_ambulatorios": "pacientes",
    "personas_semana": "personas/semana",
    "quirofanos": "quirófanos",
    "camas_cti": "camas",
    "cocina_propia": "sí/no",
    "lavadero_propio": "sí/no",
    "anio_construccion": "año",
}
SEGMENTOS = ("mutualista", "privado", "ASSE")


@dataclass(frozen=True)
class Horario:
    area: str
    texto: str            # p. ej. "24/7", "lunes a viernes 7 a 19"
    origen: str
    confianza: str
    fuente: str = ""

    def __post_init__(self):
        if self.origen not in ORIGENES or self.confianza not in CONFIANZAS:
            raise ValueError(f"Horario {self.area}: origen o confianza no válidos")


@dataclass
class Sitio:
    nombre: str
    segmento: Optional[str]
    iva_aplica: Optional[bool]                 # None = [A CONFIRMAR] si el cliente recupera IVA
    datos: Dict[str, Dato]
    horarios: List[Horario] = field(default_factory=list)
    no_usa: List[str] = field(default_factory=list)   # energéticos que el cliente declara no usar

    def __post_init__(self):
        if self.segmento is not None and self.segmento not in SEGMENTOS:
            raise ValueError(f"segmento '{self.segmento}' no válido; opciones {SEGMENTOS}")
        desconocidos = set(self.datos) - set(CAMPOS_SITIO)
        if desconocidos:
            raise ValueError(f"Datos de sitio desconocidos: {sorted(desconocidos)}")
        for clave, unidad in CAMPOS_SITIO.items():
            self.datos.setdefault(clave, Dato.a_confirmar(unidad, "el cliente no lo informó"))

    def faltantes(self) -> List[str]:
        return [k for k, d in self.datos.items() if d.falta]
