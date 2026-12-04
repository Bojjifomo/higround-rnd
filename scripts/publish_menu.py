#!/usr/bin/env python3
"""
Higround R&D — One-Command Publish Menu

Menyatukan 4 kerjaan pas resep sudah dikunci:
1. Hitung HPP otomatis dari `sumber-google/cogs-harga-bahan-baku.csv` (+ flag bahan [BARU] & gotcha).
2. Generate Recipe Card / SOP PDF 1 halaman siap print (`rnd/sop/<slug>-sop.pdf`).
3. (--push) Append resep resmi ke Google Doc "Higround Recipe Book".
4. (--push) Tambah blok COGS + formula VLOOKUP ke Google Sheet "Menu Recipe and Cost" tab `Menu & Recipe`.

Default mode adalah DRY-RUN (aman: bikin PDF + tampilkan preview lengkap tanpa mengubah Doc/Sheet).
Tambahkan `--push` untuk menulis langsung ke Google Doc & Google Sheet.

Contoh:
  python3 scripts/publish_menu.py rnd/contoh-menu.json
  python3 scripts/publish_menu.py rnd/contoh-menu.json --push --sync
  python3 scripts/publish_menu.py rnd/scarlett-tea-drinks.md --kategori minuman --harga-jual 32000
"""

from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import difflib
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
COGS_CSV = REPO_ROOT / "sumber-google" / "cogs-harga-bahan-baku.csv"
SOP_DIR = REPO_ROOT / "rnd" / "sop"

DOC_ID = "1AfkoTRkByOVDScAq70lsPuCerxgPPzH7lKmw4ML6U48"
SHEET_ID = "10aNmFO2U024cJA-F3kMWKJU8jaC69hfAhkq3n8FKguk"
DOC_URL = f"https://docs.google.com/document/d/{DOC_ID}/edit"
SHEET_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"

# Gotcha dari AGENTS.md:
# - Keju Red Cheddar di sheet harganya per pack slice (Rp115rb/84 pcs); untuk saus pakai Keju Serbaguna.
GOTCHA_WARNINGS = {
    "red cheddar": "Gotcha Sheet: 'Keju Red Cheddar' harganya per slice pack; untuk saus gunakan 'Keju Serbaguna' (~Rp59,6/g).",
    "biscuit powder": "Gotcha Stok: 'Biscuit Powder' itu bubuk minuman manis yang leleh jadi karamel, bukan crumb (untuk crumb pakai Regal/Saltine).",
    "scarlett": "Gotcha Bar: Scarlett (OZA hibiscus) asam — jangan dicampur susu langsung (pecah), pakai cream cloud di atas.",
}


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return s or "menu-baru"


