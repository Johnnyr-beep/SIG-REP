import { Fragment, useMemo, useState } from "react";

import { useCostosMargenAgro } from "@/api/consultasAgro";
import type { FilaCostoAgro, FotoCostosAgro } from "@/api/tiposAgro";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { BarraFiltrosAgro, filtrosAgroDe, useFiltros } from "@/componentes/filtros";
import { Indicador } from "@/componentes/indicadores";
import { dinero, fecha, fechaHora, porcentaje } from "@/utilidades/formato";

function normalizar(texto: string): string {
  return texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es");
}

type Disponibilidad = "todos" | "con-costo" | "sin-costo" | "con-alerta";

/**
 * Columnas de la tabla, en el orden que pidió el negocio: cantidad, unitarios,
 * totales y porcentajes. Las tres de inventario solo aparecen en las filas de
 * producto y cuando hay una foto de costos: fuera de ahí no hay dato que
 * mostrar y una columna de guiones solo estorba.
 */
function Encabezados({ producto, inventario }: { producto: boolean; inventario: boolean }) {
  return (
    <tr>
      <th scope="col">{producto ? "Producto" : "Descripción"}</th>
      <th scope="col" className="numero">Kilos</th>
      <th scope="col" className="numero" title="Costo de facturación ÷ kilos">Costo kilo</th>
      <th scope="col" className="numero" title="Venta ÷ kilos">Venta kilo</th>
      <th scope="col" className="numero" title="Costo asignado por SIESA al facturar (TotalCosto de la t470)">
        Costo total
      </th>
      <th scope="col" className="numero">Venta total</th>
      <th scope="col" className="numero" title="Venta − Costo">Margen</th>
      <th scope="col" className="numero" title="Costo ÷ Venta">Costo %</th>
      <th scope="col" className="numero" title="(Venta − Costo) ÷ Venta">Margen %</th>
      {inventario ? (
        <>
          <th
            scope="col"
            className="numero"
            title="Costo promedio del inventario en SIESA (detalle-item), por kilo, a la fecha de la foto"
          >
            Inv. $/kg
          </th>
          <th scope="col" className="numero" title="Precio de la lista configurada, por kilo, sin impuestos">
            Lista $/kg
          </th>
          <th
            scope="col"
            className="numero"
            title="(Costo inventario − Costo facturación) ÷ Costo facturación. Con marca cuando supera el umbral."
          >
            Dif. costo
          </th>
        </>
      ) : null}
    </tr>
  );
}

function Celdas({ fila, inventario }: { fila: FilaCostoAgro; inventario: boolean }) {
  return (
    <>
      <td className="numero">{fila.kilos}</td>
      <td className="numero">{fila.costo_por_kilo == null ? "—" : dinero(fila.costo_por_kilo)}</td>
      <td className="numero">{fila.venta_por_kilo == null ? "—" : dinero(fila.venta_por_kilo)}</td>
      <td className="numero">{fila.costo == null ? "—" : dinero(fila.costo)}</td>
      <td className="numero">{dinero(fila.venta)}</td>
      <td className="numero">{fila.margen_valor == null ? "—" : dinero(fila.margen_valor)}</td>
      <td className="numero">{fila.costo_porcentaje == null ? "—" : porcentaje(fila.costo_porcentaje)}</td>
      <td className="numero">{fila.margen_porcentaje == null ? "—" : porcentaje(fila.margen_porcentaje)}</td>
      {inventario ? (
        <>
          <td className="numero">
            {fila.costo_inventario_kilo == null ? "—" : dinero(fila.costo_inventario_kilo)}
          </td>
          <td className="numero">{fila.precio_lista_kilo == null ? "—" : dinero(fila.precio_lista_kilo)}</td>
          <td className={`numero${fila.alerta_costo ? " costos-agro__alerta" : ""}`}>
            {fila.diferencia_costo == null ? (
              "—"
            ) : (
              <>
                {fila.alerta_costo ? (
                  <span
                    className="costos-agro__marca"
                    role="img"
                    aria-label="Diferencia por encima del umbral"
                    title="Revisar el costo de este producto en SIESA"
                  >
                    !
                  </span>
                ) : null}
                {fila.diferencia_costo.trim().startsWith("-") ? "" : "+"}
                {porcentaje(fila.diferencia_costo)}
              </>
            )}
          </td>
        </>
      ) : null}
    </>
  );
}

