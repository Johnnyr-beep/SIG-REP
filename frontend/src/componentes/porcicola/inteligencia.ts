/**
 * Inteligencia gerencial porcícola: lo que se deduce del tablero ya calculado.
 *
 * Igual que en Carnes y Agro, la pantalla responde cuatro preguntas (cómo
 * estamos, qué incumple, qué decidir, qué puede pasar), pero sobre indicadores
 * zootécnicos y sus metas de Parametrización en vez de venta y presupuesto.
 * Todo sale del JSON del tablero: no hay una segunda consulta ni otra fuente
 * de verdad, y el período elegido arriba manda aquí también.
 */

import type { DatosTablero, FasePorcicola, LoteFicha, MetaTablero } from "@/api/tiposPorcicola";

import {
  bloqueCria,
  bloqueCriaAnterior,
  bloqueLotes,
  faseUnidad,
  fmt,
  granjaIncluye,
  mesAnterior,
  mesesDe,
  peorSemaforo,
  semaforo,
} from "./base";
import type { Semaforo } from "./base";

export type EstadoGranja = "bien" | "atencion" | "critico" | "sin_datos";
export type Prioridad = "alta" | "media" | "baja";

/** Un indicador con meta, evaluado en el período: la fila de «qué incumple». */
export interface Evaluacion {
  area: string;
  /** Ruta de la vista con el detalle, ya filtrada en la unidad. */
  ruta: string;
  indicador: string;
  clave: string;
  valor: number | null;
  anterior: number | null;
  unidad: string;
  decimales: number;
  meta: MetaTablero;
  estado: Semaforo;
  /** Cuánto se aleja de la meta en el sentido malo; 0 si está en meta. */
  desvio: number;
  /** Desvío sobre la tolerancia: 1 = en el borde de la franja, >1 fuera. */
  gravedad: number;
}

export interface Decision {
  prioridad: Prioridad;
  titulo: string;
  detalle: string;
  /** Bloque de esta pantalla al que baja «Ver». */
  bloque: string;
  /** Vista de detalle que abre «Pantalla». */
  ruta: string | null;
}

export interface Proyeccion {
  /** La granja elegida tiene cría (UCC o todas) / ceba. */
  incluyeCria: boolean;
  incluyeCeba: boolean;
  mesesCerrados: string[];
  destetadosAcumulado: number;
  destetadosMes: number | null;
  destetadosCierre: number | null;
  /** Lo que daría el plantel actual a la meta de D/H/A. */
  destetadosPotencial: number | null;
  vendidosAcumulado: number;
  vendidosMes: number | null;
  vendidosCierre: number | null;
  kgAcumulado: number;
  kgCierre: number | null;
  mesesRestantes: number;
  serie: { mes: string; destetados: number | null; vendidos: number | null; enCurso: boolean }[];
}

export interface Diagnostico {
  estado: EstadoGranja;
  titular: string;
  motivos: string[];
  conteo: Record<Semaforo, number>;
}

export interface LoteEvaluado {
  lote: LoteFicha;
  area: string;
  ruta: string;
  gdp: Semaforo;
  ca: Semaforo;
  mort: Semaforo;
  global: Semaforo;
}

export interface Inteligencia {
  diagnostico: Diagnostico;
  evaluaciones: Evaluacion[];
  incumplimientos: Evaluacion[];
  decisiones: Decision[];
  proyeccion: Proyeccion;
  peoresLotes: LoteEvaluado[];
}

/** Indicadores de Cría que se vigilan: [clave, rótulo, unidad, decimales]. */
const CRIA_VIGILADA: readonly (readonly [string, string, string, number])[] = [
  ["madres", "Madres activas", "", 0],
  ["dha", "D/H/A", "", 1],
  ["tasa_paricion", "Tasa de parición", "%", 1],
  ["nacidos_vivos", "Nacidos vivos", "", 1],
  ["destetados_hembra", "Destetados/hembra", "", 2],
  ["pct_mort_predestete", "% Mort. pre-destete", "%", 1],
  ["peso_destete", "Peso destete", "kg", 2],
  ["pct_repeticion", "% Repetición de celo", "%", 1],
  ["dnp", "DNP", "d", 1],
  ["pct_mortalidad_hembras", "% Mortalidad hembras", "%", 1],
];

