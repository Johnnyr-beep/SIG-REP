/** Consultas del tablero financiero consolidado (Grupo Santacruz). */

import { useQueries, useQuery } from "@tanstack/react-query";

import { peticion } from "./cliente";
import type {
  RespuestaBalanceComprobacion,
  RespuestaBalanceGeneral,
  RespuestaCartera,
  RespuestaCxcClientes,
  RespuestaCxpProveedores,
  RespuestaDetalleCuentas,
  RespuestaDetalleCuentasEnVivo,
  RespuestaEstadoResultados,
  RespuestaEstadoResultadosEnVivo,
  RespuestaIndicadoresFinancieros,
  RespuestaRentabilidadCarnes,
  RespuestaRentabilidadMes,
  RespuestaRentabilidadDia,
  RespuestaSituacionFinancieraEnVivo,
} from "./tipos";
import type { RespuestaInteligenciaFinanciera } from "./tiposFinancieroGerencial";

export interface FiltrosFinanciero {
  periodo: string;
  cia?: number | null;
}

export type EmpresaRentabilidad = "agropecuaria" | "carnes";

export function useRentabilidadMes(periodo: string, empresa: EmpresaRentabilidad, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "rentabilidad-mes", periodo, empresa],
    queryFn: () =>
      peticion<RespuestaRentabilidadMes | RespuestaRentabilidadCarnes>("/financiero/rentabilidad-mes", {
        parametros: { periodo, empresa },
      }),
    enabled: habilitado && /^\d{6}$/.test(periodo),
    staleTime: 60_000,
  });
}

export function useRentabilidadDia(periodo: string, empresa: EmpresaRentabilidad, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "rentabilidad-dia", periodo, empresa],
    queryFn: () =>
      peticion<RespuestaRentabilidadDia | RespuestaRentabilidadCarnes>("/financiero/rentabilidad-dia", {
        parametros: { periodo, empresa },
      }),
    enabled: habilitado && /^\d{6}$/.test(periodo),
    staleTime: 60_000,
  });
}

function parametrosDe(filtros: FiltrosFinanciero) {
  return { periodo: filtros.periodo, cia: filtros.cia ?? undefined };
}

export function useBalanceGeneral(filtros: FiltrosFinanciero, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "balance-general", filtros],
    queryFn: () =>
      peticion<RespuestaBalanceGeneral>("/financiero/balance-general", {
        parametros: parametrosDe(filtros),
      }),
    enabled: habilitado && Boolean(filtros.periodo),
  });
}

export function useEstadoResultados(filtros: FiltrosFinanciero, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "estado-resultados", filtros],
    queryFn: () =>
      peticion<RespuestaEstadoResultados>("/financiero/estado-resultados", {
        parametros: parametrosDe(filtros),
      }),
    enabled: habilitado && Boolean(filtros.periodo),
  });
}

export function useIndicadoresFinancieros(filtros: FiltrosFinanciero, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "indicadores", filtros],
    queryFn: () =>
      peticion<RespuestaIndicadoresFinancieros>("/financiero/indicadores", {
        parametros: parametrosDe(filtros),
      }),
    enabled: habilitado && Boolean(filtros.periodo),
  });
}

export function useCartera(filtros: FiltrosFinanciero, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "cartera", filtros],
    queryFn: () =>
      peticion<RespuestaCartera>("/financiero/cartera", {
        parametros: parametrosDe(filtros),
      }),
    enabled: habilitado && Boolean(filtros.periodo),
  });
}

export function useCxpProveedores(fechaCorte: string, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "cxp-proveedores", fechaCorte],
    queryFn: () =>
      peticion<RespuestaCxpProveedores>("/financiero/cxp-proveedores", {
        parametros: { fecha_corte: fechaCorte },
      }),
    enabled: habilitado && /^\d{4}-\d{2}-\d{2}$/.test(fechaCorte),
    staleTime: 60_000,
  });
}

export function useCxcClientes(fechaCorte: string, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "cxc-clientes", fechaCorte],
    queryFn: () =>
      peticion<RespuestaCxcClientes>("/financiero/cxc-clientes", {
        parametros: { fecha_corte: fechaCorte },
      }),
    enabled: habilitado && /^\d{4}-\d{2}-\d{2}$/.test(fechaCorte),
    staleTime: 60_000,
  });
}

export function useBalanceComprobacion(filtros: FiltrosFinanciero, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "balance-comprobacion", filtros],
    queryFn: () =>
      peticion<RespuestaBalanceComprobacion>("/financiero/balance-comprobacion", {
        parametros: parametrosDe(filtros),
      }),
    enabled: habilitado && Boolean(filtros.periodo),
  });
}

export interface FiltrosDetalleCuentas extends FiltrosFinanciero {
  centro_costo?: string | null;
  mayor_iii?: string | null;
}

