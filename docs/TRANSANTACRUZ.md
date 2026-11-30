# Instancia Transantacruz

## Propósito

La instancia `transantacruz` es el informe de facturación de la unidad de
transporte del grupo. Reproduce, sobre la base de SIGREP, el libro de Excel que
el negocio mantenía a mano («Informe Facturación Transantacruz»): meta anual y
su cumplimiento, facturación mensual contra meta, acumulado, Pareto de clientes,
facturación por placa, escenarios de cierre y hallazgos de control.

Es una instancia independiente, con base propia, como Grupo Santacruz. No
consulta SIESA: su origen es **Avansat**, el sistema de despachos.

## Base de datos

```text
SIGREP_UNIDAD=transantacruz
SIGREP_DB_URL_TRANSANTACRUZ=postgres://USUARIO:CLAVE@HOST:5432/sigrep_transantacruz
```

El contenedor ejecuta `alembic upgrade head` al arrancar; la migración `0021`
crea las tablas `tsc_*`. Para dejar un administrador:

```powershell
python -m app.infrastructure.semilla --unidad transantacruz --administrador
```

## Origen del dato

Avansat exporta el movimiento contable de la cuenta **41450501** (*Servicio de
transporte*) como un `.xlsx` con un encabezado libre de varias filas y después
una fila de cabecera:

```text
Fecha | Cliente | NIT | Tipo comprobante | Comprobante | Agencia |
Tipo documento | Documento | Detalle | Saldo anterior | Débito | Crédito
```

Hay **una línea por remesa facturada**. La factura es `Documento` (`FE1105`); la
remesa va dentro de `Detalle` (`FACTURA NRO. FE1105, REMESA NRO. REM10103`). Una
reversión llega como `Tipo comprobante = REVERSION DE FACTURAS`, con el mismo
número de factura y el importe en `Débito`.

Reglas de la carga (`app/application/services/tsc_ingesta_service.py`):

- **Neto = crédito − débito.** Las reversiones se guardan marcadas, no se
  restan a mano; sumando netos la factura revertida vale cero.
- **Reemplazo por factura.** Se borran y reinsertan las facturas que trae el
  archivo; las que no trae se conservan. Avansat exporta el acumulado del año,
  así que una exportación completa deja la base idéntica al origen y una
  parcial no vacía la historia.
- **Rechazos con motivo.** Las filas que el lector no interpreta quedan en
  `tsc_rechazos_ingesta` (fila, campo, valor, motivo).
- **La placa no viene en el archivo.** Avansat no exporta el centro de costo. La
  asignación remesa → vehículo vive en `tsc_remesas_vehiculo` y sobrevive a las
  recargas. Se llena desde la pantalla Vehículos (una a una o en lote) o
  importando un libro con las columnas `Remesa` y `Centro de costo` (la hoja
  `Datos` del informe histórico). `Administrativo - Pri` es un centro de costo
  más: agrupa lo que no va en vehículo propio.

## Parámetros

Por año (`tsc_parametros_anio`): **meta anual** y **descuento del escenario
conservador** (10 % por defecto). La meta mensual es la anual dividida entre
doce. Sin meta fijada, los indicadores de cumplimiento viajan en `null` y la
pantalla lo dice; no se publican ceros.

## Cálculos

Todos en `app/application/services/tsc_reportes_service.py`, con los nombres del
libro:

| Indicador | Fórmula |
|---|---|
| Meta proporcional al corte | meta anual × días transcurridos ÷ días del año |
| Brecha vs ritmo | neto acumulado − meta proporcional |
| Índice de avance | neto acumulado ÷ meta proporcional (1,00 = en meta) |
| Cumplimiento mensual | neto del mes ÷ meta mensual |
| Tendencia lineal | recta de mínimos cuadrados del neto contra el número de mes, sobre los meses cerrados (SLOPE / INTERCEPT / RSQ) |
| Coeficiente de variación | desviación estándar muestral ÷ promedio de los meses cerrados |
| HHI | Σ (participación × 100)², escala 0–10 000; > 2 500 es concentración alta |
| Escenario conservador | real de los cerrados + (promedio × (1 − descuento)) × meses restantes |
| Escenario base | real + promedio × meses restantes |
| Escenario optimista | real + promedio de los últimos 7 cerrados × meses restantes |
| Promedio requerido | (meta − real) ÷ meses restantes |

«Mes cerrado» es todo mes anterior al del corte. El mes del corte se marca
`parcial` y no entra en la estadística.

Los hallazgos de control (`/control`) son automáticos: consecutivos faltantes,
reversiones, facturas de valor bajo (< $100 000) y atípicamente altas (media +
3σ), fechas fuera de secuencia (más de 30 días respecto a la mediana de las
vecinas de numeración), facturación en bloques, remesas sin placa y
concentración de clientes.

## API

Prefijo `/api/v1/transantacruz`. Todos los endpoints exigen que la unidad del
token sea `transantacruz` (403 en otro caso).

| Método | Ruta | Rol |
|---|---|---|
| GET/PUT | `/parametros?anio=` | lectura / ANALISTA |
| GET | `/dashboard`, `/clientes`, `/vehiculos/facturacion`, `/control`, `/facturas`, `/facturas/{factura}/remesas` | lectura |
| GET/POST/PUT | `/vehiculos`, `/vehiculos/{id}` | lectura / ANALISTA |
| GET | `/remesas/sin-placa` | lectura |
| PUT | `/remesas/placa` | ANALISTA |
| POST | `/remesas/placa/importar` | ANALISTA |
| POST | `/ingesta/archivo` | ANALISTA |
| GET | `/ingesta/corridas` | lectura |
| GET | `/ingesta/corridas/{id}/rechazos` | GERENTE |

## Pantallas

Dashboard, Clientes, Vehículos, Facturas, Control de calidad, Ingesta desde
Avansat y Usuarios. El único filtro es el año (`?anio=`). La instancia usa el
estilo gerencial (`data-estilo="gerencial"`), igual que Agropecuaria y Grupo
Santacruz.
