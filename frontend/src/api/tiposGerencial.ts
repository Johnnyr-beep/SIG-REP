/**
 * Contrato de `GET /agro/inteligencia-gerencial` y `GET /reportes/inteligencia-gerencial`.
 *
 * Es **el mismo** para las dos unidades: el motor del backend es uno y la
 * pantalla también. `unidad` dice de cuál viene la respuesta para elegir los
 * rótulos (centro vs. punto de venta, servicio vs. producto).
 */

import type { Semaforo } from "./tipos";

export type UnidadGerencial = "agropecuaria" | "carnes";

/** El consolidado del corte, siempre en pesos. */
export interface IndicadoresGerencial {
  venta: string;
  kilos: string;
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
  margen_valor: string | null;
  margen_porcentaje: string | null;
}

export type EstadoGeneral = "bien" | "atencion" | "critico" | "sin_datos";
export type SeveridadGerencial = "alta" | "media" | "baja";
export type TipoAlertaGerencial =
  | "precio_bajo_costo"
  | "precio_cerca_costo"
  | "margen_negativo"
  | "cliente_en_riesgo"
  | "baja_frecuencia";

export interface ComparacionPeriodoGerencial {
  periodo: string;
  desde: string;
  hasta: string;
  venta: string;
  kilos: string;
  margen_valor: string | null;
  margen_porcentaje: string | null;
  variacion_venta: string | null;
  variacion_kilos: string | null;
  variacion_margen_puntos: string | null;
  /**
   * `mismo_dia`: el corte contra el mismo dia del periodo comparable.
   * `mes_completo`: solo se conoce el total del mes comparable (venta historica
   * cargada a mano); `venta` es el mes entero y la variacion compara el cierre
   * proyectado contra el, como el Crecimiento del tablero.
   */
  base: "mismo_dia" | "mes_completo";
}

export interface DiagnosticoGerencial {
  estado: EstadoGeneral;
  titular: string;
  motivos: string[];
  indicadores: IndicadoresGerencial;
  mes_anterior: ComparacionPeriodoGerencial | null;
  anio_anterior: ComparacionPeriodoGerencial | null;
}

export interface FilaIncumplimientoGerencial {
  eje: string;
  clave: string;
  nombre: string;
  venta: string;
  presupuesto: string;
  cumplimiento: string;
  ideal: string | null;
  brecha: string | null;
  faltante_a_la_fecha: string;
  proyeccion: string | null;
  cumplimiento_proyectado: string | null;
  venta_diaria_requerida: string | null;
  semaforo: Semaforo;
}

export interface IncumplimientosGerencial {
  ejes: string[];
  ejes_sin_presupuesto: string[];
  filas: FilaIncumplimientoGerencial[];
  total_rojos: number;
  total_amarillos: number;
}

export interface AlertaGerencial {
  tipo: TipoAlertaGerencial;
  severidad: SeveridadGerencial;
  clave: string;
  nombre: string;
  titulo: string;
  detalle: string;
  valor: string | null;
  referencia: string | null;
  variacion: string | null;
  impacto: string | null;
  fecha: string | null;
  /** En las alertas de precio: unidad de `valor` y `referencia` (`kg` o `und`). */
  unidad?: string | null;
}

export interface AlertasGerencial {
  precio_costo: AlertaGerencial[];
  margen_negativo: AlertaGerencial[];
  clientes_en_riesgo: AlertaGerencial[];
  baja_frecuencia: AlertaGerencial[];
  totales: Record<string, number>;
  base: Record<string, string>;
}

export interface FilaRentabilidadGerencial {
  clave: string;
  nombre: string;
  venta: string;
  kilos: string;
  /** `KG` salvo en los items que Agropecuaria vende por unidad: ahi `cantidad` son las unidades. */
  unidad_medida?: string;
  cantidad?: string | null;
  margen_valor: string | null;
  margen_porcentaje: string | null;
  participacion: string | null;
}

export interface RankingRentabilidadGerencial {
  eje: string;
  mejores: FilaRentabilidadGerencial[];
  peores: FilaRentabilidadGerencial[];
  venta_minima: string;
  sin_margen: number;
}

export interface PuntoPronosticoDiario {
  fecha: string;
  real: string | null;
  estimado: string | null;
  acumulado: string;
  meta_acumulada: string | null;
}

export interface PronosticoDiarioGerencial {
  dias: PuntoPronosticoDiario[];
  venta_a_la_fecha: string;
  cierre_estimado: string;
  cierre_lineal: string | null;
  presupuesto: string | null;
  cumplimiento_estimado: string | null;
  venta_diaria_requerida: string | null;
  factor_nivel: string | null;
  base: string[];
  metodo: string;
}

export interface PuntoPronosticoMensual {
  periodo: string;
  real: string | null;
  estimado: string | null;
  presupuesto: string | null;
  anio_anterior: string | null;
  metodo: string | null;
}

export interface PronosticoMensualGerencial {
  meses: PuntoPronosticoMensual[];
  variacion_interanual: string | null;
  promedio_tres_meses: string | null;
}

export interface DecisionGerencial {
  prioridad: SeveridadGerencial;
  titulo: string;
  detalle: string;
  ambito: string;
  ruta: string | null;
}

export interface RespuestaInteligenciaGerencial {
  /** `agropecuaria` o `carnes`: con esto la pantalla elige sus rótulos. */
  unidad: UnidadGerencial;
  periodo: string;
  fecha_corte: string;
  diagnostico: DiagnosticoGerencial;
  incumplimientos: IncumplimientosGerencial;
  alertas: AlertasGerencial;
  rentabilidad: RankingRentabilidadGerencial[];
  pronostico: {
    diario: PronosticoDiarioGerencial;
    mensual: PronosticoMensualGerencial;
  };
  decisiones: DecisionGerencial[];
  filtros: Record<string, string | null>;
}
