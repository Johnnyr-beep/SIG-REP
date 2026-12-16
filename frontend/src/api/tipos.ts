/**
 * Tipos del contrato de API (`docs/API.md`).
 *
 * Regla que atraviesa todo el archivo: **importes, cantidades y porcentajes son
 * `string`**. No es una omisión ni una comodidad —es el contrato— y tipar esos
 * campos como `number` haría que TypeScript bendijera precisamente la operación
 * que corrompe los datos. Un indicador indefinido llega como `null` y se pinta
 * «—».
 */

// ── Sesión ───────────────────────────────────────────────────────────────────

export type Rol = "ADMIN" | "GERENTE" | "ANALISTA" | "JEFE_PDV" | "CONSULTA";

export interface Usuario {
  id: number;
  usuario: string;
  nombre: string;
  rol: Rol;
  /**
   * Clave provisional pendiente de cambiar.
   *
   * La activan el alta de una cuenta y todo restablecimiento hecho por un
   * administrador. Mientras valga `true` la aplicación no deja abrir ninguna
   * otra pantalla: sin ese bloqueo la marca no significaría nada y la clave que
   * un tercero escribió en un papel seguiría sirviendo indefinidamente.
   */
  debe_cambiar_password: boolean;
  /** Puntos de venta visibles para el usuario; vacío en los roles globales. */
  puntos_venta: ReferenciaSimple[];
  permisos: string[];
}

/** Cuerpo de `POST /auth/cambiar-clave`. */
export interface CambioClave {
  clave_actual: string;
  clave_nueva: string;
}

/** Mínimo de caracteres de `clave_nueva`; se valida antes de enviar. */
export const LARGO_MINIMO_CLAVE = 12;

export interface TokensAcceso {
  token_acceso: string;
  token_refresco: string;
  tipo: string;
}

export interface TokenRenovado {
  token_acceso: string;
}

export interface CuerpoError {
  detalle?: string;
  codigo?: string;
}

// ── Referencias ──────────────────────────────────────────────────────────────

/**
 * Referencia a una entidad de catálogo dentro de una fila de reporte.
 *
 * El contrato escribe `{punto_venta, categoria, ...}` sin fijar si viaja el
 * nombre a secas o un objeto con código y nombre. Aceptar ambas formas cuesta
 * una función de dos líneas y evita que la interfaz se rompa el día que el
 * backend cierre esa ambigüedad en un sentido o en otro.
 */
export type ReferenciaSimple =
  | string
  | {
      id?: number | null;
      codigo?: string | null;
      codigo_co?: string | null;
      nombre?: string | null;
    };

// ── Catálogos ────────────────────────────────────────────────────────────────

export interface Grupo {
  id: number;
  codigo: string;
  nombre: string;
}

export interface PuntoVenta {
  id: number;
  /** Centro de operación de SIESA. Es la llave de integración. */
  codigo_co: string;
  nombre: string;
  grupo: ReferenciaSimple;
  zona: ReferenciaSimple;
  activo: boolean;
  /** `false` en los PDV que venden sin presupuesto (p. ej. 432 EVENTOS). */
  presupuestado: boolean;
}

export interface FilaInventarioPdv {
  compania: number | null;
  punto_venta: string | null;
  codigo_producto: string | null;
  referencia: string | null;
  producto: string | null;
  unidad: string | null;
  /** Existencia al último cierre acumulado en SIESA (base del costo promedio). */
  existencia: string | null;
  /** Salidas de los días que SIESA aún no acumuló. */
  salida_sin_confirmar: string | null;
  /** Existencia real a la hora de la foto (`existencia − salida_sin_confirmar`); puede ser negativa. */
  existencia_actual: string | null;
  disponible: string | null;
  comprometida: string | null;
  pendiente_entrada: string | null;
  pendiente_salida: string | null;
  /** Costo promedio por unidad del inventario del punto (ponderado entre sus bodegas). */
  costo_promedio_instalacion: string | null;
  /** ?ltimo costo de ingreso de la referencia al punto seg?n el kardex. */
  ultimo_costo_unitario: string | null;
  ultimo_costo_fecha: string | null;
  datos: Record<string, string | null>;
}

export interface RespuestaInventarioPdv {
  columnas: string[];
  filas: FilaInventarioPdv[];
  total: number;
  /** Cuándo se descargó de SIESA la foto publicada; `null` si no se sabe. */
  actualizado_en: string | null;
}

export interface RespuestaExistenciasBodega {
  columnas: string[];
  filas: Array<Record<string, string | null>>;
  total: number;
}

export interface Categoria {
  id: number;
  codigo: string;
  nombre: string;
  orden: number;
}

