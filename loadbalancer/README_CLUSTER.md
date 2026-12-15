# ⚖️ OCR On-Premise Cluster & Load Balancer (100% Offline LAN)

Folder `loadbalancer/` ini **terpisah sepenuhnya dari aplikasi master** — tidak ada satu pun file di `app/`, `static/`, atau `start.bat` yang diubah!

## Arsitektur 2 Laptop
- **Laptop 1 (Master)**:
  - PostgreSQL (`:5432`) — pusat data tunggal untuk kedua laptop
  - OCR Worker #1 (`:8001`)
  - **Load Balancer (`:8000`)** — pintu masuk tunggal untuk user & performance test
- **Laptop 2 (Teman Anda / Worker #2)**:
  - OCR Worker #2 (`:8001`) yang terhubung ke PostgreSQL di Laptop 1

---

## Langkah Setup Cepat (5 Menit)

### 1. Di Laptop 1 (Master)
1. Cek IP LAN Laptop 1 (buka CMD → ketik `ipconfig`, misal hasilnya `192.168.1.101`).
2. Pastikan PostgreSQL menerima koneksi LAN:
   - Di `postgresql.conf`: `listen_addresses = '*'`
   - Di `pg_hba.conf`: tambahkan `host all all 192.168.1.0/24 scram-sha-256` (sesuaikan subnet Wi-Fi/LAN Anda), lalu restart service PostgreSQL.
3. Buka port Windows Firewall (Inbound TCP): **`8000`**, **`8001`**, dan **`5432`**.
4. Edit file `loadbalancer/workers.json` → isi IP Laptop 2 di bagian `laptop-2-teman` (mis. `http://192.168.1.102:8001`).
5. Matikan server tunggal lama (jika sedang jalan di port 8000), lalu jalankan **`loadbalancer/start_laptop1_master.bat`**.
6. Buka Dashboard Cluster: **http://localhost:8000/lb/dashboard** dan Portal User: **http://localhost:8000/user**.

### 2. Di Laptop 2 (Teman Anda)
1. Copy folder proyek `OCR Onpremise` ke Drive D Laptop 2.
2. Edit `loadbalancer/start_laptop2_worker.bat` → ubah `MASTER_IP=192.168.1.101` & password PostgreSQL sesuai Laptop 1.
3. Buka Firewall TCP port **`8001`** di Laptop 2.
4. Jalankan **`loadbalancer/start_laptop2_worker.bat`**.
5. Cek http://localhost:8000/lb/dashboard di Laptop 1 — dalam ≤ 5 detik status `laptop-2-teman` otomatis berubah menjadi **🟢 ONLINE**!

---

## Cara Menjalankan Performance / Load Test

Jalankan dari folder proyek di Laptop 1 (menggunakan `.venv` yang sudah ada):

```powershell
# Uji 8 request paralel (4 concurrent) ke Load Balancer
.\.venv\Scripts\python.exe loadbalancer\perf_test.py --target http://127.0.0.1:8000 --file "contoh_invoice.pdf" --requests 8 --concurrency 4
```

### Cara Bandingkan 1 Laptop vs 2 Laptop
1. **Baseline (1 Laptop)**: matikan `laptop-2-teman` (atau set `"enabled": false` di `workers.json`), jalankan `perf_test.py` → catat **Throughput (dok/menit)** & **Latency Avg / P95**.
2. **Cluster (2 Laptop)**: nyalakan `laptop-2-teman`, pastikan status **ONLINE** di `/lb/dashboard`, jalankan perintah `perf_test.py` yang sama → bandingkan hasilnya!
3. Setiap hasil tes otomatis disimpan ke `loadbalancer/results/perf_*.json`.