function TablaCostosAgro({
  titulo,
  filas,
  productos = false,
  inventario = false,
}: {
  titulo: string;
  filas: FilaCostoAgro[];
  productos?: boolean;
  /** Hay foto de costos: las filas de producto llevan las columnas de inventario. */
  inventario?: boolean;
}) {
  const [busqueda, setBusqueda] = useState("");
  const [disponibilidad, setDisponibilidad] = useState<Disponibilidad>("todos");
  const [expandida, setExpandida] = useState<string | null>(null);
  const esCategoria = titulo === "Costo por categoría";
  const patron = normalizar(busqueda.trim());
  // La fila de detalle abarca las columnas de ESTA tabla: la de categorías
  // nunca lleva las de inventario, que solo van en las filas de producto.
  const columnas = 9 + (productos && inventario ? 3 : 0);

  const visibles = useMemo(
    () => filas.filter((fila) => {
      const coincide = !patron || normalizar(`${fila.clave} ${fila.nombre}`).includes(patron);
      const coincideCosto =
        disponibilidad === "todos" ||
        (disponibilidad === "con-costo" && fila.costo != null) ||
        (disponibilidad === "sin-costo" && fila.costo == null) ||
        (disponibilidad === "con-alerta" && fila.alerta_costo);
      return coincide && coincideCosto;
    }),
    [filas, patron, disponibilidad],
  );

  return (
    <Tarjeta titulo={titulo} sinRelleno>
      {filas.length === 0 ? (
        <Vacio titulo="Sin costos en el corte" detalle="No hay líneas con costo en los filtros seleccionados." />
      ) : (
        <>
          {productos ? (
            <section className="filtros" aria-label="Buscar y filtrar productos">
              <label className="filtros__campo">
                <span>Buscar producto</span>
                <input
                  className="campo__control"
                  type="search"
                  placeholder="Referencia o nombre…"
                  value={busqueda}
                  onChange={(evento) => setBusqueda(evento.target.value)}
                />
              </label>
              <label className="filtros__campo">
                <span>Disponibilidad de costo</span>
                <select
                  className="campo__control"
                  value={disponibilidad}
                  onChange={(evento) => setDisponibilidad(evento.target.value as Disponibilidad)}
                >
                  <option value="todos">Todos los productos</option>
                  <option value="con-costo">Con costo</option>
                  <option value="sin-costo">Sin costo</option>
                  {inventario ? <option value="con-alerta">Con diferencia de costo</option> : null}
                </select>
              </label>
              <span className="tenue" role="status">
                {visibles.length} de {filas.length} productos
              </span>
            </section>
          ) : (
            <section className="filtros" aria-label={`Buscar ${titulo}`}>
              <label className="filtros__campo">
                <span>Buscar</span>
                <input
                  className="campo__control"
                  type="search"
                  placeholder="Código o nombre…"
                  value={busqueda}
                  onChange={(evento) => setBusqueda(evento.target.value)}
                />
              </label>
            </section>
          )}

          {visibles.length === 0 ? (
            <Vacio titulo="Sin resultados" detalle="Cambia la búsqueda o el filtro de costo." />
          ) : (
            <div className="tabla-envoltorio">
              <table className={`tabla tabla--costos${productos && inventario ? " tabla--costos-inventario" : ""}`}>
                <thead>
                  <Encabezados producto={productos} inventario={productos && inventario} />
                </thead>
                <tbody>
                  {visibles.map((fila) => {
                    const abierta = expandida === fila.clave;
                    return (
                      <Fragment key={fila.clave}>
                        <tr>
                          <th scope="row">
                            {esCategoria ? (
                              <button
                                type="button"
                                className="matriz-categorias__toggle"
                                aria-expanded={abierta}
                                onClick={() => setExpandida(abierta ? null : fila.clave)}
                              >
                                <span aria-hidden="true">{abierta ? "▾" : "▸"}</span>
                                {fila.nombre}
                              </button>
                            ) : fila.nombre}
                          </th>
                          <Celdas fila={fila} inventario={productos && inventario} />
                        </tr>
                        {esCategoria && abierta ? (
                          <tr className="matriz-categorias__detalle">
                            <td colSpan={columnas}>
                              {(fila.productos?.length ?? 0) === 0 ? (
                                <Vacio titulo="Sin productos en esta categoría" />
                              ) : (
                                <div className="tabla-envoltorio matriz-categorias__detalle-tabla">
                                  <table className={`tabla tabla--costos${inventario ? " tabla--costos-inventario" : ""}`}>
                                    <thead>
                                      <Encabezados producto inventario={inventario} />
                                    </thead>
                                    <tbody>
                                      {fila.productos.map((producto) => (
                                        <tr key={producto.clave}>
                                          <th scope="row">{producto.nombre}</th>
                                          <Celdas fila={producto} inventario={inventario} />
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </div>
                              )}
                            </td>
                          </tr>
                        ) : null}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </Tarjeta>
  );
}

function descripcionFoto(foto: FotoCostosAgro): string {
  const bodegas = Object.entries(foto.bodegas)
    .map(([co, bodega]) => `${co} → ${bodega}`)
    .join(", ");
  const cuando = foto.capturado_en ? ` (capturada ${fechaHora(foto.capturado_en)})` : "";
  return (
    `Costo de inventario SIESA: foto del ${fecha(foto.fecha)}${cuando}; ` +
    `bodega preferida por centro ${bodegas}, lista ${foto.lista}. ` +
    `${foto.productos_con_costo} productos con costo, ${foto.productos_sin_costo} sin costo en ninguna bodega. ` +
    `Se marca la diferencia mayor que ${porcentaje(foto.umbral_alerta)} frente al costo de facturación.`
  );
}

export function CostosMargenAgro() {
  const control = useFiltros();
  const filtros = useMemo(() => filtrosAgroDe(control.filtros), [control.filtros]);
  const { data, isLoading, error } = useCostosMargenAgro(filtros);
  const foto = data?.costo_inventario ?? null;

  return (
    <div className="pila">
      <BarraFiltrosAgro control={control} mostrar={{ rango: true, centro: true }} />
      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Calculando costos y margen…" /> : null}

      {data ? (
        <>
          <Tarjeta
            titulo="Costos y margen"
            descripcion={`Venta sin impuesto, costo de facturación y margen acumulados al ${data.fecha_corte}.`}
            sinRelleno
          >
            <div className="rejilla rejilla--indicadores">
              <Indicador etiqueta="Venta" valor={dinero(data.consolidado.venta)} tono="exito" />
              <Indicador
                etiqueta="Costo"
                valor={data.consolidado.costo == null ? "—" : dinero(data.consolidado.costo)}
                tono="aviso"
              />
              <Indicador etiqueta="Impuesto" valor={dinero(data.consolidado.impuesto)} tono="peligro" />
              <Indicador
                etiqueta="Margen"
                valor={data.consolidado.margen_porcentaje == null ? "—" : porcentaje(data.consolidado.margen_porcentaje)}
                nota={data.consolidado.margen_valor == null ? undefined : dinero(data.consolidado.margen_valor)}
                tono={data.consolidado.margen_porcentaje?.trim().startsWith("-") ? "peligro" : "exito"}
              />
            </div>
          </Tarjeta>

          <p className="tenue costos-agro__foto" role="note">
            {foto
              ? descripcionFoto(foto)
              : "Sin foto de costos de inventario todavía: se toma al terminar cada ingesta o desde la pantalla de Ingesta."}
          </p>

          <TablaCostosAgro titulo="Costo por centro de operación" filas={data.centros} />
          <TablaCostosAgro titulo="Costo por categoría" filas={data.categorias} inventario={foto != null} />
          <TablaCostosAgro titulo="Costo por producto" filas={data.productos} productos inventario={foto != null} />
        </>
      ) : null}
    </div>
  );
}
