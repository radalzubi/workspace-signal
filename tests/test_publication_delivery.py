from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, Mock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.config import Settings, get_settings
from apps.api.db.models import Publication
from apps.api.db.session import get_db
from apps.api.routes.api import router
from apps.api.services import publishing
from apps.api.services.content import generate_idea_and_variant
from apps.api.services.deals import detect_deals
from apps.api.services.ingestion import MockProductProvider, persist_observations
from workers import tasks


@pytest.fixture
def transport(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(httpx, "Client", client)
    return client.return_value.__enter__.return_value.request


@pytest.fixture
def publisher(tmp_path: Path) -> publishing.PinterestPublisher:
    settings = Settings(
        _env_file=None,
        media_root=tmp_path,
        demo_mode=True,
        admin_api_key="test-admin-token",
        dry_run=True,
        auto_publish=False,
        ai_provider="mock",
        pinterest_api_base="https://provider.invalid/v5",
        pinterest_board_id="test-board",
    )
    return publishing.PinterestPublisher(settings, access_token="test-only")


def test_lost_pin_response_blocks_queue_actions_and_worker_replay(db, publisher, transport, monkeypatch) -> None:
    settings = publisher.settings
    persist_observations(db, MockProductProvider(settings.niche).fetch())
    variant = generate_idea_and_variant(db, detect_deals(db, settings)[0], settings)
    original = variant.caption
    variant.status = "approved"
    variant.scheduled_for = datetime.now(UTC) - timedelta(minutes=1)
    variant.media_uri = "pin.png"
    (settings.media_root / variant.media_uri).write_bytes(b"x" * 1024)
    db.commit()

    transport.side_effect = httpx.ReadTimeout("private upstream details")
    monkeypatch.setattr(publishing, "publisher_for", Mock(return_value=publisher))
    api = FastAPI()
    api.include_router(router)
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_settings] = lambda: settings
    with TestClient(api, headers={"Authorization": "Bearer test-admin-token"}) as client:
        for action in ("publish", "approve", "schedule", "reject", "regenerate", "publish"):
            payload = {"action": action, "caption": None if not transport.called else "changed"}
            response = client.patch(f"/content/{variant.id}", json=payload)
            assert response.status_code == 409
            assert response.json() == {
                "status": "delivery_unknown",
                "content_id": variant.id,
                "detail": publishing.DELIVERY_NOTICE,
            }
        db.expire_all()
        item = client.get("/content").json()[0]
        assert item["status"] == "delivery_unknown"
        assert item["caption"] == original

    publication = db.scalars(select(Publication)).one()
    assert publication.status == "delivery_unknown"
    assert publication.error == publishing.DELIVERY_NOTICE
    # Run the worker synchronously against the same isolated SQLite database.
    monkeypatch.setattr(tasks, "SessionLocal", lambda: Session(db.get_bind()))
    monkeypatch.setattr(tasks, "settings", settings)
    assert tasks.publish_due.run() == {"published": 0}

    # Even a stale client resetting the queue must not bypass the publication hold.
    variant.status = "scheduled"
    db.commit()
    with pytest.raises(publishing.DeliveryUnknown):
        tasks.publish_due.run()
    assert tasks.publish_due.run() == {"published": 0}
    transport.assert_called_once()
    assert transport.call_args.args == ("POST", "https://provider.invalid/v5/pins")


@pytest.mark.parametrize(
    "status, body", [(408, b""), (429, b""), (503, b""), (201, b"bad"), (201, b'{"id":" "}'), (201, b"{}")]
)
def test_ambiguous_board_writes_are_never_retried(publisher, transport, status, body) -> None:
    req = httpx.Request("POST", "https://provider.invalid/v5/boards")
    transport.return_value = httpx.Response(status, content=body, request=req)
    with pytest.raises(publishing.DeliveryUnknown):
        publisher.create_board("name", "description")
    transport.assert_called_once()


def test_auth_rejection_is_distinct_from_unknown_delivery(publisher, transport) -> None:
    transport.return_value = httpx.Response(401)
    with pytest.raises(PermissionError):
        publisher.create_board("name", "description")
    transport.assert_called_once()


def test_board_discovery_still_retries_reads(publisher, transport, monkeypatch) -> None:
    req = httpx.Request("GET", "https://provider.invalid/v5/boards")
    result = httpx.Response(200, json={"items": [{"id": "demo"}]}, request=req)
    transport.side_effect = [httpx.ReadTimeout("slow read"), result]
    monkeypatch.setattr(publisher.discover_destinations.retry, "sleep", lambda _: None)
    assert publisher.discover_destinations() == [{"id": "demo"}]
    assert [call.args[0] for call in transport.call_args_list] == ["GET", "GET"]
