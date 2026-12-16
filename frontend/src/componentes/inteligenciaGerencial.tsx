import { useId, useMemo } from "react";
import { Link } from "react-router-dom";

import type {
  AlertaGerencial,
  DecisionGerencial,
  EstadoGeneral,
  FilaIncumplimientoGerencial,
  RankingRentabilidadGerencial,
  RespuestaInteligenciaGerencial,
  SeveridadGerencial,
  UnidadGerencial,
} from "@/api/tiposGerencial";
import { Distintivo, Tarjeta, Vacio } from "@/componentes/comunes";
import type { Tono } from "@/componentes/comunes";
import { ColumnasComparadas, TendenciaAcumulada } from "@/componentes/graficos";
import type { ColumnaComparada, PuntoAcumulado } from "@/componentes/graficos";
import { Indicador, Semaforo } from "@/componentes/indicadores";
import {
  dinero,
  dineroCorto,
  fecha,
  mesCorto,
  numero,
  periodoLargo,
  porcentaje,
  puntos,
} from "@/utilidades/formato";

const ESTADO: Record<EstadoGeneral, { titulo: string; tono: Tono }> = {
  bien: { titulo: "La empresa va bien", tono: "exito" },
  atencion: { titulo: "La empresa necesita atención", tono: "aviso" },
  critico: { titulo: "La empresa está en situación crítica", tono: "peligro" },
  sin_datos: { titulo: "Sin datos en este corte", tono: "neutro" },
};

const SEVERIDAD: Record<SeveridadGerencial, { etiqueta: string; tono: Tono }> = {
  alta: { etiqueta: "Alta", tono: "peligro" },
  media: { etiqueta: "Media", tono: "aviso" },
  baja: { etiqueta: "Baja", tono: "neutro" },
};

const EJE: Record<string, string> = {
  centro_operacion: "Centro de operación",
  especie: "Especie",
  tipo_comercial: "Tipo comercial",
  vendedor: "Vendedor",
  cliente: "Cliente",
  producto: "Producto",
  punto_venta: "Punto de venta",
  grupo: "Grupo",
};

/** Lo que cambia de rótulo entre las dos unidades. */
const UNIDAD: Record<
  UnidadGerencial,
  { ejes: string; frecuenciaTitulo: string; frecuenciaSujeto: string; frecuenciaVacio: string }
> = {
  agropecuaria: {
    ejes: "Centros, especies, tipos comerciales y vendedores",
    frecuenciaTitulo: "Servicios con menos frecuencia",
    frecuenciaSujeto: "Servicios",
    frecuenciaVacio: "Los servicios se facturan con su frecuencia habitual.",
  },
  carnes: {
    ejes: "Puntos de venta y grupos",
    frecuenciaTitulo: "Productos con menos frecuencia",
    frecuenciaSujeto: "Productos",
    frecuenciaVacio: "Los productos se venden con su frecuencia habitual.",
  },
};

const millones = (valor: string) =>
  `${(Number(valor) / 1_000_000).toLocaleString("es-CO", { maximumFractionDigits: 0 })} M`;

/** A qué bloque de esta misma pantalla manda cada decisión. */
const BLOQUE_POR_AMBITO: Record<string, string> = {
  cumplimiento: "gerencial-incumplimientos",
  precios: "gerencial-precios",
  rentabilidad: "gerencial-margen",
  clientes: "gerencial-clientes",
  frecuencia: "gerencial-frecuencia",
};

/**
 * Enlaces a la pantalla de detalle **ya filtrada en el miembro concreto**: el
 * producto buscado en Costos y margen, el área en el tablero de cumplimiento.
 * Las dos unidades tienen pantallas distintas, pero los mismos destinos.
 */
function enlacesDe(data: RespuestaInteligenciaGerencial) {
  const consulta = `periodo=${data.periodo}&hasta=${data.fecha_corte}`;
  const agro = data.unidad === "agropecuaria";
  const producto = (nombre: string) =>
    `${agro ? "/agro/costos-margen" : "/costos"}?${consulta}&producto=${encodeURIComponent(nombre)}`;
  const area = (fila: FilaIncumplimientoGerencial) => {
    const parametro: Record<string, string> = {
      centro_operacion: "centro",
      especie: "especie",
      tipo_comercial: "tipo_comercial",
      punto_venta: "punto_venta",
      grupo: "grupo",
    };
    const clave = parametro[fila.eje];
    if (!clave) return null;
    return `${agro ? "/agro" : "/cumplimiento"}?${consulta}&${clave}=${encodeURIComponent(fila.clave)}`;
  };
  const servicioOProducto = producto;
  return { producto, area, servicioOProducto };
}

