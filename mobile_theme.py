"""Paksa mode terang (light) hanya saat aplikasi dibuka dari HP.

Streamlit memilih tema mengikuti pengaturan perangkat (System). Di HP yang memakai
dark mode, tampilan jadi gelap. Modul ini mendeteksi HP lewat User-Agent, lalu
menyimpan pilihan tema "Light" di browser HP (localStorage milik Streamlit).
Di PC/laptop tidak ada yang berubah (tetap mengikuti pengaturan seperti biasa).

Pemakaian: panggil force_light_on_mobile() tepat setelah st.set_page_config().
"""
import streamlit as st
import streamlit.components.v1 as components

_MOBILE_KEYS = ("android", "iphone", "ipod", "mobile")

# Dijalankan di browser. Hanya me-reload sekali bila tema belum "Light";
# kunjungan berikutnya tidak ada reload lagi.
_JS = """
<script>
(function () {
  try {
    var w = window.parent;
    var key = "stActiveTheme-" + w.location.pathname + "-v2";
    var want = JSON.stringify("Light");
    if (w.localStorage.getItem(key) !== want) {
      w.localStorage.setItem(key, want);
      if (!w.sessionStorage.getItem("_kw_light_reload")) {
        w.sessionStorage.setItem("_kw_light_reload", "1");
        w.location.reload();
      }
    }
  } catch (e) {}
})();
</script>
"""


def is_mobile_browser():
    """True bila dibuka dari HP (header User-Agent). Gagal -> dianggap bukan HP."""
    try:
        ua = str(st.context.headers.get("User-Agent", "")).lower()
    except Exception:
        return False
    return any(k in ua for k in _MOBILE_KEYS)


def force_light_on_mobile():
    if is_mobile_browser():
        components.html(_JS, height=0)