def parse_id_number(raw: str) -> float | None:
    """Parse angka format Indonesia/en seperti 'Rp150.000,00', '59,60', '1.000', '12.5'."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s in ("-", "#N/A", "#VALUE!", "#REF!"):
        return None
    s = re.sub(r"(?i)rp\.?\s*", "", s).strip()
    # Jika ada titik dan koma -> titik ribuan, koma desimal (format ID)
    if "." in s and "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        # Koma sebagai desimal
        s = s.replace(",", ".")
    elif "." in s:
        # Cek apakah titik ribuan (3 digit di belakang titik)
        parts = s.split(".")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            s = "".join(parts)
    try:
        return float(s)
    except ValueError:
        return None


def fmt_rp(val: float | None) -> str:
    if val is None:
        return "estimasi"
    return f"Rp{round(val):,}".replace(",", ".")


def run_cmd(cmd: list[str], capture: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, capture_output=capture, check=False)


def sync_cogs_csv() -> None:
    """Refresh sumber-google/cogs-harga-bahan-baku.csv dari Google Sheet live."""
    print("🔄 Sync 'Harga Bahan Baku' dari Google Sheet...")
    res = run_cmd(
        [
            "gsheets",
            "readonly",
            "export",
            SHEET_ID,
            str(COGS_CSV),
            "--format",
            "csv",
            "--sheet",
            "Harga Bahan Baku",
        ]
    )
    if res.returncode != 0:
        print(f"⚠️  Gagal sync Harga Bahan Baku: {res.stderr.strip()}", file=sys.stderr)
    else:
        print(f"✅ Updated {COGS_CSV.relative_to(REPO_ROOT)}")


def load_bahan_db(csv_path: Path) -> list[dict[str, Any]]:
    """Load database harga bahan baku dari CSV."""
    if not csv_path.exists():
        print(f"⚠️  File COGS tidak ditemukan: {csv_path}", file=sys.stderr)
        return []
    items: list[dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        for row in reader:
            if not row or not row[0].strip():
                continue
            name = row[0].strip()
            # Skip subheader section rows (mis. 'Bahan Baku Makanan')
            if name.lower().startswith("bahan baku "):
                continue
            new_name = row[1].strip() if len(row) > 1 else ""
            brand = row[2].strip() if len(row) > 2 else ""
            harga_pack = parse_id_number(row[3]) if len(row) > 3 else None
            berat_pack = parse_id_number(row[4]) if len(row) > 4 else None
            harga_per_unit = parse_id_number(row[5]) if len(row) > 5 else None
            if harga_per_unit is None and harga_pack and berat_pack:
                harga_per_unit = harga_pack / berat_pack
            if harga_per_unit is None:
                continue
            items.append(
                {
                    "name": name,
                    "new_name": new_name,
                    "brand": brand,
                    "harga_per_unit": harga_per_unit,
                    "norm": name.lower(),
                    "norm_alt": new_name.lower(),
                }
            )
    return items


def lookup_bahan(
    query: str, db: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, str]:
    """Cari bahan di DB: exact -> contains -> fuzzy. Return (item, match_type)."""
    q = re.sub(r"\[baru\]", "", query, flags=re.I).strip().lower()
    if not q:
        return None, "none"

    for item in db:
        if item["norm"] == q or (item["norm_alt"] and item["norm_alt"] == q):
            return item, "exact"

    # Substring match (prioritaskan yang paling dekat panjangnya)
    substr_matches = [
        item
        for item in db
        if q in item["norm"]
        or item["norm"] in q
        or (item["norm_alt"] and (q in item["norm_alt"] or item["norm_alt"] in q))
    ]
    if substr_matches:
        substr_matches.sort(key=lambda it: abs(len(it["norm"]) - len(q)))
        return substr_matches[0], "partial"

    # Fuzzy match
    names = [it["norm"] for it in db]
    close = difflib.get_close_matches(q, names, n=1, cutoff=0.72)
    if close:
        for item in db:
            if item["norm"] == close[0]:
                return item, "fuzzy"

    return None, "none"


def parse_ingredient_line(line: str) -> dict[str, Any]:
    """Parse bullet seperti 'Espresso: 30 ml', 'Gula Aren 15 ml', '[BARU] Nanas utuh: 50 g (estimasi Rp750)'."""
    raw = re.sub(r"^[-*•]\s*", "", line).strip()
    is_new = bool(re.search(r"\[baru\]", raw, flags=re.I))
    clean = re.sub(r"\*\*|\*|\[baru\]", "", raw, flags=re.I).strip()

    # Cek format 'Nama: 30 ml' atau 'Nama (30 gr)' atau 'Nama 30 ml'
    name = clean
    qty = 0.0
    unit = "Gram"
    note = ""

    # Ambil catatan di kurung jika bukan angka
    paren_notes = re.findall(r"\(([^)]+)\)", clean)
    for pn in paren_notes:
        m_num = re.match(r"^\s*([\d.,]+)\s*([a-zA-Z]+)\s*$", pn)
        if m_num:
            qty = parse_id_number(m_num.group(1)) or 0.0
            unit = m_num.group(2)
            clean = clean.replace(f"({pn})", "").strip()
        else:
            note = pn

    if qty == 0.0:
        # Format 'Item: 15 ml'
        m_colon = re.match(r"^([^:]+):\s*([\d.,]+)\s*([a-zA-Z]+)?(.*)$", clean)
        if m_colon:
            name = m_colon.group(1).strip()
            qty = parse_id_number(m_colon.group(2)) or 0.0
            unit = (m_colon.group(3) or "Gram").strip()
            extra = m_colon.group(4).strip(" -·,()")
            if extra and not note:
                note = extra
        else:
            # Format 'Item 15 ml' atau '15 ml Item'
            m_tail = re.match(r"^(.+?)\s+([\d.,]+)\s*(ml|gr|g|gram|pcs|pc|buah|sdm|sdt|l|kg)\b(.*)$", clean, flags=re.I)
            if m_tail:
                name = m_tail.group(1).strip()
                qty = parse_id_number(m_tail.group(2)) or 0.0
                unit = m_tail.group(3).strip()
                extra = m_tail.group(4).strip(" -·,()")
                if extra and not note:
                    note = extra
            else:
                name = clean.split(":")[0].strip()

    # Normalize unit
    u_low = unit.lower()
    if u_low in ("g", "gr", "gram"):
        unit = "Gram"
    elif u_low in ("ml", "milliliter"):
        unit = "ml"
    elif u_low in ("pcs", "pc", "buah", "butir", "lembar"):
        unit = "Pcs"

    return {
        "item": name,
        "sheet_item": "",
        "qty": qty,
        "unit": unit,
        "note": note,
        "is_new": is_new,
        "est_unit_cost": None,
        "est_total_cost": None,
    }


def load_spec(input_path: Path, args: argparse.Namespace) -> dict[str, Any]:
    """Load spec dari JSON atau parse dari Markdown."""
    if input_path.suffix.lower() == ".json":
        data = json.loads(input_path.read_text(encoding="utf-8"))
        spec = {
            "nama": data["nama"],
            "kategori": (args.kategori or data.get("kategori", "minuman")).lower(),
            "penyimpanan": data.get("penyimpanan", "Chiller / Bar"),
            "daya_tahan": data.get("daya_tahan", "Sesuai komponen"),
            "porsi": data.get("porsi", "1 porsi"),
            "harga_jual": args.harga_jual if args.harga_jual is not None else data.get("harga_jual", 0),
            "catatan": data.get("catatan", ""),
            "image": args.image or data.get("image", ""),
            "ingredients": data.get("ingredients", []),
            "instructions": data.get("instructions", []),
        }
        return spec

    # Parse Markdown
    text = input_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    nama = input_path.stem.replace("-", " ").title()
    for ln in lines:
        if ln.startswith("# "):
            nama = ln[2:].strip()
            break

    penyimpanan = "Chiller / Bar"
    daya_tahan = "Sesuai komponen"
    for ln in lines:
        m_p = re.search(r"penyimpanan\s*:?\*?\*?\s*(.+)", ln, flags=re.I)
        if m_p:
            penyimpanan = m_p.group(1).strip(" *·")
        m_d = re.search(r"daya tahan\s*:?\*?\*?\s*(.+)", ln, flags=re.I)
        if m_d:
            daya_tahan = m_d.group(1).strip(" *·")

    ingredients: list[dict[str, Any]] = []
    instructions: list[str] = []
    mode = None
    for ln in lines:
        s = ln.strip()
        if re.match(r"^(#+|\*\*)\s*ingredients\b", s, flags=re.I) or s.lower().startswith("ingredients:"):
            mode = "ing"
            continue
        if re.match(r"^(#+|\*\*)\s*instructions\b", s, flags=re.I) or s.lower().startswith("instructions:"):
            mode = "inst"
            continue
        if s.startswith("## ") or s.startswith("---"):
            if mode == "inst" and instructions:
                mode = None
            continue

        if mode == "ing" and re.match(r"^[-*•]\s+", s):
            ingredients.append(parse_ingredient_line(s))
        elif mode == "inst" and re.match(r"^\d+\.\s+", s):
            instructions.append(re.sub(r"^\d+\.\s+", "", s).strip())

    # Auto-detect kategori
    kategori = args.kategori
    if not kategori:
        low = text.lower()
        drink_hits = sum(k in low for k in ["espresso", "oatmilk", "matcha", "syrup", "ml", "cup", "ice", "tea"])
        food_hits = sum(k in low for k in ["nasi", "ayam", "burger", "oven", "goreng", "mozzarella", "jamur"])
        kategori = "minuman" if drink_hits >= food_hits else "makanan"

    return {
        "nama": nama,
        "kategori": kategori.lower(),
        "penyimpanan": penyimpanan,
        "daya_tahan": daya_tahan,
        "porsi": "1 porsi",
        "harga_jual": args.harga_jual or 0,
        "catatan": "",
        "image": args.image or "",
        "ingredients": ingredients,
        "instructions": instructions,
    }


def enrich_cogs(spec: dict[str, Any], db: list[dict[str, Any]]) -> dict[str, Any]:
    """Lookup setiap bahan ke DB Harga Bahan Baku & hitung total COGS."""
    enriched_rows = []
    warnings: list[str] = []
    new_items: list[dict[str, Any]] = []
    total_cogs = 0.0
    has_estimated = False

    for ing in spec["ingredients"]:
        item_label = ing.get("item", "").strip()
        sheet_override = ing.get("sheet_item", "").strip()
        qty = float(ing.get("qty", 0) or 0)
        unit = ing.get("unit", "Gram")
        is_new = bool(ing.get("is_new", False))
        est_unit = ing.get("est_unit_cost")
        est_total = ing.get("est_total_cost")

        # Cek gotcha
        low_item = item_label.lower()
        for gk, gmsg in GOTCHA_WARNINGS.items():
            if gk in low_item and gmsg not in warnings:
                warnings.append(gmsg)

        matched, mtype = (None, "none")
        if not is_new:
            matched, mtype = lookup_bahan(sheet_override or item_label, db)

        if matched:
            unit_cost = matched["harga_per_unit"]
            line_cost = qty * unit_cost
            sheet_name = matched["name"]
            source = f"sheet ({mtype})"
        else:
            sheet_name = ""
            has_estimated = True
            if est_total is not None:
                line_cost = float(est_total)
                unit_cost = (line_cost / qty) if qty else line_cost
            elif est_unit is not None:
                unit_cost = float(est_unit)
                line_cost = qty * unit_cost
            else:
                unit_cost = None
                line_cost = 0.0
            source = "estimasi [BARU]" if is_new else "estimasi (belum di sheet)"
            new_items.append(
                {
                    "item": item_label,
                    "qty": qty,
                    "unit": unit,
                    "est_cost": line_cost if (est_total is not None or est_unit is not None) else None,
                    "note": ing.get("note", ""),
                }
            )

        total_cogs += line_cost
        enriched_rows.append(
            {
                "item": item_label,
                "sheet_item": sheet_name,
                "qty": qty,
                "unit": unit,
                "unit_cost": unit_cost,
                "total_cost": line_cost,
                "source": source,
                "note": ing.get("note", ""),
                "is_new": is_new or (matched is None),
            }
        )

    harga_jual = float(spec.get("harga_jual") or 0)
    profit = (harga_jual - total_cogs) if harga_jual > 0 else None
    food_cost_pct = (total_cogs / harga_jual * 100) if harga_jual > 0 else None
    profit_pct = (profit / total_cogs * 100) if (profit is not None and total_cogs > 0) else None

    return {
        "rows": enriched_rows,
        "total_cogs": total_cogs,
        "harga_jual": harga_jual,
        "profit": profit,
        "food_cost_pct": food_cost_pct,
        "profit_pct": profit_pct,
        "has_estimated": has_estimated,
        "new_items": new_items,
        "warnings": warnings,
    }


def render_sop_pdf(
    spec: dict[str, Any],
    cogs: dict[str, Any],
    out_pdf: Path,
    hide_cost: bool = False,
) -> bool:
    """Generate Recipe Card / SOP PDF 1 halaman A4 pakai Chrome headless."""
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        print("⚠️  google-chrome tidak ditemukan, skip generate PDF.", file=sys.stderr)
        return False

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    today_str = dt.date.today().strftime("%d %b %Y")
    kat_label = "BAR / MINUMAN" if spec["kategori"] == "minuman" else "KITCHEN / MAKANAN"
    accent = "#E63946" if spec["kategori"] == "makanan" else "#1D6FA5"
    badge_bg = "#FFF3CD" if spec["kategori"] == "makanan" else "#E0F2FE"

    img_html = ""
    if spec.get("image"):
        img_path = Path(spec["image"])
        if not img_path.is_absolute():
            img_path = REPO_ROOT / img_path
        if img_path.exists():
            mime, _ = mimetypes.guess_type(str(img_path))
            b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
            img_html = f'<div class="photo-box"><img src="data:{mime or "image/png"};base64,{b64}" alt="Foto menu"/></div>'

    ing_rows_html = []
    for idx, r in enumerate(cogs["rows"], 1):
        qty_str = f"{r['qty']:g} {r['unit']}" if r["qty"] else "-"
        new_badge = ' <span class="tag-new">BARU</span>' if r["is_new"] else ""
        note_str = f'<div class="subnote">{html.escape(r["note"])}</div>' if r["note"] else ""
        cost_col = ""
        if not hide_cost:
            cost_col = f'<td class="num">{fmt_rp(r["total_cost"]) if r["unit_cost"] is not None else "estimasi"}</td>'
        ing_rows_html.append(
            f"<tr>"
            f'<td class="idx">{idx}</td>'
            f'<td><strong>{html.escape(r["item"])}</strong>{new_badge}{note_str}</td>'
            f'<td class="qty">{html.escape(qty_str)}</td>'
            f"{cost_col}"
            f"</tr>"
        )

    inst_html = "".join(
        f"<li>{html.escape(re.sub(r'\\*\\*([^*]+)\\*\\*', r'\\1', step))}</li>"
        for step in spec["instructions"]
    )

    cost_header = '<th class="num">Est. HPP</th>' if not hide_cost else ""
    footer_cost = ""
    if not hide_cost:
        fc = f"{cogs['food_cost_pct']:.1f}%" if cogs["food_cost_pct"] is not None else "-"
        hj = fmt_rp(cogs["harga_jual"]) if cogs["harga_jual"] else "Belum diset"
        est_note = " (termasuk estimasi)" if cogs["has_estimated"] else " (harga Sheet)"
        footer_cost = f"""
        <div class="cost-bar">
          <div><span>HPP / Porsi</span><strong>{fmt_rp(cogs['total_cogs'])}{est_note}</strong></div>
          <div><span>Harga Jual</span><strong>{hj}</strong></div>
          <div><span>Food Cost</span><strong>{fc}</strong></div>
        </div>
        """

    catatan_html = (
        f'<div class="note-box"><strong>Catatan:</strong> {html.escape(spec["catatan"])}</div>'
        if spec.get("catatan")
        else ""
    )

    doc_html = f"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8"/>
<style>
  @page {{ size: A4; margin: 12mm; }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: #1F2937; margin: 0; font-size: 11px; line-height: 1.45;
  }}
  .header {{
    display: flex; justify-content: space-between; align-items: flex-start;
    border-bottom: 3px solid {accent}; padding-bottom: 10px; margin-bottom: 12px;
  }}
  .brand {{ font-size: 10px; font-weight: 800; letter-spacing: 1.2px; color: {accent}; text-transform: uppercase; }}
  h1 {{ margin: 2px 0 4px; font-size: 22px; color: #111827; }}
  .meta {{ display: flex; gap: 10px; flex-wrap: wrap; font-size: 10px; color: #4B5563; }}
  .pill {{ background: {badge_bg}; color: #111827; font-weight: 700; padding: 3px 8px; border-radius: 999px; font-size: 10px; }}
  .grid {{ display: grid; grid-template-columns: 1.05fr 1fr; gap: 16px; align-items: start; }}
  h2 {{
    font-size: 12px; text-transform: uppercase; letter-spacing: 0.6px;
    color: {accent}; border-bottom: 1px solid #E5E7EB; padding-bottom: 4px; margin: 0 0 8px;
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 10.5px; }}
  th {{ text-align: left; background: #F9FAFB; padding: 5px 6px; border-bottom: 1.5px solid #D1D5DB; font-size: 10px; }}
  td {{ padding: 5px 6px; border-bottom: 1px solid #F3F4F6; vertical-align: top; }}
  td.idx {{ width: 22px; color: #9CA3AF; }}
  td.qty {{ white-space: nowrap; font-weight: 600; }}
  th.num, td.num {{ text-align: right; white-space: nowrap; }}
  .subnote {{ font-size: 9.5px; color: #6B7280; }}
  .tag-new {{
    display: inline-block; background: #FEF08A; color: #854D0E;
    font-size: 8.5px; font-weight: 800; padding: 1px 4px; border-radius: 3px; margin-left: 4px;
  }}
  ol {{ margin: 0; padding-left: 18px; }}
  ol li {{ margin-bottom: 6px; }}
  .photo-box {{ margin-bottom: 10px; text-align: center; }}
  .photo-box img {{ max-width: 100%; max-height: 150px; border-radius: 8px; object-fit: cover; border: 1px solid #E5E7EB; }}
  .note-box {{ margin-top: 10px; padding: 8px 10px; background: #FFFBEB; border-left: 3px solid #F59E0B; border-radius: 4px; font-size: 10px; }}
  .cost-bar {{
    margin-top: 14px; display: flex; justify-content: space-between;
    background: #F3F4F6; padding: 8px 12px; border-radius: 6px;
  }}
  .cost-bar span {{ display: block; font-size: 9px; text-transform: uppercase; color: #6B7280; }}
  .cost-bar strong {{ font-size: 12px; color: #111827; }}
  .footer {{ margin-top: 10px; font-size: 9px; color: #9CA3AF; display: flex; justify-content: space-between; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="brand">HIGROUND COFFEE &amp; BURGER — STANDARD RECIPE CARD</div>
      <h1>{html.escape(spec["nama"])}</h1>
      <div class="meta">
        <span><strong>Porsi:</strong> {html.escape(spec["porsi"])}</span>
        <span>•</span>
        <span><strong>Penyimpanan:</strong> {html.escape(spec["penyimpanan"])}</span>
        <span>•</span>
        <span><strong>Daya Tahan:</strong> {html.escape(spec["daya_tahan"])}</span>
      </div>
    </div>
    <div class="pill">{kat_label}</div>
  </div>

  <div class="grid">
    <div>
      <h2>Ingredients</h2>
      <table>
        <thead>
          <tr><th>#</th><th>Bahan</th><th>Takaran</th>{cost_header}</tr>
        </thead>
        <tbody>
          {"".join(ing_rows_html)}
        </tbody>
      </table>
      {catatan_html}
    </div>
    <div>
      {img_html}
      <h2>Instructions (Alur Kerja)</h2>
      <ol>
        {inst_html}
      </ol>
    </div>
  </div>

  {footer_cost}
  <div class="footer">
    <span>Higround R&amp;D Official SOP</span>
    <span>Published: {today_str}</span>
  </div>
</body>
</html>
"""

    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
        tf.write(doc_html)
        html_path = Path(tf.name)

    try:
        res = run_cmd(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--print-to-pdf-no-header",
                f"--print-to-pdf={out_pdf}",
                html_path.as_uri(),
            ]
        )
        if res.returncode != 0:
            print(f"⚠️  Gagal render PDF: {res.stderr.strip()}", file=sys.stderr)
            return False
        return out_pdf.exists()
    finally:
        html_path.unlink(missing_ok=True)


