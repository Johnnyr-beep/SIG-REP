/**
 * Resumen financiero consolidado — instancia Grupo Santacruz.
 *
 * Balance general, estado de resultados e indicadores del libro mayor que
 * carga `python -m app.infrastructure.cargar_libro_mayor`. Una sola pantalla,
 * a propósito: es el primer corte del módulo y responde la pregunta que pide
 * el negocio —¿cómo va la compañía este mes, según el libro mayor?— antes de
 * abrir el detalle por cuenta o por tercero.
 */

import { Fragment, useMemo, useState } from "react";
import {
  useBalanceGeneral,
  useDetalleCuentasVivo,
  useEstadoResultados,
  useEstadoResultadosVivo,
  useIndicadoresFinancieros,
  useSerieBalanceGeneral,
  useSerieEstadoResultados,
  useSituacionFinancieraVivo,
} from "@/api/consultasFinanciero";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { BarrasRanking, ColumnasComparadas } from "@/componentes/graficos";
import type { ColumnaComparada, FilaRanking } from "@/componentes/graficos";
import { Indicador } from "@/componentes/indicadores";
import { dinero, dineroCorto, numero, porcentaje } from "@/utilidades/formato";

/** `"2026-07"` del `<input type="month">` a `"202607"` que pide la API. */
function aPeriodoApi(mes: string): string {
  return mes.replace("-", "");
}

function periodoActual(): string {
  const hoy = new Date();
  return `${hoy.getFullYear()}-${String(hoy.getMonth() + 1).padStart(2, "0")}`;
}

/** Los `n` períodos `AAAAMM` que terminan en `mes` (`"2026-07"`), de más viejo a más nuevo. */
function ultimosPeriodos(mes: string, n: number): string[] {
  const [anioTexto, mesTexto] = mes.split("-");
  const anio = Number(anioTexto ?? 0);
  const mesNumero = Number(mesTexto ?? 1);
  const periodos: string[] = [];
  for (let i = n - 1; i >= 0; i--) {
    const fecha = new Date(anio, mesNumero - 1 - i, 1);
    periodos.push(`${fecha.getFullYear()}${String(fecha.getMonth() + 1).padStart(2, "0")}`);
  }
  return periodos;
}

/** `"202607"` → `"jul 2026"`, para el eje de la tendencia. */
function mesCortoDePeriodo(periodo: string): string {
  const anio = periodo.slice(0, 4);
  const mesNumero = periodo.slice(4, 6);
  const fecha = new Date(Number(anio), Number(mesNumero) - 1, 1);
  return new Intl.DateTimeFormat("es-CO", { month: "short", year: "2-digit" })
    .format(fecha)
    .replace(".", "");
}

interface FilaAnalisis {
  etiqueta: string;
  actual: string | null;
  base: string | null;
  anterior: string | null;
}

/**
 * Empresas con estado de resultados en vivo (SIESA), sin pasar por la base
 * local ni por `Consolidado.json`. `"local"` es el consolidado de siempre,
 * cargado por `cargar_libro_mayor`; cada cia trae solo el mes puntual
 * —el origen no da saldo de apertura, así que estas no tienen balance
 * general todavía—.
 */
const EMPRESAS_EN_VIVO = [
  { valor: "local", etiqueta: "Grupo Santacruz (consolidado)" },
  { valor: "3", etiqueta: "Agropecuaria Santacruz — en vivo" },
  { valor: "4", etiqueta: "Carnes Santacruz — en vivo" },
  { valor: "6", etiqueta: "Cristian Serrano — en vivo" },
  { valor: "7", etiqueta: "Serueda — en vivo" },
  { valor: "8", etiqueta: "Inversiones Serrano Millán — en vivo" },
] as const;

type ClaveEmpresa = (typeof EMPRESAS_EN_VIVO)[number]["valor"];

/** Tinte de fondo por empresa: un color por cada opción del filtro "Empresa",
 * muestreado de su marca cuando existe (Agropecuaria, Carnes Santacruz,
 * Grupo Santacruz) o uno afín cuando la cia no tiene identidad propia
 * (Cristian Serrano, Serueda, Inversiones Serrano Millán). Se mezcla un 4%
 * sobre `--fondo` para que el matiz se note sin competir con las tarjetas.
 */
const COLOR_POR_EMPRESA: Record<ClaveEmpresa, string> = {
  local: "#344b63",
  "3": "#3b7722",
  "4": "#54000c",
  "6": "#2f5f83",
  "7": "#1f6f6f",
  "8": "#5b4b73",
};

