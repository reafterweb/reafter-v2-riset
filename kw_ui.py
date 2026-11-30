"""UI bersama untuk Dashboard Analisa & Mobile: blacklist, saklar, tabel dengan ikon salin/blacklist."""
import math
import os

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import blacklist_store as store
import kw_list

_kwtable = components.declare_component(
    "kwtable",
    path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "components", "kwtable"),
)
_kwtoc = components.declare_component(
    "kwtoc",
    path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "components", "toc"),
)


def render_toc(items, mode="side", key="toc"):
    """Daftar judul bagian halaman; klik -> halaman scroll otomatis ke judul itu.

    items: list of (label, awalan_teks_judul). mode: "side" (sidebar, chip rapat) atau
    "mobile" (satu baris geser + tombol ☰ melayang).
    """
    _kwtoc(items=[{"label": a, "target": b} for a, b in items], mode=mode, key=key, default=None)


def _toast_later(msg):
    st.session_state["_toast_pending"] = msg


def _show_pending_toast():
    msg = st.session_state.pop("_toast_pending", None)
    if msg:
        try:
            st.toast(msg)
        except Exception:
            pass


# ------------------------------------------------------------------ format angka (gaya Indonesia)
def f_int(v):
    if v is None or pd.isna(v):
        return "-"
    return f"{int(round(v)):,}".replace(",", ".")


def f_rp(v):
    return "-" if v is None or pd.isna(v) else "Rp " + f_int(v)


def f_pct(v):
    return "-" if v is None or pd.isna(v) else f"{v:+.1f}%".replace(".", ",")


def f_signed(v):
    if v is None or pd.isna(v):
        return "-"
    return ("+" if v > 0 else "") + f_int(v)


def f_dec(digits=1):
    return lambda v: "-" if v is None or pd.isna(v) else f"{v:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def f_date(v):
    return "-" if v is None or pd.isna(v) else pd.Timestamp(v).strftime("%d-%m-%Y")


def f_bool(v):
    return "✔" if bool(v) else ""


# ------------------------------------------------------------------ blacklist state
def _items():
    if "_bl_items" not in st.session_state:
        try:
            st.session_state["_bl_items"] = store.load()
        except Exception as exc:
            st.session_state["_bl_items"] = []
            st.session_state["_bl_err"] = str(exc)
    return st.session_state["_bl_items"]


def _apply(fn):
    """Simpan perubahan; kalau gagal tetap berlaku sementara selama sesi."""
    try:
        st.session_state["_bl_items"] = store.mutate(fn)
        st.session_state.pop("_bl_err", None)
    except Exception as exc:
        st.session_state["_bl_items"] = store.normalize(fn(_items()))
        st.session_state["_bl_err"] = f"Blacklist belum tersimpan permanen: {exc}"


def _add(words):
    new = store.normalize(words)
    if new:
        _apply(lambda l: l + new)


def _remove(word):
    _apply(lambda l: [x for x in l if x != word])


def _toggle(word):
    word = str(word).strip().lower()
    if word in set(_items()):
        _remove(word)
    else:
        _add([word])


def blacklist_hidden():
    """Himpunan keyword yang disembunyikan dari analisa (kosong bila saklar 'ikutkan' aktif)."""
    if st.session_state.get("_bl_include", False):
        return set()
    return set(_items())


def blacklist_filter(frame):
    """Buang baris blacklist dari DataFrame (kolom 'Keyword'); aman dipanggil untuk frame kosong."""
    hide = blacklist_hidden()
    if frame is None or frame.empty or not hide:
        return frame
    return frame[~frame["Keyword"].astype(str).isin(hide)].copy()


