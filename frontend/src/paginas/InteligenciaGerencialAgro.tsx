import { useMemo } from "react";

import { useInteligenciaGerencialAgro } from "@/api/consultasAgro";
import { AvisoError, Cargando } from "@/componentes/comunes";
import { BarraFiltrosAgro, filtrosAgroDe, useFiltros } from "@/componentes/filtros";
import { ContenidoGerencial } from "@/componentes/inteligenciaGerencial";

export function InteligenciaGerencialAgro() {
  const control = useFiltros();
  const filtrosAgro = useMemo(() => filtrosAgroDe(control.filtros), [control.filtros]);
  const { data, isLoading, error } = useInteligenciaGerencialAgro(filtrosAgro);

  return (
    <div className="pila gerencial">
      <BarraFiltrosAgro control={control} mostrar={{ medida: false }} />
      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Leyendo el corte y los últimos quince meses…" /> : null}
      {data ? <ContenidoGerencial data={data} /> : null}
    </div>
  );
}