export interface Zona {
  id: number;
  nombre: string;
  puntos_venta: ReferenciaSimple[];
}

export interface AgroTatVenta {
  fecha_documento: string;
  hora_documento: string | null;
  nro_documento: string;
  tipo_comercial: string | null;
  cliente_factura: string | null;
  razon_social_cliente: string | null;
  codigo_sucursal: string | null;
  descripcion_sucursal: string | null;
  direccion_sucursal: string | null;
  cantidad_inv: string;
  valor_subtotal: string;
  co_id: string | null;
  precio_unitario: string | null;
  /** Costo promedio unitario SIESA del día, centro e ítem; `null` si no hay costo. */
  costo_unitario: string | null;
  costo_total: string | null;
  margen: string | null;
  costo_porcentaje: string | null;
  margen_porcentaje: string | null;
}

export interface AgroTatResumen {
  filas: AgroTatVenta[];
  total_cantidad: string;
  total_subtotal: string;
  /** Solo sobre las líneas con costo; `null` si ninguna lo tiene. */
  total_costo: string | null;
  total_margen: string | null;
  costo_porcentaje: string | null;
  margen_porcentaje: string | null;
  lineas: number;
  lineas_con_costo: number;
  tipos_comerciales: string[];
  /** Ítems de factura del rango (`1331 - LOMO FINO ...`), sin aplicar el filtro de ítem. */
  items: string[];
  /** Razones sociales del rango, sin aplicar filtros. */
  clientes: string[];
  respaldo_local: boolean;
}

export interface AgroTatIngesta {
  corrida_id: number;
  filas_leidas: number;
  filas_insertadas: number;
}

export interface AgroMonteriaVenta {
  fecha_documento: string;
  /** Tal como lo entrega SIESA: `302-1FE-13631`. */
  nro_documento: string;
  co_id: string;
  nit_cliente: string | null;
  cliente: string | null;
  referencia: string | null;
  descripcion_item: string | null;
  /** `2003 - CANAL DE CERDO`, la misma forma que el ítem de Ventas TAT. */
  item: string | null;
  /** `UND` si el negocio marcó el ítem como vendido por unidad; `KG` en el resto. */
  unidad_medida: "UND" | "KG";
  cantidad: string;
  /** `null` en los ítems por unidad: el peso del CSV es nominal, no pesado. */
  peso_kilo: string | null;
  /** `Valor_neto` del CSV, que incluye el IVA del ítem. */
  valor_neto: string;
  /** Venta sin IVA, descontada con la tarifa que SIESA reportó para el ítem. */
  valor_subtotal: string;
  impuesto: string;
  tipo_documento: string | null;
  /** `valor_subtotal / cantidad`. */
  precio_unitario: string | null;
  /** Costo promedio unitario SIESA del día, el centro 302 y el ítem; `null` si no hay costo. */
  costo_unitario: string | null;
  costo_total: string | null;
  margen: string | null;
  costo_porcentaje: string | null;
  margen_porcentaje: string | null;
}

export interface AgroMonteriaResumen {
  filas: AgroMonteriaVenta[];
  total_cantidad: string;
  /** Kilos pesados: solo ítems en KG. */
  total_kilos: string;
  /** Unidades vendidas: solo ítems en UND. */
  total_unidades: string;
  /** Venta sin IVA; base de costo y margen. */
  total_subtotal: string;
  total_impuesto: string;
  /** Venta con IVA, tal como la factura. */
  total_neto: string;
  /** Solo sobre las líneas con costo; `null` si ninguna lo tiene. */
  total_costo: string | null;
  total_margen: string | null;
  costo_porcentaje: string | null;
  margen_porcentaje: string | null;
  lineas: number;
  lineas_con_costo: number;
  /** Ítems del rango, sin aplicar el filtro de ítem. */
  items: string[];
  /** Clientes del rango, sin aplicar filtros. */
  clientes: string[];
  respaldo_local: boolean;
}

export interface AgroMonteriaIngesta {
  corrida_id: number;
  filas_leidas: number;
  filas_insertadas: number;
}

export interface MapeoCategoria {
  texto_siesa: string;
  categoria: ReferenciaSimple;
}

// ── Calendario ───────────────────────────────────────────────────────────────

export interface FilaCalendario {
  zona: ReferenciaSimple;
  /** Decimal con una posición: admite media jornada (`"27.5"`). */
  dias_habiles: string | null;
  dias_trabajados: string | null;
  /** `dias_trabajados / dias_habiles`, como fracción. */
  ideal: string | null;
  fecha_corte: string;
}

export interface EntradaCalendario {
  dias_habiles: string;
  /** `null` deja que el backend lo derive del calendario y la fecha de corte. */
  dias_trabajados: string | null;
}

