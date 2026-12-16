/**
 * Tipos del contrato de `/api/v1/agro` — la unidad Agropecuaria.
 *
 * Van en un archivo aparte de `tipos.ts` por la misma razón por la que el
 * backend tiene `schemas/agro.py` aparte de `schemas/reportes.py`: es otro
 * negocio. Carnes mide **punto de venta × categoría**; agropecuaria mide
 * vendedor, cliente, especie, tipo comercial y centro de operación. Meter las
 * dos en el mismo archivo obligaría a que un lector decidiera, campo a campo,
 * de cuál de las dos unidades está leyendo.
 *
 * Se hereda sin cambios la regla que atraviesa `tipos.ts`: **importes,
 * cantidades y porcentajes son `string`**, los porcentajes son fracción
 * (`"0.2885"` = 28,85 %) y lo indefinido llega `null` para pintarse «—», nunca
 * `0`. Tipar cualquiera de estos campos como `number` sería pedirle a
 * TypeScript que bendijera la operación que corrompe las cifras.
 *
 * Fuente: `backend/app/schemas/agro.py` y
 * `backend/app/infrastructure/models/agro_vocabulario.py`.
 */

import type { Medida, Semaforo } from "./tipos";

// ── Obsequios ────────────────────────────────────────────────────────────────
// Lo entregado a clientes sin cobrar, a **costo**. `kilos` y `unidades` van
// separados porque la unidad del ítem decide a cuál suma; `porcentaje_venta`
// es fracción contra la venta facturada del mismo rango y centro.

export interface CentroObsequios {
  clave: string;
  nombre: string;
}

export interface FilaObsequiosMes {
  periodo: string;
  costo: string;
  kilos: string;
  unidades: string;
  clientes: number;
  items: number;
  venta: string | null;
  porcentaje_venta: string | null;
}

export interface FilaObsequiosRanking {
  clave: string;
  nombre: string;
  unidad: string | null;
  costo: string;
  kilos: string;
  unidades: string;
  /** Clientes distintos en el ranking de ítems; ítems distintos en el de clientes. */
  contrapartes: number;
  participacion: string;
}

export interface FilaObsequiosDetalle {
  periodo: string;
  item: string;
  descripcion: string;
  unidad: string;
  nit: string;
  cliente: string;
  centro: string;
  centro_nombre: string;
  cantidad: string;
  costo: string;
}

export interface ResumenObsequios {
  periodo_inicio: string;
  periodo_fin: string;
  centro: string | null;
  centros: CentroObsequios[];
  total_costo: string;
  total_kilos: string;
  total_unidades: string;
  clientes: number;
  items: number;
  venta: string | null;
  porcentaje_venta: string | null;
  /** Meses sin venta ingerida; su costo no entra en `porcentaje_venta`. */
  meses_sin_venta: number;
  por_mes: FilaObsequiosMes[];
  por_item: FilaObsequiosRanking[];
  por_cliente: FilaObsequiosRanking[];
  por_centro: FilaObsequiosRanking[];
  detalle: FilaObsequiosDetalle[];
}

export interface ProductoAfectado {
  producto: string;
  venta_anterior: string;
  venta_actual: string;
}

export interface AlertaComercial {
  /** `devolucion_neta` | `suspendio` | `disminuyo` | `producto_no_solicitado`. */
  tipo: string;
  cliente: string;
  producto: string | null;
  venta_anterior: string;
  venta_actual: string;
  variacion: string | null;
  detalle: string;
  /** Qué hacer, con vendedor, ritmo y productos concretos. */
  accion: string;
  vendedor: string | null;
  ultima_compra: string | null;
  dias_sin_comprar: number | null;
  ritmo_dias: number | null;
  productos: ProductoAfectado[];
}

export interface OportunidadComercial {
  cliente: string;
  producto: string;
  venta_producto: string;
  detalle: string;
}

export interface RecomendacionComercial {
  prioridad: string;
  titulo: string;
  detalle: string;
}

export interface RespuestaInteligencia {
  periodo: string;
  periodo_anterior: string;
  /** Último día comparado de cada mes; `null` cuando no hay comparación. */
  fecha_corte: string | null;
  fecha_corte_anterior: string | null;
  disponible: boolean;
  mensaje: string | null;
  /** Totales reales por `tipo`; `alertas` y `productos_no_solicitados` van recortadas. */
  conteo_alertas: Record<string, number>;
  alertas: AlertaComercial[];
  productos_no_solicitados: AlertaComercial[];
  oportunidades: OportunidadComercial[];
  recomendaciones: RecomendacionComercial[];
}

export interface FilaVentaComercialAgro {
  tipo_comercial: string;
  especie: string;
  venta_valor: string;
  kilos: string;
}

export interface RespuestaVentasComercialesAgro {
  periodo: string;
  fecha_corte: string;
  filas: FilaVentaComercialAgro[];
}

export type CategoriaVentaComercialAgro =
  | "cortes"
  | "canales"
  | "sacrificio"
  | "subproductos"
  | "desposte";

