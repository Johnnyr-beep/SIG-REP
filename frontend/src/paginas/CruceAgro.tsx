/**
 * Vendedor × cliente, y el mismo cruce abierto por producto.
 *
 * Es lo que hoy se saca con una tabla dinámica sobre el libro de 18 MB, que es
 * justo la operación que este proyecto viene a quitar de en medio.
 *
 * La pantalla tiene una responsabilidad que las demás no tienen: **decir que la
 * lista está recortada**. El backend publica las filas de mayor venta hasta el
 * límite configurado y avisa con `truncado`; en una carga real de siete días, el
 * cruce de tres ejes dejó 198 millones fuera de las 500 filas publicadas. El
 * consolidado, en cambio, es el del corte entero —por eso la participación sigue
 * siendo cierta—, así que la suma de la columna **no** da el total de arriba. Sin
 * un aviso que se lea, esa diferencia parece un error de cuadre y no lo es.
 */

import { Fragment, useDeferredValue, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import {
  useComparativoDiarioCruce,
  useCruceAgro,
  useExportarAgro,
  useJerarquiaCruceAgro,
} from "@/api/consultasAgro";
import type { FiltrosAgro } from "@/api/consultasAgro";
import type { NodoJerarquiaAgro, RespuestaJerarquiaCruceAgro } from "@/api/tiposAgro";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { useAuth } from "@/auth/ContextoAuth";
import {
  BarraFiltrosAgro,
  filtrosAgroDe,
  useFiltros,
} from "@/componentes/filtros";
import {
  AvisoCuadre,
  CeldasIndicadoresAgro,
  EncabezadosIndicadoresAgro,
  PieCalculoAgro,
} from "@/componentes/indicadoresAgro";
import {
  EJES_CRUCE,
  esEjeCruce,
  etiquetaEjeCrudo,
} from "@/utilidades/dominioAgro";
import { dinero, kilos, numero, porcentaje, sumar } from "@/utilidades/formato";

function opuestoDecimal(valor: string): string {
  return valor.startsWith("-") ? valor.slice(1) : `-${valor}`;
}

function variacionPorcentual(actual: string, anterior: string): string {
  const [enteroActual = "0", fraccionActual = ""] = actual.split(".");
  const [enteroAnterior = "0", fraccionAnterior = ""] = anterior.split(".");
  const escala = Math.max(fraccionActual.length, fraccionAnterior.length);
  const valorActual = BigInt(enteroActual + fraccionActual.padEnd(escala, "0"));
  const valorAnterior = BigInt(enteroAnterior + fraccionAnterior.padEnd(escala, "0"));
  if (valorAnterior === 0n) return "—";

  const diferencia = valorActual - valorAnterior;
  const base = valorAnterior < 0n ? -valorAnterior : valorAnterior;
  const numerador = (diferencia < 0n ? -diferencia : diferencia) * 1000n;
  const milesimas = (numerador + base / 2n) / base;
  const signo = diferencia < 0n && milesimas > 0n ? "-" : "";
  const razon = `${signo}${milesimas / 1000n}.${String(milesimas % 1000n).padStart(3, "0")}`;
  return porcentaje(razon);
}

export function CruceAgro() {
  const { tienePermiso, usuario } = useAuth();
  const granular = usuario?.rol === "CONSULTA" && usuario.permisos.some((codigo) => codigo.startsWith("PERMISO_AGRO_"));
  const control = useFiltros();
  const { filtros } = control;

  const [parametros, setParametros] = useSearchParams();
  const [filaExpandida, setFilaExpandida] = useState<string | null>(null);
  const crudo = parametros.get("por");
  const eje = esEjeCruce(crudo) ? crudo : "vendedor-cliente";
  const opcion = EJES_CRUCE.find((o) => o.valor === eje) ?? EJES_CRUCE[0]!;

  const filtrosAgro = useMemo(() => filtrosAgroDe(filtros), [filtros]);
  const arbol = eje === "vendedor-cliente-producto";
  const { data, isLoading, error } = useCruceAgro(filtrosAgro, eje, !arbol);
  const jerarquia = useJerarquiaCruceAgro(filtrosAgro, arbol);
  const exportar = useExportarAgro();

  const medida = data?.medida ?? filtros.medida;
  const filas = data?.filas ?? [];
  const conMeta = false; // Ningún cruce se presupuesta: la meta no se reparte por pares.

  function cambiarEje(valor: string) {
    const siguientes = new URLSearchParams(parametros);
    siguientes.set("por", valor);
    setParametros(siguientes, { replace: true });
  }

  const puedeDescargar = !granular || tienePermiso("PERMISO_AGRO_DESCARGAR_CRUCE");

  return (
    <div className="pila">
      <BarraFiltrosAgro
        control={control}
        acciones={
          <>
            {!granular || tienePermiso("PERMISO_AGRO_CONFIGURAR_EJE_CRUCE") ? <label className="filtros__campo">
              <span>Cruce</span>
              <select
                className="campo__control"
                value={eje}
                onChange={(evento) => cambiarEje(evento.target.value)}
                title={opcion.ayuda}
              >
                {EJES_CRUCE.map((o) => (
                  <option key={o.valor} value={o.valor} title={o.ayuda}>
                    {o.etiqueta}
                  </option>
                ))}
              </select>
            </label> : null}
            {puedeDescargar && arbol ? (
              <button
                type="button"
                className="boton boton--pequeno boton--exportar"
                onClick={() => jerarquia.data && exportarArbolCsv(jerarquia.data)}
                disabled={!jerarquia.data}
              >
                Exportar CSV
              </button>
            ) : null}
            {puedeDescargar && !arbol ? <button
              type="button"
              className="boton boton--pequeno boton--exportar"
              onClick={() =>
                exportar.mutate({
                  reporte: "cruce",
                  filtros: filtrosAgro,
                  por: eje,
                })
              }
              disabled={exportar.isPending || !data}
            >
              {exportar.isPending ? "Generando…" : "Exportar a Excel"}
            </button> : null}
          </>
        }
      />

      <AvisoError error={error} />
      <AvisoError error={jerarquia.error} />
      <AvisoError error={exportar.error} />

      {isLoading || jerarquia.isLoading ? <Cargando texto="Cruzando la venta…" /> : null}

      {arbol && jerarquia.data ? (
        <>
          <AvisoCuadre cuadre={jerarquia.data.parametros_calculo.cuadre} />
          <ArbolCruce datos={jerarquia.data} />
        </>
      ) : null}

      {!arbol && data ? (
        <>
          <AvisoCuadre cuadre={data.parametros_calculo.cuadre} />

          {data.truncado ? (
            <div className="aviso aviso--atencion" role="note">
              <div>
                <strong>
                  Está viendo las {numero(filas.length)} combinaciones de mayor
                  venta, no todas.
                </strong>
                <p>
                  El cruce se recorta en {numero(data.limite)} filas. El
                  consolidado de la primera línea es el del corte{" "}
                  <em>completo</em> —por eso la participación de cada fila sigue
                  siendo cierta—, así que sumar la columna de venta da menos que
                  ese total, y la diferencia es exactamente la venta de las
                  filas que no se publican. Para ver menos combinaciones y que
                  quepan todas, estreche el rango de fechas o filtre por centro.
                </p>
              </div>
            </div>
          ) : null}

          <Tarjeta
            titulo={opcion.etiqueta}
            descripcion={opcion.ayuda}
            sinRelleno
            pie={
              <PieCalculoAgro
                parametros={data.parametros_calculo}
                medida={medida}
              />
            }
          >
            {filas.length === 0 ? (
              <Vacio
                titulo="Sin combinaciones"
                detalle="Ninguna línea coincide con los filtros seleccionados."
              />
            ) : (
              <div className="tabla-envoltorio tabla-envoltorio--alta">
                <table className="tabla tabla--anclada">
                  <caption className="solo-lectores">
                    Venta cruzada por {data.ejes.join(", ")}, al{" "}
                    {data.fecha_corte}.
                  </caption>
                  <thead>
                    <tr>
                      {/* Una columna por eje, tomada de `ejes`: los dos cruces
                          tienen distinto número y con campos fijos el de dos
                          arrastraría una columna vacía. */}
                      {data.ejes.map((nombre, indice) => (
                        <th
                          key={nombre}
                          scope="col"
                          className={indice === 0 ? "columna-ancla" : undefined}
                        >
                          {etiquetaEjeCrudo(nombre)}
                        </th>
                      ))}
                      <EncabezadosIndicadoresAgro
                        medida={medida}
                        conMeta={conMeta}
                        formulas={data.parametros_calculo.formulas}
                      />
                    </tr>
                  </thead>
                  <tbody>
                    <tr className="fila-total">
                      <th scope="row" className="columna-ancla">
                        CONSOLIDADO
                      </th>
                      {data.ejes.slice(1).map((nombre) => (
                        <td key={nombre} className="tenue">
                          {data.truncado ? "corte completo" : ""}
                        </td>
                      ))}
                      <CeldasIndicadoresAgro
                        fila={data.consolidado}
                        medida={medida}
                        conMeta={conMeta}
                        sujeto="la compañía"
                      />
                    </tr>

                    {filas.map((fila) => {
                          const claveFila = `${eje}:${fila.claves.join("·")}`;
                          const expandida = filaExpandida === claveFila;
                          const vendedor = fila.claves[0] ?? "";
                          const cliente = fila.claves[1] ?? "";
                          const nombreVendedor = fila.nombres[0] ?? "Vendedor";
                          const nombreCliente = fila.nombres[1] ?? "Cliente";

                          return (
                            <Fragment key={claveFila}>
                              <tr>
                                {fila.nombres.map((nombre, indice) => (
                                  <th
                                    key={`${fila.claves.join("·")}-${indice}`}
                                    scope={indice === 0 ? "row" : undefined}
                                    className={
                                      indice === 0 ? "columna-ancla" : "columna-texto"
                                    }
                                  >
                                    {eje === "vendedor-cliente" && indice === 0 ? (
                                      <button
                                        type="button"
                                        aria-expanded={expandida}
                                        aria-label={`${expandida ? "Ocultar" : "Ver"} comparativo diario de ${nombreVendedor} con ${nombreCliente}`}
                                        className="cruce-agro__detalle-toggle"
                                        onClick={() => setFilaExpandida(expandida ? null : claveFila)}
                                      >
                                        <span aria-hidden="true">{expandida ? "⊟" : "⊞"}</span>
                                        {nombre}
                                      </button>
                                    ) : nombre}
                                  </th>
                                ))}
                                <CeldasIndicadoresAgro
                                  fila={fila}
                                  medida={medida}
                                  conMeta={conMeta}
                                  sujeto="esta combinación"
                                />
                              </tr>
                              {expandida ? (
                                <tr className="cruce-agro__detalle-diario">
                                  <td colSpan={data.ejes.length + (conMeta ? 16 : 7)}>
                                    <ComparativoDiarioVendedorCliente
                                      filtros={filtrosAgro}
                                      vendedor={vendedor}
                                      cliente={cliente}
                                      medida={medida}
                                    />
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
          </Tarjeta>

        </>
      ) : null}
    </div>
  );
}

// ── Árbol vendedor → cliente → producto ──────────────────────────────────────

type Nivel = 0 | 1 | 2;

interface FilaArbol {
  id: string;
  nivel: Nivel;
  nodo: NodoJerarquiaAgro;
  abierta: boolean;
  conHijos: boolean;
}

const normalizar = (texto: string) =>
  texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es");

/** ¿El nodo o alguno de sus descendientes casa con la búsqueda? */
function casa(nodo: NodoJerarquiaAgro, patron: string): boolean {
  if (!patron) return true;
  if (normalizar(nodo.nombre).includes(patron) || normalizar(nodo.clave).includes(patron)) return true;
  return nodo.hijos.some((hijo) => casa(hijo, patron));
}

function exportarArbolCsv(datos: RespuestaJerarquiaCruceAgro): void {
  const lineas = ["Nivel;Vendedor;Cliente;Producto;Venta;Kilos;% utilidad;Participación"];
  const celda = (texto: string) => texto.replace(/;/g, ",");
  const cifra = (valor: string | null) => (valor ?? "").replace(".", ",");
  for (const v of datos.vendedores) {
    lineas.push(["Vendedor", celda(v.nombre), "", "", cifra(v.venta), cifra(v.kilos), cifra(v.margen_porcentaje), cifra(v.participacion)].join(";"));
    for (const c of v.hijos) {
      lineas.push(["Cliente", celda(v.nombre), celda(c.nombre), "", cifra(c.venta), cifra(c.kilos), cifra(c.margen_porcentaje), cifra(c.participacion)].join(";"));
      for (const p of c.hijos) {
        lineas.push(["Producto", celda(v.nombre), celda(c.nombre), celda(p.nombre), cifra(p.venta), cifra(p.kilos), cifra(p.margen_porcentaje), cifra(p.participacion)].join(";"));
      }
    }
  }
  const csv = lineas.join("\n");
  const enlace = document.createElement("a");
  enlace.href = URL.createObjectURL(new Blob([`\ufeff${csv}`], { type: "text/csv;charset=utf-8" }));
  enlace.download = `vendedor_cliente_producto_${datos.periodo}.csv`;
  enlace.click();
  URL.revokeObjectURL(enlace.href);
}

type ClaveOrdenArbol = "nombre" | "venta" | "kilos" | "margen_porcentaje" | "participacion";

interface OrdenArbol {
  clave: ClaveOrdenArbol;
  descendente: boolean;
}

/** Ordena hermanos; los «—» (sin utilidad calculable) van siempre al final. */
function ordenarNodos(nodos: NodoJerarquiaAgro[], orden: OrdenArbol): NodoJerarquiaAgro[] {
  const signo = orden.descendente ? -1 : 1;
  return [...nodos].sort((a, b) => {
    if (orden.clave === "nombre") return signo * a.nombre.localeCompare(b.nombre, "es");
    const va = a[orden.clave];
    const vb = b[orden.clave];
    if (va == null && vb == null) return 0;
    if (va == null) return 1;
    if (vb == null) return -1;
    return signo * (Number(va) - Number(vb));
  });
}

function EncabezadoArbol({
  clave,
  orden,
  alOrdenar,
  titulo,
  children,
}: {
  clave: ClaveOrdenArbol;
  orden: OrdenArbol;
  alOrdenar: (clave: ClaveOrdenArbol) => void;
  titulo?: string;
  children: string;
}) {
  const activo = orden.clave === clave;
  return (
    <th
      scope="col"
      className={clave === "nombre" ? "columna-ancla" : "numero"}
      aria-sort={activo ? (orden.descendente ? "descending" : "ascending") : "none"}
    >
      <button
        type="button"
        className={`tabla__ordenar${activo ? " tabla__ordenar--activo" : ""}`}
        title={`${titulo ? `${titulo}. ` : ""}Clic para ordenar de mayor a menor; otro clic invierte.`}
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

function ArbolCruce({ datos }: { datos: RespuestaJerarquiaCruceAgro }) {
  const [abiertos, setAbiertos] = useState<Set<string>>(() => new Set());
  const [busqueda, setBusqueda] = useState("");
  const [orden, setOrden] = useState<OrdenArbol>({ clave: "venta", descendente: true });
  const alOrdenar = (clave: ClaveOrdenArbol) =>
    setOrden((actual) =>
      actual.clave === clave
        ? { clave, descendente: !actual.descendente }
        : { clave, descendente: clave !== "nombre" },
    );
  const patron = normalizar(useDeferredValue(busqueda).trim());
  const formatearMedida = datos.medida === "kilos" ? kilos : dinero;
  const enKilos = datos.medida === "kilos";

  const idsVendedores = useMemo(() => datos.vendedores.map((v) => `v:${v.clave}`), [datos]);
  const idsClientes = useMemo(
    () => datos.vendedores.flatMap((v) => v.hijos.map((c) => `c:${v.clave}:${c.clave}`)),
    [datos],
  );

  const filas = useMemo<FilaArbol[]>(() => {
    const salida: FilaArbol[] = [];
    const coincide = (n: NodoJerarquiaAgro) =>
      !!patron && (normalizar(n.nombre).includes(patron) || normalizar(n.clave).includes(patron));
    // Con búsqueda se abre lo necesario para llegar a la coincidencia; sin
    // ella, manda lo que el usuario abrió a mano.
    const abierto = (id: string, n: NodoJerarquiaAgro, ancestroCoincide: boolean) =>
      abiertos.has(id) || (!!patron && !coincide(n) && !ancestroCoincide && casa(n, patron));
    for (const v of ordenarNodos(datos.vendedores, orden)) {
      if (!casa(v, patron)) continue;
      const idV = `v:${v.clave}`;
      const abiertoV = abierto(idV, v, false);
      salida.push({ id: idV, nivel: 0, nodo: v, abierta: abiertoV, conHijos: v.hijos.length > 0 });
      if (!abiertoV) continue;
      const vCoincide = coincide(v);
      for (const c of ordenarNodos(v.hijos, orden)) {
        if (!vCoincide && !casa(c, patron)) continue;
        const idC = `c:${v.clave}:${c.clave}`;
        const abiertoC = abierto(idC, c, vCoincide);
        salida.push({ id: idC, nivel: 1, nodo: c, abierta: abiertoC, conHijos: c.hijos.length > 0 });
        if (!abiertoC) continue;
        const cCoincide = vCoincide || coincide(c);
        for (const p of ordenarNodos(c.hijos, orden)) {
          if (!cCoincide && !casa(p, patron)) continue;
          salida.push({ id: `p:${v.clave}:${c.clave}:${p.clave}`, nivel: 2, nodo: p, abierta: false, conHijos: false });
        }
      }
    }
    return salida;
  }, [datos, abiertos, patron, orden]);

  const alternar = (id: string) =>
    setAbiertos((actual) => {
      const siguiente = new Set(actual);
      if (siguiente.has(id)) siguiente.delete(id);
      else siguiente.add(id);
      return siguiente;
    });

  const totalClientes = idsClientes.length;
  const totalProductos = datos.vendedores.reduce(
    (suma, v) => suma + v.hijos.reduce((s, c) => s + c.hijos.length, 0),
    0,
  );

  return (
    <Tarjeta
      titulo="Vendedor → cliente → producto"
      descripcion={`${numero(datos.vendedores.length)} vendedores · ${numero(totalClientes)} clientes · ${numero(totalProductos)} productos del corte completo al ${datos.fecha_corte}. Cada fila suma exactamente sus hijos; la participación de todos los niveles es sobre la venta total.`}
      sinRelleno
      acciones={
        <div className="cruce-agro__arbol-acciones">
          <input
            className="campo__control"
            type="search"
            placeholder="Buscar vendedor, cliente o producto…"
            value={busqueda}
            onChange={(evento) => setBusqueda(evento.target.value)}
            aria-label="Buscar en el árbol"
          />
          <button type="button" className="boton boton--sutil boton--pequeno" onClick={() => setAbiertos(new Set(idsVendedores))}>
            Abrir vendedores
          </button>
          <button type="button" className="boton boton--sutil boton--pequeno" onClick={() => setAbiertos(new Set([...idsVendedores, ...idsClientes]))}>
            Abrir todo
          </button>
          <button type="button" className="boton boton--sutil boton--pequeno" onClick={() => setAbiertos(new Set())}>
            Contraer
          </button>
        </div>
      }
      pie={<PieCalculoAgro parametros={datos.parametros_calculo} medida={datos.medida} />}
    >
      {datos.vendedores.length === 0 ? (
        <Vacio titulo="Sin venta en el corte" detalle="Ninguna línea coincide con los filtros seleccionados." />
      ) : (
        <div className="tabla-envoltorio tabla-envoltorio--alta">
          <table className="tabla tabla--anclada cruce-agro__arbol">
            <thead>
              <tr>
                <EncabezadoArbol clave="nombre" orden={orden} alOrdenar={alOrdenar}>Vendedor / cliente / producto</EncabezadoArbol>
                <EncabezadoArbol clave="venta" orden={orden} alOrdenar={alOrdenar}>{enKilos ? "Venta (kg)" : "Venta ($)"}</EncabezadoArbol>
                <EncabezadoArbol clave="kilos" orden={orden} alOrdenar={alOrdenar}>Kilos</EncabezadoArbol>
                <EncabezadoArbol clave="margen_porcentaje" orden={orden} alOrdenar={alOrdenar} titulo="(Venta − Costo) ÷ Venta, en pesos">% utilidad</EncabezadoArbol>
                <EncabezadoArbol clave="participacion" orden={orden} alOrdenar={alOrdenar} titulo="Sobre la venta total del corte">Participación</EncabezadoArbol>
              </tr>
            </thead>
            <tbody>
              <tr className="fila-total">
                <th scope="row" className="columna-ancla">CONSOLIDADO</th>
                <td className="numero">{formatearMedida(datos.total.venta)}</td>
                <td className="numero">{kilos(datos.total.kilos)}</td>
                <td className="numero">{porcentaje(datos.total.margen_porcentaje)}</td>
                <td className="numero">{porcentaje(datos.total.participacion)}</td>
              </tr>
              {filas.length === 0 ? (
                <tr>
                  <td colSpan={5} className="tenue">Nada coincide con «{busqueda}».</td>
                </tr>
              ) : null}
              {filas.map(({ id, nivel, nodo, abierta, conHijos }) => {
                const negativo = nodo.margen_porcentaje !== null && nodo.margen_porcentaje.startsWith("-");
                return (
                  <tr key={id} className={`cruce-agro__nivel-${nivel}${nivel === 0 ? " fila-total" : ""}`}>
                    <th scope="row" className="columna-ancla">
                      {conHijos ? (
                        <button
                          type="button"
                          aria-expanded={abierta}
                          className="cruce-agro__detalle-toggle"
                          style={{ paddingLeft: `${nivel * 1.25}rem` }}
                          onClick={() => alternar(id)}
                        >
                          <span aria-hidden="true">{abierta ? "▾" : "▸"}</span>
                          {nodo.nombre}
                          <small className="tenue"> {numero(nodo.hijos.length)} {nivel === 0 ? "clientes" : "productos"}</small>
                        </button>
                      ) : (
                        <span className="cruce-agro__hoja" style={{ paddingLeft: `${nivel * 1.25 + 1.1}rem` }}>
                          {nodo.nombre}
                        </span>
                      )}
                    </th>
                    <td className="numero">{formatearMedida(nodo.venta)}</td>
                    <td className="numero">{kilos(nodo.kilos)}</td>
                    <td className={`numero${negativo ? " negativo" : ""}`}>{porcentaje(nodo.margen_porcentaje)}</td>
                    <td className="numero">{porcentaje(nodo.participacion)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Tarjeta>
  );
}
function ComparativoDiarioVendedorCliente({
  filtros,
  vendedor,
  cliente,
  medida,
}: {
  filtros: FiltrosAgro;
  vendedor: string;
  cliente: string;
  medida: "valor" | "kilos";
}) {
  const consulta = useComparativoDiarioCruce(filtros, vendedor, cliente);
  const formatearMedida = medida === "kilos" ? kilos : dinero;

  if (consulta.isLoading) return <Cargando texto="Comparando días…" />;
  if (consulta.error) return <AvisoError error={consulta.error} />;
  if (!consulta.data || consulta.data.dias.length === 0) {
    return (
      <Vacio
        titulo="Sin días comparables"
        detalle="No hay fechas en el rango seleccionado para esta combinación."
      />
    );
  }

  return (
    <div className="tabla-envoltorio tabla-envoltorio--alta">
      <table className="tabla tabla--compacta">
        <caption className="solo-lectores">
          Comparativo diario de la combinación, mes actual contra el mes anterior.
        </caption>
        <thead>
          <tr>
            <th scope="col">Día</th>
            <th scope="col" className="numero">Venta mes actual</th>
            <th scope="col">Día mes anterior</th>
            <th scope="col" className="numero">Venta mes anterior</th>
            <th scope="col" className="numero">Diferencia</th>
            <th scope="col" className="numero">Variación</th>
          </tr>
        </thead>
        <tbody>
          {consulta.data.dias.map((dia) => {
            const actual = dia.venta_actual ?? "0";
            const anterior = dia.fecha_anterior === null
              ? null
              : dia.venta_anterior ?? "0";
            const diferencia = anterior === null
              ? null
              : sumar(actual, opuestoDecimal(anterior));

            return (
              <tr key={dia.fecha}>
                <th scope="row">{dia.fecha}</th>
                <td className="numero">{formatearMedida(actual)}</td>
                <td>{dia.fecha_anterior ?? "—"}</td>
                <td className="numero">{anterior === null ? "—" : formatearMedida(anterior)}</td>
                <td className="numero">{diferencia === null ? "—" : formatearMedida(diferencia)}</td>
                <td className="numero">{anterior === null ? "—" : variacionPorcentual(actual, anterior)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
