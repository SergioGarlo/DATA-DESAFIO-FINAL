"""Token de servicio, cabeceras de seguridad y limite de peticiones (guia de desarrollo seguro de Ciber, apartados 5 y 7)."""
import hmac
import time
from collections import deque
from typing import Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

CABECERAS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}

_esquema = HTTPBearer(auto_error=False)


def exigir_token(request: Request, cred: Optional[HTTPAuthorizationCredentials] = Depends(_esquema)):
    """Authorization: Bearer <DATA_API_TOKEN>. Comparacion en tiempo constante (compare_digest)."""
    esperado = request.app.state.config.token.encode()
    if cred is None or not hmac.compare_digest(cred.credentials.encode(), esperado):
        raise HTTPException(status_code=401)


class LimitePeticiones:
    """Contador por IP en ventanas deslizantes de 60 s. Limitador propio: slowapi no limita las rutas de un APIRouter incluido."""

    def __init__(self, por_minuto: int, ventana: float = 60.0, max_ips: int = 10000):
        self.por_minuto = por_minuto
        self.ventana = ventana
        self.max_ips = max_ips
        self.visitas = {}

    def _limpiar(self, ahora: float):
        caducadas = [ip for ip, cola in self.visitas.items() if not cola or ahora - cola[-1] > self.ventana]
        for ip in caducadas:
            del self.visitas[ip]

    def permitir(self, ip: str) -> bool:
        ahora = time.monotonic()
        if len(self.visitas) > self.max_ips:  # evita que el diccionario crezca sin limite
            self._limpiar(ahora)
        cola = self.visitas.setdefault(ip, deque())
        while cola and ahora - cola[0] > self.ventana:
            cola.popleft()
        if len(cola) >= self.por_minuto:
            return False
        cola.append(ahora)
        return True