export interface FilaDetalleVentaComercialAgro {
  producto: string;
  especie: string;
  venta_valor: string;
  kilos: string;
}

export interface RespuestaDetalleVentaComercialAgro {
  periodo: string;
  fecha_corte: string;
  categoria: CategoriaVentaComercialAgro;
  filas: FilaDetalleVentaComercialAgro[];
}

// ── Cubo de ventas ──────────────────────────────────────────────────────────

/** Las ocho dimensiones disponibles en el cubo comercial de SIESA/SIGREP. */
export type DimensionCuboAgro =
  | "centro_operacion"
  | "tipo_item"
  | "especie"
  | "tipo_comercial"
  | "grupo"
  | "vendedor"
  | "cliente"
  | "item";

/** Una combinación agrupada del cubo, con sus medidas de facturación. */
export interface FilaCuboAgro {
  claves: string[];
  nombres: string[];
  cantidad_inv: string;
  kilos_total: string;
  valor_bruto: string;
  valor_subtotal: string;
  total_neto: string;
  total_costo: string | null;
  utilidad_bruta: string | null;
  lineas_facturadas: number;
}

export interface RespuestaCuboAgro {
  periodo: string;
  fecha_corte: string;
  dimensiones: DimensionCuboAgro[];
  filas: FilaCuboAgro[];
  total: FilaCuboAgro;
  truncado: boolean;
  limite: number;
}

// ── Vocabulario ──────────────────────────────────────────────────────────────

/**
 * Los siete ejes de lectura del resumen (`EjeResumen`).
 *
 * Cuatro de ellos coinciden con una dimensión de presupuesto y tres no. Esa
 * diferencia no es una casualidad de nombres: decide qué columnas de la fila
 * traen dato y cuáles vienen vacías, así que la pantalla la consulta con
 * `dimensionDeEje` en lugar de deducirla mirando si `presupuesto` es `null`.
 */
export type EjeResumenAgro =
  | "centro_operacion"
  | "tipo_item"
  | "especie"
  | "tipo_comercial"
  | "grupo"
  | "vendedor"
  | "cliente"
  | "director_comercial"
  | "proyecto";

/**
 * Los dos cruces, y solo esos dos.
 *
 * El backend los declara como un enum cerrado y no como ejes componibles: un
 * cruce de tres dimensiones sobre 686 clientes y sus productos ya es una tabla
 * de decenas de miles de filas, y dejar componer cinco produciría una consulta
 * que nadie quiso pedir.
 */
export type EjeCruceAgro = "vendedor-cliente" | "vendedor-cliente-producto";

/**
 * Las cuatro descomposiciones por las que el negocio fija presupuesto.
 *
 * **Son cuatro vistas del mismo total, no cuatro totales.** El presupuesto por
 * vendedor y el presupuesto por especie describen el mismo dinero; sumarlos da
 * el doble de la meta. Por eso ninguna pantalla suma dos dimensiones y ningún
 * tipo de este archivo ofrece un campo donde esa suma cupiera.
 */
export type DimensionPresupuestoAgro =
  "vendedor" | "centro_operacion" | "especie" | "tipo_comercial";

// ── Indicadores ──────────────────────────────────────────────────────────────

/**
 * El bloque de indicadores de una fila, sea cual sea el eje.
 *
 * Un solo tipo para los siete ejes de resumen, los dos cruces y el consolidado,
 * igual que `FilaIndicadores` en carnes: así un indicador nuevo entra una vez y
 * aparece en todas partes a la vez.
 *
 * **Las filas de `TipoItem = IMPUESTO` no están en ninguno de estos números.**
 * Se ingieren y se guardan marcadas —para poder conciliar con el origen— y se
 * excluyen de todo total, todo porcentaje y toda comparación contra
 * presupuesto: no es venta, es recaudo a nombre de terceros. Cuánto se excluyó
 * se publica aparte, en `ConciliacionAgro`.
 */
export interface IndicadoresAgro {
  /** La venta en la medida del reporte: pesos o kilos. */
  venta: string;
  /**
   * La venta **siempre en pesos**, aunque el reporte se mire en kilos.
   *
   * El margen y la participación son conceptos monetarios: sin este campo, una
   * pantalla en kilos no podría contrastar el margen contra la venta que lo
   * produjo sin volver a pedir el reporte en la otra medida.
   */
  venta_valor: string;
  kilos: string;
  cantidad: string;
  /**
   * `LineasFacturadas`. **Líneas, no documentos ni tickets.**
   *
   * Una venta de ocho productos son ocho líneas y **un** documento, y la fuente
   * no entrega el documento. La pantalla lo nombra «líneas» por eso mismo: es
   * el único nombre que no induce a leer un conteo de ventas.
   */
  lineas_facturadas: number;
  /** Fracción de la venta total del corte que representa esta fila. */
  participacion: string | null;

  /** Puede ser **negativo**: hay venta entre compañías del grupo bajo costo. */
  margen_valor: string | null;
  margen_porcentaje: string | null;

