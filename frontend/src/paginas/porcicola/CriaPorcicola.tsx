import { Tarjeta } from "@/componentes/comunes";
import {
  COLORES,
  CRIA_MATERNIDAD,
  CRIA_PLANTEL,
  CRIA_REPRODUCCION,
  ESTADO_REPRODUCTIVO,
  bloqueCria,
  bloqueCriaAnterior,
  etiquetaPeriodo,
  exportarCsv,
  fmt,
  mesCorto,
  mesesDe,
  semaforo,
} from "@/componentes/porcicola/base";
import { Grafico, opcionLineas, opcionPareto } from "@/componentes/porcicola/Grafico";
import { Pastilla, TarjetasCria, useTablero } from "@/componentes/porcicola/tablero";

export function CriaPorcicola() {
  const { datos, filtros } = useTablero();
  const C = datos.cria;
  const c = bloqueCria(filtros.periodo, datos);
  const p = bloqueCriaAnterior(filtros.periodo, datos);
  const meses = mesesDe(datos);
  const M = meses.map((m) => C.mensual[m] ?? {});
  const metas = datos.metas;
  const primerMes = meses[0];
  const causas = Object.keys((primerMes ? C.dnp_causa[primerMes] : undefined) ?? {});
  const metaMort = metas.pct_mort_predestete;
  const inv = C.inventario;
  const otraGranja =
    filtros.unidad && filtros.unidad !== "total" && filtros.unidad !== "ucc"
      ? (datos.unidades[filtros.unidad as keyof typeof datos.unidades]?.nombre ?? filtros.unidad)
      : null;

  return (
    <>
      <p className="suave porcicola__leyenda">
        Unidad de Cría (UCC) · GRANJA SABROSA · Sitio 1 · única granja de cría. Indicadores calculados
        desde los eventos de Agriness; los marcados (A) provienen de los KPIs de Agriness.
        {otraGranja ? (
          <>
            {" "}
            <strong>{otraGranja} no tiene cría</strong>: esta vista siempre muestra la UCC.
          </>
        ) : null}
      </p>
      <h2 className="porcicola__titulo-seccion">Plantel y productividad</h2>
      <TarjetasCria defs={CRIA_PLANTEL} actual={c} anterior={p} />
      <h2 className="porcicola__titulo-seccion">Maternidad</h2>
      <TarjetasCria defs={CRIA_MATERNIDAD} actual={c} anterior={p} />
      <h2 className="porcicola__titulo-seccion">Reproducción y días no productivos</h2>
      <TarjetasCria defs={CRIA_REPRODUCCION} actual={c} anterior={p} />

      <div className="inteligencia__dos-columnas">
        <Tarjeta titulo="Nacidos vivos y destetados/hembra por mes">
          <Grafico
            opcion={opcionLineas(
              meses.map(mesCorto),
              [
                { name: "Nacidos vivos", data: M.map((x) => x.nacidos_vivos ?? null), color: COLORES.marca },
                { name: "Nacidos totales", data: M.map((x) => x.nacidos_totales ?? null), color: COLORES.marca2, lineStyle: { type: "dotted" } },
                { name: "Destetados/hembra", data: M.map((x) => x.destetados_hembra ?? null), color: COLORES.azul },
              ],
              [{ min: 6, scale: true }],
              [
                ...(metas.nacidos_vivos ? [{ name: "NV", y: metas.nacidos_vivos.meta, color: COLORES.marca }] : []),
                ...(metas.destetados_hembra ? [{ name: "dest/h", y: metas.destetados_hembra.meta, color: COLORES.azul }] : []),
              ],
            )}
          />
        </Tarjeta>
        <Tarjeta
          titulo="Días no productivos atribuibles por causa (suma de días/mes)"
          pie={
            <span className="suave">
              Repetición/aborto/vacía: días de gestación perdidos; muerte/descarte gestante: días desde
              el último servicio. IDS parcial (campo poco diligenciado).
            </span>
          }
        >
          <Grafico
            opcion={{
              tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
              legend: { bottom: 0, type: "scroll" },
              grid: { left: 50, right: 20, bottom: 40, top: 20 },
              xAxis: { type: "category", data: meses.map(mesCorto) },
              yAxis: { name: "días" },
              series: causas.map((k) => ({
                name: k,
                type: "bar",
                stack: "d",
                data: meses.map((m) => C.dnp_causa[m]?.[k] ?? 0),
                emphasis: { focus: "series" },
              })),
            }}
          />
        </Tarjeta>
        <Tarjeta titulo={`Embudo reproductivo · ${etiquetaPeriodo(filtros.periodo, datos)}`}>
          <Grafico
            opcion={{
              tooltip: { trigger: "item" },
              series: [
                {
                  type: "funnel",
                  left: "8%",
                  width: "84%",
                  top: 10,
                  bottom: 10,
                  sort: "descending",
                  gap: 3,
                  label: { position: "inside", formatter: "{b}\n{c}" },
                  data: [
                    { name: "Servicios", value: c.servicios ?? 0 },
                    {
                      name: "Servicios − pérdidas",
                      value: Math.max(0, (c.servicios ?? 0) - (c.repeticiones ?? 0) - (c.abortos ?? 0) - (c.detectadas_vacias ?? 0)),
                    },
                    { name: "Partos", value: c.partos ?? 0 },
                    { name: "Destetes totales", value: c.destetes ?? 0 },
                  ],
                  color: [COLORES.marca, "#9a3a46", COLORES.marca2, "#dca2a9"],
                },
              ],
            }}
          />
        </Tarjeta>
        <Tarjeta titulo={`Plantel activo por estado y por ciclo (foto ${inv.fecha ?? "—"})`}>
          <Grafico
            opcion={{
              tooltip: {},
              legend: { bottom: 0 },
              series: [
                {
                  type: "pie",
                  radius: ["35%", "60%"],
                  center: ["28%", "45%"],
                  label: { formatter: "{b}\n{c}" },
                  data: Object.entries(inv.por_estado ?? {}).map(([k, v]) => ({ name: ESTADO_REPRODUCTIVO[k] ?? k, value: v })),
                },
                {
                  type: "bar",
                  xAxisIndex: 0,
                  yAxisIndex: 0,
                  data: Object.values(inv.por_ciclo ?? {}),
                  color: COLORES.marca,
                  label: { show: true, position: "top", fontSize: 10 },
                },
              ],
              grid: { left: "56%", right: 20, top: 30, bottom: 40 },
              xAxis: { type: "category", data: Object.keys(inv.por_ciclo ?? {}).map((k) => `C${k}`), name: "ciclo" },
              yAxis: { name: "hembras" },
            }}
          />
        </Tarjeta>
        <Tarjeta titulo="Pareto · causas de muerte de lechones en maternidad">
          <Grafico opcion={opcionPareto(C.pareto_muerte_lechones)} />
        </Tarjeta>
        <Tarjeta titulo="Indicadores por ciclo (paridad)">
          <Grafico
            opcion={{
              tooltip: { trigger: "axis" },
              legend: { bottom: 0 },
              grid: { left: 50, right: 50, bottom: 40, top: 20 },
              xAxis: { type: "category", data: C.paridad.map((x) => x.ciclo) },
              yAxis: [{ name: "lechones", scale: true }, { name: "partos" }],
              series: [
                { name: "Nacidos vivos", type: "bar", data: C.paridad.map((x) => x.nacidos_vivos), color: COLORES.marca },
                { name: "Destetados/hembra", type: "bar", data: C.paridad.map((x) => x.destetados_hembra), color: COLORES.azul },
                { name: "Partos", type: "line", yAxisIndex: 1, data: C.paridad.map((x) => x.partos), color: COLORES.gris },
              ],
            }}
          />
        </Tarjeta>
        <Tarjeta titulo="Mortalidad pre-destete y muertes por mes">
          <Grafico
            opcion={{
              tooltip: { trigger: "axis" },
              legend: { bottom: 0 },
              grid: { left: 50, right: 50, bottom: 40, top: 20 },
              xAxis: { type: "category", data: meses.map(mesCorto) },
              yAxis: [{ name: "%" }, { name: "muertes" }],
              series: [
                { name: "% Mort. pre-destete", type: "line", data: M.map((x) => x.pct_mort_predestete ?? null), color: COLORES.marca, symbolSize: 6 },
                ...(metaMort
                  ? [{ name: "Meta", type: "line" as const, data: meses.map(() => metaMort.meta), lineStyle: { type: "dashed" as const }, symbol: "none", color: COLORES.gris }]
                  : []),
                { name: "Muertes lechones", type: "bar", yAxisIndex: 1, data: M.map((x) => x.muertes_lechones ?? null), color: "#dca2a9" },
              ],
            }}
          />
        </Tarjeta>
        <Tarjeta titulo="Salidas de hembras por causa (descartes)">
          <Grafico opcion={opcionPareto(C.pareto_descartes)} />
        </Tarjeta>
      </div>

      <Tarjeta
        titulo="Detalle por banda (grupo de servicio en Agriness)"
        acciones={
          <button type="button" className="boton boton--pequeno" onClick={() => exportarCsv("porcicola_bandas", C.bandas)}>
            ⬇ CSV
          </button>
        }
        sinRelleno
      >
        <div className="tabla-envoltorio porcicola__detalle">
          <table className="tabla tabla--compacta porcicola__tabla">
            <thead>
              <tr>
                <th>Banda</th>
                <th>Inicio servicios</th>
                <th className="numero">Servidas</th>
                <th className="numero">Repeticiones</th>
                <th className="numero">Partos</th>
                <th className="numero">Tasa parición</th>
                <th className="numero">Nac. totales</th>
                <th className="numero">Nac. vivos</th>
                <th className="numero">% N. muertos</th>
                <th className="numero">% Momias</th>
                <th className="numero">Destetados</th>
                <th className="numero">Dest./hembra</th>
                <th className="numero">Peso dest.</th>
                <th className="numero">Edad dest.</th>
                <th className="numero">Mort. pre-d.</th>
                <th>Lote destino</th>
                <th>Estado</th>
              </tr>
            </thead>
            <tbody>
              {C.bandas.map((b) => (
                <tr key={b.banda}>
                  <th scope="row">{b.banda}</th>
                  <td>{b.inicio ?? ""}</td>
                  <td className="numero">{b.servidas}</td>
                  <td className="numero">{b.repeticiones}</td>
                  <td className="numero">{b.partos}</td>
                  <td className={`numero porcicola__celda--${semaforo(b.tasa_paricion, metas.tasa_paricion)}`}>
                    <strong>{fmt(b.tasa_paricion, 1)}{b.tasa_paricion != null ? "%" : ""}</strong>
                  </td>
                  <td className="numero">{fmt(b.nacidos_totales, 1)}</td>
                  <td className={`numero porcicola__celda--${semaforo(b.nacidos_vivos, metas.nacidos_vivos)}`}>{fmt(b.nacidos_vivos, 1)}</td>
                  <td className="numero">{fmt(b.pct_nacidos_muertos, 1)}</td>
                  <td className="numero">{fmt(b.pct_momias, 1)}</td>
                  <td className="numero">{b.destetados || "—"}</td>
                  <td className="numero">{fmt(b.destetados_hembra, 2)}</td>
                  <td className="numero">{fmt(b.peso_destete, 2)}</td>
                  <td className="numero">{fmt(b.edad_destete, 1)}</td>
                  <td className={`numero porcicola__celda--${semaforo(b.pct_mort_predestete, metas.pct_mort_predestete)}`}>
                    <strong>{fmt(b.pct_mort_predestete, 1)}{b.pct_mort_predestete != null ? "%" : ""}</strong>
                  </td>
                  <td>{b.destino}</td>
                  <td>
                    <Pastilla estado={b.estado === "Cerrada" ? "na" : "ok"} texto={b.estado} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Tarjeta>
    </>
  );
}