/** Lleva la vista al bloque y lo resalta un instante para que se vea adónde llegó. */
function irAlBloque(id: string) {
  const bloque = document.getElementById(id);
  if (!bloque) return;
  bloque.scrollIntoView({ behavior: "smooth", block: "start" });
  bloque.classList.add("gerencial__bloque--resaltado");
  window.setTimeout(() => bloque.classList.remove("gerencial__bloque--resaltado"), 1800);
}

/** `+12,3 %` / `−4,0 %`, con el signo explícito que pide una variación. */
function variacion(valor: string | null | undefined): string {
  if (valor === null || valor === undefined) return "—";
  const texto = porcentaje(valor);
  return Number(valor) > 0 ? `+${texto}` : texto;
}

function tonoVariacion(valor: string | null | undefined): "exito" | "peligro" | undefined {
  if (valor === null || valor === undefined) return undefined;
  const n = Number(valor);
  if (n >= 0.02) return "exito";
  if (n <= -0.02) return "peligro";
  return undefined;
}

export function ContenidoGerencial({ data }: { data: RespuestaInteligenciaGerencial }) {
  const { diagnostico, incumplimientos, alertas, pronostico, decisiones, rentabilidad } = data;
  const rotulos = UNIDAD[data.unidad];
  const enlaces = useMemo(() => enlacesDe(data), [data]);
  const ind = diagnostico.indicadores;
  const estado = ESTADO[diagnostico.estado];
  const margenNegativo = ind.margen_porcentaje !== null && Number(ind.margen_porcentaje) < 0;

  return (
    <>
      <section
        className={`gerencial__estado gerencial__estado--${estado.tono}`}
        aria-label="Estado general"
      >
        <div className="gerencial__estado-texto">
          <p className="inteligencia__eyebrow">
            ¿Cómo está la empresa? · {periodoLargo(data.periodo)} al {fecha(data.fecha_corte)}
          </p>
          <h2>{estado.titulo}</h2>
          <p className="gerencial__titular">{diagnostico.titular}</p>
        </div>
        <ul className="gerencial__motivos" aria-label="Por qué">
          {diagnostico.motivos.map((motivo) => (
            <li key={motivo}>{motivo}</li>
          ))}
        </ul>
      </section>

      <section className="rejilla rejilla--indicadores" aria-label="Indicadores del corte">
        <Indicador
          etiqueta="Venta sin impuesto"
          valor={dinero(ind.venta)}
          tamano="mediano"
          nota={
            diagnostico.mes_anterior
              ? `${variacion(diagnostico.mes_anterior.variacion_venta)} vs. mes anterior al mismo día`
              : "Sin mes anterior cargado"
          }
          tono={tonoVariacion(diagnostico.mes_anterior?.variacion_venta)}
        />
        <Indicador
          etiqueta="Utilidad bruta"
          valor={porcentaje(ind.margen_porcentaje)}
          nota={
            ind.margen_valor !== null
              ? `${dinero(ind.margen_valor)} · ${
                  diagnostico.mes_anterior?.variacion_margen_puntos !== null &&
                  diagnostico.mes_anterior?.variacion_margen_puntos !== undefined
                    ? `${puntos(diagnostico.mes_anterior.variacion_margen_puntos)} vs. mes anterior`
                    : "sin comparación"
                }`
              : "Hay líneas sin costo en el corte"
          }
          tono={margenNegativo ? "peligro" : undefined}
        />
        <Indicador
          etiqueta="Cumplimiento"
          valor={porcentaje(ind.cumplimiento)}
          nota={
            ind.presupuesto !== null
              ? `Ideal ${porcentaje(ind.ideal)} · meta ${dineroCorto(ind.presupuesto)}`
              : "Sin presupuesto capturado"
          }
          tono={
            ind.semaforo === "ROJO" ? "peligro" : ind.semaforo === "AMARILLO" ? "aviso" : undefined
          }
        />
        <Indicador
          etiqueta="Cierre proyectado"
          valor={porcentaje(ind.cumplimiento_proyectado)}
          nota={
            ind.proyeccion !== null
              ? `${dineroCorto(ind.proyeccion)} lineal · ${dineroCorto(pronostico.diario.cierre_estimado)} por perfil semanal`
              : "Sin días hábiles parametrizados"
          }
          tono={
            ind.cumplimiento_proyectado !== null && Number(ind.cumplimiento_proyectado) < 1
              ? "aviso"
              : undefined
          }
        />
        <Indicador
          etiqueta="Venta diaria requerida"
          valor={dinero(ind.venta_diaria_requerida)}
          tamano="mediano"
          nota={`Promedio actual ${dinero(ind.venta_diaria_promedio)} por día hábil`}
          tono={
            ind.venta_diaria_requerida !== null &&
            ind.venta_diaria_promedio !== null &&
            Number(ind.venta_diaria_requerida) > Number(ind.venta_diaria_promedio)
              ? "aviso"
              : undefined
          }
        />
        <Indicador
          etiqueta="Vs. año anterior"
          valor={variacion(diagnostico.anio_anterior?.variacion_venta)}
          nota={
            diagnostico.anio_anterior
              ? diagnostico.anio_anterior.base === "mes_completo"
                ? `Cierre proyectado vs. ${periodoLargo(diagnostico.anio_anterior.periodo)} completo: ${dineroCorto(diagnostico.anio_anterior.venta)} (venta histórica)`
                : `${periodoLargo(diagnostico.anio_anterior.periodo)} al mismo día: ${dineroCorto(diagnostico.anio_anterior.venta)}`
              : "Sin el mismo mes del año anterior"
          }
          tono={tonoVariacion(diagnostico.anio_anterior?.variacion_venta)}
        />
      </section>

      <Tarjeta
        titulo="¿Qué decisiones debemos tomar hoy?"
        descripcion="Acciones deducidas de los bloques de abajo, de mayor a menor prioridad. «Ver» baja al bloque con los productos, áreas o clientes concretos; desde cada uno se abre la pantalla de detalle ya filtrada."
      >
        <ol className="gerencial__decisiones">
          {decisiones.map((decision) => (
            <Decision key={decision.titulo} decision={decision} />
          ))}
        </ol>
      </Tarjeta>

      <Tarjeta
        id="gerencial-incumplimientos"
        titulo="¿Qué áreas incumplen sus objetivos?"
        descripcion={
          <>
            {rotulos.ejes} en amarillo o rojo frente a su ideal, ordenados por los pesos
            que les faltan a la fecha. El nombre abre el tablero filtrado en esa área.{" "}
            {incumplimientos.ejes_sin_presupuesto.length > 0 ? (
              <span className="suave">
                Sin presupuesto cargado:{" "}
                {incumplimientos.ejes_sin_presupuesto.map((eje) => EJE[eje] ?? eje).join(", ")}.
              </span>
            ) : null}
          </>
        }
        sinRelleno
      >
        <Incumplimientos filas={incumplimientos.filas} enlace={enlaces.area} />
      </Tarjeta>

      <section className="gerencial__alertas" aria-label="Problemas que requieren intervención">
        <Tarjeta
          id="gerencial-precios"
          titulo={`Precio frente al ${alertas.base.costo_referencia ?? "costo"}`}
          descripcion={`Productos vendidos por debajo del ${alertas.base.costo_referencia ?? "costo"} o con menos de ${porcentaje(alertas.base.umbral_cerca_costo, 0)} sobre él. ${alertas.totales.precio_costo ?? 0} en total.`}
        >
          <ListaAlertas
            alertas={alertas.precio_costo}
            vacio="Ningún producto se vende al costo o por debajo."
            enlace={(alerta) => enlaces.producto(alerta.nombre)}
          />
        </Tarjeta>
        <Tarjeta
          id="gerencial-margen"
          titulo="Utilidad bruta negativa"
          descripcion={`Productos que pierden dinero con el costo de facturación. ${alertas.totales.margen_negativo ?? 0} en total.`}
        >
          <ListaAlertas
            alertas={alertas.margen_negativo}
            vacio="Ningún producto con utilidad bruta negativa."
            enlace={(alerta) => enlaces.producto(alerta.nombre)}
          />
        </Tarjeta>
        <Tarjeta
          id="gerencial-clientes"
          titulo="Clientes en riesgo"
          descripcion={`Llevan más del doble de su intervalo habitual de compra sin comprar (base ${alertas.base.periodo_base}). ${alertas.totales.clientes_en_riesgo ?? 0} en total.`}
        >
          <ListaAlertas alertas={alertas.clientes_en_riesgo} vacio="Todos los clientes compran a su ritmo habitual." />
        </Tarjeta>
        <Tarjeta
          id="gerencial-frecuencia"
          titulo={rotulos.frecuenciaTitulo}
          descripcion={`${rotulos.frecuenciaSujeto} facturados menos del ${porcentaje(alertas.base.umbral_frecuencia, 0)} de los días habituales. ${alertas.totales.baja_frecuencia ?? 0} en total.`}
        >
          <ListaAlertas
            alertas={alertas.baja_frecuencia}
            vacio={rotulos.frecuenciaVacio}
            enlace={(alerta) => enlaces.servicioOProducto(alerta.nombre)}
          />
        </Tarjeta>
      </section>

      <Tarjeta
        titulo="¿Qué puede pasar si seguimos así?"
        descripcion={pronostico.diario.metodo}
        className="gerencial__pronostico"
      >
        <div className="rejilla rejilla--indicadores gerencial__pronostico-cifras">
          <Indicador etiqueta="Venta a la fecha" valor={dinero(pronostico.diario.venta_a_la_fecha)} tamano="mediano" />
          <Indicador
            etiqueta="Cierre estimado"
            valor={dinero(pronostico.diario.cierre_estimado)}
            tamano="mediano"
            nota={
              pronostico.diario.presupuesto !== null
                ? `${porcentaje(pronostico.diario.cumplimiento_estimado)} de la meta de ${dineroCorto(pronostico.diario.presupuesto)}`
                : "Sin meta contra la que medir"
            }
            tono={
              pronostico.diario.cumplimiento_estimado !== null
                ? Number(pronostico.diario.cumplimiento_estimado) >= 1
                  ? "exito"
                  : "aviso"
                : undefined
            }
          />
          <Indicador
            etiqueta="Cierre lineal"
            valor={dinero(pronostico.diario.cierre_lineal)}
            tamano="mediano"
            nota="Promedio por día hábil × días hábiles del mes"
          />
          <Indicador
            etiqueta="Próximos tres meses"
            valor={
              pronostico.mensual.variacion_interanual !== null
                ? variacion(pronostico.mensual.variacion_interanual)
                : dineroCorto(pronostico.mensual.promedio_tres_meses)
            }
            nota={
              pronostico.mensual.variacion_interanual !== null
                ? "Variación interanual aplicada al mismo mes del año pasado"
                : "Promedio móvil de los tres últimos meses completos"
            }
          />
        </div>
        <PronosticoDiario data={pronostico.diario} />
        <PronosticoMensual data={pronostico.mensual} />
      </Tarjeta>

      <section className="gerencial__rentabilidad" aria-label="Rentabilidad">
        {rentabilidad.map((ranking) => (
          <Rentabilidad key={ranking.eje} ranking={ranking} />
        ))}
      </section>
    </>
  );
}

