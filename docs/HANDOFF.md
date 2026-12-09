# Traspaso a Tecnología - App pre-ingeniería ESCO hospitalaria (MVP)

Fecha: 2026-12-09. Reglas del proyecto: `CLAUDE.md` (mandan sobre este documento).

## 1. Qué hace el MVP

Con los datos que manda un hospital privado o una mutualista (facturas UTE, combustibles, datos del sitio,
medidas propuestas), la app estima ahorro, CAPEX, OPEX, TIR, VAN y payback, cada número con origen,
confianza y rango, y da un semáforo para decidir si conviene relevar in situ. Solo ESCO Regular; ASSE queda afuera.

Flujo: sitio → facturas y archivos → medidas → financiero → resultado (semáforo, rangos, faltantes,
sensibilidad) → exportes Excel y Word → base de sitios (relevamiento y desvío por medida).

Cada estimación se guarda con la versión de parámetros, pliegos y motor con que se calculó, y se puede
reproducir. Si la versión cambió, la pantalla lo avisa.

## 2. Cómo correrlo (Windows, PowerShell, desde la carpeta del proyecto)

Instalación, la primera vez:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

API (ventana 1) y pantallas (ventana 2, se abren en http://localhost:8501):

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --port 8000
.\.venv\Scripts\python.exe -m streamlit run ui/app.py
```

Tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

La base y los archivos de la app quedan en `datos_locales/app/` (variable `ESCO_DATOS` para cambiarlo).
La pantalla busca la API en `ESCO_API` (por defecto http://localhost:8000).

## 3. Qué no se toca y qué es provisorio

**No se toca:**
- `core/`: único núcleo de cálculo. Todo número que ve el usuario sale de acá. La API y las pantallas
  solo muestran y mandan datos. Un test revisa que no haya cálculos ni números escritos fuera de `core/`.
- `core/financiero/_motor/`: copia sin cambios del motor ESCO; un test verifica que siga intacto.
- `config/parametros.yaml`: TC, IVA, tasa del VAN, plazo, tope del %CSI y R7 viven solo acá.
- Las fórmulas del modelo Matho y las reglas R1-R12.

**Provisorio (se puede reemplazar sin tocar `core/`):**
- `ui/` en Streamlit: pantallas de prueba para validar el flujo, no la interfaz final.
- `api/db.py` en SQLite local, sin usuarios ni login.
- Excel generado con valores (no fórmulas); el espejo con fórmulas se probó contra Excel por COM.

## 4. Estado de hitos y tests

| Hito (numeración del repositorio) | Estado | Cómo se verifica |
|---|---|---|
| H0 Base | Cerrado | Motor ESCO: casos dorados, adversarial y espejo Excel pasan en GitHub (Python 3.11 y 3.14) |
| H1 Facturas UTE | Cerrado | Dos sets reales reconstruidos al centésimo contra el pliego (tests locales) |
| H2 Línea base | Cerrado | Caso ancla: kWh/año y litros de fuel oil iguales a la referencia (tests locales) |
| H3 Medidas | Aceptado: diferencia documentada (+7,9%), a validar por Ingeniería | CAPEX igual; OPEX casi igual; ahorro bruto +7,9% sobre la referencia, explicado medida por medida (tests locales) |
| H4 Certeza y semáforo | Cerrado | Solo facturas: N1 con rango; sin facturas: potencia y reactiva en 0 (R6) |
| H5 Financiero | Cerrado | TIR y VAN iguales al modelo Matho sobre flujos anuales; flujo igual al centavo |
| H6 App y exportes | Cerrado, con los 14 hallazgos de la revisión corregidos | Tests de API, pantallas y exportes; validador de textos en Excel, Word y pantalla |

Tests: 288 pasan en la PC de desarrollo (incluye 21 con datos reales), 1 salteado y 5 xfail del motor.
En GitHub los tests con datos reales (`tests/locales/`) se saltean: los datos de clientes nunca se suben.

Del brief original quedan sin hacer: lectura de documentos con IA (H6 del brief), login M365 (parte de H7)
y la recalibración de indicadores con el relevamiento (parte de H8). La carga del relevamiento y el desvío
por medida sí están.

## 5. Pendientes

| Pendiente | Situación hoy | Quién decide |
|---|---|---|
| Diferencia de ahorro de H3 (+7,9%) | Aceptada como diferencia documentada: potencia por mediana de 12 meses y reactiva en 0 por regla conservadora (detalle en los tests locales) | Ingeniería |
| Rangos de certeza | Física con datos y tarifaria sin rango propio quedan [A CONFIRMAR] (`config/decision.yaml`) | Ingeniería |
| Umbrales del semáforo | Propuestos (auditoría INOT ago-2026), sin validar (`config/decision.yaml`) | Dirección |
| OPEX FV con o sin seguros | Hoy 1,3% del CAPEX sin seguros (`config/medidas.yaml`) | Ingeniería |
| Pliego UTE de cada enero | Hay 2025 y 2026 en `config/pliegos/`; cada enero hay que cargar el nuevo y sus tests | Tecnología |
| Login M365 | No hay: la app es local y sin usuarios | Tecnología |
| IA para leer documentos | No hay: facturas por CSV/PDF de texto, el resto se carga a mano | Tecnología |
| Modo ASSE | Fuera del MVP; no mezclar con ESCO Regular | Dirección |
| xfail del motor | 3 casos que el motor original ya marcaba como falla esperada: CAPEX diferido vs referencia, C5 con %CSI plano y OPEX fijo, IVA sobre IVA (pendiente P1). Son estrictos: si algún día pasan, el test avisa | Ingeniería |

## 6. Decisiones tomadas

- **TIR objetivo = tasa del VAN** (11%, R9) de `config/parametros.yaml`. No hay otra TIR mínima.
- **Cuando no cierra** (con el tope de 70% la TIR de CSI no llega a la objetivo): no se ajusta ningún
  supuesto técnico; el %CSI queda en el tope, se muestra "No cierra" en pantalla, Excel y Word, y el
  criterio financiero del semáforo queda en rojo con esa causa.
- **Interacciones por cuenta UTE**: la potencia que baja una medida física solo se descuenta en la cuenta
  a la que se conecta. Si no se sabe a qué cuenta se conecta, entra en la lista de datos faltantes y el
  semáforo queda como máximo en amarillo, nunca en rojo por esa causa.
- **Cuenta UTE siempre como texto**, sin espacios; si se escribió sin los ceros iniciales se usa la que
  coincide y se avisa en pantalla, Excel y Word.
- **Lo que no se sabe queda [A CONFIRMAR]**, nunca 0 (salvo R6: sin 12 facturas, potencia y reactiva = 0).
- **Ids de medida únicos**: un id repetido se rechaza.
- **Origen y confianza** de cada número en pantalla, Excel y Word.
- **Textos de salida validados**: Excel, Word y pantalla pasan por el mismo validador de términos prohibidos,
  que también detecta variantes de escritura.
- **Archivos y estimaciones**: los archivos no se pisan; cada estimación guarda copia de sus planillas y
  se puede reproducir.
- **Relevamiento**: guardar reemplaza el relevamiento entero de la estimación (lo destildado se borra).
- **Datos de clientes nunca en Git**: tests sintéticos en `tests/`; casos reales en `tests/locales/`,
  `ref/` y `datos_locales/`, fuera del repositorio.
