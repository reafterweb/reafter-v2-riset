import streamlit as st
import pandas as pd
import plotly.express as px
from io import BytesIO
import os  # Ditambahkan untuk membaca folder local Windows

# Set konfigurasi halaman aplikasi
st.set_page_config(page_title="Shopee Ads Keyword Analyzer", layout="wide")

# Di HP: paksa mode terang (di PC tidak berubah)
from mobile_theme import force_light_on_mobile, is_mobile_browser
force_light_on_mobile()

# --- Versi online: pilih folder data otomatis & (opsional) kunci password ---
from data_path import resolve_data_folder, FOLDER_LABEL
from auth_gate import require_password
require_password()
from data_path import default_finished_date


# Di HP: otomatis buka tab Mobile (hanya sekali per sesi, user tetap bebas pindah tab).
if not st.session_state.get("_mobile_redirect_done"):
    st.session_state["_mobile_redirect_done"] = True
    if is_mobile_browser():
        try:
            st.switch_page("pages/02_Mobile.py")
        except Exception:
            pass

st.title("🎯 Peta Strategi Keyword Shopee: Red vs Blue Ocean")

# ====================================================================
# BAGIAN SIDEBAR: INPUT & KONFIGURASI
# ====================================================================
st.sidebar.header("📁 Sumber Data Keyword")

# Pilihan metode input file dimasukkan ke sidebar
# Sedikit memperlebar sidebar agar kalender tanggal dan pilihan file lebih nyaman digunakan.
st.markdown(
    """
    <style>
        section[data-testid="stSidebar"] {
            width: 360px !important;
        }
        section[data-testid="stSidebar"] > div:first-child {
            width: 360px !important;
        }
    </style>
    """,
    unsafe_allow_html=True
)

sumber_data = st.sidebar.radio(
    "Pilih Metode Input:",
    [
        "Upload Manual (Drag & Drop)",
        FOLDER_LABEL,
        "Pilih Tanggal"
    ],
    index=2  # default: Pilih Tanggal -> data langsung tampil tanpa klik metode
)

df = None
data_loaded = False

if sumber_data == "Upload Manual (Drag & Drop)":
    uploaded_file = st.sidebar.file_uploader(
        "Drop file Excel atau CSV Anda di sini:",
        type=["xlsx", "csv"]
    )

    if uploaded_file is not None:
        if uploaded_file.name.endswith('.xlsx'):
            df = pd.read_excel(uploaded_file)
        else:
            file_bytes = uploaded_file.read()
            first_line = file_bytes.decode(
                'utf-8',
                errors='ignore'
            ).split('\n')[0].strip()

            file_stream = BytesIO(file_bytes)

            if first_line.startswith('sep='):
                detected_sep = first_line.split('=')[1]
                df = pd.read_csv(
                    file_stream,
                    sep=detected_sep,
                    skiprows=1
                )
            else:
                try:
                    df = pd.read_csv(file_stream, sep=';')

                    if len(df.columns) <= 1:
                        file_stream.seek(0)
                        df = pd.read_csv(file_stream, sep=',')
                except:
                    file_stream.seek(0)
                    df = pd.read_csv(file_stream)

        data_loaded = True

elif sumber_data == FOLDER_LABEL:
    # Membaca folder data CSV V2 (lihat data_path.resolve_data_folder)
    # Hanya mencari file csv dengan pola 'shopee_keywords'
    folder_path = resolve_data_folder()

    st.sidebar.markdown(
        f"Scanning folder: `{folder_path}`"
    )

    if os.path.exists(folder_path):
        try:
            all_files = os.listdir(folder_path)

            # Filter ketat:
            # Harus berakhiran .csv DAN harus mengandung kata 'shopee_keywords'
            matching_files = [
                f for f in all_files
                if "shopee_keywords" in f.lower()
                and f.lower().endswith('.csv')
            ]

            if matching_files:
                pilihan_file = st.sidebar.selectbox(
                    "Pilih File Shopee Keywords:",
                    matching_files
                )

                full_path = os.path.join(
                    folder_path,
                    pilihan_file
                )

                # Membaca file lokal terpilih
                # dengan penanganan separator Shopee
                with open(full_path, 'rb') as f:
                    file_bytes = f.read()

                first_line = file_bytes.decode(
                    'utf-8',
                    errors='ignore'
                ).split('\n')[0].strip()

                file_stream = BytesIO(file_bytes)

                if first_line.startswith('sep='):
                    detected_sep = first_line.split('=')[1]

                    df = pd.read_csv(
                        file_stream,
                        sep=detected_sep,
                        skiprows=1
                    )
                else:
                    try:
                        df = pd.read_csv(
                            file_stream,
                            sep=';'
                        )

                        if len(df.columns) <= 1:
                            file_stream.seek(0)
                            df = pd.read_csv(
                                file_stream,
                                sep=','
                            )
                    except:
                        file_stream.seek(0)
                        df = pd.read_csv(file_stream)

                data_loaded = True

            else:
                st.sidebar.warning(
                    "Tidak ditemukan file CSV berisi nama "
                    "'shopee_keywords' di folder data CSV"
                )

        except Exception as e:
            st.sidebar.error(
                f"Gagal membaca folder local: {e}"
            )

    else:
        st.sidebar.error(
            f"Folder `{folder_path}` tidak ditemukan di komputer ini. "
            "Pastikan drive D: Anda aktif."
        )

