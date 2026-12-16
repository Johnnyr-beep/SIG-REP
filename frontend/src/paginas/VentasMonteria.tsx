import { useState } from "react";

import { useVentasMonteria } from "@/api/consultasMonteria";
import type { FiltrosMonteria } from "@/api/consultasMonteria";
import type { AgroMonteriaVenta } from "@/api/tipos";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { dinero, fechaHoy, numero, porcentaje } from "@/utilidades/formato";

/**
 * Ventas Montería: las facturas del centro 302, línea por línea, valoradas al
 * costo promedio SIESA del día. Es la misma lectura que Ventas TAT, que solo
 * cubre Planta: el CSV TAT de SIESA no trae Montería, así que esta pantalla
 * se alimenta del detalle de facturas de la compañía 3 filtrado al centro.
 */

const SIN_DATO = "—";

/** Rojo cuando la utilidad es negativa **o cero**: costo igual o mayor que la venta. */
function claseMargen(valor: string | null): string {
  if (valor === null) return "";
  return Number(valor) <= 0 ? "ventas-tat__negativo" : "";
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

function FilaVenta({ fila }: { fila: AgroMonteriaVenta }) {
  const nit = fila.nit_cliente ?? SIN_DATO;
  const cliente = fila.cliente ?? SIN_DATO;
  const item = fila.item ?? SIN_DATO;
  const porUnidad = fila.unidad_medida === "UND";
  const costoAlto = fila.margen !== null && Number(fila.margen) <= 0;
  return (
    <tr className={costoAlto ? "ventas-monteria__fila-costo-alto" : undefined}>
      <td>{fila.fecha_documento}</td>
      <td className="mono">{fila.nro_documento}</td>
      <td className="mono" title={nit}>{nit}</td>
      <td title={cliente}>{cliente}</td>
      <td title={item}>{item}</td>
      <td className="numero" title={porUnidad ? "Ítem vendido por unidad" : "Ítem vendido por kilo"}>
        {numero(fila.cantidad, 2)} <small className="ventas-monteria__unidad">{porUnidad ? "und" : "kg"}</small>
      </td>
      <td className="numero" title={porUnidad ? "Sin kilos: el peso que SIESA asigna a este ítem es nominal, no pesado" : undefined}>
        {fila.peso_kilo === null ? SIN_DATO : numero(fila.peso_kilo, 2)}
      </td>
      <td className="numero">{dinero(fila.precio_unitario)}</td>
      <td className="numero">{dinero(fila.valor_subtotal)}</td>
      <td className="numero ventas-monteria__iva" title={`Con IVA: ${dinero(fila.valor_neto)}`}>
        {Number(fila.impuesto) === 0 ? SIN_DATO : dinero(fila.impuesto)}
      </td>
      <td className="numero">{dinero(fila.costo_unitario)}</td>
      <td className="numero" title={costoAlto ? "SIESA reporta un costo igual o mayor que la venta" : undefined}>
        {dinero(fila.costo_total)}
      </td>
      <td className="numero">{porcentaje(fila.costo_porcentaje)}</td>
      <td className={`numero ${claseMargen(fila.margen)}`}>{dinero(fila.margen)}</td>
      <td className={`numero ${claseMargen(fila.margen_porcentaje)}`}>{porcentaje(fila.margen_porcentaje)}</td>
    </tr>
  );
}

export function VentasMonteria() {
  const hoy = fechaHoy();
  const [fechaInicio, setFechaInicio] = useState(hoy.slice(0, 8) + "01");
  const [fechaFin, setFechaFin] = useState(hoy);
  const [item, setItem] = useState("");
  const [cliente, setCliente] = useState("");
  const filtros: FiltrosMonteria = {
    fecha_inicio: fechaInicio,
    fecha_fin: fechaFin,
    item: item.trim() || undefined,
    cliente: cliente.trim() || undefined,
  };
  const [filtrosConsultados, setFiltrosConsultados] = useState<FiltrosMonteria>(filtros);
  const consulta = useVentasMonteria(filtrosConsultados);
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
  const lineasCostoAlto = datos ? datos.filas.filter((fila) => fila.margen !== null && Number(fila.margen) <= 0).length : 0;
  const notaCantidad = datos
    ? [
        Number(datos.total_kilos) > 0 ? `${numero(datos.total_kilos, 2)} kg pesados` : null,
        Number(datos.total_unidades) > 0 ? `${numero(datos.total_unidades, 0)} und` : null,
      ]
        .filter(Boolean)
        .join(" · ") || undefined
    : undefined;

  return (
    <div className="pila">
      <Tarjeta
        titulo="Ventas Montería"
        descripcion="Facturación del centro 302 Montería por cliente e ítem, sin IVA y valorada al costo promedio SIESA del día."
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
              list="ventas-monteria-items"
              value={item}
              placeholder="Código o descripción, p. ej. 2003 o canal"
              autoComplete="off"
              onChange={(evento) => setItem(evento.target.value)}
            />
            <datalist id="ventas-monteria-items">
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
              list="ventas-monteria-clientes"
              value={cliente}
              placeholder="Nombre o NIT"
              autoComplete="off"
              onChange={(evento) => setCliente(evento.target.value)}
            />
            <datalist id="ventas-monteria-clientes">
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
          <Indicador etiqueta="Cantidad total" valor={datos ? numero(datos.total_cantidad, 2) : SIN_DATO} nota={notaCantidad} />
          <Indicador
            etiqueta="Venta sin IVA"
            valor={datos ? dinero(datos.total_subtotal) : SIN_DATO}
            nota={datos && Number(datos.total_impuesto) !== 0 ? `IVA ${dinero(datos.total_impuesto)} · con IVA ${dinero(datos.total_neto)}` : undefined}
            tono="exito"
          />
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
            nota={lineasCostoAlto > 0 ? `${numero(lineasCostoAlto)} líneas con costo ≥ venta` : undefined}
            tono={margenNegativo ? "peligro" : lineasCostoAlto > 0 ? "aviso" : undefined}
          />
        </div>
      </Tarjeta>

      <AvisoError error={consulta.error} />
      {consulta.isLoading ? <Cargando texto="Consultando facturas de Montería en SIESA…" /> : null}
      {datos?.respaldo_local ? (
        <p className="aviso aviso--advertencia" role="status">
          SIESA no está disponible. Se muestran datos guardados previamente; su fecha de actualización no está disponible.
        </p>
      ) : null}
      {datos ? (
        <Tarjeta
          titulo={`${numero(datos.filas.length)} líneas en ${numero(facturasDistintas)} facturas`}
          descripcion={descripcionFiltro || undefined}
          sinRelleno
        >
          {datos.filas.length === 0 ? (
            <Vacio
              titulo={hayFiltro ? "Ninguna línea coincide" : "No hay ventas de Montería en este rango"}
              detalle={
                hayFiltro
                  ? "Pruebe con el código del ítem, otra parte de la descripción o del nombre del cliente."
                  : "Ajuste las fechas para consultar otro período."
              }
            />
          ) : (
            <div className="tabla-envoltorio tabla-envoltorio--alta">
              <table className="tabla tabla--compacta tabla--ventas-tat tabla--ventas-monteria">
                <thead>
                  <tr>
                    <th>Fecha</th>
                    <th>Documento</th>
                    <th>NIT</th>
                    <th>Cliente</th>
                    <th>Ítem</th>
                    <th className="numero" title="En kilos o en unidades, según cómo venda el negocio cada ítem (Parametrización → Ítems por unidad)">Cantidad</th>
                    <th className="numero" title="Solo ítems vendidos por kilo; los ítems por unidad no suman kilos">Kilos</th>
                    <th className="numero" title="Venta sin IVA dividida por la cantidad">Precio unit.</th>
                    <th className="numero" title="Valor de la factura descontado el IVA del ítem, según la tarifa que SIESA reportó ese día">Venta sin IVA</th>
                    <th className="numero" title="IVA del ítem; «—» cuando no grava">IVA</th>
                    <th className="numero" title="Costo promedio unitario del movimiento, según SIESA para el día, el centro 302 y el ítem">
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
                    <FilaVenta key={`${fila.nro_documento}-${fila.referencia}-${indice}`} fila={fila} />
                  ))}
                </tbody>
                <tfoot>
                  <tr>
                    <th colSpan={5}>Total</th>
                    <th className="numero" title="Kilos y unidades sumados; el detalle va en la tarjeta de arriba">{numero(datos.total_cantidad, 2)}</th>
                    <th className="numero">{numero(datos.total_kilos, 2)}</th>
                    <th />
                    <th className="numero">{dinero(datos.total_subtotal)}</th>
                    <th className="numero ventas-monteria__iva">{Number(datos.total_impuesto) === 0 ? SIN_DATO : dinero(datos.total_impuesto)}</th>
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