def build_gdocs_batch_ops(spec: dict[str, Any], cogs: dict[str, Any]) -> list[dict[str, Any]]:
    """Bangun ops JSON untuk `gdocs mutate batch` sesuai format Higround Recipe Book."""
    ing_bullets = []
    for r in cogs["rows"]:
        qty_str = f"{r['qty']:g} {r['unit']}" if r["qty"] else ""
        note_str = f" ({r['note']})" if r["note"] else ""
        ing_bullets.append(f"{r['item']}: {qty_str}{note_str}".strip(" :"))

    ops: list[dict[str, Any]] = [
        {"op": "heading", "level": 4, "text": spec["nama"]},
        {
            "op": "rich-text",
            "runs": [
                {"text": "Penyimpanan: ", "bold": True},
                {"text": spec["penyimpanan"]},
            ],
        },
        {
            "op": "rich-text",
            "runs": [
                {"text": "Daya Tahan: ", "bold": True},
                {"text": spec["daya_tahan"]},
            ],
        },
        {"op": "rich-text", "runs": [{"text": "Ingredients:", "bold": True}]},
        {"op": "bullet-list", "items": ing_bullets},
        {"op": "rich-text", "runs": [{"text": "Instructions:", "bold": True}]},
        {"op": "numbered-list", "items": spec["instructions"]},
    ]
    if spec.get("catatan"):
        ops.append(
            {
                "op": "rich-text",
                "runs": [
                    {"text": "Catatan: ", "bold": True},
                    {"text": spec["catatan"]},
                ],
            }
        )
    return ops