# ====================================================================
# INPUT KE-3: PILIH TANGGAL
# ====================================================================
else:
    folder_path = resolve_data_folder()

    if os.path.exists(folder_path):
        try:
            import re
            from datetime import date

            all_files = os.listdir(folder_path)
            matching_files = [
                f for f in all_files
                if "shopee_keywords" in f.lower()
                and f.lower().endswith('.csv')
            ]

            # Ambil tanggal DD-MM-YYYY dari nama file.
            files_by_date = {}
            date_pattern = re.compile(r"(?<!\d)(\d{2})[-_](\d{2})[-_](\d{4})(?!\d)")

            for filename in matching_files:
                match = date_pattern.search(filename)
                if not match:
                    continue

                try:
                    file_date = date(
                        int(match.group(3)),
                        int(match.group(2)),
                        int(match.group(1))
                    )
                except ValueError:
                    continue

                files_by_date.setdefault(file_date, []).append(filename)

            if files_by_date:
                tanggal_terbaru = max(files_by_date)
                tanggal_pilihan = st.sidebar.date_input(
                    "Pilih Tanggal Data:",
                    value=default_finished_date(files_by_date),
                    min_value=min(files_by_date),
                    max_value=max(files_by_date),
                    format="DD-MM-YYYY",
                    help="Pilih tanggal. Sistem otomatis memilih file Shopee Keywords terakhir masuk pada tanggal tersebut."
                )

                kandidat_file = files_by_date.get(tanggal_pilihan, [])

                if kandidat_file:
                    # Bila ada beberapa file pada tanggal yang sama,
                    # pilih yang waktu modifikasinya paling baru (= terakhir masuk/tersimpan).
                    pilihan_file = max(
                        kandidat_file,
                        key=lambda f: os.path.getmtime(os.path.join(folder_path, f))
                    )

                    full_path = os.path.join(folder_path, pilihan_file)

                    st.sidebar.success(
                        f"File otomatis: `{pilihan_file}`"
                    )

                    with open(full_path, 'rb') as f:
                        file_bytes = f.read()

                    first_line = file_bytes.decode(
                        'utf-8',
                        errors='ignore'
                    ).split('\n')[0].strip()

                    file_stream = BytesIO(file_bytes)

                    if first_line.startswith('sep='):
                        detected_sep = first_line.split('=')[1]
                        df = pd.read_csv(
                            file_stream,
                            sep=detected_sep,
                            skiprows=1
                        )
                    else:
                        try:
                            df = pd.read_csv(
                                file_stream,
                                sep=';'
                            )

                            if len(df.columns) <= 1:
                                file_stream.seek(0)
                                df = pd.read_csv(
                                    file_stream,
                                    sep=','
                                )
                        except:
                            file_stream.seek(0)
                            df = pd.read_csv(file_stream)

                    data_loaded = True
                else:
                    st.sidebar.warning(
                        f"Tidak ada file `shopee_keywords` pada tanggal {tanggal_pilihan.strftime('%d-%m-%Y')}."
                    )
            else:
                st.sidebar.warning(
                    "Tidak ditemukan file CSV `shopee_keywords` dengan tanggal pada nama file."
                )

        except Exception as e:
            st.sidebar.error(
                f"Gagal membaca folder local: {e}"
            )
    else:
        st.sidebar.error(
            f"Folder `{folder_path}` tidak ditemukan di komputer ini. "
            "Pastikan drive D: Anda aktif."
        )