/** Ingresos, costos y gastos como filas de ranking, con su peso sobre los ingresos. */
function filasResultado(
  datos: { ingresos: string; costos: string; gastos: string } | undefined,
): FilaRanking[] {
  if (!datos) return [];
  return [
    { clave: "ingresos", etiqueta: "Ingresos", valor: datos.ingresos, participacion: "1" },
    { clave: "costos", etiqueta: "Costos", valor: datos.costos, participacion: participacion(datos.costos, datos.ingresos) },
    { clave: "gastos", etiqueta: "Gastos", valor: datos.gastos, participacion: participacion(datos.gastos, datos.ingresos) },
  ];
}

/** Participación de `actual` sobre `base` (análisis vertical). */
function participacion(actual: string | null, base: string | null): string | null {
  if (actual === null || base === null || Number(base) === 0) return null;
  return String(Math.abs(Number(actual) / Number(base)));
}

/** Variación porcentual de `actual` contra `anterior` (análisis horizontal). */
function variacionPorcentual(actual: string | null, anterior: string | null): string | null {
  if (actual === null || anterior === null || Number(anterior) === 0) return null;
  return String((Number(actual) - Number(anterior)) / Math.abs(Number(anterior)));
}

function variacionAbsoluta(actual: string | null, anterior: string | null): string | null {
  if (actual === null || anterior === null) return null;
  return String(Number(actual) - Number(anterior));
}

