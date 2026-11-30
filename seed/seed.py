#!/usr/bin/env python3
"""Seed akun, puisi, dan like untuk demo Reliability & Failover.

Hanya memakai pustaka standar Python, jadi tidak perlu pip install.
Semua request lewat Nginx publik, sama seperti browser.

Contoh:
    python seed/seed.py all
    python seed/seed.py verify
    python seed/seed.py cleanup --yes
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE_FILE = HERE / "accounts.generated.json"
DEFAULT_BASE = "http://54.159.29.182"
DEFAULT_AUTH_DELAY = 13.0
TOKEN_TTL_SECONDS = 25 * 60
HTTP_TIMEOUT = 45

_last_auth = [0.0]

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def log(message: str = "") -> None:
    print(message, flush=True)


def load_definitions():
    accounts_doc = json.loads((HERE / "accounts.json").read_text(encoding="utf-8"))
    poems_doc = json.loads((HERE / "poems.json").read_text(encoding="utf-8"))
    default_password = accounts_doc.get("password") or "RahasiaDemo123"
    accounts = accounts_doc["accounts"]
    poems = poems_doc["poems"]

    for account in accounts:
        account.setdefault("password", default_password)

    keys = {account["key"] for account in accounts}
    authors = {poem["author"] for poem in poems}
    missing = authors - keys
    if missing:
        raise SystemExit(f"Penulis di poems.json tidak ada di accounts.json: {sorted(missing)}")

    for poem in poems:
        for liker in poem.get("likes_by", []):
            if liker not in keys:
                raise SystemExit(f"Liker '{liker}' pada '{poem['key']}' tidak dikenal")

    return accounts, poems


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"accounts": {}, "poems": {}}


def save_state(state: dict) -> None:
    state["updated_at"] = int(time.time())
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def http(base: str, method: str, path: str, payload=None, token: str | None = None):
    url = base.rstrip("/") + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")

    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = {"detail": raw[:300]}
        return exc.code, body
    except urllib.error.URLError as exc:
        raise SystemExit(f"Tidak bisa menghubungi {url}: {exc.reason}") from exc


def api(base: str, method: str, path: str, payload=None, token=None, auth=False, retries=4):
    if auth:
        now = time.monotonic()
        wait = DEFAULT_AUTH_DELAY - (now - _last_auth[0])
        if _last_auth[0] and wait > 0:
            log(f"    jeda {wait:.0f}s untuk rate limit auth (5/menit)")
            time.sleep(wait)
        _last_auth[0] = time.monotonic()

    status, body = None, None
    for _ in range(retries + 1):
        status, body = http(base, method, path, payload, token)
        if status != 429:
            return status, body
        log("    429 dari Nginx, tunggu 15s lalu ulangi")
        time.sleep(15)
    return status, body


def ensure_account(base, account, state, dry_run):
    entry = state["accounts"].setdefault(account["key"], {})
    entry["username"] = account["username"]
    entry["password"] = account["password"]

    if entry.get("user_id"):
        return entry

    if dry_run:
        entry["user_id"] = f"dry-{account['key']}"
        log(f"  [dry] daftar {account['username']}")
        return entry

    status, body = api(
        base,
        "POST",
        "/api/auth/register",
        {
            "username": account["username"],
            "password": account["password"],
            "display_name": account["display_name"],
            "email": account.get("email"),
        },
        auth=True,
    )
    if status == 201:
        entry["user_id"] = body["user"]["user_id"]
        log(f"  daftar  {account['username']:<14} berhasil")
    elif status == 409:
        log(f"  daftar  {account['username']:<14} sudah ada, lanjut login")
    else:
        raise SystemExit(f"Gagal daftar {account['username']} ({status}): {body}")

    save_state(state)
    return entry


def ensure_token(base, account, state, dry_run):
    entry = ensure_account(base, account, state, dry_run)
    if dry_run:
        return "dry-token"

    now = time.time()
    if entry.get("access_token") and now - float(entry.get("token_at", 0)) < TOKEN_TTL_SECONDS:
        return entry["access_token"]

    status, body = api(
        base,
        "POST",
        "/api/auth/login",
        {"username": account["username"], "password": account["password"]},
        auth=True,
    )
    if status != 200:
        raise SystemExit(
            f"Login {account['username']} gagal ({status}): {body}\n"
            "Kemungkinan akun sudah ada dengan password berbeda. "
            "Ganti password di seed/accounts.json atau pakai username lain."
        )

    entry["access_token"] = body["access_token"]
    entry["token_at"] = now
    save_state(state)
    return entry["access_token"]


def update_profile(base, account, token, dry_run):
    if dry_run:
        return
    status, body = api(
        base,
        "PATCH",
        "/api/profiles/me",
        {
            "display_name": account["display_name"],
            "bio": account["bio"],
            "avatar_url": None,
        },
        token=token,
    )
    if status != 200:
        log(f"    peringatan: profil {account['username']} tidak diperbarui ({status})")


def command_accounts(base, accounts, state, args):
    log("== Akun ==")
    for account in accounts:
        token = ensure_token(base, account, state, args.dry_run)
        update_profile(base, account, token, args.dry_run)
    log(f"  total akun siap: {len(accounts)}")
    log()


def command_poems(base, accounts, poems, state, args):
    log("== Puisi ==")
    by_author: dict[str, list[dict]] = {}
    for poem in poems:
        by_author.setdefault(poem["author"], []).append(poem)

    for account in accounts:
        items = by_author.get(account["key"])
        if not items:
            continue
        token = ensure_token(base, account, state, args.dry_run)

        if args.dry_run:
            for poem in items:
                state["poems"].setdefault(poem["key"], {})["title"] = poem["title"]
                log(f"  [dry] {account['username']:<14} {poem['title']}")
            continue

        status, body = api(base, "GET", "/api/poems/mine?limit=100", token=token)
        if status != 200:
            raise SystemExit(f"Gagal membaca puisi {account['username']} ({status}): {body}")
        existing = {item["title"]: item["poem_id"] for item in body.get("items", [])}

        for poem in items:
            record = state["poems"].setdefault(poem["key"], {})
            record.update(
                title=poem["title"],
                author=account["key"],
                visibility=poem["visibility"],
            )
            if poem["title"] in existing:
                record["poem_id"] = existing[poem["title"]]
                log(f"  lewati  {account['username']:<14} {poem['title']} (sudah ada)")
                save_state(state)
                continue

            status, body = api(
                base,
                "POST",
                "/api/poems",
                {
                    "title": poem["title"],
                    "content": poem["content"],
                    "visibility": poem["visibility"],
                },
                token=token,
            )
            if status != 201:
                log(f"  GAGAL   {poem['title']} ({status}): {body}")
                continue
            record["poem_id"] = body["poem"]["poem_id"]
            save_state(state)
            log(f"  tulis   {account['username']:<14} {poem['title']}")

    log(f"  total puisi tercatat: {len(state['poems'])}")
    log()


def command_likes(base, accounts, poems, state, args):
    by_key = {account["key"]: account for account in accounts}
    log("== Like ==")

    pending = [
        (poem, liker)
        for poem in poems
        for liker in poem.get("likes_by", [])
    ]
    if not pending:
        log("  tidak ada like yang perlu dikirim")
        log()
        return

    if args.dry_run:
        for poem, liker in pending:
            log(f"  [dry] {liker} -> {poem['title']}")
        log()
        return

    attempts = 0
    while pending and attempts < 6:
        still_pending = []
        for poem, liker in pending:
            poem_id = state["poems"].get(poem["key"], {}).get("poem_id")
            if not poem_id:
                log(f"  lewati  {poem['title']} (belum punya poem_id)")
                continue
            token = ensure_token(base, by_key[liker], state, args.dry_run)
            status, body = api(base, "POST", f"/api/likes/{poem_id}", token=token)
            if status == 200:
                log(f"  like    {liker:<8} -> {poem['title']}")
            elif status == 404:
                still_pending.append((poem, liker))
            else:
                log(f"  GAGAL   {liker} -> {poem['title']} ({status}): {body}")

        pending = still_pending
        if pending:
            attempts += 1
            log(f"  {len(pending)} like menunggu proyeksi puisi, ulangi 10s")
            time.sleep(10)

    if pending:
        log(f"  peringatan: {len(pending)} like tidak terkirim")
    log()


def fetch_feed_titles(base, max_pages=6):
    titles, cursor, pages = [], None, 0
    while pages < max_pages:
        path = "/api/feed?limit=50"
        if cursor:
            path += f"&cursor={cursor}"
        status, body = api(base, "GET", path)
        if status != 200:
            raise SystemExit(f"Gagal membaca feed ({status}): {body}")
        titles.extend(item["title"] for item in body.get("items", []))
        cursor = body.get("next_cursor")
        pages += 1
        if not cursor:
            break
    return titles


def search_titles(base, keyword):
    status, body = api(base, "GET", f"/api/search?q={urllib.parse.quote(keyword)}&limit=50")
    if status != 200:
        return []
    return [item["title"] for item in body.get("items", [])]


def command_verify(base, poems, args):
    log("== Verifikasi ==")
    if args.dry_run:
        log("  [dry] verifikasi dilewati")
        return 0

    titles = fetch_feed_titles(base)
    public_expected = [p["title"] for p in poems if p["visibility"] == "PUBLIC"]
    private_expected = [p["title"] for p in poems if p["visibility"] == "PRIVATE"]

    missing_public = [title for title in public_expected if title not in titles]
    leaked_private = [title for title in private_expected if title in titles]

    log(f"  feed terbaca      : {len(titles)} judul")
    log(f"  puisi publik      : {len(public_expected) - len(missing_public)}/{len(public_expected)} muncul")
    log(f"  puisi privat      : {len(private_expected) - len(leaked_private)}/{len(private_expected)} tidak bocor")

    checks = [
        ("cari 'pelabuhan'", "Hujan di Pelabuhan", search_titles(base, "pelabuhan"), True),
        ("cari 'subuh'", "Doa Sebelum Subuh", search_titles(base, "subuh"), True),
        ("cari 'trotoar' (privat)", "Bunga di Trotoar", search_titles(base, "trotoar"), False),
    ]
    for label, title, found, should_exist in checks:
        ok = (title in found) if should_exist else (title not in found)
        log(f"  {label:<26}: {'OK' if ok else 'GAGAL'}")

    status, body = api(base, "GET", "/api/feed?sort=popular&limit=10")
    popular = [item["title"] for item in body.get("items", [])] if status == 200 else []
    seeded_popular = {"Hujan di Pelabuhan", "Doa Sebelum Subuh", "Kota yang Tidak Tidur"}
    top_seeded = [title for title in popular if title in seeded_popular]
    log(f"  puncak populer    : {len(top_seeded)}/3 puisi seed masuk 10 besar")

    failed = bool(missing_public or leaked_private or len(top_seeded) < 3)
    if missing_public:
        log(f"  belum muncul      : {missing_public[:5]}")
    if leaked_private:
        log(f"  privat bocor      : {leaked_private}")

    log("  HASIL: " + ("GAGAL" if failed else "SEMUA SESUAI"))
    log()
    return 1 if failed else 0


def command_cleanup(base, accounts, state, args):
    by_key = {account["key"]: account for account in accounts}
    records = state.get("poems", {})
    if not records:
        log("Tidak ada puisi yang tercatat di state.")
        return 0

    log(f"Akan menghapus {len(records)} puisi seed. Akun tetap ada (tidak ada endpoint hapus akun).")
    if args.dry_run:
        for record in records.values():
            log(f"  [dry] hapus {record.get('title')}")
        return 0

    if not args.yes:
        answer = input("Ketik 'hapus' untuk melanjutkan: ").strip().lower()
        if answer != "hapus":
            log("Dibatalkan.")
            return 1

    deleted = 0
    for key, record in list(records.items()):
        account = by_key.get(record.get("author"))
        poem_id = record.get("poem_id")
        if not account or not poem_id:
            continue
        token = ensure_token(base, account, state, args.dry_run)
        status, body = api(base, "DELETE", f"/api/poems/{poem_id}", token=token)
        if status == 200:
            deleted += 1
            log(f"  hapus   {record.get('title')}")
            del state["poems"][key]
            save_state(state)
        else:
            log(f"  GAGAL   {record.get('title')} ({status}): {body}")

    log(f"  total dihapus: {deleted}")
    return 0


def print_summary(accounts, state):
    log("== Akun demo ==")
    for account in accounts:
        entry = state["accounts"].get(account["key"], {})
        log(f"  {account['username']:<14} {account['password']:<18} {entry.get('user_id', '-')}")
    log()
    log(f"State tersimpan di: {STATE_FILE}")
    log()


def main() -> int:
    global DEFAULT_AUTH_DELAY

    parser = argparse.ArgumentParser(description="Seed data demo Ruang Puisi")
    parser.add_argument("command", choices=["accounts", "poems", "likes", "all", "verify", "cleanup"])
    parser.add_argument("--base", default=os.environ.get("BASE_URL", DEFAULT_BASE))
    parser.add_argument("--auth-delay", type=float, default=DEFAULT_AUTH_DELAY)
    parser.add_argument("--wait", type=int, default=45, help="jeda sebelum like dan verifikasi")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()

    DEFAULT_AUTH_DELAY = args.auth_delay

    accounts, poems = load_definitions()
    state = load_state()
    state["base_url"] = args.base

    log(f"Target : {args.base}")
    log(f"Mode   : {'dry-run' if args.dry_run else 'nyata'}")
    log()

    code = 0
    if args.command in {"accounts", "all"}:
        command_accounts(args.base, accounts, state, args)
    if args.command in {"poems", "all"}:
        command_poems(args.base, accounts, poems, state, args)
    if args.command in {"likes", "all"}:
        if args.command == "all" and not args.dry_run:
            log(f"Menunggu {args.wait}s agar event diproyeksikan ke read model...")
            time.sleep(args.wait)
            log()
        command_likes(args.base, accounts, poems, state, args)
    if args.command in {"verify", "all"}:
        code = command_verify(args.base, poems, args) or code
    if args.command == "cleanup":
        code = command_cleanup(args.base, accounts, state, args)

    print_summary(accounts, state)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
