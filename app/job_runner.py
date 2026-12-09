#!/usr/bin/env python3
"""Durable ContentOS pipeline runner.

Each stage is a separate SQLite-backed job. A failure retries only the current
story and stage, rather than repeating an entire feed scan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import time
import traceback

from app.server import (
    claim_job, complete_job, compose_branded_image, db, deep_research_story, MEDIA_DIR,
    enqueue_job, evaluate_draft_quality, fetch_rss_feed,
    generate_image, get_available_providers,
)

# Keep the imports above readable while avoiding a circular import from worker.
from app.server import (
    filter_low_quality_stories, now_iso, record_source_health, run_roundtable, verify_claims,
    detect_unwanted_image_text, draw_things_available,
)
from app.server import fail_job


def _provider(payload: dict) -> str:
    selected = payload.get("provider")
    if selected and selected != "none":
        return str(selected)
    info = get_available_providers()
    providers = info.get("providers", [])
    return providers[0]["id"] if providers and providers[0]["id"] != "none" else "auto"


def _queue_feed_scan(payload: dict) -> dict:
    from app.worker import get_active_feeds, is_url_already_processed
    from app.platforms import normalize_brand
    queued = 0
    seen: set[str] = set()
    feed_urls = [str(payload["feed_url"])] if payload.get("feed_url") else get_active_feeds()
    brands = payload.get("brands") or [payload.get("brand") or "justmemedia"]
    platforms = payload.get("platforms") or [payload.get("platform") or "LinkedIn"]
    for feed_url in feed_urls:
        try:
            stories = fetch_rss_feed(feed_url, limit=int(payload.get("limit_per_feed", 1)))
            filtered_stories = filter_low_quality_stories(stories)
            filtered_count = max(0, len(stories) - len(filtered_stories))
            deduped_count = 0
            feed_queued = 0
            for story in filtered_stories:
                url = story.get("url", "").strip()
                if not url or url in seen or is_url_already_processed(url):
                    deduped_count += 1
                    continue
                seen.add(url)
                for raw_brand in brands:
                    brand = normalize_brand(str(raw_brand))
                    enqueue_job(
                        "research_story",
                        {"url": url, "title": story.get("title", ""), "snippet": story.get("snippet", ""),
                         "provider": payload.get("provider"), "brand": brand, "platforms": platforms},
                        dedupe_key=f"research:{brand}:{url}",
                    )
                    queued += 1
                    feed_queued += 1
            record_source_health(feed_url, len(stories), filtered_count, deduped_count, feed_queued)
        except Exception as exc:
            record_source_health(feed_url, error=str(exc))
    return {"research_jobs_queued": queued, "feeds_scanned": len(feed_urls)}


def _run_research(payload: dict, parent_job_id: int) -> dict:
    url = str(payload.get("url", "")).strip()
    title = str(payload.get("title", "Untitled"))[:200]
    snippet = str(payload.get("snippet", ""))[:2000]
    if not url:
        raise ValueError("research_story requires a source URL")
    research = deep_research_story(url, title, snippet)
    dossier = research.get("dossier", "")
    provider = _provider(payload)
    verification = verify_claims(provider, title, dossier or snippet or title, url)
    verified_block = verification.get("verified_block", "") if verification.get("ok") else ""
    verification_report = {
        "ok": verification.get("ok", False),
        "checked": len(verification.get("claims", [])),
        "corrected": verification.get("corrected", []),
        "facts": verification.get("facts", []),
        "error": verification.get("error", ""),
        "verified_at": now_iso(),
    }
    stamp = now_iso()
    source_id = f"src_{stamp[:10]}_{hashlib.md5(url.encode('utf-8')).hexdigest()[:10]}"
    with db() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO sources(id,url,title,publisher,retrieved_at,raw_text,summary)
               VALUES(?,?,?,?,?,?,?)""",
            (source_id, url, title, research.get("publisher", ""), stamp, dossier[:20000], snippet),
        )
        conn.execute(
            "UPDATE sources SET raw_text=?, summary=?, retrieved_at=? WHERE url=?",
            (dossier[:20000], json.dumps(verification_report, ensure_ascii=False), stamp, url),
        )
    from app.platforms import normalize_brand
    brand = normalize_brand(str(payload.get("brand", "justmemedia")))
    platforms = payload.get("platforms") or [payload.get("platform", "LinkedIn")]
    for platform in platforms:
        enqueue_job(
            "draft_story",
            {"url": url, "title": title, "context": dossier[:20000],
             "verified_block": verified_block, "verification_report": verification_report,
             "provider": provider, "platform": str(platform), "brand": brand},
            dedupe_key=f"draft:{brand}:{url}:{platform}",
        )
    return {"source_url": url, "draft_job_queued": True, "brand": brand, "platforms": platforms, "verification": verification_report}