  /**
   * Los siete campos que dependen del presupuesto.
   *
   * Vienen `null` —y `semaforo` en `SIN_PRESUPUESTO`— en los tres ejes que no
   * se presupuestan: cliente, grupo y tipo de ítem. No es un hueco por cargar:
   * es que ahí no hay meta contra la que medir, y la pantalla lo dice con
   * palabras en lugar de dejar una columna de guiones sin motivo.
   */
  presupuesto: string | null;
  cumplimiento: string | null;
  ideal: string | null;
  brecha: string | null;
  semaforo: Semaforo;
  proyeccion: string | null;
  cumplimiento_proyectado: string | null;
  venta_diaria_promedio: string | null;
  venta_diaria_requerida: string | null;
  dias_habiles: string | null;
  dias_trabajados: string | null;
}

/**
 * Una fila del resumen: el miembro y sus indicadores.
 *
 * En el eje **cliente** `clave` y `nombre` traen el mismo texto, porque la
 * fuente no entrega NIT ni código de cliente: es la única dimensión sin
 * identificador propio. La pantalla no pinta columna de código en ese eje —sería
 * la misma cadena repetida al lado—; ver `ejeSinClavePropia`.
 */
export interface FilaResumenAgro extends IndicadoresAgro {
  clave: string;
  nombre: string;
  /**
   * Último día **dentro del corte** con venta de este miembro.
   *
   * Acotado al corte, no es la última venta histórica: filtrar por julio y leer
   * «12 de julio» significa que fue su último día *en julio*. Se llama venta y
   * no compra porque el mismo campo, en el eje de vendedor, no describe la
   * compra de nadie; la pantalla lo rotula según el eje.
   */
  ultima_venta?: string | null;
}

// ── Trazabilidad del cálculo ─────────────────────────────────────────────────

/**
 * Lo que se dejó fuera de los totales, y por qué.
 *
 * Existe para que la cifra del reporte se pueda conciliar con el origen sin
 * adivinar la diferencia. No se esconde en una pista: va escrito al pie de cada
 * reporte.
 */
export interface FilaCostoAgro {
  clave: string;
  nombre: string;
  venta: string;
  /** Kilos que cuentan: cero en los ítems vendidos por unidad. */
  kilos: string;
  /**
   * `KG` o `UND`. En `UND` el ítem se vende por unidad: `cantidad` son sus
   * unidades y todas las columnas «por kilo» de la fila van por unidad.
   */
  unidad_medida: "KG" | "UND";
  cantidad: string;
  venta_por_kilo: string | null;
  costo: string | null;
  /** `costo ÷ kilos`; `null` sin costo completo o sin kilos. */
  costo_por_kilo: string | null;
  costo_porcentaje: string | null;
  impuesto: string;
  margen_valor: string | null;
  margen_porcentaje: string | null;
  cobertura_costo: string | null;
  /** Costo promedio de inventario según SIESA, $/kg; solo en filas de producto. */
  costo_inventario_kilo: string | null;
  /** `costo_inventario_kilo × kilos`, comparable con `costo`. */
  costo_inventario: string | null;
  /** Precio de la lista configurada, $/kg, sin impuestos. */
  precio_lista_kilo: string | null;
  /** `(costo inventario − costo facturación) / costo facturación`, fracción. */
  diferencia_costo: string | null;
  /** La diferencia supera el umbral configurado: revisar el costo en SIESA. */
  alerta_costo: boolean;
  /** Último costo de ingreso real (kardex, sin traslados), $/kg; solo en filas de producto. */
  ultimo_costo_kilo: string | null;
  /** Fecha de ese ingreso (ISO). */
  ultimo_costo_fecha: string | null;
  productos: FilaCostoAgro[];
}

/** De dónde salen las columnas de costo de inventario. */
export interface FotoCostosAgro {
  fecha: string;
  capturado_en: string | null;
  bodegas: Record<string, string>;
  lista: string;
  productos_con_costo: number;
  productos_sin_costo: number;
  umbral_alerta: string;
}

export interface RespuestaCostosAgro {
  fecha_corte: string;
  consolidado: FilaCostoAgro;
  centros: FilaCostoAgro[];
  categorias: FilaCostoAgro[];
  productos: FilaCostoAgro[];
  /** `null` mientras no se haya capturado ninguna foto de costos. */
  costo_inventario: FotoCostosAgro | null;
}

export interface ResultadoCapturaCostosAgro {
  fecha: string;
  desde: string;
  hasta: string;
  productos: number;
  con_costo: number;
  sin_costo: number;
  sin_codigo: number;
  /** Productos que quedaron con último costo de ingreso tras leer el kardex. */
  ultimo_costo: number;
  errores: number;
  duracion_ms: number;
  bodegas: Record<string, string>;
  lista: string;
  detalle_errores: string[];
}

export interface EstadoCostosAgro {
  fecha: string | null;
  capturado_en: string | null;
  productos: number;
  con_costo: number;
  bodegas: Record<string, string>;
  lista: string;
}

