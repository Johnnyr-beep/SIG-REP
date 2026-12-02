import { useMemo, useState } from "react";

import { useInventarioPdv } from "@/api/consultas";
import type { FilaInventarioPdv } from "@/api/tipos";
import { AvisoError, Cargando, Distintivo, Tarjeta, Vacio } from "@/componentes/comunes";
import { dinero, fecha, fechaHora, numero } from "@/utilidades/formato";

const FILAS_POR_PAGINA = 50;
const DIAS_SIN_ROTACION = 10;
const CANTIDADES_VISIBLES = [
  "existencia",
  "salida_sin_confirmar",
  "existencia_actual",
  "disponible",
] as const;
type ColumnaCantidad = (typeof CANTIDADES_VISIBLES)[number];

const TITULOS_CANTIDAD: Record<ColumnaCantidad, string> = {
  existencia:
    "Existencia al último cierre acumulado en SIESA, sumada entre las bodegas del punto. Es la base del costo promedio",
  salida_sin_confirmar:
    "Salidas (ventas) de los días que SIESA todavía no acumuló; la existencia actual las descuenta",
  existencia_actual:
    "Existencia real a la hora de la foto: existencia acumulada − salida sin confirmar. La misma «Existencia actual» de la pantalla de SIESA; puede ser negativa",
  disponible: "Cantidad disponible según SIESA",
};

type ClaveOrden =
  | "existencia"
  | "existencia_actual"
  | "producto"
  | "referencia"
  | "costo_promedio_instalacion"
  | "ultimo_costo_unitario";

interface Orden {
  clave: ClaveOrden;
  descendente: boolean;
}

/**
 * Ordena las filas por la columna elegida. Las cifras se comparan como número
 * y los vacíos van siempre al final; los textos, con el orden del idioma.
 */
function ordenar(filas: FilaInventarioPdv[], orden: Orden | null): FilaInventarioPdv[] {
  if (!orden) return filas;
  const signo = orden.descendente ? -1 : 1;
  return [...filas].sort((a, b) => {
    const va = a[orden.clave];
    const vb = b[orden.clave];
    if (va == null && vb == null) return 0;
    if (va == null) return 1;
    if (vb == null) return -1;
    if (orden.clave === "producto" || orden.clave === "referencia") {
      return signo * String(va).localeCompare(String(vb), "es", { numeric: true });
    }
    return signo * (Number(va) - Number(vb));
  });
}

