import { useState } from "react";

import { useEstadoIngestaPorcicola, useLanzarIngestaPorcicola } from "@/api/consultasPorcicola";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { fmt } from "@/componentes/porcicola/base";
import { Pastilla } from "@/componentes/porcicola/tablero";
import { fechaHora, fechaHoy } from "@/utilidades/formato";

export function IngestaPorcicola() {
  const estado = useEstadoIngestaPorcicola();
  const lanzar = useLanzarIngestaPorcicola();
  const [desde, setDesde] = useState(`${fechaHoy().slice(0, 4)}-01-01`);
  const e = estado.data;

  return (
    <div className="pila">
      <section className="inteligencia__encabezado">
        <div>
          <p className="inteligencia__eyebrow">Ingesta</p>
          <h2>Carga desde Agriness S4 Farm</h2>
          <p className="suave">
            La carga diaria corre sola a las 06:00 (Agriness consolida a D-1) y trae lo creado o
            corregido desde la última corrida. La carga histórica relee los eventos por fecha desde el
            día indicado; úsela la primera vez o si hubo un hueco. Al terminar, cualquiera de las dos
            reconstruye el tablero.
          </p>
        </div>
      </section>
      <AvisoError error={estado.error} />
      <AvisoError error={lanzar.error} />
      {estado.isLoading ? <Cargando texto="Consultando estado…" /> : null}
      {e ? (
        <>
          {!e.agriness_configurado ? (
            <div className="aviso aviso--advertencia">
              Faltan las credenciales de Agriness (<code>AGRINESS_*</code>) en la configuración del
              servidor. Sin ellas no se puede cargar.
            </div>
          ) : null}
          <Tarjeta
            titulo="Lanzar una carga"
            acciones={
              e.en_curso ? <Pastilla estado="warn" texto={`En curso · ${e.modo ?? ""}`} /> : <Pastilla estado="ok" texto="Libre" />
            }
          >
            <div className="porcicola__acciones-carga">
              <button
                type="button"
                className="boton boton--principal"
                disabled={e.en_curso || !e.agriness_configurado || lanzar.isPending}
                onClick={() => lanzar.mutate({ modo: "diaria" })}
              >
                Carga diaria (incremental)
              </button>
              <label className="filtros__campo">
                <span>Histórico desde</span>
                <input className="campo__control" type="date" value={desde} onChange={(ev) => setDesde(ev.target.value)} />
              </label>
              <button
                type="button"
                className="boton"
                disabled={e.en_curso || !e.agriness_configurado || lanzar.isPending || !desde}
                onClick={() => lanzar.mutate({ modo: "historico", desde })}
              >
                Carga histórica
              </button>
            </div>
            {e.iniciada_en ? (
              <p className="suave">
                Última ejecución: {e.modo} · inició {fechaHora(e.iniciada_en)}
                {e.terminada_en ? ` · terminó ${fechaHora(e.terminada_en)}` : " · en curso…"}
                {e.error ? ` · error: ${e.error}` : ""}
                {e.fallidos.length ? ` · endpoints con error: ${e.fallidos.join(", ")}` : ""}
                {Object.keys(e.filas).length
                  ? ` · filas: ${fmt(Object.values(e.filas).filter((v) => v > 0).reduce((a, b) => a + b, 0), 0)}`
                  : ""}
              </p>
            ) : null}
          </Tarjeta>
          <Tarjeta titulo={`Bitácora (${e.corridas.length} corridas recientes)`} sinRelleno>
            {e.corridas.length === 0 ? (
              <Vacio titulo="Sin corridas todavía" detalle="Lance la carga histórica para traer el año." />
            ) : (
              <div className="tabla-envoltorio porcicola__detalle">
                <table className="tabla tabla--compacta porcicola__tabla">
                  <thead>
                    <tr>
                      <th>Endpoint</th>
                      <th>Modo</th>
                      <th>Rango</th>
                      <th className="numero">Filas</th>
                      <th>Estado</th>
                      <th>Inicio</th>
                      <th>Fin</th>
                      <th>Usuario</th>
                    </tr>
                  </thead>
                  <tbody>
                    {e.corridas.map((c) => (
                      <tr key={c.id}>
                        <th scope="row">{c.endpoint}</th>
                        <td>{c.mode}</td>
                        <td>{c.start_date} → {c.end_date}</td>
                        <td className="numero">{fmt(c.rows, 0)}</td>
                        <td>
                          <Pastilla estado={c.ok ? "ok" : "bad"} texto={c.ok ? "OK" : "ERROR"} />
                          {c.error ? <small className="suave porcicola__error"> {c.error.slice(0, 140)}</small> : null}
                        </td>
                        <td>{fechaHora(c.started_at)}</td>
                        <td>{c.finished_at ? fechaHora(c.finished_at) : "—"}</td>
                        <td>{c.usuario ?? "programada"}</td>
                      </tr>
                    ))}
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
