/** Costos y margen de Carnes Santacruz, calculados sobre la venta cargada. */

import { useSearchParams } from "react-router-dom";
import { MODO_EJEMPLOS } from "@/api/cliente";
import { useEffect, useRef, useState } from "react";
import { useActualizarUltimoCosto, useCostos } from "@/api/consultas";
import type { FilaCostos } from "@/api/tipos";
import { useAuth } from "@/auth/ContextoAuth";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { BarraFiltros, useFiltros } from "@/componentes/filtros";
import { Indicador, PieCalculo } from "@/componentes/indicadores";
import { dinero, fecha, fechaHora, numero, porcentaje } from "@/utilidades/formato";
import { AcumulacionTpv } from "./AcumulacionTpv";

export function Costos() {
  const [parametros, fijarParametros] = useSearchParams();
  const { tienePermiso } = useAuth();
  const vistaTpv = parametros.get("vista_costos") === "tpv";

  function cambiarVista(tpv: boolean) {
    const siguientes = new URLSearchParams(parametros);
    if (tpv) siguientes.set("vista_costos", "tpv");
    else siguientes.delete("vista_costos");
    fijarParametros(siguientes);
  }

  if (!MODO_EJEMPLOS && !tienePermiso("PERMISO_CONSULTAR_TPV")) return <CostosMargen />;

  return (
    <div className="pila">
      <section className="filtros" aria-label="Vistas de costos">
        <fieldset className="segmentado">
          <legend className="solo-lectores">Vista de costos</legend>
          <label className={`segmentado__opcion${!vistaTpv ? " segmentado__opcion--activa" : ""}`}>
            <input type="radio" name="vista-costos" checked={!vistaTpv} onChange={() => cambiarVista(false)} />
            Costos y margen
          </label>
          <label className={`segmentado__opcion${vistaTpv ? " segmentado__opcion--activa" : ""}`}>
            <input type="radio" name="vista-costos" checked={vistaTpv} onChange={() => cambiarVista(true)} />
            Acumulación y cierre de TPV
          </label>
        </fieldset>
      </section>
      {vistaTpv ? <AcumulacionTpv /> : <CostosMargen />}
    </div>
  );
}

const ROLES_ACTUALIZAN = new Set(["ADMIN", "GERENTE", "ANALISTA"]);

