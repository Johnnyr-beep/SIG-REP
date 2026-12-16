# Contrato de API — SIGREP v1

Base: `/api/v1`. Autenticación JWT `Bearer`, igual que GSC ONE.
Este archivo es **vinculante** para backend y frontend. Ningún lado cambia un
nombre de campo sin actualizarlo aquí primero.

## Convenciones

- Fechas: `YYYY-MM-DD`. Períodos: `YYYY-MM`.
- **Los importes y cantidades viajan como `string`**, no como `number`:
  `"3278067652.00"`. `Decimal` no sobrevive a un `float` de JavaScript y estos
  son montos de mil millones. El frontend formatea; nunca opera aritmética
  sobre ellos.
- Los porcentajes viajan como fracción decimal en `string`: `"0.2885"` = 28.85 %.
- Un indicador indefinido (división por cero, sin dato) viaja como `null` y se
  pinta «—». Nunca `0`.
- Errores: `{ "detalle": "...", "codigo": "..." }` con el manejador de
  `core/errors.py` portado de GSC ONE.

## Autenticación

```
POST   /auth/acceso            {usuario, clave} -> {token_acceso, token_refresco, tipo}
POST   /auth/refrescar         {token_refresco} -> {token_acceso}
GET    /auth/yo                -> {id, usuario, nombre, rol, puntos_venta[]}
```

Roles: `ADMIN`, `GERENTE`, `ANALISTA`, `JEFE_PDV`, `CONSULTA`.

`ADMIN` es superusuario del negocio **y** el unico que administra cuentas; los
otros cuatro no entran en `/usuarios`. Ver la seccion Usuarios.

## Catálogos

```
GET    /catalogos/grupos                 -> [{id, codigo, nombre}]
GET    /catalogos/puntos-venta           -> [{id, codigo_co, nombre, grupo, zona, activo, presupuestado}]
GET    /catalogos/categorias             -> [{id, codigo, nombre, orden}]
GET    /catalogos/zonas                  -> [{id, nombre, puntos_venta[]}]
GET    /catalogos/mapeo-categorias       -> [{texto_siesa, categoria}]
POST   /catalogos/mapeo-categorias       (ANALISTA) crear/actualizar mapeo
```

## Calendario de días hábiles

```
GET    /calendario?periodo=2026-08
       -> [{zona, dias_habiles, dias_trabajados, ideal, fecha_corte}]
PUT    /calendario/{zona_id}?periodo=2026-08
       (ANALISTA) {dias_habiles, dias_trabajados?}   dias_trabajados null = derivado
```

`dias_habiles` y `dias_trabajados` son decimales con un decimal (`"27.5"`).

## Presupuesto

```
GET    /presupuesto?periodo=2026-08&punto_venta=405
       -> [{punto_venta, categoria, monto, kilos, actualizado_en, actualizado_por}]
GET    /presupuesto/empleados?punto_venta=405
  -> {punto_venta, nombre, numero_empleados}
PUT    /presupuesto/empleados  (ANALISTA)
  {punto_venta_id, numero_empleados}
PUT    /presupuesto  (ANALISTA)
       {periodo, punto_venta_id, categoria_id, monto, kilos, motivo}
POST   /presupuesto/carga-masiva  (ANALISTA)  multipart .xlsx/.csv
       -> {aceptadas, rechazadas, errores:[{fila, motivo}]}
GET    /presupuesto/historial?periodo=&punto_venta=
       -> [{cuando, quien, campo, valor_anterior, valor_nuevo, motivo}]
POST   /periodos/{periodo}/cerrar    (GERENTE)
GET    /periodos                     -> [{periodo, cerrado, cerrado_por, cerrado_en}]
```

## Reportes — el núcleo

Todos aceptan los mismos filtros:
`periodo` (obligatorio), `hasta` (fecha de corte, por defecto hoy),
`grupo`, `punto_venta`, `categoria`, `medida` = `valor` | `kilos`.

### `punto_venta` admite varios códigos

`?punto_venta=402,405,603` — códigos C.O. separados por coma. Vale en los
**cuatro** reportes (tablero, cumplimiento, venta diaria y clientes) y en
`/exportar`: es el mismo control de la misma barra de filtros, y sería raro que
se comportara distinto según la pantalla. La venta facturada por canal se
documenta aparte: es mensual y no admite estos filtros POS.

- **Un solo código y la ausencia se comportan exactamente como antes.**
  `?punto_venta=405` es la lista de uno. `?punto_venta=` y `?punto_venta=,,`
  equivalen a no enviar el filtro: una barra que se vacía no pide el punto de
  código «».
- Los espacios se recortan y los repetidos se descartan: `402,402` es `402`.
- Un código que no existe sencillamente no casa con ninguna fila. No es un
  validador de catálogo y no devuelve 404 por eso.
- **Estrecha, jamás ensancha.** El filtro se cruza con el alcance del usuario
  con `AND`. Un `JEFE_PDV` con alcance sobre 402 que pida `402,405,413` recibe
  **solo 402**; si pide `405,413`, recibe la respuesta vacía —consolidado en
  cero, sin filas—, nunca la compañía entera. Pedir puntos ajenos no es una
  forma de pedir permiso.

```
GET /reportes/tablero?periodo=2026-08
```
```json
{
  "periodo": "2026-08",
  "fecha_corte": "2026-08-09",
  "variacion_proyeccion_presupuesto": "-0.0107",
  "fecha_corte_mes_anterior": "2026-07-09",
  "medida": "valor",
  "venta_mes_anterior": "4900000000.00",
  "variacion_venta_mes_anterior": "0.1012",
  "venta_cierre_mes_anterior": "15000000000.00",
  "variacion_proyeccion_mes_anterior": "0.3185",
  "venta_promedio_desde_mayo": "4200000000.00",
  "mes_ultimo_cerrado_promedio": 10,
  "venta_mayo": "5000000000.00",
  "venta_ultimo_mes_cerrado": "4000000000.00",
  "variacion_venta_mayo_a_ultimo_mes": "-0.2000",
  "variacion_proyeccion_vs_promedio_desde_mayo": "3.7112",
  "margen_parcial_valor": "1830000000.00",
  "margen_parcial_porcentaje": "0.3391",
  "cobertura_costo_parcial": "0.8743",
  "lineas_con_costo": 30439,
  "lineas_totales": 34825,
  "consolidado": {
    "presupuesto": "20000000000.00",
    "venta": "5396105548.00",
    "cumplimiento": "0.2698",
    "ideal": "0.2727",
    "brecha": "-0.0029",
    "semaforo": "AMARILLO",
    "proyeccion": "19787053234.00",
    "cumplimiento_proyectado": "0.9893",
    "venta_diaria_promedio": "599567283.00",
    "venta_diaria_requerida": "730494972.00",
    "venta_anio_anterior": "4200000000.00",
    "crecimiento": "0.2848",
    "margen_valor": "1830000000.00",
    "margen_porcentaje": "0.3391",
    "dias_habiles": "27.5",
    "dias_trabajados": "7.5"
  },
  "grupos": [ { "codigo": "001", "nombre": "GRUPO 1", ...mismos campos } ],
  "ventas_anuales": {
    "anio": 2026,
    "filas": [
      { "punto_venta": "402", "nombre": "MALAMBO",
        "valores": ["100.00", "0.00", "... doce meses"], "total": "100.00" }
    ],
    "totales_mensuales": ["100.00", "0.00", "... doce meses"],
    "total": "100.00"
  },
  "sin_presupuesto": [ { "codigo_co": "432", "nombre": "EVENTOS BUCARAMANGA", "venta": "..." } ]
}
```

`fecha_corte_mes_anterior` y `venta_mes_anterior` comparan el consolidado con
el mismo día del mes inmediatamente anterior, usando los mismos filtros y PDV
visibles. Si ese período no existe, los tres campos del comparativo son `null`.
`variacion_venta_mes_anterior` es
`(venta actual - venta anterior) / venta anterior`; es `null` cuando la venta
anterior es cero.
`venta_cierre_mes_anterior` contiene el cierre completo del período anterior y
`variacion_proyeccion_mes_anterior` compara la proyección del período actual
con ese cierre: `(proyección actual - cierre anterior) / cierre anterior`.
La variación es `null` si no existe el período anterior, el cierre es cero o no
se puede calcular la proyección.
`variacion_proyeccion_presupuesto` es el cumplimiento proyectado menos uno y se
publica como decimal (`-0.1980` equivale a `-19,80 %`). Es `null` si la
proyección no se puede calcular.
`venta_promedio_desde_mayo` calcula el promedio mensual de mayo al último mes
completo anterior al período consultado. Enero–abril, el mes en curso y años
anteriores quedan excluidos. `mes_ultimo_cerrado_promedio` identifica ese mes;
`venta_mayo` y `venta_ultimo_mes_cerrado` permiten verificar la comparación.
`variacion_venta_mayo_a_ultimo_mes` es
`(venta último mes cerrado - venta mayo) / venta mayo`; es `null` si falta la
base de mayo o no hay dos meses cerrados para comparar.
`variacion_proyeccion_vs_promedio_desde_mayo` compara la proyección al cierre
con el promedio mensual desde mayo: `(proyección / promedio) - 1`; se publica
como decimal, que la interfaz muestra como porcentaje, y es `null` si falta
alguna base o el promedio es cero.
`margen_parcial_valor` y `margen_parcial_porcentaje` se calculan solo con las
líneas que traen costo. No sustituyen el margen total: `cobertura_costo_parcial`
es la fracción de líneas con costo sobre `lineas_totales`, y ambos conteos se
devuelven para que la tarjeta identifique claramente el alcance del margen. En
`/reportes/cumplimiento`, las filas de PDV y categoría incluyen estos mismos
campos parciales; las columnas `Margen*` y `Margen %*` usan ese valor parcial.

`ventas_anuales` presenta los doce meses del año de `periodo`, en la medida
solicitada (`valor` o `kilos`). Cada fila incluye el total del punto y el bloque
incluye el total de cada mes y el total anual. Respeta los filtros de grupo,
punto de venta y categoría, además del alcance del usuario; usa la historia
manual solo cuando ese punto no tiene transacciones en el mes.

El bloque de indicadores de `consolidado` se llama **`FilaIndicadores`** y se
repite idéntico en todos los niveles. Backend: un solo esquema Pydantic.
Frontend: un solo tipo y un solo componente de fila.