/** Un ítem del catálogo y cómo lo mide SIESA, para decidir si va por unidad. */
export interface ItemUnidadAgro {
  clave: string;
  nombre: string;
  /** UM del maestro de SIESA (`KG`, `U`, `UN`…); `null` si aún no se consultó. */
  unidad_siesa: string | null;
  vendido_por_unidad: boolean;
  unidades_vendidas: string | null;
  /** Kilos que SIESA asignó en el rango (nominales si el ítem va por unidad). */
  kilos_siesa: string | null;
  /** `kilos_siesa ÷ unidades_vendidas`: el peso por unidad que SIESA asume. */
  kilos_por_unidad: string | null;
}

export interface ConciliacionAgro {
  impuesto_valor: string;
  impuesto_kilos: string;
  /**
   * Suma de `LineasFacturadas` de las filas de impuesto: **líneas, no filas**.
   *
   * No tiene por qué coincidir con el campo `impuesto` de una corrida de
   * ingesta, que cuenta filas del origen —una fila puede traer varias líneas
   * facturadas—. En una carga real de siete días fueron 170 filas y 180 líneas.
   * Las dos cifras son correctas y cuentan cosas distintas; la interfaz las
   * separa donde aparecen juntas, o la diferencia se lee como diez filas
   * perdidas.
   */
  impuesto_lineas: number;
  /** Redactada por el backend; se publica tal cual, no se reescribe aquí. */
  nota: string;
}

/** El total de una dimensión de presupuesto, para contrastarlo con las demás. */
export interface CuadreDimensionAgro {
  dimension: string;
  etiqueta: string;
  total_monto: string;
  total_kilos: string;
}

/**
 * ¿Las cuatro descomposiciones dan el mismo total?
 *
 * Si el presupuesto por vendedor suma distinto que el presupuesto por especie,
 * uno de los dos repartos está mal, porque los dos describen el mismo dinero.
 * **El sistema no lo corrige** —repartir la diferencia sería inventarse la meta
 * de alguien—: lo publica, y quien lo capturó lo arregla.
 */
export interface CuadrePresupuestoAgro {
  periodo: string;
  cuadra: boolean;
  /** Diferencia entre el total más alto y el más bajo. Cero cuando cuadra. */
  diferencia_monto: string;
  diferencia_kilos: string;
  mensaje: string;
  dimensiones: CuadreDimensionAgro[];
}

/**
 * De dónde sale cada número, y qué se dejó fuera.
 *
 * Viaja en toda respuesta de reporte. `cuadre` va aquí y no solo en la pantalla
 * de presupuesto porque un descuadre entre descomposiciones invalida la lectura
 * de cualquier reporte, y quien mire un cumplimiento tiene derecho a enterarse
 * sin ir a buscarlo a otra pantalla.
 */
export interface ParametrosCalculoAgro {
  fecha_corte: string;
  dias_habiles: string | null;
  dias_trabajados: string | null;
  umbrales: Record<string, string>;
  /** La dimensión contra la que se midió, o `null` si el eje no tiene meta. */
  dimension_presupuesto: string | null;
  cuadre: CuadrePresupuestoAgro | null;
  conciliacion: ConciliacionAgro;
  /** Las fórmulas tal como están escritas en la especificación. */
  formulas: Record<string, string>;
}

// ── Reportes ─────────────────────────────────────────────────────────────────

export interface RespuestaResumenAgro {
  periodo: string;
  fecha_corte: string;
  medida: Medida;
  por: EjeResumenAgro;
  consolidado: IndicadoresAgro;
  filas: FilaResumenAgro[];
  parametros_calculo: ParametrosCalculoAgro;
}

// ── Serie mensual del año ────────────────────────────────────────────────────

/**
 * Un mes de un miembro: la venta en las **dos** medidas y su meta.
 *
 * Trae pesos y kilos a la vez en lugar de depender del conmutador `medida`,
 * porque el tablero anual enseña las dos columnas juntas. Con una medida por
 * respuesta habría que pedir el año dos veces y casar dos listas de doce meses
 * por índice; el día que se desalinearan, nadie lo notaría.
 */
export interface MesSerieAgro {
  /** `"2026-08"`, y solo el año (`"2026"`) en el total. */
  periodo: string;
  /**
   * 1–12, y **0 en el total del año**.
   *
   * El cero no es un mes: es la etiqueta de «esto es el año entero», explícita
   * para que la pantalla no tenga que reconocer el total por su posición.
   */
  mes: number;
  /**
   * `false` si el mes no tiene fila en `periodos`.
   *
   * No es lo mismo que un mes sin venta: aquel está abierto y no vendió, y este
   * no existe todavía. La pantalla los distingue en lugar de pintar doce ceros.
   */
  abierto: boolean;

  venta_valor: string;
  kilos: string;

  presupuesto: string | null;
  presupuesto_kilos: string | null;
  cumplimiento: string | null;
  cumplimiento_kilos: string | null;
  /** `V - P` en pesos. Negativo cuando falta para la meta. */
  diferencia: string | null;
  proyeccion: string | null;
  cumplimiento_proyectado: string | null;
  semaforo: Semaforo;
}

