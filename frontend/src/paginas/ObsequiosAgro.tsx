import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useObsequiosAgro } from "@/api/consultasAgro";
import type { FilaObsequiosRanking } from "@/api/tiposAgro";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { Indicador } from "@/componentes/indicadores";
import {
  dinero,
  kilos,
  mesCorto,
  numero,
  periodoActual,
  periodoLargo,
  porcentaje,
  proporcionParaGrafico,
} from "@/utilidades/formato";

const FILAS_DETALLE = 200;

/** «enero a diciembre de 2026» o «noviembre de 2025 a marzo de 2026». */
function rango(inicio: string, fin: string): string {
  if (inicio === fin) return periodoLargo(inicio);
  const [mesInicio, , anioInicio] = periodoLargo(inicio).split(" ");
  const largoFin = periodoLargo(fin);
  return anioInicio === largoFin.split(" ")[2]
    ? `${mesInicio} a ${largoFin}`
    : `${periodoLargo(inicio)} a ${largoFin}`;
}

function cantidadDe(fila: { kilos: string; unidades: string }): string {
  const partes: string[] = [];
  if (Number(fila.kilos) !== 0) partes.push(kilos(fila.kilos));
  if (Number(fila.unidades) !== 0) partes.push(`${numero(fila.unidades)} und`);
  return partes.length ? partes.join(" · ") : "—";
}

