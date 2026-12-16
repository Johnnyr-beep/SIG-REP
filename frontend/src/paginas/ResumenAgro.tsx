/**
 * Venta de agropecuaria por cualquiera de los siete ejes.
 *
 * Una pantalla y no siete. El usuario pidió la venta por centro de operaciones,
 * por bienes y servicios, por especie, por categoría, por vendedor y por
 * cliente: siete lecturas de la misma venta que se distinguen en una sola cosa,
 * el `GROUP BY`. Siete pantallas idénticas habrían sido siete sitios donde
 * arreglar el mismo defecto, y el día que la fuente traiga un eje más habría
 * que inventarse una octava.
 *
 * Lo que sí cambia con el eje es si hay meta contra la que medir. El negocio
 * presupuesta por centro, especie, tipo comercial y vendedor; por cliente, grupo
 * y tipo de ítem **no**. En esos tres la tabla no trae las columnas de
 * cumplimiento y lo dice —`AvisoEjeSinMeta`— en lugar de dejar una fila de
 * guiones que se lee como un dato pendiente de cargar.
 */

import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import {
  useExportarAgro,
  useCruceAgro,
  useCumplimientoLineasAgro,
  useResumenAgro,
  useSerieMensualAgro,
  useVentasComercialesAgro,
} from "@/api/consultasAgro";
import type { IndicadoresAgro } from "@/api/tiposAgro";
import { AvisoError, Cargando, Tarjeta, Vacio } from "@/componentes/comunes";
import { useAuth } from "@/auth/ContextoAuth";
import { CumplimientoLineasAgro } from "@/componentes/CumplimientoLineasAgro";
import { Indicador, Semaforo, notaComparativa } from "@/componentes/indicadores";
import {
  BarraContraIdeal,
  BarrasRanking,
  ColumnasComparadas,
  TendenciaAcumulada,
} from "@/componentes/graficos";
import type { ColumnaComparada, FilaRanking, PuntoAcumulado } from "@/componentes/graficos";
import {
  dinero,
  kilos,
  mesCorto,
  numero,
  porcentaje,
  porMedida,
  sumar,
} from "@/utilidades/formato";
import { FORMULAS } from "@/utilidades/dominio";
import {
  BarraFiltrosAgro,
  filtrosAgroDe,
  useFiltros,
} from "@/componentes/filtros";
import {
  AvisoCuadre,
  AvisoEjeSinMeta,
  AvisoSinPresupuestoCapturado,
  CeldasIndicadoresAgro,
  EncabezadosIndicadoresAgro,
  columnasIndicadoresAgro,
} from "@/componentes/indicadoresAgro";
import {
  EJES_RESUMEN,
  dimensionDeEje,
  esEjeResumen,
  ejeSinClavePropia,
  opcionDeEje,
} from "@/utilidades/dominioAgro";