/** Fases y unidades con lotes evaluables, con el prefijo de sus metas. */
const LOTES_VIGILADOS: readonly (readonly [FasePorcicola, string, string, string])[] = [
  ["precebo", "ucc", "Precebo UCC", "nursery"],
  ["precebo", "magua", "Precebo La Magua", "nursery"],
  ["ceba", "magua", "Ceba La Magua", "finishing"],
  ["ceba", "gloria", "Ceba La Gloria", "finishing"],
];

function evaluar(
  base: Omit<Evaluacion, "estado" | "desvio" | "gravedad">,
): Evaluacion {
  const { valor, meta } = base;
  const estado = semaforo(valor, meta);
  const desvio =
    valor === null ? 0 : Math.max(0, meta.mayor ? meta.meta - valor : valor - meta.meta);
  const gravedad = meta.tol > 0 ? desvio / meta.tol : desvio > 0 ? 2 : 0;
  return { ...base, estado, desvio, gravedad };
}

export function evaluaciones(datos: DatosTablero, periodo: string, granja = "total"): Evaluacion[] {
  const salida: Evaluacion[] = [];
  const c = bloqueCria(periodo, datos);
  const cPrev = bloqueCriaAnterior(periodo, datos);
  if (granjaIncluye(granja, "ucc")) {
    for (const [clave, indicador, unidad, decimales] of CRIA_VIGILADA) {
      const meta = datos.metas[clave];
      if (!meta) continue;
      salida.push(
        evaluar({
          area: "Cría UCC",
          ruta: "/cria",
          indicador,
          clave,
          valor: c[clave] ?? null,
          anterior: cPrev?.[clave] ?? null,
          unidad,
          decimales,
          meta,
        }),
      );
    }
  }
  const previo = mesAnterior(periodo, datos);
  for (const [fase, uid, area, prefijo] of LOTES_VIGILADOS) {
    if (!granjaIncluye(granja, uid, fase)) continue;
    const b = bloqueLotes(datos, fase, uid, periodo);
    const bPrev = previo ? (faseUnidad(datos, fase, uid).mensual[previo] ?? {}) : {};
    const ruta = `/${fase}?unidad=${uid}`;
    const defs: readonly (readonly [string, string, string, string, number])[] = [
      ["gdp", `${prefijo}_gdp`, "GDP lotes cerrados", "g/d", 0],
      ["ca", `${prefijo}_ca`, "CA lotes cerrados", "", 2],
      ["pct_mortalidad", `${prefijo}_mort`, "% Mortalidad", "%", 1],
    ];
    for (const [clave, claveMeta, indicador, unidad, decimales] of defs) {
      const meta = datos.metas[claveMeta];
      if (!meta) continue;
      salida.push(
        evaluar({
          area,
          ruta,
          indicador,
          clave: `${fase}_${uid}_${clave}`,
          valor: b[clave] ?? null,
          anterior: bPrev[clave] ?? null,
          unidad,
          decimales,
          meta,
        }),
      );
    }
  }
  return salida;
}