def _run_draft(payload: dict, parent_job_id: int) -> dict:
    from app.platforms import normalize_brand
    url = str(payload.get("url", "")).strip()
    title = str(payload.get("title", "Untitled"))[:200]
    platform = str(payload.get("platform", "LinkedIn"))[:40]
    brand = normalize_brand(str(payload.get("brand", "justmemedia")))
    provider = _provider(payload)
    with db() as conn:
        existing = conn.execute(
            "SELECT id FROM drafts WHERE source_url=? AND platform=? AND brand=? AND status IN ('Draft','Approved','Published') LIMIT 1",
            (url, platform, brand),
        ).fetchone()
        if existing:
            enqueue_job("quality_review", {"draft_id": existing["id"]}, dedupe_key=f"quality:{existing['id']}")
            return {"draft_id": existing["id"], "dedup": True}
    result = run_roundtable(
        provider, title, str(payload.get("context", "")), platform,
        source_url=url, verified_block=str(payload.get("verified_block", "")),
        brand=brand,
    )
    verification_report = dict(payload.get("verification_report") or {})
    quality = evaluate_draft_quality(title, result["final_post"], platform, url, verification_report)
    verification_report["quality"] = quality
    verification_report["visual"] = {"logo_plan": result.get("logo_plan", {})}
    stamp = now_iso()
    with db() as conn:
        cur = conn.execute(
            """INSERT INTO drafts(title,body,platform,brand,status,image_prompt,source_url,verification_report,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (title, result["final_post"], platform, brand, "Draft", result["image_prompt"], url,
             json.dumps(verification_report, ensure_ascii=False), stamp, stamp),
        )
        draft_id = int(cur.lastrowid)
    enqueue_job(
        "quality_review", {"draft_id": draft_id},
        dedupe_key=f"quality:{draft_id}",
    )
    record_source_health(url, drafts_created=1, quality_score=quality["score"])
    return {"draft_id": draft_id, "quality": quality}


def _run_quality_review(payload: dict, parent_job_id: int) -> dict:
    draft_id = int(payload["draft_id"])
    with db() as conn:
        row = conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if not row:
        raise ValueError(f"Draft {draft_id} was not found")
    draft = dict(row)
    try:
        report = json.loads(draft.get("verification_report") or "{}")
    except json.JSONDecodeError:
        report = {}
    quality = evaluate_draft_quality(draft["title"], draft["body"], draft["platform"], draft["source_url"], report)
    report["quality"] = quality
    with db() as conn:
        conn.execute("UPDATE drafts SET verification_report=?, updated_at=? WHERE id=?",
                     (json.dumps(report, ensure_ascii=False), now_iso(), draft_id))
    if quality["decision"] != "hold":
        enqueue_job("image_generation", {"draft_id": draft_id}, dedupe_key=f"image:{draft_id}")
    return {"draft_id": draft_id, "decision": quality["decision"], "image_job_queued": quality["decision"] != "hold"}


def _run_image_generation(payload: dict, parent_job_id: int) -> dict:
    draft_id = int(payload["draft_id"])
    with db() as conn:
        row = conn.execute("SELECT id, title, brand, image_prompt, media_url, source_url, verification_report FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if not row:
        raise ValueError(f"Draft {draft_id} was not found")
    if row["media_url"]:
        return {"draft_id": draft_id, "skipped": True, "reason": "image already exists"}
    if not (draw_things_available() or os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY") or os.environ.get("STABILITY_API_KEY") or os.environ.get("REPLICATE_API_TOKEN")):
        return {"draft_id": draft_id, "skipped": True, "reason": "no image provider configured"}
    image = generate_image(row["image_prompt"], width=1024, height=576, steps=20)
    if not image.get("ok") or not image.get("filename"):
        raise RuntimeError(image.get("error", "Image generation failed"))
    unwanted_text = detect_unwanted_image_text(image["filename"])
    if unwanted_text:
        try:
            (MEDIA_DIR / image["filename"]).unlink(missing_ok=True)
        except OSError:
            pass
        raise RuntimeError(f"Generated background contains text-like artifacts: {', '.join(unwanted_text[:3])}")
    media_url = f"/api/media/{image['filename']}"
    try:
        report = json.loads(row["verification_report"] or "{}")
    except json.JSONDecodeError:
        report = {}
    available_logos = ((report.get("visual") or {}).get("logo_plan") or {}).get("available") or []
    if available_logos:
        composed = compose_branded_image(image["filename"], row["title"], available_logos[0]["id"], available_logos[0].get("label", ""), row["source_url"], brand=row["brand"] or "justmemedia")
        if composed.get("ok"):
            media_url = composed["url"]
    with db() as conn:
        conn.execute("UPDATE drafts SET media_url=?, updated_at=? WHERE id=?", (media_url, now_iso(), draft_id))
    return {"draft_id": draft_id, "media_url": media_url}


def execute_job(job: dict) -> dict:
    kind = job["kind"]
    payload = job.get("payload") or {}
    if kind == "feed_scan":
        return _queue_feed_scan(payload)
    if kind == "research_story":
        return _run_research(payload, job["id"])
    if kind == "draft_story":
        return _run_draft(payload, job["id"])
    if kind == "quality_review":
        return _run_quality_review(payload, job["id"])
    if kind == "image_generation":
        return _run_image_generation(payload, job["id"])
    raise RuntimeError(f"No handler registered for job kind: {kind}")


def run_once(worker_id: str | None = None) -> bool:
    worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}"
    job = claim_job(worker_id)
    if not job:
        return False
    try:
        result = execute_job(job)
        complete_job(job["id"], result)
        print(f"[ContentOS Jobs] completed job {job['id']} ({job['kind']})", flush=True)
    except Exception as exc:
        fail_job(job["id"], str(exc))
        traceback.print_exc()
        print(f"[ContentOS Jobs] failed job {job['id']}: {exc}", flush=True)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="ContentOS durable automation job runner")
    parser.add_argument("--daemon", action="store_true", help="Keep polling for queued jobs")
    parser.add_argument("--interval", type=float, default=2.0, help="Polling interval in seconds")
    parser.add_argument("--worker-id", default="", help="Stable worker identifier")
    args = parser.parse_args()
    worker_id = args.worker_id or f"{socket.gethostname()}:{os.getpid()}"
    if not args.daemon:
        run_once(worker_id)
        return
    while True:
        if not run_once(worker_id):
            time.sleep(max(0.25, args.interval))


if __name__ == "__main__":
    main()