```
GET /reportes/cumplimiento?periodo=2026-08[&grupo=001]
  -> { fecha_corte, medida, consolidado: FilaIndicadores,
       filas: [ {punto_venta, numero_empleados, ...FilaIndicadores,
                 categorias: [ {categoria, ...FilaIndicadores} ]} ] }
     En las filas de punto de venta y en `consolidado`, `FilaIndicadores` trae
     además `numero_documentos` (facturas del corte, de
     `numero_documentos_diarios`) y `ticket_promedio` (`venta ÷ facturas` en la
     medida activa). Las categorías no tienen conteo de facturas y van en
     `null`; con filtro de categoría se publica el conteo pero no el ticket.

GET /reportes/venta-diaria?periodo=2026-08[&desde=2026-07-25&hasta=2026-08-05]
    -> ver el bloque «Venta diaria» más abajo

GET /reportes/clientes?periodo=2026-08&por=cliente|vendedor|canal|condicion_pago
    -> { filas: [ {clave, nombre, venta, kilos, margen_porcentaje, participacion} ] }

GET /reportes/clientes/canales-facturados?periodo=2026-09
  -> { periodo, periodo_solicitado, total_venta,
     filas: [ {canal, venta, participacion} ] }

GET /reportes/costos?periodo=2026-11[&grupo=&punto_venta=&categoria=]
  -> { consolidado, grupos, puntos_venta, categorias, productos,
       ultimo_costo_actualizado_en, parametros_calculo }
     cada fila: venta, kilos, venta_por_kilo, costo, costo_por_kilo, costo_porcentaje,
                margen_valor, margen_porcentaje, cobertura_costo,
                lineas, lineas_con_costo, lineas_costo_estimado,
                ultimo_costo_kilo, ultimo_costo_fecha, ultimo_costo_cobertura

GET  /reportes/costos/ultimo-costo/estado      -> {actualizado_en, registros, referencias, ...}
POST /reportes/costos/ultimo-costo/actualizar?desde=&hasta=   (ANALISTA/GERENTE, ≤ 92 días)

GET  /reportes/precios-pdv?punto_venta=        (PERMISO_CONSULTAR_PRECIOS_PDV)
  -> { listas: [{columna, etiqueta, codigo_co, punto_venta}],
       categorias, total_items_fuente,
       items: [{companias, referencia, descripcion, unidad, categoria,
                precio_base, precios: {columna: precio}}] }

GET /reportes/{cualquiera}/exportar?...   -> .xlsx (mismos filtros)
```

**Lista de precios por punto de venta (Carnes).** Lee en vivo
`GET /ventas/precios-pdv` de la API de consulta (caché de 10 min): una fila
por ítem y compañía (4, 6 y 7) con una columna por lista de precios
(`TPV_MALAMBO`, `PDV_LA93`, `TPV_OLAYA`…). Cada compañía trae precio solo en
sus propias listas, así que las filas de una misma referencia se **fusionan**
en un ítem con todas sus columnas (`companias` dice cuáles la traen). Las
columnas se rotulan con el punto de SIGREP que les corresponde
(`LISTAS_PRECIOS` en `infrastructure/fuentes/precios_pdv.py`; `TPV_SOLEDAD`
es La Granja 403; Cartagena tiene dos listas sobre el 415) y una columna nueva
que SIESA agregue se muestra con su nombre crudo y sin punto. El alcance de un
JEFE_PDV recorta las columnas a sus puntos y descarta los ítems que no tienen
precio en ninguna de ellas; `punto_venta` estrecha igual. La pantalla busca,
filtra y compara (mínimo/máximo por fila) en el cliente.

**Último costo de ingreso (Carnes).** `ultimo_costo_kilo` es el costo unitario
de la última entrada del producto **al punto de venta** según el kardex de
SIESA (`/ventas/movimientos-inventario`, compañías 4, 6 y 7; solo los tipos de
documento `EIN`, `EXC` y `EAC`: los traslados mueven el mismo inventario y no
cuentan). Se guarda por `(punto de venta, referencia)` y solo avanza: una
recaptura de un mes viejo no retrocede el costo vigente. En el producto va
ponderado por los kilos vendidos en cada punto; en punto de venta, grupo,
categoría y consolidado, por los kilos de cada producto; `ultimo_costo_cobertura`
dice qué fracción de los kilos lo respalda. Se actualiza solo al terminar cada
corrida de `POST /ingesta/ejecutar` en Carnes y a mano con el `POST` de arriba.
`costo_por_kilo` es `costo ÷ kilos`, solo con costo completo.

**Costo estimado de las ventas sin acumular (Carnes).** `costos-razon-social`
entrega `PrecioCosto = 0` en el 100 % de las filas con `Origen = SIN ACUMULAR`:
SIESA todavía no les corrió el costeo (el kardex de esos días no tiene salidas
de venta). Para que el margen del mes en curso no quede en «—» varios días, la
ingesta asigna a esas líneas un costo **estimado**: el costo unitario que SIESA
asignó por última vez a esa referencia en ese punto (la venta acumulada más
reciente del par en los últimos 45 días, `Σ costo ÷ Σ kilos` de ese día; un
cero asignado por SIESA, como el de DOMICILIO, cuenta como cero) o, si no hay,
su último costo de entrada del kardex; × kilos. El snapshot de
`inventario-pdv` se descartó como fuente: sus existencias cercanas a cero con
costo total sin drenar daban costos unitarios de hasta 60 veces el real. La
línea queda con
`costo_estimado = true`, su `margen_siesa` se descarta y la corrida lo cuenta en
`mensaje`. Las líneas acumuladas sin costo y las pendientes sin con qué estimar
siguen en `NULL` (§4.4). `lineas_costo_estimado` dice cuántas líneas de cada
fila del reporte llevan costo estimado; al reingerir el día ya acumulado entra
el costo real de SIESA y vuelven a cero.

`semaforo`: `VERDE` | `AMARILLO` | `ROJO` | `SIN_PRESUPUESTO`.

Las respuestas de reportes POS incluyen `parametros_calculo` con `dias_habiles`,
`dias_trabajados`, `fecha_corte` y `umbrales` — para que la pantalla pueda
mostrar de dónde sale cada número (§4.2 de la especificación). El reporte
facturado por canal consulta el mes completo en SIESA y no tiene corte diario,
filtros por grupo, punto de venta, categoría ni medida. No se ofrece a usuarios
con alcance restringido por PDV porque la fuente no identifica el punto POS. Si
el mes solicitado no tiene filas, retrocede hasta 12 meses y devuelve el último
mes disponible en `periodo`; `periodo_solicitado` conserva la elección original.

### Inteligencia gerencial

```
GET /reportes/inteligencia-gerencial?periodo=2026-11[&hasta=&grupo=&punto_venta=&categoria=]
```

Permiso `PERMISO_CONSULTAR_INTELIGENCIA_GERENCIAL`. **El mismo contrato y el
mismo motor** que `GET /agro/inteligencia-gerencial` (ver la sección de
Agropecuaria para los bloques y sus reglas); `unidad` vale `carnes`. Lo que
cambia son las entradas: los ejes de incumplimiento son `punto_venta` y
`grupo` (del cumplimiento y del tablero), el costo de referencia del precio
es el **costo promedio de facturación por kilo** —no hay último costo de
ingreso—, por lo que la alerta de precio solo señala productos *al costo*
(margen entre 0 y 5 %) y la de margen negativo los que pierden; y la
frecuencia se vigila en **todos los productos** (un corte que se vendía a
diario y desaparece es un quiebre de inventario). La historia de quince meses
respeta el perímetro del reporte: grupo, puntos pedidos, categoría y alcance
del usuario.

**Año anterior sin detalle.** Cuando el mismo mes del año anterior no tiene
líneas de venta pero sí total mensual en «Venta del año anterior» (historia
manual), `diagnostico.anio_anterior` viaja con `base = "mes_completo"`:
`venta` es el mes entero (la misma cifra que el tablero usa para
«Crecimiento», con sus reglas de alcance) y `variacion_venta` compara el
**cierre proyectado** del mes actual contra él; kilos y margen no se publican.
Con detalle diario, `base = "mismo_dia"` y la comparación es al mismo día.

### Venta diaria

```
GET /reportes/venta-diaria?periodo=2026-08
GET /reportes/venta-diaria?periodo=2026-08&desde=2026-07-25&hasta=2026-08-05
```

```json
{
  "periodo": "2026-08",
  "fecha_corte": "2026-08-05",
  "desde": "2026-07-25",
  "hasta": "2026-08-05",
  "medida": "valor",
  "periodos": ["2026-07", "2026-08"],
  "fechas": ["2026-07-25", "...", "2026-08-05"],
  "presupuesto_diario_por_pdv": { "405": "60000.00" },
  "presupuesto_diario_por_periodo": {
    "2026-07": { "405": "40000.00" },
    "2026-08": { "405": "60000.00" }
  },
  "filas": [
    { "punto_venta": "405", "nombre": "LA43",
      "valores": ["50200928.00", null, "..."], "total": "..." }
  ],
  "totales": {
    "valores": ["50200928.00", null, "..."],
    "total": "...",
    "presupuesto_diario": "60000.00",
    "presupuesto_diario_por_periodo": { "2026-07": "40000.00", "2026-08": "60000.00" }
  },
  "parametros_calculo": { "...": "..." }
}
```

#### La fila de totales

`totales` es la suma, día a día, de **las filas que la respuesta publica**, más
su total del período o del rango. Va en un **campo propio** y no como una fila
más de `filas`, a propósito: mezclada, la pantalla tendría que reconocerla por
su nombre (`punto_venta == "TOTAL"`) y esa convención se rompe el día que
alguien bautice así un punto de venta.

- Respeta el filtro: si se piden tres puntos, el total es el de esos tres.
- Respeta el alcance: un `JEFE_PDV` recibe el total de sus puntos.
- `valores[i]` es `null` en un día sin venta registrada en **ningún** punto —lo
  mismo que en las filas—, que no es lo mismo que un día que sumó cero.
- `presupuesto_diario` es `Σ (P_i / H_i)`: la suma de las líneas de referencia
  de las filas, **no** el presupuesto agregado partido por unos días
  ponderados. Cada punto tiene el calendario de su zona y la venta diaria
  esperada de la compañía es la suma de las de sus puntos; con cualquier otra
  fórmula la fila de totales no cuadraría con las que tiene encima.
  Es `null` si ningún punto tiene presupuesto parametrizado, y también si
  alguno lo tiene y su zona no tiene días hábiles: ahí el término es
  incalculable y sumar solo el resto publicaría una referencia más baja que la
  real con pinta de completa (§7).

#### El rango `desde` / `hasta`

Sin `desde` no cambia nada: manda `periodo`, las columnas van del día 1 a la
fecha de corte y `hasta` sigue siendo esa fecha de corte. Es el modo de
siempre.

Con `desde`, `hasta` pasa a ser el **último día del rango** y se toma tal cual,
sin recortarlo contra el mes de `periodo` —recortarlo cortaría en seco el rango
que cruza de mes, que es justo lo que esto viene a resolver—. Sin `hasta`, el
rango se cierra en hoy.

`desde`, `hasta`, `fechas` y `periodos` viajan **en los dos modos**, de manera
que la respuesta es autodescriptiva y la pantalla no necesita saber cuál se
usó. `fecha_corte` coincide siempre con `hasta`.

El **Resumen del corte** de Venta diaria y de Venta diaria de Asadero muestra
la venta acumulada de todas las fechas de la respuesta, no solo el último día.
El presupuesto del rango suma la referencia diaria de cada fecha usando su
propio mes; el cumplimiento es venta acumulada / presupuesto del rango.
Los documentos se suman únicamente si hay conteo para todos los días; de lo
contrario, documentos y ticket promedio quedan en «—» para no publicar un
conteo parcial como si estuviera completo. Un rango sin venta registrada
conserva «—», distinto de una venta registrada con importe cero.

**El presupuesto es mensual (§3.3), y el rango puede no serlo.** Un rango del
25 de julio al 5 de agosto tiene **dos** líneas de referencia distintas y las
dos son correctas:

