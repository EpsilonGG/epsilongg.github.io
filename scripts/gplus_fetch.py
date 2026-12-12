r"""Fetch the Gplus daily universe (list 1-1, all X handles) from Nitter RSS.

The Gplus daily uses the full list 1-1 account set: creator / brand / info
handles, with the gal-daily "other" account (jita_gf) and all B站 accounts
excluded by construction (they are not in the roster).

The local machine reaches Nitter through a Clash HTTP proxy; the working port
drifts (7897 until 2026-12-09, 7890 from 2026-12-10). CI runners reach Nitter
directly. This script accepts --proxy and defaults to auto: probe the known
local proxy, else use no proxy.

Output: one JSONL per fetch run under out/gplus/raw/, keyed by handle. Parsing
is deliberately shared with the X-Reader RSS shape so the normalizer can
reuse the same field names.

Usage:
    python scripts/gplus_fetch.py --concurrency 12 --out out/gplus/raw
    python scripts/gplus_fetch.py --handles foo,bar --proxy http://127.0.0.1:7890
    python scripts/gplus_fetch.py --probe            # list endpoints that really serve RSS
    python scripts/gplus_fetch.py --probe-html       # same, for timeline HTML
"""
from __future__ import annotations

import argparse
import concurrent.futures
import html as html_mod
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROSTER = ROOT / "src" / "config" / "gplus-roster.json"
# Order matters: the first endpoint is tried for every handle, so a dead host
# at the front costs one full timeout per account.
#
# 2026-11-25: nitter.cf / nitter.gq / xitter.gq / teapawt.org all served 20 RSS
# items through 7897. 2026-12-12: ALL FOUR are behind the same Teapawt Cloudflare
# "Quick check" (HTTP 429 + Turnstile) -- they are one operator, not four
# independent upstreams, so failover among them cannot help. Keep them at the
# front in case the challenge lifts, but never assume they are alive: run --probe.
#
# The hosts appended below answered 200 on 2026-12-12 but are NOT usable yet:
# Anubis PoW instances disable RSS/profile views; xnotme/xxcancel are HTML
# redirectors. They are kept as low-priority fallbacks so a config change can
# re-enable them without another code edit. See README/reports/nitter-outage-2026-12-12.md.
ENDPOINTS = [
    # User-reported HTML-capable hosts (2026-12-12). All four are Teapawt
    # siblings: a Cloudflare "Quick check" may be standing in front of the
    # timeline HTML, so a browser-passed session can work even when RSS 429s.
    "https://nitter.cf",
    "https://nitter.gq",
    "https://xitter.gq",
    "https://teapawt.org",
    "https://xitter.cf",
    # User-reported RSS backup: unhealthy as an RSS source on 2026-12-12,
    # but worth keeping as a last-resort HTML fallback.
    "https://nitter.netbub.com",
    "https://nitter.meowing.monster",
    "https://nitter.xitter.cc",
    "https://xnologin.com",
    "https://shi.meowing.de",
    "https://nitter.tiekoetter.is",
    "https://ruf.st",
    # User-requested 2026-12-12: passes its JS check in a real browser but
    # currently answers "Our shabbos goys are all busy" (rate limited) for
    # every roster handle. Keep last; --probe decides when it is really back.
    "https://goyimx.com",
]
# New candidates from the 2026-12-12 survey. None served real RSS then; do not
# promote to ENDPOINTS until --probe reports a non-zero item count.
CANDIDATES = [
    "https://teapaw.org",
    "https://teapawt.net",
    "https://xnotme.com",
    "https://xxcancel.com",
    "https://nitter.mie.foundation",
    "https://nitter.r4fo.com",
    "https://nitter.privacyredirect.com",
    "https://nitter.click",
    "https://nitter.catsarch.com",
    "https://shitter.thepixora.com",
]
UA = "Mozilla/5.0 (compatible; GplusFetch/1.0)"
LOCAL_PROXY = "http://127.0.0.1:7890"
# Clash keeps moving: 7897 (<=2026-12-09) -> 7890 (12-10..12-12 morning) ->
# gone (12-12 10:20). Probe every known port before falling back to direct.
FALLBACK_PROXIES = ["http://127.0.0.1:7897", os.environ.get("HTTPS_PROXY"), os.environ.get("https_proxy")]


