#!/usr/bin/env python3
"""
Higround R&D — Weekly Viral F&B Indonesia Radar

Mengumpulkan sinyal tren makanan & minuman viral di Indonesia (7 hari terakhir)
dari Google News Indonesia RSS (zero dependencies).
Jika environment variable `GEMINI_API_KEY` tersedia (mis. di GitHub Secrets),
script otomatis menyaring sinyal tersebut pakai konteks `AGENTS.md` & `rnd/bahan-baku.md`
menjadi 3 ide orisinal Higround (1 minuman, 1 makanan, 1 garnish/snack).

Output: `rnd/ide-harian/radar-YYYY-MM-DD.md`
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "rnd" / "ide-harian"
AGENTS_MD = REPO_ROOT / "AGENTS.md"
BAHAN_MD = REPO_ROOT / "rnd" / "bahan-baku.md"

QUERIES = [
    ("Minuman & Kafe Viral", 'minuman viral cafe OR kopi OR matcha OR teh indonesia when:7d'),
    ("Makanan & Comfort Food Viral", 'makanan viral kuliner burger OR ayam OR rice OR dessert indonesia when:7d'),
    ("Kuliner Viral TikTok / IG", 'kuliner viral tiktok indonesia when:7d'),
]

USER_AGENT = "Mozilla/5.0 (compatible; HigroundRnDRadar/1.0)"


def fetch_google_news_rss(query: str, limit: int = 8) -> list[dict[str, str]]:
    url = (
        "https://news.google.com/rss/search?"
        + urllib.parse.urlencode({"q": query, "hl": "id", "gl": "ID", "ceid": "ID:id"})
    )
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            xml_bytes = resp.read()
    except Exception as e:
        print(f"⚠️  Gagal fetch RSS ({query}): {e}", file=sys.stderr)
        return []

    items: list[dict[str, str]] = []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        print(f"⚠️  Gagal parse XML ({query}): {e}", file=sys.stderr)
        return []

    for el in root.findall(".//item"):
        title = html.unescape((el.findtext("title") or "").strip())
        link = (el.findtext("link") or "").strip()
        pub_date = (el.findtext("pubDate") or "").strip()
        source = (el.findtext("source") or "").strip()
        if not title or not link:
            continue
        # Bersihkan suffix ' - Sumber' yang dobel
        if source and title.endswith(f" - {source}"):
            title = title[: -len(f" - {source}")].strip()
        items.append(
            {
                "title": title,
                "link": link,
                "pub_date": pub_date,
                "source": source,
            }
        )
        if len(items) >= limit:
            break
    return items


def dedupe_items(sections: list[tuple[str, list[dict[str, str]]]]) -> list[tuple[str, list[dict[str, str]]]]:
    seen: set[str] = set()
    cleaned: list[tuple[str, list[dict[str, str]]]] = []
    for label, items in sections:
        uniq = []
        for it in items:
            key = re.sub(r"[^a-z0-9]+", "", it["title"].lower())[:60]
            if key in seen:
                continue
            seen.add(key)
            uniq.append(it)
        cleaned.append((label, uniq))
    return cleaned


def synthesize_with_gemini(
    sections: list[tuple[str, list[dict[str, str]]]], api_key: str
) -> str | None:
    """Panggil Gemini API untuk meramu sinyal viral menjadi 3 ide orisinal Higround."""
    agents_ctx = AGENTS_MD.read_text(encoding="utf-8") if AGENTS_MD.exists() else ""
    bahan_ctx = BAHAN_MD.read_text(encoding="utf-8")[:6000] if BAHAN_MD.exists() else ""

    headlines_md = []
    for label, items in sections:
        headlines_md.append(f"### {label}")
        for it in items:
            headlines_md.append(f"- {it['title']} ({it['source']})")
    signals_text = "\n".join(headlines_md)

    prompt = f"""Kamu adalah partner R&D untuk Higround Coffee & Burger (Harapan Indah, Bekasi).
Ikuti semua aturan di AGENTS.md berikut:
---
{agents_ctx}
---

Daftar stok bahan yang sudah ada (ringkas):
---
{bahan_ctx}
---