def push_to_gdoc(spec: dict[str, Any], cogs: dict[str, Any]) -> bool:
    ops = build_gdocs_batch_ops(spec, cogs)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(ops, tf, ensure_ascii=False, indent=2)
        ops_path = Path(tf.name)
    try:
        res = run_cmd(["gdocs", "mutate", "batch", DOC_ID, "-f", str(ops_path)])
        if res.returncode != 0:
            print(f"❌ Gagal append ke Google Doc: {res.stderr.strip()}", file=sys.stderr)
            return False
        print(f"✅ Resep ditambahkan ke Higround Recipe Book: {DOC_URL}")
        return True
    finally:
        ops_path.unlink(missing_ok=True)


def find_next_sheet_row(kategori: str) -> tuple[str, str, int]:
    """Cari baris kosong berikutnya di kolom B (Minuman) atau K (Makanan) di tab Menu & Recipe."""
    is_drink = kategori == "minuman"
    start_col, end_col = ("B", "G") if is_drink else ("K", "P")
    res = run_cmd(
        [
            "gsheets",
            "readonly",
            "read",
            SHEET_ID,
            f"'Menu & Recipe'!{start_col}1:{start_col}2000",
            "--json",
        ]
    )
    if res.returncode != 0:
        raise RuntimeError(f"Gagal baca Menu & Recipe: {res.stderr.strip()}")
    data = json.loads(res.stdout)
    values = data.get("values", []) if isinstance(data, dict) else data
    last_non_empty = 0
    for idx, row in enumerate(values, 1):
        if row and str(row[0]).strip():
            last_non_empty = idx
    return start_col, end_col, max(last_non_empty + 2, 4)


