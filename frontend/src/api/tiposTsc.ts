/**
 * Tipos de la unidad Transantacruz — espejo de `app/schemas/transantacruz.py`.
 *
 * Importes como `string`, porcentajes como fracción decimal y lo indefinido
 * como `null`, igual que el resto del contrato.
 */

export interface ParametrosAnioTsc {
  anio: number;
  meta_anual: string | null;
  descuento_conservador: string;
  nota: string | null;
  actualizado_en: string | null;
  definido: boolean;
}

export interface EntradaParametrosTsc {
  meta_anual: string;
  descuento_conservador?: string;
  nota?: string | null;
}

export interface ResumenMetaTsc {
  anio: number;
  fecha_corte: string | null;
  dias_transcurridos: number;
  dias_del_anio: number;
  meta_anual: string | null;
  meta_mensual: string | null;
  facturacion_bruta: string;
  reversiones: string;
  facturacion_neta: string;
  cumplimiento_anual: string | null;
  pendiente_por_facturar: string | null;
  meta_proporcional: string | null;
  brecha_vs_proporcional: string | null;
  indice_avance: string | null;
  facturas: number;
  remesas: number;
  ticket_promedio: string | null;
}

export interface EstadisticaMensualTsc {
  meses_cerrados: number;
  promedio_mensual: string | null;
  desviacion_estandar: string | null;
  coeficiente_variacion: string | null;
  pendiente_tendencia: string | null;
  r2_tendencia: string | null;
  participacion_cliente_principal: string | null;
  participacion_tres_principales: string | null;
  hhi: string | null;
  participacion_sin_placa: string | null;
  participacion_administrativo: string | null;
}

export interface MesTsc {
  mes: number;
  etiqueta: string;
  parcial: boolean;
  facturacion_neta: string;
  facturacion_bruta: string;
  reversiones: string;
  meta_mensual: string | null;
  cumplimiento: string | null;
  variacion_vs_anterior: string | null;
  acumulado: string;
  meta_acumulada: string | null;
  cumplimiento_acumulado: string | null;
  tendencia_lineal: string | null;
  facturas: number;
  remesas: number;
  dias_con_facturacion: number;
  ticket_promedio: string | null;
}

export interface EscenarioTsc {
  clave: string;
  nombre: string;
  supuesto: string;
  real: string;
  proyeccion_mensual: string | null;
  meses_proyectados: number;
  cierre_proyectado: string | null;
  cumplimiento: string | null;
  brecha: string | null;
}

export interface ProyeccionTsc {
  meses_reales: number;
  meses_por_proyectar: number;
  promedio_requerido: string | null;
  escenarios: EscenarioTsc[];
}

export interface RespuestaDashboardTsc {
  parametros: ParametrosAnioTsc;
  resumen: ResumenMetaTsc;
  estadistica: EstadisticaMensualTsc;
  meses: MesTsc[];
  proyeccion: ProyeccionTsc;
  ultima_carga: string | null;
}

export interface ClienteTsc {
  nit: string;
  nombre: string;
  facturacion_neta: string;
  facturacion_bruta: string;
  participacion: string | null;
  participacion_acumulada: string | null;
  facturas: number;
  remesas: number;
  por_mes: string[];
}

export interface RespuestaClientesTsc {
  anio: number;
  total_neto: string;
  hhi: string | null;
  total_por_mes: string[];
  clientes: ClienteTsc[];
}

export interface VehiculoTsc {
  id: number;
  placa: string;
  descripcion: string | null;
  activo: boolean;
}

export interface EntradaVehiculoTsc {
  placa: string;
  descripcion?: string | null;
  activo?: boolean;
}

export interface FacturacionVehiculoTsc {
  vehiculo_id: number | null;
  placa: string;
  remesas: number;
  facturacion_neta: string;
  participacion: string | null;
  promedio_por_remesa: string | null;
}

export interface RespuestaVehiculosTsc {
  anio: number;
  total_neto: string;
  remesas_sin_placa: number;
  neto_sin_placa: string;
  filas: FacturacionVehiculoTsc[];
}

export interface RemesaSinPlacaTsc {
  remesa: string;
  fecha: string;
  factura: string;
  cliente: string;
  neto: string;
}

export interface ResultadoImportacionPlacasTsc {
  vehiculos_creados: number;
  remesas_asignadas: number;
  remesas_sin_vehiculo: number;
  filas_leidas: number;
}

export interface HallazgoTsc {
  clave: string;
  titulo: string;
  severidad: "info" | "aviso" | "critico";
  cantidad: number;
  detalle: string;
  accion: string;
  ejemplos: string[];
}

export interface RespuestaControlTsc {
  anio: number;
  hallazgos: HallazgoTsc[];
}

export interface FacturaTsc {
  factura: string;
  fecha: string;
  cliente: string;
  nit: string;
  remesas: number;
  credito: string;
  debito: string;
  neto: string;
  revertida: boolean;
}

export interface RemesaTsc {
  remesa: string;
  fecha: string;
  placa: string | null;
  es_reversion: boolean;
  debito: string;
  credito: string;
  neto: string;
}

export interface RespuestaFacturasTsc {
  total: number;
  total_neto: string;
  filas: FacturaTsc[];
}

export interface RespuestaRemesasFacturaTsc {
  factura: string;
  filas: RemesaTsc[];
}

export interface CorridaTsc {
  id: number;
  cuando: string;
  quien: string | null;
  archivo: string | null;
  desde: string | null;
  hasta: string | null;
  estado: string;
  filas_leidas: number;
  aceptadas: number;
  rechazadas: number;
  facturas: number;
  duracion_ms: number | null;
  mensaje: string | null;
}

export interface RechazoTsc {
  fila: number | null;
  campo: string | null;
  valor: string | null;
  motivo: string;
}
