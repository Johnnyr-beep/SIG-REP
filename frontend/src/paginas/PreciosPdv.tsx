/**
 * Lista de precios por punto de venta de Carnes: el precio vigente de cada
 * ítem en cada lista (caja o punto), tal como lo entrega SIESA.
 *
 * Lo útil para gerencia no es solo leer el precio sino ver dónde difiere: la
 * tabla resalta el mínimo y el máximo de cada fila cuando no coinciden y el
 * filtro «Solo con diferencias» deja únicamente esos ítems.
 */

import { useDeferredValue, useMemo, useState } from "react";

import { usePreciosPdv } from "@/api/consultas";
import type { ItemListaPrecios, ListaPrecios } from "@/api/tipos";
import { useAuth } from "@/auth/ContextoAuth";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { Indicador } from "@/componentes/indicadores";
import { dinero, numero } from "@/utilidades/formato";

type Modo = "todos" | "diferencias" | "exclusivos";

interface FilaCalculada {
  item: ItemListaPrecios;
  minimo: number | null;
  maximo: number | null;
  /** Listas visibles en las que el ítem tiene precio. */
  presentes: number;
}

const normalizar = (texto: string) =>
  texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es");

function calcular(items: ItemListaPrecios[], columnas: string[]): FilaCalculada[] {
  return items.map((item) => {
    let minimo: number | null = null;
    let maximo: number | null = null;
    let presentes = 0;
    for (const columna of columnas) {
      const crudo = item.precios[columna];
      if (crudo === undefined) continue;
      presentes += 1;
      const valor = Number(crudo);
      if (minimo === null || valor < minimo) minimo = valor;
      if (maximo === null || valor > maximo) maximo = valor;
    }
    return { item, minimo, maximo, presentes };
  });
}

function exportarCsv(nombre: string, listas: ListaPrecios[], filas: FilaCalculada[]): void {
  const cabecera = ["Referencia", "Descripción", "UM", "Categoría", "Compañías", ...listas.map((l) => l.etiqueta), "Mínimo", "Máximo"];
  const lineas = filas.map(({ item, minimo, maximo }) =>
    [
      item.referencia,
      item.descripcion.replace(/;/g, ","),
      item.unidad,
      item.categoria,
      item.companias.join(" "),
      ...listas.map((l) => item.precios[l.columna] ?? ""),
      minimo ?? "",
      maximo ?? "",
    ].join(";"),
  );
  const csv = [cabecera.join(";"), ...lineas].join("\n");
  const enlace = document.createElement("a");
  enlace.href = URL.createObjectURL(new Blob([`\ufeff${csv}`], { type: "text/csv;charset=utf-8" }));
  enlace.download = `${nombre}.csv`;
  enlace.click();
  URL.revokeObjectURL(enlace.href);
}