export function diagnosticar(evs: Evaluacion[], etiquetaPeriodo: string, enCurso = false): Diagnostico {
  const conteo: Record<Semaforo, number> = { ok: 0, warn: 0, bad: 0, na: 0 };
  for (const e of evs) conteo[e.estado] += 1;
  const conMeta = conteo.ok + conteo.warn + conteo.bad;
  if (conMeta === 0) {
    return {
      estado: "sin_datos",
      titular: `No hay indicadores evaluables en ${etiquetaPeriodo}.`,
      motivos: ["Elija otro período o revise la carga desde Agriness."],
      conteo,
    };
  }
  const estado: EstadoGranja =
    conteo.bad >= 3 || conteo.bad / conMeta > 0.25
      ? "critico"
      : conteo.bad > 0 || conteo.warn >= 3
        ? "atencion"
        : "bien";
  const titular = `${conMeta} indicadores con meta en ${etiquetaPeriodo}: ${conteo.ok} en meta, ${conteo.warn} en la franja de tolerancia y ${conteo.bad} fuera de ella.${enCurso ? " Mes en curso: lectura provisional." : ""}`;
  const peores = [...evs]
    .filter((e) => e.estado !== "ok" && e.estado !== "na")
    .sort((a, b) => b.gravedad - a.gravedad)
    .slice(0, 3)
    .map(
      (e) =>
        `${e.area} · ${e.indicador} ${fmt(e.valor, e.decimales)}${e.unidad ? ` ${e.unidad}` : ""} frente a meta ${fmt(e.meta.meta, e.decimales)} (${e.meta.mayor ? "faltan" : "sobran"} ${fmt(e.desvio, e.decimales)}).`,
    );
  const motivos =
    peores.length > 0
      ? peores
      : ["Todos los indicadores con meta están dentro de ella.", "Las alertas de abajo señalan lo puntual."];
  if (enCurso) {
    motivos.unshift(
      "El mes no ha cerrado: con pocos partos y destetes registrados, las tasas se disparan o se anulan. El último mes cerrado es la lectura confiable.",
    );
  }
  return { estado, titular, motivos, conteo };
}

const principal = (pareto: Record<string, number>): string | null => {
  const entradas = Object.entries(pareto).sort((a, b) => b[1] - a[1]);
  const [primera] = entradas;
  if (!primera) return null;
  const total = entradas.reduce((s, [, v]) => s + v, 0) || 1;
  return `${primera[0]} (${Math.round((primera[1] / total) * 100)} %)`;
};

const prioridadDe = (estado: Semaforo): Prioridad => (estado === "bad" ? "alta" : "media");

