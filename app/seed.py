"""Seed the local SQLite database with campus places, routes and FAQ chunks.

Run from the project root:
    python -m app.seed
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete
from sqlmodel import Session, select

from app.db import engine, init_db
from app.models import CampusPlace, FaqChunk, RouteHint
from app.services.rag import rebuild_fts

SEED_DIR = Path(__file__).resolve().parent.parent / "data" / "seed"


def _load_json(name: str):
    return json.loads((SEED_DIR / name).read_text(encoding="utf-8"))


def seed_all() -> dict[str, int]:
    """Replace seed-managed tables. Safe to run repeatedly."""
    init_db()
    places = _load_json("campus_places.json")
    routes = _load_json("route_hints.json")
    faqs = _load_json("faq.json")

    with Session(engine) as db:
        # RouteHint references CampusPlace, so delete routes first.
        db.execute(delete(RouteHint))
        db.execute(delete(CampusPlace))
        db.execute(delete(FaqChunk))
        db.commit()

        now = datetime.now(timezone.utc)
        for item in places:
            db.add(CampusPlace(**item, updated_at=now))
        db.commit()

        by_name = {
            place.name: place.id
            for place in db.exec(select(CampusPlace)).all()
        }
        for item in routes:
            origin_id = by_name.get(item["origin"])
            dest_id = by_name.get(item["destination"])
            if origin_id is None or dest_id is None:
                raise ValueError(f"route refers to unknown place: {item}")
            db.add(
                RouteHint(
                    origin_place_id=origin_id,
                    destination_place_id=dest_id,
                    steps=json.dumps(item["steps"], ensure_ascii=False),
                    note=item.get("note", "基于预置校园数据，非实时导航；请以现场为准。"),
                    updated_at=now,
                )
            )

        for item in faqs:
            db.add(FaqChunk(**item, created_at=now))
        db.commit()

        rebuild_fts(db)
        counts = {
            "places": len(db.exec(select(CampusPlace)).all()),
            "routes": len(db.exec(select(RouteHint)).all()),
            "faq_chunks": len(db.exec(select(FaqChunk)).all()),
        }
    return counts


def main() -> None:
    counts = seed_all()
    print(
        "Seed complete: "
        f"{counts['places']} places, {counts['routes']} routes, {counts['faq_chunks']} FAQ chunks."
    )


if __name__ == "__main__":
    main()