// ── Presupuesto ──────────────────────────────────────────────────────────────

export interface FilaPresupuesto {
  punto_venta: ReferenciaSimple;
  categoria: ReferenciaSimple;
  monto: string | null;
  kilos: string | null;
  actualizado_en: string | null;
  actualizado_por: string | null;
}

export interface EntradaPresupuesto {
  periodo: string;
  punto_venta_id: number;
  categoria_id: number;
  monto: string;
  kilos: string;
  motivo: string;
}

export interface CambioPresupuesto {
  cuando: string;
  quien: string;
  campo: string;
  valor_anterior: string | null;
  valor_nuevo: string | null;
  motivo: string | null;
}

export interface ErrorDeFila {
  fila: number;
  motivo: string;
}

export interface ResultadoCargaMasiva {
  aceptadas: number;
  rechazadas: number;
  errores: ErrorDeFila[];
}

export interface Periodo {
  periodo: string;
  cerrado: boolean;
  cerrado_por: string | null;
  cerrado_en: string | null;
}

export interface HistoriaVenta {
  periodo: string;
  punto_venta_id: number;
  punto_venta: string;
  nombre: string;
  monto: string;
  kilos: string;
  motivo: string;
  actualizado_en: string;
  actualizado_por: string | null;
}

export interface EntradaHistoriaVenta {
  periodo: string;
  punto_venta_id: number;
  monto: string;
  kilos: string;
  motivo: string;
}

// ── Reportes ─────────────────────────────────────────────────────────────────

export type Medida = "valor" | "kilos";

export type Semaforo = "VERDE" | "AMARILLO" | "ROJO" | "SIN_PRESUPUESTO";

/**
 * El bloque de indicadores de §4, idéntico en todos los niveles de agregación.
 *
 * Un solo tipo y un solo componente de fila, como pide el contrato: si mañana
 * se añade un indicador, entra una vez y aparece en compañía, grupo, punto de
 * venta y categoría a la vez.
 */
export interface FilaIndicadores {
  presupuesto: string | null;
  venta: string | null;
  cumplimiento: string | null;
  ideal: string | null;
  brecha: string | null;
  semaforo: Semaforo;
  proyeccion: string | null;
  cumplimiento_proyectado: string | null;
  venta_diaria_promedio: string | null;
  venta_diaria_requerida: string | null;
  venta_anio_anterior: string | null;
  crecimiento: string | null;
  margen_valor: string | null;
  margen_porcentaje: string | null;
  margen_parcial_valor?: string | null;
  margen_parcial_porcentaje?: string | null;
  cobertura_costo_parcial?: string | null;
  lineas_con_costo?: number | null;
  lineas_totales?: number | null;
  dias_habiles: string | null;
  dias_trabajados: string | null;
  /**
   * Facturas del corte y `venta ÷ facturas` en la medida activa. Solo en
   * filas de punto de venta y sus agregados; `null` en categorías, sin
   * facturas registradas o (el ticket) con filtro de categoría.
   */
  numero_documentos?: number | null;
  ticket_promedio?: string | null;
}

/**
 * De dónde sale cada número.
 *
 * La gerencia tiene que poder verificar el cálculo a mano; sin estos parámetros
 * junto al resultado, el indicador es un número sin origen. Los umbrales se
 * tipan abiertos porque el contrato no fija sus claves y esta pantalla los
 * enumera tal como lleguen.
 */
export interface ParametrosCalculo {
  dias_habiles: string | null;
  dias_trabajados: string | null;
  fecha_corte: string;
  umbrales: Record<string, string> | null;
}

export interface FilaGrupo extends FilaIndicadores {
  codigo: string;
  nombre: string;
}

export interface VentaSinPresupuesto {
  codigo_co: string;
  nombre: string;
  venta: string | null;
  kilos?: string | null;
}

export interface RespuestaTablero {
  periodo: string;
  fecha_corte: string;
  variacion_proyeccion_presupuesto: string | null;
  fecha_corte_mes_anterior: string | null;
  medida: Medida;
  venta_mes_anterior: string | null;
  variacion_venta_mes_anterior: string | null;
  venta_cierre_mes_anterior: string | null;
  variacion_proyeccion_mes_anterior: string | null;
  venta_promedio_desde_mayo: string | null;
  mes_ultimo_cerrado_promedio: number | null;
  venta_mayo: string | null;
  venta_ultimo_mes_cerrado: string | null;
  variacion_venta_mayo_a_ultimo_mes: string | null;
  variacion_proyeccion_vs_promedio_desde_mayo: string | null;
  numero_documentos: number | null;
  ticket_promedio: string | null;
  margen_parcial_valor: string | null;
  margen_parcial_porcentaje: string | null;
  cobertura_costo_parcial: string | null;
  lineas_con_costo: number;
  lineas_totales: number;
  consolidado: FilaIndicadores;
  grupos: FilaGrupo[];
  ventas_anuales: ResumenVentasAnuales;
  /** Venta de PDV no presupuestados: se reporta aparte, nunca se descarta. */
  sin_presupuesto: VentaSinPresupuesto[];
  parametros_calculo?: ParametrosCalculo | null;
}

