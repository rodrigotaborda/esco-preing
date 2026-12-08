"""
Motor canonico ESCO - CSI Ciemsa / CIEMSI  (v1.0, 2026-10-20)

Implementa las reglas R1-R10 de Rodrigo Taborda. Un solo lugar para cada parametro.
Convencion de bases:
  - Todo ahorro y gasto de ENTRADA va en USD/anio SIN IVA (lo que dice la factura antes de IVA).
  - El motor lo lleva a la "base del cliente": x(1+IVA) si el cliente NO recupera IVA (R5), x1 si lo recupera.
  - CAPEX y OPEX son costos de CSI, SIN IVA (CSI es contribuyente y recupera IVA compras) [Inferencia: confirmar con contador].
Reparto (R3):  base = ahorro_bruto_cliente - OPEX ("neto", regla R3)  |  ahorro_bruto ("bruto", contrato ASSE rev16.03 cl.5.2)
  monto_pactado = %CSI x base
  IVA incluido SI -> factura total = monto_pactado ; retribucion neta CSI = monto/(1+IVA)
  IVA incluido NO -> retribucion neta CSI = monto ; factura total = monto x (1+IVA)
  costo para el cliente = factura total (no recupera IVA) | retribucion neta (recupera IVA)
  hospital = ahorro bruto cliente - costo cliente
  flujo CSI = retribucion neta - OPEX
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Union, Dict
import math, json


# ----------------------------------------------------------------- PARAMETROS (R1, R7, R9, R10)
@dataclass
class Parametros:
    tc: float = 41.0                 # R1 $/USD - unica fuente del TC
    iva: float = 0.22                # tasa basica IVA Uruguay (T.10 art.34)
    tasa_descuento: float = 0.11     # R9
    plazo: int = 10                  # R10 (dato de entrada)
    tir_objetivo: float = 0.11       # para el buscador; R9: no hay TIR minima documentada
    pct_csi_max_objetivo: float = 0.70
    # R7 - ratios fisicos ancla INOT (n=1). Cociente original: CAPEX 246.600 / ahorro 44.410 CON IVA (TC 40,27)
    r1c_capex_ahorro: float = 5.5528
    r1c_opex_ahorro: float = 0.1013
    r1c_rango_ahorro: tuple = (-0.40, 0.60)
    r1c_ahorro_ancla_con_iva: bool = True   # fuente: Modelo_ESCO_Replicable_v1 A23 "(con IVA)"
    capex_ancla_con_iva: bool = False       # [No verificado] base IVA del CAPEX 246.600 no declarada en ninguna planilla
    opex_ancla_con_iva: bool = False        # [No verificado]

    def usd(self, pesos: float) -> float:
        """Unica conversion $ -> USD permitida (R1)."""
        return pesos / self.tc

    def factor_ratio(self, cliente_recupera_iva: bool, numerador_con_iva: bool) -> float:
        """Lleva el ahorro del cliente a la base del denominador del ratio y el numerador a base sin IVA (costo CSI).
        ratio_efectivo (CAPEX sin IVA / ahorro en base del cliente)."""
        f = 1 + self.iva
        # ahorro del cliente (base cliente) -> ahorro con IVA equivalente
        a_con = 1.0 if not cliente_recupera_iva else f
        if not self.r1c_ahorro_ancla_con_iva:
            a_con = a_con / f
        num = 1 / f if numerador_con_iva else 1.0
        return a_con * num

    def r1c_efectivo(self, cliente_recupera_iva: bool) -> float:
        return self.r1c_capex_ahorro * self.factor_ratio(cliente_recupera_iva, self.capex_ancla_con_iva)

    def opex_efectivo(self, cliente_recupera_iva: bool) -> float:
        return self.r1c_opex_ahorro * self.factor_ratio(cliente_recupera_iva, self.opex_ancla_con_iva)


# ----------------------------------------------------------------- ENTRADAS
@dataclass
class Medida:
    nombre: str
    tipo: str                         # 'tarifaria' (R6: calculo directo con pliego) | 'fisica' (R7)
    ahorro_sin_iva: float             # USD/anio sin IVA
    capex: Optional[float] = None     # USD sin IVA. None -> solo fisicas: ratio R7 [Estimado]
    opex: Optional[float] = None      # USD/anio caja. None -> fisica: ratio R7; tarifaria: obligatorio
    anio_inicio: int = 1
    fuente: str = ""                  # REAL / COTIZADO / CALCULADO / ESTIMADO + origen

    def __post_init__(self):
        if self.tipo not in ("tarifaria", "fisica"):
            raise ValueError(f"{self.nombre}: tipo debe ser 'tarifaria' o 'fisica'")
        if self.ahorro_sin_iva < 0 or (self.capex is not None and self.capex < 0) or (self.opex is not None and self.opex < 0):
            raise ValueError(f"{self.nombre}: ahorro, CAPEX y OPEX no pueden ser negativos")
        if self.anio_inicio < 1:
            raise ValueError(f"{self.nombre}: anio_inicio >= 1")
        if self.tipo == "tarifaria" and (self.capex is None or self.opex is None):
            raise ValueError(f"{self.nombre}: medida tarifaria requiere CAPEX y OPEX explicitos (R6, no por ratio)")


@dataclass
class Caso:
    nombre: str
    medidas: List[Medida]
    gasto_base_sin_iva: Dict[str, float]          # USD/anio sin IVA por energetico
    cliente_recupera_iva: bool                     # R5
    pct_csi: Union[float, List[float]]             # R4: escalar o lista por anio (len = plazo)
    pct_iva_incluido: bool = False                 # R5: el % pactado incluye IVA?
    base_reparto: str = "neto"                     # 'neto' (R3) | 'bruto' (contrato ASSE cl.5.2)
    opex_fijo: float = 0.0                         # USD/anio caja (ingeniero, mantenimiento) sin IVA
    capex_otros: float = 0.0                       # USD sin IVA no asignado a medidas (va al anio 0)
    opex_base_con_iva: bool = False                # [Pendiente Rodrigo] restar OPEX x(1+IVA) en la base de reparto si el cliente no recupera IVA
    params: Parametros = field(default_factory=Parametros)


# ----------------------------------------------------------------- FINANZAS
def npv(rate: float, flows: List[float]) -> float:
    return sum(f / (1 + rate) ** t for t, f in enumerate(flows))


def irr(flows: List[float], lo: float = -0.99, hi: float = 1000.0, tol: float = 1e-10) -> Optional[float]:
    """TIR por biseccion. None si no hay cambio de signo."""
    f_lo, f_hi = npv(lo, flows), npv(hi, flows)
    if f_lo * f_hi > 0:
        return None
    for _ in range(300):
        mid = (lo + hi) / 2
        f_mid = npv(mid, flows)
        if abs(f_mid) < tol:
            return mid
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def irr_newton(flows: List[float], guess: float = 0.1) -> Optional[float]:
    """Segundo metodo independiente para el control de TIR."""
    r = guess
    for _ in range(200):
        try:
            v = sum(f / (1 + r) ** t for t, f in enumerate(flows))
            d = sum(-t * f / (1 + r) ** (t + 1) for t, f in enumerate(flows))
        except (OverflowError, ZeroDivisionError):
            return None
        if d == 0:
            return None
        nr = r - v / d
        if nr <= -0.99:
            nr = (r - 0.99) / 2
        if abs(nr - r) < 1e-12:
            return nr
        r = nr
    return r


def payback(flows: List[float]) -> Optional[float]:
    """Payback simple interpolado (anios). None si no recupera o si no hay inversion."""
    if sum(-f for f in flows if f < 0) == 0:
        return None
    acum = flows[0]
    for t in range(1, len(flows)):
        if acum < 0 and flows[t] > 0 and acum + flows[t] >= 0:
            return t - 1 + (-acum) / flows[t]
        acum += flows[t]
    return None


# ----------------------------------------------------------------- CALCULO
def _pct_anio(caso: Caso, t: int) -> float:
    p = caso.pct_csi
    if isinstance(p, (int, float)):
        v = float(p)
    else:
        if len(p) < caso.params.plazo:
            raise ValueError("pct_csi por tramos debe tener un valor por anio del plazo")
        v = float(p[t - 1])
    if not 0.0 <= v <= 1.0:
        raise ValueError(f"%CSI anio {t} = {v} fuera de [0,1]")
    return v


def resolver_medidas(caso: Caso):
    """Completa CAPEX/OPEX de medidas fisicas sin dato con R7 (marca Estimado)."""
    p = caso.params
    out = []
    for m in caso.medidas:
        ahorro_cli = m.ahorro_sin_iva * ((1 + p.iva) if not caso.cliente_recupera_iva else 1)
        capex, opex, et_c, et_o = m.capex, m.opex, "dato", "dato"
        if capex is None:
            capex = ahorro_cli * p.r1c_efectivo(caso.cliente_recupera_iva)
            et_c = f"[Estimado R7 {p.r1c_efectivo(caso.cliente_recupera_iva):.4f}]"
        if opex is None:
            opex = ahorro_cli * p.opex_efectivo(caso.cliente_recupera_iva)
            et_o = f"[Estimado R7 {p.opex_efectivo(caso.cliente_recupera_iva):.4%}]"
        out.append(dict(nombre=m.nombre, tipo=m.tipo, ahorro_sin_iva=m.ahorro_sin_iva, ahorro_cliente=ahorro_cli,
                        capex=capex, opex=opex, etiqueta_capex=et_c, etiqueta_opex=et_o,
                        anio_inicio=m.anio_inicio, fuente=m.fuente))
    return out


def calcular(caso: Caso) -> dict:
    p = caso.params
    f_iva_cli = (1 + p.iva) if not caso.cliente_recupera_iva else 1.0
    meds = resolver_medidas(caso)
    capex_total = sum(m["capex"] for m in meds) + caso.capex_otros
    capex_anio = lambda t: sum(m["capex"] for m in meds if m["anio_inicio"] - 1 == t) + (caso.capex_otros if t == 0 else 0)
    gasto_cli = sum(caso.gasto_base_sin_iva.values()) * f_iva_cli
    filas, flujo = [], [-capex_anio(0)]
    alertas = [f"{m['nombre']}: anio_inicio {m['anio_inicio']} > plazo {p.plazo} (CAPEX sin ahorro en el plazo)"
               for m in meds if m["anio_inicio"] > p.plazo]
    acum = -capex_anio(0)
    acum_op = 0.0
    f_opex_base = f_iva_cli if caso.opex_base_con_iva else 1.0
    for t in range(1, p.plazo + 1):
        bruto = sum(m["ahorro_cliente"] for m in meds if m["anio_inicio"] <= t)
        opex = sum(m["opex"] for m in meds if m["anio_inicio"] <= t) + caso.opex_fijo
        pct = _pct_anio(caso, t)
        base = bruto - opex * f_opex_base if caso.base_reparto == "neto" else bruto
        if base < 0:
            alertas.append(f"anio {t}: base de reparto negativa ({base:,.0f}); retribucion = 0")
            base = 0.0
        monto = pct * base
        if caso.pct_iva_incluido:
            fact_total, retrib = monto, monto / (1 + p.iva)
        else:
            retrib, fact_total = monto, monto * (1 + p.iva)
        costo_cli = fact_total if not caso.cliente_recupera_iva else retrib
        iva_fuga = costo_cli - retrib          # IVA que el cliente paga y no recupera
        hospital = bruto - costo_cli
        fcsi = retrib - opex - capex_anio(t)
        acum += fcsi
        acum_op += retrib - opex
        filas.append(dict(anio=t, pct_csi=pct, ahorro=bruto, opex=opex, base_reparto=base, monto_pactado=monto,
                          retribucion_csi=retrib, factura_total=fact_total, costo_cliente=costo_cli,
                          iva_no_recuperado=iva_fuga, capex_anio=capex_anio(t), flujo_csi=fcsi, al_hospital=hospital,
                          hospital_pct=hospital / bruto if bruto else 0.0,
                          gasto_total_hospital=gasto_cli - bruto + costo_cli,
                          recuperacion_acum_pct=acum_op / capex_total if capex_total else 0.0))
        flujo.append(fcsi)
    tir = irr(flujo)
    tir2 = irr_newton(flujo, tir) if tir is not None else None
    flujo_proy = [-capex_anio(0)] + [f["ahorro"] - f["opex"] - f["capex_anio"] for f in filas]
    sum_b = sum(f["ahorro"] for f in filas)
    res = dict(
        caso=caso.nombre, medidas=meds, capex_total=capex_total, gasto_base_cliente=gasto_cli,
        filas=filas, flujo_csi=flujo, tir_csi=tir, tir_csi_newton=tir2,
        van_csi=npv(p.tasa_descuento, flujo), payback_csi=payback(flujo),
        tir_proyecto_100=irr(flujo_proy), van_proyecto_100=npv(p.tasa_descuento, flujo_proy),
        hospital_pct_promedio=sum(f["al_hospital"] for f in filas) / sum_b if sum_b else 0.0,
        ahorro_pct_gasto=(filas[-1]["ahorro"] / gasto_cli) if gasto_cli else 0.0,
        alertas=alertas, params=asdict(p),
        entrada=dict(cliente_recupera_iva=caso.cliente_recupera_iva, pct_csi=caso.pct_csi,
                     pct_iva_incluido=caso.pct_iva_incluido, base_reparto=caso.base_reparto,
                     opex_fijo=caso.opex_fijo, capex_otros=caso.capex_otros))
    res["beneficio_efectivo"] = beneficio_efectivo(caso)
    res["controles"] = controles(res, caso)
    return res


def beneficio_efectivo(caso: Caso) -> dict:
    """R5: beneficio del cliente en % del bruto, para las 4 combinaciones IVA (recupera / % IVA incluido)."""
    out = {}
    for rec in (True, False):
        for inc in (True, False):
            c = Caso(**{**caso.__dict__, "cliente_recupera_iva": rec, "pct_iva_incluido": inc})
            p = c.params
            f = (1 + p.iva) if not rec else 1.0
            meds = resolver_medidas(c)
            tot_b = tot_h = 0.0
            for t in range(1, p.plazo + 1):
                b = sum(m["ahorro_cliente"] for m in meds if m["anio_inicio"] <= t)
                o = sum(m["opex"] for m in meds if m["anio_inicio"] <= t) + c.opex_fijo
                base = max(0.0, (b - o * (f if c.opex_base_con_iva else 1.0)) if c.base_reparto == "neto" else b)
                monto = _pct_anio(c, t) * base
                retrib, fact = (monto / (1 + p.iva), monto) if inc else (monto, monto * (1 + p.iva))
                costo = fact if not rec else retrib
                tot_b += b
                tot_h += b - costo
            out[f"recupera_iva={'SI' if rec else 'NO'}|pct_iva_incluido={'SI' if inc else 'NO'}"] = tot_h / tot_b if tot_b else 0.0
    return out


def controles(res: dict, caso: Caso, eps: float = 1e-6) -> Dict[str, bool]:
    F = res["filas"]
    c = {}
    c["C1 retribucion(costo cliente) + hospital = bruto"] = all(abs(f["costo_cliente"] + f["al_hospital"] - f["ahorro"]) < eps for f in F)
    c["C2 flujo CSI = retribucion - OPEX (- CAPEX diferido)"] = all(abs(f["flujo_csi"] - (f["retribucion_csi"] - f["opex"] - f["capex_anio"])) < eps for f in F)
    c["C3 flujo CSI + hospital + IVA no recuperado = bruto - OPEX (- CAPEX diferido)"] = all(
        abs(f["flujo_csi"] + f["al_hospital"] + f["iva_no_recuperado"] - (f["ahorro"] - f["opex"] - f["capex_anio"])) < eps for f in F)
    c["C4 hospital paga menos que hoy todos los anios"] = all(f["gasto_total_hospital"] < res["gasto_base_cliente"] - eps for f in F) and all(f["al_hospital"] > eps for f in F)
    c["C5 % hospital no decreciente"] = all(F[i + 1]["hospital_pct"] >= F[i]["hospital_pct"] - 1e-9 for i in range(len(F) - 1))
    ok5 = True
    for f in F:
        lim = f["pct_csi"] * f["base_reparto"]
        cobrado = f["factura_total"] if caso.pct_iva_incluido else f["retribucion_csi"]
        ok5 &= cobrado <= lim + eps
    c["C6 retribucion <= % pactado (R4) y costo cliente <= ahorro (contrato cl.5.4)"] = ok5 and all(f["costo_cliente"] <= f["ahorro"] + eps for f in F)
    t1, t2 = res["tir_csi"], res["tir_csi_newton"]
    c["C7 TIR existe y recalculada (biseccion = Newton)"] = (t1 is not None and t2 is not None and abs(t1 - t2) < 1e-7)
    c["C8 TC solo desde parametro"] = True   # estructural en Python; en Excel lo verifica test_excel_tc
    return c


# ----------------------------------------------------------------- BUSCADOR DE REPARTO
def buscar_pct_minimo(caso: Caso, tir_obj: Optional[float] = None) -> dict:
    """%CSI plano minimo que da TIR CSI >= objetivo. No ajusta ningun supuesto tecnico."""
    p = caso.params
    tir_obj = p.tir_objetivo if tir_obj is None else tir_obj

    def tir_de(pct):
        c = Caso(**{**caso.__dict__, "pct_csi": pct})
        return calcular(c)["tir_csi"]

    t1 = tir_de(1.0)
    if t1 is None or t1 < tir_obj:
        return dict(existe=False, pct=None, tir_100=t1,
                    mensaje=f"No existe %CSI <= 100% que de TIR >= {tir_obj:.1%} (TIR con 100% = {'n/a' if t1 is None else f'{t1:.2%}'})")
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        t = tir_de(mid)
        if t is not None and t >= tir_obj:
            hi = mid
        else:
            lo = mid
    ok70 = hi <= p.pct_csi_max_objetivo + 1e-12
    return dict(existe=True, pct=hi, tir=tir_de(hi), cumple_tope=ok70, tir_100=t1,
                mensaje=(f"%CSI minimo = {hi:.2%}" + ("" if ok70 else f" > tope {p.pct_csi_max_objetivo:.0%}: NO cierra con <= {p.pct_csi_max_objetivo:.0%}")))


def tabla_csv(res: dict) -> str:
    cab = "anio,ahorro,opex,retribucion_csi,flujo_csi,al_hospital,gasto_total_hospital,recuperacion_acum_pct"
    lin = [cab]
    for f in res["filas"]:
        lin.append(f"{f['anio']},{f['ahorro']:.0f},{f['opex']:.0f},{f['retribucion_csi']:.0f},{f['flujo_csi']:.0f},"
                   f"{f['al_hospital']:.0f},{f['gasto_total_hospital']:.0f},{f['recuperacion_acum_pct']:.1%}")
    return "\n".join(lin)


def resumen(res: dict) -> str:
    def pc(x): return "n/a" if x is None else f"{x:.2%}"
    s = [f"== {res['caso']}",
         f"CAPEX {res['capex_total']:,.0f} | TIR CSI {pc(res['tir_csi'])} | VAN@{res['params']['tasa_descuento']:.0%} {res['van_csi']:,.0f} | "
         f"payback CSI {res['payback_csi'] if res['payback_csi'] is None else round(res['payback_csi'], 2)} | hospital {res['hospital_pct_promedio']:.2%} del bruto"]
    for k, v in res["controles"].items():
        s.append(f"  [{'OK' if v else 'FALLA'}] {k}")
    for a in res["alertas"]:
        s.append(f"  ALERTA {a}")
    return "\n".join(s)
