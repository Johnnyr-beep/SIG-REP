import { Tarjeta } from "@/componentes/comunes";
import { COLORES, fmt } from "@/componentes/porcicola/base";
import { Grafico } from "@/componentes/porcicola/Grafico";
import { ListaAlertas, Pastilla, useTablero } from "@/componentes/porcicola/tablero";

export function AlertasPorcicola() {
  const { datos } = useTablero();
  const r = datos.calidad.retraso_registro;
  const categorias = Object.keys(r);
  return (
    <>
      <div className="inteligencia__dos-columnas">
        <Tarjeta titulo="Indicadores fuera de meta">
          <ListaAlertas alertas={datos.alertas} />
        </Tarjeta>
        <Tarjeta titulo="Calidad de datos en Agriness">
          <ListaAlertas alertas={datos.calidad.anomalias} />
        </Tarjeta>
      </div>
      <div className="inteligencia__dos-columnas">
        <Tarjeta titulo="Retraso de digitación (created − event_date) · todos los eventos">
          <Grafico
            opcion={{
              tooltip: { trigger: "axis" },
              grid: { left: 50, right: 20, bottom: 30, top: 20 },
              xAxis: { type: "category", data: categorias },
              yAxis: { name: "% eventos" },
              series: [
                {
                  type: "bar",
                  data: categorias.map((k) => r[k]),
                  label: { show: true, position: "top", formatter: "{c}%" },
                  itemStyle: {
                    color: (p: { dataIndex: number }) => (p.dataIndex === categorias.length - 1 ? COLORES.rojo : COLORES.marca),
                  },
                },
              ],
            }}
          />
        </Tarjeta>
        <Tarjeta titulo="Última ejecución del ETL por endpoint" sinRelleno>
          <div className="tabla-envoltorio porcicola__detalle">
            <table className="tabla tabla--compacta porcicola__tabla">
              <thead>
                <tr>
                  <th>Endpoint</th>
                  <th>Última carga</th>
                  <th>Rango</th>
                  <th className="numero">Filas</th>
                  <th>Estado</th>
                  <th>Fin</th>
                </tr>
              </thead>
              <tbody>
                {datos.calidad.etl.map((e) => (
                  <tr key={e.endpoint}>
                    <th scope="row">{e.endpoint}</th>
                    <td>{e.modo}</td>
                    <td>{e.rango}</td>
                    <td className="numero">{fmt(e.filas_2026, 0)}</td>
                    <td>
                      <Pastilla estado={e.ok ? "ok" : "bad"} texto={e.ok ? "OK" : "ERROR"} />
                    </td>
                    <td>{e.fin}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Tarjeta>
      </div>
    </>
  );
}