- `presupuesto_diario_por_periodo` trae una por período tocado. La referencia
  de un día sale de la entrada de **su propio mes**: un día de julio no se mide
  contra el presupuesto de agosto. El código de período de una fecha es su
  prefijo `YYYY-MM`, así que la pantalla no necesita nada más para cruzarlos.
- `presupuesto_diario_por_pdv` es la referencia del **período de la petición**
  y equivale siempre a `presupuesto_diario_por_periodo[periodo]`. Con el rango
  dentro de un solo mes —el caso normal— hay una única entrada y los dos
  campos dicen lo mismo.
- Un período que el rango toca y que **no está abierto** en el sistema publica
  sus referencias en `null`: sin período no hay presupuesto ni calendario, y un
  cero cómodo sería inventarlos. Sus columnas salen vacías, que es lo correcto:
  tampoco puede haber venta ingerida.

`periodo` sigue siendo obligatorio y es el **período de referencia**: de él
salen `parametros_calculo` y `presupuesto_diario_por_pdv`. Envíe como `periodo`
el mes al que pertenece `hasta`.

#### Los dos rechazos del rango

| Situación | HTTP | `codigo` |
|---|---|---|
| `desde` posterior a `hasta` | 422 | `rango_invertido` |
| más de **92 días** entre `desde` y `hasta` | 422 | `rango_excesivo` |

El rango invertido **se rechaza**; no devuelve la tabla vacía que saldría de
forma natural, porque eso haría pasar un error de captura por «no hubo ventas».

El tope son **92 días, un trimestre**, y el límite es inclusivo: 92 entran, 93
no. El reporte pinta un día por columna —31 ya llenan una pantalla y un año son
366—, así que el tope está donde deja de tener sentido dibujarlo, no donde deja
de poder calcularse. Un trimestre cubre el mes en curso más los dos anteriores,
que es el corte que el negocio pide de verdad. Para horizontes mayores están el
tablero y el cumplimiento, que agregan por período en lugar de por día.

El error dice el tope y los días pedidos, para no tener que adivinarlo a base
de reintentos:

```json
{
  "detalle": "El rango pedido son 365 días y el máximo del reporte de venta diaria es 92. ...",
  "codigo": "rango_excesivo",
  "detalles": { "dias_solicitados": 365, "maximo_dias": 92 }
}
```

## Ingesta

```
POST   /ingesta/ejecutar   (ANALISTA) {desde, hasta, fuente: "siesa"|"excel"}
POST   /ingesta/archivo    (ANALISTA) multipart .xlsx
GET    /ingesta/corridas   -> [{id, cuando, quien, fuente, desde, hasta, estado,
                                filas_leidas, aceptadas, rechazadas, duracion_ms}]
GET    /ingesta/corridas/{id}/rechazos -> [{fila, campo, valor, motivo}]
```

## Usuarios · administracion de cuentas

Solo el rol `ADMIN`. Los otros cuatro reciben 403 en todo este bloque, `GERENTE`
incluido: ve todas las cifras de la compania y no reparte accesos.

`ADMIN` es ademas **superusuario del negocio** — entra en reportes, presupuesto,
calendario e ingesta como `GERENTE`. Decision del 18-ago-2026: Sistemas necesita
diagnosticar por si mismo si un reporte muestra bien los datos, sin pedir
prestada una cuenta de gerencia.

```
GET    /usuarios[?rol=&activo=]
       -> [{id, usuario, nombre, email, rol, activo, debe_cambiar_password,
            bloqueado, ultimo_acceso, creado_en, puntos_venta[]}]

POST   /usuarios                    {usuario, nombre, email?, rol, puntos_venta[]}
       -> 201 {usuario: {...}, clave_provisional}

PATCH  /usuarios/{id}               {nombre?, email?, rol?}
PUT    /usuarios/{id}/puntos-venta  {puntos_venta: ["402", ...]}   REEMPLAZA la lista
POST   /usuarios/{id}/activar
POST   /usuarios/{id}/desactivar
POST   /usuarios/{id}/restablecer-clave  -> {id, usuario, clave_provisional}

GET    /usuarios/auditoria[?usuario_id=&limite=]
       -> [{cuando, accion, usuario, actor,
            campo, valor_anterior, valor_nuevo, ip_origen}]
```

En la auditoria, `usuario` es **la cuenta administrada** y `actor` **quien
ejecuto la operacion**. Se nombran asi y no `quien`/`sobre_quien` —como decia
una version anterior de este archivo— porque es lo que devuelve el backend; la
divergencia la detecto el frontend al tipar la tabla y dejarla en blanco.
`campo`, `valor_anterior` y `valor_nuevo` recomponen el cambio concreto
(«rol: GERENTE -> ANALISTA»); van vacios en las acciones que no modifican un
campo, como activar o restablecer la clave.

### Las seis reglas, y por que existen

1. **Nadie se administra a si mismo** — 403 `sin_autoadministracion`. Un `ADMIN`
   no cambia su rol, no se desactiva y no se amplia el alcance. Sin esto el rol
   es decorativo: cualquiera se otorga lo que quiera.
2. **Siempre queda un `ADMIN` activo** — 409 `ultimo_admin_activo` al desactivar
   o degradar al ultimo. Es la proteccion contra quedarse fuera del sistema sin
   ninguna cuenta capaz de volver a crear administradores.
3. **No hay borrado, hay baja.** Las acciones de un usuario estan referenciadas
   en `presupuesto_historial` y en `corridas_ingesta`; borrarlo destruiria el
   rastro que §3.3 existe para conservar.
4. **Toda operacion queda registrada** con quien, sobre quien, que y cuando.
   Un permiso concedido sin rastro no se puede auditar.
5. **La clave provisional se muestra una sola vez.** La genera el servidor, se
   guarda solo como hash Argon2id, no vuelve a aparecer en ninguna respuesta ni
   en ningun log, y obliga a cambiarla en el siguiente acceso. Si se pierde
   antes de entregarla, el remedio es `restablecer-clave`.
6. **Ninguna respuesta devuelve el hash**, ni siquiera al `ADMIN`.

`PUT /usuarios/{id}/puntos-venta` **reemplaza** el alcance completo: lo que se
envia es lo que queda. Asignar es mandar la lista con el codigo de mas; quitar,
con el codigo de menos; y `[]` deja al usuario sin ninguno. Sin reemplazo, quitar
un punto seria imposible.

## Agropecuaria — `/agro`

La unidad agropecuaria (compañía 3) tiene su propio bloque y no es una variante
de los reportes de arriba: mide otras dimensiones —centro de operación, especie,
tipo comercial, tipo de ítem, grupo, vendedor, cliente y producto— y presupuesta
de otra forma. Las convenciones generales (§ Convenciones) se aplican tal cual y
no se repiten aquí.

Todos los reportes aceptan los mismos filtros:
`periodo` (obligatorio), `hasta` (fecha de corte, por defecto hoy), `desde`,
`centro` (varios códigos separados por coma), `tipo_item`, `especie`,
`tipo_comercial` (claves del catálogo separadas por coma, p. ej.
`especie=RES,CERDO`) y `medida` = `valor` | `kilos`.

`centro` se comporta como `punto_venta` en carnes: **estrecha, jamás ensancha**,
y vacío equivale a no filtrar —una barra que se limpia no pide el centro de
código vacío—. `tipo_item`, `especie` y `tipo_comercial` siguen la misma regla:
una clave desconocida deja el reporte vacío en vez de caer a «todos», y las
claves se normalizan como en la ingesta (`res` y `RES` piden lo mismo). Las
opciones salen de `GET /agro/dimensiones?tipo=…`, que basta con cualquier
permiso de consulta de Agropecuaria. No entran en `serie-mensual`, que no los
declara: la tendencia anual se compara contra el presupuesto por dimensión y
ese presupuesto no se reparte por especie ni por tipo comercial.

### Cuatro cosas que hay que entender antes de consumirlo

**1. El presupuesto no tiene un total global, y es deliberado.** Las cuatro
dimensiones presupuestables —`vendedor`, `centro_operacion`, `especie`,
`tipo_comercial`— son **cuatro repartos del mismo dinero**, no cuatro metas.
Sumar dos daría el doble de la meta; sumar las cuatro, el cuádruple. Una
pantalla que necesite el presupuesto de la compañía **elige una dimensión**, que
es justo la operación correcta. Por eso `GET /agro/presupuesto` devuelve una
entrada por dimensión, cada una con **su** total, y no existe ningún campo por
encima que las agregue.

Cuando los cuatro repartos no coinciden, hay un error de captura, y eso es lo
que publica `GET /agro/presupuesto/cuadre`. **El sistema no lo corrige**:
repartir la diferencia sería inventarse la meta de alguien. La publica —ahí y
dentro de `parametros_calculo` de *todos* los reportes— y quien la capturó la
arregla. Va en todos los reportes porque un descuadre invalida la lectura de
cualquiera de ellos, y quien mire un cumplimiento tiene derecho a saberlo sin ir
a buscarlo a otra pantalla.

**2. `lineas_facturadas` son líneas, no documentos ni tiquetes.** Una venta de
ocho productos son ocho líneas y **un** documento, y la fuente no entrega el
documento. El nombre es literal: no se aproxima y no se renombra. Ver
`INTEGRACION-SIESA §4.4`.

**3. `TipoItem = IMPUESTO` se ingiere, se guarda marcado y se excluye de todo.**
De todo total, de todo porcentaje y de toda comparación contra presupuesto: no
es venta, es recaudo a nombre de terceros. Se guarda —no se descarta— para poder
conciliar con el origen, y lo que se excluyó se publica en `conciliacion` de
cada reporte. Sumado a la venta publicada da el total bruto del origen.

Lo mismo vale para el **obsequio**: SIESA no lo marca, llega como una línea con
`ValorBruto = 0` y `ValorSubtotal = 0` pero con cantidad o kilos y con costo. En
pesos ya sumaba cero, pero sus kilos, su cliente y su **costo** entraban y
hundían el margen del producto regalado. Desde la migración 0027 se guarda con
`es_obsequio = true` y **queda fuera de todos los reportes de venta** (kilos,
cantidad, costo, clientes); se analiza en `GET /agro/obsequios`. Una línea con
valor cero **y** cantidad cero no es obsequio y no se marca: no suma nada.

**4. Los indicadores que dependen del presupuesto viajan vacíos en los ejes que
no se presupuestan** —`cliente`, `grupo` y `tipo_item`—. Eso es información, no
un hueco por cargar: dice que ahí no hay meta contra la que medir.

### Reportes

