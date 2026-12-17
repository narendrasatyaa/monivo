# Panduan Deployment cPanel — Monivo (Monitor Everything)

**Satu dashboard untuk memantau website, server, database, dan insiden.**

Target domain: **`monitor.example.com`**
Lingkungan: **Shared Hosting cPanel + Python Application Manager (Passenger WSGI) + MySQL/MariaDB + SSH Terminal + Cron Jobs**.

---

## Audit Environment Awal (Disarankan)

Sebelum memulai, masuk ke **SSH / cPanel Terminal** dan catat informasi server Anda:

```bash
uname -a
which python3 php mysql mysqldump
```

Pastikan versi Python yang tersedia di menu **Setup Python App** adalah **Python 3.10, 3.11, atau 3.12** (kompatibel dengan Django 5.2 LTS).

---

## 1. Membuat Python Virtual Environment (Setup Python App)

1. Upload source code project ke direktori di luar `public_html`, misalnya `/home/<cpanel_user>/demohub-monitor` (via `git clone` atau upload `.zip`).
   - Pastikan folder/file lokal berikut **tidak** ikut di-upload: `.venv/`, `.env`, `staticfiles/`, `logs/`, `tmp/`.
2. Buka menu **Setup Python App** di cPanel → klik **Create Application**:
   - **Python version**: pilih `3.11` (atau versi 3.10+ terbaru yang tersedia).
   - **Application root**: `demohub-monitor`
   - **Application URL**: `monitor.example.com`
   - **Application startup file**: `passenger_wsgi.py`
   - **Application Entry point**: `application`
3. Klik **Create**. cPanel akan membuat virtual environment dan menampilkan perintah aktivasi di bagian atas halaman, misalnya:
   ```bash
   source /home/<cpanel_user>/virtualenv/demohub-monitor/3.11/bin/activate
   ```

---

## 2. Menginstall Dependencies

Aktifkan virtual environment di SSH / cPanel Terminal, lalu install `requirements.txt`:

```bash
source /home/<cpanel_user>/virtualenv/demohub-monitor/3.11/bin/activate
cd /home/<cpanel_user>/demohub-monitor
pip install --upgrade pip
pip install -r requirements.txt
```

Seluruh dependency (`Django`, `django-unfold`, `PyMySQL`, `requests`, `django-environ`, `whitenoise`) adalah **pure Python**, sehingga tidak memerlukan kompilasi C/gcc di shared hosting.

---

## 3. Konfigurasi Environment Variables (`.env`)

Buat file `.env` di `/home/<cpanel_user>/demohub-monitor/.env` dan kunci izinnya:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Isi `/home/<cpanel_user>/demohub-monitor/.env`:

```env
DJANGO_SETTINGS_MODULE=config.settings.production
DJANGO_SECRET_KEY=<paste-secret-key-dari-perintah-di-atas>
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=monitor.example.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://monitor.example.com
MONITOR_ENVIRONMENT=Production

DB_NAME=<cpanel_user>_demohub_monitor
DB_USER=<cpanel_user>_monitor_user
DB_PASSWORD=<password-kuat-database>
DB_HOST=localhost
DB_PORT=3306
DB_CONN_MAX_AGE=0

MONITOR_ALLOW_PRIVATE_URLS=False
MONITOR_LOCK_DIR=tmp/locks

# Opsional — aktifkan jika ingin mengirim alert ke Telegram / Email
# TELEGRAM_BOT_TOKEN=
# TELEGRAM_CHAT_ID=
# MONITOR_ALERT_EMAILS=admin@example.com
```

Amankan permission file `.env`:
```bash
chmod 600 /home/<cpanel_user>/demohub-monitor/.env
```

---

## 4. Membuat Database MySQL / MariaDB

1. Buka menu **MySQL® Databases** (atau **Manage My Databases**) di cPanel.
2. Buat database baru (contoh: `<cpanel_user>_demohub_monitor`).
3. Buat database user baru dengan password kuat.
4. Tambahkan user tersebut ke database pada bagian **Add User To Database** dan centang **ALL PRIVILEGES**.
5. Pastikan `DB_NAME`, `DB_USER`, dan `DB_PASSWORD` di `.env` persis sama dengan yang dibuat.

---

## 5. Menjalankan Migrations & Membuat Akun Admin

Masih di dalam virtualenv aktif:

```bash
cd /home/<cpanel_user>/demohub-monitor
python manage.py check --deploy --settings=config.settings.production
python manage.py migrate --settings=config.settings.production
python manage.py createsuperuser --settings=config.settings.production
```

Jalankan inisialisasi awal server & database monitoring (opsional, otomatis mendaftarkan server hosting & DB utama):
```bash
python manage.py collect_server_metrics --settings=config.settings.production
python manage.py check_databases --settings=config.settings.production
```

---

## 6. Mengumpulkan Static Files

```bash
python manage.py collectstatic --noinput --settings=config.settings.production
```

