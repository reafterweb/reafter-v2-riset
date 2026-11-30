import os
import re
from io import BytesIO
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Dashboard Analisa Pasar Shopee", layout="wide")

# --- Versi online: pilih folder data otomatis & (opsional) kunci password ---
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mobile_theme import force_light_on_mobile
force_light_on_mobile()  # Di HP: paksa mode terang
from data_path import resolve_data_folder
from auth_gate import require_password
require_password()
from data_path import default_finished_date
from kw_ui import (
    render_toolbar, render_toc, kw_table, blacklist_filter, blacklist_hidden,
    f_int, f_rp, f_pct, f_signed, f_dec, f_date, f_bool, f_pctv, f_cov,
)
from kw_search import build_keyword_index, make_signature
from kw_compare import render_keyword_compare

DATA_FOLDER = resolve_data_folder()
CACHE_VERSION = "v1"


def parse_file_date(filename):
    """Ambil tanggal dari pola nama file harian Shopee."""
    stem = os.path.splitext(filename)[0]
    patterns = [
        (r"(\d{2})[-_](\d{2})[-_](\d{4})", "%d-%m-%Y"),
        (r"(\d{4})[-_](\d{2})[-_](\d{2})", "%Y-%m-%d"),
        (r"(\d{4})(\d{2})(\d{2})", "%Y%m%d"),
    ]
    for pattern, fmt in patterns:
        m = re.search(pattern, stem)
        if m:
            try:
                return pd.to_datetime(m.group(0).replace("_", "-"), format=fmt).date()
            except Exception:
                pass
    return None


def read_csv_auto(path):
    with open(path, "rb") as f:
        raw = f.read()

    first_line = raw.decode("utf-8", errors="ignore").splitlines()[0].strip() if raw else ""
    stream = BytesIO(raw)

    if first_line.lower().startswith("sep="):
        sep = first_line.split("=", 1)[1].strip() or ";"
        return pd.read_csv(stream, sep=sep, skiprows=1)

    # Format Shopee yang umum: titik koma. Fallback ke koma.
    try:
        df = pd.read_csv(stream, sep=";")
        if len(df.columns) > 1:
            return df
    except Exception:
        pass

    stream.seek(0)
    return pd.read_csv(stream, sep=",")


def guess_column(keywords, columns):
    for col in columns:
        text = str(col).strip().lower()
        if any(k in text for k in keywords):
            return col
    return columns[0] if columns else None


def normalize_columns(df):
    out = df.copy()
    out.columns = out.columns.astype(str).str.strip().str.replace('"', '', regex=False)
    cols = list(out.columns)
    kw = guess_column(["keyword", "kata kunci", "nama"], cols)
    vol = guess_column(["volume pencarian", "volume", "search volume", "jumlah pencarian"], cols)
    bid = guess_column(["bid", "harga", "rekomendasi harga", "rekomendasi bid"], cols)
    if not kw or not vol:
        raise ValueError("Kolom Keyword dan Volume Pencarian tidak ditemukan.")

    out = out.rename(columns={kw: "Keyword", vol: "Volume"})
    if bid and bid in out.columns:
        out = out.rename(columns={bid: "Bid"})
    else:
        out["Bid"] = pd.NA

    out["Keyword"] = out["Keyword"].astype(str).str.replace('"', '', regex=False).str.strip().str.lower()
    out["Volume"] = pd.to_numeric(out["Volume"].astype(str).str.replace('"', '', regex=False).str.strip(), errors="coerce")
    out["Bid"] = pd.to_numeric(out["Bid"].astype(str).str.replace('"', '', regex=False).str.strip(), errors="coerce")
    out = out.replace({"Keyword": {"nan": ""}})
    out = out[(out["Keyword"] != "") & out["Volume"].notna()].copy()
    return out[["Keyword", "Volume", "Bid"]]


