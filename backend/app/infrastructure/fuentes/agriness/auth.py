"""Autenticación en dos capas contra Agriness.

Capa 1, WSO2 API Gateway: OAuth2 *password grant* (o API key según el
producto). Capa 2, aplicación S4 Farm: `POST /api/v1/login` con el correo
vinculado a S4. Los dos tokens se guardan en memoria y se renuevan solos antes
de expirar (WSO2: 3600 s con `refresh_token`; S4: verificado 518 400 s).
"""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.logging import obtener_logger
from app.infrastructure.fuentes.agriness.config import ConfiguracionAgriness

logger = obtener_logger(__name__)


class ErrorAutenticacionAgriness(RuntimeError):
    pass


@dataclass
class _Token:
    valor: str
    expira_en: float
    refresco: str | None = None

    def vigente(self, margen_s: int = 60) -> bool:
        return bool(self.valor) and time.time() < self.expira_en - margen_s


class AutenticadorAgriness:
    def __init__(self, configuracion: ConfiguracionAgriness, http: httpx.Client) -> None:
        self.c = configuracion
        self.http = http
        self._gw: _Token | None = None
        self._s4: _Token | None = None

    # ── Capa 1: WSO2 ─────────────────────────────────────────────────────────

    def token_gateway(self) -> str:
        if self._gw and self._gw.vigente():
            return self._gw.valor
        if self._gw and self._gw.refresco:
            try:
                self._gw = self._oauth(
                    {"grant_type": "refresh_token", "refresh_token": self._gw.refresco}
                )
                return self._gw.valor
            except ErrorAutenticacionAgriness as exc:
                logger.warning("agriness_refresh_fallo", error=str(exc)[:200])
        self._gw = self._oauth(
            {
                "grant_type": "password",
                "username": self.c.wso2_user,
                "password": self.c.wso2_password.get_secret_value(),
            }
        )
        return self._gw.valor

    def _oauth(self, datos: dict[str, str]) -> _Token:
        credencial = (
            f"{self.c.consumer_key.get_secret_value()}:{self.c.consumer_secret.get_secret_value()}"
        )
        basico = base64.b64encode(credencial.encode()).decode()
        r = self.http.post(
            f"{self.c.am_url}/oauth2/token",
            data=datos,
            headers={"Authorization": f"Basic {basico}"},
            timeout=self.c.timeout_s,
        )
        if r.status_code != 200:
            raise ErrorAutenticacionAgriness(
                f"WSO2 /oauth2/token respondió {r.status_code}: {r.text[:300]}"
            )
        cuerpo = r.json()
        logger.info("agriness_token_wso2", expira_en=cuerpo.get("expires_in"))
        return _Token(
            valor=cuerpo["access_token"],
            expira_en=time.time() + int(cuerpo.get("expires_in", 3600)),
            refresco=cuerpo.get("refresh_token"),
        )

    # ── Capa 2: S4 Farm ──────────────────────────────────────────────────────

    def token_s4(self) -> str:
        if self._s4 and self._s4.vigente():
            return self._s4.valor
        cuerpo_peticion = {
            self.c.s4_user_field: self.c.s4_user,
            "password": self.c.s4_password.get_secret_value(),
        }
        r = self.http.post(
            f"{self.c.gateway_url}{self.c.s4_login_path}",
            json=cuerpo_peticion,
            headers=self._cabeceras_gateway(self.c.s4_login_path),
            timeout=self.c.timeout_s,
        )
        if r.status_code != 200:
            raise ErrorAutenticacionAgriness(
                f"S4 {self.c.s4_login_path} respondió {r.status_code}: {r.text[:300]}"
            )
        cuerpo: dict[str, Any] = r.json()
        token = cuerpo.get("access_token") or cuerpo.get("token") or cuerpo.get("accessToken")
        if not token:
            raise ErrorAutenticacionAgriness(
                f"El login de S4 no devolvió un token reconocible: {list(cuerpo)[:10]}"
            )
        ttl = int(cuerpo.get("expires_in", 3600))
        self._s4 = _Token(valor=str(token), expira_en=time.time() + ttl)
        logger.info("agriness_token_s4", ttl=ttl)
        return str(token)

    # ── Cabeceras ────────────────────────────────────────────────────────────

    def _cabeceras_gateway(self, path: str) -> dict[str, str]:
        if self.c.usa_oauth(path):
            return {"Authorization": f"Bearer {self.token_gateway()}"}
        return {"apikey": self.c.api_key.get_secret_value()}

    def cabeceras(self, path: str) -> dict[str, str]:
        """Token del gateway según producto + token S4 en la cabecera que toca."""
        h = self._cabeceras_gateway(path)
        s4 = self.token_s4()
        es_farms = path.endswith("/api/v1/farms")
        h[self.c.farms_token_header if es_farms else self.c.s4_token_header] = s4
        h["Content-Type"] = "application/json"
        h["Accept"] = "application/json"
        return h

    def invalidar(self) -> None:
        self._gw = None
        self._s4 = None
