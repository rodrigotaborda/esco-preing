"""El motor copiado en core/ es idéntico al original (regla 1: sin cambiar su lógica)."""
import hashlib
from pathlib import Path

HUELLA = "6daae2cdbb1a5033ca4a975c6053618c3834f6c2d581aa0a9ca9ddc8fc60d80f"
MOTOR = Path(__file__).resolve().parent.parent / "core" / "financiero" / "_motor" / "esco_motor.py"


def test_motor_sin_cambios():
    contenido = MOTOR.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(contenido).hexdigest() == HUELLA, "esco_motor.py cambió: el motor no se edita en este repo"