def list_history_files(folder):
    if not os.path.exists(folder):
        return []
    files = []
    for name in os.listdir(folder):
        if "shopee_keywords" not in name.lower() or not name.lower().endswith(".csv"):
            continue
        d = parse_file_date(name)
        if d is not None:
            path = os.path.join(folder, name)
            try:
                mtime = os.path.getmtime(path)
                size = os.path.getsize(path)
            except OSError:
                mtime = 0
                size = 0
            files.append((d, path, name, mtime, size))
    return sorted(files, key=lambda x: x[0])


@st.cache_data(show_spinner=False, ttl=900, max_entries=1)
def load_history(file_records, cache_version=CACHE_VERSION):
    if not file_records:
        return pd.DataFrame(), pd.DataFrame()

    snapshots = []
    catalog = []
    for d, path, name, _mtime, _size in file_records:
        try:
            raw = normalize_columns(read_csv_auto(path))
            if raw.empty:
                continue
            # Satu keyword dihitung satu kali per hari.
            daily = raw.groupby("Keyword", as_index=False).agg(
                Volume=("Volume", "max"),
                Bid=("Bid", "median"),
            )
            daily["Date"] = pd.to_datetime(d)
            daily["SourceFile"] = name
            snapshots.append(daily)
            catalog.append({
                "Date": pd.to_datetime(d),
                "File": name,
                "Rows": len(raw),
                "Keywords": daily["Keyword"].nunique(),
            })
        except Exception as exc:
            catalog.append({
                "Date": pd.to_datetime(d),
                "File": name,
                "Rows": 0,
                "Keywords": 0,
                "Error": str(exc),
            })

    history = pd.concat(snapshots, ignore_index=True) if snapshots else pd.DataFrame()
    if not history.empty:
        # Hemat RAM: semua baris dengan keyword yang sama berbagi satu objek string.
        _codes, _uniq = pd.factorize(history["Keyword"])
        history["Keyword"] = pd.Series(_uniq.take(_codes), index=history.index)
        history["SourceFile"] = history["SourceFile"].astype("category")  # hanya ~50 nama file unik
        del snapshots
    catalog_df = pd.DataFrame(catalog)
    try:  # kembalikan memori sisa pembacaan CSV ke sistem (penting di server RAM kecil)
        import gc
        gc.collect()
        import pyarrow as pa
        pa.default_memory_pool().release_unused()
    except Exception:
        pass
    return history, catalog_df


def period_dates(latest_date, period, custom_days=None):
    latest = pd.Timestamp(latest_date)
    if period == "Kustom":
        n = int(custom_days or 7)
        start = latest - pd.Timedelta(days=n - 1)
        prev_end = start - pd.Timedelta(days=1)
        prev_start = prev_end - pd.Timedelta(days=n - 1)
    elif period == "Mingguan":
        start = latest - pd.Timedelta(days=6)
        prev_start = latest - pd.Timedelta(days=13)
        prev_end = latest - pd.Timedelta(days=7)
    else:
        start = latest.replace(day=1)
        prev_end = start - pd.Timedelta(days=1)
        prev_start = prev_end.replace(day=1)
    return start, latest, prev_start, prev_end


def aggregate_period(history, start, end):
    mask = (history["Date"] >= pd.Timestamp(start)) & (history["Date"] <= pd.Timestamp(end))
    p = history.loc[mask].copy()
    if p.empty:
        return pd.DataFrame()
    days = int(p["Date"].dt.date.nunique())
    agg = p.groupby("Keyword", as_index=False).agg(
        ActiveDays=("Date", "nunique"),
        AvgVolume=("Volume", "mean"),
        MaxVolume=("Volume", "max"),
        MinVolume=("Volume", "min"),
        AvgBid=("Bid", "mean"),
        FirstInPeriod=("Date", "min"),
        LastInPeriod=("Date", "max"),
    )
    agg["Coverage"] = agg["ActiveDays"] / max(days, 1)
    return agg



