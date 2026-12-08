# Motor ESCO v1.0 (copia textual)

`esco_motor.py` es una copia **sin ningún cambio** del motor canónico de pre-ingenierías
(`01_pre-ingenierias/motor ESCO/esco_motor.py`, v1.0, 20-oct-2026).

- No se edita. Si hay que cambiar algo del motor, se cambia en el original y se vuelve a copiar.
- El test `tests/test_motor_intacto.py` verifica la huella digital (SHA256, con fines de línea normalizados):
  `6daae2cdbb1a5033ca4a975c6053618c3834f6c2d581aa0a9ca9ddc8fc60d80f`
- El resto del núcleo lo usa a través de `core/financiero` (H5), nunca directo desde la interfaz.
- Los valores por defecto del motor (TC 41, tasa 11%, etc.) no se usan: `core.parametros.a_motor()`
  le pasa siempre los de `config/parametros.yaml`.
- Controles: el motor implementa C1-C8 en Python. C9-C12 se agregan afuera del motor, en
  `core/financiero/corrida.py` (misma definición que la planilla espejo `build_excel.py`).
