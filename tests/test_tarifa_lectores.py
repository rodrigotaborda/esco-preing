"""Lectores de facturas (CSV de carga manual y texto de PDF) y curva de 15 minutos, con datos sintéticos."""
import datetime as dt

import pytest

from core.tarifa import perfil_15min
from core.tarifa.factura_ute import FacturaUTE
from core.tarifa.lector_csv import leer_facturas_csv
from core.tarifa.lector_pdf import codigo_tarifa, factura_desde_dict, num, parsear_texto
from core.tarifa.pliego import pliego_vigente
from core.tarifa.reconstruccion import reconstruir

TEXTO_GC3 = """
Acuerdo de Servicio: 1234567890
Periodo de consumo 31/12/2025 a 31/01/2026
Tarifa Aplicada  Gran Consumidor     Tensión  31,5 kV en Media tensión     Medidor
Potencia Contratada (kW): 1.000
Potencia          0     0     0     900     Regular
Potencia Punta    0     0     0     850     Regular
Potencia Valle    0     0     0     800     Regular
Potencia Llano    0     0     0     900     Regular
Energía Punta     0     0     0     100000  Regular
Energía Valle     0     0     0     150000  Regular
Energía Llano     0     0     0     250000  Regular
Energía Reactiva  0     0     0     40000   Regular
Energía Reactiva Q4  0  0     0     5000    Regular
CARGO FIJO                                   10.267,00
Cargo por Potencia   1.000,00 kW x $307,20   307.200,00
Cargo por Potencia   1.000,00 kW x $56,80    56.800,00
Cargo por Potencia   1.000,00 kW x $186,20   186.200,00
Punta   100.000 kWh x $5,261    526.100,00
Valle   150.000 kWh x $2,400    360.000,00
Llano   250.000 kWh x $3,944    986.000,00
Potencia Reactiva Punta -14,82% x $261.120,00   -38.697,98
Potencia Reactiva Valle -14,82% x $45.440,00    -6.734,21
Potencia Reactiva Llano -14,82% x $167.580,00   -24.835,36
Total de Conceptos Energéticos   2.362.299,45
Fidelización de Clientes   -1.000,00
"""


def test_num_formato_uruguayo():
    assert num("1.234,56") == 1234.56
    assert num("-38.697,98") == -38697.98
    assert num("x") is None


def test_codigo_tarifa():
    assert codigo_tarifa("Gran Consumidor", "31,5 kV en Media tensión") == "GC3"
    assert codigo_tarifa("Mediano Consumidor", "0,4 kV") == "MC1"
    assert codigo_tarifa("Mediano Consumidor", "15 kV") == "MC2"
    assert codigo_tarifa("Residencial", "0,23 kV") is None


def test_pdf_gc3_sintetico_se_lee_y_cierra():
    d = parsear_texto(TEXTO_GC3, "sintetico.pdf")
    f = factura_desde_dict(d)
    assert f.tarifa == "GC3" and f.origen == "pdf"
    assert f.pc == {"punta": 1000, "llano": 1000, "valle": 1000}
    assert f.pmax == {"punta": 850, "llano": 900, "valle": 800}
    assert f.kvarh_q4 == 5000
    assert f.otros == {"fidelización de clientes": -1000.0}   # descuento comercial, fuera del pliego
    r = reconstruir(f)
    assert r.cierra, r.diferencias()


def test_pdf_formato_mc1_con_tramo_y_k1():
    texto = """
Acuerdo de Servicio: 999999
Periodo 31/12/2025 a 31/01/2026
Tarifa Aplicada  Mediano Consumidor    Tensión  0,4 kV Baja tensión    Medidor
Potencia Contratada (kW): 100
Potencia Punta    0     0     0     45,00   Regular
Potencia Llano    0     0     0     44,00   Regular
Potencia Valle    0     0     0     30,00   Regular
Cargo por Potencia Punta - Llano 50,00 kW x $394,40   19.720,00
Cargo por Potencia Valle 50,00 kW x $20,90   1.045,00
Energía Reactiva 1,70% x $13.182,00   224,09
Potencia Reactiva Punta - Llano 4,59% x $17.748,00   814,63
Potencia Reactiva Valle 4,59% x $627,00   28,78
"""
    f = factura_desde_dict(parsear_texto(texto))
    assert f.tarifa == "MC1"
    assert f.pmax == {"punta_llano": 45.0, "valle": 30.0}
    assert f.conceptos["potencia_punta_llano"].cantidad == 50.0
    assert f.conceptos["reactiva_k1"].cantidad == 1.70
    assert f.conceptos["reactiva_k2_valle"].importe == 28.78


