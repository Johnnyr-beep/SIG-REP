import { Tarjeta } from "@/componentes/comunes";
import {
  COLORES,
  COLOR_UNIDAD,
  LOTES_TARJETAS,
  bloqueLotes,
  etiquetaPeriodo,
  exportarCsv,
  faseUnidad,
  fmt,
  loteElegido,
  mesAnterior,
  mesCorto,
  semaforo,
} from "@/componentes/porcicola/base";
import { Grafico, opcionLineas, opcionPareto } from "@/componentes/porcicola/Grafico";
import { Pastilla, PuntoUnidad, TarjetaKpi, useTablero } from "@/componentes/porcicola/tablero";
import type { FasePorcicola, LoteFicha } from "@/api/tiposPorcicola";

export function LotesPorcicola({ fase }: { fase: FasePorcicola }) {
  const { datos, filtros } = useTablero();
  const precebo = fase === "precebo";
  const unidades = precebo ? ["total", "ucc", "magua"] : ["total", "gloria", "magua"];
  // La Gloria no tiene precebo ni UCC ceba: con esa granja elegida se muestra el total de la fase.
  const unidad = unidades.includes(filtros.unidad) ? filtros.unidad : "total";
  const granjaSinFase = filtros.unidad !== "" && filtros.unidad !== "total" && unidad === "total";
  const B = faseUnidad(datos, fase, unidad);
  const b = bloqueLotes(datos, fase, unidad, filtros.periodo);
  const mes = (m: string) => B.mensual[m] ?? {};
  const previo = mesAnterior(filtros.periodo, datos);
  const pb = previo ? (B.mensual[previo] ?? {}) : null;
  const prefijo = precebo ? "nursery_" : "finishing_";
  const claveMeta = (k: string | null) => (k ? `${prefijo}${k}` : null);
  const meses = Object.keys(B.mensual).sort();
  const loteFiltro = loteElegido(datos, filtros);
  const lotes = loteFiltro ? B.lotes.filter((l) => l.uuid === loteFiltro.ficha.uuid) : B.lotes;
  const evaluables = lotes.filter((l) => l.evaluable);
  const metas = datos.metas;
  const metaGdp = metas[`${prefijo}gdp`];
  const metaCa = metas[`${prefijo}ca`];
  const metaMort = metas[`${prefijo}mort`];

  const titulo = precebo
    ? "Precebo · lotes nursery de la UCC y La Magua (excluye tránsitos de destete; wean-to-finish se analiza en Ceba)"
    : "Ceba · La Gloria y La Magua (incluye lotes nursery que llegan a peso de sacrificio = wean-to-finish)";

  const KA = datos.lotes.kpi_agriness[precebo ? "nursery" : "finishing"];
  const unidadKpi = unidad === "total" ? (precebo ? "magua" : "gloria") : unidad;
  const kk = KA[unidadKpi] ?? {};
  const km = Object.keys(kk).sort();

  return (
    <>
      <p className="suave porcicola__leyenda">
        {titulo}. Inventario estimado en lotes abiertos: <strong>{fmt(B.inventario_estimado, 0)}</strong> animales.
        {granjaSinFase ? (
          <>
            {" "}
            <strong>
              {datos.unidades[filtros.unidad as keyof typeof datos.unidades]?.nombre ?? filtros.unidad} no tiene{" "}
              {precebo ? "precebo" : "ceba"}
            </strong>
            : se muestra el total de la fase.
          </>
        ) : null}
      </p>
      <h2 className="porcicola__titulo-seccion">
        {precebo ? "Precebo" : "Ceba"} — {unidad === "total" ? "todas las unidades" : (datos.unidades[unidad as keyof typeof datos.unidades]?.nombre ?? unidad)} ·{" "}
        {etiquetaPeriodo(filtros.periodo, datos)}
      </h2>
      <section className="rejilla rejilla--indicadores porcicola__kpis">
        {LOTES_TARJETAS.map(([t, clave, u, mk, dec]) => (
          <TarjetaKpi
            key={clave}
            titulo={t}
            valor={b[clave]}
            unidad={u}
            claveMeta={claveMeta(mk)}
            decimales={dec}
            fuente="lotes"
            anterior={pb ? pb[clave] : null}
            serie={meses.map((m) => [m, mes(m)[clave] ?? null])}
          />
        ))}
      </section>

      {!precebo ? (
        <Tarjeta titulo={`Comparativo por unidad · ${etiquetaPeriodo(filtros.periodo, datos)}`} sinRelleno>
          <div className="tabla-envoltorio">
            <table className="tabla tabla--compacta porcicola__tabla">
              <thead>
                <tr>
                  <th>Unidad</th>
                  <th className="numero">Lotes eval.</th>
                  <th className="numero">Animales</th>
                  <th className="numero">Peso ini.</th>
                  <th className="numero">Peso fin</th>
                  <th className="numero">Días</th>
                  <th className="numero">GDP g/d</th>
                  <th className="numero">CA</th>
                  <th className="numero">% Mort.</th>
                  <th className="numero">Consumo/animal</th>
                  <th className="numero">Entradas</th>
                  <th className="numero">Salidas</th>
                  <th className="numero">Muertes</th>
                </tr>
              </thead>
              <tbody>
                {["gloria", "magua", "total"].map((u) => {
                  const x = bloqueLotes(datos, "ceba", u, filtros.periodo);
                  return (
                    <tr key={u} className={u === "total" ? "fila-total" : ""}>
                      <th scope="row">
                        {u === "total" ? "Total Ceba" : (
                          <>
                            <PuntoUnidad unidad={u} />
                            {datos.unidades[u as keyof typeof datos.unidades]?.corto ?? u}
                          </>
                        )}
                      </th>
                      <td className="numero">{x.lotes_cerrados ?? 0}</td>
                      <td className="numero">{fmt(x.animales_evaluados, 0)}</td>
                      <td className="numero">{fmt(x.peso_entrada_lotes, 1)}</td>
                      <td className="numero">{fmt(x.peso_salida_lotes, 1)}</td>
                      <td className="numero">{fmt(x.dias, 0)}</td>
                      <td className={`numero porcicola__celda--${semaforo(x.gdp, metas.finishing_gdp)}`}><strong>{fmt(x.gdp, 0)}</strong></td>
                      <td className={`numero porcicola__celda--${semaforo(x.ca, metas.finishing_ca)}`}><strong>{fmt(x.ca, 2)}</strong></td>
                      <td className={`numero porcicola__celda--${semaforo(x.pct_mortalidad, metas.finishing_mort)}`}><strong>{fmt(x.pct_mortalidad, 1)}</strong></td>
                      <td className="numero">{fmt(x.alimento_animal, 1)}</td>
                      <td className="numero">{fmt(x.entradas, 0)}</td>
                      <td className="numero">{fmt(x.salidas, 0)}</td>
                      <td className="numero">{fmt(x.muertes, 0)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Tarjeta>
      ) : null}

      <div className="inteligencia__dos-columnas porcicola__tres">
        <Tarjeta titulo="Entradas, salidas y muertes por mes">
          <Grafico
            opcion={{
              tooltip: { trigger: "axis" },
              legend: { bottom: 0 },
              grid: { left: 50, right: 20, bottom: 40, top: 20 },
              xAxis: { type: "category", data: meses.map(mesCorto) },
              yAxis: {},
              series: [
                { name: "Entradas", type: "bar", data: meses.map((m) => mes(m).entradas ?? null), color: COLORES.azul },
                { name: "Salidas", type: "bar", data: meses.map((m) => mes(m).salidas ?? null), color: COLORES.verde },
                { name: "Muertes", type: "bar", data: meses.map((m) => mes(m).muertes ?? null), color: COLORES.rojo },
              ],
            }}
          />
        </Tarjeta>
        <Tarjeta titulo="GDP y CA de lotes evaluables (por mes de cierre)">
          <Grafico
            opcion={opcionLineas(
              meses.map(mesCorto),
              [
                { name: "GDP g/d", data: meses.map((m) => mes(m).gdp ?? null), color: COLORES.marca },
                { name: "CA", data: meses.map((m) => mes(m).ca ?? null), yAxisIndex: 1, color: COLORES.azul },
              ],
              [{ name: "GDP", scale: true }, { name: "CA", scale: true }],
              [
                ...(metaGdp ? [{ name: "GDP", y: metaGdp.meta, color: COLORES.marca }] : []),
                ...(metaCa ? [{ name: "CA", y: metaCa.meta, yi: 1, color: COLORES.azul }] : []),
              ],
            )}
          />
        </Tarjeta>
        <Tarjeta titulo="Dispersión por lote: GDP vs % mortalidad (tamaño = animales · color = unidad)">
          <Grafico
            opcion={{
              tooltip: {
                formatter: (params) => {
                  const p = Array.isArray(params) ? params[0] : params;
                  const d = (p?.data ?? []) as unknown[];
                  return `${String(d[3])} · ${p?.seriesName ?? ""}<br>GDP ${String(d[0])} g/d · mort ${String(d[1])} % · ${String(d[2])} animales · CA ${String(d[4] ?? "—")}`;
                },
              },
              xAxis: { name: "GDP g/d", scale: true },
              yAxis: { name: "% mort.", scale: true },
              grid: { left: 50, right: 20, bottom: 40, top: 30 },
              legend: { bottom: 0 },
              series: [...new Set(evaluables.map((l) => l.unidad))].filter((u): u is NonNullable<typeof u> => u !== null).map((u) => ({
                name: datos.unidades[u]?.corto ?? u,
                type: "scatter",
                color: COLOR_UNIDAD[u],
                symbolSize: (d: number[]) => Math.max(8, (d[2] ?? 0) / 25),
                data: evaluables.filter((l) => l.unidad === u).map((l) => [l.gdp, l.pct_mortalidad, l.entradas, l.lote, l.ca]),
              })),
            }}
          />
        </Tarjeta>
        <Tarjeta titulo="Pareto · causas de muerte en lotes">
          <Grafico opcion={opcionPareto(B.causas_muerte)} />
        </Tarjeta>
        <Tarjeta titulo="Alimento registrado por mes (kg) · consumo por fase">
          <Grafico
            opcion={{
              tooltip: { trigger: "axis" },
              grid: { left: 60, right: 20, bottom: 30, top: 20 },
              xAxis: { type: "category", data: meses.map(mesCorto) },
              yAxis: { name: "kg" },
              series: [{ type: "bar", data: meses.map((m) => mes(m).alimento_kg ?? null), color: COLORES.marca }],
            }}
          />
        </Tarjeta>
        <Tarjeta titulo="KPIs Agriness de la fase (referencia; con vacíos)">
          <Grafico
            opcion={{
              tooltip: { trigger: "axis" },
              legend: { bottom: 0 },
              grid: { left: 50, right: 50, bottom: 40, top: 20 },
              xAxis: { type: "category", data: km.map(mesCorto) },
              yAxis: [{ name: "g/d · %" }, { name: "CA" }],
              series: [
                {
                  name: `GDP ${datos.unidades[unidadKpi as keyof typeof datos.unidades]?.corto ?? ""} (A)`,
                  type: "line",
                  connectNulls: true,
                  data: km.map((m) => {
                    const v = kk[m]?.DAILY_WEIGHT_GAIN_STAGE;
                    return v != null ? Math.round(v * 1000) : null;
                  }),
                  color: COLORES.marca,
                },
                { name: "% Mort. (A)", type: "line", connectNulls: true, data: km.map((m) => kk[m]?.RATE_MORTALITY_INPLACE_STAGE ?? null), color: COLORES.rojo },
                { name: "CA (A)", type: "line", yAxisIndex: 1, connectNulls: true, data: km.map((m) => kk[m]?.FEED_CONVERSION_RATIO_STAGE ?? null), color: COLORES.azul },
              ],
            }}
          />
        </Tarjeta>
      </div>

      <Tarjeta
        titulo={loteFiltro ? `Lote ${loteFiltro.ficha.lote} en la tabla de ${precebo ? "precebo" : "ceba"}` : `Tabla de lotes (${lotes.length})`}
        descripcion={
          loteFiltro && lotes.length === 0
            ? `El lote elegido pertenece a ${loteFiltro.fase === "precebo" ? "Precebo" : "Ceba"}; quite el filtro de lote o cambie de pestaña.`
            : undefined
        }
        acciones={
          <button type="button" className="boton boton--pequeno" onClick={() => exportarCsv(`porcicola_lotes_${fase}`, lotes)}>
            ⬇ CSV
          </button>
        }
        sinRelleno
      >
        <div className="tabla-envoltorio porcicola__detalle">
          <table className="tabla tabla--compacta porcicola__tabla">
            <thead>
              <tr>
                <th>Lote</th>
                <th>Unidad</th>
                <th>Instalación</th>
                <th>Origen</th>
                <th>Estado</th>
                <th>Entrada</th>
                <th>Salida</th>
                <th className="numero">Entradas</th>
                <th className="numero">Salidas</th>
                <th className="numero">Muertes</th>
                <th className="numero">Saldo</th>
                <th className="numero">Edad ini.</th>
                <th className="numero">Edad fin</th>
                <th className="numero">Peso ini.</th>
                <th className="numero">Peso fin</th>
                <th className="numero">Días</th>
                <th className="numero">GDP</th>
                <th className="numero">Alim./animal</th>
                <th className="numero">CA</th>
                <th className="numero">% Mort.</th>
              </tr>
            </thead>
            <tbody>
              {lotes.map((l: LoteFicha) => (
                <tr key={l.uuid} className={l.transito ? "porcicola__fila--transito" : ""}>
                  <th scope="row">
                    {l.lote}
                    {l.stage === "nursery" && !precebo ? <small className="suave"> w2f</small> : null}
                  </th>
                  <td>
                    <PuntoUnidad unidad={l.unidad} />
                    {l.unidad ? (datos.unidades[l.unidad]?.corto ?? l.unidad) : ""}
                  </td>
                  <td>{l.instalacion ?? ""}</td>
                  <td>{(l.origen ?? "").slice(0, 22)}</td>
                  <td>
                    {l.transito ? <Pastilla estado="na" texto="Tránsito" /> : <Pastilla estado={l.estado === "Abierto" ? "ok" : "na"} texto={l.estado} />}
                  </td>
                  <td>{l.fecha_entrada ?? ""}</td>
                  <td>{l.fecha_salida ?? ""}</td>
                  <td className="numero">{fmt(l.entradas, 0)}</td>
                  <td className="numero">{fmt(l.salidas, 0)}</td>
                  <td className="numero">{fmt(l.muertes, 0)}</td>
                  <td className="numero">{fmt(l.saldo, 0)}</td>
                  <td className="numero">{fmt(l.edad_entrada, 0)}</td>
                  <td className="numero">{fmt(l.edad_salida, 0)}</td>
                  <td className="numero">{fmt(l.peso_entrada, 2)}</td>
                  <td className="numero">{fmt(l.peso_salida, 1)}</td>
                  <td className="numero">{fmt(l.dias, 0)}</td>
                  <td className={`numero ${l.evaluable ? `porcicola__celda--${semaforo(l.gdp, metaGdp)}` : ""}`}><strong>{fmt(l.gdp, 0)}</strong></td>
                  <td className="numero">{fmt(l.alimento_animal, 1)}</td>
                  <td className={`numero ${l.evaluable ? `porcicola__celda--${semaforo(l.ca, metaCa)}` : ""}`}><strong>{fmt(l.ca, 2)}</strong></td>
                  <td className={`numero ${!l.transito ? `porcicola__celda--${semaforo(l.pct_mortalidad, metaMort)}` : ""}`}><strong>{fmt(l.pct_mortalidad, 1)}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Tarjeta>
    </>
  );
}
