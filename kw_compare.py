"""Bandingkan banyak keyword sekaligus (maks. 50) - dipakai Dashboard Analisa & halaman Mobile.

Alur pakai:
  - Cari keyword -> klik ➕ (atau ikon 📈 di tabel mana pun) untuk memasukkan ke daftar analisa.
  - Daftar analisa DISIMPAN DI SERVER (lihat kw_list.py): besok / di perangkat lain langsung ada.
  - Tiap keyword punya bulatan warna (sama dengan garisnya), 👁️ (aktif/nonaktif) dan 🗑️ (hapus).
  - Hover di salah satu garis -> hanya info garis itu yang muncul.
"""
import html

import pandas as pd
import plotly.express as px
import streamlit as st

import kw_list
from kw_list import MAX_COMPARE
from kw_search import search_keywords, keyword_history, keyword_last_volume

HASIL_TAMPIL = 30  # jumlah hasil pencarian yang ditampilkan (tiap baris punya tombol)


def _fint(v):
    if v is None or pd.isna(v):
        return "-"
    return f"{int(round(v)):,}".replace(",", ".")


# ---------------------------------------------------------------- grafik & ringkasan
def build_figure(data, active, log_scale=False, height=720, mobile=False):
    """Grafik garis: satu garis per keyword aktif. Hover = HANYA garis yang disentuh."""
    data = data.copy()
    data["BidTxt"] = data["Bid"].map(lambda v: "-" if pd.isna(v) else "Rp " + _fint(v))
    fig = px.line(
        data, x="Date", y="Volume", color="Keyword", markers=True,
        custom_data=["BidTxt"],
        color_discrete_map={x["kw"]: x["color"] for x in active},
        category_orders={"Keyword": [x["kw"] for x in active]},
        title=None if mobile else "Perbandingan Volume Keyword",
    )
    fig.update_traces(
        line=dict(width=2),
        marker=dict(size=8 if mobile else 7),
        hovertemplate=(
            "<b>%{fullData.name}</b><br>"
            "Tanggal: %{x|%d-%m-%Y}<br>"
            "Volume: %{y:,.0f}<br>"
            "Bid: %{customdata[0]}<extra></extra>"
        ),
    )
    fig.update_yaxes(tickformat=",", type="log" if log_scale else "linear", title_text=None)
    fig.update_xaxes(tickformat="%d %b", title_text=None)
    fig.update_layout(
        showlegend=False,
        hovermode="closest",          # hanya titik/garis terdekat, bukan semua garis
        hoverdistance=40,
        height=height,
        separators=",.",              # 2.050.983 gaya Indonesia
        margin=dict(l=10, r=10, t=10 if mobile else 50, b=10),
        hoverlabel=dict(font_size=13, namelength=-1),
    )
    if mobile:
        fig.update_layout(dragmode=False)  # jari bisa scroll halaman di atas grafik; tap tetap memunculkan info
    return fig


def build_summary(frames, mobile=False):
    rows = []
    for h in frames:
        row = {
            "Keyword": h["Keyword"].iloc[0],
            "Volume terakhir": h["Volume"].iloc[-1],
            "Rata-rata volume": h["Volume"].mean(),
        }
        if not mobile:
            row.update({
                "Pertama terlihat": h["Date"].min(),
                "Terakhir terlihat": h["Date"].max(),
                "Hari aktif": h["Date"].dt.date.nunique(),
                "Bid terakhir": h["Bid"].iloc[-1],
            })
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- tampilan
def _dot(color, on=True):
    op = 1 if on else 0.25
    return (
        '<div style="padding-top:9px">'
        f'<span style="display:inline-block;width:14px;height:14px;border-radius:50%;'
        f'background:{color};opacity:{op}"></span></div>'
    )


def _box(height):
    try:
        return st.container(height=height)
    except TypeError:  # Streamlit lama
        return st.container()


def _results_panel(kw_index, prefix, q, hasil, total, items, mobile):
    st.markdown("**Hasil pencarian**")
    if not hasil:
        st.info("Tidak ada keyword yang cocok dengan pencarian / filter.")
        return
    if q.strip():
        st.caption(f"{total:,} keyword cocok - menampilkan {len(hasil)} teratas (volume tertinggi dulu).")
    else:
        st.caption(f"Menampilkan {len(hasil)} keyword volume tertinggi. Ketik kata di atas untuk mencari.")
    in_list = {x["kw"] for x in items}
    full = len(items) >= MAX_COMPARE
    with _box(300 if mobile else 380):
        for kw in hasil:
            c1, c2 = st.columns([6, 1])
            c1.markdown(
                f'<div style="word-break:break-word">{html.escape(kw)}<br>'
                f'<span style="opacity:.55;font-size:.8em">Volume terakhir: '
                f'{_fint(keyword_last_volume(kw_index, kw))}</span></div>',
                unsafe_allow_html=True,
            )
            if kw in in_list:
                c2.button("✅", key=f"{prefix}_add_{kw}", disabled=True,
                          help="Sudah ada di daftar analisa", use_container_width=True)
            else:
                c2.button("➕", key=f"{prefix}_add_{kw}", disabled=full,
                          help="Batas keyword tercapai" if full else "Tambah ke daftar analisa",
                          on_click=kw_list.add, args=(kw,), use_container_width=True)


