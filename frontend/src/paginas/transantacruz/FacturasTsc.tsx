/**
 * Facturas y remesas: el detalle consultable de lo cargado.
 *
 * Una fila por factura con su neto; al desplegarla, sus remesas con placa,
 * crédito y débito. Es la pantalla a la que remiten los hallazgos de control.
 */

import { Fragment, useState } from "react";

import { useClientesTsc, useFacturasTsc, useRemesasFacturaTsc } from "@/api/consultasTsc";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { dinero, fechaLarga, numero } from "@/utilidades/formato";

import { MESES_CORTOS, aniosDisponibles, useAnioTsc } from "./comunesTsc";

const TAMANO_PAGINA = 100;

export function FacturasTsc() {
  const [anio, setAnio] = useAnioTsc();
  const [mes, setMes] = useState<number | undefined>(undefined);
  const [nit, setNit] = useState<string>("");
  const [busqueda, setBusqueda] = useState("");
  const [pagina, setPagina] = useState(0);
  const [abierta, setAbierta] = useState<string | null>(null);

  const clientes = useClientesTsc(anio);
  const { data, isLoading, error, isPlaceholderData } = useFacturasTsc(anio, {
    mes,
    nit: nit || undefined,
    busqueda: busqueda.trim() || undefined,
    limite: TAMANO_PAGINA,
    desplazamiento: pagina * TAMANO_PAGINA,
  });
  const paginas = data ? Math.max(1, Math.ceil(data.total / TAMANO_PAGINA)) : 1;
  const anios = aniosDisponibles(anio);

  return (
    <div className="pila">
      <section className="filtros" aria-label="Filtros de facturas">
        <label className="filtros__campo">
          <span>Año</span>
          <select
            className="campo__control"
            value={anio}
            onChange={(evento) => {
              setAnio(Number(evento.target.value));
              setPagina(0);
            }}
          >
            {anios.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </label>
        <label className="filtros__campo">
          <span>Mes</span>
          <select
            className="campo__control"
            value={mes ?? ""}
            onChange={(evento) => {
              setMes(evento.target.value ? Number(evento.target.value) : undefined);
              setPagina(0);
            }}
          >
            <option value="">Todo el año</option>
            {MESES_CORTOS.map((m, i) => (
              <option key={m} value={i + 1}>
                {m}
              </option>
            ))}
          </select>
        </label>
        <label className="filtros__campo">
          <span>Cliente</span>
          <select
            className="campo__control"
            value={nit}
            onChange={(evento) => {
              setNit(evento.target.value);
              setPagina(0);
            }}
          >
            <option value="">Todos</option>
            {(clientes.data?.clientes ?? []).map((c) => (
              <option key={c.nit} value={c.nit}>
                {c.nombre}
              </option>
            ))}
          </select>
        </label>
        <label className="filtros__campo">
          <span>Buscar</span>
          <input
            className="campo__control"
            type="search"
            placeholder="FE1105 o REM10103…"
            value={busqueda}
            onChange={(evento) => {
              setBusqueda(evento.target.value);
              setPagina(0);
            }}
          />
        </label>
      </section>

      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Buscando facturas…" /> : null}

      {data ? (
        <Tarjeta
          titulo={`${numero(data.total)} facturas`}
          descripcion={`Neto del filtro: ${dinero(data.total_neto)}. Haga clic en una factura para ver sus remesas.`}
          acciones={
            paginas > 1 ? (
              <div className="fila">
                <button type="button" className="boton boton--pequeno" disabled={pagina === 0} onClick={() => setPagina((p) => p - 1)}>
                  ← Anterior
                </button>
                <span className="tenue">
                  Página {pagina + 1} de {paginas}
                </span>
                <button
                  type="button"
                  className="boton boton--pequeno"
                  disabled={pagina + 1 >= paginas || isPlaceholderData}
                  onClick={() => setPagina((p) => p + 1)}
                >
                  Siguiente →
                </button>
              </div>
            ) : null
          }
          sinRelleno
        >
          {data.filas.length === 0 ? (
            <Vacio titulo="Sin facturas con ese filtro" />
          ) : (
            <div className="tabla-envoltorio matriz-categorias__detalle-tabla" style={{ maxHeight: "70vh" }}>
              <table className="tabla tabla--compacta">
                <thead>
                  <tr>
                    <th>Factura</th>
                    <th>Fecha</th>
                    <th>Cliente</th>
                    <th className="numero">Remesas</th>
                    <th className="numero">Crédito</th>
                    <th className="numero">Débito</th>
                    <th className="numero">Neto</th>
                  </tr>
                </thead>
                <tbody>
                  {data.filas.map((f) => {
                    const expandida = abierta === f.factura;
                    return (
                      <Fragment key={f.factura}>
                        <tr className={f.revertida ? "tenue" : undefined}>
                          <th scope="row">
                            <button
                              type="button"
                              className="matriz-categorias__toggle"
                              aria-expanded={expandida}
                              onClick={() => setAbierta(expandida ? null : f.factura)}
                            >
                              <span aria-hidden="true">{expandida ? "▾" : "▸"}</span>
                              <span className="mono">{f.factura}</span>
                            </button>
                          </th>
                          <td>{fechaLarga(f.fecha)}</td>
                          <td>
                            {f.cliente}
                            <br />
                            <small className="tenue mono">{f.nit}</small>
                          </td>
                          <td className="numero">{numero(f.remesas)}</td>
                          <td className="numero">{dinero(f.credito)}</td>
                          <td className={`numero${Number(f.debito) > 0 ? " texto-peligro" : ""}`}>{dinero(f.debito)}</td>
                          <td className="numero">
                            <strong>{dinero(f.neto)}</strong>
                          </td>
                        </tr>
                        {expandida ? (
                          <tr className="matriz-categorias__detalle">
                            <td colSpan={7}>
                              <Remesas factura={f.factura} />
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
      ) : null}
    </div>
  );
}

function Remesas({ factura }: { factura: string }) {
  const { data, isLoading, error } = useRemesasFacturaTsc(factura);
  if (isLoading) return <Cargando texto="Cargando remesas…" />;
  if (error) return <AvisoError error={error} />;
  if (!data?.filas.length) return <Vacio titulo="Sin remesas" />;
  return (
    <table className="tabla tabla--compacta">
      <thead>
        <tr>
          <th>Remesa</th>
          <th>Fecha</th>
          <th>Placa</th>
          <th>Tipo</th>
          <th className="numero">Crédito</th>
          <th className="numero">Débito</th>
          <th className="numero">Neto</th>
        </tr>
      </thead>
      <tbody>
        {data.filas.map((r, i) => (
          <tr key={`${r.remesa}-${i}`} className={r.es_reversion ? "tenue" : undefined}>
            <th scope="row" className="mono">
              {r.remesa}
            </th>
            <td>{fechaLarga(r.fecha)}</td>
            <td>{r.placa ?? <span className="tenue">Sin placa</span>}</td>
            <td>{r.es_reversion ? "Reversión" : "Factura"}</td>
            <td className="numero">{dinero(r.credito)}</td>
            <td className="numero">{dinero(r.debito)}</td>
            <td className="numero">{dinero(r.neto)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
