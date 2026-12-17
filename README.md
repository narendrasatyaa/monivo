# Monivo — Monitor Everything

**Satu dashboard untuk memantau website, server, database, dan insiden.**

Platform monitoring terpusat berbasis **Python Django + Django Unfold + MySQL/MariaDB** untuk memantau website demo, aplikasi web, database, insiden gangguan, dan kondisi server hosting.

Dirancang khusus agar ringan, modular, aman, dan **100% kompatibel dengan shared hosting cPanel (Passenger WSGI + Cron Jobs)** tanpa ketergantungan Docker, Redis, Celery, atau daemon permanen.

---

## Fitur Utama

- **Operations Dashboard (Django Unfold + Chart.js)**:
  - Tema netral **Monochrome Charcoal Slate** (Light & Dark mode, tanpa dominasi warna ungu).
  - KPI live dari database aktual: total website, online/degraded/offline, overall uptime 24 jam, rata-rata response time, disk/memory/CPU/uptime server, dan status database.
  - Grafik **Chart.js** (tanpa CDN eksternal): *Website Uptime History*, *Response Time History*, *Availability Trends*, dan *Server Resource Utilization*.
  - Tabel *Monitored Websites*, *Recent Incidents*, *Recent Monitoring Activity*, dan *Host Runtime Diagnostics*.
- **Website Monitoring & History (`apps/websites`)**:
  - CRUD website (environment Production/Staging/Demo, kategori, interval, expected HTTP status, timeout, threshold degraded).
  - Engine HTTP & inspeksi kedaluwarsa sertifikat **SSL/TLS**.
  - Halaman detail per website lengkap dengan grafik respon & ketersediaan, serta histori berfilter (website, status, rentang tanggal).
- **Server Monitoring (`apps/servers`)**:
  - Koleksi metrik aman shared hosting (OS, Python, PHP, uptime, CPU load, RAM, disk capacity/available) dengan *graceful degradation* (`Unavailable` bila dibatasi hosting).
  - Arsitektur collector modular (`BaseServerCollector`) yang siap diperluas untuk multi-VPS di masa depan.
- **Database Monitoring (`apps/databases`)**:
  - Status koneksi, latency, engine/versi, ukuran database (`information_schema`), serta histori log error koneksi.
  - Kredensial **tidak pernah** disimpan dalam plaintext di database maupun ditampilkan di UI/log.
- **Incident Management (`apps/incidents`)**:
  - Pencatatan otomatis gangguan (`website_down`, `http_5xx`, `timeout`, `ssl_warning`, `db_failure`, `disk_warning`).
  - Mekanisme **deduplication** (`dedup_key`) untuk mencegah insiden ganda + **auto-resolve** saat layanan pulih.
- **Notification Center (`apps/notifications`)**:
  - Notifikasi internal (unread badge di sidebar, aksi mark as read/unread) untuk downtime, recovery, slow response, SSL expiring, disk full, dan DB error.
  - Arsitektur channel pluggable (`InternalNotificationChannel` aktif; siap mengaktifkan `TelegramNotificationChannel` & `EmailNotificationChannel` via `.env` + `Monitoring Configuration`).

---

## Keamanan

- Autentikasi wajib pada seluruh dashboard & halaman detail monitoring.
- Proteksi **SSRF & Open Proxy** pada [apps/core/security.py](apps/core/security.py): validasi skema `http`/`https`, blokir kredensial URL, blokir `localhost`/`.internal`, blokir seluruh IP private/loopback/link-local/metadata + validasi DNS ulang pada setiap hop redirect, serta *streaming response* agar RAM shared hosting tetap aman.
- Sanitasi pesan error untuk mencegah kebocoran path internal server atau token.
- Proteksi overlap Cron Job berbasis POSIX `fcntl.flock` ([apps/core/locking.py](apps/core/locking.py)).

---

## Quick Start (Development Lokal)

### Prasyarat
- Python 3.10+ (diuji pada Python 3.11)
- MySQL / MariaDB lokal

### Langkah Instalasi

