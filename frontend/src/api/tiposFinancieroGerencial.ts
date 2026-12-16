/**
 * Contrato de `GET /financiero/inteligencia-gerencial` (instancia Grupo Santacruz).
 * Importes como texto decimal; porcentajes como fracción (`"0.1234"` = 12,34 %).
 */

import type { EstadoGeneral, SeveridadGerencial } from "./tiposGerencial";

export type SemaforoFinanciero = "VERDE" | "AMARILLO" | "ROJO" | "SIN_DATOS";

export interface PuntoResultadoMensual {
  periodo: string;
  ingresos: string;
  costos: string;
  gastos: string;
  utilidad: string;
  margen_neto: string | null;
  /** Mes en curso: cifra parcial al corte. */
  parcial: boolean;
}

export interface ComparacionResultado {
  periodo: string | null;
  ingresos: string;
  utilidad: string;
  margen_neto: string | null;
  variacion_ingresos: string | null;
  variacion_gastos: string | null;
  variacion_utilidad: string | null;
  variacion_margen_puntos: string | null;
}

export interface ResultadoGrupo {
  ingresos: string;
  costos: string;
  gastos: string;
  utilidad: string;
  margen_neto: string | null;
  mes_anterior: ComparacionResultado | null;
  promedio_tres_meses: ComparacionResultado | null;
  serie: PuntoResultadoMensual[];
}

export interface ResultadoCompania {
  cia: number;
  nombre: string;
  semaforo: SemaforoFinanciero;
  ingresos: string;
  costos: string;
  gastos: string;
  utilidad: string;
  margen_neto: string | null;
  participacion_ingresos: string | null;
  participacion_utilidad: string | null;
  mes_anterior: ComparacionResultado | null;
  gastos_desbordados: boolean;
  serie: PuntoResultadoMensual[];
  error: string | null;
}

export interface PuntoProyeccionAnual {
  periodo: string;
  ingresos: string | null;
  utilidad: string | null;
  ingresos_estimado: string | null;
  utilidad_estimado: string | null;
}

export interface ProyeccionAnual {
  anio: number;
  meses_reales: number;
  acumulado_ingresos: string;
  acumulado_utilidad: string;
  promedio_mensual_ingresos: string | null;
  promedio_mensual_utilidad: string | null;
  cierre_ingresos: string | null;
  cierre_utilidad: string | null;
  margen_cierre: string | null;
  metodo: string;
  meses: PuntoProyeccionAnual[];
}

export interface TerceroSaldo {
  nombre: string;
  nit: string | null;
  compania: string | null;
  total: string;
  vencido: string;
}

export interface SaludCartera {
  fecha_corte: string;
  total: string;
  corriente: string;
  vencido: string;
  vencido_mas_90: string | null;
  porcentaje_vencido: string | null;
  porcentaje_mas_90: string | null;
  terceros: number;
  top_vencidos: TerceroSaldo[];
}

export interface SaludCuentasPorPagar {
  fecha_corte: string;
  total: string;
  vencido: string;
  porcentaje_vencido: string | null;
  proveedores: number;
  concentracion_top5: string | null;
  top_saldos: TerceroSaldo[];
}

export interface SaludFinanciera {
  liquidez_corriente: string | null;
  endeudamiento: string | null;
  periodo_indicadores: string | null;
  cartera: SaludCartera | null;
  cartera_error: string | null;
  cuentas_por_pagar: SaludCuentasPorPagar | null;
  cuentas_por_pagar_error: string | null;
}

export interface AlertaFinanciera {
  tipo: string;
  severidad: SeveridadGerencial;
  clave: string;
  nombre: string;
  titulo: string;
  detalle: string;
  impacto: string | null;
}

export interface DecisionFinanciera {
  prioridad: SeveridadGerencial;
  titulo: string;
  detalle: string;
  ambito: "resultados" | "companias" | "cartera" | "proveedores" | "balance";
  ruta: string | null;
}

export interface RespuestaInteligenciaFinanciera {
  periodo: string;
  fecha_corte: string;
  mes_en_curso: boolean;
  diagnostico: { estado: EstadoGeneral; titular: string; motivos: string[] };
  grupo: ResultadoGrupo;
  companias: ResultadoCompania[];
  proyeccion: ProyeccionAnual;
  salud: SaludFinanciera;
  alertas: AlertaFinanciera[];
  decisiones: DecisionFinanciera[];
  notas: string[];
}