def test_csv_de_carga_manual(tmp_path):
    ruta = tmp_path / "facturas.csv"
    ruta.write_text(
        "id,cuenta,tarifa,periodo_ini,periodo_fin,pc_punta_llano,pc_valle,pmax_punta_llano,pmax_valle,"
        "kwh_punta,kwh_llano,kwh_valle,kvarh_q1,kvarh_q4,c_cargo_fijo_importe,"
        "c_energia_punta_cantidad,c_energia_punta_precio,c_energia_punta_importe,total_conceptos_energeticos,"
        "otros_conceptos_cuenta,otros_conceptos_cuenta_detalle,archivo_detalle\n"
        "X1,000,MC1,2025-12-31,2026-01-31,100,100,45,30,1000,5000,4000,5000,,574.80,1000,13.182,13182.00,,"
        "-10.5,Multa,foto.jpg\n", encoding="utf-8")
    (f,) = leer_facturas_csv(ruta)
    assert isinstance(f, FacturaUTE) and f.origen == "foto transcripta"
    assert f.kvarh_q4 is None and f.total_conceptos is None   # vacío es "no impreso", no cero
    assert f.conceptos["energia_punta"].importe == 13182.00
    assert f.otros == {"Multa": -10.5}


def test_origen_de_factura_invalido():
    with pytest.raises(ValueError):
        FacturaUTE("x", "c", "MC1", dt.date(2026, 1, 1), dt.date(2026, 1, 31), {}, {}, {}, None, None, {}, None,
                   origen="inventado")


def _curva(ruta, inicio, n, kwh=lambda i: 25.0):
    lineas = ["Fecha Hora;Energia Activa Entrante kWh;Tipo;Energia Reactiva - Q1 kVArh;Tipo;Energia Reactiva - Q4 kVArh;Tipo"]
    for i in range(n):
        ts = inicio + dt.timedelta(minutes=15 * i)
        lineas.append(f"{ts:%d-%m-%Y %H:%M:%S};{kwh(i)};Real;5;Real;1;Real")
    ruta.write_text("\n".join(lineas), encoding="utf-8")


def test_curva_15min_tramos_maximos_y_duplicados(tmp_path):
    inicio = dt.datetime(2026, 3, 7, 0, 0)  # sábado: la punta igual cuenta
    _curva(tmp_path / "a.csv", inicio, 96, kwh=lambda i: 50.0 if i == 76 else 25.0)   # 19:00 -> 200 kW
    _curva(tmp_path / "b.csv", inicio + dt.timedelta(hours=12), 96)                   # se superpone medio día
    intervalos, repetidos = perfil_15min.leer_curva([tmp_path / "a.csv", tmp_path / "b.csv"])
    assert repetidos == 48
    assert len(intervalos) == 96 + 48
    assert intervalos[0].horas == 0.25 and intervalos[0].kw == 100.0
    th = pliego_vigente(dt.date(2026, 3, 7))["tramos_horarios"]
    m = perfil_15min.resumen_mensual(intervalos, th)["2026-03"]
    assert m["kw_max"]["punta"] == 200.0
    assert m["kwh"]["punta"] == pytest.approx(15 * 25 + 50)   # punta del sábado (el domingo llega hasta las 12)
    assert m["kwh"]["valle"] == pytest.approx(2 * 28 * 25)
    assert perfil_15min.maximos_tramo_potencia(m["kw_max"], ("punta_llano", "valle")) == \
        {"punta_llano": 200.0, "valle": 100.0}
