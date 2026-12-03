import { useSearchParams } from "react-router-dom";

import { useInteligenciaAgro } from "@/api/consultasAgro";
import type { AlertaComercial } from "@/api/tiposAgro";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { Indicador } from "@/componentes/indicadores";
import {
  dinero,
  fecha,
  finDeMes,
  periodoActual,
  periodoLargo,
} from "@/utilidades/formato";

const NOMBRE_SENAL: Record<string, { texto: string; tono: string }> = {
  devolucion_neta: { texto: "Devolución neta", tono: "peligro" },
  suspendio: { texto: "Suspendió", tono: "peligro" },
  disminuyo: { texto: "Disminuyó", tono: "aviso" },
};

/** `1 al 3 de diciembre`: el tramo comparado de un mes. */
function tramo(corte: string | null, periodo: string): string {
  if (!corte) return periodoLargo(periodo);
  const dia = Number(corte.slice(8, 10));
  const mes = periodoLargo(periodo).split(" ")[0];
  return dia === 1 ? `1 de ${mes}` : `1 al ${dia} de ${mes}`;
}

/** Lleva la vista al bloque y lo resalta un instante para que se vea adónde llegó. */
function irAlBloque(id: string) {
  // Tras un cambio de filtro el bloque se vuelve a pintar; esperar un cuadro.
  window.requestAnimationFrame(() => {
    const bloque = document.getElementById(id);
    if (!bloque) return;
    bloque.scrollIntoView({ behavior: "smooth", block: "start" });
    bloque.classList.add("gerencial__bloque--resaltado");
    window.setTimeout(() => bloque.classList.remove("gerencial__bloque--resaltado"), 1800);
  });
}

const FILAS_SIN_FILTRO = 12;
const FILAS_CON_FILTRO = 40;