def pick_proxy(explicit: str | None) -> str | None:
    """Pick the Nitter proxy without trusting a single (often dead) host.

    2026-11-24 nightly: the auto-probe used ``nitter.jaydenha.uk``, which is
    dead, so it returned None even though 7897 was up. Every request then went
    direct, all 403 accounts timed out, and the fetch took ~64 minutes while
    writing 372 error files. Probe the instance that actually works instead.
    """
    if explicit:
        return explicit
    for proxy in [LOCAL_PROXY, *FALLBACK_PROXIES, None]:
        if proxy == "":
            continue
        handler = (
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            if proxy else urllib.request.ProxyHandler({})
        )
        opener = urllib.request.build_opener(handler)
        # A single endpoint is enough: we are testing the tunnel, not the
        # instance. Any HTTP response (even 403/429) proves the route works.
        base = ENDPOINTS[0]
        try:
            with opener.open(urllib.request.Request(base, headers={"User-Agent": UA}), timeout=6):
                return proxy
        except urllib.error.HTTPError:
            return proxy
        except Exception:
            continue
    return None


def build_opener(proxy: str | None):
    if proxy:
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def strip_html(s: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s or "", flags=re.I)
    s = re.sub(r"</p>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return html_mod.unescape(s).strip()


# Nitter RSS title is the only place that records a retweet's real author:
#   RT @muninmumu (by @asou_ei): <original body>
# Historically we only looked at the description and set publisher=handle, so
# every retweet in a timeline was filed under the account being scraped. That
# is how 261127-gp ended up saying 浅生詠 announced her own role and sale when
# all three sources were retweets of mzn773 / sayuki_acp / tkwsnb.
RT_TITLE = re.compile(
    r"^RT\s+@([A-Za-z0-9_]{1,15})\s*(?:\(\s*by\s+@([A-Za-z0-9_]{1,15})\s*\))?\s*:\s*(.*)$",
    re.I | re.S,
)
BLOCKQUOTE = re.compile(r"<blockquote\b[^>]*>(.*?)</blockquote>", re.I | re.S)
QUOTE_NAME = re.compile(r"<b[^>]*>(.*?)</b>", re.I | re.S)
QUOTE_HANDLE = re.compile(r"@([A-Za-z0-9_]{1,15})")
QUOTE_STATUS = re.compile(r"/status/(\d+)")
IMG_AUTHOR = re.compile(r'alt="Image from (.*?) \(@([A-Za-z0-9_]{1,15})\)"', re.I)
PINNED = re.compile(r"^Pinned:\s*", re.I)


def _split_quote(desc_html: str) -> tuple[str, str | None, str | None, str | None]:
    """Return (own_html, quoted_author, quoted_tweet_id, quoted_text).

    A Nitter quote tweet appends `<hr/><blockquote>…<footer>— link</footer>`
    to the description. Keeping that block inside `content` makes the writer
    read somebody else's words as the timeline owner's, so split it out and
    keep the attribution as metadata instead.
    """
    parts = re.split(r"<hr\s*/?>", desc_html or "", maxsplit=1, flags=re.I)
    own_html = parts[0]
    if len(parts) == 1:
        return own_html, None, None, None
    block = BLOCKQUOTE.search(parts[1])
    if not block:
        return own_html, None, None, None
    inner = block.group(1)
    name = QUOTE_NAME.search(inner)
    handle = QUOTE_HANDLE.search(html_mod.unescape(strip_html(name.group(1)))) if name else None
    quoted_author = handle.group(1) if handle else None
    status = QUOTE_STATUS.search(inner)
    quoted_id = status.group(1) if status else None
    quoted_body = re.sub(r"<b[^>]*>.*?</b>", "", inner, flags=re.I | re.S)
    quoted_body = re.sub(r"<footer\b[^>]*>.*?</footer>", "", quoted_body, flags=re.I | re.S)
    quoted_text = strip_html(quoted_body) or None
    return own_html, quoted_author, quoted_id, quoted_text


def parse_rss(raw: bytes, handle: str) -> list[dict]:
    root = ET.fromstring(raw)
    out = []
    for it in root.findall("./channel/item"):
        link = it.findtext("link") or ""
        m = re.search(r"/status/(\d+)", link)
        source_id = m.group(1) if m else (it.findtext("guid") or "")
        desc_html = it.findtext("description") or ""
        title = (it.findtext("title") or "").strip()
        rt = RT_TITLE.match(title)
        if rt:
            # `publisher` is the original author, `metadata.account` is the
            # timeline owner who amplified it — same contract as X-Reader.
            author = rt.group(1).lower()
            retweeted_by = (rt.group(2) or handle).lower()
            text = desc_html and strip_html(desc_html) or html_mod.unescape(rt.group(3))
        else:
            author = handle.lower()
            retweeted_by = None
            pinned = PINNED.match(title)
            body = PINNED.sub("", title) if pinned else title
            text = desc_html and strip_html(desc_html) or html_mod.unescape(body)
        own_html, quoted_author, quoted_id, quoted_text = _split_quote(desc_html)
        if quoted_author or quoted_id:
            # The quote's body may be the *whole* description for a retweet of
            # a quote tweet; re-split the same HTML we just used for `text`.
            own_text = strip_html(own_html)
            if own_text:
                text = own_text
        img = IMG_AUTHOR.search(desc_html)
        canonical = re.sub(r"^https?://[^/]+", "https://x.com", link) if "/status/" in link else (
            f"https://x.com/{author}/status/{source_id}" if source_id else ""
        )
        try:
            published = parsedate_to_datetime(it.findtext("pubDate") or "")
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
        except Exception:
            published = datetime.now(timezone.utc)
        out.append(
            {
                "identity_key": f"x:{source_id}",
                "source_id": "x",
                "item_id": source_id,
                "publisher": author,
                "canonical_url": canonical,
                "published_at": published.isoformat(),
                "content": text,
                "metadata": {
                    "account": handle.lower(),
                    "author_name": (img.group(1).strip() if img else None),
                    "is_retweet": bool(rt),
                    "retweeted_by": retweeted_by,
                    "is_reply": False,
                    "reply_to": None,
                    "is_quote": bool(quoted_author or quoted_id),
                    "quoted_tweet_id": quoted_id,
                    "quoted_author": quoted_author,
                    "quoted_text": quoted_text,
                    "is_pinned": bool(not rt and PINNED.match(title)),
                    "provider": "nitter-rss",
                    "route": "rss",
                },
            }
        )
    return out


def fetch_one(handle: str, proxy: str | None, out_dir: Path, retries: int = 2) -> dict:
    dest = out_dir / f"{handle.lower()}.json"
    if dest.exists():
        try:
            return {"handle": handle, "status": "cached", "items": len(json.loads(dest.read_text(encoding="utf-8")).get("items", []))}
        except Exception:
            pass
    opener = build_opener(proxy)
    errors = []
    for base in ENDPOINTS:
        for attempt in range(retries + 1):
            try:
                req = urllib.request.Request(
                    f"{base}/{handle}/rss", headers={"User-Agent": UA, "Accept": "application/rss+xml,application/xml"}
                )
                with opener.open(req, timeout=20) as resp:
                    raw = resp.read()
                items = parse_rss(raw, handle)
                dest.write_text(
                    json.dumps({"handle": handle, "status": "ok", "items": items}, ensure_ascii=False),
                    encoding="utf-8",
                    newline="\n",
                )
                return {"handle": handle, "status": "ok", "items": len(items)}
            except Exception as exc:
                errors.append(f"{base}: {type(exc).__name__}")
                time.sleep(0.4 * (attempt + 1))
    dest.write_text(
        json.dumps({"handle": handle, "status": "error", "items": [], "errors": errors}, ensure_ascii=False),
        encoding="utf-8",
        newline="\n",
    )
    return {"handle": handle, "status": "error", "items": 0, "errors": errors[:2]}


def probe_endpoints(proxy: str | None, handle: str, timeout: float = 12) -> list[dict]:
    """Check which configured/candidate endpoints really serve RSS items.

    An HTTP 200 is not enough: the 2026-12-12 survey found Anubis pages,
    "RSS feed is disabled" pages and Nitter error pages all answering 200.
    Only a non-zero parsed item count counts as usable.
    """
    opener = build_opener(proxy)
    report = []
    for base in [*ENDPOINTS, *CANDIDATES]:
        url = f"{base}/{handle}/rss"
        entry = {"endpoint": base, "status": "error", "items": 0, "detail": ""}
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml,application/xml"})
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read()
                entry["status"] = f"http-{resp.status}"
            try:
                entry["items"] = len(parse_rss(raw, handle))
            except Exception as exc:
                entry["detail"] = f"not RSS: {type(exc).__name__}"
        except urllib.error.HTTPError as exc:
            entry["status"] = f"http-{exc.code}"
        except Exception as exc:
            entry["detail"] = type(exc).__name__
        report.append(entry)
    return report


def probe_html_endpoints(proxy: str | None, handle: str, timeout: float = 12) -> list[dict]:
    """Count timeline items on the HTML route (the RSS route can be dead while
    the profile page still renders, and vice versa)."""
    opener = build_opener(proxy)
    report = []
    for base in [*ENDPOINTS, *CANDIDATES]:
        entry = {"endpoint": base, "status": "error", "timeline": 0, "detail": ""}
        try:
            req = urllib.request.Request(
                f"{base}/{handle}",
                headers={"User-Agent": UA, "Accept": "text/html"},
            )
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
                entry["status"] = f"http-{resp.status}"
            entry["timeline"] = raw.count("timeline-item")
            if not entry["timeline"]:
                entry["detail"] = "no timeline items (challenge/error page?)"
        except urllib.error.HTTPError as exc:
            entry["status"] = f"http-{exc.code}"
        except Exception as exc:
            entry["detail"] = type(exc).__name__
        report.append(entry)
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fetch Gplus roster from Nitter RSS in parallel")
    ap.add_argument("--roster", type=Path, default=DEFAULT_ROSTER)
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "gplus" / "raw")
    ap.add_argument("--handles", default=None, help="comma-separated subset for a pilot run")
    ap.add_argument("--concurrency", type=int, default=12)
    ap.add_argument("--proxy", default="auto", help="proxy URL, 'auto', or 'none'")
    ap.add_argument("--retries", type=int, default=1)
    ap.add_argument("--reuse-xreader", action="store_true", help="pre-seed raw cache from fresh X-Reader items")
    ap.add_argument("--item-days", type=float, default=3, help="max item age for reuse (days)")
    ap.add_argument("--fetched-hours", type=float, default=12, help="max X-Reader fetch age for reuse (hours)")
    ap.add_argument("--probe", action="store_true", help="report endpoints that really serve RSS, then exit")
    ap.add_argument("--probe-html", action="store_true", help="report endpoints that really serve timeline HTML, then exit")
    args = ap.parse_args(argv)

    proxy = pick_proxy(None if args.proxy == "auto" else (None if args.proxy == "none" else args.proxy))
    roster = json.loads(args.roster.read_text(encoding="utf-8"))["accounts"]
    if args.probe or args.probe_html:
        handle = args.handles.split(",")[0].strip() if args.handles else roster[0]["handle"]
        if args.probe_html:
            report = probe_html_endpoints(proxy, handle)
            for row in report:
                print(f"{row['endpoint']:42s} {row['status']:10s} timeline={row['timeline']:3d} {row['detail']}")
            return 0 if any(row["timeline"] for row in report) else 1
        report = probe_endpoints(proxy, handle)
        for row in report:
            print(f"{row['endpoint']:42s} {row['status']:10s} items={row['items']:3d} {row['detail']}")
        return 0 if any(row["items"] for row in report) else 1
    handles = [a["handle"] for a in roster]
    if args.handles:
        wanted = {h.strip().lower() for h in args.handles.split(",") if h.strip()}
        handles = [h for h in handles if h.lower() in wanted]
    args.out.mkdir(parents=True, exist_ok=True)

    reuse_manifest = None
    if args.reuse_xreader:
        # Reused handles already have a raw cache file, so fetch_one() treats
        # them as cached and skips HTTP entirely. Must run before futures.
        try:
            import gplus_reuse

            reuse_summary = gplus_reuse.reuse_fetched(
                ROOT,
                args.roster,
                args.out,
                item_days=args.item_days,
                fetched_hours=args.fetched_hours,
                handles=handles,
            )
            reuse_manifest = json.loads((args.out / "reuse-manifest.json").read_text(encoding="utf-8"))
            # Keep the circuit breaker meaningful: cached (reused) results are
            # not "ok", so schedule live fetches first when reuse is enabled.
            reused = {h.lower() for h in reuse_manifest.get("handles", {})}
            handles.sort(key=lambda h: h.lower() in reused)
            print(f"  reuse: {reuse_summary['reused']} handles", file=sys.stderr)
        except Exception as exc:
            print(f"reuse skipped: {type(exc).__name__}: {exc}", file=sys.stderr)

    results = []
    aborted = False
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = {pool.submit(fetch_one, h, proxy, args.out, args.retries): h for h in handles}
        for fut in concurrent.futures.as_completed(futures):
            res = fut.result()
            results.append(res)
            if len(results) % 50 == 0:
                print(f"  {len(results)}/{len(handles)} done", file=sys.stderr)
            # Circuit breaker: if the first 24 accounts all failed, every
            # endpoint is unreachable (wrong proxy / down instance). Bail out
            # instead of burning an hour on 405 x 3 x 2 x 20s timeouts.
            if len(results) == 24 and not any(r["status"] == "ok" for r in results):
                aborted = True
                for pending in futures:
                    pending.cancel()
                print(
                    "abort: first 24 accounts all failed; check proxy/endpoints",
                    file=sys.stderr,
                )
                break
        if aborted:
            pool.shutdown(wait=False, cancel_futures=True)

    ok = [r for r in results if r["status"] == "ok"]
    cached = [r for r in results if r["status"] == "cached"]
    err = [r for r in results if r["status"] == "error"]
    summary = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "proxy": proxy,
        "total": len(results),
        "ok": len(ok),
        "cached": len(cached),
        "error": len(err),
        "aborted": aborted,
        "items": sum(r["items"] for r in ok + cached),
        "errors": [{"handle": r["handle"], "detail": r.get("errors")} for r in err[:20]],
    }
    if args.reuse_xreader:
        summary["reused"] = len((reuse_manifest or {}).get("handles", {}))
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if ok or cached else 1


if __name__ == "__main__":
    raise SystemExit(main())
