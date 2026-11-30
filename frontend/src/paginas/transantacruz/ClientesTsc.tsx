/**
 * Facturación por cliente: Pareto, concentración y participación por mes.
 *
 * Hojas «Clientes» y «Participación mensual» del informe. El HHI va en la
 * escala 0–10 000; por encima de 2 500 el negocio lo lee como concentración
 * alta, y con un cliente que pesa tres cuartos de la facturación es la cifra
 * que explica casi todos los hallazgos de control.
 */

import { useState } from "react";

import { useClientesTsc } from "@/api/consultasTsc";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { BarrasRanking } from "@/componentes/graficos";
import { Indicador } from "@/componentes/indicadores";
import { dinero, dineroCorto, numero, porcentaje } from "@/utilidades/formato";

import { FiltrosTsc, MESES_CORTOS, useAnioTsc } from "./comunesTsc";

export function ClientesTsc() {
  const [anio, setAnio] = useAnioTsc();
  const { data, isLoading, error } = useClientesTsc(anio);
  const [modo, setModo] = useState<"valor" | "participacion">("valor");

  const mesesConDato = data ? data.total_por_mes.map((v, i) => (Number(v) !== 0 ? i : -1)).filter((i) => i >= 0) : [];
  const ultimoMes = mesesConDato.length ? Math.max(...mesesConDato) : -1;
  const principal = data?.clientes[0];
  const tresPrincipales =
    data?.clientes[Math.min(2, data.clientes.length - 1)]?.participacion_acumulada ?? null;

  return (
    <div className="pila">
      <FiltrosTsc anio={anio} onAnio={setAnio} />
      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Agrupando la facturación por cliente…" /> : null}

      {data && data.clientes.length === 0 ? (
        <Vacio titulo="Sin facturación en este año" detalle="Cargue la exportación de Avansat en Ingesta." />
      ) : null}

      {data && principal ? (
        <>
          <section className="rejilla rejilla--indicadores" aria-label="Concentración">
            <Indicador etiqueta="Facturación neta" valor={dinero(data.total_neto)} nota={`${data.clientes.length} clientes`} />
            <Indicador
              etiqueta="Cliente principal"
              valor={porcentaje(principal.participacion)}
              nota={principal.nombre}
              tono={Number(principal.participacion ?? 0) > 0.5 ? "peligro" : undefined}
            />
            <Indicador
              etiqueta="Tres principales"
              valor={porcentaje(tresPrincipales)}
              nota="Participación acumulada"
            />
            <Indicador
              etiqueta="HHI"
              valor={numero(data.hhi, 0)}
              nota="> 2.500 = concentración alta"
              tono={Number(data.hhi ?? 0) > 2500 ? "aviso" : undefined}
            />
          </section>

          <div className="rejilla rejilla--panel rejilla--dos rejilla--dos-ancha">
            <Tarjeta
              className="tarjeta--ranking"
              titulo="Pareto de clientes"
              descripcion="Facturación neta por cliente con su participación; el orden es el peso."
              sinRelleno
            >
              <BarrasRanking
                filas={data.clientes.map((c) => ({
                  clave: c.nit,
                  etiqueta: c.nombre,
                  valor: c.facturacion_neta,
                  participacion: c.participacion,
                }))}
                titulo="Facturación por cliente"
                formatear={dinero}
                numerado
              />
            </Tarjeta>

            <Tarjeta
              className="tarjeta--tendencia"
              titulo="Detalle por cliente"
              descripcion="Neto, bruto, facturas y remesas del año; la columna acumulada es la curva de Pareto."
              sinRelleno
            >
              <div className="tabla-envoltorio">
                <table className="tabla tabla--compacta">
                  <thead>
                    <tr>
                      <th>Cliente</th>
                      <th>NIT</th>
                      <th className="numero">Neto</th>
                      <th className="numero">Bruto</th>
                      <th className="numero">Part.</th>
                      <th className="numero">Acum.</th>
                      <th className="numero">Facturas</th>
                      <th className="numero">Remesas</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.clientes.map((c) => (
                      <tr key={c.nit}>
                        <th scope="row">{c.nombre}</th>
                        <td className="mono">{c.nit}</td>
                        <td className="numero">{dinero(c.facturacion_neta)}</td>
                        <td className="numero">{dinero(c.facturacion_bruta)}</td>
                        <td className="numero">{porcentaje(c.participacion)}</td>
                        <td className="numero">{porcentaje(c.participacion_acumulada)}</td>
                        <td className="numero">{numero(c.facturas)}</td>
                        <td className="numero">{numero(c.remesas)}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr>
                      <th colSpan={2}>Total</th>
                      <th className="numero">{dinero(data.total_neto)}</th>
                      <th className="numero">{dinero(String(data.clientes.reduce((s, c) => s + Number(c.facturacion_bruta), 0)))}</th>
                      <th className="numero">100 %</th>
                      <th />
                      <th className="numero">{numero(data.clientes.reduce((s, c) => s + c.facturas, 0))}</th>
                      <th className="numero">{numero(data.clientes.reduce((s, c) => s + c.remesas, 0))}</th>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </Tarjeta>
          </div>

          <Tarjeta
            titulo="Participación de clientes por mes"
            descripcion="Sobre la facturación neta de cada mes. Un mes en negativo para un cliente es una reversión mayor que lo facturado."
            acciones={
              <fieldset className="segmentado">
                <legend className="solo-lectores">Mostrar</legend>
                {(
                  [
                    ["valor", "Pesos"],
                    ["participacion", "% del mes"],
                  ] as const
                ).map(([clave, etiqueta]) => (
                  <label key={clave} className={`segmentado__opcion${modo === clave ? " segmentado__opcion--activa" : ""}`}>
                    <input type="radio" name="modo-clientes" value={clave} checked={modo === clave} onChange={() => setModo(clave)} />
                    {etiqueta}
                  </label>
                ))}
              </fieldset>
            }
            sinRelleno
          >
            <div className="tabla-envoltorio">
              <table className="tabla tabla--compacta">
                <thead>
                  <tr>
                    <th>Cliente</th>
                    {MESES_CORTOS.filter((_, i) => i <= ultimoMes).map((m) => (
                      <th key={m} className="numero">
                        {m}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.clientes.map((c) => (
                    <tr key={c.nit}>
                      <th scope="row">{c.nombre}</th>
                      {c.por_mes.filter((_, i) => i <= ultimoMes).map((v, i) => {
                        const total = Number(data.total_por_mes[i]);
                        const texto =
                          modo === "valor"
                            ? Number(v) === 0
                              ? "—"
                              : dineroCorto(v)
                            : total === 0
                              ? "—"
                              : porcentaje(String(Number(v) / total));
                        return (
                          <td key={i} className={`numero${Number(v) < 0 ? " texto-peligro" : ""}`} title={dinero(v)}>
                            {texto}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr>
                    <th>Total del mes</th>
                    {data.total_por_mes.filter((_, i) => i <= ultimoMes).map((v, i) => (
                      <th key={i} className="numero" title={dinero(v)}>
                        {modo === "valor" ? dineroCorto(v) : "100 %"}
                      </th>
                    ))}
                  </tr>
                </tfoot>
              </table>
            </div>
          </Tarjeta>
        </>
      ) : null}
    </div>
  );
}