def build_sheet_block(
    spec: dict[str, Any],
    cogs: dict[str, Any],
    start_col: str,
    start_row: int,
) -> list[list[Any]]:
    """Bangun 2D array blok resep (matching struktur Menu & Recipe)."""
    # Kolom relatif:
    # Minuman: B=No, C=Items, D=Berat, E=Satuan, F=Harga/Satuan, G=Total
    # Makanan: K=No, L=Items, M=Berat, N=Satuan, O=Harga/Satuan, P=Total
    if start_col == "B":
        c_item, c_qty, c_unit_price, c_total = "C", "D", "F", "G"
    else:
        c_item, c_qty, c_unit_price, c_total = "L", "M", "O", "P"

    rows: list[list[Any]] = []
    rows.append([spec["nama"], "", "", "", "", ""])
    rows.append(["No.", "Items", "Berat", "Satuan", "Harga/Satuan", "Total"])

    first_item_row = start_row + 2
    n_items = max(len(cogs["rows"]), 9)
    for i in range(n_items):
        rnum = first_item_row + i
        if i < len(cogs["rows"]):
            ing = cogs["rows"][i]
            if ing["sheet_item"]:
                # Pakai VLOOKUP langsung ke Harga Bahan Baku
                price_formula = f'=IF({c_qty}{rnum}="","",VLOOKUP({c_item}{rnum},\'Harga Bahan Baku\'!$A:$F,6,0))'
                item_val = ing["sheet_item"]
            else:
                # Bahan baru / estimasi: isi nilai estimasi atau kosong
                price_formula = round(ing["unit_cost"], 2) if ing["unit_cost"] is not None else ""
                item_val = f"[BARU] {ing['item']}"
            total_formula = f'=IF({c_qty}{rnum}="","",{c_qty}{rnum}*{c_unit_price}{rnum})'
            rows.append([i + 1, item_val, ing["qty"], ing["unit"], price_formula, total_formula])
        else:
            rows.append([i + 1, "", "", "", "", ""])

    last_item_row = first_item_row + n_items - 1
    cogs_row = last_item_row + 1
    hj_row = cogs_row + 1
    profit_row = hj_row + 1

    rows.append(["Grand Total COGS", "", "", "", "", f"=SUM({c_total}{first_item_row}:{c_total}{last_item_row})"])
    rows.append(["Harga Jual", "", "", "", "", spec["harga_jual"] or ""])
    rows.append(["Profit", "", "", "", "", f'=IF({c_total}{hj_row}="","",{c_total}{hj_row}-{c_total}{cogs_row})'])
    rows.append(["Profit (%)", "", "", "", "", f'=IF({c_total}{profit_row}="","",{c_total}{profit_row}/{c_total}{cogs_row})'])
    return rows