def classify_oceans(history, max_blue_bid=500, min_blue_vol=1000):
    """Klasifikasi harian memakai logika yang sama dengan tab utama.

    Red Ocean:
      Volume >= median Volume harian DAN Bid < median Bid harian
    Blue Ocean:
      Bid <= max_blue_bid DAN Volume >= min_blue_vol

    Penting: median dihitung ulang untuk setiap snapshot/tanggal, persis
    seperti ketika satu file diproses pada tab utama.
    """
    if history.empty:
        return pd.DataFrame()

    rows = []
    for day, day_df in history.groupby("Date", sort=True):
        # Sama seperti tab utama: baris tanpa Volume/Bid dibuang sebelum
        # median dihitung, lalu baru klasifikasi Red/Blue dilakukan.
        day_df = day_df.dropna(subset=["Volume", "Bid"]).copy()
        if day_df.empty:
            continue
        median_vol = day_df["Volume"].median()
        median_bid = day_df["Bid"].median()

        day_df["Skor Efisiensi"] = (day_df["Volume"] / day_df["Bid"]).round(2)
        red = day_df[
            (day_df["Volume"] >= median_vol) &
            (day_df["Bid"] < median_bid)
        ].copy()
        red["Ocean"] = "Red Ocean"

        blue = day_df[
            (day_df["Bid"] <= max_blue_bid) &
            (day_df["Volume"] >= min_blue_vol)
        ].copy()
        blue["Ocean"] = "Blue Ocean"

        for frame in (red, blue):
            if not frame.empty:
                frame["Date"] = pd.Timestamp(day)
                rows.append(frame[["Date", "Keyword", "Volume", "Bid", "Skor Efisiensi", "Ocean"]])

    if not rows:
        return pd.DataFrame(columns=["Date", "Keyword", "Volume", "Bid", "Skor Efisiensi", "Ocean"])
    return pd.concat(rows, ignore_index=True)


def ocean_latest_and_newest(ocean_history, period_start, period_end, ocean_name, row_filter=None):
    """Ambil daftar teratas pada snapshot terbaru dan keyword yang baru masuk kategori."""
    if ocean_history.empty:
        return pd.DataFrame(), pd.DataFrame()

    current = ocean_history[
        (ocean_history["Date"] >= pd.Timestamp(period_start)) &
        (ocean_history["Date"] <= pd.Timestamp(period_end)) &
        (ocean_history["Ocean"] == ocean_name)
    ].copy()
    if current.empty:
        return pd.DataFrame(), pd.DataFrame()

    latest_date = current["Date"].max()
    latest = current[current["Date"] == latest_date].copy()
    # Satu keyword satu baris pada snapshot terbaru.
    latest = latest.sort_values(["Skor Efisiensi", "Volume"], ascending=[False, False])
    latest = latest.drop_duplicates("Keyword", keep="first")
    if row_filter is not None:
        # Dipakai untuk blacklist: dibuang SEBELUM diambil 25 teratas agar daftar tetap penuh.
        latest = row_filter(latest)

    before = ocean_history[
        (ocean_history["Date"] < latest_date) &
        (ocean_history["Ocean"] == ocean_name)
    ]["Keyword"].dropna().unique()
    before_set = set(before)

    newest = latest[~latest["Keyword"].isin(before_set)].copy()
    newest = newest.sort_values(["Skor Efisiensi", "Volume"], ascending=[False, False])
    return latest.head(25), newest.head(25)


def compare_periods(history, start, end, prev_start, prev_end):
    cur = aggregate_period(history, start, end)
    prev = aggregate_period(history, prev_start, prev_end)
    if cur.empty:
        return cur
    result = cur.copy()
    if prev.empty:
        result["PrevAvgVolume"] = pd.NA
        result["ChangePct"] = pd.NA
        result["PrevActiveDays"] = 0
        return result
    keep = prev[["Keyword", "AvgVolume", "ActiveDays"]].rename(columns={
        "AvgVolume": "PrevAvgVolume",
        "ActiveDays": "PrevActiveDays",
    })
    result = result.merge(keep, on="Keyword", how="left")
    result["ChangePct"] = ((result["AvgVolume"] - result["PrevAvgVolume"]) / result["PrevAvgVolume"] * 100).replace([float("inf"), -float("inf")], pd.NA)
    return result


