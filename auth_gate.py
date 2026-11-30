"""Kunci password sederhana untuk versi online.

Aktif HANYA kalau ada secret `APP_PASSWORD` (diisi di Streamlit Cloud > Settings > Secrets).
Di PC lokal (tanpa secret) tidak ada password sama sekali.
"""
import hmac

import streamlit as st


def _password_dari_secret():
    try:
        return st.secrets.get("APP_PASSWORD")
    except Exception:
        return None


def require_password():
    wajib = _password_dari_secret()
    if not wajib:
        return
    if st.session_state.get("_auth_ok"):
        return

    st.title("🔒 Masuk")
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(str(entered), str(wajib)):
            st.session_state["_auth_ok"] = True
            st.rerun()
        else:
            st.error("Password salah.")
    st.stop()