def push_to_gsheet(spec: dict[str, Any], cogs: dict[str, Any]) -> bool:
    start_col, end_col, start_row = find_next_sheet_row(spec["kategori"])
    block = build_sheet_block(spec, cogs, start_col, start_row)
    end_row = start_row + len(block) - 1
    target_range = f"'Menu & Recipe'!{start_col}{start_row}:{end_col}{end_row}"

    ops = [{"op": "write", "range": target_range, "data": block}]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(ops, tf, ensure_ascii=False, indent=2)
        ops_path = Path(tf.name)
    try:
        res = run_cmd(["gsheets", "mutate", "batch", SHEET_ID, "-f", str(ops_path)])
        if res.returncode != 0:
            print(f"❌ Gagal tulis ke Google Sheet ({target_range}): {res.stderr.strip()}", file=sys.stderr)
            return False
        print(f"✅ Blok COGS ditulis ke Google Sheet ({target_range}): {SHEET_URL}")
        return True
    finally:
        ops_path.unlink(missing_ok=True)


def print_summary(spec: dict[str, Any], cogs: dict[str, Any], out_pdf: Path | None, is_push: bool) -> None:
    mode_lbl = "LIVE PUSH" if is_push else "DRY-RUN PREVIEW (tambah --push untuk tulis ke Doc & Sheet)"
    print(f"\n{'='*64}")
    print(f"HIGROUND PUBLISH MENU — {mode_lbl}")
    print(f"{'='*64}")
    print(f"Menu        : {spec['nama']} ({spec['kategori'].upper()})")
    print(f"Penyimpanan : {spec['penyimpanan']} | Daya Tahan: {spec['daya_tahan']}")
    print(f"Ingredients : {len(cogs['rows'])} item | Instructions: {len(spec['instructions'])} langkah")
    print("-" * 64)
    print(f"{'No':<3} {'Bahan':<28} {'Qty':<10} {'Total':>12}  Sumber")
    print("-" * 64)
    for i, r in enumerate(cogs["rows"], 1):
        qty_s = f"{r['qty']:g} {r['unit']}" if r["qty"] else "-"
        tot_s = fmt_rp(r["total_cost"]) if r["unit_cost"] is not None else "estimasi"
        print(f"{i:<3} {r['item'][:28]:<28} {qty_s:<10} {tot_s:>12}  {r['source']}")
    print("-" * 64)
    print(f"Grand Total COGS : {fmt_rp(cogs['total_cogs'])}{' (ada estimasi)' if cogs['has_estimated'] else ''}")
    if cogs["harga_jual"]:
        print(f"Harga Jual       : {fmt_rp(cogs['harga_jual'])}")
        print(f"Profit           : {fmt_rp(cogs['profit'])} (Food Cost {cogs['food_cost_pct']:.1f}% | Margin/COGS {cogs['profit_pct']:.0f}%)")
    else:
        for pct in (25, 30, 35):
            if cogs["total_cogs"] > 0:
                sugg = round((cogs["total_cogs"] / (pct / 100)) / 1000) * 1000
                print(f"Saran Harga ({pct}% FC): {fmt_rp(sugg)}")

    if cogs["warnings"]:
        print("\n⚠️  GOTCHA / PERINGATAN:")
        for w in cogs["warnings"]:
            print(f"  - {w}")

    if cogs["new_items"]:
        print("\n🛒 SHOPPING LIST BAHAN [BARU] (belum ada di Harga Bahan Baku):")
        for ni in cogs["new_items"]:
            q = f"{ni['qty']:g} {ni['unit']}" if ni["qty"] else ""
            c = fmt_rp(ni["est_cost"]) if ni["est_cost"] is not None else "cek harga"
            print(f"  - [BARU] {ni['item']} ({q}) — est. {c}")

    if out_pdf and out_pdf.exists():
        try:
            rel_pdf = out_pdf.relative_to(REPO_ROOT)
        except ValueError:
            rel_pdf = out_pdf
        print(f"\n📄 SOP PDF siap print: {rel_pdf}")
    print("")