export interface FilaVentaAnual {
  punto_venta: string;
  nombre: string;
  valores: string[];
  total: string;
}

export interface ResumenVentasAnuales {
  anio: number;
  filas: FilaVentaAnual[];
  totales_mensuales: string[];
  total: string;
}

export interface FilaCategoriaReporte extends FilaIndicadores {
  /** Nombre de la categoría SIGREP: `RES`, `CERDO`, `POLLO`, … */
  categoria: string;
}

/**
 * Fila de punto de venta del reporte.
 *
 * La referencia viaja **plana**, no anidada: `punto_venta` es el código C.O. de
 * SIESA y `nombre` la etiqueta que lee la gerencia. Mostrar `punto_venta` donde
 * corresponde `nombre` deja la tabla llena de códigos como «402» en lugar de
 * «MALAMBO».
 */
export interface FilaPuntoVentaReporte extends FilaIndicadores {
  /** Código C.O. de SIESA: `402`, `405`, … */
  punto_venta: string;
  nombre: string;
  numero_empleados: number | null;
  categorias: FilaCategoriaReporte[] | null;
}

export interface EmpleadosPuntoVenta {
  punto_venta: string;
  nombre: string;
  numero_empleados: number | null;
}

export interface EntradaEmpleadosPuntoVenta {
  punto_venta_id: number;
  numero_empleados: number;
}

export interface RespuestaCumplimiento {
  periodo: string;
  fecha_corte: string;
  medida: Medida;
  consolidado: FilaIndicadores;
  filas: FilaPuntoVentaReporte[];
  sin_presupuesto?: VentaSinPresupuesto[];
  parametros_calculo?: ParametrosCalculo | null;
}

export interface FilaCostos {
  venta: string;
  kilos: string;
  venta_por_kilo: string | null;
  costo: string | null;
  /** `costo ÷ kilos`; `null` sin costo completo o sin kilos. */
  costo_por_kilo: string | null;
  costo_porcentaje: string | null;
  margen_valor: string | null;
  margen_porcentaje: string | null;
  cobertura_costo: string | null;
  lineas: number;
  lineas_con_costo: number;
  /**
   * Cuántas de `lineas_con_costo` lo tienen estimado: ventas sin acumular en
   * SIESA a las que la ingesta puso el último costo que SIESA asignó al
   * producto en ese punto. Vuelven a cero al reingerir el día ya acumulado.
   */
  lineas_costo_estimado: number;
  /**
   * Último costo de ingreso al punto de venta según el kardex de SIESA, por
   * kilo y ponderado por los kilos vendidos; `null` sin captura o sin entrada
   * registrada. `ultimo_costo_cobertura` dice qué fracción de los kilos lo
   * respalda.
   */
  ultimo_costo_kilo: string | null;
  ultimo_costo_fecha: string | null;
  ultimo_costo_cobertura: string | null;
}

export interface FilaCostoGrupo extends FilaCostos {
  codigo: string;
  nombre: string;
}

export interface FilaCostoPuntoVenta extends FilaCostos {
  punto_venta: string;
  nombre: string;
}

export interface FilaCostoCategoria extends FilaCostos {
  codigo: string;
  nombre: string;
}

export interface FilaCostoProducto extends FilaCostos {
  /** `null` en el grupo «SIN PRODUCTO»: líneas sin ítem (Excel o historia previa). */
  referencia: string | null;
  nombre: string;
}

export interface RespuestaCostos {
  periodo: string;
  fecha_corte: string;
  consolidado: FilaCostos;
  grupos: FilaCostoGrupo[];
  puntos_venta: FilaCostoPuntoVenta[];
  categorias: FilaCostoCategoria[];
  productos: FilaCostoProducto[];
  /** `null` si nunca se ha capturado el último costo del kardex. */
  ultimo_costo_actualizado_en: string | null;
  parametros_calculo: ParametrosCalculo;
}

/** `GET /reportes/precios-pdv`: una columna por lista de precios (caja o punto). */
export interface ListaPrecios {
  columna: string;
  etiqueta: string;
  codigo_co: string | null;
  punto_venta: string | null;
}

