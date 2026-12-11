# IDX Pulse — Sistem Analisis Teknikal Saham BEI (IDX)

Web dashboard interaktif untuk menganalisis pergerakan saham Indonesia (IDX / BEI) secara teknikal, dilengkapi integrasi **Hybrid TradingView**, grafik candlestick, deteksi Support & Resistance otomatis, sistem skoring sinyal, kalkulator lot & manajemen risiko, serta screener 20 emiten unggulan.

## Fitur Utama
- **Hybrid TradingView + Yahoo Finance**:
  - **TradingView Indonesia Scanner (`IDX:*`)**: mengambil harga terbaru, volume, RSI, MACD, **Rekomendasi Teknikal TradingView** (`Strong Buy` / `Buy` / `Neutral` / `Sell`), serta **PER, PBV, dan Market Cap**.
  - **Toggle Grafik Asli TradingView**: beralih 1 klik antara **Grafik Custom** (dengan Support/Resistance otomatis & RSI/MACD) dan **TradingView Chart Widget** (`IDX:BBCA`, dll.).
  - **Fallback Otomatis**: tetap berjalan dengan mode simulasi bila sedang offline.
- **Indikator Teknikal Lengkap**: EMA 20, SMA 50, SMA 200, Bollinger Bands, RSI (14), MACD (12, 26, 9), Stochastic (14, 3), ATR (14), dan Relative Volume (RVOL).
- **Manajemen Risiko & Kalkulator Lot BEI**: Stop Loss & Target Profit (TP1/TP2) berbasis ATR/Support + kalkulator lot (`1 Lot = 100 lembar`).
- **Screener 20 Emiten IDX**: filter sektor & sinyal, klik baris mana saja untuk langsung membuka grafik detailnya.

---

## Cara Deploy Online 24/7 Gratis (Render.com)

1. **Upload folder `idx-stock-analyzer` ke GitHub** (buat repository baru, bisa Public atau Private).
   ```powershell
   cd d:\Google\Antigravity\idx-stock-analyzer
   git init
   git add .
   git commit -m "Initial commit IDX Pulse"
   git branch -M main
   git remote add origin https://github.com/<username-anda>/idx-pulse.git
   git push -u origin main
   ```
2. **Deploy di Render.com** (Gratis, tanpa kartu kredit):
   - Buka [https://render.com](https://render.com) dan login dengan akun GitHub Anda.
   - Klik **New +** -> **Blueprint** (atau **Web Service**) lalu pilih repo `idx-pulse`.
   - Karena file `render.yaml` sudah tersedia, Render akan otomatis mengisi:
     - **Build Command**: `pip install -r requirements.txt`
     - **Start Command**: `python server.py --host 0.0.0.0 --port $PORT`
     - **Health Check Path**: `/api/health`
   - Klik **Deploy** dan tunggu ±1–2 menit. Anda akan mendapat link permanen seperti `https://idx-pulse-analyzer.onrender.com` yang bisa langsung dibagikan ke teman-teman!
3. **(Opsional) Agar Tidak "Sleep" di Paket Gratis Render**:
   - Paket gratis Render tertidur jika tidak ada pengunjung selama 15 menit (butuh ~20–30 detik saat dibuka lagi).
   - Supaya tetap aktif cepat 24/7, daftar gratis di [https://uptimerobot.com](https://uptimerobot.com) lalu tambahkan monitor **HTTP(s)** ke `https://<link-anda>.onrender.com/api/health` setiap 10 menit.

---

## Cara Menjalankan di Laptop (Lokal)
```powershell
cd d:\Google\Antigravity\idx-stock-analyzer
python server.py --port 8080
```
Lalu buka `http://127.0.0.1:8080`.

## Menjalankan Unit Test
```powershell
cd d:\Google\Antigravity\idx-stock-analyzer
python -m unittest test_engine.py -v
```

> **Disclaimer**: Sistem ini dibuat sebagai alat bantu analisis teknikal dan edukasi, bukan nasihat keuangan atau ajakan transaksi saham.
