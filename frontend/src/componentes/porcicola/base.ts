/**
 * Utilidades del tablero porcino: formato, semáforo y lectura de los filtros.
 *
 * Portadas del script del dashboard HTML de referencia para que las cifras se
 * lean igual: coma decimal, `—` para lo indefinido y semáforo por meta con
 * franja de tolerancia.
 */

import type {
  BloqueCria,
  BloqueLotes,
  DatosTablero,
  FasePorcicola,
  FaseUnidad,
  LoteFicha,
  MetaTablero,
} from "@/api/tiposPorcicola";

export const COLORES = {
  marca: "#7a1f2b",
  marca2: "#c96a74",
  gris: "#9aa5b5",
  azul: "#3b82c4",
  verde: "#2e9e5b",
  ambar: "#e0a300",
  rojo: "#d63b3b",
  morado: "#8e6bbf",
} as const;

export const COLOR_UNIDAD: Record<string, string> = {
  ucc: COLORES.marca,
  magua: COLORES.azul,
  gloria: COLORES.verde,
};

export type Semaforo = "ok" | "warn" | "bad" | "na";

const MESES_CORTOS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];

/** `2026-03` → `Mar-26`. */
export function mesCorto(mes: string): string {
  const [anio = "", mm = ""] = mes.split("-");
  return `${MESES_CORTOS[Number(mm) - 1] ?? mm}-${anio.slice(2)}`;
}

export function fmt(valor: number | null | undefined, decimales = 1): string {
  if (valor === null || valor === undefined || Number.isNaN(valor)) return "—";
  return Number(valor).toLocaleString("es-CO", {
    minimumFractionDigits: decimales,
    maximumFractionDigits: decimales,
  });
}

/** Semáforo frente a la meta: dentro, en la franja de tolerancia o fuera. */
export function semaforo(valor: number | null | undefined, meta: MetaTablero | undefined): Semaforo {
  if (valor === null || valor === undefined || !meta) return "na";
  const d = meta.mayor ? meta.meta - valor : valor - meta.meta;
  if (d <= 0) return "ok";
  return d <= meta.tol ? "warn" : "bad";
}

/** El peor de varios semáforos, para resumir una fila. */
export function peorSemaforo(...estados: Semaforo[]): Semaforo {
  if (estados.includes("bad")) return "bad";
  if (estados.includes("warn")) return "warn";
  if (estados.includes("ok")) return "ok";
  return "na";
}

export type Comparacion = "meta" | "prev";

export interface FiltrosTablero {
  /** `anual` o `AAAA-MM`. */
  periodo: string;
  comparar: Comparacion;
  /** Granja: `total`, `ucc`, `magua` o `gloria`. */
  unidad: string;
  /** UUID del lote elegido; vacío si no hay filtro. */
  lote: string;
}

/** Granjas en el orden del flujo productivo. */
export const GRANJAS: readonly string[] = ["ucc", "magua", "gloria"];

/** Fases que tienen lotes en cada granja: UCC solo precebo, La Gloria solo ceba. */
export const FASES_POR_GRANJA: Record<string, readonly FasePorcicola[]> = {
  total: ["precebo", "ceba"],
  ucc: ["precebo"],
  magua: ["precebo", "ceba"],
  gloria: ["ceba"],
};

/** ¿La granja elegida incluye esta fase y unidad? `total` incluye todo. */
export function granjaIncluye(granja: string, unidad: string, fase?: FasePorcicola): boolean {
  if (granja === "total") return true;
  if (unidad !== granja) return false;
  return fase ? (FASES_POR_GRANJA[granja] ?? []).includes(fase) : true;
}

/** Granja de un texto de alerta («Ceba La Magua · …», «UCC · …»); `null` si no se reconoce. */
export function granjaDeAlerta(titulo: string, datos: DatosTablero): string | null {
  const cabeza = titulo.split("·")[0] ?? "";
  for (const g of GRANJAS) {
    const u = datos.unidades[g as keyof DatosTablero["unidades"]];
    if (u && (cabeza.includes(u.corto) || cabeza.includes(u.nombre))) return g;
  }
  return null;
}

export interface LoteCatalogo {
  ficha: LoteFicha;
  fase: FasePorcicola;
}

/**
 * Todos los lotes del tablero, una vez cada uno. El mart repite cada lote en
 * el bloque `total` y en el de su unidad, y un wean-to-finish aparece en Ceba
 * con `stage` nursery: se queda la primera aparición por UUID.
 */
export function catalogoLotes(datos: DatosTablero): LoteCatalogo[] {
  const vistos = new Set<string>();
  const salida: LoteCatalogo[] = [];
  for (const fase of ["precebo", "ceba"] as const) {
    for (const [unidad, bloque] of Object.entries(datos.lotes[fase])) {
      if (unidad === "total") continue;
      for (const ficha of bloque.lotes) {
        if (vistos.has(ficha.uuid)) continue;
        vistos.add(ficha.uuid);
        salida.push({ ficha, fase });
      }
    }
  }
  return salida.sort(
    (a, b) =>
      (b.ficha.fecha_entrada ?? "").localeCompare(a.ficha.fecha_entrada ?? "") ||
      a.ficha.lote.localeCompare(b.ficha.lote),
  );
}