/**
 * Un miembro del eje con sus doce meses y el total del año.
 *
 * `total` **no promedia los doce cumplimientos**: es un mes más calculado sobre
 * las sumas del año. Promediar ratios daría el mismo peso a un enero de mil
 * millones que a un diciembre de cien.
 *
 * Las magnitudes del total que pueden faltar —las dos metas, la proyección—
 * viajan vacías si les falta el término en algún mes abierto. Sumar solo los
 * meses que la tienen publicaría un año más barato que el real con toda la
 * pinta de estar completo.
 */
export interface FilaSerieAgro {
  clave: string;
  nombre: string;
  /** Doce entradas, de enero a diciembre, siempre las doce y en orden. */
  meses: MesSerieAgro[];
  total: MesSerieAgro;
}

/** `GET /agro/serie-mensual` — el año mes a mes por un eje. */
export interface RespuestaSerieMensualAgro {
  anio: number;
  eje: EjeResumenAgro;
  /** La dimensión contra la que se midió, o `null` si el eje no tiene meta. */
  dimension_presupuesto: string | null;
  fecha_corte: string;
  /** `["2026-01", …, "2026-12"]`, para alinear las columnas. */
  periodos: string[];
  filas: FilaSerieAgro[];
  /** El año entero, con los mismos doce meses agregados sobre todas las filas. */
  totales: FilaSerieAgro;
}

/**
 * Una fila de un cruce: las claves de sus dos o tres ejes.
 *
 * `claves` y `nombres` son listas alineadas con `ejes` en vez de campos con
 * nombre fijo, y es deliberado: los dos cruces tienen distinto número de ejes y
 * con campos fijos el de dos tendría uno vacío. La pantalla recorre `ejes` y
 * pinta una columna por cada uno.
 */
export interface FilaCruceAgro extends IndicadoresAgro {
  claves: string[];
  nombres: string[];
}

export interface RespuestaCruceAgro {
  periodo: string;
  fecha_corte: string;
  medida: Medida;
  por: EjeCruceAgro;
  /** Los ejes del cruce, en orden. `claves` y `nombres` van alineados con él. */
  ejes: string[];
  /**
   * El total del corte entero, **sin truncar**, aunque `filas` sí lo esté.
   *
   * Es lo que mantiene cierta la participación: con la suma del top-N como
   * denominador, las participaciones sumarían 100 % por construcción y un
   * cliente que es el 19 % de la compañía se publicaría como 20,3 %.
   */
  consolidado: IndicadoresAgro;
  filas: FilaCruceAgro[];
  /**
   * `true` si la respuesta trae solo las primeras `limite` filas por venta.
   *
   * Pasa de verdad y con diferencias grandes: en un corte real, las 500 filas
   * publicadas de vendedor × cliente × producto sumaban 2.949 M contra un
   * consolidado de 3.147 M. Casi 200 millones fuera de la vista no caben en una
   * nota al pie.
   */
  truncado: boolean;
  /** Tope de filas del servidor. **No es un parámetro de la petición.** */
  limite: number;
  parametros_calculo: ParametrosCalculoAgro;
}

export interface PuntoComparativoDiarioCruce {
  fecha: string;
  venta_actual: string | null;
  fecha_anterior: string | null;
  venta_anterior: string | null;
}

export interface RespuestaComparativoDiarioCruce {
  periodo: string;
  medida: Medida;
  desde: string;
  hasta: string;
  dias: PuntoComparativoDiarioCruce[];
}

/** Un vendedor, un cliente o un producto del árbol `GET /agro/cruce/jerarquia`. */
export interface NodoJerarquiaAgro {
  clave: string;
  nombre: string;
  /** En la medida del reporte (pesos o kilos). */
  venta: string;
  kilos: string;
  margen_porcentaje: string | null;
  /** Sobre la venta del corte completo, en todos los niveles. */
  participacion: string | null;
  hijos: NodoJerarquiaAgro[];
}

export interface RespuestaJerarquiaCruceAgro {
  periodo: string;
  fecha_corte: string;
  medida: Medida;
  total: NodoJerarquiaAgro;
  vendedores: NodoJerarquiaAgro[];
  parametros_calculo: ParametrosCalculoAgro;
}

/** Un día (o el rango) repartido como lo sigue gerencia; las cuatro clases suman `total`. */
export interface DesgloseDiaAgro {
  fecha: string;
  total: string;
  canales: string;
  cortes: string;
  servicios: string;
  otros: string;
  /** Facturas distintas del día; `null` si la fuente de facturas no respondió. */
  documentos: number | null;
}

export interface CentroSeguimientoAgro {
  centro: string;
  nombre: string;
  dias: DesgloseDiaAgro[];
  acumulado: DesgloseDiaAgro;
}

/** `GET /agro/venta-diaria/seguimiento`. */
export interface RespuestaSeguimientoDiarioAgro {
  periodo: string;
  desde: string;
  hasta: string;
  medida: Medida;
  fechas: string[];
  centros: CentroSeguimientoAgro[];
  total: CentroSeguimientoAgro;
  documentos_error: string | null;
  parametros_calculo: ParametrosCalculoAgro;
}

