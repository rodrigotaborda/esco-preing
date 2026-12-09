# esco-preing

App interna de pre-ingeniería ESCO hospitalaria (MVP) de CSI Ciemsa / CIEMSI. Reglas del proyecto: `CLAUDE.md`.

## Carpetas

| Carpeta | Qué hay |
|---|---|
| `config/` | Parámetros únicos (`parametros.yaml`: TC, IVA, tasa, plazo, R7) y pliegos UTE por año |
| `core/` | Núcleo de cálculo: todo número sale de acá |
| `core/financiero/` | Paquete y línea base al motor ESCO, controles C1-C12, %CSI (dato o buscador), sensibilidad |
| `core/financiero/_motor/` | Copia sin cambios del motor ESCO v1.0 (no se edita) |
| `core/tarifa/` | Facturas UTE: lectura (PDF/CSV), reconstrucción contra el pliego, potencia, reactiva, curva 15 min, R6 |
| `core/linea_base/` | Datos del sitio, consumos por energético (electricidad, combustibles, gas, agua) e indicadores |
| `core/decision/` | Nivel N1-N4, rango por medida (regla de certeza v1), datos faltantes en orden y semáforo; umbrales en `config/decision.yaml` |
| `core/medidas/` | Una clase por medida con su ficha de 12 campos, CAPEX (cotización, rubrado o R7) y paquete con interacciones |
| `core/exportes/` | Excel (formato CSI) y Word de pre-análisis; ninguno sale si tiene un término prohibido |
| `api/` | API (FastAPI) y base de sitios en SQLite: guarda cada estimación con la versión de configuración y el relevamiento |
| `ui/` | Pantallas (Streamlit): solo muestran y mandan datos a la API, no calculan |
| `scripts/` | Herramientas de línea de comandos (p. ej. `reconstruir_facturas.py`: tabla factura por factura) |
| `tests/` | Tests con datos sintéticos: corren siempre, también en GitHub |
| `tests/locales/` | Tests con datos reales leídos de `ref/` y `datos_locales/`: corren solo en la PC |
| `ref/` | Documentos y casos reales. **No se sube a GitHub** |
| `datos_locales/` | Transcripciones y salidas con datos de clientes. **No se sube a GitHub** |

## Reconstruir facturas UTE

```powershell
.\.venv\Scripts\python.exe scripts\reconstruir_facturas.py datos_locales\<cliente>\facturas.csv datos_locales\<cliente>\reconstruccion.md
```

Línea base de un sitio (datos en `sitio.yaml` + `consumos.csv`):

```powershell
.\.venv\Scripts\python.exe scripts\linea_base.py datos_locales\<cliente>\sitio.yaml datos_locales\<cliente>\linea_base.md
```

Paquete de medidas (datos en `medidas.yaml`; formato en `core/medidas/lector.py`):

```powershell
.\.venv\Scripts\python.exe scripts\medidas.py datos_locales\<cliente>\medidas.yaml datos_locales\<cliente>\medidas.md
```

Decisión de relevar (mismo `medidas.yaml`, con `datos_presentes: [...]`; con el bloque `financiero:` corre también el motor y la sensibilidad):

```powershell
.\.venv\Scripts\python.exe scripts\decision.py datos_locales\<cliente>\medidas.yaml datos_locales\<cliente>\decision.md
```

En los YAML a mano, la cuenta UTE va entre comillas (`cuenta: "0012345670"`): sin comillas, un número con
ceros adelante pierde los ceros o se lee en octal. Si igual pasa, la app usa la cuenta de las facturas que
coincide sin los ceros y lo avisa; si no coincide con ninguna, el ahorro queda en 0 con el motivo.

`reconstruir_facturas.py` acepta una planilla CSV, el JSON del script original o una carpeta con e-Facturas PDF (necesita `pdftotext`).

## Usar la app (Windows, PowerShell)

Dos ventanas, desde la carpeta del proyecto. Primero la API:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --port 8000
```

Después las pantallas (se abren en http://localhost:8501):

```powershell
.\.venv\Scripts\python.exe -m streamlit run ui/app.py
```

Pasos: 1. Sitio (con "no sé" en cada dato), 2. Facturas y archivos, 3. Medidas (potencia y reactiva por cuenta UTE),
4. Financiero, 5. Resultado (semáforo, rangos, financiero, sensibilidad, faltantes), 6. Exportes (Excel y Word),
7. Base de sitios (relevamiento y desvío por medida). La base y los archivos quedan en `datos_locales/app/` (no se sube).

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