```
GET    /agro/resumen?por=<eje>&periodo=&hasta=&desde=&centro=&medida=
       -> {periodo, fecha_corte, medida, por,
           consolidado: <indicadores>,
           filas: [{clave, nombre, ...<indicadores>}],
           parametros_calculo}

GET    /agro/cruce?por=<cruce>&...
       -> {..., ejes: ["vendedor","cliente"],
           consolidado, filas: [{claves:[], nombres:[], ...<indicadores>}],
           truncado, limite, parametros_calculo}

GET    /agro/cruce/jerarquia?<mismos filtros, sin por>
       -> {periodo, fecha_corte, medida,
           total: <nodo>, vendedores: [<nodo>], parametros_calculo}
          nodo = {clave, nombre, venta, kilos, margen_porcentaje, participacion,
                  hijos: [<nodo>]}   (vendedor → clientes → productos)

GET    /agro/venta-diaria?periodo=&desde=&hasta=&centro=&medida=
       -> {..., desde, hasta, fechas: [],
           presupuesto_diario_por_centro: {"301": "…"|null},
           filas: [{centro, nombre, valores:[], total}],
           totales: {valores:[], total, presupuesto_diario},
           parametros_calculo}

GET    /agro/venta-diaria/seguimiento?<mismos filtros que venta-diaria>
       -> {periodo, desde, hasta, medida, fechas,
           centros: [{centro, nombre, dias: [<dia>], acumulado: <dia>}],
           total: {…igual, todos los centros}, documentos_error, parametros_calculo}
          dia = {fecha, total, canales, cortes, servicios, otros, documentos}

GET    /agro/exportar/{resumen|cruce|venta-diaria}?por=<eje>&<mismos filtros>
       -> libro .xlsx  (RBAC: cualquier rol autenticado)
```

El reporte va **al final** de la ruta de exportación —`/agro/exportar/resumen`,
no `/agro/{reporte}/exportar`— porque un comodín en la primera posición también
capturaría `/agro/presupuesto/cuadre` y `/agro/ingesta/corridas`, que existen. Un
`por` que no pertenezca al enumerado del reporte pedido es **404 con su motivo**,
no 500.

**`/agro/cruce/jerarquia`** es el árbol vendedor → cliente → producto que
pinta la pantalla «Vendedor, cliente y producto» en su segunda opción. A
diferencia de `/agro/cruce`, **no se recorta**: se agrega una vez por la terna
completa (hasta unas 4.500 combinaciones al mes) y se suma hacia arriba, así
que cada cliente es exactamente la suma de sus productos y cada vendedor la de
sus clientes. Cada nodo trae solo venta (en la medida pedida), kilos,
`margen_porcentaje` (regla de costo completo, como siempre) y `participacion`
sobre la venta del corte entero. Los niveles van ordenados por venta.

**`/agro/venta-diaria/seguimiento`** es la lectura de seguimiento del día:
reparte lo facturado de cada centro en `canales` (tipo comercial CANAL),
`cortes` (CORTE), `servicios` (todo lo que SIESA clasifica como tipo de ítem
SERVICIOS: sacrificio, desposte, logística…) y `otros` (subproductos,
embutidos, víveres), que siempre suman `total`; y cuenta `documentos`:
facturas distintas por centro y día leídas en vivo de
`/ventas/facturas-items-cia3` (el centro va como prefijo de `Nro_documento`;
los traslados `TRB` no se cuentan; caché de 10 min por rango). Si esa fuente
falla, el reporte sale igual con `documentos: null` y el motivo en
`documentos_error`.

El bloque `<indicadores>` es el mismo en los siete ejes, en los dos cruces y en
el consolidado:

| Campo | Qué es |
|---|---|
| `venta` | La venta en la medida del reporte (pesos o kilos). |
| `venta_valor` | La venta **siempre en pesos**, aunque se mire en kilos: el margen y la participación son conceptos monetarios. |
| `kilos`, `cantidad` | Magnitudes físicas. |
| `lineas_facturadas` | `int`. Líneas, no documentos (ver arriba). |
| `participacion` | Fracción de la venta total del corte. Recalculada sobre totales, nunca promediada. |
| `margen_valor`, `margen_porcentaje` | `null` si alguna línea no tiene costo. **Puede ser negativo**: la venta a otra compañía del grupo sale así. |
| `presupuesto`, `cumplimiento`, `ideal`, `brecha`, `semaforo`, `proyeccion`, `cumplimiento_proyectado`, `venta_diaria_promedio`, `venta_diaria_requerida`, `dias_habiles`, `dias_trabajados` | Vacíos en los ejes sin meta. `semaforo` viaja como `SIN_PRESUPUESTO`. |

`parametros_calculo` acompaña a **todo** reporte —un número sin origen es el
problema que este proyecto viene a resolver— y trae `fecha_corte`,
`dias_habiles`, `dias_trabajados`, `umbrales`, `dimension_presupuesto`,
`formulas`, `cuadre` y `conciliacion`:

```
conciliacion: {impuesto_valor, impuesto_kilos, impuesto_lineas, nota}
```

**`impuesto_lineas` es `SUM(LineasFacturadas)`, no un conteo de filas**, y por
eso no tiene por qué coincidir con el campo `impuesto` de una corrida de
ingesta, que sí cuenta filas del origen. En la primera carga real fueron **170
filas y 180 líneas**. Se dice aquí porque los dos números se leen juntos al
conciliar contra el ERP, y sin esta nota la diferencia parece diez filas
perdidas.

#### Los cruces cuadran con el total; las filas publicadas, no

La suma de las filas de un cruce es exactamente la venta del corte, porque las
tres dimensiones son obligatorias en la línea: lo que llega sin vendedor, sin
cliente o sin producto entra con su miembro visible —`SIN VENDEDOR`,
`SIN CLIENTE`, `SIN PRODUCTO`— y sigue sumando. Un cruce que descartara los
nulos publicaría menos venta que el resumen y nadie sabría por qué.

Otra cosa es lo que se **publica**. `truncado: true` avisa de que la respuesta
trae solo las primeras `limite` filas por venta. **El consolidado no se trunca**:
es el total del corte entero, para que la participación siga siendo cierta. Por
tanto, con `truncado: true` la suma de la columna de venta **es menor** que el
consolidado, y la diferencia es exactamente la venta de las filas que no
viajaron. En una carga real de siete días, el cruce de tres ejes dejó 198
millones fuera de las 500 filas publicadas: no es una nota al pie.

#### La fila de totales de la venta diaria

Viaja en `totales`, en un campo propio y **no** como una fila más. Mezclada
entre las filas, el consumidor tendría que reconocerla por su nombre, y esa
convención se rompe el día que alguien bautice así un centro.

`totales.presupuesto_diario` es `Σ (Pᵢ / Hᵢ)` sobre los centros —la suma de las
líneas de referencia—, no el presupuesto agregado partido por unos días
ponderados. Es `null` si ningún centro tiene presupuesto, y **también** si alguno
lo tiene y no tiene días hábiles: ahí el término es incalculable, y sumar solo el
resto publicaría una referencia más baja que la real con pinta de completa.

### Inteligencia gerencial

```
GET /agro/inteligencia-gerencial?periodo=2026-11[&hasta=&centro=&tipo_item=&especie=&tipo_comercial=]
    -> {periodo, fecha_corte, diagnostico, incumplimientos, alertas, rentabilidad,
        pronostico: {diario, mensual}, decisiones, filtros}
```

Permiso `PERMISO_AGRO_CONSULTAR_INTELIGENCIA_GERENCIAL`. Siempre en pesos y
por período (`medida` y `desde` no aplican). La respuesta está organizada por
las seis preguntas que debe poder contestar la gerencia en cinco minutos, y
cada bloque publica la regla que lo produjo:

| Pregunta | Bloque | De dónde sale |
|---|---|---|
| ¿Cómo está la empresa? ¿Ganamos o perdemos? | `diagnostico` | El consolidado del resumen (`IndicadoresAgro`) más la comparación **al mismo día** del mes anterior y del mismo mes del año anterior. `estado` ∈ `bien` · `atencion` · `critico` · `sin_datos`; `motivos` lista las reglas aplicadas (semáforo, cierre proyectado < 100 %, margen negativo, caída de venta ≥ 10 %, caída de margen ≥ 5 puntos). |
| ¿Qué áreas incumplen? | `incumplimientos` | Filas en amarillo o rojo del resumen por centro, especie, tipo comercial y vendedor, con `faltante_a_la_fecha = presupuesto × ideal − venta`. Los ejes sin presupuesto se declaran en `ejes_sin_presupuesto`. |
| ¿Dónde hay problemas? | `alertas` | `precio_costo` (venta/kg por debajo del último costo de ingreso, o a menos del 5 % sobre él), `margen_negativo` (costo de facturación), `clientes_en_riesgo` (más del doble de su intervalo habitual de compra sin comprar, mínimo 7 días; intervalo = mediana de los últimos 3 meses), `servicios_baja_frecuencia` (facturado en menos del 60 % de los días esperados según su frecuencia de los 3 meses anteriores). `base` publica los umbrales. Los miembros con venta inferior al 0,1 % del total no entran. |
| ¿Qué decisiones tomar hoy? | `decisiones` | Reglas sobre los bloques anteriores, con prioridad y la ruta de la pantalla donde se profundiza. |
| ¿Qué puede pasar? | `pronostico.diario` | Perfil de venta por día de la semana de los 3 meses anteriores, reescalado por el nivel de este mes (`factor_nivel`, acotado a 0,5–1,5). Publica la curva real + estimada, la meta acumulada lineal y, al lado, la proyección lineal del resumen. |
| | `pronostico.mensual` | Doce meses reales y tres estimados: **estacional** (mismo mes del año anterior × variación interanual de los 3 últimos meses completos) cuando hay año anterior; **promedio móvil** de 3 meses cuando no. El presupuesto mensual solo viaja sin filtros de catálogo. |
| Rentabilidad | `rentabilidad` | Por producto, cliente y vendedor: los 10 de mayor margen en pesos y los 10 de peor margen porcentual entre los que superan la venta mínima. |

Con un filtro de catálogo activo (`especie`, `tipo_comercial`, `tipo_item`) el
presupuesto del consolidado se recorta a esos miembros cuando el plan es de la
misma dimensión, y se vacía cuando no se puede proyectar (la venta de RES
contra el plan de centro no tiene vara). Esto aplica también a
`/agro/reportes/resumen`.

### Inteligencia comercial

```
GET /agro/inteligencia?periodo=2026-12[&hasta=2026-12-03]
    -> {periodo, periodo_anterior, fecha_corte, fecha_corte_anterior, disponible,
        conteo_alertas, alertas, productos_no_solicitados, oportunidades, recomendaciones}
```

Permiso `PERMISO_AGRO_CONSULTAR_INTELIGENCIA_COMERCIAL`. Compara cada cliente
**al mismo día**: del 1 al `fecha_corte` del período contra del 1 al mismo día
del mes anterior (`fecha_corte_anterior`, saturado al último día si ese mes es
más corto). Sin `hasta`, el corte es hoy o el último día del período si ya
cerró. Comparar los tres primeros días de diciembre contra todo noviembre
marcaba como "caída" a casi todos los clientes; esa es la razón del corte.

Cada alerta trae `tipo`, `accion`, `vendedor` (el de la compra más reciente),
`ultima_compra`, `dias_sin_comprar`, `ritmo_dias` (mediana del intervalo entre
días de compra en los 3 meses previos más el actual; `null` con menos de tres
compras) y `productos` (los tres de mayor caída, con venta en ambos cortes):

| `tipo` | Cuándo | `accion` |
|---|---|---|
| `devolucion_neta` | Venta neta del corte negativa (devolvió más de lo que compró). | Revisar con calidad y despacho; confirmar si sigue activo. |
| `suspendio` | Compró en el corte anterior y nada en el actual. | Llamar, con urgencia si `dias_sin_comprar` supera `ritmo_dias`; lista lo que dejó de llevar. |
| `disminuyo` | Venta actual < 80 % de la del corte anterior. | Confirmar cambio de proveedor o facturación pendiente; nombra el producto que más cayó. |
| `producto_no_solicitado` | Producto comprado en el corte anterior y ausente en el actual. | Ofrecerlo en el próximo pedido; indica si el cliente sigue comprando otras cosas. |