def main() -> int:
    parser = argparse.ArgumentParser(description="Higround One-Command Publish Menu")
    parser.add_argument("input", help="Path ke file resep (.json atau .md)")
    parser.add_argument("--kategori", choices=["minuman", "makanan"], help="Override kategori (minuman/makanan)")
    parser.add_argument("--harga-jual", type=float, help="Override harga jual (Rupiah)")
    parser.add_argument("--image", help="Path foto/mockup menu untuk dimasukkan ke PDF SOP")
    parser.add_argument("--out-pdf", help="Custom output path untuk PDF SOP")
    parser.add_argument("--hide-cost", action="store_true", help="Sembunyikan angka HPP di PDF (untuk tempel di dapur/bar)")
    parser.add_argument("--sync", action="store_true", help="Refresh Harga Bahan Baku dari Google Sheet sebelum hitung")
    parser.add_argument("--push", action="store_true", help="Tulis langsung ke Google Doc Recipe Book & Google Sheet Menu & Recipe")
    parser.add_argument("--no-pdf", action="store_true", help="Skip generate PDF SOP")
    parser.add_argument("--no-doc", action="store_true", help="Skip append ke Google Doc saat --push")
    parser.add_argument("--no-sheet", action="store_true", help="Skip tulis ke Google Sheet saat --push")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.is_absolute():
        input_path = REPO_ROOT / input_path
    if not input_path.exists():
        print(f"❌ File tidak ditemukan: {input_path}", file=sys.stderr)
        return 1

    if args.sync:
        sync_cogs_csv()

    db = load_bahan_db(COGS_CSV)
    spec = load_spec(input_path, args)
    if not spec["ingredients"]:
        print("❌ Tidak menemukan daftar Ingredients di file input.", file=sys.stderr)
        return 1

    cogs = enrich_cogs(spec, db)

    out_pdf = None
    if not args.no_pdf:
        out_pdf = Path(args.out_pdf) if args.out_pdf else (SOP_DIR / f"{slugify(spec['nama'])}-sop.pdf")
        if not out_pdf.is_absolute():
            out_pdf = REPO_ROOT / out_pdf
        render_sop_pdf(spec, cogs, out_pdf, hide_cost=args.hide_cost)

    print_summary(spec, cogs, out_pdf, is_push=args.push)

    if args.push:
        ok = True
        if not args.no_doc:
            ok = push_to_gdoc(spec, cogs) and ok
        if not args.no_sheet:
            ok = push_to_gsheet(spec, cogs) and ok
        return 0 if ok else 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
