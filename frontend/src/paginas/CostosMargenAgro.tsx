import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useCostosMargenAgro } from "@/api/consultasAgro";
import type { FilaCostoAgro } from "@/api/tiposAgro";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { BarraFiltrosAgro, filtrosAgroDe, useFiltros } from "@/componentes/filtros";
import { Indicador } from "@/componentes/indicadores";
import { dinero, fecha, numero, porcentaje } from "@/utilidades/formato";

function normalizar(texto: string): string {
  return texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es");
}

type Disponibilidad = "todos" | "con-costo" | "sin-costo";

/** Columnas por las que se puede ordenar; el nombre va aparte (alfabético). */
type ClaveOrden =
  | "nombre"
  | "kilos"
  | "costo_por_kilo"
  | "venta_por_kilo"
  | "costo"
  | "venta"
  | "margen_valor"
  | "costo_porcentaje"
  | "margen_porcentaje"
  | "ultimo_costo_kilo";

interface Orden {
  clave: ClaveOrden;
  descendente: boolean;
}

const ORDEN_INICIAL: Orden = { clave: "venta", descendente: true };

/**
 * Ordena por la columna elegida. Los importes viajan como cadena decimal y se
 * comparan como número; «—» (null) va siempre al final, se ordene como se
 * ordene, para que una fila sin costo no encabece un ranking de costos.
 */
function ordenar(filas: FilaCostoAgro[], orden: Orden): FilaCostoAgro[] {
  const signo = orden.descendente ? -1 : 1;
  return [...filas].sort((a, b) => {
    if (orden.clave === "nombre") {
      return signo * a.nombre.localeCompare(b.nombre, "es");
    }
    const va = a[orden.clave];
    const vb = b[orden.clave];
    if (va == null && vb == null) return 0;
    if (va == null) return 1;
    if (vb == null) return -1;
    return signo * (Number(va) - Number(vb));
  });
}

function EncabezadoOrdenable({
  clave,
  orden,
  alOrdenar,
  titulo,
  children,
  numero = true,
}: {
  clave: ClaveOrden;
  orden: Orden;
  alOrdenar: (clave: ClaveOrden) => void;
  titulo?: string;
  children: string;
  numero?: boolean;
}) {
  const activo = orden.clave === clave;
  return (
    <th
      scope="col"
      className={numero ? "numero" : undefined}
      aria-sort={activo ? (orden.descendente ? "descending" : "ascending") : "none"}
    >
      <button
        type="button"
        className={`tabla__ordenar${activo ? " tabla__ordenar--activo" : ""}`}
        title={titulo ? `${titulo}. Clic para ordenar.` : "Clic para ordenar"}
        onClick={() => alOrdenar(clave)}
      >
        {children}
        <span className="tabla__flecha" aria-hidden="true">
          {activo ? (orden.descendente ? "▼" : "▲") : "⇅"}
        </span>
      </button>
    </th>
  );
}

/**
 * Columnas de la tabla, en el orden que pidió el negocio: cantidad, unitarios,
 * totales y porcentajes. «Último costo» es el del último ingreso real del
 * producto al inventario (kardex de SIESA, sin traslados entre bodegas) y solo
 * va en las filas de producto: un centro o una categoría no tienen un último
 * ingreso. Cada encabezado ordena la tabla; el primer clic va de mayor a
 * menor y el segundo invierte.
 */
function Encabezados({
  producto,
  orden,
  alOrdenar,
}: {
  producto: boolean;
  orden: Orden;
  alOrdenar: (clave: ClaveOrden) => void;
}) {
  const comun = { orden, alOrdenar };
  return (
    <tr>
      <EncabezadoOrdenable clave="nombre" numero={false} {...comun}>
        {producto ? "Producto" : "Descripción"}
      </EncabezadoOrdenable>
      <EncabezadoOrdenable clave="kilos" titulo="Kilos vendidos. Los ítems vendidos por unidad (Parametrización → Ítems por unidad) muestran unidades y no suman kilos" {...comun}>Kilos</EncabezadoOrdenable>
      <EncabezadoOrdenable clave="costo_por_kilo" titulo="Costo de facturación ÷ kilos" {...comun}>
        Costo kilo
      </EncabezadoOrdenable>
      <EncabezadoOrdenable clave="venta_por_kilo" titulo="Venta ÷ kilos" {...comun}>
        Venta kilo
      </EncabezadoOrdenable>
      <EncabezadoOrdenable
        clave="costo"
        titulo="Costo asignado por SIESA al facturar (TotalCosto de la t470)"
        {...comun}
      >
        Costo total
      </EncabezadoOrdenable>
      <EncabezadoOrdenable clave="venta" {...comun}>Venta total</EncabezadoOrdenable>
      <EncabezadoOrdenable clave="margen_valor" titulo="Venta − Costo" {...comun}>
        Margen
      </EncabezadoOrdenable>
      <EncabezadoOrdenable clave="costo_porcentaje" titulo="Costo ÷ Venta" {...comun}>
        Costo %
      </EncabezadoOrdenable>
      <EncabezadoOrdenable clave="margen_porcentaje" titulo="(Venta − Costo) ÷ Venta" {...comun}>
        Margen %
      </EncabezadoOrdenable>
      {producto ? (
        <EncabezadoOrdenable
          clave="ultimo_costo_kilo"
          titulo="Costo unitario del último ingreso real del producto al inventario en SIESA (entrada, no traslado). La fecha del ingreso aparece al pasar el cursor por la cifra"
          {...comun}
        >
          Último costo
        </EncabezadoOrdenable>
      ) : null}
    </tr>
  );
}

