import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { CumplimientoLineas, EstadoLineaNegocio, LineaNegocio } from "@/api/tiposAgro";
import { Tarjeta } from "@/componentes/comunes";
import { dinero, numero, porcentaje } from "@/utilidades/formato";

/**
 * Cumplimiento por línea de negocio: la tabla ejecutiva de gerencia, en vivo.
 * Una fila por línea (Gerencia comercial, Oficina, Servicios, Negocios
 * especiales, Montería) con sus totales sombreados y el gran total de la
 * compañía al cierre. Cada fila trae presupuesto, venta, la barra de
 * cumplimiento con la marca del ideal del período, la proyección al cierre y
 * el semáforo sobre esa proyección.
 */

const ETIQUETA_ESTADO: Record<EstadoLineaNegocio, string> = {
  en_meta: "En meta",
  en_riesgo: "En riesgo",
  atrasado: "Atrasado",
  sin_presupuesto: "Sin presupuesto",
};

const ETIQUETA_ENLACE: Partial<Record<LineaNegocio["clave"], string>> = {
  gerencia_comercial: "Ver vendedores",
  oficina: "Ver vendedores",
  servicios: "Ver servicios",
  negocios_especiales: "Ver clientes",
  monteria: "Ventas Montería",
};

function tonoCumplimiento(linea: LineaNegocio, ideal: string | null): EstadoLineaNegocio {
  // La barra se colorea por lo que lleva frente al ideal del período; el chip,
  // por la proyección. Así se ven las dos lecturas sin mezclarlas.
  if (linea.cumplimiento === null || ideal === null) return "sin_presupuesto";
  const brecha = Number(linea.cumplimiento) - Number(ideal);
  if (brecha >= -0.02) return "en_meta";
  if (brecha >= -0.1) return "en_riesgo";
  return "atrasado";
}

function ancho(valor: string | null): string {
  if (valor === null) return "0%";
  return `${Math.max(0, Math.min(100, Number(valor) * 100)).toFixed(1)}%`;
}

function enlaceConCorte(enlace: string, periodo: string, hasta?: string): string {
  const [ruta, consulta] = enlace.split("?");
  const parametros = new URLSearchParams(consulta ?? "");
  parametros.set("periodo", periodo);
  if (hasta) parametros.set("hasta", hasta);
  return `${ruta}?${parametros.toString()}`;
}

function idealMonteria(datos: CumplimientoLineas): string | null {
  if (!datos.dias_habiles_monteria || !datos.dias_trabajados_monteria) return datos.ideal;
  const habiles = Number(datos.dias_habiles_monteria);
  if (habiles === 0) return datos.ideal;
  return String(Number(datos.dias_trabajados_monteria) / habiles);
}

function Semaforo({ estado, valor }: { estado: EstadoLineaNegocio; valor: string | null }) {
  return (
    <span className={`lineas__semaforo lineas__semaforo--${estado}`} title={ETIQUETA_ESTADO[estado]}>
      {valor === null ? ETIQUETA_ESTADO[estado] : porcentaje(valor, 0)}
    </span>
  );
}

function Barra({ linea, ideal }: { linea: LineaNegocio; ideal: string | null }) {
  const tono = tonoCumplimiento(linea, ideal);
  return (
    <div className={`lineas__cumpl lineas__cumpl--${tono}`}>
      <div
        className="lineas__pista"
        role="img"
        aria-label={`Cumplimiento ${porcentaje(linea.cumplimiento, 0)}${ideal ? `, ideal ${porcentaje(ideal, 0)}` : ""}`}
      >
        <i style={{ width: ancho(linea.cumplimiento) }} />
        {ideal ? <b style={{ left: ancho(ideal) }} title={`Ideal del período ${porcentaje(ideal, 1)}`} /> : null}
      </div>
      <span className="lineas__pct">{porcentaje(linea.cumplimiento, 0)}</span>
    </div>
  );
}

function FilaLinea({
  linea,
  ideal,
  periodo,
  hasta,
  ultima,
}: {
  linea: LineaNegocio;
  ideal: string | null;
  periodo: string;
  hasta?: string;
  ultima?: boolean;
}) {
  const etiquetaEnlace = ETIQUETA_ENLACE[linea.clave];
  const clase = [
    linea.es_total ? "lineas__fila--total" : "",
    ultima ? "lineas__fila--gran" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <tr className={clase || undefined}>
      <th scope="row" className="lineas__nombre">{linea.nombre}</th>
      <td className="lineas__que">
        {linea.descripcion}
        {ultima ? " · es el «Presupuesto del mes» de las tarjetas superiores" : ""}
      </td>
      <td className="numero">{dinero(linea.presupuesto)}</td>
      <td className="numero">{dinero(linea.venta)}</td>
      <td className="numero lineas__celda-cumpl">
        <Barra linea={linea} ideal={ideal} />
      </td>
      <td className="numero">{dinero(linea.proyeccion)}</td>
      <td className="numero">
        <Semaforo estado={linea.estado} valor={linea.proyeccion_porcentaje} />
      </td>
      <td className="lineas__enlace">
        {linea.enlace && etiquetaEnlace ? (
          <Link to={enlaceConCorte(linea.enlace, periodo, hasta)}>{etiquetaEnlace} ›</Link>
        ) : null}
      </td>
    </tr>
  );
}

