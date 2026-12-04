# Konteks agent: R&D Higround

Baca file ini dulu sebelum ngerjain apa pun di repo ini.

## Siapa & apa
- **Higround Coffee & Burger**, Harapan Indah, Bekasi. Kafe specialty coffee + burger/comfort food, sering bikin event komunitas (running club, yoga, pottery, Sunday Market).
- **Andreas** pegang manajemen + R&D (menu baru, resep, HPP/COGS, SOP bar & dapur).
- Bahasa: jawab pakai **bahasa Indonesia santai (gue/lu)**, langsung ke poin.

## Brand tone (ringkas, detail di `rnd/brand-tone-dan-inspirasi.md`)
- Playful, warna berani (merah, oranye, kuning, biru), ilustrasi kartun.
- Ramah keluarga & anak, gampang jadi konten/event.
- Makanan: comfort food bold & meaty (burger, slider, fried chicken, baked rice keju + jamur).
- Minuman: specialty coffee, matcha, hojicha/cream cloud, iced drink fotogenik.
- Garnish: bisa dimakan, gampang dibuat, bentuk rapi yang dikenali (bunga, chip berdiri, meringue, cookie utuh). Lavash & crumble polos ditolak.
- Video/foto inspirasi = arah saja. **Jangan pernah bikin tiruan**; selalu ide orisinal Higround.

## Sumber data (urutan kepercayaan)
1. **Harga bahan asli / COGS** → Google Sheet "Menu Recipe and Cost":
   https://docs.google.com/spreadsheets/d/10aNmFO2U024cJA-F3kMWKJU8jaC69hfAhkq3n8FKguk/edit
   Snapshot CSV ada di `sumber-google/` (tab Harga Bahan Baku, Menu & Recipe, Summary Profit/Menu). Kalau butuh angka terbaru, cek Sheet-nya.
2. **Resep resmi dapur & bar** → Google Doc "Higround Recipe Book":
   https://docs.google.com/document/d/1AfkoTRkByOVDScAq70lsPuCerxgPPzH7lKmw4ML6U48/edit
   Snapshot: `sumber-google/recipe-book.md`.
3. `rnd/bahan-baku.md` → daftar bahan yang sudah ada di stok (tanpa harga). Boleh usul bahan baru, tandai **[BARU]** + perkiraan harga & tempat beli.
4. File R&D di `rnd/` → draft, trial, dan ide.

## Aturan kerja
- **Revisi resep: COGS per porsi jangan naik jauh.** Selalu kasih tabel HPP lama vs baru; geser budget antar komponen, jangan cuma nambah.
- Kalau harga diperkirakan (bukan dari Sheet), tulis jelas "estimasi".
- Gotcha Sheet: "Keju Red Cheddar" harganya per pack slice (Rp115rb / 84 pcs); saus dihitung pakai Keju Serbaguna (Rp59,6/g). Porsi di Sheet dan Recipe Book kadang beda (mis. Mushroom Baked Rice).
- "Biscuit Powder" di stok itu bubuk minuman manis yang leleh jadi karamel, bukan crumb. Untuk crumb pakai Regal/Saltine yang dihancurkan.
- Scarlett (OZA tea, hibiscus) asam: jangan dicampur susu langsung (pecah). Pakai cream cloud di atas.
- Format resep baru ikut struktur Recipe Book: nama resep sebagai heading, label "Ingredients:", "Instructions:", bahan dalam bullet "Item: 15ml", langkah bernomor.

## Struktur repo
Lihat `README.md`.