export interface ItemListaPrecios {
  /** Compañías de SIESA que traen el ítem; cada una aporta sus propias listas. */
  companias: number[];
  referencia: string;
  descripcion: string;
  unidad: string;
  categoria: string;
  precio_base: string | null;
  /** Columna → precio; solo las listas con precio para este ítem. */
  precios: Record<string, string>;
}

export interface RespuestaPreciosPdv {
  listas: ListaPrecios[];
  categorias: string[];
  items: ItemListaPrecios[];
  total_items_fuente: number;
}

export interface EstadoUltimoCosto {
  actualizado_en: string | null;
  registros: number;
  referencias: number;
  puntos_venta: number;
  fecha_maxima: string | null;
  tipos_documento: string[];
}

export interface ResultadoUltimoCosto {
  desde_kardex: string;
  hasta: string;
  movimientos_leidos: number;
  pares_con_costo: number;
  pares_actualizados: number;
  pares_sin_entrada: number;
  actualizado_en: string;
}

export interface FilaVentaDiaria {
  /** Código C.O. de SIESA. Es la llave de `presupuesto_diario_por_pdv`. */
  punto_venta: string;
  nombre: string;
  /** Un valor por cada fecha de `fechas`, en el mismo orden. */
  valores: (string | null)[];
  total: string | null;
  /**
   * Facturas distintas por día, mismo orden que `fechas` (§4.4). `null`
   * cuando no hay conteo sincronizado para ese día —no es lo mismo que cero
   * documentos—.
   */
  documentos: (number | null)[];
}

/** Presupuesto diario derivado de un período, indexado por código de C.O. */
export type PresupuestoDiarioPorPdv = Record<string, string | null>;

/**
 * La fila de totales del reporte diario.
 *
 * Viaja en un **campo propio** y no como una fila más de `filas`, a propósito:
 * mezclada habría que reconocerla por su nombre (`punto_venta === "TOTAL"`) y
 * esa convención se rompe el día que alguien bautice así un punto de venta.
 *
 * `presupuesto_diario` es `Σ (presupuesto_i ÷ días hábiles_i)` —la suma de las
 * líneas de referencia de las filas que están encima—, no el presupuesto
 * agregado partido por unos días ponderados. Es `null` cuando el término de
 * algún punto es incalculable: publicar la suma del resto daría una referencia
 * más baja que la real con pinta de completa.
 */
export interface TotalesVentaDiaria {
  /** Un valor por cada fecha de `fechas`. `null` = ningún punto registró venta. */
  valores: (string | null)[];
  total: string | null;
  /** Referencia diaria del período de la petición. */
  presupuesto_diario: string | null;
  /** Referencia diaria de cada período que el rango toca. */
  presupuesto_diario_por_periodo: Record<string, string | null>;
  /** Suma de `documentos` por día entre las filas incluidas. */
  documentos: (number | null)[];
}

export interface RespuestaVentaDiaria {
  /** Período de referencia de la petición: de él salen `parametros_calculo`. */
  periodo: string;
  /** Primer día del rango. Viaja en los dos modos: la respuesta es autodescriptiva. */
  desde: string;
  /** Último día del rango. Coincide siempre con `fecha_corte`. */
  hasta: string;
  /** Períodos que el rango toca, en orden. Uno solo en el modo de siempre. */
  periodos: string[];
  fechas: string[];
  /**
   * Referencia del **período de la petición**, indexada por código de C.O.
   *
   * Equivale a `presupuesto_diario_por_periodo[periodo]`. No sirve para pintar
   * las celdas de un rango que cruza meses: daría la referencia de agosto a los
   * días de julio. Para eso está el campo de abajo.
   */
  presupuesto_diario_por_pdv: PresupuestoDiarioPorPdv;
  /**
   * Referencia de cada período tocado, indexada por período y por código de C.O.
   *
   * El período de una fecha es su prefijo `YYYY-MM`, así que cruzar un día con
   * su referencia no necesita nada más. Un período que el rango toca y que no
   * está abierto en el sistema publica sus referencias en `null`.
   */
  presupuesto_diario_por_periodo: Record<string, PresupuestoDiarioPorPdv>;
  filas: FilaVentaDiaria[];
  totales: TotalesVentaDiaria;
  fecha_corte?: string;
  medida?: Medida;
  parametros_calculo?: ParametrosCalculo | null;
}

/** Tope de días del reporte diario. Inclusivo: 92 entran, 93 no. */
export const MAXIMO_DIAS_VENTA_DIARIA = 92;

/** Los dos rechazos propios del rango, con el código que los distingue. */
export const CODIGO_RANGO_INVERTIDO = "rango_invertido";
export const CODIGO_RANGO_EXCESIVO = "rango_excesivo";

