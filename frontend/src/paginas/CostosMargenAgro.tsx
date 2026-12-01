import { Fragment, useMemo, useState } from "react";

import { useCostosMargenAgro } from "@/api/consultasAgro";
import type { FilaCostoAgro } from "@/api/tiposAgro";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { BarraFiltrosAgro, filtrosAgroDe, useFiltros } from "@/componentes/filtros";
import { Indicador } from "@/componentes/indicadores";
import { dinero, fecha, porcentaje } from "@/utilidades/formato";

function normalizar(texto: string): string {
  return texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es");
}

type Disponibilidad = "todos" | "con-costo" | "sin-costo";

/**
 * Columnas de la tabla, en el orden que pidió el negocio: cantidad, unitarios,
 * totales y porcentajes. «Último costo» es el del último ingreso real del
 * producto al inventario (kardex de SIESA, sin traslados entre bodegas) y solo
 * va en las filas de producto: un centro o una categoría no tienen un último
 * ingreso.
 */
function Encabezados({ producto }: { producto: boolean }) {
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
      {producto ? (
        <th
          scope="col"
          className="numero"
          title="Costo unitario del último ingreso real del producto al inventario en SIESA (entrada, no traslado). La fecha del ingreso aparece al pasar el cursor por la cifra."
        >
          Último costo
        </th>
      ) : null}
    </tr>
  );
}

function Celdas({ fila, producto }: { fila: FilaCostoAgro; producto: boolean }) {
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
      {producto ? (
        <td
          className="numero"
          title={fila.ultimo_costo_fecha ? `Ingresó el ${fecha(fila.ultimo_costo_fecha)}` : undefined}
        >
          {fila.ultimo_costo_kilo == null ? "—" : dinero(fila.ultimo_costo_kilo)}
        </td>
      ) : null}
    </>
  );
}

function TablaCostosAgro({
  titulo,
  filas,
  productos = false,
}: {
  titulo: string;
  filas: FilaCostoAgro[];
  productos?: boolean;
}) {
  const [busqueda, setBusqueda] = useState("");
  const [disponibilidad, setDisponibilidad] = useState<Disponibilidad>("todos");
  const [expandida, setExpandida] = useState<string | null>(null);
  const esCategoria = titulo === "Costo por categoría";
  const patron = normalizar(busqueda.trim());
  // La fila de detalle abarca las columnas de ESTA tabla; las de producto
  // llevan una más (último costo).
  const columnas = productos ? 10 : 9;

  const visibles = useMemo(
    () => filas.filter((fila) => {
      const coincide = !patron || normalizar(`${fila.clave} ${fila.nombre}`).includes(patron);
      const coincideCosto =
        disponibilidad === "todos" ||
        (disponibilidad === "con-costo" && fila.costo != null) ||
        (disponibilidad === "sin-costo" && fila.costo == null);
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
              <table className={`tabla tabla--costos${productos ? " tabla--costos-inventario" : ""}`}>
                <thead>
                  <Encabezados producto={productos} />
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
                          <Celdas fila={fila} producto={productos} />
                        </tr>
                        {esCategoria && abierta ? (
                          <tr className="matriz-categorias__detalle">
                            <td colSpan={columnas}>
                              {(fila.productos?.length ?? 0) === 0 ? (
                                <Vacio titulo="Sin productos en esta categoría" />
                              ) : (
                                <div className="tabla-envoltorio matriz-categorias__detalle-tabla">
                                  <table className="tabla tabla--costos tabla--costos-inventario">
                                    <thead>
                                      <Encabezados producto />
                                    </thead>
                                    <tbody>
                                      {fila.productos.map((producto) => (
                                        <tr key={producto.clave}>
                                          <th scope="row">{producto.nombre}</th>
                                          <Celdas fila={producto} producto />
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

export function CostosMargenAgro() {
  const control = useFiltros();
  const filtros = useMemo(() => filtrosAgroDe(control.filtros), [control.filtros]);
  const { data, isLoading, error } = useCostosMargenAgro(filtros);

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
            «Último costo» es el costo unitario del último ingreso real de cada producto al inventario
            según el kardex de SIESA (entradas de inventario; los traslados entre bodegas no cuentan),
            en cualquier bodega del centro. Se actualiza al terminar cada ingesta y desde la pantalla de
            Ingesta; la fecha del ingreso aparece al pasar el cursor por la cifra.
          </p>

          <TablaCostosAgro titulo="Costo por centro de operación" filas={data.centros} />
          <TablaCostosAgro titulo="Costo por categoría" filas={data.categorias} />
          <TablaCostosAgro titulo="Costo por producto" filas={data.productos} productos />
        </>
      ) : null}
    </div>
  );
}
