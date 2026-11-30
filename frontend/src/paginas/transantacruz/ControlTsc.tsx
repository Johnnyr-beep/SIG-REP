/**
 * Control documental y calidad de datos.
 *
 * La hoja «Control» del informe, calculada en lugar de redactada: consecutivos
 * faltantes, reversiones, valores atípicos, fechas fuera de secuencia,
 * facturación en bloques, remesas sin placa y concentración de clientes.
 */

import { useControlTsc } from "@/api/consultasTsc";
import type { HallazgoTsc } from "@/api/tiposTsc";
import { AvisoError, Cargando, Distintivo, Tarjeta, Vacio } from "@/componentes/comunes";
import { numero } from "@/utilidades/formato";

import { FiltrosTsc, useAnioTsc } from "./comunesTsc";

const TONO: Record<HallazgoTsc["severidad"], "neutro" | "aviso" | "peligro"> = {
  info: "neutro",
  aviso: "aviso",
  critico: "peligro",
};

const ETIQUETA: Record<HallazgoTsc["severidad"], string> = {
  info: "Sin novedad",
  aviso: "Revisar",
  critico: "Crítico",
};

export function ControlTsc() {
  const [anio, setAnio] = useAnioTsc();
  const { data, isLoading, error } = useControlTsc(anio);

  const conNovedad = data?.hallazgos.filter((h) => h.severidad !== "info") ?? [];
  const sinNovedad = data?.hallazgos.filter((h) => h.severidad === "info") ?? [];

  return (
    <div className="pila">
      <FiltrosTsc anio={anio} onAnio={setAnio} />
      <AvisoError error={error} />
      {isLoading ? <Cargando texto="Revisando la facturación…" /> : null}

      {data && data.hallazgos.length === 0 ? (
        <Vacio titulo="Sin facturación que revisar" detalle="Cargue la exportación de Avansat en Ingesta." />
      ) : null}

      {data && data.hallazgos.length > 0 ? (
        <>
          <section className="reportes-comerciales__cabecera">
            <p className="inteligencia__eyebrow">Hallazgos de control</p>
            <h2>
              {conNovedad.length} de {data.hallazgos.length} controles con novedad
            </h2>
            <p className="suave">
              Cada control dice qué encontró, cuántos casos y qué conviene hacer. Los ejemplos son los primeros
              casos; el detalle completo está en Facturas.
            </p>
          </section>

          <div className="rejilla rejilla--panel rejilla--dos">
            {[...conNovedad, ...sinNovedad].map((h) => (
              <Tarjeta
                key={h.clave}
                titulo={h.titulo}
                acciones={<Distintivo tono={TONO[h.severidad]}>{ETIQUETA[h.severidad]}</Distintivo>}
              >
                <p>
                  <strong>{numero(h.cantidad)}</strong> · {h.detalle}
                </p>
                <p className="tenue">{h.accion}</p>
                {h.ejemplos.length > 0 ? (
                  <ul className="lista-simple">
                    {h.ejemplos.map((ejemplo) => (
                      <li key={ejemplo} className="mono">
                        {ejemplo}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </Tarjeta>
            ))}
          </div>
        </>
      ) : null}
    </div>
  );
}