function Celdas({ fila, producto }: { fila: FilaCostoAgro; producto: boolean }) {
  const porUnidad = fila.unidad_medida === "UND";
  // En un ítem vendido por unidad las cifras «por kilo» son por unidad: se
  // sufijan para que no se lean como un kilo que no existe.
  const porMedida = (valor: string | null) =>
    valor == null ? "—" : porUnidad ? `${dinero(valor)} /und` : dinero(valor);
  return (
    <>
      <td
        className="numero"
        title={porUnidad ? "Vendido por unidad: la cifra son unidades, no kilos" : undefined}
      >
        {porUnidad ? `${numero(fila.cantidad)} und` : fila.kilos}
      </td>
      <td className="numero">{porMedida(fila.costo_por_kilo)}</td>
      <td className="numero">{porMedida(fila.venta_por_kilo)}</td>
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
          {porMedida(fila.ultimo_costo_kilo)}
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
  // `?producto=` llega desde Inteligencia gerencial con el producto a revisar:
  // la tabla de productos arranca buscándolo y se trae a la vista.
  const [parametros] = useSearchParams();
  const productoPedido = productos ? (parametros.get("producto") ?? "") : "";
  const [busqueda, setBusqueda] = useState(productoPedido);
  const [disponibilidad, setDisponibilidad] = useState<Disponibilidad>("todos");
  const [expandida, setExpandida] = useState<string | null>(null);
  const [orden, setOrden] = useState<Orden>(ORDEN_INICIAL);
  const esCategoria = titulo === "Costo por categoría";
  const ancla = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!productoPedido) return;
    setBusqueda(productoPedido);
    ancla.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [productoPedido]);
  const patron = normalizar(busqueda.trim());
  // La fila de detalle abarca las columnas de ESTA tabla; las de producto
  // llevan una más (último costo).
  const columnas = productos ? 10 : 9;

  function alOrdenar(clave: ClaveOrden) {
    setOrden((actual) =>
      actual.clave === clave
        ? { clave, descendente: !actual.descendente }
        : // El nombre arranca alfabético (A→Z); las cifras, de mayor a menor.
          { clave, descendente: clave !== "nombre" },
    );
  }

  const visibles = useMemo(
    () =>
      ordenar(
        filas.filter((fila) => {
          const coincide = !patron || normalizar(`${fila.clave} ${fila.nombre}`).includes(patron);
          const coincideCosto =
            disponibilidad === "todos" ||
            (disponibilidad === "con-costo" && fila.costo != null) ||
            (disponibilidad === "sin-costo" && fila.costo == null);
          return coincide && coincideCosto;
        }),
        orden,
      ),
    [filas, patron, disponibilidad, orden],
  );

  return (
    <div ref={ancla} style={{ scrollMarginTop: "var(--espacio-5)" }}>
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
                  <Encabezados producto={productos} orden={orden} alOrdenar={alOrdenar} />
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
                                <ProductosDeCategoria productos={fila.productos} />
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
    </div>
  );
}

/** Tabla anidada de una categoría, con su propio orden (mayor a menor por venta). */
function ProductosDeCategoria({ productos }: { productos: FilaCostoAgro[] }) {
  const [orden, setOrden] = useState<Orden>(ORDEN_INICIAL);
  const ordenados = useMemo(() => ordenar(productos, orden), [productos, orden]);

  function alOrdenar(clave: ClaveOrden) {
    setOrden((actual) =>
      actual.clave === clave
        ? { clave, descendente: !actual.descendente }
        : { clave, descendente: clave !== "nombre" },
    );
  }

  return (
    <div className="tabla-envoltorio matriz-categorias__detalle-tabla">
      <table className="tabla tabla--costos tabla--costos-inventario">
        <thead>
          <Encabezados producto orden={orden} alOrdenar={alOrdenar} />
        </thead>
        <tbody>
          {ordenados.map((producto) => (
            <tr key={producto.clave}>
              <th scope="row">{producto.nombre}</th>
              <Celdas fila={producto} producto />
            </tr>
          ))}
        </tbody>
      </table>
    </div>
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