export type CorteClientes = "cliente" | "vendedor" | "canal" | "condicion_pago";

export interface FilaClientes {
  clave: string;
  nombre: string;
  venta: string | null;
  kilos: string | null;
  margen_porcentaje: string | null;
  participacion: string | null;
}

export interface RespuestaClientes {
  filas: FilaClientes[];
  fecha_corte?: string;
  medida?: Medida;
  parametros_calculo?: ParametrosCalculo | null;
}

export interface FilaCanalFacturado {
  canal: string;
  venta: string;
  participacion: string | null;
}

export interface RespuestaCanalesFacturados {
  periodo: string;
  periodo_solicitado: string;
  total_venta: string;
  filas: FilaCanalFacturado[];
}

// ── Ingesta ──────────────────────────────────────────────────────────────────

export type FuenteIngesta = "siesa" | "excel";

export interface CorridaIngesta {
  id: number;
  cuando: string;
  quien: string;
  fuente: string;
  desde: string;
  hasta: string;
  estado: string;
  filas_leidas: number;
  aceptadas: number;
  rechazadas: number;
  duracion_ms: number;
  mensaje: string | null;
}

export interface RechazoIngesta {
  fila: number;
  campo: string;
  valor: string;
  motivo: string;
}

export interface EntradaIngesta {
  desde: string;
  hasta: string;
  fuente: FuenteIngesta;
}

// ── Usuarios · administración de cuentas ─────────────────────────────────────

/**
 * Ficha completa de una cuenta, tal como la devuelve `GET /usuarios`.
 *
 * Extiende la del perfil con lo que solo ve un `ADMIN`. El hash no aparece aquí
 * porque no aparece en ninguna respuesta: es la regla 6 del contrato.
 */
export interface UsuarioAdministrado extends Usuario {
  email: string | null;
  activo: boolean;
  /** Bloqueo por intentos fallidos; se levanta restableciendo la clave. */
  bloqueado: boolean;
  ultimo_acceso: string | null;
  creado_en: string | null;
}

/**
 * Formato del nombre de acceso que exige el backend.
 *
 * Minúsculas, dígitos, punto, guion y guion bajo; entre 3 y 50 caracteres y sin
 * empezar por signo. Se replica aquí para avisar mientras se escribe en lugar de
 * dejar que el alta termine en un 422 con el formulario ya lleno.
 */
export const PATRON_USUARIO = /^[a-z0-9][a-z0-9._-]{2,49}$/;

/** Largo mínimo del nombre visible. Lo mismo: mejor avisar que recibir un 422. */
export const LARGO_MINIMO_NOMBRE = 3;

/** Cuerpo de `POST /usuarios`. Los puntos de venta viajan por código C.O. */
export interface EntradaUsuario {
  usuario: string;
  nombre: string;
  email: string | null;
  rol: Rol;
  puntos_venta: string[];
}

/** Cuerpo de `PATCH /usuarios/{id}`: solo los tres campos editables. */
export interface CambioUsuario {
  nombre: string;
  email: string | null;
  rol: Rol;
}

/**
 * Respuesta del alta.
 *
 * `clave_provisional` es el único punto del sistema donde una clave en claro
 * cruza la red, y ocurre **una sola vez**: no vuelve en ninguna consulta
 * posterior. La interfaz que la recibe no la persiste en ningún sitio.
 */
export interface UsuarioCreado {
  usuario: UsuarioAdministrado;
  clave_provisional: string;
}

/** Respuesta de `POST /usuarios/{id}/restablecer-clave`. */
export interface ClaveRestablecida {
  id: number;
  usuario: string;
  clave_provisional: string;
}

/**
 * Una línea de `GET /usuarios/auditoria`: quién, sobre quién, qué y cuándo.
 *
 * El contrato nombra los campos `quien`, `sobre_quien` y `detalle`; el
 * serializador del backend los desglosa como `actor`, `usuario` y la terna
 * `campo`/`valor_anterior`/`valor_nuevo`. Se aceptan las dos formas por la misma
 * razón que en `ReferenciaSimple`: cuesta dos funciones de lectura y evita que
 * la tabla se quede en blanco el día que uno de los dos lados se alinee con el
 * otro.
 */
export interface EventoAuditoria {
  cuando: string;
  accion: string;
  /** Quien ejecutó la operación. */
  quien?: string | null;
  actor?: string | null;
  /** La cuenta administrada. */
  sobre_quien?: string | null;
  usuario?: string | null;
  /** Qué cambió, en una forma u otra. */
  detalle?: string | null;
  campo?: string | null;
  valor_anterior?: string | null;
  valor_nuevo?: string | null;
  ip_origen?: string | null;
}