```bash
# 1. Buat virtual environment & install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Buat database MySQL lokal
mysql -u root -e "CREATE DATABASE IF NOT EXISTS demohub_monitor CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

# 3. Salin konfigurasi environment
cp .env.example .env
# Edit .env dan isi DJANGO_SECRET_KEY (generate via: python -c "import secrets; print(secrets.token_urlsafe(50))")

# 4. Jalankan migrasi, inisialisasi role RBAC & kumpulkan static files
python manage.py migrate
python manage.py setup_roles
python manage.py collectstatic --noinput

# 5. Buat akun admin & jalankan server lokal
python manage.py createsuperuser
python manage.py runserver
```

Buka `http://127.0.0.1:8000/` dan login menggunakan akun superuser.

---

## Dokumentasi Management Commands (Cron Jobs & CLI)

Seluruh command berikut aman dijalankan manual melalui Terminal maupun dijadwalkan via **cPanel Cron Jobs** (dilengkapi error handling, logging, timeout, dan file-lock anti-overlap).

| Command | Fungsi | Opsi Umum | Jadwal Cron Disarankan |
| :--- | :--- | :--- | :--- |
| `python manage.py setup_roles` | Membuat/memperbarui 4 role RBAC default (`Owner`, `Operator (SRE)`, `Incident Responder`, `Viewer (Read-Only)`) secara idempotent. | — | Sekali saat setup / deploy |
| `python manage.py check_websites` | Mengecek ketersediaan HTTP & response time semua website aktif yang jatuh tempo sesuai `monitoring_interval`, memperbarui status, serta memicu/menyelesaikan insiden & notifikasi. | `--force` (abaikan interval), `--website-id <ID>` | Setiap 5 menit (`*/5 * * * *`) |
| `python manage.py check_ssl` | Memeriksa tanggal kedaluwarsa sertifikat SSL/TLS untuk seluruh website HTTPS aktif dan memicu peringatan bila mendekati `ssl_warning_days`. | `--website-id <ID>` | Harian (`0 3 * * *`) |
| `python manage.py collect_server_metrics` | Mengumpulkan metrik resource server (disk, RAM, CPU, uptime, OS, Python, PHP), menyimpan histori `ServerMetric`, dan memicu peringatan storage bila melebihi threshold. | `--server-id <ID>` | Setiap 15 menit (`*/15 * * * *`) |
| `python manage.py check_databases` | Menguji koneksi, latency, versi, dan ukuran database yang terdaftar serta mencatat histori ke `DatabaseCheckLog`. | `--db-id <ID>` | Setiap 15 menit (`*/15 * * * *`) |
| `python manage.py cleanup_monitoring_history` | Menghapus histori cek website, metrik server, log DB, dan notifikasi yang sudah dibaca melampaui `history_retention_days`. | `--days <N>` | Harian (`30 3 * * *`) |

---

## Role & Hak Akses (RBAC)

Jalankan `python manage.py setup_roles` untuk menyiapkan 4 role standar berbasis Django Groups & Permissions (cukup centang `Staff status` dan pilih group yang sesuai pada akun user):

| Role | Hak Akses |
| :--- | :--- |
| **Owner** | Akses penuh: Users, Groups, Monitoring Configuration, Websites, Servers, Databases, Incidents, Notifications. |
| **Operator (SRE)** | Kelola Websites & Servers, jalankan manual check, kelola Incidents & Notifications, lihat Databases & Config. |
| **Incident Responder** | Lihat seluruh telemetry & histori; acknowledge/resolve Incidents serta kelola status baca Notifications. |
| **Viewer (Read-Only)** | Akses baca saja untuk Dashboard, grafik website/server, histori cek, dan daftar insiden. |

---

## Menjalankan Unit & Integration Tests

```bash
.venv/bin/python manage.py test apps -v 2
```

---

## Deployment Produksi (cPanel)

Lihat panduan lengkap 10 langkah (termasuk Passenger WSGI, Cron Jobs, dan Backup/Restore MySQL) pada [docs/DEPLOYMENT_CPANEL.md](docs/DEPLOYMENT_CPANEL.md).
