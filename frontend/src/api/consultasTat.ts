import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { peticion } from "./cliente";
import type { AgroTatIngesta, AgroTatResumen } from "./tipos";

export interface FiltrosTat {
  fecha_inicio: string;
  fecha_fin: string;
  tipo_comercial?: string;
  /** Código o parte de la descripción del ítem de factura. */
  item?: string;
  /** Parte de la razón social, el NIT o la sucursal del cliente. */
  cliente?: string;
  limit?: number;
  offset?: number;
}

// SIESA entrega el CSV completo del rango (un mes son ~9 MB) y tarda cerca de
// 40 s; el servidor lo cachea diez minutos por rango.
const TIEMPO_ESPERA_TAT_MS = 120_000;

export function useVentasTat(filtros: FiltrosTat, habilitado = true) {
  return useQuery({
    queryKey: ["agro", "tat", filtros],
    queryFn: () =>
      peticion<AgroTatResumen>("/agro/tat", {
        parametros: { ...filtros },
        timeoutMs: TIEMPO_ESPERA_TAT_MS,
      }),
    enabled: habilitado && Boolean(filtros.fecha_inicio && filtros.fecha_fin),
    retry: false,
  });
}

export function useIngestarTat() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: (filtros: Pick<FiltrosTat, "fecha_inicio" | "fecha_fin">) =>
      peticion<AgroTatIngesta>("/agro/tat/ingesta", {
        metodo: "POST",
        cuerpo: filtros,
      }),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ["agro", "tat"] }),
  });
}