export interface FilaVentaDiariaAgro {
  /** Código de centro de operación: `301`, `302`. */
  centro: string;
  nombre: string;
  /** Un valor por fecha, en el orden de `fechas`. `null` = sin venta registrada. */
  valores: (string | null)[];
  total: string;
}

/**
 * La fila de totales, en un campo propio y no como una fila más.
 *
 * Mezclada entre las filas habría que reconocerla por su nombre, y esa
 * convención se rompe el día que alguien bautice así un centro.
 */
export interface TotalesVentaDiariaAgro {
  valores: (string | null)[];
  total: string;
  /**
   * `Σ (P_i / H_i)` sobre los centros: la suma de las líneas de referencia de
   * las filas, no el presupuesto agregado partido por unos días ponderados.
   *
   * `null` si ningún centro tiene presupuesto, y también si alguno lo tiene y no
   * tiene días hábiles: ahí el término es incalculable y sumar solo el resto
   * publicaría una referencia más baja que la real con pinta de completa.
   */
  presupuesto_diario: string | null;
}

export interface RespuestaVentaDiariaAgro {
  periodo: string;
  fecha_corte: string;
  desde: string;
  hasta: string;
  medida: Medida;
  fechas: string[];
  /**
   * `presupuesto_mensual / H` por centro, indexado por código de C.O.
   *
   * Sale de la dimensión `centro_operacion`, la única de las cuatro que reparte
   * la meta por la unidad que tiene calendario. Hoy llega `{"301": null,
   * "302": null}` mientras nadie capture presupuesto, y ese estado se explica en
   * pantalla en vez de dejar la columna de referencia en blanco.
   */
  presupuesto_diario_por_centro: Record<string, string | null>;
  filas: FilaVentaDiariaAgro[];
  totales: TotalesVentaDiariaAgro;
  parametros_calculo: ParametrosCalculoAgro;
}

// ── Presupuesto ──────────────────────────────────────────────────────────────

/** La meta de un miembro dentro de una dimensión. */
export interface MiembroDimensionAgro {
  tipo: string;
  clave: string;
  nombre: string;
  activo: boolean;
}

export interface MetaAgro {
  dimension: string;
  clave: string;
  nombre: string;
  monto: string;
  kilos: string;
}

/**
 * El presupuesto del período **visto por una dimensión**, con su total.
 *
 * `total_monto` es el presupuesto de la compañía repartido por esta dimensión,
 * no el de un trozo. Por eso no existe ningún total por encima de este: sumar
 * los de dos dimensiones contaría el mismo dinero dos veces.
 */
export interface PresupuestoDimensionAgro {
  dimension: string;
  etiqueta: string;
  /**
   * `false` cuando nadie ha capturado nada en esta dimensión.
   *
   * No es lo mismo que un presupuesto de cero: aquel es una afirmación del
   * negocio y este es la ausencia de la parametrización.
   */
  definido: boolean;
  total_monto: string;
  total_kilos: string;
  filas: MetaAgro[];
}

/** Cuerpo de `PUT /agro/presupuesto`. */
export interface EntradaPresupuestoAgro {
  periodo: string;
  /** Obligatoria: sin ella no se sabe en cuál de los cuatro repartos va la cifra. */
  dimension: DimensionPresupuestoAgro;
  clave: string;
  etiqueta?: string | null;
  monto: string;
  kilos: string;
  /** Mínimo cinco caracteres; el backend rechaza «ajuste» a secas. */
  motivo: string;
}

export interface HistorialAgro {
  cuando: string;
  quien: string | null;
  dimension: string;
  clave: string;
  campo: string;
  valor_anterior: string | null;
  valor_nuevo: string | null;
  motivo: string;
}

export interface ErrorFilaAgro {
  fila: number;
  motivo: string;
}

/**
 * Resultado de la carga masiva, con el cuadre recién calculado.
 *
 * El cuadre viaja aquí a propósito: el momento de ver que las cuatro
 * descomposiciones no dan lo mismo es justo después de subirlas, cuando quien
 * lo hizo todavía tiene el archivo abierto.
 */
export interface ResultadoCargaAgro {
  aceptadas: number;
  rechazadas: number;
  errores: ErrorFilaAgro[];
  cuadre: CuadrePresupuestoAgro;
}

// ── Calendario ───────────────────────────────────────────────────────────────

/**
 * Días hábiles y trabajados de un centro de operación.
 *
 * La unidad de calendario de agropecuaria es el **centro** —301 y 302—, no una
 * zona: son dos y pueden abrir días distintos. Admiten media jornada, así que
 * son decimales (`"27.5"`).
 */
export interface CalendarioAgro {
  centro: string;
  nombre: string;
  dias_habiles: string;
  dias_trabajados: string | null;
  ideal: string | null;
  fecha_corte: string | null;
  /**
   * `true` si los días trabajados los derivó el sistema de la fecha de corte;
   * `false` si los escribió el usuario, cuya afirmación manda.
   */
  derivado: boolean;
  /**
   * Días hábiles que propone el sistema para el mes: patrón del centro (Planta
   * lunes a domingo, Montería lunes a sábado) menos festivos de Colombia.
   */
  dias_habiles_sugeridos: string | null;
}

