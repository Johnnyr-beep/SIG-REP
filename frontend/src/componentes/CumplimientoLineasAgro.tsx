import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { CumplimientoLineas, EstadoLineaNegocio, LineaNegocio } from "@/api/tiposAgro";
import { Tarjeta } from "@/componentes/comunes";
import { dinero, numero, porcentaje } from "@/utilidades/formato";

/**
 * Cumplimiento por línea de negocio: la tabla ejecutiva de gerencia en
 * tarjetas. Una tarjeta por línea (Gerencia comercial, Oficina, Servicios,
 * Negocios especiales, Montería), los totales con borde verde y el gran total
 * de la compañía como franja de cierre. Cada tarjeta trae presupuesto, venta,
 * la barra de cumplimiento con la marca del ideal del período, la proyección
 * al cierre y el semáforo sobre esa proyección.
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

function Semaforo({ estado, valor }: { estado: EstadoLineaNegocio; valor: string | null }) {
  return (
    <span className={`lineas__semaforo lineas__semaforo--${estado}`} title={ETIQUETA_ESTADO[estado]}>
      {valor === null ? ETIQUETA_ESTADO[estado] : `Proy. ${porcentaje(valor, 0)}`}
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

function TarjetaLinea({
  linea,
  ideal,
  periodo,
  hasta,
  ancha,
}: {
  linea: LineaNegocio;
  ideal: string | null;
  periodo: string;
  hasta?: string;
  ancha?: boolean;
}) {
  const etiquetaEnlace = ETIQUETA_ENLACE[linea.clave];
  return (
    <article
      className={`lineas__tarjeta${linea.es_total ? " lineas__tarjeta--total" : ""}${ancha ? " lineas__tarjeta--ancha" : ""}`}
    >
      <header className="lineas__enc">
        <div>
          <h3 className="lineas__nombre">{linea.nombre}</h3>
          <p className="lineas__que">{linea.descripcion}</p>
        </div>
        <Semaforo estado={linea.estado} valor={linea.proyeccion_porcentaje} />
      </header>
      <dl className={`lineas__cifras${ancha ? " lineas__cifras--tres" : ""}`}>
        <div>
          <dt>Ppto del mes</dt>
          <dd>{dinero(linea.presupuesto)}</dd>
        </div>
        <div>
          <dt>Venta al corte</dt>
          <dd>{dinero(linea.venta)}</dd>
        </div>
        {ancha ? (
          <div>
            <dt>Proyección</dt>
            <dd>{dinero(linea.proyeccion)}</dd>
          </div>
        ) : null}
      </dl>
      <Barra linea={linea} ideal={ideal} />
      {!ancha ? (
        <footer className="lineas__pie">
          <span>
            Proyección <b>{dinero(linea.proyeccion)}</b>
          </span>
          {linea.enlace && etiquetaEnlace ? (
            <Link to={enlaceConCorte(linea.enlace, periodo, hasta)}>{etiquetaEnlace} ›</Link>
          ) : null}
        </footer>
      ) : null}
    </article>
  );
}

function FranjaGranTotal({ linea, ideal }: { linea: LineaNegocio; ideal: string | null }) {
  return (
    <article className="lineas__tarjeta lineas__tarjeta--gran">
      <div>
        <h3 className="lineas__nombre">{linea.nombre}</h3>
        <p className="lineas__que">{linea.descripcion} · es el «Presupuesto del mes» de las tarjetas superiores</p>
      </div>
      <div>
        <span className="lineas__k">Ppto del mes</span>
        <strong className="lineas__v">{dinero(linea.presupuesto)}</strong>
      </div>
      <div>
        <span className="lineas__k">Venta al corte</span>
        <strong className="lineas__v">{dinero(linea.venta)}</strong>
      </div>
      <div>
        <span className="lineas__k">Cumplimiento{ideal ? ` · ideal ${porcentaje(ideal, 0)}` : ""}</span>
        <Barra linea={linea} ideal={ideal} />
      </div>
      <div>
        <span className="lineas__k">Proyección al cierre</span>
        <strong className="lineas__v">
          {dinero(linea.proyeccion)} <Semaforo estado={linea.estado} valor={linea.proyeccion_porcentaje} />
        </strong>
      </div>
    </article>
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
  const porClave = new Map(datos.lineas.map((linea) => [linea.clave, linea]));
  const orden: LineaNegocio["clave"][] = [
    "gerencia_comercial",
    "oficina",
    "distribucion",
    "servicios",
    "negocios_especiales",
    "gran_total",
    "monteria",
    "total_planta",
  ];
  const granTotal = porClave.get("gran_total_compania");
  const sinPresupuesto = datos.lineas.every((linea) => Number(linea.presupuesto) === 0);
  const sinClasificar = Number(datos.venta_sin_clasificar);
  const umbralMeta = porcentaje(datos.umbral_meta, 0);
  const umbralRiesgo = porcentaje(datos.umbral_riesgo, 0);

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
    >
      {sinPresupuesto ? (
        <p className="aviso aviso--advertencia" role="status">
          Este mes no tiene presupuesto ejecutivo capturado. Captúralo en{" "}
          <Link to={`/agro/presupuesto?periodo=${periodo}`}>Presupuesto → PPTO del mes</Link> para ver el cumplimiento
          y la proyección por línea; la venta ya está repartida.
        </p>
      ) : null}
      <div className="lineas__rejilla">
        {orden.map((clave) => {
          const linea = porClave.get(clave);
          if (!linea) return null;
          return (
            <TarjetaLinea
              key={clave}
              linea={linea}
              ideal={clave === "monteria" ? idealMonteria(datos) : datos.ideal}
              periodo={periodo}
              hasta={hasta}
              ancha={clave === "total_planta"}
            />
          );
        })}
        {granTotal ? <FranjaGranTotal linea={granTotal} ideal={datos.ideal} /> : null}
      </div>
      <p className="lineas__leyenda">
        <span className="lineas__leyenda-item lineas__leyenda-item--en_meta">Proy. ≥ {umbralMeta}: en meta</span>
        <span className="lineas__leyenda-item lineas__leyenda-item--en_riesgo">
          {umbralRiesgo} – {umbralMeta}: en riesgo
        </span>
        <span className="lineas__leyenda-item lineas__leyenda-item--atrasado">&lt; {umbralRiesgo}: atrasado</span>
        <span className="lineas__leyenda-nota">
          La marca │ es el ideal del período. Proyección = venta ÷ días transcurridos × días hábiles del centro.
          {sinClasificar > 0 ? ` Fuera de las líneas: ${dinero(datos.venta_sin_clasificar)} sin tipo de ítem.` : ""}
        </span>
      </p>
    </Tarjeta>
  );
}

function idealMonteria(datos: CumplimientoLineas): string | null {
  if (!datos.dias_habiles_monteria || !datos.dias_trabajados_monteria) return datos.ideal;
  const habiles = Number(datos.dias_habiles_monteria);
  if (habiles === 0) return datos.ideal;
  return String(Number(datos.dias_trabajados_monteria) / habiles);
}
