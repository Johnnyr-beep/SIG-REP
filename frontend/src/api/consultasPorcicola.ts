import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { UseQueryResult } from "@tanstack/react-query";

import { peticion } from "./cliente";
import type {
  EstadoIngestaPorcicola,
  IngestaPorcicolaEntrada,
  MetaPorcicola,
  MetaPorcicolaEntrada,
  TableroPorcicola,
} from "./tiposPorcicola";

const CLAVES = {
  tablero: ["porcicola", "tablero"] as const,
  metas: ["porcicola", "metas"] as const,
  ingesta: ["porcicola", "ingesta"] as const,
};

/** El tablero completo, ya construido por la última carga. */
export function useTableroPorcicola(): UseQueryResult<TableroPorcicola> {
  return useQuery({
    queryKey: CLAVES.tablero,
    queryFn: () => peticion<TableroPorcicola>("/porcicola/tablero", { timeoutMs: 30_000 }),
    staleTime: 5 * 60_000,
  });
}

export function useMetasPorcicola(): UseQueryResult<MetaPorcicola[]> {
  return useQuery({
    queryKey: CLAVES.metas,
    queryFn: () => peticion<MetaPorcicola[]>("/porcicola/metas"),
  });
}

export function useGuardarMetaPorcicola() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: ({ clave, ...datos }: MetaPorcicolaEntrada & { clave: string }) =>
      peticion<MetaPorcicola>(`/porcicola/metas/${encodeURIComponent(clave)}`, {
        metodo: "PUT",
        cuerpo: datos,
      }),
    onSuccess: () => cliente.invalidateQueries({ queryKey: CLAVES.metas }),
  });
}

/** Recalcula el tablero con el crudo ya cargado (tras editar metas). */
export function useReconstruirTableroPorcicola() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: () =>
      peticion<TableroPorcicola>("/porcicola/tablero/reconstruir", {
        metodo: "POST",
        timeoutMs: 120_000,
      }),
    onSuccess: () => cliente.invalidateQueries({ queryKey: CLAVES.tablero }),
  });
}

/** Estado de la carga; mientras hay una en curso se refresca cada 5 s. */
export function useEstadoIngestaPorcicola(): UseQueryResult<EstadoIngestaPorcicola> {
  return useQuery({
    queryKey: CLAVES.ingesta,
    queryFn: () => peticion<EstadoIngestaPorcicola>("/porcicola/ingesta"),
    refetchInterval: (consulta) => (consulta.state.data?.en_curso ? 5_000 : false),
  });
}

export function useLanzarIngestaPorcicola() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: (datos: IngestaPorcicolaEntrada) =>
      peticion<EstadoIngestaPorcicola>("/porcicola/ingesta", { metodo: "POST", cuerpo: datos }),
    onSuccess: () => {
      void cliente.invalidateQueries({ queryKey: CLAVES.ingesta });
      void cliente.invalidateQueries({ queryKey: CLAVES.tablero });
    },
  });
}
