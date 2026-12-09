"""Resumen de una evaluación en datos simples (JSON), versiones de la configuración y desvío
contra el relevamiento. Es lo que la base de sitios guarda y lo que leen los exportes: así una
estimación vieja se puede volver a mostrar y exportar tal como salió."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from core.origen import Dato
from core.tarifa.factura_ute import normalizar_cuenta
from core.parametros import RAIZ, cargar
from core.linea_base import LineaBaseSitio
from core.decision.evaluacion import Decision

ARCHIVOS_VERSIONADOS = ["config/parametros.yaml", "config/decision.yaml", "config/financiero.yaml",
                        "config/medidas.yaml", "config/energeticos.yaml", "config/pliegos/pliego_ute_2025.json",
                        "config/pliegos/pliego_ute_2026.json", "core/financiero/_motor/esco_motor.py"]


def versiones() -> Dict[str, str]:
    """Versión declarada de cada configuración + huella (SHA256, 12 caracteres) de cada archivo que
    cambia un número: si una huella cambia, la estimación se hizo con otros indicadores."""
    out = {"parametros": cargar().version}
    for nombre in ("decision", "financiero"):
        out[nombre] = yaml.safe_load((RAIZ / "config" / f"{nombre}.yaml").read_text(encoding="utf-8")).get("version", "")
    for rel in ARCHIVOS_VERSIONADOS:
        datos = (RAIZ / rel).read_bytes().replace(b"\r\n", b"\n")
        out["sha:" + rel] = hashlib.sha256(datos).hexdigest()[:12]
    return out


def _d(x: Optional[Dato]) -> Optional[dict]:
    if x is None:
        return None
    return {"valor": x.valor, "unidad": x.unidad, "origen": x.origen, "confianza": x.confianza, "fuente": x.fuente}


def resumen(dec: Decision, lb: Optional[LineaBaseSitio] = None, cuentas_ute: Optional[dict] = None) -> dict:
    """cuentas_ute: id de medida -> cuenta UTE (las tarifarias por cuenta)."""
    cuentas_ute = cuentas_ute or {}
    p = dec.paquete
    medidas = []
    for l in p.lineas:
        f = l.resultado.ficha
        rg = dec.rangos.get(f.id)
        medidas.append({
            "id": f.id, "driver": f.driver, "categoria": f.categoria, "tipo": f.tipo, "suma": l.cuenta,
            "cuenta_ute": l.resultado.cuenta_ute or normalizar_cuenta(cuentas_ute.get(f.id)),
            "motivo": l.motivo, "estimacion": rg.tipo if rg else None,
            "ahorro": _d(l.ahorro_usd), "minimo": _d(rg.minimo) if rg else None, "maximo": _d(rg.maximo) if rg else None,
            "capex": _d(f.capex), "opex": _d(f.opex), "vida_util": _d(f.vida_util),
            "faltan": f.campos_faltantes(), "notas": list(l.resultado.notas),
            "riesgo": None if f.riesgo_dominante is None else {"descripcion": f.riesgo_dominante.descripcion,
                                                              "duenio": f.riesgo_dominante.duenio}})
    s = dec.semaforo
    out = {
        "nivel": dec.nivel, "presentes": sorted(dec.presentes),
        "semaforo": {"color": s.color, "accion": s.accion, "avisos": list(s.avisos),
                     "criterios": [{"nombre": c.nombre, "color": c.color, "valor": c.valor, "detalle": c.detalle,
                                    "fuente": c.fuente} for c in s.criterios]},
        "paquete": {"base_iva": p.base_iva, "capex": _d(p.capex), "opex": _d(p.opex), "ahorro": _d(p.ahorro),
                    "ahorro_min": _d(dec.ahorro_min), "ahorro_max": _d(dec.ahorro_max), "avisos": list(p.avisos),
                    "costos_fijos": [{"nombre": c.nombre, "capex": _d(c.capex), "opex": _d(c.opex)}
                                     for c in p.costos_fijos]},
        "medidas": medidas,
        "faltantes": [{"clave": f.clave, "nombre": f.nombre, "sube_a": f.sube_a, "medidas": f.medidas,
                       "ahorro_usd": f.ahorro_usd, "esfuerzo": f.esfuerzo} for f in dec.faltantes],
        "fichas_incompletas": dec.fichas_incompletas, "financiero": None, "sensibilidad": [],
    }
    fin = dec.financiero
    if fin is not None:
        res = fin.resultado if fin.ok else None
        out["financiero"] = {
            "ok": fin.ok, "bloqueos": list(fin.entrada.bloqueos), "excluidas": dict(fin.entrada.excluidas),
            "supuestos": list(fin.entrada.supuestos), "avisos": list(fin.avisos),
            "pct_csi": fin.pct_csi, "pct_buscado": fin.pct_buscado,
            "cierra": fin.cierra, "no_cierra": fin.no_cierra,
            "plazo": fin.caso.params.plazo if fin.caso else None,
            "tasa": fin.caso.params.tasa_descuento if fin.caso else None,
            "tir": fin.tir, "van": fin.van, "payback": fin.payback, "controles": dict(fin.controles),
            "capex_total": res["capex_total"] if res else None,
            "flujo_csi": list(res["flujo_csi"]) if res else [],
            "filas": [{k: f[k] for k in ("anio", "pct_csi", "ahorro", "opex", "retribucion_csi", "flujo_csi",
                                         "al_hospital", "capex_anio")} for f in res["filas"]] if res else [],
        }
        out["sensibilidad"] = [{"grupo": e.grupo, "nombre": e.nombre, "tir": e.tir, "van": e.van,
                                "payback": e.payback, "cliente_peor": e.cliente_peor, "fallas": e.fallas}
                               for e in dec.sensibilidad]
    if lb is not None:
        out["linea_base"] = {
            "sitio": lb.sitio.nombre, "segmento": lb.sitio.segmento, "iva_aplica": lb.sitio.iva_aplica,
            "energeticos": {k: {"nombre": e.energetico.nombre, "cantidad": _d(e.cantidad), "importe": _d(e.importe),
                                "periodo": e.periodo} for k, e in lb.energeticos.items()},
            "no_informados": list(lb.no_informados), "avisos": list(lb.avisos)}
    return out


def desvio(res: dict, reales: Dict[str, float]) -> List[dict]:
    """Ahorro real del relevamiento contra lo estimado, medida por medida (USD/año, misma base de IVA)."""
    filas = []
    for m in res["medidas"]:
        if m["id"] not in reales:
            continue
        real = float(reales[m["id"]])
        esp = (m["ahorro"] or {}).get("valor")
        mn, mx = ((m["minimo"] or {}).get("valor"), (m["maximo"] or {}).get("valor"))
        filas.append({"id": m["id"], "esperado": esp, "minimo": mn, "maximo": mx, "real": real,
                      "desvio": None if esp is None else real - esp,
                      "desvio_pct": None if not esp else (real - esp) / esp,
                      "dentro_rango": None if mn is None or mx is None else mn <= real <= mx})
    return filas
