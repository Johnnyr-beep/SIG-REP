import { useInteligenciaGerencial } from "@/api/consultas";
import { AvisoError, Cargando } from "@/componentes/comunes";
import { BarraFiltros, useFiltros } from "@/componentes/filtros";
import { ContenidoGerencial } from "@/componentes/inteligenciaGerencial";

/**
 * La misma pantalla que Agropecuaria, con el perímetro de Carnes: grupo,
 * puntos de venta y categoría. Sin conmutador de medida: el análisis es en
 * pesos porque el margen y la meta lo son.
 */
export function InteligenciaGerencialCarnes() {
  const control = useFiltros();
  const { data, isLoading, error } = useInteligenciaGerencial(control.filtros);

  return (
    <div className="pila gerencial">
      <BarraFiltros
        control={control}
        mostrar={{ corte: true, grupo: true, puntoVenta: true, categoria: true, medida: false }}
      />
      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Leyendo el corte y los últimos quince meses…" /> : null}
      {data ? <ContenidoGerencial data={data} /> : null}
    </div>
  );
}