function EncabezadoOrdenable({
  clave,
  orden,
  alOrdenar,
  children,
  numero: esNumero = false,
  titulo,
}: {
  clave: ClaveOrden;
  orden: Orden | null;
  alOrdenar: (clave: ClaveOrden) => void;
  children: string;
  numero?: boolean;
  titulo?: string;
}) {
  const activo = orden?.clave === clave;
  return (
    <th
      scope="col"
      className={esNumero ? "numero" : undefined}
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
const ATRIBUTOS_OCULTOS = new Set(["fechaultentrada", "fechaultsalida"]);

type EstadoRotacion = {
  etiqueta: string;
  tono: "neutro" | "exito" | "aviso" | "peligro";
};

function normalizarColumna(valor: string): string {
  return valor.replace(/[^a-z0-9]/gi, "").toLocaleLowerCase();
}

function fechaUltimaSalida(fila: FilaInventarioPdv): Date | null {
  const valor = Object.entries(fila.datos).find(
    ([columna]) => normalizarColumna(columna) === "fechaultsalida",
  )?.[1];
  const coincidencia = valor?.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!coincidencia) return null;

  const [, anio, mes, dia] = coincidencia;
  return new Date(Date.UTC(Number(anio), Number(mes) - 1, Number(dia)));
}

function estadoRotacion(fila: FilaInventarioPdv): EstadoRotacion {
  const cantidad = Number(fila.existencia_actual ?? fila.existencia ?? fila.disponible);
  if (!Number.isFinite(cantidad)) return { etiqueta: "Sin dato", tono: "neutro" };
  if (cantidad <= 0) return { etiqueta: "Sin existencia", tono: "neutro" };

  const ultimaSalida = fechaUltimaSalida(fila);
  if (!ultimaSalida) return { etiqueta: "Sin fecha de salida", tono: "aviso" };

  const ahora = new Date();
  const hoy = Date.UTC(ahora.getFullYear(), ahora.getMonth(), ahora.getDate());
  const diasSinSalida = Math.max(0, Math.floor((hoy - ultimaSalida.getTime()) / 86_400_000));
  if (diasSinSalida >= DIAS_SIN_ROTACION) {
    return { etiqueta: `Sin rotación · ${diasSinSalida} d`, tono: "peligro" };
  }
  return { etiqueta: `Con movimiento · ${diasSinSalida} d`, tono: "exito" };
}

function normalizarBusqueda(valor: string): string {
  return valor.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase();
}

function etiquetaColumna(valor: string): string {
  const etiquetas: Record<string, string> = {
    existencia: "Existencia acumulada",
    salida_sin_confirmar: "Salida sin confirmar",
    existencia_actual: "Existencia actual",
    disponible: "Disponible",
    comprometida: "Comprometida",
    pendiente_entrada: "Pendiente de entrada",
    pendiente_salida: "Pendiente de salida",
  };
  return etiquetas[valor] ?? valor.replace(/[_-]+/g, " ").trim();
}

function textoFila(fila: FilaInventarioPdv): string {
  return [
    fila.compania,
    fila.punto_venta,
    fila.codigo_producto,
    fila.referencia,
    fila.unidad,
    fila.existencia,
    fila.existencia_actual,
    fila.disponible,
    ...Object.entries(fila.datos)
      .filter(([columna]) => !ATRIBUTOS_OCULTOS.has(normalizarColumna(columna)))
      .map(([, valor]) => valor),
  ]
    .filter((valor): valor is string | number => valor !== null && valor !== undefined)
    .join(" ");
}

export function InventarioPdv() {
  const consulta = useInventarioPdv();
  const [compania, setCompania] = useState("");
  const [puntoVenta, setPuntoVenta] = useState("");
  const [producto, setProducto] = useState("");
  const [busqueda, setBusqueda] = useState("");
  const [pagina, setPagina] = useState(1);
  const [orden, setOrden] = useState<Orden | null>(null);

  const filas = consulta.data?.filas ?? [];
  const columnasCantidad = useMemo(
    () =>
      (consulta.data?.columnas ?? []).filter((columna): columna is ColumnaCantidad =>
        (CANTIDADES_VISIBLES as readonly string[]).includes(columna),
      ),
    [consulta.data?.columnas],
  );
  const columnasAtributos = useMemo(
    () =>
      (consulta.data?.columnas ?? []).filter(
        (columna) =>
          !ATRIBUTOS_OCULTOS.has(normalizarColumna(columna)) &&
          ![
            "referencia",
            "codigo_producto",
            "producto",
            "unidad",
            "existencia",
            "salida_sin_confirmar",
            "existencia_actual",
            "disponible",
            "comprometida",
            "pendiente_entrada",
            "pendiente_salida",
          ].includes(columna) && !/^(id_?)?tpv$/i.test(columna.replace(/[_ -]/g, "")),
      ),
    [consulta.data?.columnas],
  );
  const companias = useMemo(
    () =>
      [...new Set(filas.flatMap((fila) => (fila.compania === null ? [] : [fila.compania])))].sort(
        (a, b) => a - b,
      ),
    [filas],
  );
  const puntosVenta = useMemo(
    () =>
      [...new Set(
        filas
          .filter((fila) => !compania || fila.compania === Number(compania))
          .flatMap((fila) => (fila.punto_venta ? [fila.punto_venta] : [])),
      )].sort((a, b) => a.localeCompare(b)),
    [compania, filas],
  );
  const filasFiltradas = useMemo(() => {
    const termino = normalizarBusqueda(busqueda.trim());
    const terminoProducto = normalizarBusqueda(producto.trim());
    return filas.filter((fila) => {
      if (compania && fila.compania !== Number(compania)) return false;
      if (puntoVenta && fila.punto_venta !== puntoVenta) return false;
      if (terminoProducto && !normalizarBusqueda(fila.producto ?? "").includes(terminoProducto)) {
        return false;
      }
      return !termino || normalizarBusqueda(textoFila(fila)).includes(termino);
    });
  }, [busqueda, compania, filas, producto, puntoVenta]);

  const filasOrdenadas = useMemo(() => ordenar(filasFiltradas, orden), [filasFiltradas, orden]);
  const totalPaginas = Math.max(1, Math.ceil(filasOrdenadas.length / FILAS_POR_PAGINA));
  const inicio = (pagina - 1) * FILAS_POR_PAGINA;
  const filasPagina = filasOrdenadas.slice(inicio, inicio + FILAS_POR_PAGINA);

  // El primer clic va de mayor a menor (o de Z a A); el segundo invierte.
  function alOrdenar(clave: ClaveOrden) {
    setOrden((actual) =>
      actual?.clave === clave
        ? { clave, descendente: !actual.descendente }
        : { clave, descendente: true },
    );
    setPagina(1);
  }
  const comun = { orden, alOrdenar };

  function cambiarFiltro(cambiar: () => void) {
    cambiar();
    setPagina(1);
  }

  return (
    <div className="pila">
      <AvisoError error={consulta.error} />
      <Tarjeta
        titulo="Inventario por punto de venta"
        descripcion={
          <>
            Una fila por producto y punto de venta; las bodegas del mismo punto se consolidan: la
            existencia se suma y el costo promedio se pondera por la existencia acumulada.
            «Existencia actual» descuenta las salidas que SIESA aún no acumuló.{" "}
            {consulta.data?.actualizado_en
              ? `Foto de SIESA del ${fechaHora(consulta.data.actualizado_en)}; se refresca cada 5 minutos.`
              : "Foto de SIESA; se refresca cada 5 minutos."}
          </>
        }
        sinRelleno
        acciones={
          <form
            className="formulario formulario--linea"
            onSubmit={(evento) => evento.preventDefault()}
          >
            <label className="campo">
              <span>Compañía</span>
              <select
                className="campo__control"
                value={compania}
                onChange={(evento) => cambiarFiltro(() => {
                  setCompania(evento.target.value);
                  setPuntoVenta("");
                })}
              >
                <option value="">Todas</option>
                {companias.map((codigo) => (
                  <option key={codigo} value={codigo}>{codigo}</option>
                ))}
              </select>
            </label>
            <label className="campo">
              <span>Punto de venta</span>
              <select
                className="campo__control"
                value={puntoVenta}
                onChange={(evento) => cambiarFiltro(() => setPuntoVenta(evento.target.value))}
              >
                <option value="">Todos</option>
                {puntosVenta.map((nombre) => (
                  <option key={nombre} value={nombre}>{nombre}</option>
                ))}
              </select>
            </label>
            <label className="campo">
              <span>Producto</span>
              <input
                className="campo__control"
                type="search"
                placeholder="Nombre del producto…"
                value={producto}
                onChange={(evento) => cambiarFiltro(() => setProducto(evento.target.value))}
              />
            </label>
            <label className="campo">
              <span>Buscar</span>
              <input
                className="campo__control"
                type="search"
                placeholder="Código o referencia…"
                value={busqueda}
                onChange={(evento) => cambiarFiltro(() => setBusqueda(evento.target.value))}
              />
            </label>
            <button
              type="button"
              className="boton boton--pequeno"
              onClick={() => void consulta.refetch()}
              disabled={consulta.isFetching}
            >
              {consulta.isFetching ? "Actualizando…" : "Actualizar"}
            </button>
          </form>
        }
      >
        {consulta.isLoading ? <Cargando texto="Consultando inventario en SIESA…" /> : null}
        {!consulta.isLoading && consulta.data && filas.length === 0 ? (
          <Vacio
            titulo="Sin filas de inventario"
            detalle="SIESA no devolvió existencias para las compañías disponibles."
          />
        ) : null}
        {!consulta.isLoading && consulta.data && filas.length > 0 && filasFiltradas.length === 0 ? (
          <Vacio
            titulo="Sin coincidencias"
            detalle="Ajusta los filtros de producto, búsqueda, compañía o punto de venta."
          />
        ) : null}
        {!consulta.isLoading && consulta.data && filasFiltradas.length > 0 ? (
          <>
            <div className="tabla-envoltorio tabla-envoltorio--alta">
              <table className="tabla tabla--anclada" aria-busy={consulta.isFetching}>
                <caption className="solo-lectores">
                  Inventario agrupado por punto de venta y producto, sin mostrar códigos de TPV.
                </caption>
                <thead>
                  <tr>
                    <th scope="col" className="columna-ancla">Punto de venta</th>
                    <th scope="col">Compañía</th>
                    <th scope="col">Código producto</th>
                    <EncabezadoOrdenable clave="referencia" {...comun}>Referencia</EncabezadoOrdenable>
                    <EncabezadoOrdenable clave="producto" {...comun}>Producto</EncabezadoOrdenable>
                    <th scope="col">Unidad</th>
                    <th scope="col">Rotación (10 días)</th>
                    {columnasCantidad.map((columna) =>
                      columna === "existencia" || columna === "existencia_actual" ? (
                        <EncabezadoOrdenable
                          key={columna}
                          clave={columna}
                          numero
                          titulo={TITULOS_CANTIDAD[columna]}
                          {...comun}
                        >
                          {etiquetaColumna(columna)}
                        </EncabezadoOrdenable>
                      ) : (
                        <th key={columna} scope="col" className="numero" title={TITULOS_CANTIDAD[columna]}>
                          {etiquetaColumna(columna)}
                        </th>
                      ),
                    )}
                    <EncabezadoOrdenable
                      clave="costo_promedio_instalacion"
                      numero
                      titulo="Costo promedio por unidad del inventario del punto: Σ costo promedio total ÷ Σ existencia de sus bodegas"
                      {...comun}
                    >
                      Costo prom. instalación
                    </EncabezadoOrdenable>
                    <EncabezadoOrdenable
                      clave="ultimo_costo_unitario"
                      numero
                      titulo="Costo unitario de la última entrada del producto al punto según el kardex de SIESA (EIN/EXC/EAC). La fecha aparece al pasar el cursor por la cifra"
                      {...comun}
                    >
                      Último costo
                    </EncabezadoOrdenable>
                    {columnasAtributos.map((columna) => (
                      <th key={columna} scope="col">{etiquetaColumna(columna)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filasPagina.map((fila, indice) => {
                    const estado = estadoRotacion(fila);
                    return (
                      <tr
                        key={`${fila.compania ?? ""}-${fila.punto_venta ?? ""}-${fila.codigo_producto ?? fila.referencia ?? ""}-${inicio + indice}`}
                      >
                        <th scope="row" className="columna-ancla">{fila.punto_venta ?? "—"}</th>
                        <td>{fila.compania ?? "—"}</td>
                        <td>{fila.codigo_producto ?? "—"}</td>
                        <td>{fila.referencia ?? "—"}</td>
                        <td>{fila.producto ?? "—"}</td>
                        <td>{fila.unidad ?? "—"}</td>
                        <td><Distintivo tono={estado.tono}>{estado.etiqueta}</Distintivo></td>
                        {columnasCantidad.map((columna) => (
                          <td
                            key={columna}
                            className={
                              columna !== "existencia_actual"
                                ? "numero"
                                : Number(fila.existencia_actual) < 0
                                  ? "numero texto-peligro"
                                  : "numero numero--destacado"
                            }
                          >
                            {numero(fila[columna], 2)}
                          </td>
                        ))}
                        <td className="numero">{dinero(fila.costo_promedio_instalacion)}</td>
                        <td
                          className="numero"
                          title={fila.ultimo_costo_fecha ? `Última entrada: ${fecha(fila.ultimo_costo_fecha)}` : undefined}
                        >
                          {dinero(fila.ultimo_costo_unitario)}
                        </td>
                        {columnasAtributos.map((columna) => (
                          <td key={columna}>{fila.datos[columna] ?? "—"}</td>
                        ))}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="fila" style={{ justifyContent: "space-between", padding: "var(--espacio-3) var(--espacio-4)" }}>
              <span className="tenue">
                {inicio + 1}–{Math.min(inicio + FILAS_POR_PAGINA, filasFiltradas.length)} de {filasFiltradas.length} filas de producto
                {filasFiltradas.length !== consulta.data.total ? ` · ${consulta.data.total} en total` : ""}
              </span>
              <div className="fila">
                <button
                  type="button"
                  className="boton boton--pequeno"
                  onClick={() => setPagina((actual) => Math.max(1, actual - 1))}
                  disabled={pagina <= 1}
                >
                  Anterior
                </button>
                <span className="tenue">Página {pagina} de {totalPaginas}</span>
                <button
                  type="button"
                  className="boton boton--pequeno"
                  onClick={() => setPagina((actual) => Math.min(totalPaginas, actual + 1))}
                  disabled={pagina >= totalPaginas}
                >
                  Siguiente
                </button>
              </div>
            </div>
          </>
        ) : null}
      </Tarjeta>
    </div>
  );
}