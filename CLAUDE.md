# App pre-ingeniería ESCO hospitalaria (MVP) - CSI Ciemsa / CIEMSI

## Qué es
App interna. Con los datos que manda un hospital privado o una mutualista, estima ahorro, CAPEX, OPEX, TIR, VAN y payback con rango y certeza, y da un semáforo para decidir si conviene relevar in situ.
MVP: solo ESCO Regular. ASSE queda afuera.

## Documentos (carpeta ref/, nunca se versiona ni se modifica)
- ref/docs/brief.md: alcance, hitos y criterios de aceptación.
- ref/docs/requerimientos.md: datos de entrada, fórmulas, certeza, modelo de datos, glosario.
- ref/reglas/reglas_pre-ingenierias.md: reglas R1-R12 (fuente de verdad).
- ref/motor_esco/, ref/preing_esco/: código existente a reutilizar.
Si dos documentos se contradicen, manda el más nuevo. Si hay duda, preguntar antes de programar.

## Reglas no negociables
1. Un solo núcleo de cálculo en core/. TIR, VAN, payback y retribución salen del motor ESCO (core/financiero envuelve esco_motor.py sin cambiar su lógica). Nunca cálculos en la interfaz ni en la IA.
2. R1: tipo de cambio único 41 en config/parametros.yaml. Nunca escrito en el código.
3. R2: OPEX = solo caja. Nunca incluye amortización.
4. R3/R4: retribución = %CSI x (ahorro bruto - OPEX), por tramos anuales. Prohibido piso, cuota fija o ficto. El costo para el cliente nunca supera el ahorro.
5. R5: IVA según si el cliente lo recupera (parámetro "iva_aplica").
6. R6: potencia y reactiva solo con 12 facturas y el pliego vigente. Sin facturas, ahorro = 0.
7. R7: medida física sin presupuesto: CAPEX = 5,5528 x ahorro; OPEX = 10,13% del ahorro; rango -40% / +60%.
8. R8: ratios de cartera de INOT bloqueados para cotizar.
9. R9/R10: tasa del VAN 11%; plazo 10 años como dato, sensibilidad 8-12.
10. Controles C1-C12: si uno falla, no se muestra el número.
11. Cada dato lleva origen (real, calculado, externo con fuente, estimado) y confianza.
12. Un supuesto técnico nunca se ajusta para que cierre la TIR. Solo se busca el %CSI, con tope 70%.
13. Textos de salida: prohibido "M&V", "IPMVP", "medición y verificación", "estándares internacionales de verificación". Usar "metodología de cálculo del ahorro acordada con el cliente".
14. No inventar cifras: lo que falta se marca [A CONFIRMAR].
15. Datos de clientes nunca en Git. Tests con datos sintéticos o anonimizados; los casos reales viven en ref/.
16. No tocar fórmulas del modelo Matho. No mezclar con la línea ESCO PYMES.

## Forma de trabajo
- Un hito por vez (ref/docs/brief.md). Primero plan, después código, después tests.
- Tests con pytest. Un hito no se cierra con tests en rojo.
- Al terminar un hito: resumen de qué se hizo, resultados de tests y commit.
- Respuestas cortas, en español rioplatense.

## Stack del MVP
Python 3.11+, core/ (cálculo), api/ (FastAPI), ui/ (Streamlit), SQLite, pytest.