# ====================================================================
# FUNGSI UNTUK MENAMPILKAN TABEL
# ====================================================================
def tampilkan_tabel_cantik(
    df_tabel,
    nama_kolom_kw,
    nama_kolom_vol,
    nama_kolom_bid,
    ada_efisiensi=False
):
    kolom = [
        nama_kolom_kw,
        nama_kolom_vol,
        nama_kolom_bid
    ]

    if ada_efisiensi:
        kolom.append('Skor Efisiensi')

    df_display = df_tabel[kolom].copy()

    # Format penamaan kolom di tabel agar rapi
    rename_dict = {
        nama_kolom_kw: "Kata Kunci (Keyword)",
        nama_kolom_vol: "Volume Pencarian",
        nama_kolom_bid: "Harga Bid Rekomendasi"
    }

    df_display = df_display.rename(
        columns=rename_dict
    )

    # Format angka ribuan dengan titik
    # agar mudah dibaca
    df_display['Volume Pencarian'] = (
        df_display['Volume Pencarian']
        .apply(
            lambda x: f"{int(x):,}".replace(',', '.')
        )
    )

    df_display['Harga Bid Rekomendasi'] = (
        df_display['Harga Bid Rekomendasi']
        .apply(
            lambda x: f"Rp {int(x):,}".replace(',', '.')
        )
    )

    if ada_efisiensi:
        df_display['Skor Efisiensi'] = (
            df_display['Skor Efisiensi']
            .apply(lambda x: f"{x:.2f}")
        )

    # CSS Pembungkus:
    # Memaksa tabel tetap berlatar putih
    # & teks hitam pekat di tema apa pun
    html_style = """
    <style>
        .table-container-card {
            background-color: #ffffff !important;
            padding: 16px !important;
            border-radius: 8px !important;
            border: 1px solid #e2e8f0 !important;
            margin: 15px 0 !important;
        }

        .render-table {
            width: 100% !important;
            border-collapse: collapse !important;
            font-size: 15px !important;
            font-family: sans-serif !important;
            background-color: #ffffff !important;
        }

        .render-table th {
            background-color: #f1f5f9 !important;
            color: #0f172a !important;
            text-align: left !important;
            padding: 12px 16px !important;
            font-weight: 700 !important;
            border-bottom: 2px solid #cbd5e1 !important;
        }

        .render-table td {
            padding: 12px 16px !important;
            border-bottom: 1px solid #e2e8f0 !important;
            color: #1e293b !important;
        }

        .render-table tr:hover {
            background-color: #f8fafc !important;
        }
    </style>
    """

    html_table = df_display.to_html(
        index=False,
        classes="render-table"
    )

    # Bungkus tabel di dalam div kontainer putih
    html_full = (
        f'<div class="table-container-card">'
        f'{html_style}{html_table}'
        f'</div>'
    )

    html_bersih = (
        html_full
        .replace('\n', '')
        .replace('\r', '')
    )

    st.markdown(
        html_bersih,
        unsafe_allow_html=True
    )