export function ResumenFinanciero() {
  const [mes, setMes] = useState(periodoActual());
  const [empresa, setEmpresa] = useState<ClaveEmpresa>("local");
  const [busquedaDetalle, setBusquedaDetalle] = useState("");
  const [claseDetalle, setClaseDetalle] = useState("");
  const colorEmpresa = COLOR_POR_EMPRESA[empresa];
  const periodo = aPeriodoApi(mes);
  const filtros = { periodo };
  const esVivo = empresa !== "local";
  const cia = esVivo ? Number(empresa) : null;

  const balance = useBalanceGeneral(filtros, !esVivo);
  const resultados = useEstadoResultados(filtros, !esVivo);
  const indicadores = useIndicadoresFinancieros(filtros, !esVivo);
  const resultadosVivo = useEstadoResultadosVivo(cia, periodo, esVivo);
  const situacionVivo = useSituacionFinancieraVivo(cia, periodo, esVivo);
  const detalleVivo = useDetalleCuentasVivo(cia, periodo, esVivo);

  const periodosSerie = ultimosPeriodos(mes, 6);
  const serie = useSerieEstadoResultados(esVivo ? [] : periodosSerie);
  const serieBalance = useSerieBalanceGeneral(esVivo ? [] : periodosSerie);

  const cargando = balance.isLoading || resultados.isLoading || indicadores.isLoading;
  const error = balance.error ?? resultados.error ?? indicadores.error;

  const datosResultados = filasResultado(resultados.data);
  const datosResultadosVivo = filasResultado(resultadosVivo.data);

  // Composición del mes por subgrupo PUC, la misma agrupación que el reporte
  // sumarizado nativo de SIESA. Las diez más grandes en magnitud: con
  // cientos de subgrupos posibles, el resto son ruido en una barra horizontal.
  const datosSituacionVivo: FilaRanking[] = (situacionVivo.data?.filas ?? [])
    .map((fila) => ({
      clave: `${fila.clase}·${fila.grupo}·${fila.subgrupo}`,
      etiqueta: `${fila.subgrupo} (${fila.clase})`,
      valor: String(Math.abs(Number(fila.monto))),
    }))
    .sort((a, b) => Number(b.valor) - Number(a.valor))
    .slice(0, 10);

  const filasDetalleVivo = detalleVivo.data?.filas ?? [];
  const clasesDetalleVivo = useMemo(
    () => Array.from(new Set(filasDetalleVivo.map((fila) => fila.clase))).sort(),
    [filasDetalleVivo],
  );
  const filasDetalleVivoFiltradas = useMemo(() => {
    const texto = busquedaDetalle.trim().toLowerCase();
    return filasDetalleVivo
      .filter((fila) => !claseDetalle || fila.clase === claseDetalle)
      .filter(
        (fila) =>
          !texto ||
          [fila.auxiliar, fila.cuenta, fila.tercero, fila.centro_costo, fila.clase]
            .filter(Boolean)
            .some((campo) => campo.toLowerCase().includes(texto)),
      );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filasDetalleVivo, busquedaDetalle, claseDetalle]);

  // Agrupa el detalle filtrado por subgrupo PUC, igual que el reporte nativo
  // de SIESA: un encabezado en negrilla por subgrupo (con su subtotal) y las
  // cuentas/terceros/centros que lo componen indentados debajo.
  const gruposDetalleVivo = useMemo(() => {
    const grupos = new Map<
      string,
      { grupo: string; subgrupo: string; clase: string; filas: typeof filasDetalleVivoFiltradas; subtotal: number }
    >();
    for (const fila of filasDetalleVivoFiltradas) {
      const clave = `${fila.clase}·${fila.grupo}·${fila.subgrupo}`;
      let entrada = grupos.get(clave);
      if (!entrada) {
        entrada = { grupo: fila.grupo, subgrupo: fila.subgrupo, clase: fila.clase, filas: [], subtotal: 0 };
        grupos.set(clave, entrada);
      }
      entrada.filas.push(fila);
      entrada.subtotal += Number(fila.monto);
    }
    return Array.from(grupos.values());
  }, [filasDetalleVivoFiltradas]);

  // Estructura de financiación: de qué está hecho el activo, pasivo o
  // patrimonio. En magnitud absoluta a propósito —la torta reparte peso, no
  // signo— con el descuadre ya avisado aparte, arriba.
  const activoAbsoluto = balance.data ? Math.abs(Number(balance.data.activo)) : 0;
  const datosFinanciamiento: FilaRanking[] = balance.data
    ? [
        { clave: "pasivo", etiqueta: "Pasivo", valor: String(Math.abs(Number(balance.data.pasivo))), participacion: participacion(balance.data.pasivo, balance.data.activo) },
        { clave: "patrimonio", etiqueta: "Patrimonio", valor: String(Math.abs(Number(balance.data.patrimonio))), participacion: participacion(balance.data.patrimonio, balance.data.activo) },
      ]
    : [];

  // Ingresos frente a costos + gastos por mes: la distancia entre las dos
  // columnas es la utilidad neta, y las dos series son positivas, que es lo
  // que el gráfico de columnas sabe dibujar.
  const datosTendencia: ColumnaComparada[] = periodosSerie.map((p, indice) => {
    const mes = serie[indice]?.data;
    return {
      clave: p,
      etiqueta: mesCortoDePeriodo(p),
      valor: mes ? mes.ingresos : null,
      referencia: mes ? String(Number(mes.costos) + Number(mes.gastos)) : null,
    };
  });
  const serieCargando = serie.some((consulta) => consulta.isLoading);

  // Análisis vertical y horizontal: el mes elegido es el último punto de la
  // serie de 6 meses que ya se pidió para la tendencia, así que el mes
  // anterior sale de ahí sin una petición nueva.
  const resultadosAnterior = serie[serie.length - 2]?.data ?? null;
  const balanceAnterior = serieBalance[serieBalance.length - 2]?.data ?? null;

  const filasAnalisis: FilaAnalisis[] = balance.data && resultados.data
    ? [
        { etiqueta: "Activo", actual: balance.data.activo, base: balance.data.activo, anterior: balanceAnterior?.activo ?? null },
        { etiqueta: "Pasivo", actual: balance.data.pasivo, base: balance.data.activo, anterior: balanceAnterior?.pasivo ?? null },
        { etiqueta: "Patrimonio", actual: balance.data.patrimonio, base: balance.data.activo, anterior: balanceAnterior?.patrimonio ?? null },
        { etiqueta: "Ingresos", actual: resultados.data.ingresos, base: resultados.data.ingresos, anterior: resultadosAnterior?.ingresos ?? null },
        { etiqueta: "Costos", actual: resultados.data.costos, base: resultados.data.ingresos, anterior: resultadosAnterior?.costos ?? null },
        { etiqueta: "Gastos", actual: resultados.data.gastos, base: resultados.data.ingresos, anterior: resultadosAnterior?.gastos ?? null },
        { etiqueta: "Utilidad neta", actual: resultados.data.utilidad_neta, base: resultados.data.ingresos, anterior: resultadosAnterior?.utilidad_neta ?? null },
      ]
    : [];

  return (
    <div
      className="pila pila--empresa"
      style={{ background: `color-mix(in srgb, ${colorEmpresa} 7%, var(--fondo))` }}
    >
      <Tarjeta
        titulo="Balance y resultados"
        descripcion="Balance general y estado de resultados del libro mayor, por período contable."
        acciones={
          <form
            className="formulario formulario--linea"
            onSubmit={(evento) => evento.preventDefault()}
          >
            <label className="campo">
              <span>Empresa</span>
              <select
                className="campo__control"
                value={empresa}
                onChange={(evento) => setEmpresa(evento.target.value as ClaveEmpresa)}
              >
                {EMPRESAS_EN_VIVO.map((opcion) => (
                  <option key={opcion.valor} value={opcion.valor}>
                    {opcion.etiqueta}
                  </option>
                ))}
              </select>
            </label>
            <label className="campo">
              <span>Período</span>
              <input
                className="campo__control"
                type="month"
                value={mes}
                onChange={(evento) => setMes(evento.target.value)}
                required
              />
            </label>
          </form>
        }
      >
        {esVivo ? (
          <>
            <AvisoError error={resultadosVivo.error} />
            {resultadosVivo.isLoading ? (
              <Cargando texto="Cargando el estado de resultados en vivo…" />
            ) : null}
            {!resultadosVivo.isLoading && resultadosVivo.data ? (
              <>
                <h3>Estado de resultados — en vivo, leído de SIESA</h3>
                <p className="tarjeta__descripcion">
                  Movimiento real del mes elegido, sin acumular desde enero. El balance
                  general de esta compañía no está disponible en vivo todavía: el origen no
                  trae saldo de apertura anterior a diciembre de 2025.
                </p>
                <div className="rejilla rejilla--indicadores">
                  <Indicador
                    etiqueta="Ingresos"
                    valor={dinero(resultadosVivo.data.ingresos)}
                    tamano="mediano"
                    tono="exito"
                  />
                  <Indicador
                    etiqueta="Costos"
                    valor={dinero(resultadosVivo.data.costos)}
                    tamano="mediano"
                    tono="aviso"
                  />
                  <Indicador
                    etiqueta="Gastos"
                    valor={dinero(resultadosVivo.data.gastos)}
                    tamano="mediano"
                    tono="aviso"
                  />
                  <Indicador
                    etiqueta="Utilidad neta"
                    valor={dinero(resultadosVivo.data.utilidad_neta)}
                    tamano="mediano"
                    tono={
                      resultadosVivo.data.utilidad_neta.trim().startsWith("-")
                        ? "peligro"
                        : "exito"
                    }
                  />
                </div>
              </>
            ) : null}
          </>
        ) : (
          <>
        <AvisoError error={error} />
        {cargando ? <Cargando texto="Cargando el resumen financiero…" /> : null}

        {!cargando && balance.data ? (
          <>
            <h3>Balance general</h3>
            <div className="rejilla rejilla--indicadores">
              <Indicador etiqueta="Activo" valor={dinero(balance.data.activo)} tamano="mediano" />
              <Indicador etiqueta="Pasivo" valor={dinero(balance.data.pasivo)} tamano="mediano" />
              <Indicador etiqueta="Patrimonio" valor={dinero(balance.data.patrimonio)} tamano="mediano" />
              <Indicador
                etiqueta="Utilidad del ejercicio"
                valor={dinero(balance.data.utilidad_del_ejercicio)}
                tamano="mediano"
                nota="Ingresos − costos − gastos acumulados del año, aún sin cerrar contra patrimonio."
                tono={balance.data.utilidad_del_ejercicio.trim().startsWith("-") ? "peligro" : "exito"}
              />
              <Indicador
                etiqueta="Descuadre"
                valor={dinero(balance.data.descuadre)}
                tamano="mediano"
                nota="Activo − pasivo − patrimonio − utilidad del ejercicio. Debe ser cero; si no lo es, el descuadre viene del origen."
                tono={balance.data.descuadre === "0.00" ? undefined : "aviso"}
              />
            </div>
          </>
        ) : null}

        {!cargando && resultados.data ? (
          <>
            <h3>Estado de resultados</h3>
            <div className="rejilla rejilla--indicadores">
              <Indicador etiqueta="Ingresos" valor={dinero(resultados.data.ingresos)} tamano="mediano" tono="exito" />
              <Indicador etiqueta="Costos" valor={dinero(resultados.data.costos)} tamano="mediano" tono="aviso" />
              <Indicador etiqueta="Gastos" valor={dinero(resultados.data.gastos)} tamano="mediano" tono="aviso" />
              <Indicador
                etiqueta="Utilidad neta"
                valor={dinero(resultados.data.utilidad_neta)}
                tamano="mediano"
                tono={resultados.data.utilidad_neta.trim().startsWith("-") ? "peligro" : "exito"}
              />
            </div>
          </>
        ) : null}

        {!cargando && indicadores.data ? (
          <>
            <h3>Indicadores</h3>
            <div className="rejilla rejilla--indicadores">
              <Indicador
                etiqueta="Liquidez corriente"
                valor={numero(indicadores.data.liquidez_corriente, 2)}
                nota="Activo corriente / pasivo corriente"
              />
              <Indicador
                etiqueta="Endeudamiento"
                valor={porcentaje(indicadores.data.endeudamiento)}
                nota="Pasivo / activo"
              />
              <Indicador
                etiqueta="% utilidad neta"
                valor={porcentaje(indicadores.data.margen_neto)}
                nota="Utilidad neta / ingresos"
              />
            </div>
          </>
        ) : null}
          </>
        )}
      </Tarjeta>

      {esVivo ? (
        <>
          <Tarjeta titulo="Ingresos, costos y gastos — en vivo" descripcion="Del período elegido.">
            {resultadosVivo.isLoading ? (
              <Cargando texto="Cargando…" />
            ) : (
              <BarrasRanking filas={datosResultadosVivo} formatear={dinero} titulo="Ingresos, costos y gastos del período" />
            )}
          </Tarjeta>

          <Tarjeta
            titulo="Composición del mes por subgrupo — en vivo"
            descripcion="Los diez subgrupos PUC más grandes del mes, en magnitud, tal como los agrupa el reporte sumarizado de SIESA."
          >
            {situacionVivo.isLoading ? (
              <Cargando texto="Cargando…" />
            ) : datosSituacionVivo.length === 0 ? null : (
              <BarrasRanking filas={datosSituacionVivo} formatear={dinero} titulo="Subgrupos PUC con mayor movimiento del mes" numerado />
            )}
          </Tarjeta>

          <Tarjeta
            titulo="Detalle de cuentas — en vivo"
            descripcion="Un renglón por cuenta, tercero y centro de costo del mes elegido, sin sumar: la base de la que sale cada subgrupo de arriba."
            sinRelleno
            acciones={
              <form
                className="formulario formulario--linea"
                onSubmit={(evento) => evento.preventDefault()}
              >
                <label className="campo">
                  <span>Clase</span>
                  <select
                    className="campo__control"
                    value={claseDetalle}
                    onChange={(evento) => setClaseDetalle(evento.target.value)}
                  >
                    <option value="">Todas</option>
                    {clasesDetalleVivo.map((clase) => (
                      <option key={clase} value={clase}>
                        {clase}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="campo">
                  <span>Buscar</span>
                  <input
                    className="campo__control"
                    type="search"
                    placeholder="Cuenta, tercero o centro de costo…"
                    value={busquedaDetalle}
                    onChange={(evento) => setBusquedaDetalle(evento.target.value)}
                  />
                </label>
              </form>
            }
          >
            <AvisoError error={detalleVivo.error} />
            {detalleVivo.isLoading ? <Cargando texto="Cargando el detalle en vivo…" /> : null}
            {!detalleVivo.isLoading && filasDetalleVivo.length === 0 ? (
              <Vacio
                titulo="Sin movimientos en este período"
                detalle="SIESA no trae filas para el mes elegido de esta compañía."
              />
            ) : null}
            {!detalleVivo.isLoading && filasDetalleVivo.length > 0 ? (
              <div className="tabla-envoltorio tabla-envoltorio--alta">
                <table className="tabla tabla--anclada">
                  <caption className="solo-lectores">
                    Detalle en vivo por cuenta, tercero y centro de costo.
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col" className="columna-ancla">Cuenta</th>
                      <th scope="col">Clase</th>
                      <th scope="col">Tercero</th>
                      <th scope="col">Centro de costo</th>
                      <th scope="col" className="numero">Monto</th>
                    </tr>
                  </thead>
                  <tbody>
                    {gruposDetalleVivo.map((grupo) => (
                      <Fragment key={`${grupo.clase}-${grupo.grupo}-${grupo.subgrupo}`}>
                        <tr className="columna-total">
                          <th scope="rowgroup" className="columna-ancla columna-total">
                            {grupo.grupo}-{grupo.subgrupo}
                          </th>
                          <td className="columna-total">{grupo.clase}</td>
                          <td className="columna-total" colSpan={2} />
                          <td className="numero columna-total">{dinero(String(grupo.subtotal))}</td>
                        </tr>
                        {grupo.filas.map((fila, indice) => (
                          <tr key={`${fila.auxiliar}-${fila.tercero}-${fila.centro_costo}-${indice}`}>
                            <th scope="row" className="columna-ancla columna-ancla--hija">
                              <span title={fila.cuenta}>{fila.auxiliar}</span>
                            </th>
                            <td>{fila.clase}</td>
                            <td>{fila.tercero || "—"}</td>
                            <td>{fila.centro_costo || "—"}</td>
                            <td className="numero">{dinero(fila.monto)}</td>
                          </tr>
                        ))}
                      </Fragment>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr>
                      <td colSpan={4} className="columna-ancla">
                        {filasDetalleVivoFiltradas.length} de {filasDetalleVivo.length} filas
                      </td>
                      <td className="numero">
                        {dinero(
                          String(
                            filasDetalleVivoFiltradas.reduce(
                              (total, fila) => total + Number(fila.monto),
                              0,
                            ),
                          ),
                        )}
                      </td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            ) : null}
          </Tarjeta>
        </>
      ) : null}

      {esVivo ? null : (
        <>
      <Tarjeta
        titulo="Análisis vertical y horizontal"
        descripcion="Participación de cada cifra sobre su total (activo o ingresos) y variación contra el mes anterior."
      >
        {cargando || serieCargando ? (
          <Cargando texto="Cargando el análisis…" />
        ) : filasAnalisis.length === 0 ? null : (
          <div className="tabla-envoltorio">
            <table className="tabla">
              <thead>
                <tr>
                  <th scope="col">Cifra</th>
                  <th scope="col" className="numero">Valor</th>
                  <th scope="col" className="numero">% vertical</th>
                  <th scope="col" className="numero">Mes anterior</th>
                  <th scope="col" className="numero">Variación</th>
                  <th scope="col" className="numero">% horizontal</th>
                </tr>
              </thead>
              <tbody>
                {filasAnalisis.map((fila) => (
                  <tr key={fila.etiqueta}>
                    <th scope="row">{fila.etiqueta}</th>
                    <td className="numero">{dinero(fila.actual)}</td>
                    <td className="numero">
                      {participacion(fila.actual, fila.base) === null
                        ? "—"
                        : porcentaje(participacion(fila.actual, fila.base))}
                    </td>
                    <td className="numero suave">{dinero(fila.anterior)}</td>
                    <td className="numero">{dinero(variacionAbsoluta(fila.actual, fila.anterior))}</td>
                    <td className="numero">
                      {variacionPorcentual(fila.actual, fila.anterior) === null
                        ? "—"
                        : porcentaje(variacionPorcentual(fila.actual, fila.anterior))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Tarjeta>

      <div className="rejilla rejilla--panel">
        <Tarjeta titulo="Ingresos, costos y gastos" descripcion="Del período elegido.">
          {resultados.isLoading ? (
            <Cargando texto="Cargando…" />
          ) : (
            <BarrasRanking filas={datosResultados} formatear={dinero} titulo="Ingresos, costos y gastos del período" />
          )}
        </Tarjeta>

        <Tarjeta
          titulo="Estructura de financiación"
          descripcion="Cuánto del activo viene de deuda y cuánto de patrimonio."
        >
          {balance.isLoading ? (
            <Cargando texto="Cargando…" />
          ) : (
            <>
              <BarrasRanking filas={datosFinanciamiento} formatear={dinero} titulo="Pasivo y patrimonio sobre el activo" />
              <p className="tenue">Participación sobre un activo de {dinero(String(activoAbsoluto))}, en magnitud.</p>
            </>
          )}
        </Tarjeta>
      </div>

      <Tarjeta
        titulo="Tendencia de los últimos 6 meses"
        descripcion="Ingresos frente a costos más gastos, mes a mes; la diferencia entre las dos columnas es la utilidad neta."
      >
        {serieCargando ? (
          <Cargando texto="Cargando la tendencia…" />
        ) : (
          <ColumnasComparadas
            columnas={datosTendencia}
            titulo="Ingresos y egresos de los últimos seis meses"
            formatear={dinero}
            etiquetaValor="Ingresos"
            etiquetaReferencia="Costos + gastos"
            notaSinReferencia=""
            mostrarValores
            formatearCifra={(valor) => dineroCorto(valor)}
          />
        )}
      </Tarjeta>
        </>
      )}
    </div>
  );
}