export function loteElegido(datos: DatosTablero, filtros: FiltrosTablero): LoteCatalogo | null {
  if (!filtros.lote) return null;
  return catalogoLotes(datos).find((l) => l.ficha.uuid === filtros.lote) ?? null;
}

/** Meses con datos de cría, ordenados; es el eje de todas las series. */
export function mesesDe(datos: DatosTablero): string[] {
  return Object.keys(datos.cria.mensual).sort();
}

export function etiquetaPeriodo(periodo: string, datos: DatosTablero): string {
  if (periodo === "anual") {
    const meses = mesesDe(datos);
    const anio = (meses[0] ?? datos.generado).slice(0, 4);
    return `Año ${anio} (acumulado)`;
  }
  return mesCorto(periodo);
}

export function mesAnterior(periodo: string, datos: DatosTablero): string | null {
  const meses = mesesDe(datos);
  const i = meses.indexOf(periodo);
  return i > 0 ? (meses[i - 1] ?? null) : null;
}

export function bloqueCria(periodo: string, datos: DatosTablero): BloqueCria {
  return periodo === "anual" ? datos.cria.anual : (datos.cria.mensual[periodo] ?? {});
}

export function bloqueCriaAnterior(periodo: string, datos: DatosTablero): BloqueCria | null {
  const previo = mesAnterior(periodo, datos);
  return previo ? (datos.cria.mensual[previo] ?? null) : null;
}

const FASE_VACIA: FaseUnidad = {
  mensual: {},
  anual: {},
  lotes: [],
  inventario_estimado: 0,
  causas_muerte: {},
};

/** El bloque de una fase y unidad (`total`, `ucc`, `magua`, `gloria`), vacío si no existe. */
export function faseUnidad(datos: DatosTablero, fase: FasePorcicola, unidad: string): FaseUnidad {
  return datos.lotes[fase][unidad] ?? FASE_VACIA;
}

/** Agregado del período elegido para una fase y unidad. */
export function bloqueLotes(datos: DatosTablero, fase: FasePorcicola, unidad: string, periodo: string): BloqueLotes {
  const f = faseUnidad(datos, fase, unidad);
  return periodo === "anual" ? f.anual : (f.mensual[periodo] ?? {});
}

/** Las cinco tarjetas de Cría que resume la vista Ejecutiva. */
export const CLAVES_EJECUTIVA = ["madres", "dha", "nacidos_vivos", "tasa_paricion", "pct_mort_predestete"];

/** Definición de una tarjeta: [título, clave del dato, unidad, clave de meta, decimales, fuente]. */
export type DefTarjeta = readonly [string, string, string, string | null, number, string];

export const CRIA_PLANTEL: DefTarjeta[] = [
  ["# Madres activas", "madres", "", "madres", 0, "A:ACTIVE_SOWS_INVENTORY"],
  ["D/H/A", "dha", "", "dha", 1, "A:PIGS_WEANED_MATED_FEMALE_YEAR"],
  ["Partos/hembra/año", "partos_hembra_anio", "", "partos_hembra_anio", 2, "A:LITTERS_FEMALE_YEAR"],
  ["Partos", "partos", "", null, 0, "farrowing-list"],
  ["Nacidos totales", "nacidos_totales", "", "nacidos_totales", 1, "Σ liveborn+stillborn+mummified / partos"],
  ["Nacidos vivos", "nacidos_vivos", "", "nacidos_vivos", 1, "Σ liveborn / partos"],
  ["% Nac. muertos", "pct_nacidos_muertos", "%", "pct_nacidos_muertos", 1, "stillborn / NT"],
  ["% Momias", "pct_momias", "%", "pct_momias", 1, "mummified / NT"],
  ["% Pérdidas nacimiento", "pct_perdidas_nac", "%", "pct_perdidas_nac", 1, "(stillborn+mummified)/NT"],
];

export const CRIA_MATERNIDAD: DefTarjeta[] = [
  ["Destetes totales", "destetes", "", null, 0, "weaning_type=Total, no nodriza"],
  ["Destetados", "destetados", "", null, 0, "Σ quantity"],
  ["Destetados/hembra", "destetados_hembra", "", "destetados_hembra", 2, "destetados / destetes totales"],
  ["% Mort. pre-destete", "pct_mort_predestete", "%", "pct_mort_predestete", 1, "muertes maternidad / nacidos vivos"],
  ["Peso nacimiento", "peso_nacimiento", "kg", "peso_nacimiento", 2, "piglets_average_weight (parto)"],
  ["Peso destete", "peso_destete", "kg", "peso_destete", 2, "piglets_average_weight (destete)"],
  ["Peso camada destete", "peso_camada_destete", "kg", "peso_camada_destete", 1, "piglets_total_weight (destete)"],
  ["Edad destete", "edad_destete", "d", "edad_destete", 1, "piglet_age"],
  ["GDP lactancia", "gdp_lactancia", "g/d", "gdp_lactancia", 0, "(peso dest − peso nac)/edad"],
  ["Días lactancia", "dias_lactancia", "d", "dias_lactancia", 1, "destete − parto"],
  ["Muertes lechones", "muertes_lechones", "", null, 0, "piglet-death-list"],
];

