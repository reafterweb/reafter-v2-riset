"""Tentukan folder data CSV (V2).

Urutan:
1. Secret/variabel lingkungan `CSV_SOURCE` bila menunjuk folder yang ada (mis. folder keyword-csv Reafter V2 di PC ini).
2. Folder `data/` di dalam repo (diisi otomatis oleh Reafter V2 lewat Unggah CSV ke GitHub; dipakai di Streamlit Cloud).
Tidak ada jalur PC tertanam dan data V1 tidak pernah dibaca.
"""
import os

FOLDER_LABEL = "Buka dari folder data CSV"
REPO_DATA_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _csv_source():
    v = os.environ.get("CSV_SOURCE")
    if not v:
        try:
            import streamlit as st
            v = st.secrets.get("CSV_SOURCE")
        except Exception:
            v = None
    return str(v).strip() if v else ""


def resolve_data_folder():
    src = _csv_source()
    if src and os.path.isdir(src):
        return src
    return REPO_DATA_FOLDER


def default_finished_date(dates):
    """Tanggal data terbaru yang SUDAH selesai (bukan hari ini, zona WIB).

    Kemarin kalau ada; kalau tidak ada, tanggal terbaru sebelum hari ini; kalau semua
    file ternyata hari ini/ke depan, pakai yang paling baru saja.
    """
    from datetime import datetime, timedelta, timezone
    try:
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo("Asia/Jakarta")).date()
    except Exception:
        today = datetime.now(timezone(timedelta(hours=7))).date()
    dates = list(dates)
    done = [d for d in dates if d < today]
    return max(done) if done else max(dates)
