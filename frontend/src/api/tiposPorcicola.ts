/**
 * Tipos del contrato de `/api/v1/porcicola` — Agroporcícola (Agriness S4 Farm).
 *
 * El tablero viaja como **un solo JSON** (`payload`) que el mart construye al
 * final de cada carga; la pantalla filtra por período y unidad en el cliente,
 * tal como lo hacía el dashboard HTML que validó la gerencia. A diferencia
 * del resto de la API, aquí los indicadores son `number | null`: son medidas
 * zootécnicas (kilos, días, porcentajes 0–100) con dos decimales, no importes
 * contables, y la precisión de `number` les sobra.
 *
 * Fuente: `backend/app/schemas/porcicola.py` y
 * `backend/app/application/services/porcicola_mart_service.py`.
 */

export type UnidadPorcicola = "ucc" | "magua" | "gloria";
export type FasePorcicola = "precebo" | "ceba";

export interface UnidadInfo {
  id: UnidadPorcicola;
  nombre: string;
  corto: string;
  sitios: number[];
  uuid: string;
}

export interface MetaTablero {
  meta: number;
  tol: number;
  /** 1 si mayor es mejor, 0 si menor es mejor. */
  mayor: 0 | 1;
}

/** Indicadores de Cría de un mes o del acumulado. Claves abiertas: el mart publica ~50. */
export type BloqueCria = Record<string, number | null>;

export interface BandaCria {
  banda: string;
  inicio: string | null;
  servidas: number;
  partos: number;
  tasa_paricion: number | null;
  nacidos_totales: number | null;
  nacidos_vivos: number | null;
  pct_nacidos_muertos: number | null;
  pct_momias: number | null;
  destetes: number;
  destetados: number;
  destetados_hembra: number | null;
  peso_destete: number | null;
  edad_destete: number | null;
  muertes_lechones: number;
  pct_mort_predestete: number | null;
  repeticiones: number;
  destino: string;
  estado: "Gestando" | "Pariendo" | "Destetando" | "Cerrada";
}

export interface ParidadCria {
  ciclo: string;
  partos: number;
  nacidos_vivos: number | null;
  nacidos_totales: number | null;
  destetados_hembra: number | null;
  pct_nacidos_muertos: number | null;
}

export interface InventarioCria {
  fecha?: string;
  total_activas?: number;
  por_estado?: Record<string, number>;
  por_tipo?: Record<string, number>;
  por_ciclo?: Record<string, number>;
  situaciones?: Record<string, number>;
}

export interface Cria {
  mensual: Record<string, BloqueCria>;
  anual: BloqueCria;
  bandas: BandaCria[];
  dnp_causa: Record<string, Record<string, number>>;
  paridad: ParidadCria[];
  pareto_muerte_lechones: Record<string, number>;
  pareto_descartes: Record<string, number>;
  pareto_muertes_hembras: Record<string, number>;
  inventario: InventarioCria;
  /** Serie mensual por código KPI de Agriness (solo meses cerrados). */
  kpi_agriness: Record<string, Record<string, number>>;
  nodrizas_eventos: number;
  machos_usados: number;
}

export interface LoteFicha {
  lote: string;
  uuid: string;
  farm_uuid: string;
  unidad: UnidadPorcicola | null;
  stage: string;
  fase: FasePorcicola;
  transito: boolean;
  evaluable: boolean;
  instalacion: string | null;
  origen: string | null;
  tipo_entrada: string;
  fecha_entrada: string | null;
  fecha_salida: string | null;
  mes_cierre: string | null;
  estado: "Abierto" | "Cerrado";
  entradas: number;
  salidas: number;
  muertes: number;
  saldo: number;
  edad_entrada: number | null;
  edad_salida: number | null;
  peso_entrada: number | null;
  peso_salida: number | null;
  dias: number | null;
  ganancia: number | null;
  gdp: number | null;
  alimento_kg: number | null;
  alimento_animal: number | null;
  alimento_dia_animal: number | null;
  ca: number | null;
  pct_mortalidad: number | null;
  ventas_planta: number;
  causas_muerte: Record<string, number>;
}

/** Agregado de una fase (mes o acumulado). Claves abiertas: ver el mart. */
export type BloqueLotes = Record<string, number | null>;

export interface FaseUnidad {
  mensual: Record<string, BloqueLotes>;
  anual: BloqueLotes;
  lotes: LoteFicha[];
  inventario_estimado: number;
  causas_muerte: Record<string, number>;
}

export interface Lotes {
  precebo: Record<string, FaseUnidad>;
  ceba: Record<string, FaseUnidad>;
  kpi_agriness: {
    nursery: Record<string, Record<string, Record<string, number | null>>>;
    finishing: Record<string, Record<string, Record<string, number | null>>>;
  };
  consumo_por_fase: Record<string, Record<string, number>>;
  insumos_no_alimento: Record<string, number>;
}

export interface Alerta {
  nivel: "bad" | "warn" | "ok";
  titulo: string;
  detalle: string;
}

export interface CorridaEtlResumen {
  endpoint: string;
  modo: string;
  rango: string;
  filas: number;
  ok: boolean;
  error: string;
  fin: string;
  filas_2026: number;
}

export interface Calidad {
  retraso_registro: Record<string, number | null>;
  retraso_por_tabla: Record<string, number | null>;
  anomalias: Alerta[];
  etl: CorridaEtlResumen[];
}

export interface DatosTablero {
  generado: string;
  datos_hasta: string | null;
  unidades: Record<UnidadPorcicola, UnidadInfo>;
  metas: Record<string, MetaTablero>;
  cria: Cria;
  lotes: Lotes;
  /** Enlaces del Sankey: [origen, destino, cantidad]. */
  flujo: [string, string, number][];
  calidad: Calidad;
  alertas: Alerta[];
}

export interface TableroPorcicola {
  disponible: boolean;
  generado_en: string | null;
  datos_hasta: string | null;
  mensaje: string | null;
  payload: DatosTablero | null;
}

export interface MetaPorcicola {
  clave: string;
  meta: string;
  tolerancia: string;
  mayor_es_mejor: boolean;
  actualizado_en: string;
  actualizado_por: string | null;
}

export interface MetaPorcicolaEntrada {
  meta: string;
  tolerancia: string;
  mayor_es_mejor: boolean;
}

export interface CorridaEtlPorcicola {
  id: number;
  endpoint: string;
  mode: string;
  start_date: string | null;
  end_date: string | null;
  rows: number;
  ok: boolean;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  usuario: string | null;
}

export interface EstadoIngestaPorcicola {
  en_curso: boolean;
  modo: string | null;
  iniciada_en: string | null;
  terminada_en: string | null;
  filas: Record<string, number>;
  fallidos: string[];
  error: string | null;
  agriness_configurado: boolean;
  corridas: CorridaEtlPorcicola[];
}

export interface IngestaPorcicolaEntrada {
  modo: "diaria" | "historico";
  desde?: string;
  hasta?: string;
}