def first_seen_catalog(history):
    return history.groupby("Keyword", as_index=False)["Date"].min().rename(columns={"Date": "FirstSeen"})


def returning_keywords(history, start, end):
    current = history[(history["Date"] >= pd.Timestamp(start)) & (history["Date"] <= pd.Timestamp(end))]
    if current.empty:
        return pd.DataFrame()

    # Hitung jarak antar snapshot yang benar-benar tersedia.
    # Ini menghindari salah menganggap tanggal tanpa file sebagai keyword hilang.
    observed = pd.DataFrame({"Date": sorted(history["Date"].drop_duplicates())})
    observed["DateIndex"] = range(len(observed))
    indexed = history.merge(observed, on="Date", how="left")

    current_first = (
        indexed[indexed["Date"].between(pd.Timestamp(start), pd.Timestamp(end), inclusive="both")]
        .groupby("Keyword", as_index=False)
        .agg(KembaliTanggal=("Date", "min"), CurrentIndex=("DateIndex", "min"))
    )
    before_last = (
        indexed[indexed["Date"] < pd.Timestamp(start)]
        .groupby("Keyword", as_index=False)
        .agg(TerakhirSebelumnya=("Date", "max"), PreviousIndex=("DateIndex", "max"))
    )

    if current_first.empty or before_last.empty:
        return pd.DataFrame()

    result = current_first.merge(before_last, on="Keyword", how="inner")
    result["HariHilang"] = result["CurrentIndex"] - result["PreviousIndex"] - 1
    result = result[result["HariHilang"] >= 1].copy()
    return result[["Keyword", "KembaliTanggal", "TerakhirSebelumnya", "HariHilang"]]


def fmt_int(v):
    if pd.isna(v):
        return "-"
    return f"{int(round(v)):,}".replace(",", ".")


def fmt_pct(v):
    if pd.isna(v):
        return "-"
    return f"{v:+.1f}%"


def show_table(df, columns, labels=None, max_rows=30):
    data = df.head(max_rows).copy()
    labels = labels or {}
    data = data.rename(columns=labels)
    st.dataframe(data[labels.values() if labels else columns], use_container_width=True, hide_index=True)


