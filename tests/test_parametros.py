"""Parámetros únicos (R1, R7, R9, R10) y que el TC no esté escrito en el código."""
import re
from pathlib import Path

import pytest

from core import parametros as par

RAIZ = Path(__file__).resolve().parent.parent


def test_carga_valores_de_las_reglas():
    p = par.cargar()
    assert p.tipo_cambio == 41.0          # R1
    assert p.tasa_van == 0.11             # R9
    assert p.plazo_anios == 10            # R10
    assert p.plazo_sensibilidad == (8, 9, 10, 11, 12)
    assert p.pct_csi_tope == 0.70
    assert p.r7.capex_sobre_ahorro == 5.5528 and p.r7.opex_sobre_ahorro == 0.1013
    assert p.r7.rango_ahorro == (-0.40, 0.60)


def _yaml_con(tmp_path, **cambios):
    texto = (RAIZ / "config" / "parametros.yaml").read_text(encoding="utf-8")
    for clave, valor in cambios.items():
        texto = re.sub(rf"(?m)^{clave}:.*$", f"{clave}: {valor}", texto)
    ruta = tmp_path / "parametros.yaml"
    ruta.write_text(texto, encoding="utf-8")
    return ruta


def test_el_motor_recibe_el_tc_del_archivo(tmp_path):
    p = par.cargar(_yaml_con(tmp_path, tipo_cambio=45.5))
    m = par.a_motor(p, lectura_r7="literal")
    assert m.tc == 45.5
    assert m.usd(455) == pytest.approx(10)


def test_el_motor_recibe_tasa_plazo_y_tope_del_archivo():
    p = par.cargar()
    m = par.a_motor(p, lectura_r7="literal", plazo=12)
    assert (m.tasa_descuento, m.plazo, m.pct_csi_max_objetivo, m.iva) == (p.tasa_van, 12, p.pct_csi_tope, p.iva)


def test_r7_sin_lectura_elegida_da_error():
    p = par.cargar()
    assert p.r7.lectura_por_defecto is None  # [A CONFIRMAR]
    with pytest.raises(par.ParametrosInvalidos, match="A CONFIRMAR"):
        par.a_motor(p)


def test_r7_las_dos_lecturas():
    p = par.cargar()
    literal = par.a_motor(p, lectura_r7="literal")
    homogenea = par.a_motor(p, lectura_r7="homogenea_iva")
    # cliente que recupera IVA (mutualistas, [Inferencia])
    assert literal.r1c_efectivo(True) == pytest.approx(5.5528)
    assert literal.opex_efectivo(True) == pytest.approx(0.1013)
    assert homogenea.r1c_efectivo(True) == pytest.approx(6.7744, abs=1e-4)
    assert homogenea.opex_efectivo(True) == pytest.approx(0.1236, abs=1e-4)


@pytest.mark.parametrize("clave,valor", [("tipo_cambio", 0), ("iva", 1.5), ("plazo_anios", 30), ("pct_csi_tope", 0)])
def test_valores_fuera_de_rango_dan_error(tmp_path, clave, valor):
    with pytest.raises(par.ParametrosInvalidos):
        par.cargar(_yaml_con(tmp_path, **{clave: valor}))


def test_falta_un_parametro_da_error(tmp_path):
    ruta = tmp_path / "p.yaml"
    ruta.write_text("version: x\n", encoding="utf-8")
    with pytest.raises(par.ParametrosInvalidos, match="Faltan"):
        par.cargar(ruta)


# --- R1: el TC (y el factor de IVA) no se escriben en el código de la app.
# Se excluye la copia textual del motor, que tiene sus valores por defecto pero nunca se usan (a_motor los pisa).
CARPETAS_CODIGO = ("core", "api", "ui", "ia", "db")
NUMEROS_PROHIBIDOS = re.compile(r"(?<![\w.])(40(\.\d+)?|41(\.\d+)?|1\.22)(?![\w.])")


def test_tc_no_esta_escrito_en_el_codigo():
    hallados = []
    for carpeta in CARPETAS_CODIGO:
        for archivo in (RAIZ / carpeta).rglob("*.py") if (RAIZ / carpeta).exists() else []:
            if "_motor" in archivo.parts:
                continue
            for n, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), 1):
                codigo = linea.split("#", 1)[0]
                if NUMEROS_PROHIBIDOS.search(codigo):
                    hallados.append(f"{archivo.relative_to(RAIZ)}:{n}: {linea.strip()}")
    assert not hallados, "Números de TC/IVA escritos en el código (usar config/parametros.yaml):\n" + "\n".join(hallados)
