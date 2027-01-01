from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, Event
from unittest.mock import MagicMock, Mock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from apps.api.core.config import Settings, get_settings
from apps.api.db.models import AffiliateLink, ContentVariant, Publication
from apps.api.db.session import get_db
from apps.api.routes.api import router
from apps.api.services import publishing
from apps.api.services.affiliate import ensure_affiliate_link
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


@pytest.fixture
def approved(db, publisher):
    settings = publisher.settings
    persist_observations(db, MockProductProvider(settings.niche).fetch())
    variant = generate_idea_and_variant(db, detect_deals(db, settings)[0], settings)
    variant.status = "approved"
    variant.scheduled_for = datetime.now(UTC) - timedelta(minutes=1)
    variant.media_uri = "pin.png"
    (settings.media_root / variant.media_uri).write_bytes(b"x" * 1024)
    db.commit()

    return variant, ensure_affiliate_link(db, variant, settings)


def test_lost_pin_response_blocks_queue_actions_and_worker_replay(
    db, publisher, approved, transport, monkeypatch
) -> None:
    variant, _ = approved
    settings = publisher.settings
    original = variant.caption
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
    "status, body", [(303, b""), (408, b""), (429, b""), (503, b""), (201, b"bad"), (201, b'{"id":" "}'), (201, b"{}")]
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


def test_concurrent_first_publishers_share_one_durable_claim(db, publisher, approved, transport, monkeypatch) -> None:
    variant, link = approved
    engine = db.get_bind()
    both_validated = Barrier(2, timeout=5)
    other_caller_stopped = Event()

    def after_validation(*args):
        both_validated.wait()
        return publisher

    def accepted(*args, **kwargs):
        # Keep the remote response in flight until the other session observes the hold.
        assert other_caller_stopped.wait(5)
        return httpx.Response(201, json={"id": "one-pin"}, request=httpx.Request("POST", args[1]))

    def dispatch():
        with Session(engine, expire_on_commit=False, autoflush=False) as session:
            item = session.get(ContentVariant, variant.id)
            target = session.get(AffiliateLink, link.id)
            try:
                return publishing.publish_variant(session, item, target, publisher.settings).id
            except publishing.DeliveryUnknown:
                other_caller_stopped.set()
                return None

    transport.side_effect = accepted
    monkeypatch.setattr(publishing, "publisher_for", after_validation)
    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(dispatch) for _ in range(2)]
        results = [call.result(timeout=12) for call in calls]

    receipt = db.scalars(select(Publication)).one()
    assert results.count(None) == results.count(receipt.id) == 1
    assert receipt.status == "published"
    assert receipt.external_id == "one-pin"
    # The original session still holds the pre-dispatch approved object.
    assert variant.status == "approved"
    assert publishing.publish_variant(db, variant, link, publisher.settings).id == receipt.id
    assert variant.status == "published"
    transport.assert_called_once()


def test_process_death_before_receipt_commit_leaves_durable_hold(
    db, publisher, approved, transport, monkeypatch
) -> None:
    variant, link = approved
    transport.return_value = httpx.Response(
        201, json={"id": "accepted"}, request=httpx.Request("POST", "https://provider.invalid/v5/pins")
    )
    monkeypatch.setattr(publishing, "publisher_for", Mock(return_value=publisher))

    def die_before_receipt(session):
        if transport.called:
            raise SystemExit("worker lost after provider acceptance")

    with Session(db.get_bind()) as first:
        event.listen(first, "before_commit", die_before_receipt)
        with pytest.raises(SystemExit, match="worker lost"):
            publishing.publish_variant(
                first, first.get(ContentVariant, variant.id), first.get(AffiliateLink, link.id), publisher.settings
            )

    with Session(db.get_bind()) as restart:
        item = restart.get(ContentVariant, variant.id)
        receipt = restart.scalars(select(Publication)).one()
        assert item.status == receipt.status == "delivery_unknown"
        assert receipt.external_id is None and receipt.published_at is None
        with pytest.raises(publishing.DeliveryUnknown):
            publishing.publish_variant(restart, item, restart.get(AffiliateLink, link.id), publisher.settings)
    transport.assert_called_once()


@pytest.mark.parametrize("status,error,reason", [(401, PermissionError, "token"), (400, ValueError, "HTTP 400")])
def test_explicit_rejection_requires_fresh_approval(
    db, publisher, approved, transport, monkeypatch, status, error, reason
) -> None:
    variant, link = approved
    monkeypatch.setattr(publishing, "publisher_for", Mock(return_value=publisher))
    transport.return_value = httpx.Response(status, request=httpx.Request("POST", "https://provider.invalid/v5/pins"))
    with pytest.raises(error, match=reason):
        publishing.publish_variant(db, variant, link, publisher.settings)
    db.expire_all()
    receipt = db.scalars(select(Publication)).one()
    assert receipt.status == "failed" and variant.status == "blocked"
    with pytest.raises(PermissionError, match="Approve"):
        publishing.publish_variant(db, variant, link, publisher.settings)
    transport.assert_called_once()

    variant.status = "approved"
    db.commit()
    transport.return_value = httpx.Response(
        201, json={"id": "corrected"}, request=httpx.Request("POST", "https://provider.invalid/v5/pins")
    )
    recovered = publishing.publish_variant(db, variant, link, publisher.settings)
    assert recovered.id == receipt.id and recovered.external_id == "corrected"
    assert recovered.status == "published" and recovered.error is None
    assert transport.call_count == 2
