/**
 * Seguimiento de la venta del día en Agropecuaria.
 *
 * Responde, para el día elegido y para el rango, lo que gerencia pregunta
 * cada mañana: cuánto se facturó de canales, de cortes y de servicios en
 * Planta, cuánto facturó Montería en total y cuántas facturas se hicieron.
 * Las cifras salen de `/agro/venta-diaria/seguimiento`; aquí solo se eligen
 * el día y el centro y se dibujan.
 */

import { useMemo, useState } from "react";

import type { CentroSeguimientoAgro, DesgloseDiaAgro, RespuestaSeguimientoDiarioAgro } from "@/api/tiposAgro";
import { AvisoError, Tarjeta } from "@/componentes/comunes";
import { Indicador } from "@/componentes/indicadores";
import { Grafico } from "@/componentes/porcicola/Grafico";
import { diaDelMes, mesCorto, numero, porMedida, porcentaje } from "@/utilidades/formato";

const CLASES = [
  ["canales", "Canales", "#2273d6"],
  ["cortes", "Cortes", "#22a868"],
  ["servicios", "Servicios", "#f28a1e"],
  ["otros", "Otros", "#9aa5b5"],
] as const;

type Clase = (typeof CLASES)[number][0];

const CODIGO_PLANTA = "301";
const CODIGO_MONTERIA = "302";

const etiquetaDia = (fecha: string) => `${diaDelMes(fecha)} ${mesCorto(fecha)}`;

function participacion(parte: string, total: string): string | null {
  const t = Number(total);
  if (!t) return null;
  return String(Number(parte) / t);
}

