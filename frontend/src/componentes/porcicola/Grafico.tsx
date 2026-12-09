import { useEffect, useRef } from "react";
import * as echarts from "echarts";
import type { EChartsOption } from "echarts";

import { COLORES } from "./base";

/**
 * Gráfico ECharts con el tema del tablero y redimensionado automático.
 *
 * Se usa ECharts y no Recharts (la librería del resto de SIGREP) porque el
 * tablero de referencia que validó la gerencia está hecho con ECharts: Sankey,
 * embudo, paretos y dispersiones se portan con sus mismas opciones y se ven
 * igual. Es un módulo aparte, cargado perezosamente, así que el resto de la
 * aplicación no paga el peso de la librería.
 */
export function Grafico({
  opcion,
  alto = 300,
  className,
}: {
  opcion: EChartsOption;
  alto?: number;
  className?: string;
}) {
  const contenedor = useRef<HTMLDivElement>(null);
  const instancia = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    const el = contenedor.current;
    if (!el) return;
    const grafico = echarts.init(el, undefined, { renderer: "canvas" });
    instancia.current = grafico;
    const observador = new ResizeObserver(() => grafico.resize());
    observador.observe(el);
    return () => {
      observador.disconnect();
      grafico.dispose();
      instancia.current = null;
    };
  }, []);

  useEffect(() => {
    instancia.current?.setOption(
      {
        textStyle: { fontFamily: "inherit" },
        color: [COLORES.marca, COLORES.azul, COLORES.verde, COLORES.ambar, COLORES.morado, COLORES.gris],
        ...opcion,
      },
      true,
    );
  }, [opcion]);

  return <div ref={contenedor} className={className} style={{ width: "100%", height: alto }} />;
}

interface SerieLinea {
  name: string;
  data: (number | null)[];
  color?: string;
  yAxisIndex?: number;
  lineStyle?: Record<string, unknown>;
}

interface MetaLinea {
  name: string;
  y: number;
  yi?: number;
  color?: string;
}

/** Líneas con metas punteadas, misma firma que el `line()` del dashboard original. */
export function opcionLineas(
  x: string[],
  series: SerieLinea[],
  ejesY?: Record<string, unknown>[],
  metas?: MetaLinea[],
): EChartsOption {
  return {
    tooltip: { trigger: "axis" },
    legend: { bottom: 0 },
    grid: { left: 50, right: 50, bottom: 40, top: 20 },
    xAxis: { type: "category", data: x },
    yAxis: (ejesY ?? [{ scale: true }]) as EChartsOption["yAxis"],
    series: [
      ...series.map((s) => ({
        type: "line" as const,
        smooth: true,
        symbolSize: 6,
        connectNulls: true,
        ...s,
      })),
      ...(metas ?? []).map((m) => ({
        name: `Meta ${m.name}`,
        type: "line" as const,
        yAxisIndex: m.yi ?? 0,
        data: x.map(() => m.y),
        lineStyle: { type: "dashed" as const, width: 1.5 },
        symbol: "none",
        color: m.color ?? COLORES.gris,
        opacity: 0.7,
      })),
    ],
  };
}

/** Barras ordenadas con la línea de porcentaje acumulado. */
export function opcionPareto(datos: Record<string, number>): EChartsOption {
  const categorias = Object.keys(datos);
  const valores = Object.values(datos);
  const total = valores.reduce((a, b) => a + b, 0) || 1;
  let acumulado = 0;
  const cum = valores.map((v) => Math.round(((acumulado += v) / total) * 100));
  return {
    tooltip: { trigger: "axis" },
    grid: { left: 50, right: 50, bottom: 50, top: 20 },
    xAxis: { type: "category", data: categorias, axisLabel: { rotate: 20, fontSize: 11 } },
    yAxis: [{ name: "casos" }, { name: "% acum.", max: 100 }],
    series: [
      { type: "bar", data: valores, color: COLORES.marca, label: { show: true, position: "top" } },
      { type: "line", yAxisIndex: 1, data: cum, color: COLORES.azul, symbolSize: 6 },
    ],
  };
}