export function CumplimientoLineasAgro({
  datos,
  periodo,
  hasta,
  acciones,
}: {
  datos: CumplimientoLineas;
  periodo: string;
  hasta?: string;
  acciones?: ReactNode;
}) {
  const sinPresupuesto = datos.lineas.every((linea) => Number(linea.presupuesto) === 0);
  const sinClasificar = Number(datos.venta_sin_clasificar);
  const umbralMeta = porcentaje(datos.umbral_meta, 0);
  const umbralRiesgo = porcentaje(datos.umbral_riesgo, 0);
  const mes = periodo.slice(5, 7);
  const mesNombre = new Date(Number(periodo.slice(0, 4)), Number(mes) - 1, 1).toLocaleDateString("es-CO", { month: "long" });

  return (
    <Tarjeta
      className="tarjeta--lineas"
      titulo="Cumplimiento por línea de negocio"
      descripcion="Presupuesto ejecutivo del mes frente a la venta sin IVA del corte, y proyección al cierre a ritmo actual."
      acciones={
        <div className="lineas__chips">
          <span className="lineas__chip">
            Días hábiles <b>{numero(datos.dias_habiles)}</b>
          </span>
          <span className="lineas__chip">
            Transcurridos <b>{numero(datos.dias_trabajados)}</b>
          </span>
          <span className="lineas__chip">
            Avance del mes <b>{porcentaje(datos.ideal, 0)}</b>
          </span>
          {acciones}
        </div>
      }
      sinRelleno
    >
      {sinPresupuesto ? (
        <p className="aviso aviso--advertencia lineas__aviso" role="status">
          Este mes no tiene presupuesto ejecutivo capturado. Captúralo en{" "}
          <Link to={`/agro/presupuesto?periodo=${periodo}`}>Presupuesto → PPTO del mes</Link> para ver el cumplimiento
          y la proyección por línea; la venta ya está repartida.
        </p>
      ) : null}
      <div className="tabla-envoltorio">
        <table className="tabla tabla--compacta tabla--lineas">
          <thead>
            <tr>
              <th scope="col">Línea</th>
              <th scope="col">Qué incluye</th>
              <th scope="col" className="numero">Ppto {mesNombre}</th>
              <th scope="col" className="numero">Venta {mesNombre}</th>
              <th scope="col" className="numero" title="Venta ÷ presupuesto; la marca │ es el ideal del período">Cumpl. %</th>
              <th scope="col" className="numero" title="Venta ÷ días transcurridos × días hábiles del centro">Proy. $</th>
              <th scope="col" className="numero" title="Proyección ÷ presupuesto">Proy. %</th>
              <th scope="col" />
            </tr>
          </thead>
          <tbody>
            {datos.lineas.map((linea, indice) => (
              <FilaLinea
                key={linea.clave}
                linea={linea}
                ideal={linea.clave === "monteria" ? idealMonteria(datos) : datos.ideal}
                periodo={periodo}
                hasta={hasta}
                ultima={indice === datos.lineas.length - 1}
              />
            ))}
          </tbody>
        </table>
      </div>
      <p className="lineas__leyenda">
        <span className="lineas__leyenda-item lineas__leyenda-item--en_meta">Proy. % ≥ {umbralMeta}: en meta</span>
        <span className="lineas__leyenda-item lineas__leyenda-item--en_riesgo">
          Entre {umbralRiesgo} y {umbralMeta}: en riesgo
        </span>
        <span className="lineas__leyenda-item lineas__leyenda-item--atrasado">Menor a {umbralRiesgo}: atrasado</span>
        <span className="lineas__leyenda-nota">
          La marca │ en la barra de cumplimiento es el ideal del período ({porcentaje(datos.ideal, 0)}). Proy. $ = venta ÷
          días transcurridos × días hábiles del centro.
          {sinClasificar > 0 ? ` Fuera de las líneas: ${dinero(datos.venta_sin_clasificar)} sin tipo de ítem.` : ""}
        </span>
      </p>
    </Tarjeta>
  );
}
