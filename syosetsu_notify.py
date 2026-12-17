"""Syosetsu (小説家になろう) yeni bölüm bildirimcisi -> Discord webhook.

Her çalıştırıldığında config.json'daki romanları Syosetsu API'sinden kontrol eder,
bölüm sayısı arttıysa Discord'a mesaj atar ve state.json'u günceller.

Kullanım:
    python syosetsu_notify.py            # normal çalıştırma
    python syosetsu_notify.py --dry-run  # Discord'a göndermeden ne gönderileceğini yazdırır
    python syosetsu_notify.py --test     # her roman için son bölümü Discord'a test olarak gönderir

Webhook URL'si DISCORD_WEBHOOK_URL ortam değişkeninden (veya config.json'daki
"webhook_url" alanından) okunur. Sadece Python standart kütüphanesi kullanılır.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "state.json"

USER_AGENT = "Mozilla/5.0 (compatible; syosetsu-discord-notifier/1.0)"

# Genel romanlar ve yetişkin (Nocturne/Moonlight/Midnight) romanlar ayrı API'lerde.
SOURCES = [
    {"api": "https://api.syosetu.com/novelapi/api/", "site": "https://ncode.syosetu.com"},
    {"api": "https://api.syosetu.com/novel18api/api/", "site": "https://novel18.syosetu.com"},
]

# t=başlık n=ncode w=yazar ga=bölüm sayısı gl=son bölüm zamanı nt=tür (1 seri, 2 kısa) e=bitti mi
API_FIELDS = "t-n-w-ga-gl-nt-e"

MAX_POSTS_PER_NOVEL = 10  # aynı anda çok bölüm çıkarsa kanalı boğmamak için
EMBED_COLOR = 0x18B7CD


def http_get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def load_json(path: Path, default):
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    tmp.replace(path)


def normalize_ncode(value: str) -> str:
    """'N9669BK', 'https://ncode.syosetu.com/n9669bk/' gibi girdileri 'n9669bk' yapar."""
    value = value.strip().lower()
    m = re.search(r"n\d{4}[a-z]{1,3}", value)
    if not m:
        raise ValueError(f"Geçersiz ncode: {value!r}")
    return m.group(0)


def fetch_novels(ncodes: list[str]) -> dict[str, dict]:
    """ncode -> roman bilgisi. Önce genel API, bulunamayanlar için R18 API."""
    found: dict[str, dict] = {}
    remaining = list(ncodes)
    for source in SOURCES:
        if not remaining:
            break
        # API tek seferde birden fazla ncode'u '-' ile ayrılmış kabul ediyor.
        for i in range(0, len(remaining), 20):
            chunk = remaining[i : i + 20]
            query = urllib.parse.urlencode(
                {"out": "json", "of": API_FIELDS, "lim": len(chunk), "ncode": "-".join(chunk)}
            )
            data = json.loads(http_get(f"{source['api']}?{query}"))
            for item in data[1:]:  # ilk eleman {"allcount": N}
                code = item["ncode"].lower()
                item["site"] = source["site"]
                found[code] = item
        remaining = [c for c in remaining if c not in found]
    return found


def chapter_url(novel: dict, ncode: str, number: int) -> str:
    if novel.get("noveltype") == 2:  # kısa hikâye, bölüm yok
        return f"{novel['site']}/{ncode}/"
    return f"{novel['site']}/{ncode}/{number}/"


def fetch_chapter_title(url: str) -> str | None:
    """Bölüm sayfasından başlığı okur; başarısız olursa None döner (bildirim yine gider)."""
    try:
        page = http_get(url).decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError):
        return None
    patterns = [
        r'<h1[^>]*class="[^"]*p-novel__title[^"]*"[^>]*>(.*?)</h1>',  # 2024 sonrası tasarım
        r'<p[^>]*class="novel_subtitle"[^>]*>(.*?)</p>',  # eski tasarım
    ]
    for pattern in patterns:
        m = re.search(pattern, page, re.S)
        if m:
            text = re.sub(r"<[^>]+>", "", m.group(1))
            return html.unescape(text).strip() or None
    return None


def build_payload(novel: dict, ncode: str, number: int, title: str | None, mention: str, test: bool) -> dict:
    url = chapter_url(novel, ncode, number)
    novel_title = novel["title"]
    heading = f"Bölüm {number}" + (f": {title}" if title else "")
    embed = {
        "title": heading[:256],
        "url": url,
        "color": EMBED_COLOR,
        "author": {"name": novel_title[:256], "url": f"{novel['site']}/{ncode}/"},
        "footer": {"text": f"{novel['writer']} • {ncode.upper()}"[:2048]},
    }
    lastup = novel.get("general_lastup")
    if lastup:
        # API saatleri Japonya saati (UTC+9); Discord embed'i ISO 8601 bekliyor.
        embed["timestamp"] = lastup.replace(" ", "T") + "+09:00"
    content = "🧪 Test bildirimi" if test else "📖 Yeni bölüm yayınlandı!"
    if mention and not test:
        content = f"{mention} {content}"
    return {
        "username": "Syosetsu",
        "content": content,
        "embeds": [embed],
        "allowed_mentions": {"parse": ["roles", "everyone"]},
    }


def post_webhook(webhook_url: str, payload: dict) -> None:
    body = json.dumps(payload).encode("utf-8")
    for attempt in range(5):
        req = urllib.request.Request(
            webhook_url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20):
                return
        except urllib.error.HTTPError as e:
            if e.code == 429:  # Discord hız sınırı
                retry = float(json.loads(e.read() or b"{}").get("retry_after", 2))
                time.sleep(retry + 0.5)
                continue
            raise RuntimeError(f"Discord webhook hatası {e.code}: {e.read()[:300]!r}") from e
    raise RuntimeError("Discord hız sınırı aşılamadı")


def process_novel(ncode: str, novel: dict, state: dict, send, mention: str, args) -> None:
    current = int(novel["general_all_no"])
    previous = state.get(ncode)

    if args.test:
        title = fetch_chapter_title(chapter_url(novel, ncode, current))
        send(build_payload(novel, ncode, current, title, mention, test=True))
        print(f"[{ncode}] test bildirimi: bölüm {current}")
        state.setdefault(ncode, current)
        return

    if previous is None:
        # İlk görüş: geçmiş bölümler için bildirim atma, sadece kaydet.
        print(f"[{ncode}] takibe alındı: {novel['title']} ({current} bölüm)")
        state[ncode] = current
        return

    if current <= previous:
        print(f"[{ncode}] yeni bölüm yok ({current})")
        # Bölüm silinirse sayıyı düşür ki yeniden yüklenen bölüm atlanmasın.
        state[ncode] = current
        return

    new_numbers = list(range(previous + 1, current + 1))[-MAX_POSTS_PER_NOVEL:]
    for number in new_numbers:
        title = fetch_chapter_title(chapter_url(novel, ncode, number))
        send(build_payload(novel, ncode, number, title, mention, test=False))
        print(f"[{ncode}] bildirildi: bölüm {number} {title or ''}")
        if not args.dry_run:
            state[ncode] = number  # gönderilen her bölümü hemen işaretle


def main() -> int:
    # Windows konsolunda (cp1254 vb.) Japonca başlıklar yazdırılırken çökmesin.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(description="Syosetsu -> Discord yeni bölüm bildirimi")
    parser.add_argument("--dry-run", action="store_true", help="Discord'a gönderme, sadece yazdır")
    parser.add_argument("--test", action="store_true", help="Her roman için son bölümü test olarak gönder")
    args = parser.parse_args()

    config = load_json(CONFIG_PATH, None)
    if config is None:
        print(f"config.json bulunamadı: {CONFIG_PATH}", file=sys.stderr)
        return 1

    ncodes = [normalize_ncode(n) for n in config.get("novels", [])]
    if not ncodes:
        print("config.json içinde 'novels' listesi boş.", file=sys.stderr)
        return 1
    mention = config.get("mention", "")
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL") or config.get("webhook_url", "")
    if not webhook_url and not args.dry_run:
        print("DISCORD_WEBHOOK_URL ayarlı değil (ya da --dry-run kullan).", file=sys.stderr)
        return 1

    state: dict[str, int] = load_json(STATE_PATH, {})
    novels = fetch_novels(ncodes)

    def send(payload: dict) -> None:
        if args.dry_run:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            post_webhook(webhook_url, payload)
            time.sleep(1)  # webhook başına hız sınırına takılmamak için

    exit_code = 0
    try:
        for ncode in ncodes:
            novel = novels.get(ncode)
            if novel is None:
                print(f"[{ncode}] bulunamadı (silinmiş ya da yanlış kod olabilir).", file=sys.stderr)
                continue
            try:
                process_novel(ncode, novel, state, send, mention, args)
            except Exception as e:  # bir romandaki hata diğerlerini engellemesin
                print(f"[{ncode}] hata: {e}", file=sys.stderr)
                exit_code = 1
    finally:
        # Hata olsa bile o ana kadar gönderilenleri kaydet ki tekrar gönderilmesin.
        if not args.dry_run:
            save_json(STATE_PATH, state)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