export function decidir(datos: DatosTablero, periodo: string, evs: Evaluacion[]): Decision[] {
  const por = new Map(evs.map((e) => [e.clave, e]));
  const c = bloqueCria(periodo, datos);
  const salida: Decision[] = [];
  const mal = (clave: string) => {
    const e = por.get(clave);
    return e && (e.estado === "bad" || e.estado === "warn") ? e : null;
  };
  const cifra = (e: Evaluacion) =>
    `${fmt(e.valor, e.decimales)}${e.unidad ? ` ${e.unidad}` : ""} vs. meta ${fmt(e.meta.meta, e.decimales)}`;

  const paricion = mal("tasa_paricion");
  if (paricion) {
    const partes = [cifra(paricion)];
    if (c.pct_repeticion != null) partes.push(`repetición de celo ${fmt(c.pct_repeticion, 1)} %`);
    if (c.pct_aborto != null) partes.push(`aborto ${fmt(c.pct_aborto, 1)} %`);
    if (c.pct_detectada_vacia != null) partes.push(`vacías ${fmt(c.pct_detectada_vacia, 1)} %`);
    salida.push({
      prioridad: prioridadDe(paricion.estado),
      titulo: "Revisar detección de celo, momento de servicio y diagnóstico de gestación",
      detalle: `Tasa de parición ${partes.join(" · ")}. Cada punto de parición son partos que no llegan a maternidad.`,
      bloque: "porc-incumplimientos",
      ruta: "/cria",
    });
  }

  const mortPre = mal("pct_mort_predestete");
  if (mortPre) {
    const causa = principal(datos.cria.pareto_muerte_lechones);
    salida.push({
      prioridad: prioridadDe(mortPre.estado),
      titulo: "Reforzar el manejo de maternidad en los primeros días de vida",
      detalle: `Mortalidad pre-destete ${cifra(mortPre)}${causa ? ` · causa principal: ${causa}` : ""}${c.muertes_lechones != null ? ` · ${fmt(c.muertes_lechones, 0)} lechones muertos` : ""}.`,
      bloque: "porc-incumplimientos",
      ruta: "/cria",
    });
  }

  const nv = mal("nacidos_vivos");
  const dh = mal("destetados_hembra");
  if (nv || dh) {
    const e = (nv ?? dh) as Evaluacion;
    const detalle = [nv ? `Nacidos vivos ${cifra(nv)}` : null, dh ? `destetados/hembra ${cifra(dh)}` : null]
      .filter(Boolean)
      .join(" · ");
    salida.push({
      prioridad: prioridadDe(peorSemaforo(nv?.estado ?? "na", dh?.estado ?? "na")),
      titulo: "Revisar condición corporal, paridad del plantel y uso de nodrizas",
      detalle: `${detalle}${c.pct_nacidos_muertos != null ? ` · nacidos muertos ${fmt(c.pct_nacidos_muertos, 1)} %` : ""}${datos.cria.nodrizas_eventos ? ` · ${datos.cria.nodrizas_eventos} eventos de nodriza en el año` : ""}.`,
      bloque: "porc-incumplimientos",
      ruta: e.ruta,
    });
  }

  const dnp = mal("dnp");
  const rep = mal("pct_repeticion");
  if (dnp || rep) {
    const causaDnp = principal(
      Object.fromEntries(
        Object.entries(datos.cria.dnp_causa).map(([k, v]) => [
          k,
          Object.values(v).reduce((s, x) => s + x, 0),
        ]),
      ),
    );
    const e = (dnp ?? rep) as Evaluacion;
    salida.push({
      prioridad: prioridadDe(peorSemaforo(dnp?.estado ?? "na", rep?.estado ?? "na")),
      titulo: "Reducir días no productivos: servir o descartar antes a las hembras vacías",
      detalle: `${[dnp ? `DNP ${cifra(dnp)}` : null, rep ? `repetición ${cifra(rep)}` : null].filter(Boolean).join(" · ")}${causaDnp ? ` · DNP concentrados en ${causaDnp}` : ""}.`,
      bloque: "porc-incumplimientos",
      ruta: e.ruta,
    });
  }

  const madres = mal("madres");
  if (madres) {
    salida.push({
      prioridad: prioridadDe(madres.estado),
      titulo: "Programar reposición de hembras para recuperar el plantel",
      detalle: `Madres activas ${cifra(madres)}${c.pct_reposicion != null ? ` · reposición ${fmt(c.pct_reposicion, 1)} %` : ""}${c.pct_mortalidad_hembras != null ? ` · mortalidad de hembras ${fmt(c.pct_mortalidad_hembras, 1)} %` : ""}. Menos madres son menos destetados aunque el D/H/A se sostenga.`,
      bloque: "porc-incumplimientos",
      ruta: "/cria",
    });
  }

  for (const [fase, uid, area] of LOTES_VIGILADOS) {
    const m = mal(`${fase}_${uid}_pct_mortalidad`);
    const ca = mal(`${fase}_${uid}_ca`);
    const gdp = mal(`${fase}_${uid}_gdp`);
    if (!m && !ca && !gdp) continue;
    const fu = faseUnidad(datos, fase, uid);
    const causa = principal(fu.causas_muerte);
    const ruta = `/${fase}?unidad=${uid}`;
    if (m) {
      salida.push({
        prioridad: prioridadDe(m.estado),
        titulo: `Investigar la mortalidad en ${area}`,
        detalle: `${cifra(m)}${causa ? ` · causa principal: ${causa}` : ""}. Revisar sanidad, densidad y agua en los lotes con más bajas.`,
        bloque: "porc-lotes",
        ruta,
      });
    }
    if (ca || gdp) {
      salida.push({
        prioridad: prioridadDe(peorSemaforo(ca?.estado ?? "na", gdp?.estado ?? "na")),
        titulo: `Revisar alimento y ambiente en ${area}`,
        detalle: `${[gdp ? `GDP ${cifra(gdp)}` : null, ca ? `CA ${cifra(ca)}` : null].filter(Boolean).join(" · ")}. Conversión y ganancia por debajo encarecen cada kilo a planta: comparar lotes buenos y malos por instalación y origen.`,
        bloque: "porc-lotes",
        ruta,
      });
    }
  }

  const calidadMala = datos.calidad.anomalias.filter((a) => a.nivel !== "ok");
  const tarde = datos.calidad.retraso_registro["> 7 d"] ?? null;
  if (calidadMala.length > 0 || (tarde !== null && tarde > 5)) {
    salida.push({
      prioridad: "baja",
      titulo: "Exigir el registro oportuno y completo en Agriness",
      detalle: `${calidadMala.length} anomalías de captura${tarde !== null ? ` · ${fmt(tarde, 0)} % de eventos registrados con más de 7 días de retraso` : ""}. Un indicador tardío o incompleto no sirve para decidir.`,
      bloque: "porc-calidad",
      ruta: "/alertas",
    });
  }

  if (salida.length === 0) {
    salida.push({
      prioridad: "baja",
      titulo: "Sostener el manejo actual y vigilar las tendencias",
      detalle: "Ningún indicador con meta está fuera de ella en este período. Las alertas puntuales de abajo son el único frente abierto.",
      bloque: "porc-alertas",
      ruta: null,
    });
  }
  const orden: Record<Prioridad, number> = { alta: 0, media: 1, baja: 2 };
  return salida.sort((a, b) => orden[a.prioridad] - orden[b.prioridad]);
}

