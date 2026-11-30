# riset — Riset keyword (Streamlit) V2 (T-051)
Dashboard analisa keyword Shopee. Data = CSV keyword dari Reafter V2 (bukan data V1).

**Sumber data** (`data_path.py`): secret/variabel `CSV_SOURCE` (folder CSV di PC) bila ada, kalau tidak folder `data/` di repo. Di Streamlit Cloud: Reafter V2 mengunggah CSV ke repo GitHub V2 (Pengaturan > Unggah CSV ke GitHub), Streamlit membaca `data/`.
**Secret** (`config/riset.example.json`; isi di Streamlit Cloud > Secrets atau `.streamlit/secrets.toml`, jangan di berkas): `APP_PASSWORD` (kunci halaman, opsional), `CSV_SOURCE`, `GITHUB_TOKEN` + `GITHUB_REPO` (blacklist/daftar analisa permanen di branch `blacklist-data`; tanpa keduanya disimpan lokal, tanpa repo bawaan).

- `app.py` halaman utama: Skor Efisiensi = volume ÷ bid; Red Ocean = volume ≥ median dan bid < median; Blue Ocean = bid ≤ batas (bawaan Rp500) dan volume ≥ minimum (bawaan 1.000).
- `pages/01_Dashboard_Analisa.py` (PC), `pages/02_Mobile.py` (HP): keyword naik/turun/muncul kembali, riwayat per keyword.
- `kw_*.py`, `blacklist_store.py`, `components/`, `auth_gate.py`, `mobile_theme.py`: pencarian, daftar analisa, blacklist, tabel, kunci, tema.
- Lokal: `jalankan_app.bat` (di folder ini, tanpa jalur tertanam). `data/` hanya berisi contoh 40 baris.