// ── Salud ────────────────────────────────────────────────────────────────────

/** Unidad de negocio que sirve una instancia. `todas` es el caso de hoy. */
export type UnidadNegocio =
  | "todas"
  | "carnes"
  | "agropecuaria"
  | "carnes-frias"
  | "grupo-santacruz"
  | "agroporcicola"
  | "transantacruz";

export interface Salud {
  estado: string;
  /**
   * La unidad que sirve **esta** instancia.
   *
   * `todas` mientras carnes y agropecuaria compartan base y despliegue, que es
   * el caso de hoy; fijada a una sola el día que alguna se lleve a su propio
   * servidor. No es una preferencia visual: decide qué pantallas tienen sentido.
   *
   * Opcional por la misma razón que `unidades`: un backend anterior a este
   * contrato responde sin los dos campos y la interfaz no debe romperse por eso.
   */
  unidad?: UnidadNegocio;
  /**
   * Las unidades que de verdad se pueden mirar.
   *
   * El selector desactiva las que no están aquí en lugar de dejar entrar a una
   * pantalla sin datos detrás: elegir una marca no puede hacer aparecer una
   * unidad que la instancia no sirve. Viaja en un endpoint **público** a
   * propósito, porque el selector va antes del acceso.
   *
   * Opcional en el tipo y no en el contrato: un backend anterior a este campo
   * responde sin él, y en ese caso la interfaz se queda con el censo local de
   * `marca/marcas.ts` en vez de dejar las tres marcas apagadas.
   */
  unidades?: string[];
  /** Acceso externo al Stack corporativo, sin consultar su base desde aquí. */
  url_grupo_santacruz?: string | null;
  version: string;
  base_datos: string;
  ultima_ingesta: string | null;
}

// ── Financiero (Grupo Santacruz) ────────────────────────────────────────────

export interface ParametrosCalculoFinanciero {
  periodo: string;
  cia?: number | null;
}

export interface FilaBalanceComprobacion {
  mayor_iii: string;
  descripcion?: string | null;
  clase: string;
  saldo_inicial: string;
  debitos: string;
  creditos: string;
  final: string;
}

export interface RespuestaBalanceComprobacion {
  filas: FilaBalanceComprobacion[];
  parametros_calculo: ParametrosCalculoFinanciero;
}

export interface RespuestaBalanceGeneral {
  activo: string;
  pasivo: string;
  patrimonio: string;
  utilidad_del_ejercicio: string;
  descuadre: string;
  parametros_calculo: ParametrosCalculoFinanciero;
}

export interface RespuestaEstadoResultados {
  ingresos: string;
  costos: string;
  gastos: string;
  utilidad_neta: string;
  parametros_calculo: ParametrosCalculoFinanciero;
}

export interface ParametrosCalculoEnVivo {
  periodo: string;
  cia: number;
}

export interface RespuestaEstadoResultadosEnVivo {
  ingresos: string;
  costos: string;
  gastos: string;
  utilidad_neta: string;
  parametros_calculo: ParametrosCalculoEnVivo;
}

export interface FilaSituacionFinancieraEnVivo {
  clase: string;
  grupo: string;
  subgrupo: string;
  monto: string;
}

export interface RespuestaSituacionFinancieraEnVivo {
  filas: FilaSituacionFinancieraEnVivo[];
  parametros_calculo: ParametrosCalculoEnVivo;
}

export interface FilaDetalleCuentaEnVivo {
  clase: string;
  grupo: string;
  subgrupo: string;
  auxiliar: string;
  cuenta: string;
  tercero: string;
  centro_costo: string;
  monto: string;
}

export interface RespuestaDetalleCuentasEnVivo {
  filas: FilaDetalleCuentaEnVivo[];
  parametros_calculo: ParametrosCalculoEnVivo;
}

export interface FilaCartera {
  id_tercero: string;
  razon_social?: string | null;
  saldo: string;
}

export interface RespuestaCartera {
  filas: FilaCartera[];
  parametros_calculo: ParametrosCalculoFinanciero;
}

export interface RespuestaCxpProveedores {
  fecha_corte: string;
  columnas: string[];
  filas: Array<Record<string, string | null>>;
  total: number;
}

export interface RespuestaCxcClientes {
  fecha_corte: string;
  columnas: string[];
  filas: Array<Record<string, string | null>>;
  total: number;
}

export interface RespuestaIndicadoresFinancieros {
  liquidez_corriente?: string | null;
  endeudamiento?: string | null;
  margen_neto?: string | null;
  parametros_calculo: ParametrosCalculoFinanciero;
}

export interface FilaRentabilidadMes {
  etiqueta: string;
  venta: string;
  costo: string | null;
  margen_bruto: string | null;
  rentabilidad: string | null;
  kilos: string;
  participacion: string | null;
}