export function ObsequiosAgro() {
  const [parametros, setParametros] = useSearchParams();
  const actual = periodoActual();
  const periodoInicio = parametros.get("desde") ?? `${actual.slice(0, 4)}-01`;
  const periodoFin = parametros.get("hasta") ?? actual;
  const centro = parametros.get("centro");
  const [busqueda, setBusqueda] = useState("");

  const { data, isLoading, error } = useObsequiosAgro({
    periodo_inicio: periodoInicio,
    periodo_fin: periodoFin,
    centro,
  });

  const cambiar = (clave: string, valor: string) => {
    const siguientes = new URLSearchParams(parametros);
    if (valor) siguientes.set(clave, valor);
    else siguientes.delete(clave);
    setParametros(siguientes, { replace: true });
  };

  const maximoMes = useMemo(
    () => Math.max(0, ...(data?.por_mes.map((m) => Number(m.costo)) ?? [])),
    [data],
  );
  const detalle = useMemo(() => {
    const filas = data?.detalle ?? [];
    const texto = busqueda.trim().toLowerCase();
    if (!texto) return filas;
    return filas.filter(
      (f) =>
        f.cliente.toLowerCase().includes(texto) ||
        f.descripcion.toLowerCase().includes(texto) ||
        f.nit.includes(texto),
    );
  }, [data, busqueda]);

  const mesesConObsequio = data?.por_mes.filter((m) => Number(m.costo) !== 0).length ?? 0;

  return (
    <div className="pila">
      <section className="filtros" aria-label="Rango y centro">
        <label className="filtros__campo">
          <span>Desde</span>
          <input
            className="campo__control"
            type="month"
            value={periodoInicio}
            max={periodoFin}
            onChange={(evento) => cambiar("desde", evento.target.value)}
          />
        </label>
        <label className="filtros__campo">
          <span>Hasta</span>
          <input
            className="campo__control"
            type="month"
            value={periodoFin}
            min={periodoInicio}
            onChange={(evento) => cambiar("hasta", evento.target.value)}
          />
        </label>
        <label className="filtros__campo">
          <span>Centro de operación</span>
          <select
            className="campo__control"
            value={centro ?? ""}
            onChange={(evento) => cambiar("centro", evento.target.value)}
          >
            <option value="">Todos</option>
            {(data?.centros ?? []).map((c) => (
              <option key={c.clave} value={c.clave}>
                {c.nombre}
              </option>
            ))}
          </select>
        </label>
      </section>

      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Consultando obsequios en SIESA…" /> : null}

      {data ? (
        <>
          <section className="inteligencia__encabezado">
            <div>
              <p className="inteligencia__eyebrow">Obsequios a clientes</p>
              <h2>{rango(data.periodo_inicio, data.periodo_fin)}</h2>
              <p className="suave">
                Lo entregado sin cobrar, valorado a costo. Estas líneas se marcan al ingerir
                la venta y quedan fuera de todos los reportes: no suman pesos, kilos ni costo.
                El porcentaje lo compara con la venta facturada del mismo rango
                {data.centro ? " y centro" : ""}; cantidades en kilos o unidades según el
                ítem.
              </p>
            </div>
          </section>

          <section className="rejilla rejilla--indicadores" aria-label="Totales">
            <Indicador
              etiqueta="Costo obsequiado"
              valor={dinero(data.total_costo)}
              tamano="mediano"
              nota={`${mesesConObsequio} de ${data.por_mes.length} meses con obsequios.`}
              tono="peligro"
            />
            <Indicador
              etiqueta="Sobre la venta"
              valor={porcentaje(data.porcentaje_venta, 2)}
              nota={
                data.venta
                  ? `Venta facturada ${dinero(data.venta)}${
                      data.meses_sin_venta
                        ? `; ${data.meses_sin_venta} ${data.meses_sin_venta === 1 ? "mes" : "meses"} sin venta ingerida quedan fuera.`
                        : "."
                    }`
                  : "Sin venta ingerida en el rango para comparar."
              }
              tono="aviso"
            />
            <Indicador
              etiqueta="Kilos obsequiados"
              valor={kilos(data.total_kilos)}
              nota="Ítems que se miden en kilogramos."
            />
            <Indicador
              etiqueta="Unidades obsequiadas"
              valor={numero(data.total_unidades)}
              nota="Ítems que se miden por unidad."
            />
            <Indicador
              etiqueta="Clientes beneficiados"
              valor={numero(data.clientes)}
              nota={`${numero(data.items)} ítems distintos.`}
              tono="exito"
            />
          </section>

          <Tarjeta
            titulo="Por mes"
            descripcion="Cuánto costó lo obsequiado cada mes y qué parte de la venta representa."
            sinRelleno
          >
            {data.total_costo === "0" || Number(data.total_costo) === 0 ? (
              <Vacio
                titulo="Sin obsequios en este rango"
                detalle="SIESA no registra entregas sin cobro para los meses consultados."
              />
            ) : (
              <div className="tabla-envoltorio">
                <table className="tabla obsequios__meses">
                  <thead>
                    <tr>
                      <th>Mes</th>
                      <th className="numero">Costo</th>
                      <th>Peso en el rango</th>
                      <th className="numero">Venta</th>
                      <th className="numero">Sobre la venta</th>
                      <th className="numero">Cantidad</th>
                      <th className="numero">Clientes</th>
                      <th className="numero">Ítems</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.por_mes.map((mes) => (
                      <tr key={mes.periodo} className={Number(mes.costo) === 0 ? "suave" : ""}>
                        <th scope="row">{periodoLargo(mes.periodo)}</th>
                        <td className="numero">{dinero(mes.costo)}</td>
                        <td>
                          <div className="obsequios__barra" aria-hidden="true">
                            <span
                              style={{
                                width: `${proporcionParaGrafico(mes.costo, maximoMes) * 100}%`,
                              }}
                            />
                          </div>
                        </td>
                        <td className="numero">{mes.venta ? dinero(mes.venta) : "—"}</td>
                        <td className="numero">{porcentaje(mes.porcentaje_venta, 2)}</td>
                        <td className="numero">{cantidadDe(mes)}</td>
                        <td className="numero">{mes.clientes || "—"}</td>
                        <td className="numero">{mes.items || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr>
                      <th>Total</th>
                      <th className="numero">{dinero(data.total_costo)}</th>
                      <th />
                      <th className="numero">{data.venta ? dinero(data.venta) : "—"}</th>
                      <th className="numero">{porcentaje(data.porcentaje_venta, 2)}</th>
                      <th className="numero">
                        {cantidadDe({ kilos: data.total_kilos, unidades: data.total_unidades })}
                      </th>
                      <th className="numero">{data.clientes}</th>
                      <th className="numero">{data.items}</th>
                    </tr>
                  </tfoot>
                </table>
              </div>
            )}
          </Tarjeta>

          <div className="inteligencia__dos-columnas">
            <Tarjeta
              titulo="Qué se obsequia"
              descripcion="Ítems ordenados por costo; la contraparte es a cuántos clientes llegó."
              sinRelleno
            >
              <Ranking filas={data.por_item} contraparte="clientes" />
            </Tarjeta>
            <Tarjeta
              titulo="A quién se obsequia"
              descripcion="Clientes ordenados por costo recibido; la contraparte es cuántos ítems distintos."
              sinRelleno
            >
              <Ranking filas={data.por_cliente} contraparte="ítems" />
            </Tarjeta>
          </div>

          {data.por_centro.length > 1 ? (
            <Tarjeta titulo="Por centro de operación" sinRelleno>
              <Ranking filas={data.por_centro} contraparte="clientes" />
            </Tarjeta>
          ) : null}

          <Tarjeta
            titulo="Detalle"
            descripcion={`${numero(detalle.length)} registros de mes, ítem, cliente y centro, de mayor a menor costo.`}
            acciones={
              <input
                className="campo__control"
                type="search"
                placeholder="Buscar cliente, ítem o NIT"
                value={busqueda}
                onChange={(evento) => setBusqueda(evento.target.value)}
                aria-label="Buscar en el detalle"
              />
            }
            sinRelleno
          >
            {detalle.length === 0 ? (
              <Vacio titulo="Sin registros que coincidan" />
            ) : (
              <div className="tabla-envoltorio obsequios__detalle">
                <table className="tabla tabla--compacta">
                  <thead>
                    <tr>
                      <th>Mes</th>
                      <th>Ítem</th>
                      <th>Cliente</th>
                      <th>NIT</th>
                      <th>Centro</th>
                      <th className="numero">Cantidad</th>
                      <th className="numero">Costo</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detalle.slice(0, FILAS_DETALLE).map((fila) => (
                      <tr key={`${fila.periodo}-${fila.item}-${fila.nit}-${fila.centro}`}>
                        <td>{mesCorto(fila.periodo)} {fila.periodo.slice(0, 4)}</td>
                        <td>
                          {fila.descripcion}
                          <span className="suave mono"> {fila.item}</span>
                        </td>
                        <td>{fila.cliente}</td>
                        <td className="mono">{fila.nit}</td>
                        <td>{fila.centro_nombre}</td>
                        <td className="numero">
                          {fila.unidad === "KG"
                            ? kilos(fila.cantidad, 1)
                            : `${numero(fila.cantidad)} und`}
                        </td>
                        <td className="numero">{dinero(fila.costo)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {detalle.length > FILAS_DETALLE ? (
                  <p className="suave obsequios__nota">
                    Se muestran los {FILAS_DETALLE} registros de mayor costo; afine la búsqueda
                    para ver el resto.
                  </p>
                ) : null}
              </div>
            )}
          </Tarjeta>
        </>
      ) : null}
    </div>
  );
}

function Ranking({
  filas,
  contraparte,
}: {
  filas: FilaObsequiosRanking[];
  contraparte: string;
}) {
  if (filas.length === 0) return <Vacio titulo="Sin datos en el rango" />;
  const maximo = Math.max(...filas.map((f) => Number(f.participacion)));
  return (
    <ol className="obsequios__ranking">
      {filas.map((fila, indice) => (
        <li key={fila.clave}>
          <span className="obsequios__posicion">{indice + 1}</span>
          <div className="obsequios__ranking-cuerpo">
            <div className="obsequios__ranking-linea">
              <strong>{fila.nombre}</strong>
              <strong className="numero">{dinero(fila.costo)}</strong>
            </div>
            <div className="obsequios__barra" aria-hidden="true">
              <span
                style={{ width: `${proporcionParaGrafico(fila.participacion, maximo) * 100}%` }}
              />
            </div>
            <small className="suave">
              {porcentaje(fila.participacion, 1)} del costo · {cantidadDe(fila)} ·{" "}
              {fila.contrapartes} {contraparte}
            </small>
          </div>
        </li>
      ))}
    </ol>
  );
}
