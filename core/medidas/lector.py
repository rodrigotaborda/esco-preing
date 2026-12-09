"""Lee un paquete de medidas desde YAML (datos del sitio: van en datos_locales/, no en Git).

Formato:
  fecha_pliego: AAAA-MM-DD       # pliego con que se valoriza
  tarifa_ute: GC2
  iva_aplica: true               # true = el cliente no recupera IVA (R5)
  facturas_ute: facturas.csv     # planilla de core/tarifa/lector_csv.py
  facturas_origen: manual        # pdf, foto transcripta o manual
  medidas:
    - {tipo: potencia, id: M1, reserva_kw: {valle: 1500}, capex: <dato>}
    - {tipo: bomba_calor, cantidad_anual: <dato>, precio_combustible: <dato>, ...}
  costos_fijos:
    - {nombre: Ingeniería, capex: <dato>, opex: <dato>}
  financiero:                    # opcional (H5): ver core/financiero/lector.py
    linea_base: sitio.yaml       # o gasto_base: {electricidad: <dato en USD/año sin IVA>}
    pct_csi: 0.65                # opcional; sin dato lo busca el motor (R12)
    anio_inicio: {M1: 1}

<dato> = {valor, origen, confianza, fuente} y opcionalmente:
  moneda: USD + tc: <TC de la fuente>   -> se pasa a $ con ese TC (para ahorros en $/año)
  con_iva: true                         -> se le saca el IVA (los ahorros van sin IVA)
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

from core.origen import Dato
from core.parametros import Parametros, cargar
from core.tarifa.lector_csv import leer_facturas_csv
from core.medidas.base import Contexto, Medida
from core.medidas.capex import Partida, Rubrado
from core.medidas.ficha import Riesgo
from core.medidas.fisicas import FV, LED, BombaCalor, Declarada, MedidaR7, OsmosisPozo, Variadores
from core.medidas.paquete import CostoFijo
from core.medidas.tarifarias import OfertasOportunidad, PotenciaContratada, Reactiva

CLASES = {"potencia": PotenciaContratada, "reactiva": Reactiva, "ofertas": OfertasOportunidad, "fv": FV,
          "bomba_calor": BombaCalor, "variadores": Variadores, "led": LED, "osmosis": OsmosisPozo,
          "declarada": Declarada, "r7": MedidaR7}
UNIDADES = {"capex": "USD", "opex": "USD/año", "ahorro_declarado": "$/año", "ahorro_estimado": "$/año",
            "ahorro_eventual": "$/año", "ahorro_personal": "$/año", "generacion_kwh": "kWh/año",
            "cantidad_anual": "u/año", "precio_combustible": "$/u", "kwp": "kWp"}


def dato(d: Optional[dict], unidad: str, p: Parametros) -> Optional[Dato]:
    if d is None:
        return None
    if d.get("valor") is None:
        return Dato.a_confirmar(unidad, d.get("fuente", ""))
    v = float(d["valor"])
    notas = []
    if d.get("moneda") == "USD" and unidad.startswith("$"):
        v *= float(d["tc"])
        notas.append(f"USD a TC {d['tc']:g} de la fuente")
    if d.get("con_iva") and unidad.startswith("$"):
        v /= 1 + p.iva
        notas.append("sin IVA")
    fuente = d.get("fuente", "") + (f" ({', '.join(notas)})" if notas else "")
    return Dato(v, unidad, d["origen"], d["confianza"], fuente)


def _rubrado(d: Optional[dict]) -> Optional[Rubrado]:
    if not d:
        return None
    secciones = {k: [Partida(**x) for x in d.get(k, [])] for k in ("activos_fijos", "activos_intangibles", "obra_civil")}
    return Rubrado(**secciones, imprevistos=d.get("imprevistos", 0.10), fuente=d.get("fuente", ""))


def medida_desde_dict(d: dict, p: Parametros) -> Medida:
    d = dict(d)
    cls = CLASES[d.pop("tipo")]
    kw = {}
    for k, v in d.items():
        if k == "rubrado":
            kw[k] = _rubrado(v)
        elif k == "riesgo":
            kw[k] = Riesgo(**v)
        elif isinstance(v, dict) and "valor" in v:
            kw[k] = dato(v, v.get("unidad") or UNIDADES.get(k, ""), p)
        else:
            kw[k] = v
    return cls(**kw)


def leer_paquete(ruta: Path | str, parametros: Optional[Parametros] = None
                 ) -> Tuple[List[Medida], Contexto, List[CostoFijo], dict]:
    """(medidas, contexto, costos fijos, resto del YAML: p. ej. valores de referencia)."""
    ruta = Path(ruta)
    return paquete_desde_dict(yaml.safe_load(ruta.read_text(encoding="utf-8")), ruta.parent, parametros)


def paquete_desde_dict(d: dict, carpeta: Path | str, parametros: Optional[Parametros] = None
                       ) -> Tuple[List[Medida], Contexto, List[CostoFijo], dict]:
    """Igual que leer_paquete, con el contenido ya leído; las planillas se buscan en 'carpeta'."""
    ruta = Path(carpeta) / "_"
    p = parametros or cargar()
    facturas = []
    if d.get("facturas_ute"):
        facturas = leer_facturas_csv(ruta.parent / d["facturas_ute"], d.get("facturas_origen", "foto transcripta"))
    fecha = d["fecha_pliego"]
    ctx = Contexto(fecha=fecha if isinstance(fecha, dt.date) else dt.date.fromisoformat(fecha), parametros=p,
                   iva_aplica=d.get("iva_aplica"), tarifa_ute=d.get("tarifa_ute"), facturas=facturas)
    medidas = [medida_desde_dict(m, p) for m in d.get("medidas", [])]
    fijos = [CostoFijo(c["nombre"], dato(c["capex"], "USD", p), dato(c["opex"], "USD/año", p))
             for c in d.get("costos_fijos", [])]
    resto = {k: v for k, v in d.items() if k not in ("medidas", "costos_fijos")}
    resto["_carpeta"] = ruta.parent
    return medidas, ctx, fijos, resto
