"""Configuración de la aplicación.

Toda la configuración proviene de variables de entorno (12-factor). No se admiten
valores por defecto para secretos: la aplicación se niega a arrancar si faltan,
en lugar de operar con una clave conocida y publicada en el repositorio.

Portado de GSC ONE. El prefijo de variables cambia de `GSC_` a `SIGREP_` y se
añaden los parámetros propios del reporte (umbrales del semáforo, fuente de
venta).
"""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Any, Literal

from pydantic import AliasChoices, Field, SecretStr, computed_field, field_validator
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.sources.providers.env import EnvSettingsSource


class _CSVEnvSource(EnvSettingsSource):
    """Env source que acepta listas como CSV además de JSON."""

    def prepare_field_value(
        self,
        field_name: str,
        field: FieldInfo,
        value: Any,
        value_is_complex: bool,
    ) -> Any:
        is_complex, _ = self._field_is_complex(field)
        if (
            (is_complex or value_is_complex)
            and isinstance(value, str)
            and not value.lstrip().startswith(("[", "{"))
        ):
            return [item.strip() for item in value.split(",") if item.strip()]
        return super().prepare_field_value(field_name, field, value, value_is_complex)


#: Nombres con los que el contenedor se consulta a sí mismo. Van siempre en
#: `hosts_efectivos`: sin ellos la sonda de salud se rechaza y el contenedor
#: nunca llega a estar sano. Ver `Settings.hosts_efectivos`.
HOSTS_SONDA = ("127.0.0.1", "localhost")

Entorno = Literal["local", "desarrollo", "pruebas", "produccion"]
MotorBD = Literal["postgresql", "mssql"]
#: Implementación del puerto `FuenteVenta` (§5 de la especificación). Cambiar de
#: una a otra es una variable de entorno, nunca un refactor.
FuenteVentaConfigurada = Literal["excel", "siesa"]

#: Unidad de negocio que sirve **esta** instancia. No es una preferencia visual:
#: decide que pantallas tienen sentido y contra que tablas se consulta.
#:
#: `todas` es el caso de hoy y por eso es el valor por omision: carnes y
#: agropecuaria comparten base y cadena de migraciones, y el selector de marca
#: elige cual se mira. El valor existe para el dia que una unidad se lleve a su
#: propio despliegue: puesto en `agropecuaria`, la interfaz deja de ofrecer
#: carnes en vez de llevar a alguien a unas tablas vacias.
UnidadNegocio = Literal[
    "todas",
    "carnes",
    "agropecuaria",
    "carnes-frias",
    "grupo-santacruz",
    "agroporcicola",
    "transantacruz",
]

#: Que unidades tienen modulo construido. `carnes-frias` es hoy una marca sin
#: backend: aparece en el selector desactivada y con su motivo, que es mas
#: honesto que llevar a quien la elija a las pantallas de carnes con datos que
#: no son los suyos.
UNIDADES_CON_MODULO: tuple[UnidadNegocio, ...] = (
    "carnes",
    "agropecuaria",
    "carnes-frias",
    "grupo-santacruz",
    "agroporcicola",
    "transantacruz",
)

#: Unidades sin modulo de venta operativa compartido con carnes/agropecuaria:
#: cada una con su propia base —misma forma que Grupo Santacruz—, aislada por
#: conexion. No implica que compartan modulo entre si; solo que quedan fuera
#: del listado por defecto de `unidades_disponibles` mientras no tengan base
#: configurada.
UNIDADES_BASE_PROPIA: tuple[UnidadNegocio, ...] = (
    "grupo-santacruz",
    "agroporcicola",
    "transantacruz",
)

#: Esquemas heredados que los proveedores gestionados siguen entregando y que
#: SQLAlchemy 2 ya no reconoce.
_ALIAS_ESQUEMA = {
    "postgres://": "postgresql+psycopg://",
    "postgresql://": "postgresql+psycopg://",
    "postgresql+psycopg2://": "postgresql+psycopg://",
}


def _normalizar_url(url: str) -> str:
    """Ajusta el esquema de una URL de conexión al driver instalado."""
    for viejo, nuevo in _ALIAS_ESQUEMA.items():
        if url.startswith(viejo):
            return nuevo + url[len(viejo) :]
    return url


