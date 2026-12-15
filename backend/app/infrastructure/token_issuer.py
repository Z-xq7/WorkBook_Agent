from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta
from uuid import UUID, uuid4

import jwt
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from app.application.auth_ports import (
    AccessCredential,
    AccessIdentity,
    Clock,
    ExpiredAccessToken,
    InvalidAccessToken,
    RefreshCredential,
)
from app.core.config import Settings
from app.domain.accounts import User


class JwtAccessTokens:
    ISSUER = "workbook-agent"
    AUDIENCE = "workbook-agent-api"
    ALGORITHM = "HS256"

    def __init__(self, settings: Settings, clock: Clock) -> None:
        self._settings = settings
        self._clock = clock

    def issue(self, user: User, family_id: UUID) -> AccessCredential:
        now = self._clock.now()
        expires_at = now + timedelta(minutes=self._settings.access_token_ttl_minutes)
        token = jwt.encode(
            {
                "iss": self.ISSUER,
                "aud": self.AUDIENCE,
                "token_type": "access",
                "sub": str(user.id),
                "iat": int(now.timestamp()),
                "exp": int(expires_at.timestamp()),
                "jti": str(uuid4()),
                "fam": str(family_id),
            },
            self._settings.jwt_secret,
            algorithm=self.ALGORITHM,
        )
        return AccessCredential(
            token=token,
            expires_in=self._settings.access_token_ttl_minutes * 60,
        )

    def subject(self, token: str) -> AccessIdentity:
        try:
            claims = jwt.decode(
                token,
                self._settings.jwt_secret,
                algorithms=[self.ALGORITHM],
                audience=self.AUDIENCE,
                issuer=self.ISSUER,
                options={
                    "verify_exp": False,
                    "verify_iat": False,
                    "verify_nbf": False,
                    "require": [
                        "iss",
                        "aud",
                        "token_type",
                        "sub",
                        "iat",
                        "exp",
                        "jti",
                        "fam",
                    ],
                },
            )
        except ExpiredSignatureError as error:
            raise ExpiredAccessToken from error
        except InvalidTokenError as error:
            raise InvalidAccessToken from error

        now = self._clock.now().timestamp()
        try:
            expires_at = float(claims["exp"])
            issued_at = float(claims["iat"])
            not_before = float(claims.get("nbf", 0))
        except (TypeError, ValueError, KeyError) as error:
            raise InvalidAccessToken from error
        if expires_at <= now:
            raise ExpiredAccessToken
        if issued_at > now or not_before > now:
            raise InvalidAccessToken
        if claims.get("token_type") != "access":
            raise InvalidAccessToken
        try:
            return AccessIdentity(
                user_id=UUID(str(claims["sub"])),
                family_id=UUID(str(claims["fam"])),
            )
        except (TypeError, ValueError, KeyError) as error:
            raise InvalidAccessToken from error

    def new_refresh(self) -> RefreshCredential:
        raw_token = secrets.token_urlsafe(32)
        token_hash = self.refresh_hash(raw_token)
        return RefreshCredential(
            raw_token=raw_token,
            token_hash=token_hash,
            expires_at=self._clock.now() + timedelta(days=self._settings.refresh_token_ttl_days),
        )

    def refresh_hash(self, raw_token: str) -> str:
        return hmac.new(
            self._settings.refresh_hmac_secret.encode("utf-8"),
            raw_token.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