# ------------------------------------------------------------------ toolbar: saklar + daftar blacklist
def render_toolbar():
    _show_pending_toast()
    items = _items()
    cur = st.session_state.get("_bl_include", False)
    c1, c2 = st.columns([3, 2])
    with c1:
        val = st.toggle(
            "Ikutkan blacklist dalam analisa",
            value=cur,
            key="_bl_include_w",
            help="Mati (default): keyword blacklist disembunyikan dari semua tabel. "
                 "Hidup: keyword blacklist ikut ditampilkan (bertanda coret).",
        )
    st.session_state["_bl_include"] = val
    with c2:
        st.caption(f"🚫 {len(items)} keyword di-blacklist" + ("" if val else " · disembunyikan"))

    with st.expander(f"🚫 Daftar Blacklist ({len(items)})"):
        if store.backend_name() == "lokal":
            st.caption("⚠️ Mode lokal: di server online daftar ini hilang saat app restart. "
                       "Isi secret `GITHUB_TOKEN` agar permanen & sama di HP/PC.")
        if st.session_state.get("_bl_err"):
            st.warning(st.session_state["_bl_err"])
        with st.form("bl_add_form", clear_on_submit=True):
            txt = st.text_input("Tambah keyword (pisahkan koma):", placeholder="Contoh: kaos kaki, kaos anak")
            if st.form_submit_button("➕ Tambah ke blacklist"):
                _add(str(txt).split(","))
                st.rerun()
        if not items:
            st.info("Blacklist masih kosong. Klik ikon 🚫 di samping keyword mana pun untuk menambahkannya.")
        else:
            try:
                box = st.container(height=min(60 + 38 * len(items), 320))
            except TypeError:
                box = st.container()
            with box:
                for i, kw in enumerate(items):
                    a, b = st.columns([6, 1])
                    a.write(kw)
                    if b.button("↩️", key=f"bl_rm_{i}_{kw}", help="Keluarkan dari blacklist"):
                        _remove(kw)
                        st.rerun()


# ------------------------------------------------------------------ tabel
def _raw(x):
    if x is None:
        return None
    try:
        if pd.isna(x):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(x, pd.Timestamp):
        return x.isoformat()
    if isinstance(x, (bool, int, float)):
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    try:
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return str(x)


def kw_table(frame, columns, key, max_height=380):
    """Tampilkan tabel keyword dengan ikon 📋 salin dan 🚫/↩️ blacklist di samping tiap keyword.

    columns: list of (nama_kolom_df, label, fungsi_format, rata) ; rata = "num" atau "".
    Kolom "Keyword" selalu ada di frame.
    """
    bl = set(_items())
    inl = {x["kw"] for x in kw_list.items()}
    rows = []
    for rec in frame.to_dict("records"):
        kw = str(rec["Keyword"])
        cells = [{"t": fmt(rec.get(col)), "v": _raw(rec.get(col))} for col, _lbl, fmt, _al in columns]
        rows.append({"kw": kw, "bl": kw in bl, "inl": kw in inl, "cells": cells})

    ev = _kwtable(
        columns=[c[1] for c in columns],
        aligns=[c[3] for c in columns],
        rows=rows,
        max_height=max_height,
        key=f"kwt_{key}",
        default=None,
    )
    if ev and isinstance(ev, dict) and ev.get("action") in ("toggle", "analyze"):
        done = st.session_state.setdefault("_bl_done", set())
        if ev.get("id") not in done:
            done.add(ev.get("id"))
            word = str(ev.get("keyword", "")).strip()
            if ev.get("action") == "toggle":
                _toggle(word)
            else:
                res = kw_list.toggle_member(word)
                kw_list.flush()
                n = len(kw_list.items())
                _toast_later({
                    "added": f"📈 '{word}' masuk analisa ({n}/{kw_list.MAX_COMPARE}) - lihat di 'Riwayat Satu Keyword'",
                    "removed": f"'{word}' dikeluarkan dari analisa ({n}/{kw_list.MAX_COMPARE})",
                    "full": f"Daftar analisa penuh ({kw_list.MAX_COMPARE}). Hapus satu dulu.",
                }[res])
            st.rerun()


def f_pctv(v):
    return "-" if v is None or pd.isna(v) else f"{v:.1f}%".replace(".", ",")


def f_cov(v):
    return "-" if v is None or pd.isna(v) else f"{v * 100:.0f}%"
