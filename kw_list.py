"""Daftar keyword untuk 'Lihat Riwayat Satu Keyword' (maks. 50), DISIMPAN DI SERVER.

Penyimpanan memakai mekanisme yang sama dengan blacklist (blacklist_store.py):
- Ada secret `GITHUB_TOKEN` -> disimpan di file `analysis_list.json` pada branch `blacklist-data`
  (PERMANEN, sama di HP & PC, tidak membuat Streamlit Cloud redeploy).
- Tanpa token -> disimpan lokal di `analysis_list.json` (hilang bila app restart di Streamlit Cloud).

Perubahan (tambah/hapus/aktif-nonaktif) ditandai "dirty" lalu disimpan sekali lewat flush().
"""
import base64
import colorsys
import json
import os

import streamlit as st

import blacklist_store as bs

MAX_COMPARE = 50
REMOTE_PATH = "analysis_list.json"
LOCAL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_list.json")

_BASE = ["#636EFA", "#EF553B", "#00CC96", "#AB63FA", "#FFA15A",
         "#19D3F3", "#FF6692", "#B6E880", "#FF97FF", "#FECB52"]


def _make_palette(n):
    pal = list(_BASE)
    i = 0
    while len(pal) < n and i < 1000:
        h = (i * 0.61803398875) % 1.0          # sebaran warna golden-ratio
        s = 0.75 if i % 2 == 0 else 0.55
        l = 0.40 if (i // 2) % 2 == 0 else 0.58
        i += 1
        r, g, b = colorsys.hls_to_rgb(h, l, s)
        c = "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))
        if c not in pal:
            pal.append(c)
    return pal[:n]


PALETTE = _make_palette(MAX_COMPARE)

_S = "_cmp_items"


# ------------------------------------------------------------------ simpan / muat
def _clean(raw):
    out, seen = [], set()
    for x in raw or []:
        if not isinstance(x, dict):
            continue
        kw = str(x.get("kw", "")).strip()
        if not kw or kw in seen:
            continue
        seen.add(kw)
        out.append({"kw": kw, "on": bool(x.get("on", True)), "color": str(x.get("color") or "")})
        if len(out) >= MAX_COMPARE:
            break
    used = set()
    for x in out:  # pastikan tiap keyword punya warna unik
        if not x["color"] or x["color"] in used:
            x["color"] = next((c for c in PALETTE if c not in used), PALETTE[0])
        used.add(x["color"])
    return out


def _local_load():
    try:
        with open(LOCAL_FILE, "r", encoding="utf-8") as f:
            return _clean(json.load(f).get("items", []))
    except FileNotFoundError:
        return []
    except Exception:
        return []


def _local_save(data):
    with open(LOCAL_FILE, "w", encoding="utf-8") as f:
        json.dump({"items": data}, f, ensure_ascii=False, indent=1)


def _gh_get(cfg):
    """-> (items_mentah, sha) ; (None, None) bila file/branch belum ada."""
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{REMOTE_PATH}?ref={cfg['branch']}"
    code, js = bs._api(cfg, "GET", url)
    if code == 404:
        return None, None
    if code != 200:
        raise bs.BlacklistError(f"GitHub {code}: {js.get('message', '')}")
    text = base64.b64decode(js["content"]).decode("utf-8")
    return json.loads(text).get("items", []), js["sha"]


def _remote_save(cfg, data):
    body_items = json.dumps({"items": data}, ensure_ascii=False, indent=1).encode("utf-8")
    sha = st.session_state.get("_cmp_sha")
    for attempt in range(3):
        if attempt > 0:  # konflik -> ambil sha terbaru
            _, sha = _gh_get(cfg)
        body = {
            "message": "update analysis list",
            "content": base64.b64encode(body_items).decode("ascii"),
            "branch": cfg["branch"],
        }
        if sha:
            body["sha"] = sha
        url = f"https://api.github.com/repos/{cfg['repo']}/contents/{REMOTE_PATH}"
        code, js = bs._api(cfg, "PUT", url, body)
        if code in (200, 201):
            st.session_state["_cmp_sha"] = (js.get("content") or {}).get("sha")
            return
        if code == 404 and attempt == 0:  # branch belum ada
            bs._gh_ensure_branch(cfg)
            sha = None
            continue
        if code in (409, 422) and attempt < 2:
            continue
        raise bs.BlacklistError(f"GitHub {code}: {js.get('message', '')}")
    raise bs.BlacklistError("Gagal menyimpan daftar analisa.")


def _load():
    cfg = bs._cfg()
    if not cfg:
        return _local_load()
    raw, sha = _gh_get(cfg)
    st.session_state["_cmp_sha"] = sha
    return _clean(raw) if raw is not None else []


def backend_name():
    return bs.backend_name()


# ------------------------------------------------------------------ state
def items():
    if _S not in st.session_state:
        st.session_state["_cmp_dirty"] = False
        try:
            st.session_state[_S] = _load()
        except Exception as exc:
            st.session_state[_S] = _local_load()
            st.session_state["_cmp_nosync"] = True  # jangan menimpa data server dengan data parsial
            st.session_state["_cmp_err"] = f"Daftar analisa belum bisa dimuat dari server ({exc}). Muat ulang halaman."
    return st.session_state[_S]


def has(kw):
    return any(x["kw"] == kw for x in items())


def _dirty():
    st.session_state["_cmp_dirty"] = True


def add(kw):
    """-> 'ok' | 'dup' | 'full'"""
    lst = items()
    if any(x["kw"] == kw for x in lst):
        return "dup"
    if len(lst) >= MAX_COMPARE:
        return "full"
    used = {x["color"] for x in lst}
    color = next((c for c in PALETTE if c not in used), PALETTE[0])
    lst.append({"kw": kw, "on": True, "color": color})
    _dirty()
    return "ok"


def remove(kw):
    st.session_state[_S] = [x for x in items() if x["kw"] != kw]
    _dirty()


def toggle_on(kw):
    for x in items():
        if x["kw"] == kw:
            x["on"] = not x["on"]
    _dirty()


def set_all(on):
    for x in items():
        x["on"] = bool(on)
    _dirty()


def clear():
    st.session_state[_S] = []
    _dirty()


def toggle_member(kw):
    """Dipakai ikon di tabel: masuk <-> keluar daftar. -> 'added' | 'removed' | 'full'"""
    if has(kw):
        remove(kw)
        return "removed"
    return "added" if add(kw) == "ok" else "full"


def flush():
    """Simpan ke server bila ada perubahan."""
    if not st.session_state.get("_cmp_dirty"):
        return
    st.session_state["_cmp_dirty"] = False
    data = items()
    try:
        _local_save(data)
    except Exception:
        pass
    cfg = bs._cfg()
    if not cfg or st.session_state.get("_cmp_nosync"):
        return
    try:
        _remote_save(cfg, data)
        st.session_state.pop("_cmp_err", None)
    except Exception as exc:
        st.session_state["_cmp_err"] = f"Daftar analisa belum tersimpan di server: {exc}"