Berikut sinyal tren & berita kuliner/minuman viral di Indonesia minggu ini:
---
{signals_text}
---

Tugasmu (jawab pakai bahasa Indonesia santai gue/lu, langsung ke poin):
1. Rangkum singkat 3-4 pola tren yang lagi naik di Indonesia minggu ini (1 paragraf pendek).
2. Buat **3 ide menu ORISINAL Higround** yang terinspirasi arah trennya (JANGAN meniru mentah-mentah!):
   - **1 Minuman** (fotogenik, cocok specialty coffee / matcha / OZA tea / cream cloud, jaga gotcha Scarlett & Biscuit Powder)
   - **1 Makanan / Snack** (comfort food bold & meaty / ramah keluarga & anak, realistis dikerjakan 1 orang di dapur)
   - **1 Garnish / Twist Playful** (bisa dimakan, bentuk rapi yang dikenali; no lavash / crumble polos)
3. Untuk tiap ide sertakan:
   - **Kenapa masuk Higround** (1-2 kalimat)
   - **Komponen utama** (maksimalkan stok yang ada; tandai bahan baru dengan **[BARU]** + estimasi harga)
   - **Estimasi HPP/porsi** (tulis jelas "estimasi")
4. Tutup dengan **Pick Minggu Ini** (1 ide paling kuat untuk masuk shortlist siklus 2-bulanan berikutnya).
"""

    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key)}"
    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.7},
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts).strip()
    except Exception as e:
        print(f"⚠️  Gagal panggil Gemini API: {e}", file=sys.stderr)
        return None


def build_markdown(
    today: dt.date,
    sections: list[tuple[str, list[dict[str, str]]]],
    ai_section: str | None,
) -> str:
    date_str = today.strftime("%d %b %Y")
    lines = [
        f"# Radar Viral F&B Indonesia — {date_str}",
        "",
        f"> Auto-generated mingguan untuk pipeline R&D Higround (target 1–2 produk per 2 bulan).",
        "",
    ]

    if ai_section:
        lines.extend(
            [
                "## Ide Orisinal Higround Minggu Ini (Auto-Filtered)",
                "",
                ai_section,
                "",
                "---",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "> **Tips:** `GEMINI_API_KEY` belum diset di GitHub Secrets, jadi bagian di bawah ini adalah sinyal mentah minggu ini. Buka chat Antigravity lalu ketik: **`olah radar minggu ini jadi ide Higround`** biar langsung diramu jadi 3 ide orisinal + estimasi HPP.",
                "",
            ]
        )

    lines.append("## Sinyal Tren & Berita Viral (7 Hari Terakhir)")
    lines.append("")
    total_hits = 0
    for label, items in sections:
        lines.append(f"### {label}")
        if not items:
            lines.append("- *(Tidak ada headline baru minggu ini)*")
        else:
            for it in items:
                total_hits += 1
                src = f" — *{it['source']}*" if it["source"] else ""
                lines.append(f"- [{it['title']}]({it['link']}){src}")
        lines.append("")

    if total_hits == 0:
        lines.append("_Catatan: RSS sedang kosong atau jaringan terbatas saat run ini._")
        lines.append("")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Higround Weekly Viral F&B Indonesia Radar")
    parser.add_argument("--date", help="Override tanggal YYYY-MM-DD (default: hari ini WIB)")
    parser.add_argument("--limit", type=int, default=6, help="Maksimal headline per kategori")
    parser.add_argument("--dry-run", action="store_true", help="Print ke stdout tanpa tulis file")
    args = parser.parse_args()

    wib = dt.timezone(dt.timedelta(hours=7))
    today = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(wib).date()

    raw_sections = [(label, fetch_google_news_rss(q, limit=args.limit)) for label, q in QUERIES]
    sections = dedupe_items(raw_sections)

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    ai_section = synthesize_with_gemini(sections, api_key) if api_key else None

    md = build_markdown(today, sections, ai_section)

    if args.dry_run:
        print(md)
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUT_DIR / f"radar-{today.isoformat()}.md"
    out_file.write_text(md, encoding="utf-8")
    print(f"✅ Radar mingguan tersimpan: {out_file.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
