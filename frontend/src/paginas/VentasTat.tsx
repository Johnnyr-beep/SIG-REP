import { useState } from "react";

import { useVentasTat } from "@/api/consultasTat";
import type { FiltrosTat } from "@/api/consultasTat";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { dinero, fechaHoy, numero } from "@/utilidades/formato";

export function VentasTat() {
  const hoy = fechaHoy();
  const [fechaInicio, setFechaInicio] = useState(hoy.slice(0, 8) + "01");
  const [fechaFin, setFechaFin] = useState(hoy);
  const [item, setItem] = useState("");
  const filtros: FiltrosTat = {
    fecha_inicio: fechaInicio,
    fecha_fin: fechaFin,
    item: item.trim() || undefined,
  };
  const [filtrosConsultados, setFiltrosConsultados] = useState<FiltrosTat>(filtros);
  const consulta = useVentasTat(filtrosConsultados);
  const itemsDelRango = consulta.data?.items ?? [];
  const facturasDistintas = consulta.data
    ? new Set(consulta.data.filas.map((fila) => fila.nro_documento)).size
    : 0;

  return (
    <div className="pila">
      <Tarjeta
        titulo="Ventas TAT"
        descripcion="Facturación de Agropecuaria por sucursal y cliente."
        acciones={
          <div className="ventas-tat__resumen" aria-live="polite">
            <div className="indicador">
              <span className="indicador__etiqueta">Cantidad total</span>
              <strong className="indicador__valor indicador__valor--mediano">
                {consulta.data ? numero(consulta.data.total_cantidad, 2) : "—"}
              </strong>
            </div>
            <div className="indicador indicador--exito">
              <span className="indicador__etiqueta">Venta subtotal</span>
              <strong className="indicador__valor indicador__valor--mediano">
                {consulta.data ? dinero(consulta.data.total_subtotal) : "—"}
              </strong>
            </div>
          </div>
        }
      >
        <form
          className="filtros filtros--en-tarjeta"
          onSubmit={(evento) => {
            evento.preventDefault();
            setFiltrosConsultados(filtros);
          }}
        >
          <label className="filtros__campo">
            <span>Fecha inicial</span>
            <input className="campo__control" type="date" value={fechaInicio} onChange={(evento) => setFechaInicio(evento.target.value)} required />
          </label>
          <label className="filtros__campo">
            <span>Fecha final</span>
            <input className="campo__control" type="date" value={fechaFin} min={fechaInicio} onChange={(evento) => setFechaFin(evento.target.value)} required />
          </label>
          <label className="filtros__campo filtros__campo--ancho">
            <span>Ítem de factura</span>
            <input
              className="campo__control"
              type="search"
              list="ventas-tat-items"
              value={item}
              placeholder="Código o descripción, p. ej. 1331 o lomo"
              autoComplete="off"
              onChange={(evento) => setItem(evento.target.value)}
            />
            <datalist id="ventas-tat-items">
              {itemsDelRango.map((nombre) => (
                <option key={nombre} value={nombre} />
              ))}
            </datalist>
          </label>
          <div className="filtros__acciones">
            <button type="submit" className="boton boton--principal">Consultar</button>
          </div>
        </form>
      </Tarjeta>

      <AvisoError error={consulta.error} />
      {consulta.isLoading ? (
        <Cargando texto="Consultando facturas TAT en SIESA; un mes completo puede tardar cerca de un minuto…" />
      ) : null}
      {consulta.data ? (
        <Tarjeta
          titulo={`${numero(consulta.data.filas.length)} líneas en ${numero(facturasDistintas)} facturas`}
          descripcion={filtrosConsultados.item ? `Ítem: ${filtrosConsultados.item}` : undefined}
          sinRelleno
        >
          {consulta.data.filas.length === 0 ? (
            <Vacio
              titulo={filtrosConsultados.item ? "Ningún ítem coincide" : "No hay ventas en este rango"}
              detalle={
                filtrosConsultados.item
                  ? "Pruebe con el código o con otra parte de la descripción."
                  : "Ajuste las fechas para consultar otro período."
              }
            />
          ) : (
            <div className="tabla-envoltorio">
              <table className="tabla tabla--compacta tabla--ventas-tat">
                <thead>
                  <tr>
                    <th>Fecha</th><th>Hora</th><th>Documento</th><th>Sucursal</th><th>Cliente</th>
                    <th>Ítem</th><th className="numero">Cantidad</th><th className="numero">Venta subtotal</th>
                  </tr>
                </thead>
                <tbody>
                  {consulta.data.filas.map((fila) => (
                    <tr key={`${fila.fecha_documento}-${fila.nro_documento}-${fila.cliente_factura}-${fila.tipo_comercial}`}>
                      <td>{fila.fecha_documento}</td>
                      <td>{fila.hora_documento?.slice(0, 8) ?? "—"}</td>
                      <td className="mono">{fila.nro_documento}</td>
                      <td>{fila.descripcion_sucursal ?? fila.codigo_sucursal ?? "—"}</td>
                      <td>{fila.razon_social_cliente ?? fila.cliente_factura ?? "—"}</td>
                      <td>{fila.tipo_comercial ?? "—"}</td>
                      <td className="numero">{numero(fila.cantidad_inv, 2)}</td>
                      <td className="numero">{dinero(fila.valor_subtotal)}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot><tr><th colSpan={6}>Total</th><th className="numero">{numero(consulta.data.total_cantidad, 2)}</th><th className="numero">{dinero(consulta.data.total_subtotal)}</th></tr></tfoot>
              </table>
            </div>
          )}
        </Tarjeta>
      ) : null}
    </div>
  );
}