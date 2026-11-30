"""Pencarian keyword cepat untuk fitur 'Lihat Riwayat Satu Keyword'.

Masalah lama: dropdown berisi ratusan ribu keyword (dikirim ke browser) dan setiap pilihan
memindai jutaan baris. Solusi di sini:
  1. Indeks dibangun SEKALI (di-cache), riwayat tiap keyword disimpan berurutan -> ambil via slice.
  2. Pencarian hanya mengembalikan MAX_HASIL keyword teratas, jadi dropdown di browser kecil.
"""
import numpy as np
import pandas as pd
import streamlit as st

MAX_HASIL = 50


def make_signature(history):
    """Tanda pengenal singkat isi history; berubah bila data berubah -> indeks dibangun ulang."""
    if history is None or history.empty:
        return "kosong"
    return f"{len(history)}|{history['Date'].max()}|{float(history['Volume'].sum()):.0f}"


@st.cache_resource(show_spinner="Menyiapkan indeks keyword (sekali saja)...", max_entries=1)
def build_keyword_index(_history, signature):
    """Bangun indeks hemat memori: simpan array numpy (bukan salinan DataFrame berisi jutaan string).

    `_history` diawali underscore agar tidak di-hash (hash jutaan baris itu lambat).
    """
    empty_idx = {"uniq": [], "lower": [], "first": np.array([], dtype=int),
                 "ends": np.array([], dtype=int), "vmax": np.array([]), "vlast": np.array([]),
                 "pos": {}, "date": np.array([], dtype="datetime64[ns]"), "vol": np.array([]),
                 "bid": np.array([]), "src": np.array([], dtype=np.int32), "src_names": []}

    codes, uniques = pd.factorize(_history["Keyword"], sort=True)
    uniques = [str(u) for u in uniques]
    empty_code = uniques.index("") if "" in uniques else -2
    keep = (codes >= 0) & (codes != empty_code)
    if not keep.any():
        return empty_idx

    codes = codes[keep]
    date = pd.to_datetime(_history["Date"]).to_numpy(dtype="datetime64[ns]")[keep]
    vol = pd.to_numeric(_history["Volume"], errors="coerce").to_numpy(dtype=float)[keep]
    bid = pd.to_numeric(_history["Bid"], errors="coerce").to_numpy(dtype=float)[keep]
    src_codes, src_uniques = pd.factorize(_history["SourceFile"])
    src = src_codes.astype(np.int32)[keep]
    src_names = [str(x) for x in src_uniques]

    order = np.lexsort((date, codes))  # urut Keyword, lalu Date (stabil)
    codes, date, vol, bid, src = codes[order], date[order], vol[order], bid[order], src[order]

    first = np.flatnonzero(np.concatenate(([True], codes[1:] != codes[:-1])))
    ends = np.concatenate((first[1:], [len(codes)]))
    uniq = [uniques[c] for c in codes[first]]
    vmax = np.nan_to_num(np.fmax.reduceat(vol, first), nan=0.0)
    vlast = vol[ends - 1]  # volume pada tanggal terakhir tiap keyword (data sudah urut tanggal)

    return {
        "uniq": uniq,
        "lower": [u.lower() for u in uniq],
        "first": first,
        "ends": ends,
        "vmax": vmax,
        "vlast": vlast,
        "pos": {u: i for i, u in enumerate(uniq)},
        "date": date, "vol": vol, "bid": bid, "src": src, "src_names": src_names,
    }


def search_keywords(idx, query="", hide=None, must_contain="", limit=MAX_HASIL):
    """Cari keyword yang mengandung `query`.

    Urutan: sama persis -> diawali query -> mengandung query; di tiap kelompok volume tertinggi dulu.
    Kalau query kosong: tampilkan keyword dengan volume tertinggi.
    Return: (daftar keyword maksimal `limit`, total yang cocok).
    """
    q = (query or "").strip().lower()
    mc = (must_contain or "").strip().lower()
    uniq, lower = idx["uniq"], idx["lower"]
    if not uniq:
        return [], 0

    cand = range(len(uniq))
    if q:
        cand = [i for i in cand if q in lower[i]]
    if mc:
        cand = [i for i in cand if mc in lower[i]]
    if hide:
        cand = [i for i in cand if uniq[i] not in hide]

    cand = np.asarray(list(cand), dtype=int)
    total = int(cand.size)
    if total == 0:
        return [], 0

    if q:
        tier = np.array([0 if lower[i] == q else (1 if lower[i].startswith(q) else 2) for i in cand])
    else:
        tier = np.zeros(total, dtype=int)
    order = np.lexsort((-idx["vmax"][cand], tier))[:limit]
    return [uniq[i] for i in cand[order]], total


def keyword_history(idx, keyword):
    """Riwayat satu keyword (sudah urut tanggal) lewat slice - tidak memindai seluruh data."""
    i = idx["pos"].get(keyword)
    if i is None:
        lo = hi = 0
    else:
        lo, hi = int(idx["first"][i]), int(idx["ends"][i])
    names = idx["src_names"]
    return pd.DataFrame({
        "Keyword": [keyword] * (hi - lo),
        "Date": pd.to_datetime(idx["date"][lo:hi]),
        "Volume": idx["vol"][lo:hi],
        "Bid": idx["bid"][lo:hi],
        "SourceFile": [names[c] for c in idx["src"][lo:hi]],
    })


def keyword_last_volume(idx, keyword):
    """Volume pada tanggal terakhir keyword terlihat (None bila tidak ada)."""
    i = idx["pos"].get(keyword)
    if i is None:
        return None
    return float(idx["vlast"][i])