/** `dias_trabajados` nulo significa **derivado** de la fecha de corte. */
export interface EntradaCalendarioAgro {
  dias_habiles: string;
  dias_trabajados: string | null;
}

// ── Ingesta ──────────────────────────────────────────────────────────────────

export interface CorridaAgro {
  id: number;
  cuando: string;
  quien: string | null;
  fuente: string;
  desde: string | null;
  hasta: string | null;
  estado: string;
  filas_leidas: number;
  aceptadas: number;
  rechazadas: number;
  /**
   * Filas de impuesto cargadas. Van **dentro** de `aceptadas` —se guardan— y se
   * cuentan aparte porque son las que no van a aparecer en ningún total.
   *
   * Cuenta **filas del origen**, no líneas facturadas: es otra cifra que
   * `conciliacion.impuesto_lineas`, y las dos son correctas. Sin este número,
   * conciliar la corrida contra el origen daría una diferencia sin explicación.
   */
  impuesto: number;
  duracion_ms: number | null;
}

export interface RechazoAgro {
  fila: number | null;
  campo: string | null;
  valor: string | null;
  motivo: string;
}

// ── Presupuesto mensual configurable ──────────────────────────────────────────
//
// Este módulo es **distinto** del presupuesto por dimensiones de arriba. Aquí
// hay cuatro bloques independientes —comercial, agro distribución, servicio y
// nacional— y el total mensual **es la suma de los cuatro**, porque cada bloque
// es una meta distinta. En el presupuesto por dimensiones, las cuatro
// descomposiciones describen el mismo dinero y no se suman; aquí sí.
//
// Fuente: `backend/app/schemas/agro.py` (clases `*Mensual*`) y
// `backend/app/api/v1/agro.py` (rutas bajo `/agro/presupuesto-mensual`).

/** Los cuatro bloques del presupuesto mensual. Son independientes y se suman. */
export type BloqueMensual =
  | "commercial"
  | "agro_distribucion"
  | "servicio"
  | "nacional";

/**
 * Los tres bloques que se capturan como filas de detalle.
 *
 * El bloque de servicio se captura aparte —un solo valor mensual— y no
 * admite filas de detalle.
 */
export type BloqueDetalleMensual =
  | "commercial"
  | "agro_distribucion"
  | "nacional";

/** Categorías A–F y Z que se asignan a los vendedores del bloque comercial. */
export type CategoriaMensual = "A" | "B" | "C" | "D" | "E" | "F" | "Z";

/** Una fila de presupuesto mensual de un bloque de detalle. */
export interface DetalleMensual {
  id: number | null;
  bloque: BloqueMensual;
  cliente_clave: string | null;
  vendedor_clave: string | null;
  categoria: string | null;
  cliente_etiqueta: string | null;
  vendedor_etiqueta: string | null;
  monto: string;
  kilos: string;
}

/**
 * Cuerpo de `PUT /agro/presupuesto-mensual/detalle?periodo=`.
 *
 * El bloque de servicio no se captura aquí: tiene su propio endpoint porque es
 * un solo valor mensual sin descomposición.
 *
 * Los bloques `agro_distribucion` y `nacional` tienen vendedor fijo en el
 * backend (`AGROPECUARIA` y `JUAN SIERRA`): si no se envía, el backend lo fija;
 * si se envía con otro valor, lo rechaza. La pantalla no lo envía para esos
 * bloques.
 */
export interface EntradaDetalleMensual {
  bloque: BloqueDetalleMensual;
  cliente_clave?: string | null;
  vendedor_clave?: string | null;
  categoria?: string | null;
  cliente_etiqueta?: string | null;
  vendedor_etiqueta?: string | null;
  monto: string;
  kilos: string;
}

/** El bloque de servicio: un solo valor mensual. */
export interface ServicioMensual {
  monto: string;
  kilos: string;
}

/** Cuerpo de `PUT /agro/presupuesto-mensual/servicio?periodo=`. */
export interface EntradaServicioMensual {
  monto: string;
  kilos: string;
}

/**
 * Una asignación configurable: bloque → vendedor / cliente / categoría.
 *
 * `vendedor_clave`, `cliente_clave` y `categoria` son opcionales porque no
 * todos los bloques los usan: el bloque de servicio no tiene vendedor ni
 * cliente, y la categoría A–F solo aplica al bloque comercial.
 */
export interface MapeoMensual {
  id: number;
  bloque: BloqueMensual;
  vendedor_clave: string | null;
  cliente_clave: string | null;
  categoria: string | null;
  activo: boolean;
}

/**
 * Cuerpo de `PUT /agro/presupuesto-mensual/mapeos`.
 *
 * Si `mapeo_id` se envía como parámetro de consulta, el backend actualiza la
 * asignación existente; si no, crea una nueva.
 */
export interface EntradaMapeoMensual {
  bloque: BloqueMensual;
  vendedor_clave?: string | null;
  cliente_clave?: string | null;
  categoria?: string | null;
  activo: boolean;
}