Las alertas se ordenan por tipo (devoluciones, suspendidos, caídas) y dentro de
cada uno por lo que el cliente compraba; las listas van recortadas a 100 y
`conteo_alertas` publica el total real por `tipo`. Las `recomendaciones`
anteponen "Revisar devoluciones" cuando existen.

### Presupuesto

```
GET    /agro/presupuesto?periodo=2026-08[&dimension=<dim>]
       -> [{dimension, etiqueta, definido, total_monto, total_kilos,
            filas: [{dimension, clave, nombre, monto, kilos}]}]
PUT    /agro/presupuesto  (ANALISTA)
       {periodo, dimension, clave, etiqueta?, monto, kilos, motivo}
GET    /agro/presupuesto/cuadre?periodo=2026-08
       -> {periodo, cuadra, diferencia_monto, diferencia_kilos, mensaje,
           dimensiones: [{dimension, etiqueta, total_monto, total_kilos}]}
POST   /agro/presupuesto/carga-masiva  (ANALISTA)  multipart .xlsx/.xlsm/.csv
       -> {aceptadas, rechazadas, errores:[{fila, motivo}], cuadre}
GET    /agro/presupuesto/historial?periodo=&dimension=
       -> [{cuando, quien, dimension, clave, campo,
            valor_anterior, valor_nuevo, motivo}]
```

`dimension` es **obligatoria** en el `PUT` y está tipada: sin ella no se sabe en
cuál de los cuatro repartos va la cifra, y ponerla en el que no es descuadra los
dos. El archivo de la carga masiva trae una columna `dimension` **por fila**: las
cuatro en una sola carga. El `cuadre` viaja en la respuesta de la carga a
propósito —el momento de ver que las cuatro descomposiciones no dan lo mismo es
justo después de subirlas, cuando quien lo hizo todavía tiene el archivo
abierto—.

`motivo` es obligatorio y de 5 a 400 caracteres: todo cambio de presupuesto queda
con autor, fecha y motivo (§7), y «ajuste» no sirve para evaluar a nadie seis
meses después.

`definido: false` significa que **nadie ha capturado nada** en esa dimensión. No
es lo mismo que un presupuesto de cero: aquel es una afirmación del negocio y
este es la ausencia de la parametrización.

### Presupuesto mensual ejecutivo

`GET /agro/presupuesto-mensual?periodo=YYYY-MM` conserva los cuatro bloques
heredados y añade `resumen_ejecutivo`. Si ya existe captura ejecutiva directa,
esta tiene prioridad; en meses antiguos el resumen deriva los renglones de la
estructura de gerencia. Comercial excluye los vendedores de Oficina; Oficina
suma esos vendedores y el bloque de Agro Distribución; Distribución suma ambos;
Gran Total suma Distribución y Servicios. Negocios Especiales suma, dentro del
bloque Nacional, solo PriceSmart, Sodexo, Éxito e Inversisa.

La lectura crea el período vacío si aún no existe, para permitir capturar el
presupuesto sin una ingesta previa. `PUT /agro/presupuesto-mensual/ejecutivo?periodo=YYYY-MM`
guarda los cinco importes directamente; repetir la petición actualiza el mismo
período. Un período cerrado rechaza cambios.

```json
{
  "gerencia_comercial": 0,
  "oficina": 0,
  "servicios": 0,
  "negocios_especiales": 0,
  "monteria": 0
}
```

`monteria` es el centro 302 y va **aparte de Planta**, como en la hoja del
negocio: la respuesta publica `total_planta` (Gran Total + Negocios Especiales)
y `gran_total_compania` (Total Planta + Montería). Es opcional en la entrada
—por defecto 0— para no romper capturas previas.

`total_ppto_anual` suma, para cada mes capturado del año, Gran Total más Negocios
Especiales más Montería. `meses_con_presupuesto` informa cuántos meses de los doce tienen al
menos una fila mensual; el total anual no supone valores para meses ausentes.
La categoría `Z` se admite junto con A–F en el bloque Comercial. Ninguno de
estos cálculos suma las cuatro dimensiones alternativas de
`/agro/presupuesto`.

### Cumplimiento por línea de negocio — `/agro/cumplimiento-lineas`

```
GET /agro/cumplimiento-lineas?periodo=2026-12[&hasta=2026-12-16]
  -> {periodo, fecha_corte, dias_habiles, dias_trabajados, ideal,
      dias_habiles_monteria, dias_trabajados_monteria, umbral_meta, umbral_riesgo,
      lineas: [{clave, nombre, descripcion, es_total, presupuesto, venta,
                cumplimiento, proyeccion, proyeccion_porcentaje, estado, enlace}]}
GET /agro/exportar/cumplimiento-lineas?periodo=&hasta=   (PERMISO_AGRO_DESCARGAR_RESUMEN)
```

Es la tabla ejecutiva de gerencia en vivo, la que el Dashboard Gerencial
pinta en tarjetas. Requiere `PERMISO_AGRO_CONSULTAR_RESUMEN`. Nueve líneas en
el orden de la hoja: `gerencia_comercial`, `oficina`, `distribucion`,
`servicios`, `gran_total`, `negocios_especiales`, `total_planta`, `monteria` y
`gran_total_compania`; las de `es_total: true` suman sus componentes
(presupuesto, venta **y proyección**).

**Presupuesto.** El de la captura ejecutiva (`PUT /agro/presupuesto-mensual/ejecutivo`),
línea a línea. Sin captura, todas las líneas salen con presupuesto 0 y
`estado: "sin_presupuesto"`; la venta se publica igual.

**Venta** (sin IVA, al corte, sin impuesto ni obsequios), clasificada en este
orden: todo lo del centro `SIGREP_AGRO_LINEAS_CENTRO_MONTERIA` (`302`) es
`monteria`; en Planta, el tipo de ítem SERVICIOS es `servicios` sea quien sea
el vendedor; lo demás de Planta va por vendedor: `SIGREP_AGRO_LINEAS_VENDEDORES_ESPECIALES`
(`JUAN SIERRA`) es `negocios_especiales`,
`SIGREP_AGRO_LINEAS_VENDEDORES_OFICINA` (`AGROPECUARIA SANTACRUZ;BELKYS;BELKIS;INVERSIONES SERRANO`)
es `oficina` y el resto es `gerencia_comercial`. Lo que SIESA no tipifica como
servicio cuenta como bien de su vendedor (una caja de cartón vendida por una
comercial), así que **la suma de las líneas es la venta acumulada del
tablero**. Los vendedores se comparan por palabras, sin tildes ni orden
(`JUAN SIERRA` casa con `SIERRA GONZALEZ JUAN FERNANDO`). Comprobado contra la
hoja de diciembre de 2026: Servicios
(1 189 313 442) y Montería (616 408 860) coinciden al peso; Oficina
(78 M de Olímpica + 90 M de Belkys ≈ 161 M) y Gerencia, a la fecha de la hoja.

**Proyección y semáforo.** `proyeccion = venta ÷ dias_trabajados × dias_habiles`
con el calendario del centro de la línea (Planta para todas menos Montería);
`cumplimiento = venta ÷ presupuesto`; `proyeccion_porcentaje = proyeccion ÷
presupuesto`. `estado` es `en_meta` desde `umbral_meta` (0,95), `en_riesgo`
desde `umbral_riesgo` (0,65) y `atrasado` por debajo
(`SIGREP_AGRO_LINEAS_UMBRAL_META` / `_RIESGO`). `ideal = dias_trabajados ÷
dias_habiles` de Planta es la marca que la pantalla dibuja en las barras.
`enlace` es la ruta de la pantalla de detalle de cada línea, sin período ni
corte: los añade el cliente.

### Calendario

```
GET    /agro/calendario?periodo=2026-08[&hasta=]
       -> [{centro, nombre, dias_habiles, dias_trabajados, ideal,
            fecha_corte, derivado, dias_habiles_sugeridos}]
PUT    /agro/calendario/{codigo_centro}?periodo=2026-08  (ANALISTA)
       {dias_habiles, dias_trabajados?}
```

La unidad de calendario de agropecuaria es el **centro de operación** —`301`
Planta y `302` Montería—, no una zona: son dos y pueden abrir días distintos.
**Los días admiten media jornada**, así que son decimales (`"27.5"`).

`dias_trabajados: null` significa **derivado**; `derivado` dice cuál de los dos
casos es. En agro la derivación son los **días distintos con venta del centro
hasta el corte** (sin impuesto ni obsequios), acotados a los hábiles; solo un
mes sin venta cae a la proporción por días transcurridos. Un número escrito por
un usuario es una afirmación sobre la realidad —«ese sábado no abrimos»— y
manda sobre lo que el sistema calcularía solo.

`dias_habiles_sugeridos` es lo que propone el sistema para el mes según el
patrón del centro (`app/domain/calendario_agro.py`: Planta lunes a domingo,
Montería lunes a sábado, menos festivos de Colombia por Ley Emiliani). Un
centro sin fila de calendario se publica con ese valor como `dias_habiles`; si
hay captura, la pantalla muestra la sugerencia al lado cuando difiere.

### Ingesta

```
POST   /agro/ingesta/ejecutar?desde=&hasta=  (ANALISTA)
       -> {id, cuando, quien, fuente, desde, hasta, estado,
           filas_leidas, aceptadas, rechazadas, impuesto, duracion_ms}
GET    /agro/ingesta/corridas?limite=50
GET    /agro/ingesta/corridas/{id}/rechazos  (GERENTE)
       -> [{fila, campo, valor, motivo}]
```

**Los dos extremos del rango se incluyen**, y reprocesar un rango lo
**reemplaza**: no duplica. El campo `impuesto` cuenta filas que van **dentro** de
`aceptadas` —se guardan marcadas— y que no van a aparecer en ningún total; sin
ese número, conciliar la corrida contra el origen daría una diferencia sin
explicación.

Los rechazos exigen `GERENTE` y no es burocracia: llevan valores crudos de filas
reales de facturación.

### Costos de inventario

```
GET    /agro/costos-inventario/estado
       -> {fecha, capturado_en, productos, con_costo, bodegas, lista}
POST   /agro/costos-inventario/capturar?desde=&hasta=[&fecha=]  (ANALISTA)
       -> {fecha, desde, hasta, productos, con_costo, sin_costo, sin_codigo,
           ultimo_costo, errores, duracion_ms, bodegas, lista, detalle_errores}
```

Dos lecturas de SIESA por cada producto vendido en el rango, independientes
entre sí: el **kardex** (`/ventas/movimientos-inventario`, una descarga CSV
por rango) para el último costo de ingreso, y la foto del **costo promedio de
inventario** y el **precio de lista** (`/carnes-frias/detalle-item`, que
responde para la compañía 3 y solo al corte de hoy). Se toman solas al
terminar cada ingesta y a mano desde aquí. La petición manual espera a SIESA:
unos cientos de productos tardan menos de un minuto.