export function proyectar(datos: DatosTablero, granja = "total"): Proyeccion {
  const meses = mesesDe(datos);
  const mesActual = datos.generado.slice(0, 7);
  const cerrados = meses.filter((m) => m < mesActual);
  const anio = (meses[0] ?? mesActual).slice(0, 4);
  // El año termina en diciembre: lo que falta son los meses aún no cerrados,
  // incluido el que corre (su parcial se reemplaza por el ritmo reciente).
  const mesesRestantes = mesActual.slice(0, 4) === anio ? 12 - Number(cerrados[cerrados.length - 1]?.slice(5) ?? 0) : 0;
  const incluyeCria = granjaIncluye(granja, "ucc");
  const unidadCeba = granja === "total" ? "total" : granja;
  const ceba = granjaIncluye(granja, unidadCeba, "ceba") ? faseUnidad(datos, "ceba", unidadCeba) : faseUnidad(datos, "ceba", "__ninguna__");
  const destetadosDe = (mes: string) => (incluyeCria ? (datos.cria.mensual[mes]?.destetados ?? null) : null);

  const serie = meses.map((mes) => ({
    mes,
    destetados: destetadosDe(mes),
    vendidos: ceba.mensual[mes]?.ventas_planta ?? null,
    enCurso: mes >= mesActual,
  }));
  const promedio = (valores: (number | null)[]) => {
    const v = valores.filter((x): x is number => x !== null);
    return v.length ? v.reduce((s, x) => s + x, 0) / v.length : null;
  };
  const suma = (valores: (number | null)[]) => valores.reduce<number>((s, x) => s + (x ?? 0), 0);
  // Los últimos tres meses cerrados pesan más que el arranque del año: es el ritmo vigente.
  const recientes = cerrados.slice(-3);
  const destetadosMes = promedio(recientes.map((m) => datos.cria.mensual[m]?.destetados ?? null));
  const vendidosMes = promedio(recientes.map((m) => ceba.mensual[m]?.ventas_planta ?? null));
  const kgMes = promedio(recientes.map((m) => ceba.mensual[m]?.kg_vendidos ?? null));

  const destetadosAcumulado = incluyeCria ? (datos.cria.anual.destetados ?? 0) : 0;
  const vendidosAcumulado = ceba.anual.ventas_planta ?? 0;
  const kgAcumulado = ceba.anual.kg_vendidos ?? 0;
  const destetadosCerrados = suma(cerrados.map(destetadosDe));
  const vendidosCerrados = suma(cerrados.map((m) => ceba.mensual[m]?.ventas_planta ?? null));
  const kgCerrados = suma(cerrados.map((m) => ceba.mensual[m]?.kg_vendidos ?? null));
  const madres = incluyeCria ? (datos.cria.anual.madres ?? null) : null;
  const metaDha = datos.metas.dha?.meta ?? null;

  return {
    incluyeCria,
    incluyeCeba: Object.keys(ceba.mensual).length > 0,
    mesesCerrados: cerrados,
    destetadosAcumulado,
    destetadosMes,
    destetadosCierre: destetadosMes === null ? null : Math.round(destetadosCerrados + destetadosMes * mesesRestantes),
    destetadosPotencial: madres !== null && metaDha !== null ? Math.round(madres * metaDha) : null,
    vendidosAcumulado,
    vendidosMes,
    vendidosCierre: vendidosMes === null ? null : Math.round(vendidosCerrados + vendidosMes * mesesRestantes),
    kgAcumulado,
    kgCierre: kgMes === null ? null : Math.round(kgCerrados + kgMes * mesesRestantes),
    mesesRestantes,
    serie,
  };
}