/** El total de un bloque en el período, con sus filas de detalle. */
export interface BloqueMensualResumen {
  bloque: BloqueMensual;
  total_monto: string;
  total_kilos: string;
  filas: DetalleMensual[];
}

export interface ResumenEjecutivoPresupuesto {
  gerencia_comercial: string;
  oficina: string;
  distribucion: string;
  servicios: string;
  gran_total: string;
  negocios_especiales: string;
  /** Gran total + Negocios especiales. */
  total_planta: string;
  monteria: string;
  /** Total Planta + Montería. */
  gran_total_compania: string;
  anio: number;
  total_ppto_anual: string;
  meses_con_presupuesto: number;
}

export interface EntradaPresupuestoEjecutivo {
  gerencia_comercial: string;
  oficina: string;
  servicios: string;
  negocios_especiales: string;
  monteria: string;
}

export type EstadoLineaNegocio = "en_meta" | "en_riesgo" | "atrasado" | "sin_presupuesto";

export type ClaveLineaNegocio =
  | "gerencia_comercial"
  | "oficina"
  | "distribucion"
  | "servicios"
  | "gran_total"
  | "negocios_especiales"
  | "total_planta"
  | "monteria"
  | "gran_total_compania";

/** Una fila de la tabla ejecutiva del negocio, con su venta del corte. */
export interface LineaNegocio {
  clave: ClaveLineaNegocio;
  nombre: string;
  descripcion: string;
  es_total: boolean;
  presupuesto: string;
  venta: string;
  cumplimiento: string | null;
  proyeccion: string | null;
  proyeccion_porcentaje: string | null;
  estado: EstadoLineaNegocio;
  enlace: string | null;
}

export interface CumplimientoLineas {
  periodo: string;
  fecha_corte: string;
  dias_habiles: string | null;
  dias_trabajados: string | null;
  ideal: string | null;
  dias_habiles_monteria: string | null;
  dias_trabajados_monteria: string | null;
  lineas: LineaNegocio[];
  venta_sin_clasificar: string;
  umbral_meta: string;
  umbral_riesgo: string;
}

/**
 * El presupuesto mensual completo: los cuatro bloques y el total.
 *
 * A diferencia del presupuesto por dimensiones, aquí `total_monto` **es la
 * suma de los cuatro bloques**, porque cada bloque es una meta independiente.
 */
export interface ResumenPresupuestoMensual {
  periodo: string;
  bloques: BloqueMensualResumen[];
  total_monto: string;
  total_kilos: string;
  resumen_ejecutivo: ResumenEjecutivoPresupuesto;
}

// ── Importación configurable del Excel comercial ──────────────────────────────
//
// El libro anual trae una hoja `RESUMEN (MES)` con los canales como filas
// (`SUPER MAYORISTA`, `MAYORISTA`, `TAT`, `Call Center`…) y los meses `ENE..DIC`
// como columnas. La importación lee el valor del mes del período **tal cual
// está almacenado** (sin escalar por 1 000) y lo vuelca en el bloque
// **commercial**, mapeando cada canal a vendedor, cliente y categoría A–F
// mediante la configuración de canales. Los canales sin mapeo se rechazan con
// su motivo.

/** Un mapeo de canal del Excel → vendedor / cliente / categoría A–F. */
export interface CanalMapeoMensual {
  id: number;
  /** Canal normalizado: mayúsculas, sin tildes, espacios colapsados. */
  canal: string;
  vendedor_clave: string | null;
  cliente_clave: string | null;
  categoria: string | null;
  activo: boolean;
}

/**
 * Cuerpo de `PUT /agro/presupuesto-mensual/canales/mapeos`.
 *
 * Si `mapeo_id` se envía como parámetro de consulta, el backend actualiza el
 * mapeo existente; si no, crea uno nuevo. Los tres campos —vendedor, cliente y
 * categoría— son obligatorios, porque la importación escribe filas del bloque
 * comercial y ese bloque los exige.
 */
export interface EntradaCanalMapeoMensual {
  canal: string;
  vendedor_clave: string;
  cliente_clave: string;
  categoria: string;
  activo: boolean;
}

/** Una fila del resultado de la importación: un canal del Excel. */
export interface FilaImportacionComercial {
  canal: string;
  vendedor_clave: string | null;
  cliente_clave: string | null;
  categoria: string | null;
  monto: string;
  kilos: string;
  /** `true` si se volcó al bloque comercial; `false` si se rechazó. */
  aceptada: boolean;
  /** Por qué se rechazó; `null` en las aceptadas. */
  motivo: string | null;
}

/**
 * Resultado de la importación del Excel comercial: aceptados y rechazados.
 *
 * El total es la suma de las filas aceptadas, no la del libro: lo que se
 * rechazó no entra al presupuesto.
 */
export interface ResultadoImportacionComercial {
  periodo: string;
  aceptadas: number;
  rechazadas: number;
  total_monto: string;
  total_kilos: string;
  filas: FilaImportacionComercial[];
}
