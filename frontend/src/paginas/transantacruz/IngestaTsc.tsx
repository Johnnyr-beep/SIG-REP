/**
 * Ingesta de la exportación de Avansat y su bitácora.
 *
 * Se sube el `.xlsx` tal como lo exporta Avansat (movimiento de la cuenta
 * 41450501). Reprocesar un archivo **reemplaza** las facturas que trae y deja
 * intactas las que no, así que volver a cargar es seguro. Las placas no están
 * en el archivo: se asignan en Vehículos y sobreviven a la recarga.
 */

import { useState } from "react";
import type { FormEvent } from "react";

import { useCargarArchivoTsc, useCorridasTsc, useRechazosTsc } from "@/api/consultasTsc";
import { useAuth } from "@/auth/ContextoAuth";
import { AvisoError, Cargando, Distintivo, Tarjeta, Vacio } from "@/componentes/comunes";
import { Indicador } from "@/componentes/indicadores";
import { fechaHora, humanizar, numero } from "@/utilidades/formato";

export function IngestaTsc() {
  const { data: corridas, isLoading, error } = useCorridasTsc();
  const { tieneRol } = useAuth();
  const cargar = useCargarArchivoTsc();
  const [archivo, setArchivo] = useState<File | null>(null);
  const [verRechazos, setVerRechazos] = useState<number | null>(null);

  const puedeCargar = tieneRol("ADMIN", "GERENTE", "ANALISTA");
  const puedeVerRechazos = tieneRol("ADMIN", "GERENTE");
  const ultima = corridas?.find((c) => c.estado !== "FALLIDA") ?? corridas?.[0];

  function enviar(evento: FormEvent) {
    evento.preventDefault();
    if (archivo) cargar.mutate(archivo, { onSuccess: () => setArchivo(null) });
  }

  return (
    <div className="pila">
      <Tarjeta
        titulo="Cargar exportación de Avansat"
        descripcion={
          <>
            Movimiento de la cuenta 41450501 (<em>Servicio de transporte</em>), una línea por remesa.{" "}
            <strong>Reprocesar un archivo reemplaza las facturas que trae, no las duplica</strong>; las
            que no vengan se conservan. Las placas se asignan aparte, en Vehículos.
          </>
        }
      >
        {puedeCargar ? (
          <form className="filtros filtros--en-tarjeta" onSubmit={enviar}>
            <label className="filtros__campo">
              <span>Archivo .xlsx exportado por Avansat</span>
              <input
                className="campo__control"
                type="file"
                accept=".xlsx,.xlsm"
                onChange={(evento) => setArchivo(evento.target.files?.[0] ?? null)}
              />
            </label>
            <div className="filtros__acciones">
              <button type="submit" className="boton boton--principal" disabled={!archivo || cargar.isPending}>
                {cargar.isPending ? "Cargando…" : "Cargar archivo"}
              </button>
            </div>
          </form>
        ) : (
          <p className="tenue">Cargar requiere el rol ADMIN, GERENTE o ANALISTA.</p>
        )}
        <AvisoError error={cargar.error} />
        {cargar.data ? (
          <p className={`aviso ${cargar.data.estado === "FALLIDA" ? "aviso--error" : "aviso--exito"}`} role="status">
            Corrida {cargar.data.id}: {humanizar(cargar.data.estado)} · {numero(cargar.data.aceptadas)} líneas de{" "}
            {numero(cargar.data.facturas)} facturas
            {cargar.data.rechazadas ? ` · ${numero(cargar.data.rechazadas)} rechazadas` : ""}.
          </p>
        ) : null}

        <div className="rejilla rejilla--indicadores" style={{ marginTop: 14 }}>
          <Indicador
            etiqueta="Última carga"
            valor={ultima ? (ultima.cuando ?? "").slice(0, 10) : "—"}
            nota={ultima ? `${fechaHora(ultima.cuando)} · corrida #${ultima.id}` : "Sin corridas"}
            tamano="mediano"
          />
          <Indicador
            etiqueta="Rango cargado"
            valor={ultima?.desde ? `${ultima.desde} → ${ultima.hasta}` : "—"}
            nota={ultima?.archivo ?? undefined}
            tamano="mediano"
          />
          <Indicador
            etiqueta="Líneas aceptadas"
            valor={numero(ultima?.aceptadas ?? null)}
            nota={ultima ? `${numero(ultima.facturas)} facturas · ${numero(ultima.filas_leidas)} leídas` : undefined}
            tamano="mediano"
          />
          <Indicador
            etiqueta="Rechazadas"
            valor={numero(ultima?.rechazadas ?? null)}
            tono={(ultima?.rechazadas ?? 0) > 0 ? "aviso" : "exito"}
            tamano="mediano"
          />
        </div>
      </Tarjeta>

      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Cargando la bitácora…" /> : null}

      {corridas ? (
        <Tarjeta titulo="Corridas" sinRelleno>
          {corridas.length === 0 ? (
            <Vacio titulo="Todavía no se ha cargado ningún archivo" />
          ) : (
            <div className="tabla-envoltorio">
              <table className="tabla tabla--compacta">
                <thead>
                  <tr>
                    <th>Cuándo</th>
                    <th>Quién</th>
                    <th>Archivo</th>
                    <th>Rango</th>
                    <th>Estado</th>
                    <th className="numero">Leídas</th>
                    <th className="numero">Aceptadas</th>
                    <th className="numero">Facturas</th>
                    <th className="numero">Rechazadas</th>
                    <th className="numero">Duración</th>
                  </tr>
                </thead>
                <tbody>
                  {corridas.map((c) => (
                    <tr key={c.id}>
                      <td>{fechaHora(c.cuando)}</td>
                      <td>{c.quien ?? "—"}</td>
                      <td className="mono">{c.archivo ?? "—"}</td>
                      <td className="mono">{c.desde ? `${c.desde} → ${c.hasta}` : "—"}</td>
                      <td>
                        <Distintivo
                          tono={
                            c.estado === "COMPLETADA"
                              ? "exito"
                              : c.estado === "FALLIDA"
                                ? "peligro"
                                : c.estado === "EN_CURSO"
                                  ? "info"
                                  : "aviso"
                          }
                        >
                          {humanizar(c.estado)}
                        </Distintivo>
                        {c.mensaje ? (
                          <>
                            <br />
                            <small className="tenue">{c.mensaje}</small>
                          </>
                        ) : null}
                      </td>
                      <td className="numero">{numero(c.filas_leidas)}</td>
                      <td className="numero">{numero(c.aceptadas)}</td>
                      <td className="numero">{numero(c.facturas)}</td>
                      <td className="numero">
                        {c.rechazadas > 0 && puedeVerRechazos ? (
                          <button
                            type="button"
                            className="boton boton--pequeno"
                            onClick={() => setVerRechazos(verRechazos === c.id ? null : c.id)}
                          >
                            {numero(c.rechazadas)}
                          </button>
                        ) : (
                          numero(c.rechazadas)
                        )}
                      </td>
                      <td className="numero">{c.duracion_ms === null ? "—" : `${numero(c.duracion_ms)} ms`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Tarjeta>
      ) : null}

      {verRechazos !== null ? <Rechazos id={verRechazos} /> : null}
    </div>
  );
}

function Rechazos({ id }: { id: number }) {
  const { data, isLoading, error } = useRechazosTsc(id);
  return (
    <Tarjeta titulo={`Filas rechazadas de la corrida ${id}`} sinRelleno>
      {isLoading ? <Cargando /> : null}
      <AvisoError error={error} />
      {data && data.length === 0 ? <Vacio titulo="Sin rechazos" /> : null}
      {data && data.length > 0 ? (
        <div className="tabla-envoltorio">
          <table className="tabla tabla--compacta">
            <thead>
              <tr>
                <th className="numero">Fila</th>
                <th>Campo</th>
                <th>Valor</th>
                <th>Motivo</th>
              </tr>
            </thead>
            <tbody>
              {data.map((r, i) => (
                <tr key={i}>
                  <td className="numero">{r.fila ?? "—"}</td>
                  <td className="mono">{r.campo ?? "—"}</td>
                  <td className="mono">{r.valor ?? "—"}</td>
                  <td>{r.motivo}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </Tarjeta>
  );
}