# ====================================================================
# PROSES DATA
# ====================================================================
if data_loaded and df is not None:

    # Bersihkan nama kolom
    df.columns = (
        df.columns
        .str.strip()
        .str.replace('"', '')
    )

    list_kolom = list(df.columns)

    # =================================================================
    # PENCocokan KOLOM DATA OTOMATIS DI SIDEBAR
    # =================================================================
    st.sidebar.markdown("---")
    st.sidebar.header("🛠️ Konfigurasi Analisis")

    def tebak_kolom(keywords, daftar_kolom):
        for i, col in enumerate(daftar_kolom):
            if any(
                kw in str(col).lower()
                for kw in keywords
            ):
                return i

        return 0

    index_kw = tebak_kolom(
        ['keyword', 'kata kunci', 'nama'],
        list_kolom
    )

    index_vol = tebak_kolom(
        [
            'volume pencarian',
            'volume',
            'search volume',
            'jumlah pencarian'
        ],
        list_kolom
    )

    index_bid = tebak_kolom(
        [
            'bid',
            'harga',
            'rekomendasi harga',
            'rekomendasi bid'
        ],
        list_kolom
    )

    kolom_kw = st.sidebar.selectbox(
        "Kolom Kata Kunci / Keyword:",
        list_kolom,
        index=index_kw
    )

    kolom_vol = st.sidebar.selectbox(
        "Kolom Volume Pencarian:",
        list_kolom,
        index=index_vol
    )

    kolom_bid = st.sidebar.selectbox(
        "Kolom Harga Bid Rekomendasi:",
        list_kolom,
        index=index_bid
    )

    # =================================================================
    # KONTROL FILTER BLUE OCEAN SEJATI
    # =================================================================
    st.sidebar.markdown("---")
    st.sidebar.subheader("🎯 Batasan Blue Ocean Sejati")

    max_blue_bid = st.sidebar.slider(
        "Maksimal Harga Bid (Rp):",
        min_value=300,
        max_value=15000,
        value=500,
        step=50,
        help=(
            "Kata kunci dengan bid di atas angka ini "
            "tidak akan dianggap sebagai Blue Ocean."
        )
    )

    min_blue_vol = st.sidebar.number_input(
        "Minimal Volume Pencarian:",
        min_value=100,
        max_value=100000,
        value=1000,
        step=500,
        help=(
            "Mencari trafik long-tail yang bertarget "
            "(bukan trafik kosong/mati)."
        )
    )

    # Nilai ini dibagikan ke halaman Dashboard Analisa agar klasifikasi
    # Blue Ocean memakai batas yang sama dengan tab utama.
    st.session_state["max_blue_bid"] = max_blue_bid
    st.session_state["min_blue_vol"] = min_blue_vol

    # =================================================================
    # FITUR BARU: FILTER KEYWORD
    # =================================================================
    st.sidebar.markdown("---")
    st.sidebar.subheader("🔎 Filter Keyword")

    filter_keyword = st.sidebar.text_input(
        "Cari kata dalam keyword:",
        value="",
        placeholder="Contoh: kaos",
        help=(
            "Hanya keyword yang mengandung kata "
            "yang Anda masukkan yang akan ditampilkan."
        )
    )

    try:

        # =================================================================
        # BERSIHKAN DATA STRING
        # =================================================================
        if df[kolom_vol].dtype == 'object':
            df[kolom_vol] = (
                df[kolom_vol]
                .astype(str)
                .str.replace('"', '')
                .str.strip()
            )

        if df[kolom_bid].dtype == 'object':
            df[kolom_bid] = (
                df[kolom_bid]
                .astype(str)
                .str.replace('"', '')
                .str.strip()
            )

        df[kolom_vol] = pd.to_numeric(
            df[kolom_vol],
            errors='coerce'
        )

        df[kolom_bid] = pd.to_numeric(
            df[kolom_bid],
            errors='coerce'
        )

        df = df.dropna(
            subset=[kolom_vol, kolom_bid]
        )

        # =================================================================
        # HITUNG NILAI MEDIAN SISTEM
        # =================================================================
        median_vol = df[kolom_vol].median()
        median_bid = df[kolom_bid].median()

        # =================================================================
        # TAMBAHKAN RUMUS SKOR EFISIENSI
        # =================================================================
        df['Skor Efisiensi'] = (
            df[kolom_vol] / df[kolom_bid]
        ).round(2)

        # =================================================================
        # LOGIKA PEMISAHAN DATA
        # TETAP SAMA
        # =================================================================

        # 1. Red Ocean
        df_red = df[
            (df[kolom_vol] >= median_vol) &
            (df[kolom_bid] < median_bid)
        ]

        # 2. Blue Ocean Sejati
        df_blue = df[
            (df[kolom_bid] <= max_blue_bid) &
            (df[kolom_vol] >= min_blue_vol)
        ]

        # =================================================================
        # FILTER KEYWORD TAMBAHAN
        #
        # PENTING:
        # Filter ini dilakukan SETELAH df_red dan df_blue terbentuk.
        #
        # Artinya:
        # - Median tidak berubah
        # - Skor Efisiensi tidak berubah
        # - Logika Red Ocean tidak berubah
        # - Logika Blue Ocean tidak berubah
        #
        # Filter hanya menentukan keyword mana yang DITAMPILKAN.
        # =================================================================

        if filter_keyword.strip():

            kata_filter = filter_keyword.strip()

            df_red_tampil = df_red[
                df_red[kolom_kw]
                .astype(str)
                .str.contains(
                    kata_filter,
                    case=False,
                    na=False,
                    regex=False
                )
            ]

            df_blue_tampil = df_blue[
                df_blue[kolom_kw]
                .astype(str)
                .str.contains(
                    kata_filter,
                    case=False,
                    na=False,
                    regex=False
                )
            ]

        else:

            # Jika box filter kosong,
            # tampilkan semua data seperti sebelumnya.
            df_red_tampil = df_red
            df_blue_tampil = df_blue

        # =================================================================
        # FRAME 1: RED OCEAN MARKET
        # =================================================================
        st.markdown("---")

        st.header(
            "🔴 FRAME 1: RED OCEAN MARKET "
            "(Pasar Padat & Kompetitif)"
        )

        st.caption(
            "Karakteristik: Eks-Blue Ocean teoretis. "
            "Berisi kata kunci utama berskala besar "
            "(seperti 'kaos pria'). Diurutkan berdasarkan "
            "Skor Efisiensi untuk mendeteksi mana yang "
            "paling mendingan di pasar umum."
        )

        if not df_red_tampil.empty:

            df_red_sorted = df_red_tampil.sort_values(
                by='Skor Efisiensi',
                ascending=False
            )

            fig_red = px.scatter(
                df_red_sorted,
                x=kolom_vol,
                y=kolom_bid,
                hover_name=kolom_kw,
                hover_data=[
                    kolom_vol,
                    kolom_bid,
                    'Skor Efisiensi'
                ],
                title=(
                    "Peta Titik Red Ocean "
                    "(Diurutkan berdasarkan Efisiensi)"
                ),
                color_discrete_sequence=['#de425b']
            )

            fig_red.update_layout(
                xaxis_type="log"
            )

            st.plotly_chart(
                fig_red,
                use_container_width=True
            )

            st.subheader(
                "📋 Daftar Kata Kunci Red Ocean "
                "(Berdasarkan Efisiensi)"
            )

            tampilkan_tabel_cantik(
                df_red_sorted.head(25),
                kolom_kw,
                kolom_vol,
                kolom_bid,
                ada_efisiensi=True
            )

        else:

            if filter_keyword.strip():
                st.warning(
                    f"Tidak ada keyword Red Ocean "
                    f"yang mengandung kata "
                    f"'{filter_keyword}'."
                )
            else:
                st.warning(
                    "Tidak ada data yang masuk "
                    "kategori Red Ocean."
                )

        # =================================================================
        # FRAME 2: BLUE OCEAN OPPORTUNITY
        # =================================================================
        st.markdown("---")

        st.header(
            "🔵 FRAME 2: BLUE OCEAN OPPORTUNITY "
            "(Harta Karun Efisien Sejati)"
        )

        st.caption(
            f"Karakteristik: Harga Bid dijamin murah "
            f"(≤ Rp {max_blue_bid}) dengan volume "
            f"pencarian sehat (≥ {min_blue_vol} pencarian). "
            f"Diurutkan berdasarkan Skor Efisiensi tertinggi."
        )

        if not df_blue_tampil.empty:

            df_blue_sorted = df_blue_tampil.sort_values(
                by='Skor Efisiensi',
                ascending=False
            )

            fig_blue = px.scatter(
                df_blue_sorted,
                x=kolom_vol,
                y=kolom_bid,
                hover_name=kolom_kw,
                hover_data=[
                    kolom_vol,
                    kolom_bid,
                    'Skor Efisiensi'
                ],
                title=(
                    "Peta Titik Blue Ocean Sejati "
                    "(Harga Murah & Trafik Bertarget)"
                ),
                color_discrete_sequence=['#1f77b4']
            )

            fig_blue.update_layout(
                xaxis_type="log"
            )

            st.plotly_chart(
                fig_blue,
                use_container_width=True
            )

            st.subheader(
                "💎 Daftar Keyword Blue Ocean Teratas "
                "(Paling Efisien & Murah)"
            )

            tampilkan_tabel_cantik(
                df_blue_sorted.head(25),
                kolom_kw,
                kolom_vol,
                kolom_bid,
                ada_efisiensi=True
            )

        else:

            if filter_keyword.strip():
                st.warning(
                    f"Tidak ada keyword Blue Ocean "
                    f"yang mengandung kata "
                    f"'{filter_keyword}'."
                )
            else:
                st.warning(
                    f"Tidak ada data keyword yang "
                    f"memenuhi kriteria "
                    f"Bid ≤ Rp {max_blue_bid} "
                    f"dan Volume ≥ {min_blue_vol}. "
                    f"Cobalah untuk melonggarkan "
                    f"batasan pada Sidebar."
                )

    except Exception as e:

        st.error(
            f"Terjadi kesalahan saat memproses data: {e}"
        )

else:

    st.info(
        "💡 Silakan upload file manual atau pilih "
        "file dari folder data CSV pada menu "
        "di sidebar kiri."
    )