export function ResumenAgro() {
  const { tienePermiso, usuario } = useAuth();
  const granular = usuario?.rol === "CONSULTA" && usuario.permisos.some((codigo) => codigo.startsWith("PERMISO_AGRO_"));
  const control = useFiltros();
  const { filtros } = control;

  // El eje vive en la barra de direcciones, no en el estado del componente: la
  // pantalla se comparte por correo y el enlace tiene que llevar consigo qué se
  // estaba mirando, igual que lleva el período y el corte.
  const [parametros, setParametros] = useSearchParams();
  const crudo = parametros.get("por");
  const eje = esEjeResumen(crudo) ? crudo : "centro_operacion";
  const opcion = opcionDeEje(eje);

  // Sin los filtros de catálogo a propósito: la serie mensual que alimenta la
  // tendencia no los entiende, y un tablero con las tarjetas filtradas por
  // especie y la curva sin filtrar publicaría dos ventas distintas a la vez.
  const filtrosAgro = useMemo(
    () => ({
      ...filtrosAgroDe(filtros),
      tipo_item: undefined,
      especie: undefined,
      tipo_comercial: undefined,
    }),
    [filtros],
  );
  const { data, isLoading, error } = useResumenAgro(filtrosAgro, eje);

  // Las tarjetas muestran pesos **y** kilos a la vez, y el presupuesto y el
  // cumplimiento vienen en la medida del reporte: una sola respuesta no trae
  // los dos. Se pide el mismo corte en la otra medida.
  //
  // No es una consulta de mas disfrazada: es la operacion correcta, sale del
  // mismo servicio —asi que las dos cifras no pueden discrepar— y deja las dos
  // medidas en cache, con lo que conmutar entre pesos y kilos pasa a ser
  // instantaneo en vez de otra espera.
  const filtrosOtraMedida = useMemo(
    () =>
      ({
        ...filtrosAgro,
        medida: filtrosAgro.medida === "kilos" ? "valor" : "kilos",
      }) as const,
    [filtrosAgro],
  );
  const { data: otra } = useResumenAgro(filtrosOtraMedida, eje);
  const vendedores = useResumenAgro(filtrosAgro, "vendedor");
  const cruceVendedorCliente = useCruceAgro(
    filtrosAgro,
    "vendedor-cliente",
    eje === "vendedor",
  );
  const comerciales = useVentasComercialesAgro(filtrosAgro);
  const serieMensual = useSerieMensualAgro(
    Number(filtros.periodo.slice(0, 4)),
    "centro_operacion",
    { hasta: filtros.hasta, centro: filtros.centro },
  );
  // Las líneas de negocio no entienden el filtro de centro: Montería es una de
  // ellas, así que se piden siempre para la compañía entera.
  const lineas = useCumplimientoLineasAgro(filtros.periodo, filtros.hasta);

  const exportar = useExportarAgro();

  const medida = data?.medida ?? filtros.medida;
  const filas = data?.filas ?? [];
  // Quien manda es la respuesta, no la tabla de ejes del frontend: si el backend
  // deja de publicar presupuesto para un eje, la pantalla se entera sola.
  const conMeta = data ? data.consolidado.presupuesto !== null : false;

  /**
   * La serie mensual convertida en dos acumulados, de enero al mes del corte.
   *
   * Se acumula **aqui y no en el servidor** porque no es un calculo de negocio:
   * es la misma cifra que ya publica la respuesta, sumada para dibujarla. Solo
   * entran los meses abiertos —los que ya tienen fila—: un mes futuro no vendio
   * cero, todavia no existe, y pintarlo plano se leeria como una caida.
   *
   * La meta se acumula igual, mes a mes, para que la distancia vertical entre
   * las dos lineas sea exactamente lo que falta para la meta del año corrido.
   */
  const acumulados = useMemo<PuntoAcumulado[]>(() => {
    const meses = serieMensual.data?.totales.meses ?? [];
    let ventaCorrida: string | null = "0";
    let metaCorrida: string | null = "0";

    return meses
      .filter((mes) => mes.abierto && mes.periodo <= filtros.periodo)
      .map((mes) => {
        // Suma exacta sobre las cadenas del contrato, sin pasar por `Number`:
        // once meses de cifras de mil millones acumulados en coma flotante
        // acaban desviando la línea de la cifra que publica la tabla de abajo.
        ventaCorrida = sumar(ventaCorrida, mes.venta_valor);
        metaCorrida =
          mes.presupuesto === null || metaCorrida === null
            ? null
            : sumar(metaCorrida, mes.presupuesto);

        const corto = mesCorto(mes.periodo);
        return {
          fecha: mes.periodo,
          acumulado: ventaCorrida,
          meta: metaCorrida,
          etiqueta: corto.charAt(0).toUpperCase() + corto.slice(1),
        };
      });
  }, [serieMensual.data, filtros.periodo]);

  // Cual de las dos respuestas trae los pesos y cual los kilos. Se resuelve una
  // vez: repetir el condicional en cada figura es como se acaba con una en pesos
  // y otra en kilos sin que nadie lo note.
  const consolidadoPesos =
    medida === "kilos"
      ? (otra?.consolidado ?? null)
      : (data?.consolidado ?? null);
  const consolidadoKilos =
    medida === "kilos"
      ? (data?.consolidado ?? null)
      : (otra?.consolidado ?? null);

  const columnasMensuales = useMemo<ColumnaComparada[]>(
    () =>
      (serieMensual.data?.totales.meses ?? []).map((mes) => ({
        clave: mes.periodo,
        etiqueta: mes.periodo.slice(-2),
        valor: mes.venta_valor,
        referencia: mes.presupuesto,
        atenuada: !mes.abierto,
      })),
    [serieMensual.data],
  );

  const rankingVendedores = useMemo<FilaRanking[]>(
    () =>
      (vendedores.data?.filas ?? []).slice(0, 5).map((fila) => ({
        clave: fila.clave,
        etiqueta: fila.nombre,
        valor: fila.venta_valor,
        participacion: fila.participacion,
      })),
    [vendedores.data],
  );

  const rankingComercial = useMemo<FilaRanking[]>(() => {
    const porTipo = new Map<string, string>();
    for (const fila of comerciales.data?.filas ?? []) {
      const anterior = porTipo.get(fila.tipo_comercial) ?? "0";
      porTipo.set(fila.tipo_comercial, sumar(anterior, fila.venta_valor) ?? anterior);
    }
    return [...porTipo.entries()]
      .map(([etiqueta, valor]) => ({ clave: etiqueta, etiqueta, valor }))
      .sort((izquierda, derecha) => Number(derecha.valor) - Number(izquierda.valor))
      .slice(0, 5);
  }, [comerciales.data]);

  function cambiarEje(valor: string) {
    const siguientes = new URLSearchParams(parametros);
    siguientes.set("por", valor);
    setParametros(siguientes, { replace: true });
  }

  return (
    <div className="pila pila--dashboard-agro">
      <BarraFiltrosAgro
        control={control}
        mostrar={{ medida: false, catalogo: false }}
        acciones={
          <>
            {!granular || tienePermiso("PERMISO_AGRO_CONFIGURAR_EJE_RESUMEN") ? <label className="filtros__campo">
              <span>Ver por</span>
              <select
                className="campo__control"
                value={eje}
                onChange={(evento) => cambiarEje(evento.target.value)}
                title={opcion.ayuda}
              >
                {EJES_RESUMEN.map((opcion) => (
                  <option
                    key={opcion.valor}
                    value={opcion.valor}
                    title={opcion.ayuda}
                  >
                    {opcion.etiqueta}
                  </option>
                ))}
              </select>
            </label> : null}
            {!granular || tienePermiso("PERMISO_AGRO_DESCARGAR_RESUMEN") ? <button
              type="button"
              className="boton boton--pequeno boton--exportar"
              onClick={() =>
                exportar.mutate({
                  reporte: "resumen",
                  filtros: filtrosAgro,
                  por: eje,
                })
              }
              disabled={exportar.isPending || !data}
            >
              {exportar.isPending ? "Generando…" : "Exportar a Excel"}
            </button> : null}
          </>
        }
      />

      <AvisoError
        error={error ?? vendedores.error ?? comerciales.error ?? serieMensual.error}
      />
      <AvisoError error={exportar.error} />

      {isLoading ? (
        <Cargando texto={`Calculando la venta por ${opcion.singular}…`} />
      ) : null}

      {data ? (
        <>
          <ConsolidadoResumenAgro
            titulo={`Consolidado por ${opcion.singular}`}
            fechaCorte={data.fecha_corte}
            enPesos={consolidadoPesos}
            enKilos={consolidadoKilos}
            sujeto={opcion.singular}
          />

          <AvisoError error={lineas.error} />
          {lineas.data ? (
            <CumplimientoLineasAgro
              datos={lineas.data}
              periodo={filtros.periodo}
              hasta={filtros.hasta}
              acciones={
                !granular || tienePermiso("PERMISO_AGRO_DESCARGAR_RESUMEN") ? (
                  <button
                    type="button"
                    className="boton boton--pequeno boton--exportar"
                    onClick={() => exportar.mutate({ reporte: "cumplimiento-lineas", filtros: filtrosAgro })}
                    disabled={exportar.isPending}
                  >
                    {exportar.isPending ? "Generando…" : "Excel"}
                  </button>
                ) : null
              }
            />
          ) : lineas.isLoading ? (
            <Cargando texto="Repartiendo la venta por línea de negocio…" />
          ) : null}

          <div className="rejilla rejilla--panel">
            <Tarjeta
              className="tarjeta--tendencia"
              titulo="Tendencia de ventas"
              descripcion="Las dos series van acumuladas: la distancia entre ellas es lo que falta para la meta."
            >
              <TendenciaAcumulada
                puntos={acumulados}
                titulo="Venta acumulada del año contra meta acumulada"
                formatear={dinero}
                formatearEje={(valor) =>
                  `${(Number(valor) / 1_000_000).toLocaleString("es-CO", { maximumFractionDigits: 0 })} M`
                }
              />
            </Tarjeta>

            <Tarjeta
              className="tarjeta--ranking"
              titulo="Vendedores con mayor venta"
              descripcion="Los cinco responsables con mayor venta neta del corte."
              sinRelleno
            >
              <BarrasRanking
                filas={rankingVendedores}
                titulo="Vendedores con mayor venta"
                formatear={dinero}
                numerado
              />
            </Tarjeta>
          </div>

          {/* Los avisos de calidad del dato van despues de la primera pantalla:
              siguen a la vista al desplazarse, pero no empujan las cifras
              gerenciales por debajo del pliegue. */}
          {eje === "vendedor" ? (
            <AlertaClientesSinPresupuesto datos={cruceVendedorCliente.data} />
          ) : null}
          <AvisoCuadre cuadre={data.parametros_calculo.cuadre} />
          {/* Dos avisos distintos para dos hechos distintos, que el backend
              no separa: en los dos manda `presupuesto` vacio. Si el eje es una
              de las cuatro dimensiones presupuestables, hay vara y lo que falta
              es capturarla —y el aviso lleva al sitio donde se captura—; si no
              lo es, ahi no hay vara y no la va a haber. Decir lo segundo
              agrupando por centro se contradecia con su propia frase
              siguiente. */}
          {conMeta ? null : dimensionDeEje(eje) ? (
            <AvisoSinPresupuestoCapturado
              eje={opcion.singular}
              dimension={dimensionDeEje(eje)!}
              periodo={filtros.periodo}
            />
          ) : (
            <AvisoEjeSinMeta eje={opcion.singular} />
          )}

          <div className="rejilla rejilla--panel">
            <Tarjeta
              titulo="Composición comercial"
              descripcion="Tipos comerciales con mayor peso en la venta neta."
              sinRelleno
            >
              <BarrasRanking
                filas={rankingComercial}
                titulo="Composición comercial por tipo"
                formatear={dinero}
              />
            </Tarjeta>

            <Tarjeta
              className="tarjeta--evolucion-mensual"
              titulo="Evolución mensual"
              descripcion="Venta neta y presupuesto en millones de pesos, de enero a diciembre. Los meses aún no abiertos se muestran atenuados."
            >
              <ColumnasComparadas
                columnas={columnasMensuales}
                titulo="Venta mensual frente a presupuesto"
                formatear={dinero}
                mostrarValores
                formatearCifra={(valor) =>
                  `${(Number(valor) / 1_000_000).toLocaleString("es-CO", { maximumFractionDigits: 0 })} M`
                }
              />
            </Tarjeta>
          </div>

          <Tarjeta
            titulo={`Venta por ${opcion.singular}`}
            descripcion={opcion.ayuda}
            sinRelleno
          >
            {filas.length === 0 ? (
              <Vacio
                titulo={`Sin venta por ${opcion.singular}`}
                detalle="Ninguna línea coincide con los filtros seleccionados."
              />
            ) : (
              <div className="tabla-envoltorio tabla-envoltorio--alta">
                <table className="tabla tabla--anclada">
                  <caption className="solo-lectores">
                    Venta de agropecuaria agrupada por {opcion.singular}, al{" "}
                    {data.fecha_corte}.
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col" className="columna-ancla">
                        {opcion.etiqueta}
                      </th>
                      <EncabezadosIndicadoresAgro
                        medida={medida}
                        conMeta={conMeta}
                        formulas={data.parametros_calculo.formulas}
                      />
                    </tr>
                  </thead>
                  <tbody>
                    <tr className="fila-total">
                      <th scope="row" className="columna-ancla">
                        CONSOLIDADO · {filas.length} {opcion.singular}
                        {filas.length === 1 ? "" : "s"}
                      </th>
                      <CeldasIndicadoresAgro
                        fila={data.consolidado}
                        medida={medida}
                        conMeta={conMeta}
                        sujeto="la compañía"
                      />
                    </tr>

                    {filas.map((fila) => (
                      <tr key={fila.clave}>
                        <th scope="row" className="columna-ancla">
                          {fila.nombre}
                          {/* En el eje cliente la clave **es** el nombre: la
                              fuente no entrega NIT ni código de tercero. Pintar
                              la columna repetiría la misma cadena al lado. */}
                          {ejeSinClavePropia(eje) ? null : (
                            <span className="tenue mono"> · {fila.clave}</span>
                          )}
                        </th>
                        <CeldasIndicadoresAgro
                          fila={fila}
                          medida={medida}
                          conMeta={conMeta}
                          sujeto={`el ${opcion.singular}`}
                        />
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

function AlertaClientesSinPresupuesto({
  datos,
}: {
  datos: ReturnType<typeof useCruceAgro>["data"];
}) {
  const alertas = (datos?.filas ?? []).filter(
    (fila) => fila.presupuesto === null && fila.venta_valor !== "0",
  );
  if (!alertas.length) return null;

  return (
    <div className="aviso aviso--advertencia" role="alert">
      <div>
        <strong>Clientes con venta sin presupuesto asignado</strong>
        <ul className="lista-simple">
          {alertas.map((fila) => (
            <li key={fila.claves.join("|")}>
              <span>
                <strong>{fila.nombres[0] ?? "Vendedor sin nombre"}</strong>
                {" · "}
                {fila.nombres[1] ?? "Cliente sin nombre"}
              </span>
              <span className="empujar">{dinero(fila.venta_valor)}</span>
            </li>
          ))}
        </ul>
        <p className="tenue">
          Asigne el cliente a su vendedor en Presupuesto mensual para habilitar
          el seguimiento de cumplimiento.
        </p>
      </div>
    </div>
  );
}

/**
 * El consolidado del eje elegido, con la misma lectura de tres velocidades que
 * el tablero gerencial de carnes —semáforo, barra contra el ideal, cifras—:
 * cumplimiento, badge de estado, brecha frente al ideal, barra con la marca
 * del ideal y, debajo, la fila de indicadores en pesos.
 *
 * Se mide siempre en pesos (`enPesos`): es la medida que presupuesta el
 * negocio y la que lleva cumplimiento e ideal. `enKilos` solo aporta la nota
 * de "de meta"/"vendidos" al lado de presupuesto y venta, igual que antes.
 */
function ConsolidadoResumenAgro({
  titulo,
  fechaCorte,
  enPesos,
  enKilos,
  sujeto,
}: {
  titulo: string;
  fechaCorte: string;
  enPesos: IndicadoresAgro | null;
  enKilos: IndicadoresAgro | null;
  sujeto: string;
}) {
  const base = enPesos ?? enKilos;
  const tonoSemaforo =
    enPesos?.semaforo === "VERDE"
      ? "exito"
      : enPesos?.semaforo === "AMARILLO"
        ? "aviso"
        : enPesos?.semaforo === "ROJO"
          ? "peligro"
          : undefined;
  const margen = enPesos?.margen_porcentaje;
  const tonoMargen =
    margen == null ? undefined : margen.trim().startsWith("-") ? "peligro" : "exito";
  const cumplimientoVisual = Math.max(
    0,
    Math.min(100, Number(enPesos?.cumplimiento ?? 0)),
  );
  // Sin meta en kilos el backend no calcula promedio diario: se deriva aquí
  // de los días trabajados del corte, que sí vienen siempre.
  const diasTrabajados = Number(base?.dias_trabajados ?? 0);
  const kilosPorDia =
    base && diasTrabajados > 0 ? String(Number(base.kilos) / diasTrabajados) : null;

  return (
    <>
      <div className="dashboard-agro__metricas" aria-label="Indicadores gerenciales">
        <Indicador
          etiqueta="Presupuesto del mes"
          valor={dinero(enPesos?.presupuesto ?? null)}
          nota={
            enKilos?.presupuesto
              ? `${kilos(enKilos.presupuesto)} de meta`
              : "Sin meta en kilos"
          }
        />
        <Indicador
          etiqueta="Venta acumulada"
          valor={dinero(base?.venta_valor ?? null)}
          nota={base ? `${numero(String(base.lineas_facturadas))} líneas facturadas` : undefined}
          tono="exito"
        />
        <Indicador
          etiqueta="Kilos vendidos"
          valor={kilos(base?.kilos ?? null)}
          nota={
            enKilos?.presupuesto
              ? `${porcentaje(enKilos.cumplimiento)} de la meta de ${kilos(enKilos.presupuesto)}`
              : kilosPorDia
                ? `${kilos(kilosPorDia)} por día hábil · sin meta en kilos`
                : "Sin meta en kilos"
          }
          pista={<p className="formula">Σ kilos de la venta neta del corte (sin impuesto ni obsequios)</p>}
          tono={
            enKilos?.semaforo === "VERDE"
              ? "exito"
              : enKilos?.semaforo === "AMARILLO"
                ? "aviso"
                : enKilos?.semaforo === "ROJO"
                  ? "peligro"
                  : undefined
          }
        />
        <Indicador
          etiqueta="Proyección al cierre"
          valor={dinero(enPesos?.proyeccion ?? null)}
          nota={
            enPesos?.cumplimiento_proyectado
              ? `${porcentaje(enPesos.cumplimiento_proyectado)} del presupuesto`
              : "Necesita presupuesto para proyectar"
          }
          pista={<p className="formula">{FORMULAS.proyeccion}</p>}
          tono={tonoSemaforo}
        />
        <Indicador
          etiqueta="Venta diaria requerida"
          valor={dinero(enPesos?.venta_diaria_requerida ?? null)}
          nota="Para llegar al presupuesto"
          pista={<p className="formula">{FORMULAS.venta_diaria_requerida}</p>}
          tono="aviso"
        />
        <Indicador
          etiqueta="Venta diaria promedio"
          valor={dinero(enPesos?.venta_diaria_promedio ?? null)}
          nota="Ritmo actual"
          pista={<p className="formula">{FORMULAS.venta_diaria_promedio}</p>}
          tono="exito"
        />
        <Indicador
          etiqueta="Utilidad bruta"
          valor={porcentaje(enPesos?.margen_porcentaje ?? null)}
          nota={porMedida(enPesos?.margen_valor ?? null, "valor")}
          pista={<p className="formula">{FORMULAS.margen_porcentaje}</p>}
          tono={tonoMargen}
        />
      </div>

      <Tarjeta
        className="dashboard-agro__cumplimiento"
        titulo="Cumplimiento del presupuesto"
      >
        <div className="consolidado">
          <div className="consolidado__foco">
            <p className="solo-lectores">Cumplimiento al {fechaCorte}</p>
            <div
              className={`cumplimiento-agro__anillo${tonoSemaforo ? ` cumplimiento-agro__anillo--${tonoSemaforo}` : ""}`}
              style={{
                background: `conic-gradient(var(--anillo-color) ${cumplimientoVisual}%, var(--anillo-surco) ${cumplimientoVisual}% 100%)`,
              }}
            >
              <div className="cumplimiento-agro__anillo-interior">
                <p className={`consolidado__cifra${tonoSemaforo ? ` consolidado__cifra--${tonoSemaforo}` : ""}`}>
                  {porcentaje(enPesos?.cumplimiento ?? null)}
                </p>
                <Semaforo estado={enPesos?.semaforo ?? "SIN_PRESUPUESTO"} sujeto={sujeto} />
              </div>
            </div>
          </div>

          <div className="consolidado__barra">
            {enPesos?.brecha ? (
              <p className={`consolidado__brecha${tonoSemaforo ? ` consolidado__brecha--${tonoSemaforo}` : ""}`}>
                <strong>{porcentaje(enPesos.brecha)}</strong> frente al ideal
              </p>
            ) : null}
            <p className="consolidado__ideal">
              {notaComparativa(enPesos?.cumplimiento ?? null, enPesos?.ideal ?? null)}
            </p>
            <BarraContraIdeal
              cumplimiento={enPesos?.cumplimiento ?? null}
              ideal={enPesos?.ideal ?? null}
              semaforo={enPesos?.semaforo ?? "SIN_PRESUPUESTO"}
              etiqueta={titulo}
            />
          </div>
        </div>
      </Tarjeta>
    </>
  );
}

/** Las columnas que ocupa la tabla, para los `colSpan` de las filas de aviso. */
export function columnasResumenAgro(conMeta: boolean): number {
  return columnasIndicadoresAgro(conMeta) + 1;
}