export function PreciosPdv() {
  const { data, isLoading, error } = usePreciosPdv();
  const { usuario } = useAuth();
  const [busqueda, setBusqueda] = useState("");
  const [categoria, setCategoria] = useState("");
  const [punto, setPunto] = useState("");
  const [modo, setModo] = useState<Modo>("todos");
  const patron = normalizar(useDeferredValue(busqueda).trim());

  const listas = useMemo(
    () => (data ? data.listas.filter((l) => !punto || l.codigo_co === punto) : []),
    [data, punto],
  );
  const columnas = useMemo(() => listas.map((l) => l.columna), [listas]);
  const puntos = useMemo(() => {
    const vistos = new Map<string, string>();
    for (const l of data?.listas ?? []) {
      if (l.codigo_co && !vistos.has(l.codigo_co)) vistos.set(l.codigo_co, l.punto_venta ?? l.etiqueta);
    }
    return [...vistos.entries()].sort((a, b) => a[1].localeCompare(b[1], "es"));
  }, [data]);

  const todas = useMemo(() => calcular(data?.items ?? [], columnas), [data, columnas]);
  const filas = useMemo(
    () =>
      todas.filter(({ item, minimo, maximo, presentes }) => {
        if (minimo === null) return false;
        if (categoria && item.categoria !== categoria) return false;
        if (modo === "diferencias" && minimo === maximo) return false;
        if (modo === "exclusivos" && presentes !== 1) return false;
        if (patron && !normalizar(`${item.referencia} ${item.descripcion}`).includes(patron)) return false;
        return true;
      }),
    [todas, categoria, modo, patron],
  );

  const visibles = todas.filter((f) => f.minimo !== null);
  const conDiferencias = visibles.filter((f) => f.minimo !== f.maximo).length;
  const exclusivos = visibles.filter((f) => f.presentes === 1).length;

  return (
    <div className="pila">
      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Leyendo la lista de precios en SIESA…" /> : null}
      {data ? (
        <>
          <section className="rejilla rejilla--indicadores" aria-label="Resumen de la lista">
            <Indicador
              etiqueta="Ítems con precio"
              valor={numero(visibles.length)}
              nota={
                usuario?.rol === "JEFE_PDV"
                  ? `${numero(data.listas.length)} listas de sus puntos`
                  : `${numero(data.total_items_fuente)} filas en SIESA (una por compañía) · ${numero(data.listas.length)} listas`
              }
            />
            <Indicador
              etiqueta="Listas visibles"
              valor={numero(listas.length)}
              nota={punto ? "Filtradas por punto de venta" : "Cajas y puntos con lista propia"}
            />
            <Indicador
              etiqueta="Con precio distinto entre puntos"
              valor={numero(conDiferencias)}
              nota="El mismo ítem con más de un precio"
              tono={conDiferencias > 0 ? "aviso" : "exito"}
              alHacerClic={() => setModo(modo === "diferencias" ? "todos" : "diferencias")}
              activo={modo === "diferencias"}
            />
            <Indicador
              etiqueta="Solo en un punto"
              valor={numero(exclusivos)}
              nota="Ítems con precio en una sola de las listas visibles"
              alHacerClic={() => setModo(modo === "exclusivos" ? "todos" : "exclusivos")}
              activo={modo === "exclusivos"}
            />
          </section>

          <section className="filtros" aria-label="Filtros de la lista de precios">
            <label className="filtros__campo">
              <span>Buscar ítem</span>
              <input
                className="campo__control"
                type="search"
                placeholder="Referencia o nombre…"
                value={busqueda}
                onChange={(e) => setBusqueda(e.target.value)}
              />
            </label>
            <label className="filtros__campo">
              <span>Punto de venta</span>
              <select
                className="campo__control"
                value={punto}
                onChange={(e) => {
                  setPunto(e.target.value);
                  if (e.target.value) setModo("todos");
                }}
              >
                <option value="">Todos los puntos</option>
                {puntos.map(([codigo, nombre]) => (
                  <option key={codigo} value={codigo}>
                    {codigo} · {nombre}
                  </option>
                ))}
              </select>
            </label>
            <label className="filtros__campo">
              <span>Categoría</span>
              <select className="campo__control" value={categoria} onChange={(e) => setCategoria(e.target.value)}>
                <option value="">Todas las categorías</option>
                {data.categorias.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
            <label className="filtros__campo">
              <span>Mostrar</span>
              <select className="campo__control" value={modo} onChange={(e) => setModo(e.target.value as Modo)}>
                <option value="todos">Todos los ítems</option>
                <option value="diferencias">Solo con precio distinto entre puntos</option>
                <option value="exclusivos">Solo los que están en un único punto</option>
              </select>
            </label>
          </section>

          <Tarjeta
            titulo="Lista de precios por punto de venta"
            descripcion={`${numero(filas.length)} de ${numero(visibles.length)} ítems. Precio vigente en SIESA por lista; en cada fila se resalta el menor (verde) y el mayor (rojo) cuando difieren. Cartagena tiene dos listas sobre el mismo punto.`}
            acciones={
              <button
                type="button"
                className="boton boton--sutil boton--pequeno"
                onClick={() => exportarCsv("lista_precios_pdv", listas, filas)}
                disabled={filas.length === 0}
              >
                ⬇ CSV
              </button>
            }
            sinRelleno
          >
            {filas.length === 0 ? (
              <Vacio titulo="Sin ítems que coincidan" detalle="Cambia la búsqueda o los filtros." />
            ) : (
              <div className="tabla-envoltorio tabla-envoltorio--alta">
                <table className="tabla tabla--compacta precios-pdv__tabla">
                  <thead>
                    <tr>
                      <th scope="col" className="precios-pdv__fija">Ítem</th>
                      <th scope="col">UM</th>
                      <th scope="col">Categoría</th>
                      {listas.map((l) => (
                        <th
                          key={l.columna}
                          scope="col"
                          className="numero"
                          title={`${l.columna}${l.codigo_co ? ` · C.O. ${l.codigo_co}` : ""}${l.punto_venta ? ` · ${l.punto_venta}` : ""}`}
                        >
                          {l.etiqueta}
                          {l.codigo_co ? <small className="suave"> {l.codigo_co}</small> : null}
                        </th>
                      ))}
                      <th scope="col" className="numero" title="Diferencia entre el mayor y el menor precio de la fila">
                        Brecha
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {filas.map(({ item, minimo, maximo }) => {
                      const difiere = minimo !== null && maximo !== null && minimo !== maximo;
                      return (
                        <tr key={item.referencia}>
                          <th scope="row" className="precios-pdv__fija" title={`${item.referencia} · compañías ${item.companias.join(", ")}`}>
                            <span className="precios-pdv__ref">{item.referencia}</span> {item.descripcion}
                          </th>
                          <td className="suave">{item.unidad}</td>
                          <td className="suave">{item.categoria || "—"}</td>
                          {listas.map((l) => {
                            const crudo = item.precios[l.columna];
                            if (crudo === undefined) {
                              return (
                                <td key={l.columna} className="numero tenue">
                                  —
                                </td>
                              );
                            }
                            const valor = Number(crudo);
                            const clase = !difiere
                              ? ""
                              : valor === minimo
                                ? " precios-pdv__min"
                                : valor === maximo
                                  ? " precios-pdv__max"
                                  : "";
                            return (
                              <td key={l.columna} className={`numero${clase}`}>
                                {dinero(crudo)}
                              </td>
                            );
                          })}
                          <td className="numero">
                            {difiere && minimo !== null && maximo !== null ? (
                              <strong>{dinero(String(maximo - minimo))}</strong>
                            ) : (
                              <span className="tenue">—</span>
                            )}
                          </td>
                        </tr>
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