class Settings(BaseSettings):
    """Parámetros de ejecución de SIGREP."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SIGREP_",
        populate_by_name=True,
        extra="ignore",
        frozen=True,
    )

    @classmethod
    def settings_customise_sources(cls, settings_cls, **kwargs):  # type: ignore[no-untyped-def,override]
        sources = super().settings_customise_sources(settings_cls, **kwargs)
        return tuple(
            _CSVEnvSource(settings_cls) if isinstance(s, EnvSettingsSource) else s for s in sources
        )

    # ── Identidad de la aplicación ────────────────────────────────────────────
    nombre_app: str = "SIGREP"
    version: str = "1.0.0"
    entorno: Entorno = "local"
    api_prefix: str = "/api/v1"

    # ── Seguridad ─────────────────────────────────────────────────────────────
    secret_key: SecretStr = Field(
        ...,
        description="Clave HMAC para firmar los JWT. Mínimo 32 caracteres.",
    )
    jwt_algoritmo: str = "HS256"
    access_token_minutos: int = Field(default=30, ge=5, le=480)
    refresh_token_dias: int = Field(default=7, ge=1, le=30)

    # Bloqueo de cuenta tras intentos fallidos (mitiga fuerza bruta).
    max_intentos_login: int = Field(default=5, ge=3, le=10)
    minutos_bloqueo_cuenta: int = Field(default=15, ge=5, le=120)

    cors_origenes: list[str] = Field(default_factory=list)

    #: Nombres de host que la API acepta en producción (defensa contra Host
    #: header injection). Si se deja vacío se derivan de `cors_origenes`, que no
    #: siempre coinciden: detrás de un proxy inverso el `Host` que llega es el
    #: del dominio público mientras que CORS puede estar configurado con otro
    #: origen, y el síntoma —400 «Invalid host header»— no menciona nunca la
    #: palabra CORS.
    hosts_permitidos: list[str] = Field(default_factory=list)

    # ── Base de datos ─────────────────────────────────────────────────────────
    #: Motor de destino. El esquema es idéntico en ambos: los modelos usan tipos
    #: genéricos de SQLAlchemy y las migraciones se generan sin dialecto.
    db_motor: MotorBD = "postgresql"

    db_servidor: str = "localhost"
    db_puerto: int = 5432
    db_nombre: str = "sigrep"
    db_usuario: str = "sigrep_app"
    db_password: SecretStr = SecretStr("")
    #: Solo aplica a SQL Server.
    db_driver: str = "ODBC Driver 18 for SQL Server"
    db_encrypt: bool = True
    db_trust_cert: bool = False
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    #: Por debajo de los ~4 minutos tras los que el NAT de la nube descarta en
    #: silencio una conexión inactiva. Una conexión del pool más vieja que eso
    #: puede ser un agujero negro: la consulta nunca responde y nunca falla.
    db_pool_recycle_seg: int = Field(default=180, ge=30, le=3600)
    #: Segundos para abrir la conexión TCP+libpq antes de rendirse.
    db_connect_timeout_seg: int = Field(default=10, ge=1, le=120)
    db_echo: bool = False

    # Permite apuntar a SQLite en pruebas sin tocar el resto de la configuración.
    db_url_override: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DB_CARNES_SANTACRUZ", "SIGREP_DB_URL_OVERRIDE"),
    )

    # ── Reglas de negocio parametrizables ─────────────────────────────────────
    #: Umbral del semáforo (§4.1). El verde es `cumplimiento >= ideal`; el
    #: amarillo llega hasta este factor del ideal y por debajo es rojo.
    #: PENDIENTE DE CONFIRMAR CON EL USUARIO: supuesto 0.90.
    factor_semaforo_amarillo: Decimal = Field(default=Decimal("0.90"), gt=0, le=1)

    #: Días hábiles sembrados para las zonas cuyo calendario aún no confirma el
    #: negocio (§8.1 de la especificación). Supuesto: 28.
    dias_habiles_por_defecto: Decimal = Field(default=Decimal("28"), gt=0, le=31)

    #: Implementación activa del puerto `FuenteVenta` (§5). `excel` lee el libro
    #: que hoy arma el negocio; `siesa` responde 501 mientras su API no llegue.
    fuente_venta: FuenteVentaConfigurada = "excel"

    #: Unidad que sirve esta instancia. La publica `GET /salud` para que la
    #: interfaz sepa que menu montar sin que el usuario tenga que acertar.
    unidad: UnidadNegocio = "todas"

    #: Conexión a la base de **Agropecuaria**. Vacío significa «no hay segunda
    #: base»: las dos unidades comparten una, que es como arrancó el sistema y
    #: lo que sigue pasando en cualquier despliegue que no defina esta variable.
    #: Ponerla es lo que separa de verdad las dos compañías, porque a partir de
    #: ahí un token de carnes no puede leer agropecuaria aunque alguien escriba
    #: la ruta a mano: no está conectado a esa base.
    db_url_agro: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DB_AGROPECUARIA", "SIGREP_DB_URL_AGRO"),
    )
    #: Base exclusiva de Carnes Frías. No puede caer a la base de Carnes: una
    #: omisión debe fallar antes de que una carga de la compañía 8 se mezcle.
    db_url_carnes_frias: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DB_CARNES_FRIAS_SANTACRUZ", "SIGREP_DB_URL_CARNES_FRIAS"),
    )
    #: Base exclusiva de la instancia corporativa. El consolidado financiero
    #: debe partir de fuentes homologadas y nunca de una conexión reutilizada
    #: de un negocio operativo.
    db_url_grupo_santacruz: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DB_GRUPO_SANTACRUZ", "SIGREP_DB_URL_GRUPO_SANTACRUZ"),
    )
    #: Bases de las dos unidades financieras nuevas, mismo patrón que Grupo
    #: Santacruz: sin URL propia, `url_de_unidad` se niega a arrancar la sesión
    #: en lugar de caer a la base de otra compañía.
    db_url_agroporcicola: str | None = None
    db_url_transantacruz: str | None = None
    #: Dirección pública de la instancia corporativa. La instancia operativa
    #: solo publica este enlace en su selector; nunca usa esta URL para abrir
    #: una conexión de base de datos.
    url_instancia_grupo_santacruz: str | None = None

    def url_de_unidad(self, unidad: str) -> str:
        """La cadena de conexión que le toca a una unidad.

        Sin `db_url_agro` devuelve la de siempre para las dos. No es un fallo
        silencioso: es el estado anterior a la separación, y hacerlo explícito
        aquí evita que el resto del código tenga que preguntárselo.
        """
        if unidad == "agropecuaria" and self.db_url_agro:
            return _normalizar_url(self.db_url_agro)
        if unidad == "carnes-frias":
            if not self.db_url_carnes_frias:
                raise ValueError(
                    "Carnes Frías requiere SIGREP_DB_URL_CARNES_FRIAS; "
                    "no puede usar la base de Carnes."
                )
            return _normalizar_url(self.db_url_carnes_frias)
        if unidad == "grupo-santacruz":
            if not self.db_url_grupo_santacruz:
                raise ValueError(
                    "Grupo Santacruz requiere SIGREP_DB_URL_GRUPO_SANTACRUZ; "
                    "no puede usar la base de una unidad operativa."
                )
            return _normalizar_url(self.db_url_grupo_santacruz)
        if unidad == "agroporcicola":
            if not self.db_url_agroporcicola:
                raise ValueError(
                    "Agroporcicola requiere SIGREP_DB_URL_AGROPORCICOLA; "
                    "no puede usar la base de otra unidad."
                )
            return _normalizar_url(self.db_url_agroporcicola)
        if unidad == "transantacruz":
            if not self.db_url_transantacruz:
                raise ValueError(
                    "Transantacruz requiere SIGREP_DB_URL_TRANSANTACRUZ; "
                    "no puede usar la base de otra unidad."
                )
            return _normalizar_url(self.db_url_transantacruz)
        return self.database_url

    @property
    def bases_separadas(self) -> bool:
        """¿Cada unidad tiene su propia base?

        Lo publica `GET /salud` para que se pueda comprobar desde fuera sin
        entrar al servidor: es la diferencia entre «las cifras no se mezclan
        porque el código está bien escrito» y «no se mezclan porque no hay
        conexión por la que puedan pasar».
        """
        return bool(self.db_url_agro and self.db_url_carnes_frias)

    @property
    def unidades_disponibles(self) -> list[str]:
        """Las unidades que esta instancia puede mostrar de verdad.

        Con `unidad = todas` son las que tienen modulo construido; fijada a una,
        solo esa. Lo consume el selector de marca para desactivar el resto en
        lugar de dejar que alguien entre a una pantalla sin datos detras.
        """
        if self.unidad == "todas":
            unidades: list[str] = [
                unidad
                for unidad in UNIDADES_CON_MODULO
                if unidad not in ("carnes-frias", *UNIDADES_BASE_PROPIA)
            ]
            if self.db_url_carnes_frias:
                unidades.append("carnes-frias")
            if self.db_url_grupo_santacruz:
                unidades.append("grupo-santacruz")
            if self.db_url_agroporcicola:
                unidades.append("agroporcicola")
            if self.db_url_transantacruz:
                unidades.append("transantacruz")
            return unidades
        return [self.unidad]

    #: Ruta del libro que lee `FuenteVentaExcel` en `POST /ingesta/ejecutar`.
    #: Sin ella, la carga automática falla con un mensaje que dice qué
    #: configurar, y queda el camino de `POST /ingesta/archivo`, que trae el
    #: libro en la petición. No se le pone valor por defecto a propósito: una
    #: ruta adivinada es una ingesta que carga el archivo equivocado en silencio.
    ruta_archivo_venta: str | None = None

    #: Tope de filas que devuelve un reporte de clientes sin paginar.
    max_filas_reporte_clientes: int = Field(default=500, ge=10, le=5000)

    # ── API de consulta de SIESA (§5) ─────────────────────────────────────────
    #
    # Lo consume `FuenteVentaSiesa` contra `/ventas/costos-razon-social`. Su
    # encabezado explica por qué `fecha_fin` es inclusiva y por qué los dos
    # valores de `Origen` se suman; aquí solo viven los valores.

    siesa_url_base: str = "https://apiconsulta.grupo-santacruz.com"

    #: Token de la API. Se envía en la cabecera `Authorization` con el valor
    #: pelado —sin `Bearer`—. Se admite con y sin el prefijo `1-`, que es un
    #: identificador de clave y no parte del secreto: la fuente lo quita.
    #: `SecretStr` para que no aparezca en un `repr`, un log ni una traza.
    siesa_token: SecretStr = SecretStr("")

    #: Compañías a consultar, una petición por cada una. **Es obligatorio**:
    #: `id_cia` no es opcional en `/ventas/costos-razon-social` y omitirlo no
    #: devuelve «todas» —eso lo hacía el endpoint anterior—. Las de carnes son
    #: la 4, la 6 y la 7; nunca la 3 ni la 8, cuya venta agropecuaria se reporta
    #: en otra instancia. Dejar la lista vacía es un error de configuración y la
    #: fuente se niega a arrancar diciéndolo.
    siesa_companias: list[int] = Field(default_factory=lambda: [4, 6, 7])
    #: Compañía exclusiva de Carnes Frías. Nunca comparte el grupo 4, 6 y 7 de
    #: Carnes Santacruz: esa separación empieza desde la consulta al origen.
    siesa_carnes_frias_companias: list[int] = Field(default_factory=lambda: [8])

    def companias_siesa_de(self, unidad: str) -> tuple[int, ...]:
        """Las compañías SIESA que pertenecen a la unidad indicada."""
        if unidad == "carnes-frias":
            return tuple(self.siesa_carnes_frias_companias)
        return tuple(self.siesa_companias)

    siesa_timeout_conexion_seg: float = Field(default=15.0, gt=0, le=120)
    #: Un mes son cientos de miles de filas en streaming. Diez minutos no es
    #: generosidad: es lo que cuesta la descarga real.
    siesa_timeout_lectura_seg: float = Field(default=600.0, gt=0, le=3600)
    siesa_reintentos: int = Field(default=3, ge=1, le=10)
    siesa_espera_reintento_seg: float = Field(default=2.0, ge=0, le=60)

    # ── Unidad Agropecuaria (compañía 3) ──────────────────────────────────────
    #
    # Lo consume `FuenteVentaAgropecuaria` contra `/ventas/agropecuaria`. La
    # **autenticación y la dirección son las mismas que las de carnes**: es la
    # misma API de consulta, así que se reutilizan `SIGREP_SIESA_TOKEN` y
    # `SIGREP_SIESA_URL_BASE` en lugar de duplicar el secreto en dos variables
    # que un día divergirían. Lo que cambia es la compañía y el endpoint.

    #: Compañía de la unidad agropecuaria. **Es la 3**, y es configurable para
    #: poder probar el recorrido, no para mezclar unidades: poner aquí una
    #: compañía de carnes (4, 6 o 7) cargaría en esta instancia venta que se
    #: reporta en la otra, y las dos cifras dejarían de significar nada.
    agro_compania: int = Field(default=3, ge=1, le=99)

    #: Filas por página de `/ventas/agropecuaria`. **`0` = no paginar**, que es
    #: el comportamiento medido de `format=csv` en esta familia de endpoints: la
    #: descarga llega completa en streaming. Se sube de cero solo si algún día
    #: esa respuesta empieza a venir truncada; una paginación mal cerrada
    #: duplica venta, y duplicada es peor que ausente porque el total sube y
    #: todo el mundo se lo cree.
    agro_limite_pagina: int = Field(default=0, ge=0, le=5000)

    #: Tope de filas que devuelve un reporte agropecuario sin paginar. Los
    #: cruces por cliente (626) y por producto (252) pueden dar tablas largas y
    #: la pantalla no las pinta enteras.
    max_filas_reporte_agro: int = Field(default=500, ge=10, le=5000)

    #: Bodega preferida por centro de operación para pedir el costo promedio de
    #: inventario a `/carnes-frias/detalle-item`, como `CO:bodega,CO:bodega`.
    #: El costo cambia de bodega a bodega —LOMO FINO: $35 000 en canales,
    #: $51 258 en proceso, $70 517 en planta TAT— y la venta no dice de cuál
    #: salió, así que la regla es del negocio y vive aquí. Si la preferida no
    #: tiene costo para el producto, se toma la primera del centro que sí lo
    #: tenga. Medido en nov-2026: 30103 cubre el 95 % de la venta de Planta.
    agro_costos_bodegas: str = Field(default="301:30103,302:30202")
    #: Lista de precios con la que se pide `precio_venta`.
    agro_costos_lista: str = Field(default="001", min_length=1, max_length=10)
    #: Llamadas simultáneas a la API al capturar la foto (una por producto y
    #: bodega). Ocho resuelven ~340 productos en menos de un minuto.
    agro_costos_hilos: int = Field(default=8, ge=1, le=32)
    #: Diferencia relativa entre el costo de facturación y el de inventario a
    #: partir de la cual la fila se marca para revisión.
    agro_costos_umbral_alerta: float = Field(default=0.15, ge=0, le=5)

    # ── Agropecuaria · cumplimiento por línea de negocio ─────────────────────
    #
    # La tabla ejecutiva del negocio reparte la venta de Planta en líneas por
    # **vendedor** y **tipo de ítem**, y deja Montería aparte por centro. Los
    # nombres se comparan por palabras, sin tildes ni mayúsculas: `JUAN SIERRA`
    # casa con `SIERRA GONZALEZ JUAN FERNANDO`. Varios patrones van separados
    # por `;`. Comprobado contra diciembre de 2026: Oficina = bienes de estos
    # tres vendedores ($161 M), Servicios = todo servicio de Planta ($1 189 M).

    #: Vendedores cuya venta de bienes es la línea «Oficina».
    agro_lineas_vendedores_oficina: str = Field(
        default="AGROPECUARIA SANTACRUZ;BELKYS;BELKIS;INVERSIONES SERRANO"
    )
    #: Vendedores cuya venta de bienes es la línea «Negocios especiales».
    agro_lineas_vendedores_especiales: str = Field(default="JUAN SIERRA")
    #: Centro de operación de la línea «Montería».
    agro_lineas_centro_monteria: str = Field(default="302", min_length=1, max_length=10)
    #: Umbrales del semáforo sobre la proyección al cierre / presupuesto:
    #: en meta desde `agro_lineas_umbral_meta`, en riesgo desde
    #: `agro_lineas_umbral_riesgo`, atrasado por debajo.
    agro_lineas_umbral_meta: float = Field(default=0.95, ge=0, le=2)
    agro_lineas_umbral_riesgo: float = Field(default=0.65, ge=0, le=2)

    @property
    def agro_bodegas_por_centro(self) -> dict[str, str]:
        """`{'301': '30103', '302': '30202'}` a partir de `agro_costos_bodegas`."""
        pares: dict[str, str] = {}
        for trozo in self.agro_costos_bodegas.split(","):
            if ":" in trozo:
                co, bodega = trozo.split(":", 1)
                if co.strip() and bodega.strip():
                    pares[co.strip()] = bodega.strip()
        return pares

    # ── Agroporcícola: Agriness S4 Farm ───────────────────────────────────────
    #
    # Las consume `infrastructure/fuentes/agriness`. Dos capas de credencial,
    # las dos obligatorias para leer datos: el gateway WSO2 (OAuth2 con
    # consumer key/secret + usuario, o API key según el producto) y la
    # aplicación S4 Farm (usuario de correo). Los nombres aceptan el prefijo
    # `SIGREP_` o el `AGRINESS_` a secas del conector original, para que el
    # mismo `.env` sirva en los dos.

    agriness_am_url: str = Field(
        default="https://am.agriness.com:9443",
        validation_alias=AliasChoices("AGRINESS_AM_URL", "SIGREP_AGRINESS_AM_URL"),
    )
    agriness_gateway_url: str = Field(
        default="https://am.agriness.com:8243",
        validation_alias=AliasChoices("AGRINESS_GATEWAY_URL", "SIGREP_AGRINESS_GATEWAY_URL"),
    )
    agriness_consumer_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("AGRINESS_CONSUMER_KEY", "SIGREP_AGRINESS_CONSUMER_KEY"),
    )
    agriness_consumer_secret: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices(
            "AGRINESS_CONSUMER_SECRET", "SIGREP_AGRINESS_CONSUMER_SECRET"
        ),
    )
    agriness_wso2_user: str = Field(
        default="", validation_alias=AliasChoices("AGRINESS_WSO2_USER", "SIGREP_AGRINESS_WSO2_USER")
    )
    agriness_wso2_password: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("AGRINESS_WSO2_PASSWORD", "SIGREP_AGRINESS_WSO2_PASSWORD"),
    )
    agriness_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("AGRINESS_API_KEY", "SIGREP_AGRINESS_API_KEY"),
    )
    agriness_s4_user: str = Field(
        default="", validation_alias=AliasChoices("AGRINESS_S4_USER", "SIGREP_AGRINESS_S4_USER")
    )
    agriness_s4_password: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("AGRINESS_S4_PASSWORD", "SIGREP_AGRINESS_S4_PASSWORD"),
    )
    #: Granjas (UUID separados por coma). Vacío = todas las de `/api/v1/farms`.
    agriness_farms: str = Field(
        default="", validation_alias=AliasChoices("AGRINESS_FARMS", "SIGREP_AGRINESS_FARMS")
    )
    agriness_holding_uuid: str = Field(
        default="",
        validation_alias=AliasChoices("AGRINESS_HOLDING_UUID", "SIGREP_AGRINESS_HOLDING_UUID"),
    )
    agriness_page_size: int = Field(default=1000, ge=50, le=5000)
    agriness_timeout_s: int = Field(default=60, ge=5, le=600)
    agriness_max_retries: int = Field(default=5, ge=1, le=10)
    agriness_verify_ssl: bool = True
    #: Días de solape de la carga incremental diaria (`last_modified`).
    agriness_overlap_days: int = Field(default=3, ge=0, le=30)
    #: Hora local de Colombia a la que corre el ETL diario. Agriness consolida
    #: entre 23:00 y 05:00; a las 06:00 ya está lo de ayer.
    porcicola_etl_hora: str = Field(default="06:00", pattern=r"^\d{2}:\d{2}$")

    @property
    def agriness_configurado(self) -> bool:
        """¿Hay credenciales de las dos capas? Sin ellas el ETL ni se programa."""
        return bool(
            self.agriness_consumer_key.get_secret_value()
            and self.agriness_consumer_secret.get_secret_value()
            and self.agriness_wso2_user
            and self.agriness_wso2_password.get_secret_value()
            and self.agriness_api_key.get_secret_value()
            and self.agriness_s4_user
            and self.agriness_s4_password.get_secret_value()
        )

    @field_validator("secret_key")
    @classmethod
    def _validar_secret_key(cls, valor: SecretStr) -> SecretStr:
        if len(valor.get_secret_value()) < 32:
            raise ValueError("SIGREP_SECRET_KEY debe tener al menos 32 caracteres.")
        return valor

    @computed_field  # type: ignore[prop-decorator]
    @property
    def hosts_efectivos(self) -> list[str]:
        """Hosts que acepta `TrustedHostMiddleware`.

        Orden de resolución: lo declarado explícitamente, luego lo derivado de
        los orígenes CORS, y como último recurso `*`. Nunca se queda con una
        lista vacía, que dejaría la API rechazando todo el tráfico.

        **Siempre se añade el bucle local**, y no es un descuido de seguridad
        sino el arreglo de un fallo que tumbó el primer despliegue en
        producción. El contenedor se vigila a sí mismo con

            HEALTHCHECK CMD curl -fsS http://127.0.0.1:8000/api/v1/salud

        cuya cabecera `Host` es `127.0.0.1:8000`. Con la lista restringida al
        dominio público, ese middleware respondía **400** a la propia sonda,
        Docker marcaba el contenedor como no sano, Swarm lo reiniciaba sin
        descanso y nginx devolvía 502 al mundo. El diagnóstico engaña porque
        todo lo demás funciona: la base migra, Uvicorn arranca y el log solo
        muestra `127.0.0.1 - "GET /api/v1/salud" 400 Bad Request`.

        Admitir el bucle local no debilita la protección: `TrustedHostMiddleware`
        defiende de un `Host` falsificado que llegue **desde fuera**, y SIGREP no
        construye enlaces ni enruta a partir de esa cabecera, así que un
        `Host: localhost` no habilita nada. Lo que sí produce quitarlo es un
        contenedor que jamás llega a estar sano.
        """
        declarados = self.hosts_permitidos or [
            origen.replace("https://", "").replace("http://", "").rstrip("/")
            for origen in self.cors_origenes
        ]
        if not declarados:
            return ["*"]

        # `dict.fromkeys` en lugar de `set` para no barajar el orden: la lista se
        # imprime en el log de arranque y se lee mejor con el dominio primero.
        return list(dict.fromkeys([*declarados, *HOSTS_SONDA]))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Cadena de conexión SQLAlchemy según el motor configurado.

        `db_url_override` tiene prioridad y admite la URL tal cual la entregan
        los proveedores gestionados, que usan el esquema `postgres://`
        heredado; SQLAlchemy 2 no lo reconoce y se normaliza aquí.
        """
        if self.db_url_override:
            return _normalizar_url(self.db_url_override)

        if self.db_motor == "postgresql":
            return self._url_postgresql()
        return self._url_sqlserver()

    def _url_postgresql(self) -> str:
        from urllib.parse import quote_plus

        usuario = quote_plus(self.db_usuario)
        password = quote_plus(self.db_password.get_secret_value())
        # `prefer` usa TLS si el servidor lo ofrece y no falla si no. Es lo
        # correcto dentro de una red Docker privada, donde exigir `require`
        # rompería la conexión sin ganar nada: el tráfico no sale del host.
        sslmode = "require" if self.db_encrypt else "prefer"
        return (
            f"postgresql+psycopg://{usuario}:{password}"
            f"@{self.db_servidor}:{self.db_puerto}/{self.db_nombre}?sslmode={sslmode}"
        )

    def _url_sqlserver(self) -> str:
        from urllib.parse import quote_plus

        parametros = quote_plus(
            ";".join(
                [
                    f"DRIVER={{{self.db_driver}}}",
                    f"SERVER={self.db_servidor},{self.db_puerto}",
                    f"DATABASE={self.db_nombre}",
                    f"UID={self.db_usuario}",
                    f"PWD={self.db_password.get_secret_value()}",
                    f"Encrypt={'yes' if self.db_encrypt else 'no'}",
                    f"TrustServerCertificate={'yes' if self.db_trust_cert else 'no'}",
                ]
            )
        )
        return f"mssql+pyodbc:///?odbc_connect={parametros}"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def es_produccion(self) -> bool:
        return self.entorno == "produccion"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def docs_habilitados(self) -> bool:
        """La documentación interactiva se apaga en producción."""
        return not self.es_produccion


@lru_cache(maxsize=1)
def obtener_settings() -> Settings:
    """Instancia única de configuración (cacheada para no releer el entorno)."""
    return Settings()