st.markdown(
    """
    <style>
        .block-container { padding-top: 1rem; }
        .block-container h2 { padding-top: .45rem !important; }
        .kw-head { display: flex; flex-wrap: wrap; align-items: center; gap: .25rem .6rem;
                   margin: 0 0 .1rem 0; padding-bottom: .3rem;
                   border-bottom: 1px solid rgba(128,128,128,.30); }
        .kw-head-title { font-size: 1.1rem; font-weight: 750; line-height: 1.2; margin-right: .2rem; }
        .kw-chip { font-size: .72rem; line-height: 1.2; padding: .14rem .5rem; border-radius: 999px;
                   background: rgba(128,128,128,.14); white-space: nowrap; }
        .kw-chip b { font-weight: 700; }
        /* Sidebar dipadatkan supaya semua pengaturan muat tanpa scroll */
        section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { padding: .3rem 1rem .8rem 1rem !important; }
        section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: .45rem !important; }
        section[data-testid="stSidebar"] hr { margin: .3rem 0 !important; }
        section[data-testid="stSidebar"] h2 { font-size: 1.05rem !important; padding: .1rem 0 !important; }
        section[data-testid="stSidebar"] h3 { font-size: .95rem !important; padding: .1rem 0 !important; }
        section[data-testid="stSidebar"] label p { font-size: .85rem !important; }
        div[data-testid="stMetric"] { padding: .15rem 0 !important; }
        div[data-testid="stMetricValue"] { font-size: 1.65rem !important; }
        div[data-testid="stMetricLabel"] { font-size: .8rem !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

if not os.path.exists(DATA_FOLDER):
    st.error(f"Folder data tidak ditemukan:\n\n`{DATA_FOLDER}`")
    st.stop()

file_records = list_history_files(DATA_FOLDER)
history, catalog = load_history(tuple(file_records))
if history.empty:
    st.warning("Belum ada file `shopee_keywords*.csv` yang memiliki tanggal valid pada nama file di folder tersebut.")
    st.stop()

history["Date"] = pd.to_datetime(history["Date"])
latest = history["Date"].max()
earlier = history["Date"].min()

_toc_slot = st.sidebar.container()  # diisi di bawah (setelah periode diketahui) - tampil DI ATAS Pengaturan Analisa
st.sidebar.header("⚙️ Pengaturan Analisa")
period = st.sidebar.radio("Periode utama", ["Mingguan", "Bulanan", "Kustom"], horizontal=True)
custom_days = st.sidebar.slider(
    "Rentang hari (aktif jika Kustom)", min_value=1, max_value=90, value=7,
    disabled=(period != "Kustom"),
    help="Pilih Kustom pada 'Periode utama', lalu atur jumlah hari 1-90. "
         "Pembanding = rentang hari yang sama persis sebelumnya.",
)
period_label = f"{custom_days} Hari" if period == "Kustom" else period
start, end, prev_start, prev_end = period_dates(latest, period, custom_days)

with _toc_slot:
    render_toc(
        [
            ("🔵 Blue Ocean", "blue ocean"),
            ("🔴 Red Ocean", "red ocean"),
            (f"📊 Ringkasan {period_label}", "ringkasan"),
            ("💡 Kandidat Peluang", "kandidat peluang"),
            ("🚀 Naik", "keyword yang sedang naik"),
            ("📉 Turun", "keyword yang sedang turun"),
            ("🔄 Kembali Muncul", "keyword yang kembali muncul"),
            ("🔬 Riwayat Satu Keyword", "lihat riwayat satu keyword"),
        ],
        mode="side",
        key="toc_dash",
    )

available_dates = sorted(history["Date"].dt.date.unique())
# Default: data terbaru yang sudah selesai (bukan hari ini, karena hari ini masih diproses).
selected_end = st.sidebar.date_input("Tanggal akhir analisa", value=default_finished_date(available_dates), min_value=available_dates[0], max_value=latest.date())
start, end, prev_start, prev_end = period_dates(pd.Timestamp(selected_end), period, custom_days)

if start < pd.Timestamp(earlier):
    st.info("Riwayat sebelumnya belum cukup untuk membentuk perbandingan penuh, sehingga beberapa metrik tren akan kosong.")

if period == "Mingguan":
    _ma_max, _ma_def = 7, 2
elif period == "Bulanan":
    _ma_max, _ma_def = 31, 5
else:
    _ma_max, _ma_def = custom_days, min(custom_days, max(1, round(custom_days * 0.3)))
if _ma_max >= 2:
    min_active = st.sidebar.slider("Minimal kemunculan dalam periode", min_value=1, max_value=_ma_max, value=_ma_def)
else:
    min_active = 1

# Filter Keyword — mengikuti perilaku filter pada tab App utama.
# Filter hanya mempengaruhi keyword yang ditampilkan; seluruh perhitungan
# periode dan klasifikasi Red/Blue tetap dilakukan pada data asli.
st.sidebar.markdown("---")
st.sidebar.subheader("🔎 Filter Keyword")
filter_keyword = st.sidebar.text_input(
    "Cari kata dalam keyword:",
    value="",
    placeholder="Contoh: kaos",
    help=(
        "Hanya keyword yang mengandung kata yang Anda masukkan "
        "yang akan ditampilkan."
    ),
)

exclude_keyword = st.sidebar.text_input(
    "🚫 Kata yang dikecualikan:",
    value="",
    placeholder="Contoh: kaki, anak, wanita",
    help=(
        "Masukkan satu atau beberapa kata yang tidak ingin dianalisa/ditampilkan. "
        "Pisahkan dengan koma. Contoh filter 'kaos' + pengecualian 'kaki' "
        "akan menyembunyikan 'kaos kaki'."
    ),
)


def _split_exclude_terms(value):
    return [term.strip().lower() for term in str(value).split(",") if term.strip()]


def apply_keyword_filter(frame):
    if frame is None or frame.empty:
        return frame

    result = frame.copy()

    # Filter utama: keyword harus mengandung kata yang dicari.
    if filter_keyword.strip():
        result = result[result["Keyword"].astype(str).str.contains(
            filter_keyword.strip(), case=False, na=False, regex=False
        )].copy()

    # Pengecualian: keyword yang mengandung salah satu kata dikecualikan.
    exclude_terms = _split_exclude_terms(exclude_keyword)
    if exclude_terms and not result.empty:
        text_series = result["Keyword"].astype(str)
        excluded_mask = pd.Series(False, index=result.index)
        for term in exclude_terms:
            excluded_mask |= text_series.str.contains(term, case=False, na=False, regex=False)
        result = result.loc[~excluded_mask].copy()

    # Blacklist (disembunyikan kecuali saklar "Ikutkan blacklist" aktif).
    result = blacklist_filter(result)

    return result


period_df = aggregate_period(history, start, end)
comparison = compare_periods(history, start, end, prev_start, prev_end)
first_seen = first_seen_catalog(history)
comparison = comparison.merge(first_seen, on="Keyword", how="left") if not comparison.empty else comparison

# ============================= HEADER RINGKAS =============================
st.markdown(
    f"""
    <div class="kw-head">
        <span class="kw-head-title">📈 Dashboard Analisa Pasar Shopee</span>
        <span class="kw-chip">Hari tersimpan <b>{history['Date'].dt.date.nunique()}</b></span>
        <span class="kw-chip">Keyword unik <b>{f"{history['Keyword'].nunique():,}".replace(",", ".")}</b></span>
        <span class="kw-chip">Data awal <b>{earlier.strftime("%d-%m-%Y")}</b></span>
        <span class="kw-chip">Data baru <b>{latest.strftime("%d-%m-%Y")}</b></span>
    </div>
    """,
    unsafe_allow_html=True,
)
render_toolbar()

if period_df.empty:
    st.warning("Belum ada data pada periode yang dipilih.")
    st.stop()

period_df = period_df[period_df["ActiveDays"] >= min_active].copy()
# ============================= RED / BLUE OCEAN =============================

# Gunakan batas Blue Ocean yang sama dengan tab utama bila tersedia di session.
# Default tetap sama dengan nilai tab utama.
max_blue_bid = st.session_state.get("max_blue_bid", 500)
min_blue_vol = st.session_state.get("min_blue_vol", 1000)

# Klasifikasi dilakukan per snapshot harian menggunakan logika final tab utama.
ocean_history = classify_oceans(history, max_blue_bid=max_blue_bid, min_blue_vol=min_blue_vol)

red_top, red_new = ocean_latest_and_newest(ocean_history, start, end, "Red Ocean", row_filter=blacklist_filter)
blue_top, blue_new = ocean_latest_and_newest(ocean_history, start, end, "Blue Ocean", row_filter=blacklist_filter)

# Filter hanya pada hasil yang ditampilkan; logika klasifikasi tidak disentuh.
red_top = apply_keyword_filter(red_top)
red_new = apply_keyword_filter(red_new)
blue_top = apply_keyword_filter(blue_top)
blue_new = apply_keyword_filter(blue_new)


def render_ocean_table(frame, empty_message, key):
    if frame.empty:
        st.info(empty_message)
        return
    kw_table(
        frame,
        [("Volume", "Volume", f_int, "num"), ("Bid", "Bid", f_rp, "num"), ("Skor Efisiensi", "Skor Efisiensi", f_dec(2), "num")],
        key,
    )


st.subheader("🔵 Blue Ocean")
blue_col1, blue_col2 = st.columns(2)
with blue_col1:
    st.markdown("### 🔝 Keyword Blue Ocean Teratas")
    st.caption("Snapshot terbaru dalam periode, mengikuti batas dan skor tab utama.")
    render_ocean_table(blue_top, "Belum ada keyword Blue Ocean pada periode ini.", "blue_top")
with blue_col2:
    st.markdown("### 🆕 Keyword Blue Ocean Terbaru")
    st.caption("Keyword yang baru masuk kategori Blue Ocean pada snapshot terbaru.")
    render_ocean_table(blue_new, "Tidak ada keyword Blue Ocean baru pada snapshot terbaru.", "blue_new")

st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)

st.subheader("🔴 Red Ocean")
red_col1, red_col2 = st.columns(2)
with red_col1:
    st.markdown("### 🔝 Keyword Red Ocean Teratas")
    st.caption("Snapshot terbaru dalam periode, diurutkan dengan skor efisiensi seperti tab utama.")
    render_ocean_table(red_top, "Belum ada keyword Red Ocean pada periode ini.", "red_top")
with red_col2:
    st.markdown("### 🆕 Keyword Red Ocean Terbaru")
    st.caption("Keyword yang baru masuk kategori Red Ocean pada snapshot terbaru.")
    render_ocean_table(red_new, "Tidak ada keyword Red Ocean baru pada snapshot terbaru.", "red_new")

# ============================= TREN =============================
st.markdown("---")
st.subheader(f"📊 Ringkasan {period_label}")

trend_col1, trend_col2 = st.columns(2)
with trend_col1:
    st.markdown("### 🔎 Keyword Teratas / Konsisten")
    top_consistent = period_df.sort_values(["Coverage", "AvgVolume"], ascending=[False, False]).copy()
    top_consistent = apply_keyword_filter(top_consistent)
    top_consistent["Konsistensi"] = top_consistent["Coverage"] * 100
    kw_table(
        top_consistent.head(25),
        [("ActiveDays", "Hari Aktif", f_int, "num"), ("Konsistensi", "Konsistensi %", f_pctv, "num"),
         ("AvgVolume", "Rata-rata Volume", f_int, "num"), ("MaxVolume", "Volume Maks", f_int, "num")],
        "konsisten",
    )

with trend_col2:
    st.markdown("### 🆕 Keyword Baru")
    new_df = period_df[period_df["FirstInPeriod"] == period_df["FirstInPeriod"]].copy()
    new_df = new_df[new_df["Keyword"].isin(first_seen.loc[first_seen["FirstSeen"] >= pd.Timestamp(start), "Keyword"])].copy()
    new_df = apply_keyword_filter(new_df)
    new_df = new_df.sort_values(["ActiveDays", "AvgVolume"], ascending=[False, False])
    kw_table(
        new_df.head(25),
        [("FirstInPeriod", "Mulai Terlihat", f_date, ""), ("ActiveDays", "Hari Aktif", f_int, "num"),
         ("AvgVolume", "Rata-rata Volume", f_int, "num")],
        "baru",
    )
# ============================= PELUANG =============================
st.markdown("---")
st.subheader("💡 Kandidat Peluang untuk Riset Produk")
st.caption("Ini adalah lapisan analisa tambahan. Tidak mengubah logika Red Ocean/Blue Ocean pada dashboard lama.")

op = comparison.copy()
if not op.empty:
    op = apply_keyword_filter(op)
    op["New"] = op["FirstSeen"] >= pd.Timestamp(start)
    op["ConsistencyScore"] = op["Coverage"].clip(0, 1) * 40
    op["GrowthScore"] = op["ChangePct"].fillna(0).clip(lower=0, upper=200) / 200 * 35
    op["FreshnessScore"] = op["New"].astype(int) * 25
    op["OpportunitySignal"] = op["ConsistencyScore"] + op["GrowthScore"] + op["FreshnessScore"]
    op = op[(op["ActiveDays"] >= min_active) & (op["AvgVolume"] > 0)].sort_values(["OpportunitySignal", "AvgVolume"], ascending=[False, False])

    kw_table(
        op.head(40),
        [("OpportunitySignal", "Sinyal Peluang", f_dec(1), "num"), ("New", "Baru", f_bool, ""),
         ("Coverage", "Konsistensi", f_cov, "num"), ("ChangePct", "Perubahan Volume", f_pct, "num"),
         ("AvgVolume", "Rata-rata Volume", f_int, "num"), ("AvgBid", "Rata-rata Bid", f_rp, "num")],
        "peluang", max_height=460,
    )
# ============================= NAIK / TURUN =============================
st.markdown("---")
up_col, down_col = st.columns(2)
with up_col:
    st.subheader("🚀 Keyword yang Sedang Naik")
    rising = comparison[(comparison["PrevActiveDays"].fillna(0) > 0) & comparison["ChangePct"].notna() & (comparison["ChangePct"] > 0)].copy()
    rising = apply_keyword_filter(rising)
    rising["Selisih"] = rising["AvgVolume"] - rising["PrevAvgVolume"]
    rising = rising.sort_values(["Selisih", "ChangePct"], ascending=[False, False]).head(30)
    if rising.empty:
        st.info("Belum ada perbandingan yang cukup untuk menampilkan keyword naik.")
    else:
        kw_table(
            rising,
            [("Selisih", "Selisih Volume", f_signed, "num"), ("ChangePct", "Perubahan Volume", f_pct, "num"),
             ("PrevAvgVolume", "Rata-rata Sebelumnya", f_int, "num"), ("AvgVolume", "Rata-rata Sekarang", f_int, "num"),
             ("ActiveDays", "Hari Aktif", f_int, "num")],
            "naik",
        )

with down_col:
    st.subheader("📉 Keyword yang Sedang Turun")
    falling = comparison[(comparison["PrevActiveDays"].fillna(0) > 0) & comparison["ChangePct"].notna() & (comparison["ChangePct"] < 0)].copy()
    falling = apply_keyword_filter(falling)
    falling["Selisih"] = falling["AvgVolume"] - falling["PrevAvgVolume"]
    falling = falling.sort_values(["Selisih", "ChangePct"], ascending=[True, True]).head(30)
    if falling.empty:
        st.info("Belum ada perbandingan yang cukup untuk menampilkan keyword turun.")
    else:
        kw_table(
            falling,
            [("Selisih", "Selisih Volume", f_signed, "num"), ("ChangePct", "Perubahan Volume", f_pct, "num"),
             ("PrevAvgVolume", "Rata-rata Sebelumnya", f_int, "num"), ("AvgVolume", "Rata-rata Sekarang", f_int, "num"),
             ("ActiveDays", "Hari Aktif", f_int, "num")],
            "turun",
        )
# ============================= KEMBALI =============================
returned = returning_keywords(history, start, end)
st.markdown("---")
st.subheader("🔄 Keyword yang Kembali Muncul")
if returned.empty:
    st.info("Belum ditemukan pola keyword yang sempat hilang lalu muncul kembali pada periode ini.")
else:
    returned_view = returned.merge(period_df[["Keyword", "AvgVolume", "ActiveDays"]], on="Keyword", how="left")
    returned_view = apply_keyword_filter(returned_view)
    returned_view = returned_view.sort_values(["HariHilang", "AvgVolume"], ascending=[False, False])
    kw_table(
        returned_view.head(30),
        [("KembaliTanggal", "Kembali Muncul", f_date, ""), ("TerakhirSebelumnya", "Terakhir Sebelumnya", f_date, ""),
         ("HariHilang", "Hari Hilang", f_int, "num"), ("AvgVolume", "Rata-rata Volume", f_int, "num"),
         ("ActiveDays", "Hari Aktif", f_int, "num")],
        "kembali",
    )
# ============================= DETAIL KEYWORD =============================
st.markdown("---")
st.subheader("🔬 Lihat Riwayat Satu Keyword")
# Indeks dibangun sekali (di-cache) -> pencarian & ambil riwayat keyword instan.
# Fitur: tambah beberapa keyword ke daftar analisa lalu bandingkan di satu grafik (lihat kw_compare.py).
_kw_index = build_keyword_index(history, make_signature(history))
render_keyword_compare(_kw_index, filter_keyword, blacklist_hidden, "dash")

# ============================= DATA HEALTH =============================
st.markdown("---")
with st.expander("🗂️ Status file riwayat"):
    st.dataframe(catalog.sort_values("Date", ascending=False), use_container_width=True, hide_index=True)