export function peoresLotes(datos: DatosTablero, periodo: string, granja = "total", limite = 8): LoteEvaluado[] {
  const salida: LoteEvaluado[] = [];
  for (const [fase, uid, area, prefijo] of LOTES_VIGILADOS) {
    if (!granjaIncluye(granja, uid, fase)) continue;
    const fu = faseUnidad(datos, fase, uid);
    for (const lote of fu.lotes) {
      if (!lote.evaluable || lote.estado !== "Cerrado") continue;
      if (periodo !== "anual" && lote.mes_cierre !== periodo) continue;
      const gdp = semaforo(lote.gdp, datos.metas[`${prefijo}_gdp`]);
      const ca = semaforo(lote.ca, datos.metas[`${prefijo}_ca`]);
      const mort = semaforo(lote.pct_mortalidad, datos.metas[`${prefijo}_mort`]);
      const global = peorSemaforo(gdp, ca, mort);
      if (global === "ok" || global === "na") continue;
      salida.push({ lote, area, ruta: `/${fase}?unidad=${uid}`, gdp, ca, mort, global });
    }
  }
  const peso: Record<Semaforo, number> = { bad: 2, warn: 1, ok: 0, na: 0 };
  const puntaje = (l: LoteEvaluado) => peso[l.gdp] + peso[l.ca] + peso[l.mort];
  return salida
    .sort((a, b) => puntaje(b) - puntaje(a) || (b.lote.entradas ?? 0) - (a.lote.entradas ?? 0))
    .slice(0, limite);
}

export function inteligenciaDe(
  datos: DatosTablero,
  periodo: string,
  etiquetaPeriodo: string,
  granja = "total",
): Inteligencia {
  const evs = evaluaciones(datos, periodo, granja);
  const incumplimientos = evs
    .filter((e) => e.estado === "bad" || e.estado === "warn")
    .sort((a, b) => b.gravedad - a.gravedad);
  const enCurso = periodo === datos.generado.slice(0, 7);
  return {
    diagnostico: diagnosticar(evs, etiquetaPeriodo, enCurso),
    evaluaciones: evs,
    incumplimientos,
    decisiones: decidir(datos, periodo, evs),
    proyeccion: proyectar(datos, granja),
    peoresLotes: peoresLotes(datos, periodo, granja),
  };
}