export const CRIA_REPRODUCCION: DefTarjeta[] = [
  ["Servicios", "servicios", "", null, 0, "mating-list"],
  ["Tasa de parición", "tasa_paricion", "%", "tasa_paricion", 1, "A:FARROWING_RATE"],
  ["% Repetición de celo", "pct_repeticion", "%", "pct_repeticion", 1, "return_to_estrus / servicios"],
  ["% Aborto", "pct_aborto", "%", "pct_aborto", 1, "abortion / servicios"],
  ["% Detectada vacía", "pct_detectada_vacia", "%", "pct_detectada_vacia", 1, "not_in_pig / servicios"],
  ["DNP", "dnp", "d", "dnp", 1, "A:AVERAGE_NON_PRODUCTIVE_DAYS"],
  ["IDS", "ids_agriness", "d", "ids", 1, "A:AVERAGE_WMI_DAYS"],
  ["% Servicios ≤ 7 d", "pct_servicios_7d", "%", null, 1, "A:RATE_SERVICES_7DAYS"],
  ["Días gestación", "dias_gestacion", "d", "dias_gestacion", 1, "parto − servicio"],
  ["% Reposición", "pct_reposicion", "%", "pct_reposicion", 1, "A:RATE_REPLACEMENT_SOWS"],
  ["% Mortalidad hembras", "pct_mortalidad_hembras", "%", "pct_mortalidad_hembras", 1, "A:RATE_MORTALITY_FEMALES"],
  ["Muertes hembras", "muertes_hembras", "", null, 0, "death-list"],
  ["Descartes hembras", "descartes_hembras", "", null, 0, "culling-list"],
  ["Ventas hembras", "ventas_hembras", "", null, 0, "sale-list"],
];

export const TODAS_CRIA: DefTarjeta[] = [...CRIA_PLANTEL, ...CRIA_MATERNIDAD, ...CRIA_REPRODUCCION];

export const CRIA_EJECUTIVA: DefTarjeta[] = CLAVES_EJECUTIVA.flatMap((clave) =>
  TODAS_CRIA.filter((d) => d[1] === clave),
);

/** Tarjetas de Precebo/Ceba; la clave de meta lleva el prefijo de la fase. */
export const LOTES_TARJETAS: readonly (readonly [string, string, string, string | null, number])[] = [
  ["# Animales evaluados (lotes cerrados)", "animales_evaluados", "", null, 0],
  ["Lotes evaluables cerrados", "lotes_cerrados", "", null, 0],
  ["Edad inicial", "edad_entrada_lotes", "d", null, 1],
  ["Edad final", "edad_salida_lotes", "d", null, 1],
  ["Días permanencia", "dias", "d", null, 1],
  ["Peso inicial", "peso_entrada_lotes", "kg", null, 2],
  ["Peso final", "peso_salida_lotes", "kg", null, 1],
  ["Ganancia total/animal", "ganancia", "kg", null, 1],
  ["GDP", "gdp", "g/d", "gdp", 0],
  ["Consumo total/animal", "alimento_animal", "kg", null, 1],
  ["Consumo día/animal", "alimento_dia_animal", "kg", null, 2],
  ["CA", "ca", "", "ca", 2],
  ["% Mortalidad (lotes con historial)", "pct_mortalidad", "%", "mort", 1],
  ["Entradas del periodo", "entradas", "", null, 0],
  ["Salidas del periodo", "salidas", "", null, 0],
  ["Muertes del periodo", "muertes", "", null, 0],
  ["Vendidos a planta", "ventas_planta", "", null, 0],
  ["Kg vendidos", "kg_vendidos", "kg", null, 0],
];

export const ESTADO_REPRODUCTIVO: Record<string, string> = {
  pregnant_sow: "Gestantes",
  lactating_sow: "Lactantes",
  open_sow: "Vacías",
};

/** Exporta filas planas a CSV con `;` y coma decimal (Excel en español). */
export function exportarCsv(nombre: string, filas: readonly object[]): void {
  const primera = filas[0] as Record<string, unknown> | undefined;
  if (!primera) return;
  const columnas = Object.keys(primera).filter((c) => typeof primera[c] !== "object");
  const csv = [
    columnas.join(";"),
    ...filas.map((f) =>
      columnas.map((c) => String((f as Record<string, unknown>)[c] ?? "").replace(".", ",")).join(";"),
    ),
  ].join("\n");
  const enlace = document.createElement("a");
  enlace.href = URL.createObjectURL(new Blob([`\ufeff${csv}`], { type: "text/csv;charset=utf-8" }));
  enlace.download = `${nombre}.csv`;
  enlace.click();
  URL.revokeObjectURL(enlace.href);
}