export function InteligenciaAgro() {
  const [parametros, setParametros] = useSearchParams();
  const periodo = parametros.get("periodo") ?? periodoActual();
  const hasta = parametros.get("hasta");
  const senal = parametros.get("senal");
  const { data, isLoading, error } = useInteligenciaAgro(periodo, hasta);
  const conteo = (tipo: string) =>
    data?.conteo_alertas[tipo] ?? data?.alertas.filter((alerta) => alerta.tipo === tipo).length ?? 0;
  const devoluciones = conteo("devolucion_neta");
  const suspendidos = conteo("suspendio");
  const disminuyeron = conteo("disminuyo");
  const alertasVisibles = senal
    ? (data?.alertas.filter((alerta) => alerta.tipo === senal) ?? []).slice(0, FILAS_CON_FILTRO)
    : (data?.alertas ?? []).slice(0, FILAS_SIN_FILTRO);

  /** La tarjeta de una señal filtra la tabla a esa señal y lleva hasta ella;
   * pulsarla de nuevo quita el filtro. */
  const verSenal = (tipo: string) => {
    const siguientes = new URLSearchParams(parametros);
    if (senal === tipo) siguientes.delete("senal");
    else siguientes.set("senal", tipo);
    setParametros(siguientes, { replace: true });
    irAlBloque("comercial-alertas");
  };

  return (
    <div className="pila">
      <section className="filtros" aria-label="Período de análisis">
        <label className="filtros__campo">
          <span>Período</span>
          <input
            className="campo__control"
            type="month"
            value={periodo}
            onChange={(evento) => {
              const siguientes = new URLSearchParams(parametros);
              siguientes.set("periodo", evento.target.value);
              siguientes.delete("hasta");
              siguientes.delete("senal");
              setParametros(siguientes, { replace: true });
            }}
          />
        </label>
        <label className="filtros__campo">
          <span>Corte</span>
          <input
            className="campo__control"
            type="date"
            value={hasta ?? ""}
            min={`${periodo}-01`}
            max={finDeMes(periodo) ?? undefined}
            onChange={(evento) => {
              const siguientes = new URLSearchParams(parametros);
              if (evento.target.value) siguientes.set("hasta", evento.target.value);
              else siguientes.delete("hasta");
              setParametros(siguientes, { replace: true });
            }}
          />
        </label>
      </section>

      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Analizando comportamiento de compra…" /> : null}
      {data && !data.disponible ? (
        <Vacio titulo="Aún no hay comparación disponible" detalle={data.mensaje} />
      ) : null}

      {data?.disponible ? (
        <>
          <section className="inteligencia__encabezado">
            <div>
              <p className="inteligencia__eyebrow">Comparación al mismo día</p>
              <h2>Prioridades para {periodoLargo(periodo)}</h2>
              <p className="suave">
                Del {tramo(data.fecha_corte, data.periodo)} frente al{" "}
                {tramo(data.fecha_corte_anterior, data.periodo_anterior)}: cada cliente se
                compara con lo que llevaba comprado a la misma altura del mes pasado.
              </p>
            </div>
          </section>

          <section className="rejilla rejilla--indicadores" aria-label="Prioridades">
            {devoluciones > 0 ? (
              <Indicador
                etiqueta="Devoluciones netas"
                valor={devoluciones}
                nota="Devolvieron más de lo que compraron en el corte."
                tono="peligro"
                alHacerClic={() => verSenal("devolucion_neta")}
                activo={senal === "devolucion_neta"}
              />
            ) : null}
            <Indicador
              etiqueta="Clientes suspendidos"
              valor={suspendidos}
              nota="Compraban a esta altura del mes pasado y aún no han pedido."
              tono="peligro"
              alHacerClic={() => verSenal("suspendio")}
              activo={senal === "suspendio"}
            />
            <Indicador
              etiqueta="Clientes con caída"
              valor={disminuyeron}
              nota="Llevan menos del 80 % de lo que llevaban al mismo día."
              tono="aviso"
              alHacerClic={() => verSenal("disminuyo")}
              activo={senal === "disminuyo"}
            />
            <Indicador
              etiqueta="Productos por recuperar"
              valor={conteo("producto_no_solicitado")}
              nota="Antes comprados, ahora ausentes del pedido."
              tono="aviso"
              alHacerClic={() => irAlBloque("comercial-productos")}
            />
            <Indicador
              etiqueta="Oportunidades"
              valor={data.oportunidades.length}
              nota="Productos con demanda que aún no compra ese cliente."
              tono="exito"
              alHacerClic={() => irAlBloque("comercial-oportunidades")}
            />
          </section>

          <Tarjeta
            id="comercial-alertas"
            titulo={
              senal
                ? `1. Recuperación prioritaria · ${NOMBRE_SENAL[senal]?.texto ?? senal}`
                : "1. Recuperación prioritaria"
            }
            descripcion={
              senal
                ? `${alertasVisibles.length} de ${conteo(senal)} clientes con esta señal, por lo que compraban.`
                : "Primero devoluciones, luego suspendidos y caídas; dentro de cada señal, por lo que compraban."
            }
            acciones={
              senal ? (
                <button type="button" className="boton" onClick={() => verSenal(senal)}>
                  Ver todas las señales
                </button>
              ) : undefined
            }
          >
            <ListaAlertas
              alertas={alertasVisibles}
              corte={data.fecha_corte}
              corteAnterior={data.fecha_corte_anterior}
            />
          </Tarjeta>

          <div className="inteligencia__dos-columnas">
            <Tarjeta
              id="comercial-productos"
              titulo="2. Productos por recuperar"
              descripcion="Comprados hasta el mismo día del mes pasado y ausentes de este."
            >
              {data.productos_no_solicitados.length === 0 ? (
                <Vacio titulo="Sin productos pendientes de recuperar" />
              ) : (
                <ul className="lista-simple">
                  {data.productos_no_solicitados.slice(0, 12).map((item) => (
                    <li key={`${item.cliente}-${item.producto}`}>
                      <span>
                        <strong>{item.cliente}</strong>
                        <span className="suave"> · {item.producto}</span>
                        <small className="inteligencia__accion-breve">{item.accion}</small>
                      </span>
                      <strong className="empujar numero">
                        {dinero(item.venta_anterior)}
                      </strong>
                    </li>
                  ))}
                </ul>
              )}
            </Tarjeta>

            <Tarjeta
              id="comercial-oportunidades"
              titulo="3. Oportunidades de venta"
              descripcion="Productos que ya tienen demanda en otros clientes."
            >
              {data.oportunidades.length === 0 ? (
                <Vacio titulo="Sin oportunidades calculadas" />
              ) : (
                <ul className="lista-simple">
                  {data.oportunidades.slice(0, 12).map((item) => (
                    <li key={`${item.cliente}-${item.producto}`}>
                      <span>
                        <strong>{item.cliente}</strong>
                        <span className="suave"> · ofrecer {item.producto}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Tarjeta>
          </div>

          <Tarjeta
            titulo="4. Plan de acción"
            descripcion="Recomendaciones automáticas basadas en las alertas de este período."
          >
            <ol className="inteligencia__plan">
              {data.recomendaciones.map((item) => (
                <li key={item.titulo}>
                  <strong>{item.titulo}</strong>
                  <span>{item.detalle}</span>
                </li>
              ))}
            </ol>
          </Tarjeta>
        </>
      ) : null}
    </div>
  );
}

function ListaAlertas({
  alertas,
  corte,
  corteAnterior,
}: {
  alertas: AlertaComercial[];
  corte: string | null;
  corteAnterior: string | null;
}) {
  if (alertas.length === 0) return <Vacio titulo="Sin señales de riesgo en este corte" />;
  const dia = corte ? Number(corte.slice(8, 10)) : null;
  const diaAnterior = corteAnterior ? Number(corteAnterior.slice(8, 10)) : null;

  return (
    <div className="tabla-envoltorio">
      <table className="tabla inteligencia__alertas">
        <thead>
          <tr>
            <th>Señal</th>
            <th>Cliente</th>
            <th className="numero">
              {diaAnterior ? `Al día ${diaAnterior}, mes anterior` : "Mes anterior"}
            </th>
            <th className="numero">{dia ? `Al día ${dia}, este mes` : "Mes actual"}</th>
            <th>Acción sugerida</th>
          </tr>
        </thead>
        <tbody>
          {alertas.map((alerta) => {
            const senal = NOMBRE_SENAL[alerta.tipo] ?? { texto: alerta.tipo, tono: "neutro" };
            return (
              <tr key={`${alerta.tipo}-${alerta.cliente}`}>
                <td>
                  <span className={`semaforo semaforo--${senal.tono}`}>{senal.texto}</span>
                </td>
                <th scope="row">
                  {alerta.cliente}
                  <small className="inteligencia__cliente-meta">
                    {alerta.vendedor ? `Vendedor: ${alerta.vendedor}` : "Sin vendedor"}
                    {alerta.ultima_compra
                      ? ` · última compra ${fecha(alerta.ultima_compra)}`
                      : null}
                    {alerta.ritmo_dias
                      ? alerta.ritmo_dias === 1
                        ? " · compra a diario"
                        : ` · compra cada ${alerta.ritmo_dias} días`
                      : null}
                  </small>
                </th>
                <td className="numero">{dinero(alerta.venta_anterior)}</td>
                <td className={`numero${alerta.venta_actual.startsWith("-") ? " negativo" : ""}`}>
                  {dinero(alerta.venta_actual)}
                </td>
                <td className="inteligencia__accion">
                  <p>{alerta.accion}</p>
                  {alerta.productos.length > 0 ? (
                    <ul className="inteligencia__productos">
                      {alerta.productos.map((producto) => (
                        <li key={producto.producto}>
                          <span>{producto.producto}</span>
                          <span className="numero suave">
                            {dinero(producto.venta_anterior)} → {dinero(producto.venta_actual)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