function Decision({ decision }: { decision: DecisionGerencial }) {
  const severidad = SEVERIDAD[decision.prioridad];
  const bloque = BLOQUE_POR_AMBITO[decision.ambito];
  return (
    <li className="gerencial__decision">
      <Distintivo tono={severidad.tono}>{severidad.etiqueta}</Distintivo>
      <div className="gerencial__decision-texto">
        <strong>{decision.titulo}</strong>
        <span>{decision.detalle}</span>
      </div>
      <div className="gerencial__decision-acciones">
        {bloque ? (
          <button
            type="button"
            className="boton boton--pequeno"
            onClick={() => irAlBloque(bloque)}
            title="Bajar al bloque con los productos, áreas o clientes concretos"
          >
            Ver
          </button>
        ) : null}
        {decision.ruta ? (
          <Link
            className="boton boton--sutil boton--pequeno"
            to={decision.ruta}
            title="Abrir la pantalla de detalle con este corte"
          >
            Pantalla
          </Link>
        ) : null}
      </div>
    </li>
  );
}

function Incumplimientos({
  filas,
  enlace,
}: {
  filas: FilaIncumplimientoGerencial[];
  enlace: (fila: FilaIncumplimientoGerencial) => string | null;
}) {
  if (filas.length === 0) {
    return <Vacio titulo="Ninguna área en amarillo o rojo" detalle="Todas las que tienen meta van al ideal o por encima." />;
  }
  return (
    <div className="tabla-envoltorio">
      <table className="tabla">
        <thead>
          <tr>
            <th>Eje</th>
            <th>Área</th>
            <th className="numero">Venta</th>
            <th className="numero">Meta</th>
            <th className="numero">Cumpl.</th>
            <th className="numero">Ideal</th>
            <th className="numero">Faltante a la fecha</th>
            <th className="numero">Cierre proy.</th>
            <th className="numero">Requerida / día</th>
            <th>Estado</th>
          </tr>
        </thead>
        <tbody>
          {filas.map((fila) => {
            const destino = enlace(fila);
            return (
              <tr key={`${fila.eje}-${fila.clave}`}>
                <td className="suave">{EJE[fila.eje] ?? fila.eje}</td>
                <th scope="row">
                  {destino ? (
                    <Link to={destino} className="enlace" title="Abrir el tablero filtrado en esta área">
                      {fila.nombre}
                    </Link>
                  ) : (
                    fila.nombre
                  )}
                </th>
                <td className="numero">{dinero(fila.venta)}</td>
                <td className="numero">{dinero(fila.presupuesto)}</td>
                <td className="numero">{porcentaje(fila.cumplimiento)}</td>
                <td className="numero">{porcentaje(fila.ideal)}</td>
                <td className="numero"><strong>{dinero(fila.faltante_a_la_fecha)}</strong></td>
                <td className="numero">{porcentaje(fila.cumplimiento_proyectado)}</td>
                <td className="numero">{dinero(fila.venta_diaria_requerida)}</td>
                <td><Semaforo estado={fila.semaforo} compacto /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ListaAlertas({
  alertas,
  vacio,
  enlace,
}: {
  alertas: AlertaGerencial[];
  vacio: string;
  /** Pantalla de detalle filtrada en el miembro; sin enlace, el nombre va en texto. */
  enlace?: (alerta: AlertaGerencial) => string;
}) {
  if (alertas.length === 0) return <p className="tenue">{vacio}</p>;
  return (
    <ul className="gerencial__lista">
      {alertas.map((alerta) => {
        const severidad = SEVERIDAD[alerta.severidad];
        const destino = enlace?.(alerta);
        return (
          <li key={`${alerta.tipo}-${alerta.clave}`} className="gerencial__alerta">
            <div className="gerencial__alerta-cabecera">
              {destino ? (
                <Link to={destino} className="enlace" title="Abrir en la pantalla de detalle">
                  <strong>{alerta.nombre}</strong>
                </Link>
              ) : (
                <strong>{alerta.nombre}</strong>
              )}
              <Distintivo tono={severidad.tono}>{alerta.titulo}</Distintivo>
            </div>
            <p className="gerencial__alerta-detalle">{alerta.detalle}</p>
            {alerta.impacto !== null ? (
              <span className="gerencial__alerta-impacto numero">
                {alerta.tipo === "cliente_en_riesgo" ? "Compra media " : "En juego "}
                {dinero(alerta.impacto)}
              </span>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

function PronosticoDiario({ data }: { data: RespuestaInteligenciaGerencial["pronostico"]["diario"] }) {
  const puntosAcumulados = useMemo<PuntoAcumulado[]>(
    () =>
      data.dias.map((dia, indice) => ({
        fecha: dia.fecha,
        acumulado: dia.acumulado,
        meta: dia.meta_acumulada,
        etiqueta: indice % 5 === 0 || indice === data.dias.length - 1 ? dia.fecha.slice(-2) : undefined,
      })),
    [data.dias],
  );
  const corte = data.dias.findIndex((dia) => dia.real === null);
  return (
    <div className="gerencial__diario">
      <h3>Cierre del mes día a día</h3>
      <p className="suave">
        Acumulado real hasta el corte y estimado desde el día{" "}
        {corte > 0 ? data.dias[corte]?.fecha.slice(-2) : "siguiente"}; la línea de meta es el
        presupuesto repartido linealmente en el mes.
      </p>
      <TendenciaAcumulada
        puntos={puntosAcumulados}
        titulo="Venta acumulada real y estimada contra meta acumulada"
        formatear={dinero}
        formatearEje={millones}
      />
    </div>
  );
}

function PronosticoMensual({ data }: { data: RespuestaInteligenciaGerencial["pronostico"]["mensual"] }) {
  const columnas = useMemo<ColumnaComparada[]>(
    () =>
      data.meses.map((mes) => ({
        clave: mes.periodo,
        etiqueta: mesCorto(mes.periodo),
        valor: mes.real !== null && mes.estimado === null ? mes.real : mes.estimado,
        referencia: mes.presupuesto,
        atenuada: mes.estimado !== null,
      })),
    [data.meses],
  );
  return (
    <div className="gerencial__mensual">
      <h3>Doce meses reales y tres estimados</h3>
      <p className="suave">
        Las columnas atenuadas son estimaciones: el cierre del mes en curso y los tres meses
        siguientes.{" "}
        {data.meses.find((mes) => mes.metodo?.startsWith("estacional"))
          ? "Método estacional: mismo mes del año anterior × variación interanual de los tres últimos meses completos."
          : "Método: promedio móvil de los tres últimos meses completos (no hay año anterior cargado)."}
      </p>
      <ColumnasComparadas
        columnas={columnas}
        titulo="Venta mensual real y estimada frente a presupuesto"
        formatear={dinero}
        mostrarValores
        formatearCifra={millones}
        notaSinReferencia=""
      />
    </div>
  );
}

function Rentabilidad({ ranking }: { ranking: RankingRentabilidadGerencial }) {
  const eje = EJE[ranking.eje] ?? ranking.eje;
  return (
    <Tarjeta
      titulo={`Rentabilidad por ${eje.toLowerCase()}`}
      descripcion={`Los que más utilidad bruta dejan y los de peor utilidad con venta de al menos ${dineroCorto(ranking.venta_minima)}.${ranking.sin_margen > 0 ? ` ${numero(ranking.sin_margen)} sin utilidad calculable.` : ""}`}
      sinRelleno
    >
      <div className="gerencial__ranking">
        <TablaRentabilidad titulo="Mejores" filas={ranking.mejores} />
        <TablaRentabilidad titulo="Peores" filas={ranking.peores} />
      </div>
    </Tarjeta>
  );
}

function TablaRentabilidad({
  titulo,
  filas,
}: {
  titulo: string;
  filas: RankingRentabilidadGerencial["mejores"];
}) {
  const idTitulo = useId();
  return (
    <div className="gerencial__ranking-bloque">
    <h3 id={idTitulo} className="gerencial__ranking-titulo">{titulo}</h3>
    <div className="tabla-envoltorio">
    <table className="tabla" aria-labelledby={idTitulo}>
      <thead>
        <tr>
          <th>Nombre</th>
          <th className="numero">Venta</th>
          <th className="numero">Utilidad bruta</th>
          <th className="numero">%</th>
        </tr>
      </thead>
      <tbody>
        {filas.length === 0 ? (
          <tr>
            <td colSpan={4} className="tenue">Sin filas con utilidad calculable.</td>
          </tr>
        ) : (
          filas.map((fila) => (
            <tr key={fila.clave}>
              <th scope="row">{fila.nombre}</th>
              <td className="numero">{dineroCorto(fila.venta)}</td>
              <td className="numero">{dineroCorto(fila.margen_valor)}</td>
              <td className={`numero${Number(fila.margen_porcentaje ?? 0) < 0 ? " negativo" : ""}`}>
                {porcentaje(fila.margen_porcentaje)}
              </td>
            </tr>
          ))
        )}
      </tbody>
    </table>
    </div>
    </div>
  );
}