function CostosMargen() {
  const control = useFiltros();
  const { filtros } = control;
  const { data, isLoading, error } = useCostos(filtros);
  const { tienePermiso, usuario } = useAuth();
  const actualizar = useActualizarUltimoCosto();
  const coberturaConsolidada = data?.consolidado.cobertura_costo == null
    ? null
    : Number(data.consolidado.cobertura_costo);
  const costoEsParcial = coberturaConsolidada != null && coberturaConsolidada < 1;
  const estimadas = data?.consolidado.lineas_costo_estimado ?? 0;
  const fraccionEstimada =
    data && data.consolidado.lineas > 0 ? estimadas / data.consolidado.lineas : 0;
  const notaCosto = [
    costoEsParcial ? `${porcentaje(data?.consolidado.cobertura_costo)} de líneas con costo` : null,
    estimadas > 0 ? `${porcentaje(String(fraccionEstimada))} con costo estimado` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const tonoMargen =
    data?.consolidado.margen_porcentaje == null
      ? undefined
      : data.consolidado.margen_porcentaje.trim().startsWith("-")
        ? "peligro"
        : "exito";
  const puedeActualizar = usuario !== null && ROLES_ACTUALIZAN.has(usuario.rol);

  function actualizarUltimoCosto() {
    if (!data) return;
    actualizar.mutate({ desde: `${filtros.periodo}-01`, hasta: data.fecha_corte });
  }

  return (
    <div className="pila">
      <BarraFiltros control={control} mostrar={{ categoria: true, medida: false }} />
      <AvisoError error={error} />
      <AvisoError error={actualizar.error} />
      {isLoading ? <Cargando texto="Calculando costos y margen…" /> : null}
      {data ? (
        <>
          <Tarjeta
            titulo="Costos y margen"
            descripcion={
              <>
                Venta y costo acumulados al {fecha(data.fecha_corte)}. La utilidad bruta solo se
                publica con costo completo.{" "}
                {estimadas > 0 ? (
                  <>
                    {numero(String(estimadas))} líneas son ventas que SIESA aún no acumuló: su
                    costo es el último que SIESA asignó al producto en ese punto y se reemplaza
                    por el real al reingerir el día.{" "}
                  </>
                ) : null}
                {data.ultimo_costo_actualizado_en ? (
                  <>
                    Último costo del kardex actualizado el{" "}
                    {fechaHora(data.ultimo_costo_actualizado_en)}.
                  </>
                ) : (
                  <>Último costo del kardex sin capturar todavía: la columna va vacía.</>
                )}
              </>
            }
            acciones={
              puedeActualizar ? (
                <button
                  type="button"
                  className="boton boton--sutil boton--pequeno"
                  onClick={actualizarUltimoCosto}
                  disabled={actualizar.isPending}
                  title="Lee del kardex de SIESA las entradas (EIN, EXC, EAC) de los puntos de venta desde un mes antes del período y guarda la más reciente por producto y punto. Tarda unos segundos."
                >
                  {actualizar.isPending ? "Leyendo el kardex…" : "Actualizar último costo"}
                </button>
              ) : undefined
            }
            pie={<PieCalculo parametros={data.parametros_calculo} medida="valor" />}
          >
            {actualizar.data ? (
              <p className="suave" role="status">
                Último costo actualizado: {numero(String(actualizar.data.pares_con_costo))} pares
                producto × punto con entrada ({numero(String(actualizar.data.pares_actualizados))}{" "}
                cambiaron), {numero(String(actualizar.data.pares_sin_entrada))} sin entrada en el
                kardex desde el {fecha(actualizar.data.desde_kardex)}.
              </p>
            ) : null}
            <div className="rejilla rejilla--indicadores">
              <Indicador etiqueta="Venta acumulada" valor={dinero(data.consolidado.venta)} tono="exito" />
              <Indicador
                etiqueta={costoEsParcial ? "Costo parcial acumulado" : "Costo acumulado"}
                valor={dinero(data.consolidado.costo)}
                nota={notaCosto || undefined}
                tono="aviso"
              />
              <Indicador
                etiqueta={costoEsParcial ? "Utilidad bruta parcial" : "Utilidad bruta"}
                valor={porcentaje(data.consolidado.margen_porcentaje)}
                nota={dinero(data.consolidado.margen_valor)}
                tono={tonoMargen}
              />
              <Indicador
                etiqueta="Último costo por kilo"
                valor={dinero(data.consolidado.ultimo_costo_kilo)}
                nota={
                  data.consolidado.ultimo_costo_cobertura == null
                    ? "Sin captura del kardex"
                    : `Costo de facturación ${dinero(data.consolidado.costo_por_kilo)}/kg · respalda ${porcentaje(data.consolidado.ultimo_costo_cobertura, 0)} de los kilos`
                }
              />
            </div>
          </Tarjeta>
          {tienePermiso("PERMISO_COSTO_POR_GRUPO") ? (
            <TablaCostos titulo="Costo por grupo" etiqueta="Grupo" filas={data.grupos} />
          ) : null}
          {tienePermiso("PERMISO_COSTO_POR_PDV") ? (
            <TablaCostos titulo="Costo por punto de venta" etiqueta="Punto de venta" filas={data.puntos_venta} />
          ) : null}
          {tienePermiso("PERMISO_COSTO_POR_CATEGORIA") ? (
            <TablaCostos titulo="Costo por categoría" etiqueta="Categoría" filas={data.categorias} />
          ) : null}
          {tienePermiso("PERMISO_COSTO_POR_PRODUCTO") ? (
            <TablaCostos
              titulo="Costo por producto"
              etiqueta="Producto"
              alta
              variante="productos"
              filas={data.productos.map((producto) => ({
                ...producto,
                nombre: producto.referencia
                  ? `${producto.referencia} · ${producto.nombre}`
                  : producto.nombre,
              }))}
            />
          ) : null}
        </>
      ) : null}
    </div>
  );
}

type FilaTabla = FilaCostos & { nombre: string; referencia?: string | null };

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
function ordenar(filas: FilaTabla[], orden: Orden): FilaTabla[] {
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
  numero: esNumero = true,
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

/**
 * Las columnas, en el orden que pidió el negocio: cantidad, unitarios,
 * totales, porcentajes y el último costo. «Último costo» es el del último
 * ingreso del producto al punto de venta según el kardex de SIESA (entradas
 * `EIN`/`EXC`/`EAC`, sin traslados); en grupos, puntos y categorías va
 * ponderado por los kilos vendidos de cada producto, y la cobertura dice qué
 * parte de los kilos lo respalda. Cada encabezado ordena la tabla: el primer
 * clic va de mayor a menor y el segundo invierte.
 */
function TablaCostos({ titulo, etiqueta, filas, alta = false, variante }: { titulo: string; etiqueta: string; filas: FilaTabla[]; alta?: boolean; variante?: string }) {
  const esProducto = variante === "productos";
  // `?producto=` llega desde Inteligencia gerencial con el producto a revisar:
  // la tabla de productos arranca buscándolo y se trae a la vista.
  const [parametros] = useSearchParams();
  const productoPedido = esProducto ? (parametros.get("producto") ?? "") : "";
  const [busqueda, setBusqueda] = useState(productoPedido);
  const [filtroCosto, setFiltroCosto] = useState("todos");
  const [orden, setOrden] = useState<Orden>(ORDEN_INICIAL);
  const ancla = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!productoPedido) return;
    setBusqueda(productoPedido);
    ancla.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [productoPedido]);
  const patron = busqueda.trim().normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es");
  const filasVisibles = ordenar(
    filas.filter((fila) => {
      const texto = `${fila.referencia ?? ""} ${fila.nombre}`.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es");
      const coincideBusqueda = !esProducto || patron === "" || texto.includes(patron);
      const coincideCosto = !esProducto || filtroCosto === "todos" || (filtroCosto === "con-costo" ? fila.costo != null : fila.costo == null);
      return coincideBusqueda && coincideCosto;
    }),
    orden,
  );

  function alOrdenar(clave: ClaveOrden) {
    setOrden((actual) =>
      actual.clave === clave
        ? { clave, descendente: !actual.descendente }
        : // El nombre arranca alfabético (A→Z); las cifras, de mayor a menor.
          { clave, descendente: clave !== "nombre" },
    );
  }
  const comun = { orden, alOrdenar };

  return (
    <div ref={ancla} style={{ scrollMarginTop: "var(--espacio-5)" }}>
    <Tarjeta titulo={titulo} sinRelleno>
      {filas.length === 0 ? (
        <Vacio titulo="Sin costo en el corte" detalle="Ninguna línea coincide con los filtros seleccionados." />
      ) : (
        <>
          {esProducto ? (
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
                <select className="campo__control" value={filtroCosto} onChange={(evento) => setFiltroCosto(evento.target.value)}>
                  <option value="todos">Todos los productos</option>
                  <option value="con-costo">Con costo</option>
                  <option value="sin-costo">Sin costo</option>
                </select>
              </label>
              <span className="tenue" role="status" aria-live="polite">
                {numero(String(filasVisibles.length))} de {numero(String(filas.length))} productos
              </span>
            </section>
          ) : null}
          {filasVisibles.length === 0 ? (
            <Vacio titulo="Sin productos que coincidan" detalle="Cambia la búsqueda o el filtro de disponibilidad de costo." />
          ) : (
            <div className={alta ? "tabla-envoltorio tabla-envoltorio--alta" : "tabla-envoltorio"}>
              <table className={variante ? `tabla tabla--costos tabla--costos-inventario tabla--costos--${variante}` : "tabla tabla--costos tabla--costos-inventario"}>
                <thead>
                  <tr>
                    <EncabezadoOrdenable clave="nombre" numero={false} {...comun}>{etiqueta}</EncabezadoOrdenable>
                    <EncabezadoOrdenable clave="kilos" {...comun}>Kilos</EncabezadoOrdenable>
                    <EncabezadoOrdenable clave="costo_por_kilo" titulo="Costo de facturación ÷ kilos" {...comun}>Costo kilo</EncabezadoOrdenable>
                    <EncabezadoOrdenable clave="venta_por_kilo" titulo="Venta ÷ kilos" {...comun}>Venta kilo</EncabezadoOrdenable>
                    <EncabezadoOrdenable clave="costo" titulo="Costo promedio asignado por SIESA al facturar" {...comun}>Costo total</EncabezadoOrdenable>
                    <EncabezadoOrdenable clave="venta" {...comun}>Venta total</EncabezadoOrdenable>
                    <EncabezadoOrdenable clave="margen_valor" titulo="Venta − Costo" {...comun}>Utilidad bruta</EncabezadoOrdenable>
                    <EncabezadoOrdenable clave="costo_porcentaje" titulo="Costo ÷ Venta" {...comun}>Costo %</EncabezadoOrdenable>
                    <EncabezadoOrdenable clave="margen_porcentaje" titulo="(Venta − Costo) ÷ Venta" {...comun}>Porcentaje de utilidad</EncabezadoOrdenable>
                    <EncabezadoOrdenable
                      clave="ultimo_costo_kilo"
                      titulo="Costo unitario del último ingreso al punto de venta según el kardex de SIESA (entradas EIN/EXC/EAC, sin traslados), ponderado por kilos. La fecha y la cobertura aparecen al pasar el cursor por la cifra"
                      {...comun}
                    >
                      Último costo
                    </EncabezadoOrdenable>
                  </tr>
                </thead>
                <tbody>{filasVisibles.map((fila) => {
                  const cobertura = fila.cobertura_costo == null ? null : `Cobertura: ${porcentaje(fila.cobertura_costo)}`;
                  const estimado =
                    fila.lineas_costo_estimado > 0
                      ? `${numero(String(fila.lineas_costo_estimado))} de ${numero(String(fila.lineas))} líneas con costo estimado (venta sin acumular en SIESA)`
                      : null;
                  const tituloCosto = [cobertura, estimado].filter(Boolean).join(" · ") || undefined;
                  return (
                  <tr key={fila.nombre}>
                    <th scope="row" title={fila.nombre}>{fila.nombre}</th>
                    <td className="numero">{numero(fila.kilos)}</td>
                    <td className="numero" title={estimado ?? undefined}>{dinero(fila.costo_por_kilo)}</td>
                    <td className="numero">{dinero(fila.venta_por_kilo)}</td>
                    <td className="numero" title={tituloCosto}>{estimado ? "≈ " : ""}{dinero(fila.costo)}</td>
                    <td className="numero">{dinero(fila.venta)}</td>
                    <td className="numero" title={tituloCosto}>{dinero(fila.margen_valor)}</td>
                    <td className="numero" title={tituloCosto}>{porcentaje(fila.costo_porcentaje)}</td>
                    <td className="numero" title={tituloCosto}>{porcentaje(fila.margen_porcentaje)}</td>
                    <td
                      className="numero"
                      title={
                        fila.ultimo_costo_kilo == null
                          ? undefined
                          : `Última entrada: ${fecha(fila.ultimo_costo_fecha)} · respalda ${porcentaje(fila.ultimo_costo_cobertura, 0)} de los kilos`
                      }
                    >
                      {dinero(fila.ultimo_costo_kilo)}
                    </td>
                  </tr>
                  );
                })}</tbody>
              </table>
            </div>
          )}
        </>
      )}
    </Tarjeta>
    </div>
  );
}