export interface FilaCentroRentabilidadMes extends FilaRentabilidadMes {
  productos: FilaRentabilidadMes[];
}

export interface FilaTipoItemRentabilidadMes extends FilaRentabilidadMes {
  centros_operacion: FilaCentroRentabilidadMes[];
}

export interface FilaComercialRentabilidadMes extends FilaRentabilidadMes {
  productos: FilaRentabilidadMes[];
}

export interface PuntoRentabilidadMes {
  fecha: string;
  venta: string;
  rentabilidad: string | null;
}

export interface FilaEspecieRentabilidadMes extends FilaRentabilidadMes {
  comerciales: FilaComercialRentabilidadMes[];
}

export interface RespuestaRentabilidadMes {
  empresa: "agropecuaria";
  periodo: string;
  cia: number;
  fecha_inicio: string;
  fecha_fin: string;
  venta: string;
  costo: string | null;
  margen_bruto: string | null;
  rentabilidad: string | null;
  kilos: string;
  lineas_facturadas: number;
  diario: PuntoRentabilidadMes[];
  tipos_item: FilaTipoItemRentabilidadMes[];
  especies: FilaEspecieRentabilidadMes[];
  clientes: FilaRentabilidadMes[];
  productos: FilaRentabilidadMes[];
}

export interface PuntoRentabilidadCarnesDia {
  fecha: string;
  venta: string;
  kilos: string;
  margen_bruto: string | null;
  rentabilidad: string | null;
  costo_unitario_promedio: string | null;
}

export interface FilaMetricasCarnes {
  etiqueta: string;
  kilos: string;
  venta: string;
  costo: string | null;
  margen_bruto: string | null;
  rentabilidad: string | null;
  costo_unitario_promedio: string | null;
  ventas_por_dia: string[];
}

export interface FilaProductoCarnes extends FilaMetricasCarnes {
  referencia: string | null;
}

export interface FilaCategoriaCarnes extends FilaMetricasCarnes {
  productos: FilaProductoCarnes[];
}

export interface FilaCompaniaCarnes extends FilaMetricasCarnes {
  compania: number;
  categorias: FilaCategoriaCarnes[];
}

export interface RespuestaRentabilidadCarnes {
  empresa: "carnes";
  periodo: string;
  companias: number[];
  fechas: string[];
  venta: string;
  kilos: string;
  costo: string | null;
  margen_bruto: string | null;
  rentabilidad: string | null;
  costo_unitario_promedio: string | null;
  lineas_facturadas: number;
  diario: PuntoRentabilidadCarnesDia[];
  detalle_companias: FilaCompaniaCarnes[];
}

export interface FilaMatrizRentabilidadDia {
  etiqueta: string;
  venta: string;
  valores: string[];
}

export interface FilaComercialRentabilidadDia extends FilaMatrizRentabilidadDia {
  productos: FilaMatrizRentabilidadDia[];
}

export interface FilaGrupoRentabilidadDia extends FilaMatrizRentabilidadDia {
  detalle: FilaComercialRentabilidadDia[];
}

export interface FilaRentabilidadVendedorDia extends FilaMatrizRentabilidadDia {
  rentabilidad: string | null;
}

export interface FilaVendedorRentabilidadDia extends FilaRentabilidadVendedorDia {
  productos: FilaRentabilidadVendedorDia[];
}

export interface FilaVendedorClaseRentabilidadDia extends FilaRentabilidadVendedorDia {
  vendedores: FilaVendedorRentabilidadDia[];
}

export interface RespuestaRentabilidadDia {
  empresa: "agropecuaria";
  periodo: string;
  cia: number;
  fecha_inicio: string;
  fecha_fin: string;
  venta: string;
  rentabilidad: string | null;
  lineas_facturadas: number;
  canal_cerdo: string;
  canal_res: string;
  costo_kg_cerdo: string | null;
  costo_kg_res: string | null;
  diario: PuntoRentabilidadMes[];
  especies_bienes: FilaGrupoRentabilidadDia[];
  vendedores_clases: FilaVendedorClaseRentabilidadDia[];
}

export interface FilaDetalleCuenta {
  mayor_iii: string;
  mayor_iv?: string | null;
  descripcion?: string | null;
  clase: string;
  centro_costo?: string | null;
  id_tercero?: string | null;
  razon_social?: string | null;
  saldo_inicial: string;
  debitos: string;
  creditos: string;
  final: string;
}

export interface RespuestaDetalleCuentas {
  filas: FilaDetalleCuenta[];
  parametros_calculo: ParametrosCalculoFinanciero;
}