**Complementa, no reemplaza**, el costo de facturación: `/agro/costos-margen`
sigue calculando el margen con `TotalCosto` de la t470 y, en las filas de
producto, añade:

- `ultimo_costo_kilo` y `ultimo_costo_fecha`: costo unitario y fecha del
  **último ingreso real** del producto al inventario según el kardex
  (`/ventas/movimientos-inventario`): la entrada más reciente que no sea un
  traslado entre bodegas (`TRA`/`TRB`/`TRE`), en cualquier bodega del centro,
  `costo_total ÷ cantidad`. Ponderado por los kilos vendidos cuando el producto
  se vende en los dos centros. Es lo que la pantalla muestra como «Último
  costo»; el kardex se lee desde un mes antes del rango y el valor guardado
  solo avanza en el tiempo.
- `costo_inventario_kilo`, `costo_inventario`, `precio_lista_kilo`,
  `diferencia_costo` y `alerta_costo` (la diferencia supera
  `SIGREP_AGRO_COSTOS_UMBRAL_ALERTA`, 15 % por defecto), de la foto de
  `detalle-item`. Siguen en la API pero la pantalla ya no los pinta. La
  respuesta lleva en `costo_inventario` la foto usada: la última igual o
  anterior al corte. **`detalle-item` solo responde al corte de hoy**: una
  captura pedida para una fecha pasada actualiza el último costo pero no
  toma la foto, y lo dice en `detalle_errores`.

La bodega manda: el costo cambia hasta el doble entre bodegas del mismo centro.
`SIGREP_AGRO_COSTOS_BODEGAS` (`301:30103,302:30202` por defecto) fija la
preferida por centro; si esa no registra costo para el producto se toma la
primera del centro que sí lo haga, y la fila guarda cuál fue. Un costo `<= 0`
cuenta como «sin costo». Los **servicios** no tienen inventario y no se
consultan.

**La venta de toda la unidad es `ValorSubtotal`** (bruto − descuentos), sin
impuesto. `TotalNeto` se conserva en la línea para conciliar.

### Ítems vendidos por unidad

```
GET /agro/items-por-unidad[?desde=&hasta=]     (cualquier consulta de Agro)
    -> [{clave, nombre, unidad_siesa, vendido_por_unidad,
         unidades_vendidas, kilos_siesa, kilos_por_unidad}]
PUT /agro/items-por-unidad/{clave}  {vendido_por_unidad}   (ANALISTA)
```

SIESA mueve algunos ítems en `U` (vísceras completas, cabezas, empacados) y
aun así les pone a `KilosTotal` un peso por unidad: 23 kg por víscera de res
es un peso nominal, 0,8 kg por butifarra es el peso del paquete. Qué cuenta
como kilo lo decide el negocio con esta marca
(`agro_dimensiones.vendido_por_unidad`; la migración 0026 la activa para
`1700`, `1618` y `2413`). Un ítem marcado:

- aporta **cero** a la medida Kilos en todos los reportes de Agropecuaria
  (resumen, serie, cubo, venta diaria, costos, gerencial); la conciliación con
  el origen sigue sumando `KilosTotal` crudo porque compara contra SIESA;
- en `/agro/costos-margen` sale con `unidad_medida = "UND"`, `cantidad` en
  unidades y **todas** sus columnas «por kilo» (`venta_por_kilo`,
  `costo_por_kilo`, `costo_inventario_kilo`, `precio_lista_kilo`,
  `ultimo_costo_kilo`) por unidad: el kardex y `detalle-item` ya vienen en la
  UM de SIESA, así que ahí no hay conversión, y la venta y el costo de
  facturación se dividen entre `CantidadInv`;
- en Inteligencia gerencial, la alerta de precio habla en `/und` (`unidad`) y
  su impacto se multiplica por unidades; la fila de rentabilidad trae
  `unidad_medida` y `cantidad`.

`GET` lista los candidatos: los que SIESA mide en una UM distinta de kilos
según `agro_items_siesa` y los ya marcados, con las unidades y los kilos que
SIESA les asignó en el rango (90 días por defecto) y su cociente.

### Obsequios

```
GET /agro/obsequios?periodo_inicio=2026-01&periodo_fin=2026-12[&centro=301]
    -> {periodo_inicio, periodo_fin, centro, centros, total_costo, total_kilos,
        total_unidades, clientes, items, venta, porcentaje_venta, meses_sin_venta,
        por_mes, por_item, por_cliente, por_centro, detalle}
```

Permiso `PERMISO_AGRO_CONSULTAR_OBSEQUIOS`. Lo entregado a clientes **sin
cobrar**, valorado a costo: se consulta **en vivo** a `GET /ventas/obsequios`
de la API de consulta (`cia=3`, `periodo_inicio`/`periodo_fin` en `AAAAMM`,
paginado por `offset`), con caché en memoria de diez minutos por rango. No se
persiste: son unas pocas cientos de filas por año y SIESA ya las entrega
agregadas por período, ítem, cliente y centro. Máximo 24 meses por consulta.
Las mismas líneas llegan también por `/ventas/agropecuaria` con valor cero;
la ingesta las marca `es_obsequio` y ningún reporte de venta las suma (ver
«Cuatro cosas», punto 3).

- Las cantidades se separan por unidad del ítem: `KG` suma a `kilos`; `U`
  y cualquier otra, a `unidades`. Nunca se suman entre sí.
- `venta` es el subtotal facturado sin impuestos (`agro_venta_lineas`) del
  mismo rango y centro; `porcentaje_venta` compara el costo obsequiado **de
  los meses con venta ingerida** contra esa venta (`meses_sin_venta` dice
  cuántos quedaron fuera). Por mes, `porcentaje_venta` es `null` sin venta.
- `por_item` y `por_cliente` traen los 15 de mayor costo con `participacion`
  sobre el costo total y `contrapartes` (clientes distintos para un ítem,
  ítems distintos para un cliente). `por_centro` trae todos los centros.
- `detalle` son todas las filas del rango, de mayor a menor costo, con el
  nombre del centro resuelto desde `agro_dimensiones`.

### Enumerados

| Parámetro | Valores literales |
|---|---|
| `por` en `/agro/resumen` (`EjeResumen`) | `centro_operacion`, `tipo_item`, `especie`, `tipo_comercial`, `grupo`, `vendedor`, `cliente` |
| `por` en `/agro/cruce` (`EjeCruce`) | `vendedor-cliente`, `vendedor-cliente-producto` |
| `dimension` (`DimensionPresupuesto`) | `vendedor`, `centro_operacion`, `especie`, `tipo_comercial` |
| `medida` | `valor`, `kilos` |

El catálogo que devuelve la fuente, comprobado sobre una carga real: los
**cortes son un `tipo_comercial`**, no una especie; las especies son `RES` y
`CERDO`. `BIENES` y `SERVICIOS` son `tipo_item`, no `tipo_comercial`.

**En el eje `cliente`, `clave` y `nombre` son la misma cadena.** La fuente no
entrega NIT ni código de tercero —es la única dimensión sin identificador
propio—, así que la clave es el nombre. Un consumidor no debe pintar una columna
de código para ese eje. Está pedido a la API en `INTEGRACION-SIESA §4.5`.

### Ventas TAT — `/agro/tat`

```
GET /agro/tat?fecha_inicio=2026-12-01&fecha_fin=2026-12-15[&item=lomo][&cliente=exito][&tipo_comercial=...][&limit=&offset=]
  -> {filas, total_cantidad, total_subtotal, total_costo, total_margen, costo_porcentaje,
      margen_porcentaje, lineas, lineas_con_costo, items, clientes, tipos_comerciales, respaldo_local}
POST /agro/tat/ingesta  {fecha_inicio, fecha_fin}
```

Lee en vivo `GET /ventas/facturas-agropecuaria-tat` de SIESA (CSV completo,
**una sola solicitud por rango**, caché de diez minutos por `(desde, hasta)`;
un mes son ~9 MB y cerca de 40 s). Si SIESA falla y hay filas ingeridas con
`POST /agro/tat/ingesta`, responde con ellas y `respaldo_local=true`.

Cada fila es una **línea de factura**: SIESA entrega el ítem en la columna que
rotula `tipo_comercial`, en la forma `1331 - LOMO FINO* SI - 71391`. El filtro
`item` busca por subcadena sobre esa columna, sin distinguir mayúsculas ni
tildes, así que sirve el código (`1331`) o un trozo de la descripción (`lomo`);
`cliente` busca igual sobre razón social, NIT y sucursal; `tipo_comercial`
sigue exigiendo coincidencia exacta. `items` y `clientes` listan los valores
distintos del rango **antes** de aplicar filtros, para alimentar los
selectores; `tipos_comerciales` es la misma lista que `items` y se conserva
por compatibilidad. Los totales corresponden a las filas filtradas, no a la
página. Requiere `PERMISO_AGRO_CONSULTAR_TAT`.

**Costo.** El CSV TAT no trae costo y la factura `1FE` no mueve inventario en
SIESA (lo mueve la remisión), así que el t470 no se puede cruzar por documento.
Cada línea se valora con el **costo promedio unitario que SIESA reportó para
ese día, centro (`co_id`, de `fac_id_co_docto`) e ítem** en
`/ventas/agropecuaria`, ya ingerido en `agro_venta_lineas` (costo / cantidad de
la venta, sin impuesto ni obsequios), multiplicado por la cantidad de la línea:
`costo_unitario`, `costo_total`, `margen`, `costo_porcentaje` y
`margen_porcentaje` (fracciones a 4 decimales, sobre el subtotal), además de
`precio_unitario = valor_subtotal / cantidad_inv`. Es el mismo costo con el que
Costos y margen publica el margen, así que las dos pantallas cuadran. Si el día
no está ingerido o SIESA no entregó costo, esas columnas van en `null`, nunca en
cero; `lineas_con_costo` de `lineas` dice la cobertura y `total_costo` /
`total_margen` suman solo las líneas con costo (sus porcentajes se calculan
sobre la venta de esas mismas líneas). Una línea sin `co_id` usa el promedio
de los centros.

### Ventas Montería — `/agro/monteria`

```
GET /agro/monteria?fecha_inicio=2026-12-01&fecha_fin=2026-12-15[&item=canal][&cliente=contreras][&limit=&offset=]
  -> {filas, total_cantidad, total_kilos, total_unidades, total_subtotal, total_impuesto, total_neto,
      total_costo, total_margen, costo_porcentaje, margen_porcentaje, lineas, lineas_con_costo,
      items, clientes, respaldo_local}
POST /agro/monteria/ingesta  {fecha_inicio, fecha_fin}
```

Hace para el centro **302 Montería** lo que `/agro/tat` hace para Planta. No
sale del CSV TAT porque ese **solo trae el centro 301** (comprobado el
16-dic-2026: 661 líneas de dos días, todas con `fac_id_co_docto = 301`); se
lee en vivo `GET /ventas/facturas-items-cia3` de SIESA —el detalle de facturas
por ítem de toda la compañía 3, CSV completo, una sola solicitud por rango,
caché de diez minutos por `(desde, hasta)`; un mes son ~2,6 MB— y se conservan
solo las líneas cuyo `Nro_documento` empieza por `302-` (`302-1FE-13631`). Si
SIESA falla y hay filas ingeridas con `POST /agro/monteria/ingesta`, responde
con ellas y `respaldo_local=true`.

