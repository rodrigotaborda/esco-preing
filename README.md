# esco-preing

App interna de pre-ingeniería ESCO hospitalaria (MVP) de CSI Ciemsa / CIEMSI. Reglas del proyecto: `CLAUDE.md`.

## Carpetas

| Carpeta | Qué hay |
|---|---|
| `config/` | Parámetros únicos (`parametros.yaml`: TC, IVA, tasa, plazo, R7) y pliegos UTE por año |
| `core/` | Núcleo de cálculo: todo número sale de acá |
| `core/financiero/_motor/` | Copia sin cambios del motor ESCO v1.0 (no se edita) |
| `tests/` | Tests con datos sintéticos: corren siempre, también en GitHub |
| `tests/locales/` | Tests con datos reales leídos de `ref/`: corren solo en la PC |
| `ref/` | Documentos y casos reales. **No se sube a GitHub** |

## Correr los tests (Windows, PowerShell)

La primera vez, desde la carpeta del proyecto:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

Cada vez:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Resultado esperado: todo en verde, 5 "xfailed" (fallas conocidas del motor, con su motivo) y 1 "skipped"
(planilla Excel espejo, pendiente para H7).
