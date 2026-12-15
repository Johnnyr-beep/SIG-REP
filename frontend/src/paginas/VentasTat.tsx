import { useState } from "react";

import { useVentasTat } from "@/api/consultasTat";
import type { FiltrosTat } from "@/api/consultasTat";
import type { AgroTatVenta } from "@/api/tipos";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { dinero, fechaHoy, numero, porcentaje } from "@/utilidades/formato";

const SIN_DATO = "—";

function claseMargen(valor: string | null): string {
  if (valor === null) return "";
  return Number(valor) < 0 ? "ventas-tat__negativo" : "";
}

function Indicador({
  etiqueta,
  valor,
  nota,
  tono,
}: {
  etiqueta: string;
  valor: string;
  nota?: string;
  tono?: "exito" | "aviso" | "peligro";
}) {
  return (
    <div className={`indicador${tono ? ` indicador--${tono}` : ""}`}>
      <span className="indicador__etiqueta">{etiqueta}</span>
      <strong className="indicador__valor indicador__valor--mediano">{valor}</strong>
      {nota ? <span className="indicador__nota">{nota}</span> : null}
    </div>
  );
}

function FilaVenta({ fila }: { fila: AgroTatVenta }) {
  const sucursal = fila.descripcion_sucursal ?? fila.codigo_sucursal ?? SIN_DATO;
  const cliente = fila.razon_social_cliente ?? fila.cliente_factura ?? SIN_DATO;
  const item = fila.tipo_comercial ?? SIN_DATO;
  return (
    <tr>
      <td>{fila.fecha_documento}</td>
      <td className="mono">{fila.nro_documento}</td>
      <td title={sucursal}>{sucursal}</td>
      <td title={cliente}>{cliente}</td>
      <td title={item}>{item}</td>
      <td className="numero">{numero(fila.cantidad_inv, 2)}</td>
      <td className="numero">{dinero(fila.precio_unitario)}</td>
      <td className="numero">{dinero(fila.valor_subtotal)}</td>
      <td className="numero">{dinero(fila.costo_unitario)}</td>
      <td className="numero">{dinero(fila.costo_total)}</td>
      <td className="numero">{porcentaje(fila.costo_porcentaje)}</td>
      <td className={`numero ${claseMargen(fila.margen)}`}>{dinero(fila.margen)}</td>
      <td className={`numero ${claseMargen(fila.margen_porcentaje)}`}>{porcentaje(fila.margen_porcentaje)}</td>
    </tr>
  );
}

