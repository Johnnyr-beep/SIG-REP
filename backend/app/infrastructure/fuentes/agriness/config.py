"""Configuración del cliente Agriness, leída de `Settings`.

Valores por defecto **verificados contra el gateway real el 30/11/2026**.
Seguridad por producto (Dev Portal → API → securityScheme):

- `/sitio1-swine-default`         → OAuth2: `Authorization: Bearer <token WSO2>`
- `/events-farm-sitio2-3-default` → API key: `apikey: <API Key de la aplicación>`
- `/swinekpisdefault`             → API key: ídem

En los tres, el token de S4 Farm viaja aparte: en `HTTP-AUTHORIZATION` para
los endpoints de datos y en `token` para `/api/v1/farms` (valor crudo, sin
`Bearer`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pydantic import SecretStr

from app.core.errors import ErrorValidacion

if TYPE_CHECKING:  # pragma: no cover - solo para el tipado
    from app.core.config import Settings

MENSAJE_SIN_CREDENCIALES = (
    "Agroporcícola necesita las credenciales de Agriness: AGRINESS_CONSUMER_KEY, "
    "AGRINESS_CONSUMER_SECRET, AGRINESS_WSO2_USER, AGRINESS_WSO2_PASSWORD, "
    "AGRINESS_API_KEY, AGRINESS_S4_USER y AGRINESS_S4_PASSWORD."
)


@dataclass(frozen=True)
class ConfiguracionAgriness:
    am_url: str = "https://am.agriness.com:9443"
    gateway_url: str = "https://am.agriness.com:8243"
    consumer_key: SecretStr = field(default=SecretStr(""), repr=False)
    consumer_secret: SecretStr = field(default=SecretStr(""), repr=False)
    wso2_user: str = ""
    wso2_password: SecretStr = field(default=SecretStr(""), repr=False)
    api_key: SecretStr = field(default=SecretStr(""), repr=False)
    #: Productos protegidos con OAuth2; el resto usa API key.
    oauth_products: tuple[str, ...] = ("/sitio1-swine-default",)
    s4_login_path: str = "/sitio1-swine-default/api/v1/login"
    farms_path: str = "/sitio1-swine-default/api/v1/farms"
    s4_user: str = ""
    s4_password: SecretStr = field(default=SecretStr(""), repr=False)
    #: Verificado: el login acepta el correo en `username`.
    s4_user_field: str = "username"
    s4_token_header: str = "HTTP-AUTHORIZATION"  # noqa: S105 - nombre de cabecera
    farms_token_header: str = "token"  # noqa: S105 - nombre de cabecera
    ctx_sitio1: str = "/sitio1-swine-default/v1/swine/reproductive"
    ctx_lotes: str = "/events-farm-sitio2-3-default"
    ctx_kpi_s1: str = "/swinekpisdefault/v1/swine/reproductive/kpis"
    ctx_kpi_s2: str = "/swinekpisdefault/v1/swine/nursery/kpis"
    ctx_kpi_s3: str = "/swinekpisdefault/v1/swine/finishing/kpis"
    page_size: int = 1000
    timeout_s: int = 60
    max_retries: int = 5
    verify_ssl: bool = True
    holding_uuid: str = ""
    #: Vacío = todas las granjas de `/api/v1/farms`.
    farms: tuple[str, ...] = ()
    overlap_days: int = 3

    @classmethod
    def desde_settings(cls, settings: Settings) -> ConfiguracionAgriness:
        if not settings.agriness_configurado:
            raise ErrorValidacion(MENSAJE_SIN_CREDENCIALES)
        farms = tuple(f.strip() for f in settings.agriness_farms.split(",") if f.strip())
        return cls(
            am_url=settings.agriness_am_url.rstrip("/"),
            gateway_url=settings.agriness_gateway_url.rstrip("/"),
            consumer_key=settings.agriness_consumer_key,
            consumer_secret=settings.agriness_consumer_secret,
            wso2_user=settings.agriness_wso2_user,
            wso2_password=settings.agriness_wso2_password,
            api_key=settings.agriness_api_key,
            s4_user=settings.agriness_s4_user,
            s4_password=settings.agriness_s4_password,
            page_size=settings.agriness_page_size,
            timeout_s=settings.agriness_timeout_s,
            max_retries=settings.agriness_max_retries,
            verify_ssl=settings.agriness_verify_ssl,
            holding_uuid=settings.agriness_holding_uuid,
            farms=farms,
            overlap_days=settings.agriness_overlap_days,
        )

    def usa_oauth(self, path: str) -> bool:
        return any(path.startswith(p) for p in self.oauth_products)