export function SeguimientoVentaDiariaAgro({ datos }: { datos: RespuestaSeguimientoDiarioAgro }) {
  const medida = datos.medida;
  const fechas = datos.fechas;
  // Por defecto, el último día del rango con venta: es el que se revisa.
  const ultimoConVenta = useMemo(() => {
    for (let i = datos.total.dias.length - 1; i >= 0; i -= 1) {
      const d = datos.total.dias[i];
      if (d && Number(d.total) !== 0) return d.fecha;
    }
    return fechas[fechas.length - 1] ?? "";
  }, [datos, fechas]);
  const [dia, setDia] = useState(ultimoConVenta);
  const fechaElegida = fechas.includes(dia) ? dia : ultimoConVenta;
  const indice = fechas.indexOf(fechaElegida);

  const planta = datos.centros.find((c) => c.centro === CODIGO_PLANTA) ?? datos.centros[0] ?? null;
  const monteria = datos.centros.find((c) => c.centro === CODIGO_MONTERIA) ?? null;
  const [centroGrafica, setCentroGrafica] = useState<string>("");
  const centroVisto: CentroSeguimientoAgro =
    datos.centros.find((c) => c.centro === centroGrafica) ?? datos.total;

  const diaDe = (c: CentroSeguimientoAgro | null): DesgloseDiaAgro | null =>
    c && indice >= 0 ? (c.dias[indice] ?? null) : null;
  const diaPlanta = diaDe(planta);
  const diaMonteria = diaDe(monteria);
  const diaTotal = diaDe(datos.total);
  const formato = (v: string | null | undefined) => porMedida(v ?? null, medida);
  const sinDocumentos = datos.documentos_error !== null;

  const ejeX = fechas.map(etiquetaDia);
  const serieClase = (clase: Clase) => centroVisto.dias.map((d) => Number(d[clase]));

  return (
    <>
      <section className="filtros" aria-label="Día de seguimiento">
        <label className="filtros__campo">
          <span>Día</span>
          <select className="campo__control" value={fechaElegida} onChange={(e) => setDia(e.target.value)}>
            {fechas.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        </label>
        <label className="filtros__campo">
          <span>Gráficas de</span>
          <select className="campo__control" value={centroGrafica} onChange={(e) => setCentroGrafica(e.target.value)}>
            <option value="">Todos los centros</option>
            {datos.centros.map((c) => (
              <option key={c.centro} value={c.centro}>
                {c.centro} · {c.nombre}
              </option>
            ))}
          </select>
        </label>
      </section>

      {sinDocumentos ? (
        <AvisoError error={new Error(`Los documentos no se pudieron contar: ${datos.documentos_error}`)} />
      ) : null}

      <section className="rejilla rejilla--indicadores" aria-label={`Venta del ${fechaElegida}`}>
        <Indicador
          etiqueta={`${planta?.nombre ?? "Planta"} · total del día`}
          valor={formato(diaPlanta?.total)}
          tamano="mediano"
          nota={
            diaPlanta?.documentos != null
              ? `${numero(diaPlanta.documentos)} documentos`
              : "Documentos no disponibles"
          }
        />
        {CLASES.filter(([clave]) => clave !== "otros").map(([clave, etiqueta]) => (
          <Indicador
            key={clave}
            etiqueta={`${planta?.nombre ?? "Planta"} · ${etiqueta}`}
            valor={formato(diaPlanta?.[clave])}
            tamano="mediano"
            nota={
              diaPlanta
                ? `${porcentaje(participacion(diaPlanta[clave], diaPlanta.total))} del día · acumulado ${formato(planta?.acumulado[clave])}`
                : undefined
            }
          />
        ))}
        {monteria ? (
          <Indicador
            etiqueta={`${monteria.nombre} · total del día`}
            valor={formato(diaMonteria?.total)}
            tamano="mediano"
            nota={
              diaMonteria?.documentos != null
                ? `${numero(diaMonteria.documentos)} documentos · acumulado ${formato(monteria.acumulado.total)}`
                : `Acumulado ${formato(monteria.acumulado.total)}`
            }
          />
        ) : null}
        <Indicador
          etiqueta="Documentos del día"
          valor={diaTotal?.documentos != null ? numero(diaTotal.documentos) : "—"}
          nota={
            datos.total.acumulado.documentos != null
              ? `${numero(datos.total.acumulado.documentos)} en el rango · facturas distintas, sin traslados`
              : "La fuente de facturas no respondió"
          }
        />
      </section>

      <div className="inteligencia__dos-columnas">
        <Tarjeta
          titulo={`Venta por clase y día · ${centroVisto.nombre}`}
          descripcion="Canales, cortes, servicios y otros apilados por día. Pase el cursor para ver cada parte."
        >
          <Grafico
            alto={320}
            opcion={{
              tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
              legend: { bottom: 0 },
              grid: { left: 70, right: 20, bottom: 40, top: 20 },
              xAxis: { type: "category", data: ejeX },
              yAxis: { type: "value", axisLabel: { formatter: (v: number) => `${Math.round(v / 1_000_000)} M` } },
              series: CLASES.map(([clave, etiqueta, color]) => ({
                name: etiqueta,
                type: "bar",
                stack: "venta",
                color,
                data: serieClase(clave),
              })),
            }}
          />
        </Tarjeta>
        <Tarjeta
          titulo="Documentos por día"
          descripcion={sinDocumentos ? "Sin datos: la fuente de facturas no respondió." : "Facturas distintas emitidas cada día por centro."}
        >
          <Grafico
            alto={320}
            opcion={{
              tooltip: { trigger: "axis" },
              legend: { bottom: 0 },
              grid: { left: 50, right: 20, bottom: 40, top: 20 },
              xAxis: { type: "category", data: ejeX },
              yAxis: { type: "value", minInterval: 1 },
              series: datos.centros.map((c, i) => ({
                name: `${c.centro} · ${c.nombre}`,
                type: "line",
                smooth: true,
                symbolSize: 6,
                color: i === 0 ? "#2273d6" : "#f28a1e",
                data: c.dias.map((d) => d.documentos),
              })),
            }}
          />
        </Tarjeta>
      </div>

      <div className="inteligencia__dos-columnas">
        <Tarjeta
          titulo={`Composición del día · ${centroVisto.nombre} · ${fechaElegida}`}
          descripcion="Peso de cada clase en lo facturado ese día."
        >
          <Grafico
            alto={280}
            opcion={{
              tooltip: {
                trigger: "item",
                formatter: (params) => {
                  const p = (Array.isArray(params) ? params[0] : params) as { name?: string; percent?: number } | undefined;
                  return `${p?.name ?? ""}: ${(p?.percent ?? 0).toFixed(1).replace(".", ",")} %`;
                },
              },
              legend: { bottom: 0 },
              series: [
                {
                  type: "pie",
                  radius: ["45%", "72%"],
                  center: ["50%", "45%"],
                  label: { formatter: (p: { name: string; percent?: number }) => `${p.name}\n${(p.percent ?? 0).toFixed(1).replace(".", ",")} %` },
                  data: CLASES.map(([clave, etiqueta, color]) => ({
                    name: etiqueta,
                    value: Number(diaDe(centroVisto)?.[clave] ?? 0),
                    itemStyle: { color },
                  })),
                },
              ],
            }}
          />
        </Tarjeta>
        <Tarjeta titulo="Venta total por día y centro" descripcion="Planta y Montería lado a lado, día a día.">
          <Grafico
            alto={280}
            opcion={{
              tooltip: { trigger: "axis" },
              legend: { bottom: 0 },
              grid: { left: 70, right: 20, bottom: 40, top: 20 },
              xAxis: { type: "category", data: ejeX },
              yAxis: { type: "value", axisLabel: { formatter: (v: number) => `${Math.round(v / 1_000_000)} M` } },
              series: datos.centros.map((c, i) => ({
                name: `${c.centro} · ${c.nombre}`,
                type: "bar",
                color: i === 0 ? "#2273d6" : "#f28a1e",
                data: c.dias.map((d) => Number(d.total)),
              })),
            }}
          />
        </Tarjeta>
      </div>

      <Tarjeta titulo="Detalle del rango por centro" sinRelleno>
        <div className="tabla-envoltorio">
          <table className="tabla tabla--compacta">
            <thead>
              <tr>
                <th scope="col">Centro</th>
                <th scope="col" className="numero">Canales</th>
                <th scope="col" className="numero">Cortes</th>
                <th scope="col" className="numero">Servicios</th>
                <th scope="col" className="numero">Otros</th>
                <th scope="col" className="numero">Total</th>
                <th scope="col" className="numero">Documentos</th>
              </tr>
            </thead>
            <tbody>
              {[...datos.centros, datos.total].map((c) => (
                <tr key={c.centro || "total"} className={c.centro ? undefined : "fila-total"}>
                  <th scope="row">
                    {c.nombre}
                    {c.centro ? <span className="tenue mono"> · {c.centro}</span> : null}
                  </th>
                  {CLASES.map(([clave]) => (
                    <td key={clave} className="numero">
                      {formato(c.acumulado[clave])}
                    </td>
                  ))}
                  <td className="numero">
                    <strong>{formato(c.acumulado.total)}</strong>
                  </td>
                  <td className="numero">{c.acumulado.documentos != null ? numero(c.acumulado.documentos) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Tarjeta>
    </>
  );
}