export function VentasTat() {
  const hoy = fechaHoy();
  const [fechaInicio, setFechaInicio] = useState(hoy.slice(0, 8) + "01");
  const [fechaFin, setFechaFin] = useState(hoy);
  const [item, setItem] = useState("");
  const [cliente, setCliente] = useState("");
  const filtros: FiltrosTat = {
    fecha_inicio: fechaInicio,
    fecha_fin: fechaFin,
    item: item.trim() || undefined,
    cliente: cliente.trim() || undefined,
  };
  const [filtrosConsultados, setFiltrosConsultados] = useState<FiltrosTat>(filtros);
  const consulta = useVentasTat(filtrosConsultados);
  const datos = consulta.data;
  const itemsDelRango = datos?.items ?? [];
  const clientesDelRango = datos?.clientes ?? [];
  const facturasDistintas = datos ? new Set(datos.filas.map((fila) => fila.nro_documento)).size : 0;
  const hayFiltro = Boolean(filtrosConsultados.item || filtrosConsultados.cliente);
  const descripcionFiltro = [
    filtrosConsultados.item ? `Ítem: ${filtrosConsultados.item}` : null,
    filtrosConsultados.cliente ? `Cliente: ${filtrosConsultados.cliente}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const costoParcial = datos ? datos.lineas_con_costo > 0 && datos.lineas_con_costo < datos.lineas : false;
  const notaCosto = datos
    ? datos.lineas_con_costo === 0
      ? "Sin costo SIESA en el rango"
      : costoParcial
        ? `${numero(datos.lineas_con_costo)} de ${numero(datos.lineas)} líneas con costo`
        : undefined
    : undefined;
  const margenNegativo = datos?.total_margen !== null && datos?.total_margen !== undefined && Number(datos.total_margen) < 0;

  return (
    <div className="pila">
      <Tarjeta
        titulo="Ventas TAT"
        descripcion="Facturación de Agropecuaria por sucursal y cliente, valorada al costo promedio SIESA del día."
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
          <label className="filtros__campo filtros__campo--ancho">
            <span>Cliente</span>
            <input
              className="campo__control"
              type="search"
              list="ventas-tat-clientes"
              value={cliente}
              placeholder="Razón social, NIT o sucursal"
              autoComplete="off"
              onChange={(evento) => setCliente(evento.target.value)}
            />
            <datalist id="ventas-tat-clientes">
              {clientesDelRango.map((nombre) => (
                <option key={nombre} value={nombre} />
              ))}
            </datalist>
          </label>
          <div className="filtros__acciones">
            <button type="submit" className="boton boton--principal">Consultar</button>
          </div>
        </form>

        <div className="rejilla rejilla--indicadores ventas-tat__indicadores" aria-live="polite">
          <Indicador etiqueta="Cantidad total" valor={datos ? numero(datos.total_cantidad, 2) : SIN_DATO} />
          <Indicador etiqueta="Venta subtotal" valor={datos ? dinero(datos.total_subtotal) : SIN_DATO} tono="exito" />
          <Indicador
            etiqueta="Costo total"
            valor={datos ? dinero(datos.total_costo) : SIN_DATO}
            nota={notaCosto}
            tono={costoParcial ? "aviso" : undefined}
          />
          <Indicador
            etiqueta="Utilidad"
            valor={datos ? dinero(datos.total_margen) : SIN_DATO}
            nota={datos?.costo_porcentaje ? `Costo ${porcentaje(datos.costo_porcentaje)} de la venta` : undefined}
            tono={margenNegativo ? "peligro" : undefined}
          />
          <Indicador
            etiqueta="% utilidad"
            valor={datos ? porcentaje(datos.margen_porcentaje) : SIN_DATO}
            tono={margenNegativo ? "peligro" : undefined}
          />
        </div>
      </Tarjeta>

      <AvisoError error={consulta.error} />
      {consulta.isLoading ? (
        <Cargando texto="Consultando facturas TAT en SIESA; un mes completo puede tardar cerca de un minuto…" />
      ) : null}
      {datos ? (
        <Tarjeta
          titulo={`${numero(datos.filas.length)} líneas en ${numero(facturasDistintas)} facturas`}
          descripcion={descripcionFiltro || undefined}
          sinRelleno
        >
          {datos.filas.length === 0 ? (
            <Vacio
              titulo={hayFiltro ? "Ninguna línea coincide" : "No hay ventas en este rango"}
              detalle={
                hayFiltro
                  ? "Pruebe con el código del ítem, otra parte de la descripción o del nombre del cliente."
                  : "Ajuste las fechas para consultar otro período."
              }
            />
          ) : (
            <div className="tabla-envoltorio tabla-envoltorio--alta">
              <table className="tabla tabla--compacta tabla--ventas-tat">
                <thead>
                  <tr>
                    <th>Fecha</th>
                    <th>Documento</th>
                    <th>Sucursal</th>
                    <th>Cliente</th>
                    <th>Ítem</th>
                    <th className="numero">Cantidad</th>
                    <th className="numero">Precio unit.</th>
                    <th className="numero">Venta subtotal</th>
                    <th className="numero" title="Costo promedio unitario del movimiento, según SIESA para el día, el centro y el ítem">
                      Costo unit.
                    </th>
                    <th className="numero">Costo total</th>
                    <th className="numero">Costo %</th>
                    <th className="numero">Utilidad</th>
                    <th className="numero">% utilidad</th>
                  </tr>
                </thead>
                <tbody>
                  {datos.filas.map((fila, indice) => (
                    <FilaVenta key={`${fila.nro_documento}-${fila.tipo_comercial}-${indice}`} fila={fila} />
                  ))}
                </tbody>
                <tfoot>
                  <tr>
                    <th colSpan={5}>Total</th>
                    <th className="numero">{numero(datos.total_cantidad, 2)}</th>
                    <th />
                    <th className="numero">{dinero(datos.total_subtotal)}</th>
                    <th />
                    <th className="numero">{dinero(datos.total_costo)}</th>
                    <th className="numero">{porcentaje(datos.costo_porcentaje)}</th>
                    <th className={`numero ${claseMargen(datos.total_margen)}`}>{dinero(datos.total_margen)}</th>
                    <th className={`numero ${claseMargen(datos.margen_porcentaje)}`}>{porcentaje(datos.margen_porcentaje)}</th>
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
        </Tarjeta>
      ) : null}
    </div>
  );
}
