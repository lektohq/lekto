"""Mailbox repository on SQL tables."""

from datetime import timedelta
from typing import Any

from sqlalchemy import Row, select

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.repositories import (
    SqlRepository,
    Values,
    reason_column,
    stored_reason,
)
from lekto.core.domain.ids import DocumentTypeId, MailboxId, UserId
from lekto.core.domain.intake import Fallback
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.mail import FetchStart, Mailbox, MailboxStatus, MailSecurity
from lekto.core.domain.mail_oauth import MailOAuth, OAuthClient, OAuthGrant, OAuthProvider
from lekto.core.domain.validation import name_key
from lekto.core.ports.repository import MailboxRepository


class SqlMailboxRepository(SqlRepository[MailboxId, Mailbox], MailboxRepository):
    kind = "mailbox"
    table = t.mailboxes

    async def list_all(self) -> list[Mailbox]:
        rows = await self._tx.read(select(self.table))
        return [self._entity(row) for row in rows]

    def _entity(self, row: Row[Any]) -> Mailbox:
        return Mailbox(
            id=MailboxId(row.id),
            name=row.name,
            host=row.host,
            port=row.port,
            security=MailSecurity(row.security),
            username=row.username,
            encrypted_password=bytes(row.password),
            oauth=_oauth(row),
            folders=tuple(row.folders),
            interval=timedelta(seconds=row.interval_seconds),
            start=FetchStart(row.start),
            since=row.since,
            fallback=Fallback(row.fallback),
            fallback_user_id=None if row.fallback_user_id is None else UserId(row.fallback_user_id),
            fallback_reason=stored_reason(row.fallback_reason),
            body_type_id=None if row.body_type_id is None else DocumentTypeId(row.body_type_id),
            enabled=row.enabled,
            status=MailboxStatus(
                last_attempt_at=row.last_attempt_at,
                last_success_at=row.last_success_at,
                error=stored_reason(row.error),
                mails=row.mails,
                documents=row.documents,
                skipped_at=row.skipped_at,
                skipped=stored_reason(row.skipped),
                step_failed_at=row.step_failed_at,
                step_failed=stored_reason(row.step_failed),
                keywords=tuple(row.keywords),
                own_keywords=row.own_keywords,
                held=row.held,
            ),
            created_at=row.created_at,
            updated_at=row.updated_at,
            version=row.version,
        )

    def _values(self, entity: Mailbox) -> Values:
        status = entity.status
        oauth = entity.oauth
        grant = None if oauth is None else oauth.grant
        return {
            "id": entity.id,
            "name": entity.name,
            "name_key": name_key(entity.name),
            "host": entity.host,
            "port": entity.port,
            "security": entity.security.value,
            "username": entity.username,
            "password": entity.encrypted_password,
            "folders": list(entity.folders),
            "interval_seconds": int(entity.interval.total_seconds()),
            "start": entity.start.value,
            "since": entity.since,
            "fallback": entity.fallback.value,
            "fallback_user_id": entity.fallback_user_id,
            "fallback_reason": reason_column(entity.fallback_reason),
            "body_type_id": entity.body_type_id,
            "enabled": entity.enabled,
            "last_attempt_at": status.last_attempt_at,
            "last_success_at": status.last_success_at,
            "error": reason_column(status.error),
            "mails": status.mails,
            "documents": status.documents,
            "skipped_at": status.skipped_at,
            "skipped": reason_column(status.skipped),
            "step_failed_at": status.step_failed_at,
            "step_failed": reason_column(status.step_failed),
            "keywords": list(status.keywords),
            "own_keywords": status.own_keywords,
            "held": status.held,
            "oauth_client": None if oauth is None else _client_json(oauth.client),
            "oauth_secret": None if oauth is None else oauth.encrypted_secret,
            "oauth_refresh_token": None if grant is None else grant.encrypted_refresh_token,
            "oauth_access_token": None if grant is None else grant.encrypted_access_token,
            "oauth_expires_at": None if grant is None else grant.expires_at,
            "oauth_granted_at": None if grant is None else grant.granted_at,
            "created_at": entity.created_at,
            "updated_at": entity.updated_at,
            "version": entity.version,
        }


def _client_json(client: OAuthClient) -> JsonObject:
    """The client with what its provider needs; the secret stands beside it."""
    data: JsonObject = {"provider": client.provider.value, "client_id": client.client_id}
    if client.tenant is not None:
        data["tenant"] = client.tenant
    if client.provider is OAuthProvider.CUSTOM:
        data["authorize_url"] = client.authorize_url
        data["token_url"] = client.token_url
        data["scopes"] = list(client.scopes)
    return data


def _oauth(row: Row[Any]) -> MailOAuth | None:
    if row.oauth_client is None:
        return None
    data = row.oauth_client
    return MailOAuth(
        client=OAuthClient(
            provider=OAuthProvider(data["provider"]),
            client_id=data["client_id"],
            tenant=data.get("tenant"),
            authorize_url=data.get("authorize_url"),
            token_url=data.get("token_url"),
            scopes=tuple(data.get("scopes", ())),
        ),
        encrypted_secret=bytes(row.oauth_secret),
        grant=(
            None
            if row.oauth_granted_at is None
            else OAuthGrant(
                encrypted_refresh_token=bytes(row.oauth_refresh_token),
                encrypted_access_token=bytes(row.oauth_access_token),
                expires_at=row.oauth_expires_at,
                granted_at=row.oauth_granted_at,
            )
        ),
    )