Cada fila es una **línea de factura** con `nit_cliente`, `cliente`,
`referencia` (código del ítem, `2003`), `descripcion_item`, `item`
(`2003 - CANAL DE CERDO`, la misma forma que en TAT), `unidad_medida`,
`cantidad`, `peso_kilo`, `valor_neto` y `tipo_documento`. El filtro `item`
busca por subcadena sobre `item`, sin distinguir mayúsculas ni tildes;
`cliente`, sobre nombre y NIT. `items` y `clientes` listan los valores
distintos del rango **antes** de aplicar filtros. Los totales corresponden a
las filas filtradas, no a la página. Requiere
`PERMISO_AGRO_CONSULTAR_VENTAS_MONTERIA`.

**Ítems por unidad.** Los ítems que el negocio marcó en Parametrización →
Ítems por unidad (`agro_dimensiones.vendido_por_unidad`) salen con
`unidad_medida = "UND"` y `peso_kilo = null`: el `Peso_kilo` del CSV es el
nominal que SIESA asigna por unidad (6 × 225 g = 1,35 kg), no un kilo pesado,
la misma regla con la que `KILOS_VENTA` los anula en el resto de la unidad.
`total_kilos` suma solo los ítems en `KG`; `total_unidades`, la cantidad de los
ítems en `UND`; `total_cantidad` suma ambos, como en TAT.

**IVA.** El CSV solo trae `Valor_neto`, **con el IVA** del ítem (5 % en los
procesados; cero en canal o tocino) y sin subtotal. La venta sin IVA se
reconstruye con la relación subtotal/neto que SIESA reportó en
`/ventas/agropecuaria` para ese día, centro e ítem —ya ingerida en
`agro_venta_lineas`; es la tarifa del ítem: 102 500 / 107 625 en la butifarra
6158, 1 en la canal—; si ese día no está ingerido, la del ítem en el rango; si
no hay ninguna, se asume sin IVA. Cada fila publica `valor_neto` (con IVA),
`valor_subtotal` (sin IVA) e `impuesto`; `precio_unitario`, `costo_porcentaje`
y `margen_porcentaje` se calculan sobre `valor_subtotal`, la misma base de
Ventas TAT y Costos y margen. `total_subtotal`, `total_impuesto` y
`total_neto` resumen las filas filtradas. Decisión del negocio del
16-dic-2026: el precio y la venta se leen sin IVA.

**Costo.** El mismo criterio que TAT: cada línea se valora con el costo
promedio unitario que SIESA reportó para ese día, el centro `302` y el ítem en
`/ventas/agropecuaria`, ya ingerido en `agro_venta_lineas`, multiplicado por
`cantidad`; `precio_unitario = valor_subtotal / cantidad`. Sin día ingerido o sin
costo de SIESA, las columnas van en `null`, y `total_costo` / `total_margen`
suman solo las líneas con costo. No hay promedio entre centros: aquí el centro
siempre se conoce. En varios procesados por unidad (6158, 6314, 6312, 6305…)
SIESA reporta un `TotalCosto` **igual a la venta**; se publica tal cual —es el
mismo costo de Costos y margen— y la pantalla resalta las líneas con costo ≥
venta. Decisión del negocio del 16-dic-2026: no sustituirlo por el costo de
inventario.

---

## Financiero — Grupo Santacruz

```
GET /financiero/cxp-proveedores[?fecha_corte=2026-10-19]
  -> {fecha_corte, columnas, filas, total}
GET /financiero/cxc-clientes[?fecha_corte=2026-10-19]
  -> {fecha_corte, columnas, filas, total}
```

Consulta saldos de cuentas por pagar a proveedores desde SIESA para las
compañías 3, 4, 6 y 7. La fecha de corte controla la clasificación entre saldo
corriente y vencido; si se omite, se usa la fecha actual. `columnas` y `filas`
conservan dinámicamente el CSV del origen, y los importes viajan como texto.
Requiere sesión con `PERMISO_CONSULTAR_FINANCIERO` y solo está disponible en la
unidad `grupo-santacruz`.

CxC consulta terceros clasificados como clientes en las compañías 3, 4, 6 y 7.
La respuesta dinámica conserva los totales corriente/vencido y las columnas de
antigüedad que entrega SIESA (1–30, 31–60, 61–90 y más de 90 días), a la fecha
de corte indicada u hoy si se omite. Requiere `PERMISO_CONSULTAR_FINANCIERO` y
solo está disponible en `grupo-santacruz`.

### Inteligencia gerencial financiera

```
GET /financiero/inteligencia-gerencial?periodo=202611
  -> {periodo, fecha_corte, mes_en_curso, diagnostico, grupo, companias, proyeccion,
      salud, alertas, decisiones, notas}
```

Las cuatro preguntas de la IG comercial sobre el libro mayor. Fuentes: estado
de resultados **en vivo** de las compañías 3, 4, 6, 7 y 8 (`financiero_siesa`,
los doce meses del año en una llamada por compañía, caché de diez minutos; la
primera carga ronda el minuto), liquidez y endeudamiento del libro mayor local
(`cargar_libro_mayor`, el período pedido o el anterior), cartera CxC y saldos
abiertos de proveedores al corte (último día del período, u hoy si es el mes
en curso). Cada fuente que falle queda en `notas` o en el `error`/`*_error` de
su bloque y el resto se publica igual; lo que no se pudo leer va en `null`,
nunca en cero.

- `diagnostico`: `estado` (`bien` / `atencion` / `critico` / `sin_datos`),
  titular y motivos. Crítico si el grupo pierde; atención si alguna compañía
  pierde o hay alertas altas de cartera, liquidez o endeudamiento.
- `grupo`: suma de las compañías del mes con `mes_anterior` y
  `promedio_tres_meses` (variaciones relativas; la de utilidad usa el
  denominador en valor absoluto para que una pérdida que se reduce lea como
  mejora) y la `serie` mensual del año (`parcial=true` en el mes en curso).
- `companias`: de mayor a menor utilidad, las caídas al final. `semaforo`
  `ROJO` con pérdida, `AMARILLO` con margen neto < 3 % o utilidad cayendo más
  de 20 % frente al mes anterior; `gastos_desbordados` cuando los gastos crecen
  más de 5 puntos por encima de los ingresos.
- `proyeccion`: meses reales del año (el mes en curso cuenta como estimado) más
  los restantes al promedio de los tres últimos completos.
- `salud`: `cartera` (total, corriente, vencido, > 90 días, porcentajes y los
  cinco mayores vencidos; saldos en magnitud, compañías 3, 4, 6 y 7),
  `cuentas_por_pagar` (solo `clase_tercero = Proveedor`; concentración de los
  cinco mayores) y liquidez/endeudamiento con su `periodo_indicadores`.
- `alertas` por tipo (`utilidad_negativa`, `gastos_desbordados`,
  `caida_utilidad`, `cartera_vencida` ≥ 15 % / ≥ 30 %, `cartera_mas_90` ≥ 10 %,
  `cxp_vencida` ≥ 40 %, `cxp_concentrada` ≥ 50 %, `liquidez` < 1,
  `endeudamiento` > 70 %, `fuente`) y `decisiones` con `ambito` y `ruta` a la
  pantalla de detalle. Umbrales en `inteligencia_financiera_service.py`.
- `notas`: mes en curso, compañías caídas y **meses atípicos** (egresos por
  encima de 2,5 veces la mediana anual de la compañía, o un mes con ingresos y
  sin egresos): cierres o reclasificaciones contables que el acumulado y la
  proyección incluyen tal como están en SIESA.

Requiere `PERMISO_CONSULTAR_FINANCIERO`; solo en `grupo-santacruz`.

---

## Agroporcícola — producción porcina (Agriness S4 Farm) — `/porcicola`

```
GET  /porcicola/tablero               -> {disponible, generado_en, datos_hasta, mensaje, payload}
POST /porcicola/tablero/reconstruir   (ANALISTA)  -> ídem, recién calculado
GET  /porcicola/metas                 -> [{clave, meta, tolerancia, mayor_es_mejor, actualizado_en, actualizado_por}]
PUT  /porcicola/metas/{clave}         (ANALISTA)  {meta, tolerancia, mayor_es_mejor}
GET  /porcicola/ingesta[?limite=120]  -> {en_curso, modo, iniciada_en, terminada_en, filas, fallidos,
                                          error, agriness_configurado, corridas[]}
POST /porcicola/ingesta               (ANALISTA)  {modo: diaria|historico, desde?, hasta?}  -> 202 + estado
```

Permisos `PERMISO_PORCICOLA_CONSULTAR_TABLERO` e
`PERMISO_PORCICOLA_CONSULTAR_INGESTA`. Solo tiene sentido en la unidad
`agroporcicola` (base `SIGREP_DB_URL_AGROPORCICOLA`).

**Fuente.** La API de Agriness (gateway WSO2, `am.agriness.com`) con dos capas
de credencial (ver `.env.example`, `AGRINESS_*`). Agriness consolida una vez al
día (23:00–05:00 COL): lo digitado hoy está mañana. Por eso no se consulta en
línea: un ETL guarda el JSON crudo de cada endpoint en `porcicola_raw` (una
fila por registro, clave natural por endpoint, borrado lógico `is_deleted`) y
la bitácora en `porcicola_corridas_etl`. Corre solo a las 06:00 COL
(`SIGREP_PORCICOLA_ETL_HORA`) y también a mano desde Ingesta: `diaria` trae lo
creado/modificado desde la última corrida exitosa (`last_modified`, solape de
3 días) más la foto de plantel de ayer y los KPIs de tres meses; `historico`
relee por fecha de evento desde `desde` en ventanas mensuales. La carga corre
en segundo plano (una a la vez: 409 si ya hay una) y la pantalla consulta el
estado. Un endpoint que falla queda en la bitácora y no detiene a los demás.

**Tablero.** Al terminar cada carga, el mart (`porcicola_mart_service.py`,
portado del conector validado con Zootecnia) construye **un solo JSON** y lo
guarda en `porcicola_tablero`; `GET /porcicola/tablero` lo sirve tal cual y la
pantalla filtra en el cliente por período, granja (`unidad` = `ucc`, `magua`,
`gloria`) y lote (`lote` = UUID): con una granja elegida cada vista muestra
solo sus fases (UCC: cría y precebo; La Magua: precebo y ceba; La Gloria:
ceba), y con un lote elegido aparece su ficha frente a las metas de su fase
encima de cualquier vista. Claves principales de
`payload`:

