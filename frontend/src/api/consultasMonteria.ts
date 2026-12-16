import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { peticion } from "./cliente";
import type { AgroMonteriaIngesta, AgroMonteriaResumen } from "./tipos";

export interface FiltrosMonteria {
  fecha_inicio: string;
  fecha_fin: string;
  /** Código o parte de la descripción del ítem de factura. */
  item?: string;
  /** Parte del nombre o el NIT del cliente. */
  cliente?: string;
  limit?: number;
  offset?: number;
}

// SIESA entrega el CSV completo de la compañía 3 (un mes son ~2,6 MB, unos
// segundos); el servidor lo cachea diez minutos por rango.
const TIEMPO_ESPERA_MONTERIA_MS = 120_000;

export function useVentasMonteria(filtros: FiltrosMonteria, habilitado = true) {
  return useQuery({
    queryKey: ["agro", "monteria", filtros],
    queryFn: () =>
      peticion<AgroMonteriaResumen>("/agro/monteria", {
        parametros: { ...filtros },
        timeoutMs: TIEMPO_ESPERA_MONTERIA_MS,
      }),
    enabled: habilitado && Boolean(filtros.fecha_inicio && filtros.fecha_fin),
    retry: false,
  });
}

export function useIngestarMonteria() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: (filtros: Pick<FiltrosMonteria, "fecha_inicio" | "fecha_fin">) =>
      peticion<AgroMonteriaIngesta>("/agro/monteria/ingesta", {
        metodo: "POST",
        cuerpo: filtros,
      }),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ["agro", "monteria"] }),
  });
}