export function useDetalleCuentas(filtros: FiltrosDetalleCuentas, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "detalle-cuentas", filtros],
    queryFn: () =>
      peticion<RespuestaDetalleCuentas>("/financiero/detalle-cuentas", {
        parametros: {
          periodo: filtros.periodo,
          cia: filtros.cia ?? undefined,
          centro_costo: filtros.centro_costo ?? undefined,
          mayor_iii: filtros.mayor_iii ?? undefined,
        },
      }),
    enabled: habilitado && Boolean(filtros.periodo),
  });
}

/** Balance de comprobación de cada período, para construir series mensuales. */
export function useSerieBalanceComprobacion(periodos: string[]) {
  return useQueries({
    queries: periodos.map((periodo) => ({
      queryKey: ["financiero", "balance-comprobacion", { periodo }],
      queryFn: () =>
        peticion<RespuestaBalanceComprobacion>("/financiero/balance-comprobacion", {
          parametros: { periodo },
        }),
    })),
  });
}

/**
 * El estado de resultados de varios períodos a la vez, para la tendencia.
 *
 * Una petición por período —el backend no tiene un endpoint de serie— en
 * paralelo con `useQueries`: nueve meses cargados son nueve peticiones
 * pequeñas, no una sola pesada.
 */
export function useSerieEstadoResultados(periodos: string[]) {
  return useQueries({
    queries: periodos.map((periodo) => ({
      queryKey: ["financiero", "estado-resultados", { periodo }],
      queryFn: () =>
        peticion<RespuestaEstadoResultados>("/financiero/estado-resultados", {
          parametros: { periodo },
        }),
    })),
  });
}

/** Igual que `useSerieEstadoResultados`, para el análisis horizontal del balance. */
export function useSerieBalanceGeneral(periodos: string[]) {
  return useQueries({
    queries: periodos.map((periodo) => ({
      queryKey: ["financiero", "balance-general", { periodo }],
      queryFn: () =>
        peticion<RespuestaBalanceGeneral>("/financiero/balance-general", {
          parametros: { periodo },
        }),
    })),
  });
}

/**
 * Estado de resultados en vivo, leido de SIESA para una compañia especifica.
 *
 * A diferencia de `useEstadoResultados`, `cia` es obligatoria: en vivo no hay
 * "todas las cargadas", cada compañia es una peticion aparte al origen.
 */
export function useEstadoResultadosVivo(cia: number | null, periodo: string, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "estado-resultados-vivo", { cia, periodo }],
    queryFn: () =>
      peticion<RespuestaEstadoResultadosEnVivo>("/financiero/estado-resultados-vivo", {
        parametros: { cia: String(cia), periodo },
      }),
    enabled: habilitado && cia !== null && Boolean(periodo),
  });
}

/** El sumarizado por clase × subgrupo, para el gráfico de composición en vivo. */
export function useSituacionFinancieraVivo(
  cia: number | null,
  periodo: string,
  habilitado = true,
) {
  return useQuery({
    queryKey: ["financiero", "situacion-financiera-vivo", { cia, periodo }],
    queryFn: () =>
      peticion<RespuestaSituacionFinancieraEnVivo>("/financiero/situacion-financiera-vivo", {
        parametros: { cia: String(cia), periodo },
      }),
    enabled: habilitado && cia !== null && Boolean(periodo),
  });
}

/** El detalle sin agregar (cuenta × tercero × centro de costo), en vivo. */
export function useDetalleCuentasVivo(cia: number | null, periodo: string, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "detalle-cuentas-vivo", { cia, periodo }],
    queryFn: () =>
      peticion<RespuestaDetalleCuentasEnVivo>("/financiero/detalle-cuentas-vivo", {
        parametros: { cia: String(cia), periodo },
      }),
    enabled: habilitado && cia !== null && Boolean(periodo),
  });
}

/** Detalle financiero en vivo de una empresa, consultado por cada período. */
export function useSerieDetalleCuentasVivo(cia: number, periodos: string[]) {
  return useQueries({
    queries: periodos.map((periodo) => ({
      queryKey: ["financiero", "detalle-cuentas-vivo", { cia, periodo }],
      queryFn: () =>
        peticion<RespuestaDetalleCuentasEnVivo>("/financiero/detalle-cuentas-vivo", {
          parametros: { cia: String(cia), periodo },
        }),
    })),
  });
}

// La IG financiera descarga el año de cinco compañías en SIESA (la mayor,
// ~226.000 filas): la primera carga puede pasar de dos minutos y el servidor la cachea
// diez minutos por compañía y año.
const TIEMPO_ESPERA_IG_FINANCIERA_MS = 300_000;

export function useInteligenciaFinanciera(periodo: string, habilitado = true) {
  return useQuery({
    queryKey: ["financiero", "inteligencia-gerencial", periodo],
    queryFn: () =>
      peticion<RespuestaInteligenciaFinanciera>("/financiero/inteligencia-gerencial", {
        parametros: { periodo },
        timeoutMs: TIEMPO_ESPERA_IG_FINANCIERA_MS,
      }),
    enabled: habilitado && Boolean(periodo),
    staleTime: 5 * 60_000,
    // Si el cliente corta por tiempo, el servidor termina igual de llenar la
    // caché: el reintento llega a datos ya calculados.
    retry: 1,
  });
}
