# Higround R&D

Semua bahan R&D Higround Coffee & Burger: resep, trial, ide menu, referensi garnish, dan snapshot data COGS. Repo ini dibuka di **Google Antigravity** sebagai workspace. Konteks + aturan buat agent ada di [`AGENTS.md`](AGENTS.md).

## Struktur folder

```
AGENTS.md                 konteks brand + aturan kerja buat agent (baca dulu)
.agents/rules/            rule Antigravity (always on) yang nunjuk ke AGENTS.md
rnd/                      semua file R&D
  bahan-baku.md             daftar bahan di stok
  brand-tone-dan-inspirasi.md
  scarlett-tea-drinks.md    resep minuman Scarlett/hojicha cloud + HPP
  mint-choco-cloud.md, filling-chocomint*.md/.pdf
  mushroom-baked-rice.md/.pdf
  garnish-milk-shortbread-bunga.md
  supplier-infused-espresso-beans.md
  ide-harian/               ide R&D per tanggal (YYYY-MM-DD.md)
  referensi-garnish/        foto referensi garnish
sumber-google/            snapshot dari Google Drive (read-only, 4 Des 2026)
  recipe-book.md            Higround Recipe Book (Google Doc)
  cogs-harga-bahan-baku.csv harga bahan asli per gram
  cogs-menu-and-recipe.csv  COGS per sub-resep/menu
  cogs-summary-profit-menu.csv
dashboard/                export dashboard R&D (jadwal launch, menu, log trial)
  index.html                tampilan offline, buka langsung di browser
  data.json + *.csv         data mentah
  dashboard-original.html   kode asli artifact (cuma jalan di claude.ai)
```

## Sumber asli (yang live)
- Recipe Book: https://docs.google.com/document/d/1AfkoTRkByOVDScAq70lsPuCerxgPPzH7lKmw4ML6U48/edit
- Menu Recipe and Cost (harga & COGS): https://docs.google.com/spreadsheets/d/10aNmFO2U024cJA-F3kMWKJU8jaC69hfAhkq3n8FKguk/edit
- Dashboard R&D (claude.ai): https://claude.ai/artifact/9fEDJgrZg4TtwFBtL1m5eN

File di `sumber-google/` itu snapshot. Kalau Doc/Sheet di-update, export ulang biar agent baca angka terbaru.

## Yang gak ikut
Video inspirasi CleanShot (3 file, ±500 MB) gak dimasukin karena kegedean buat git. Ringkasannya sudah ada di `rnd/brand-tone-dan-inspirasi.md`.

## Konvensi
- Resep baru: `rnd/<nama-menu>.md` (huruf kecil, pakai tanda hubung). Sertakan HPP per porsi.
- Ide harian: `rnd/ide-harian/YYYY-MM-DD.md`.
- Commit kecil-kecil dengan pesan jelas, mis. `trial 2 nugget: garam turun 20%`.