def _list_panel(prefix, items, mobile):
    st.markdown(f"**Daftar analisa ({len(items)}/{MAX_COMPARE})**")
    if kw_list.backend_name() == "lokal":
        st.caption("⚠️ Mode lokal: di server online daftar ini hilang saat app restart. "
                   "Isi secret `GITHUB_TOKEN` agar tersimpan permanen & sama di HP/PC.")
    if st.session_state.get("_cmp_err"):
        st.warning(st.session_state["_cmp_err"])
    if not items:
        st.caption("Belum ada keyword. Klik ➕ pada hasil pencarian, atau ikon 📈 di tabel mana pun.")
        return
    b1, b2, b3 = st.columns(3)
    b1.button("👁️ Semua", key=f"{prefix}_all_on", on_click=kw_list.set_all, args=(True,),
              help="Aktifkan semua garis", use_container_width=True)
    b2.button("🚫 Semua", key=f"{prefix}_all_off", on_click=kw_list.set_all, args=(False,),
              help="Nonaktifkan semua garis (lalu aktifkan satu per satu)", use_container_width=True)
    b3.button("🗑️ Kosongkan", key=f"{prefix}_clear", on_click=kw_list.clear, use_container_width=True)
    with _box(300 if mobile else 340):
        for x in items:
            kw, on = x["kw"], x["on"]
            c0, c1, c2, c3 = st.columns([0.6, 6, 1, 1])
            c0.markdown(_dot(x["color"], on), unsafe_allow_html=True)
            c1.markdown(
                f'<div style="padding-top:6px;word-break:break-word;opacity:{1 if on else .45}">'
                f'{html.escape(kw)}</div>',
                unsafe_allow_html=True,
            )
            c2.button("👁️" if on else "🚫", key=f"{prefix}_eye_{kw}",
                      help="Klik untuk nonaktifkan (tidak ikut grafik)" if on else "Klik untuk aktifkan lagi",
                      on_click=kw_list.toggle_on, args=(kw,), use_container_width=True)
            c3.button("🗑️", key=f"{prefix}_del_{kw}", help="Hapus dari daftar",
                      on_click=kw_list.remove, args=(kw,), use_container_width=True)


def _render(kw_index, filter_sidebar, hide_fn, prefix, mobile=False):
    kw_list.flush()  # simpan perubahan terakhir (klik tombol) ke server
    items = kw_list.items()

    q = st.text_input(
        "Cari keyword (ketik lalu tekan Enter)",
        key=f"{prefix}_q",
        placeholder="Contoh: kaos polos",
    )
    hasil, total = search_keywords(
        kw_index, q, hide=hide_fn(), must_contain=filter_sidebar,
        limit=20 if mobile else HASIL_TAMPIL,
    )

    if mobile:  # HP: tersusun ke bawah
        _results_panel(kw_index, prefix, q, hasil, total, items, mobile)
        _list_panel(prefix, items, mobile)
    else:
        col_l, col_r = st.columns(2)
        with col_l:
            _results_panel(kw_index, prefix, q, hasil, total, items, mobile)
        with col_r:
            _list_panel(prefix, items, mobile)

    # ---- grafik perbandingan
    if not items:
        st.info("Pilih keyword lewat tombol ➕ / ikon 📈 untuk menampilkan grafik.")
        return
    active = [x for x in items if x["on"]]
    if not active:
        st.info("Semua keyword sedang dinonaktifkan. Klik ikon mata untuk mengaktifkan lagi.")
        return

    frames = []
    for x in active:
        h = keyword_history(kw_index, x["kw"])
        if not h.empty:
            frames.append(h.assign(Keyword=x["kw"]))
    if not frames:
        st.info("Riwayat keyword tidak ditemukan.")
        return
    data = pd.concat(frames, ignore_index=True)

    o1, o2 = st.columns([3, 2])
    log_scale = o1.checkbox(
        "Skala log (untuk volume yang beda jauh)",
        key=f"{prefix}_log",
    )
    height = o2.slider("Tinggi grafik", 360, 1100, 520 if mobile else 720, 20, key=f"{prefix}_h")
    st.plotly_chart(
        build_figure(data, active, log_scale, height=height, mobile=mobile),
        use_container_width=True,
        config={"displaylogo": False, "displayModeBar": False if mobile else "hover"},
    )
    st.caption("Arahkan kursor (HP: ketuk) ke satu titik/garis untuk melihat info keyword itu saja.")

    st.markdown("**Ringkasan perbandingan**")
    cfg = {
        "Pertama terlihat": st.column_config.DateColumn(format="DD-MM-YYYY"),
        "Terakhir terlihat": st.column_config.DateColumn(format="DD-MM-YYYY"),
        "Volume terakhir": st.column_config.NumberColumn(format="%,.0f"),
        "Rata-rata volume": st.column_config.NumberColumn(format="%,.0f"),
        "Bid terakhir": st.column_config.NumberColumn(format="Rp %,.0f"),
    }
    st.dataframe(build_summary(frames, mobile), use_container_width=True, hide_index=True, column_config=cfg)

    if not mobile:
        with st.expander("Data riwayat semua keyword aktif"):
            st.dataframe(
                data[["Keyword", "Date", "Volume", "Bid", "SourceFile"]].rename(columns={
                    "Date": "Tanggal", "SourceFile": "File sumber",
                }),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Tanggal": st.column_config.DateColumn(format="DD-MM-YYYY"),
                    "Volume": st.column_config.NumberColumn(format="%,.0f"),
                    "Bid": st.column_config.NumberColumn(format="Rp %,.0f"),
                },
            )


# st.fragment: klik tombol / ketik di sini hanya menghitung ulang bagian ini, bukan seluruh halaman.
_frag = getattr(st, "fragment", None) or getattr(st, "experimental_fragment", None)
render_keyword_compare = _frag(_render) if _frag else _render
