/**
 * Hooks de datos de la unidad Transantacruz (`/api/v1/transantacruz`).
 *
 * Claves de caché bajo `["tsc", …]`, separadas de las otras unidades. Una
 * carga de archivo o un cambio de placas invalida el bloque entero: todos
 * los reportes se agregan desde las mismas líneas.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { UseMutationResult, UseQueryResult } from "@tanstack/react-query";

import { enviarArchivo, peticion } from "./cliente";
import type {
  CorridaTsc,
  EntradaParametrosTsc,
  EntradaVehiculoTsc,
  ParametrosAnioTsc,
  RechazoTsc,
  RemesaSinPlacaTsc,
  RespuestaClientesTsc,
  RespuestaControlTsc,
  RespuestaDashboardTsc,
  RespuestaFacturasTsc,
  RespuestaRemesasFacturaTsc,
  RespuestaVehiculosTsc,
  ResultadoImportacionPlacasTsc,
  VehiculoTsc,
} from "./tiposTsc";

export const clavesTsc = {
  todo: ["tsc"] as const,
  parametros: (anio: number) => ["tsc", "parametros", anio] as const,
  dashboard: (anio: number) => ["tsc", "dashboard", anio] as const,
  clientes: (anio: number) => ["tsc", "clientes", anio] as const,
  vehiculos: ["tsc", "vehiculos"] as const,
  facturacionVehiculos: (anio: number) => ["tsc", "vehiculos", "facturacion", anio] as const,
  remesasSinPlaca: (anio: number) => ["tsc", "remesas-sin-placa", anio] as const,
  control: (anio: number) => ["tsc", "control", anio] as const,
  facturas: (anio: number, filtros: Record<string, string | number | undefined>) =>
    ["tsc", "facturas", anio, filtros] as const,
  remesasFactura: (factura: string) => ["tsc", "facturas", factura, "remesas"] as const,
  corridas: ["tsc", "ingesta", "corridas"] as const,
  rechazos: (id: number) => ["tsc", "ingesta", "rechazos", id] as const,
};

const MINUTO = 60_000;

export function useParametrosTsc(anio: number): UseQueryResult<ParametrosAnioTsc> {
  return useQuery({
    queryKey: clavesTsc.parametros(anio),
    queryFn: () => peticion<ParametrosAnioTsc>("/transantacruz/parametros", { parametros: { anio } }),
    staleTime: 5 * MINUTO,
  });
}

export function useDashboardTsc(anio: number): UseQueryResult<RespuestaDashboardTsc> {
  return useQuery({
    queryKey: clavesTsc.dashboard(anio),
    queryFn: () => peticion<RespuestaDashboardTsc>("/transantacruz/dashboard", { parametros: { anio } }),
    staleTime: 5 * MINUTO,
  });
}

export function useClientesTsc(anio: number): UseQueryResult<RespuestaClientesTsc> {
  return useQuery({
    queryKey: clavesTsc.clientes(anio),
    queryFn: () => peticion<RespuestaClientesTsc>("/transantacruz/clientes", { parametros: { anio } }),
    staleTime: 5 * MINUTO,
  });
}

export function useVehiculosTsc(): UseQueryResult<VehiculoTsc[]> {
  return useQuery({
    queryKey: clavesTsc.vehiculos,
    queryFn: () => peticion<VehiculoTsc[]>("/transantacruz/vehiculos"),
    staleTime: 5 * MINUTO,
  });
}

export function useFacturacionVehiculosTsc(anio: number): UseQueryResult<RespuestaVehiculosTsc> {
  return useQuery({
    queryKey: clavesTsc.facturacionVehiculos(anio),
    queryFn: () =>
      peticion<RespuestaVehiculosTsc>("/transantacruz/vehiculos/facturacion", { parametros: { anio } }),
    staleTime: 5 * MINUTO,
  });
}

export function useRemesasSinPlacaTsc(anio: number): UseQueryResult<RemesaSinPlacaTsc[]> {
  return useQuery({
    queryKey: clavesTsc.remesasSinPlaca(anio),
    queryFn: () =>
      peticion<RemesaSinPlacaTsc[]>("/transantacruz/remesas/sin-placa", { parametros: { anio } }),
    staleTime: MINUTO,
  });
}

export function useControlTsc(anio: number): UseQueryResult<RespuestaControlTsc> {
  return useQuery({
    queryKey: clavesTsc.control(anio),
    queryFn: () => peticion<RespuestaControlTsc>("/transantacruz/control", { parametros: { anio } }),
    staleTime: 5 * MINUTO,
  });
}

export interface FiltrosFacturasTsc {
  mes?: number;
  nit?: string;
  busqueda?: string;
  limite?: number;
  desplazamiento?: number;
}

export function useFacturasTsc(
  anio: number,
  filtros: FiltrosFacturasTsc,
): UseQueryResult<RespuestaFacturasTsc> {
  return useQuery({
    queryKey: clavesTsc.facturas(anio, { ...filtros }),
    queryFn: () =>
      peticion<RespuestaFacturasTsc>("/transantacruz/facturas", {
        parametros: { anio, ...filtros },
      }),
    staleTime: 5 * MINUTO,
    placeholderData: (anterior) => anterior,
  });
}

export function useRemesasFacturaTsc(
  factura: string | null,
): UseQueryResult<RespuestaRemesasFacturaTsc> {
  return useQuery({
    queryKey: clavesTsc.remesasFactura(factura ?? ""),
    queryFn: () =>
      peticion<RespuestaRemesasFacturaTsc>(
        `/transantacruz/facturas/${encodeURIComponent(factura ?? "")}/remesas`,
      ),
    enabled: factura !== null,
    staleTime: 5 * MINUTO,
  });
}

export function useCorridasTsc(): UseQueryResult<CorridaTsc[]> {
  return useQuery({
    queryKey: clavesTsc.corridas,
    queryFn: () => peticion<CorridaTsc[]>("/transantacruz/ingesta/corridas"),
    staleTime: 30_000,
  });
}

export function useRechazosTsc(id: number | null, habilitado = true): UseQueryResult<RechazoTsc[]> {
  return useQuery({
    queryKey: clavesTsc.rechazos(id ?? 0),
    queryFn: () => peticion<RechazoTsc[]>(`/transantacruz/ingesta/corridas/${id}/rechazos`),
    enabled: id !== null && habilitado,
  });
}

// ── Mutaciones ────────────────────────────────────────────────────────────────

function useInvalidarTsc(): () => void {
  const cliente = useQueryClient();
  return () => {
    void cliente.invalidateQueries({ queryKey: clavesTsc.todo });
  };
}

export function useGuardarParametrosTsc(
  anio: number,
): UseMutationResult<ParametrosAnioTsc, Error, EntradaParametrosTsc> {
  const invalidar = useInvalidarTsc();
  return useMutation({
    mutationFn: (datos) =>
      peticion<ParametrosAnioTsc>("/transantacruz/parametros", {
        metodo: "PUT",
        cuerpo: datos,
        parametros: { anio },
      }),
    onSuccess: invalidar,
  });
}

export function useCargarArchivoTsc(): UseMutationResult<CorridaTsc, Error, File> {
  const invalidar = useInvalidarTsc();
  return useMutation({
    mutationFn: (archivo) => enviarArchivo<CorridaTsc>("/transantacruz/ingesta/archivo", archivo),
    onSuccess: invalidar,
  });
}

export function useImportarPlacasTsc(): UseMutationResult<
  ResultadoImportacionPlacasTsc,
  Error,
  File
> {
  const invalidar = useInvalidarTsc();
  return useMutation({
    mutationFn: (archivo) =>
      enviarArchivo<ResultadoImportacionPlacasTsc>("/transantacruz/remesas/placa/importar", archivo),
    onSuccess: invalidar,
  });
}

export function useGuardarVehiculoTsc(): UseMutationResult<
  VehiculoTsc,
  Error,
  { id?: number; datos: EntradaVehiculoTsc }
> {
  const invalidar = useInvalidarTsc();
  return useMutation({
    mutationFn: ({ id, datos }) =>
      id === undefined
        ? peticion<VehiculoTsc>("/transantacruz/vehiculos", { metodo: "POST", cuerpo: datos })
        : peticion<VehiculoTsc>(`/transantacruz/vehiculos/${id}`, { metodo: "PUT", cuerpo: datos }),
    onSuccess: invalidar,
  });
}

export function useAsignarPlacaTsc(): UseMutationResult<
  { remesas_actualizadas: number },
  Error,
  { remesas: string[]; vehiculo_id: number | null }
> {
  const invalidar = useInvalidarTsc();
  return useMutation({
    mutationFn: (datos) =>
      peticion<{ remesas_actualizadas: number }>("/transantacruz/remesas/placa", {
        metodo: "PUT",
        cuerpo: datos,
      }),
    onSuccess: invalidar,
  });
}