Static files (Django Unfold CSS/JS, Chart.js, dan `custom.css`) otomatis disajikan terkompresi oleh **WhiteNoise** (`CompressedManifestStaticFilesStorage`) melalui Passenger WSGI tanpa perlu symlink manual ke `public_html`.

---

## 7. Konfigurasi Passenger WSGI

Pastikan file `/home/<cpanel_user>/demohub-monitor/passenger_wsgi.py` berisi entrypoint project (bukan template bawaan cPanel):

```python
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

from config.wsgi import application  # noqa: E402, F401
```

Restart aplikasi Passenger setelah setiap perubahan kode/konfigurasi:
```bash
mkdir -p /home/<cpanel_user>/demohub-monitor/tmp
touch /home/<cpanel_user>/demohub-monitor/tmp/restart.txt
```
Atau klik tombol **Restart** pada halaman **Setup Python App** cPanel.

---

## 8. Konfigurasi Domain / Subdomain & HTTPS

1. Pastikan DNS A-record / CNAME untuk `monitor.example.com` mengarah ke IP server cPanel.
2. Aktifkan SSL melalui **SSL/TLS Status** → **Run AutoSSL**.
3. Verifikasi dengan mengakses `https://monitor.example.com/`:
   - Redirect otomatis dari HTTP ke HTTPS.
   - Halaman `/` mengarah ke `/admin/login/`.
   - Setelah login, **Operations Dashboard** tampil lengkap dengan status MySQL dan metrik host aktual.

---

## 9. Konfigurasi Cron Jobs

Buka menu **Cron Jobs** di cPanel. Ganti `<cpanel_user>` dan `<py_ver>` (mis. `3.11`) sesuai path virtualenv Anda.

```cron
# 1. Website HTTP Monitoring — setiap 5 menit
*/5 * * * * /home/<cpanel_user>/virtualenv/demohub-monitor/<py_ver>/bin/python /home/<cpanel_user>/demohub-monitor/manage.py check_websites --settings=config.settings.production >> /home/<cpanel_user>/demohub-monitor/logs/cron.log 2>&1

# 2. Server Resource Metrics — setiap 15 menit
*/15 * * * * /home/<cpanel_user>/virtualenv/demohub-monitor/<py_ver>/bin/python /home/<cpanel_user>/demohub-monitor/manage.py collect_server_metrics --settings=config.settings.production >> /home/<cpanel_user>/demohub-monitor/logs/cron.log 2>&1

# 3. Database Connectivity Monitoring — setiap 15 menit
*/15 * * * * /home/<cpanel_user>/virtualenv/demohub-monitor/<py_ver>/bin/python /home/<cpanel_user>/demohub-monitor/manage.py check_databases --settings=config.settings.production >> /home/<cpanel_user>/demohub-monitor/logs/cron.log 2>&1

# 4. SSL Certificate Expiration Check — setiap hari pukul 03:00
0 3 * * * /home/<cpanel_user>/virtualenv/demohub-monitor/<py_ver>/bin/python /home/<cpanel_user>/demohub-monitor/manage.py check_ssl --settings=config.settings.production >> /home/<cpanel_user>/demohub-monitor/logs/cron.log 2>&1

# 5. Cleanup Histori Monitoring — setiap hari pukul 03:30
30 3 * * * /home/<cpanel_user>/virtualenv/demohub-monitor/<py_ver>/bin/python /home/<cpanel_user>/demohub-monitor/manage.py cleanup_monitoring_history --settings=config.settings.production >> /home/<cpanel_user>/demohub-monitor/logs/cron.log 2>&1
```

Setiap command telah dilengkapi `CronLock` (`fcntl.flock`), sehingga eksekusi yang tumpang tindih akan dilewati secara aman tanpa menduplikasi data.

---

## 10. Backup & Restore Database MySQL

### Backup Manual (via SSH Terminal)
```bash
mkdir -p /home/<cpanel_user>/backups
mysqldump -u <cpanel_user>_monitor_user -p <cpanel_user>_demohub_monitor \
  --single-transaction --routines --triggers \
  | gzip > /home/<cpanel_user>/backups/demohub_monitor_$(date +%F_%H%M).sql.gz
chmod 600 /home/<cpanel_user>/backups/demohub_monitor_*.sql.gz
```

*(Untuk backup terjadwal otomatis, simpan kredensial sementara hanya di `~/.my.cnf` ber-izin `chmod 600 ~/.my.cnf` agar password tidak tampil di daftar proses `ps` atau Cron command.)*

### Restore Database
```bash
gunzip < /home/<cpanel_user>/backups/demohub_monitor_YYYY-MM-DD_HHMM.sql.gz \
  | mysql -u <cpanel_user>_monitor_user -p <cpanel_user>_demohub_monitor
```

Setelah restore, jalankan migrasi ulang (jika ada pembaruan skema) dan restart Passenger:
```bash
python manage.py migrate --settings=config.settings.production
touch /home/<cpanel_user>/demohub-monitor/tmp/restart.txt
```
