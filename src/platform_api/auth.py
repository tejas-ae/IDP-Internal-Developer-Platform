"""Verify access tokens against a configured issuer, never a token-supplied URL."""

from dataclasses import dataclass

import jwt
from fastapi import HTTPException
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError

from platform_core.config import Settings


@dataclass(frozen=True)
class Principal:
    issuer: str
    subject: str
    scopes: frozenset[str]
    # The program that this person has signed in with.
    client: str = ""
    expires_at: int = 0


class TokenVerifier:
    """Accept the tokens that one program got for one purpose. A token for the agents opens nothing else."""

    def __init__(self, settings: Settings, *, audience: str | None = None, client_id: str | None = None):
        self.settings = settings
        self.audience = audience or settings.audience
        self.client_id = client_id or settings.client_id
        self.keys = PyJWKClient(f"{settings.issuer}/protocol/openid-connect/certs", timeout=3, lifespan=30)

    def verify(self, token: str) -> Principal:
        try:
            key = self.keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.settings.issuer,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            )
            if claims.get("typ") != "Bearer" or claims.get("azp") != self.client_id:
                raise jwt.InvalidTokenError()
            if not isinstance(claims.get("scope"), str) or not claims["sub"]:
                raise jwt.InvalidTokenError()
        except PyJWKClientConnectionError as error:
            raise HTTPException(503, "Identity provider keys are temporarily unavailable") from error
        except (jwt.PyJWTError, ValueError, TypeError) as error:
            raise HTTPException(
                401, "Invalid or expired access token", headers={"WWW-Authenticate": "Bearer"}
            ) from error
        scopes = frozenset(claims["scope"].split())
        return Principal(claims["iss"], claims["sub"], scopes, claims["azp"], claims["exp"])