| Clave | Contenido |
|---|---|
| `unidades` | `ucc` (Granja Sabrosa, Sitio 1 y nursery), `magua` (Sitios 2–3), `gloria` (Sitio 3), con UUID de Agriness. |
| `metas` | `{clave: {meta, tol, mayor}}` leídas de `porcicola_metas`. |
| `cria.mensual[AAAA-MM]` / `cria.anual` | Partos, nacidos (totales/vivos/% muertos/% momias), destetes y destetados, pesos, edad y GDP de lactancia, mortalidad pre-destete, servicios, IDS, pérdidas reproductivas y sus tasas; más los KPIs de Agriness marcados `(A)` en la pantalla (madres, D/H/A, tasa de parición, DNP…). El mes en curso no entra al acumulado de KPIs: Agriness los devuelve parciales. |
| `cria.bandas` | Una fila por grupo de servicio: servidas, partos, tasa de parición, destetados, estado (Gestando → Pariendo → Destetando → Cerrada). |
| `cria.dnp_causa` | Días no productivos por mes y causa (IDS, repetición, aborto, vacía, muerte/descarte gestante) según §6.2 del diseño. |
| `cria.paridad`, `cria.pareto_*`, `cria.inventario`, `cria.kpi_agriness` | Indicadores por ciclo, paretos de causas, foto del plantel y series KPI. |
| `lotes.precebo|ceba[unidad]` | `lotes[]` (ficha por lote: entradas, salidas, muertes, pesos, días, GDP, CA, mortalidad, `evaluable`, `transito`), `mensual`, `anual`, `inventario_estimado`, `causas_muerte`. Un lote es *evaluable* si cerró (saldo ≤ máx(2, 5 % de entradas)), no fue tránsito (< 7 días o < 2 kg) y tiene GDP. Nursery con salida > 60 kg se analiza como Ceba (wean-to-finish). |
| `flujo` | Enlaces del Sankey nacidos → destetados → precebo → ceba → planta. |
| `calidad` | Retraso de digitación (`created − event_date`), anomalías de registro y última corrida por endpoint. |
| `alertas` | Indicadores fuera de meta del último mes cerrado y de los lotes cerrados, con nivel `bad`/`warn`. |

Convención distinta al resto de la API: los indicadores son `number | null`
(medidas zootécnicas con dos decimales; porcentajes en 0–100). `null` sigue
siendo «no calculable», nunca `0`.

**Inteligencia gerencial.** La vista `/inteligencia-gerencial` no tiene
endpoint propio: se deduce en el cliente del mismo `payload`
(`frontend/src/componentes/porcicola/inteligencia.ts`). Evalúa contra `metas`
diez indicadores de Cría y GDP/CA/mortalidad de cada fase y unidad en el
período elegido, resume el estado (crítico si ≥ 3 fuera de tolerancia o más
del 25 %), ordena los incumplimientos por desvío sobre tolerancia, deduce
decisiones con reglas fijas (parición → celo y diagnóstico; mortalidad
pre-destete → maternidad con la causa principal del pareto; DNP → vacías;
mortalidad o CA de lotes → sanidad o alimento; anomalías → registro en
Agriness), proyecta el cierre del año con el ritmo de los tres últimos meses
cerrados y lista los lotes cerrados fuera de meta. En el mes en curso avisa
que la lectura es provisional.

**Metas.** Arrancan con los valores del documento de diseño (§6.4; migración
0028) y se ajustan desde Parametrización; el tablero las aplica en la próxima
construcción (`POST /porcicola/tablero/reconstruir` lo hace sin ir a Agriness).

---

## Transantacruz — facturación de transporte

```
GET  /transantacruz/dashboard?anio=2026
  -> {parametros, resumen, estadistica, meses[], proyeccion, ultima_carga}
GET  /transantacruz/clientes?anio=            -> {total_neto, hhi, total_por_mes[], clientes[]}
GET  /transantacruz/vehiculos/facturacion?anio= -> {total_neto, remesas_sin_placa, filas[]}
GET  /transantacruz/control?anio=             -> {hallazgos[]}
GET  /transantacruz/facturas?anio=&mes=&nit=&busqueda=&limite=&desplazamiento=
GET  /transantacruz/facturas/{factura}/remesas
GET  /transantacruz/parametros?anio=   PUT -> {meta_anual, descuento_conservador, nota}
GET  /transantacruz/vehiculos          POST / PUT /transantacruz/vehiculos/{id}
GET  /transantacruz/remesas/sin-placa?anio=
PUT  /transantacruz/remesas/placa      {remesas[], vehiculo_id | null}
POST /transantacruz/remesas/placa/importar   (multipart, libro con Remesa y Centro de costo)
POST /transantacruz/ingesta/archivo          (multipart, exportación .xlsx de Avansat)
GET  /transantacruz/ingesta/corridas
GET  /transantacruz/ingesta/corridas/{id}/rechazos   (GERENTE)
```

Solo responde con un token de la unidad `transantacruz` (403 en otro caso).
Lectura para cualquier rol; parametrizan ADMIN, GERENTE y ANALISTA. Fórmulas,
reglas de carga y modelo en [TRANSANTACRUZ.md](TRANSANTACRUZ.md).

---

## Inventario — Grupo Santacruz

El menú `Inventario` agrupa los submódulos `Inventario Agropecuaria` e
`Inventario histórico`. El histórico consulta movimientos, no saldos a una fecha.

```text
GET /inventario/historico?desde=2026-09-01&hasta=2026-09-30&limit=100&offset=0
  -> {columnas, filas, total, limit, offset, count, has_more, next_offset}
```

Requiere sesión en `grupo-santacruz` con `PERMISO_CONSULTAR_INVENTARIO`.
`desde` y `hasta` son obligatorias; `desde` no puede ser posterior a `hasta`.
`limit` admite de 1 a 1000 (100 por defecto); `offset` comienza en 0.
`next_offset` indica la página siguiente y es nulo en la última página.

El filtro opcional `instalacion=planta|monteria` identifica la instalación por
el prefijo de la bodega: `301` Planta, `302` Montería (no por el C.O. del
documento). Al filtrar, el servidor recorre las páginas del origen antes de
calcular el total y paginar las coincidencias; los períodos amplios pueden
tardar más. Sin filtro mantiene la paginación directa de SIESA.

`producto` admite hasta 200 caracteres y busca por coincidencia parcial en
`Item`, `Referencia` y `Desc_Item`, sin distinguir mayúsculas ni tildes. Se
combina con instalación y se aplica sobre todo el rango antes de paginar.
La respuesta de movimientos actualmente conocida no incluye cliente ni tercero;
no se deriva esa identidad de la bodega o del número de documento.

Consulta `/ventas/movimientos-inventario` con `compania=3` fija desde el
servidor, usando la credencial SIESA configurada, nunca un token del navegador.
Conserva las columnas del origen, las cantidades y costos negativos de las
salidas y los importes como cadenas decimales. La interfaz muestra costos en
millones con dos decimales; no acumula páginas ni presenta saldos históricos.

### Inventario por punto de venta (Carnes)

```text
GET /inventario/pdv
  -> {columnas, filas: [{compania, punto_venta, codigo_producto, referencia, producto, unidad,
                        existencia, salida_sin_confirmar, existencia_actual, disponible,
                        comprometida, pendiente_entrada, pendiente_salida,
                        costo_promedio_instalacion, ultimo_costo_unitario, ultimo_costo_fecha,
                        datos}], total, actualizado_en}
```

Foto de `/ventas/inventario-pdv` que el servidor refresca cada cinco minutos
(`actualizado_en` dice de cuándo es). SIESA entrega una fila **por bodega**;
la respuesta consolida las bodegas de cada punto de venta: `existencia` es la
suma de `Cant_Existencia`, la existencia al último cierre **acumulado**;
`salida_sin_confirmar` (`Cant_Salida_Sin_Conf`) son las salidas de los días
que SIESA aún no acumuló, y `existencia_actual` (`Existencia_Actual`) es la
real a la hora de la foto, la misma «Existencia actual» de la pantalla de
SIESA; puede ser negativa. `costo_promedio_instalacion` es `Σ Costo_Prom_Total ÷ Σ
Cant_Existencia` de las bodegas con existencia positiva, el promedio ponderado
real del punto (las columnas crudas `Costo_Prom_Unit`/`Costo_Prom_Total` ya no
viajan sueltas en `datos`). `ultimo_costo_unitario` cruza con el último costo
de ingreso del kardex guardado por `(punto de venta, referencia)`; ver
«Último costo de ingreso (Carnes)» en Reportes. Respeta el alcance por punto de
venta del usuario.

---

## Salud

```
GET    /salud     -> {estado: "operativo"|"degradado",
                      unidad: "todas"|"carnes"|"agropecuaria"|"carnes-frias",
                      unidades: ["carnes","agropecuaria"],
                      version, base_datos: "disponible"|"no disponible",
                      ultima_ingesta}
```

**Es público a propósito**: el selector de unidad de negocio va *antes* del
acceso, así que tiene que poder preguntar qué marcas ofrecer sin sesión.

`unidad` es lo que sirve esta instancia. `todas` es el caso de hoy —carnes y
agropecuaria comparten base y despliegue, y el selector elige cuál se mira—;
fijada a una sola el día que alguna se lleve a su propio servidor.

`unidades` son las que se pueden mirar **de verdad**. El consumidor desactiva
las que no estén ahí en lugar de dejar entrar a unas pantallas sin datos
detrás: hoy le toca a `carnes-frias`, que es una marca sin módulo. Elegir una
marca no puede hacer aparecer una unidad que la instancia no sirve.

---

## Precisiones al contrato inicial

Aclaraciones incorporadas después de implementar ambos lados. El contrato de
arriba ya las refleja; se listan porque resolvieron ambigüedades que habían
hecho divergir al backend y al frontend.

1. **Las referencias de catálogo viajan planas, nunca anidadas.** En las filas de
   reporte, `punto_venta` es el **código C.O.** (`"402"`) y el nombre va en un
   campo hermano `nombre` (`"MALAMBO"`). Igual `categoria`, que es directamente
   el nombre de la categoría SIGREP (`"RES"`).

   ```json
   { "punto_venta": "402", "nombre": "MALAMBO", "categorias": [ { "categoria": "RES" } ] }
   ```

   Se eligió plano y no `{codigo, nombre}` por coherencia con
   `presupuesto_diario_por_pdv`, que ya venía indexado por código de C.O.
   Consecuencia práctica: la pantalla debe pintar `nombre`; pintar `punto_venta`
   deja la tabla llena de códigos.

2. `GET /reportes/cumplimiento` devuelve también `periodo` y `sin_presupuesto`,
   igual que el tablero.

3. `PuntoVentaSinPresupuesto` incluye `kilos` además de `venta`.

4. El historial de presupuesto devuelve `valor_anterior` y `valor_nuevo` con la
   escala de los kilos (3 decimales) para ambos campos, porque una sola columna
   sirve a `monto` y a `kilos` y así ningún valor pierde precisión al historiar.

5. **No hay número de documentos, y no lo va a haber mientras la fuente no lo
   entregue.** El negocio lo pidió para el reporte de venta diaria y la API de
   consulta no lo publica: ni `costos-razon-social` ni `ventas-razon-social`
   traen número ni conteo de documentos —los dos vienen ya agregados por
   centro, categoría, ítem y fecha, así que la identidad del documento se
   pierde antes de llegar—, y `venta_lineas` tampoco tiene esa columna.

   **No se aproxima contando líneas.** Una venta de ocho productos son ocho
   líneas y **un** documento; publicar ese conteo como «documentos» daría una
   cifra ocho veces mayor que la real en la pantalla de la gerencia. Está
   pedido al administrador de la API en `docs/INTEGRACION-SIESA.md` §4.4. Hasta
   entonces, la pantalla no debe reservar la columna ni pintarla vacía: no es
   un dato que falte cargar, es un dato que la fuente no da.
