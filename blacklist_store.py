"""Penyimpanan daftar blacklist keyword.

Dua mode (otomatis):
1) GitHub  -> kalau secret `GITHUB_TOKEN` ada. Disimpan di file `blacklist.json` pada branch
               terpisah (`blacklist-data`), jadi PERMANEN dan SAMA di HP & PC, dan tidak membuat
               Streamlit Cloud redeploy tiap kali blacklist berubah.
2) Lokal   -> tanpa token. Disimpan di `blacklist.json` di folder aplikasi. Di Streamlit Cloud file
               ini hilang kalau app restart, jadi hanya cocok untuk PC sendiri.
"""
import base64
import json
import os
import urllib.error
import urllib.request

LOCAL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blacklist.json")
REMOTE_PATH = "blacklist.json"
DEFAULT_REPO = ""   # V2: tanpa repo bawaan; wajib lewat secret GITHUB_REPO (tidak pernah memakai repo V1)
DEFAULT_BRANCH = "blacklist-data"


class BlacklistError(Exception):
    pass


def _secret(name, default=None):
    try:
        import streamlit as st
        v = st.secrets.get(name)
        return v if v else default
    except Exception:
        return default


def _cfg():
    token = _secret("GITHUB_TOKEN")
    repo = _secret("GITHUB_REPO", DEFAULT_REPO)
    if not token or not repo:
        return None   # tanpa token atau tanpa repo = simpan lokal
    return {
        "token": str(token),
        "repo": str(repo),
        "branch": str(_secret("BLACKLIST_BRANCH", DEFAULT_BRANCH)),
    }


def backend_name():
    return "github" if _cfg() else "lokal"


def normalize(items):
    seen, out = set(), []
    for x in items or []:
        k = str(x).strip().lower()
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return sorted(out)


# ------------------------------------------------------------------ lokal
def _local_load():
    try:
        with open(LOCAL_FILE, "r", encoding="utf-8") as f:
            return normalize(json.load(f).get("keywords", []))
    except FileNotFoundError:
        return []
    except Exception as exc:
        raise BlacklistError(f"File blacklist lokal rusak: {exc}")


def _local_save(items):
    with open(LOCAL_FILE, "w", encoding="utf-8") as f:
        json.dump({"keywords": normalize(items)}, f, ensure_ascii=False, indent=1)


# ------------------------------------------------------------------ github
def _api(cfg, method, url, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {cfg['token']}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "keyword-blacklist")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"message": raw}
    except Exception as exc:
        raise BlacklistError(f"Tidak bisa menghubungi GitHub: {exc}")


def _gh_get(cfg):
    """-> (items, sha) ; (None, None) bila file/branch belum ada."""
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{REMOTE_PATH}?ref={cfg['branch']}"
    code, js = _api(cfg, "GET", url)
    if code == 404:
        return None, None
    if code != 200:
        raise BlacklistError(f"GitHub {code}: {js.get('message', '')}")
    text = base64.b64decode(js["content"]).decode("utf-8")
    return normalize(json.loads(text).get("keywords", [])), js["sha"]


def _gh_ensure_branch(cfg):
    base = f"https://api.github.com/repos/{cfg['repo']}"
    code, _ = _api(cfg, "GET", f"{base}/branches/{cfg['branch']}")
    if code == 200:
        return
    code, repo = _api(cfg, "GET", base)
    if code != 200:
        raise BlacklistError(f"GitHub {code}: {repo.get('message', '')} (cek GITHUB_TOKEN / GITHUB_REPO)")
    default = repo.get("default_branch", "main")
    code, ref = _api(cfg, "GET", f"{base}/git/ref/heads/{default}")
    if code != 200:
        raise BlacklistError(f"GitHub {code}: {ref.get('message', '')}")
    code, js = _api(cfg, "POST", f"{base}/git/refs",
                    {"ref": f"refs/heads/{cfg['branch']}", "sha": ref["object"]["sha"]})
    if code not in (200, 201):
        raise BlacklistError(f"Gagal membuat branch {cfg['branch']}: {js.get('message', '')}")


def _gh_put(cfg, items, sha):
    body = {
        "message": "update blacklist",
        "content": base64.b64encode(
            json.dumps({"keywords": normalize(items)}, ensure_ascii=False, indent=1).encode("utf-8")
        ).decode("ascii"),
        "branch": cfg["branch"],
    }
    if sha:
        body["sha"] = sha
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{REMOTE_PATH}"
    return _api(cfg, "PUT", url, body)


# ------------------------------------------------------------------ publik
def load():
    cfg = _cfg()
    if not cfg:
        return _local_load()
    items, _ = _gh_get(cfg)
    return items if items is not None else []


def mutate(fn):
    """Baca versi terbaru -> terapkan fn(list)->list -> simpan. Mengembalikan daftar baru."""
    cfg = _cfg()
    if not cfg:
        new = normalize(fn(_local_load()))
        _local_save(new)
        return new

    for attempt in range(3):
        items, sha = _gh_get(cfg)
        if items is None:
            _gh_ensure_branch(cfg)
            items, sha = [], None
        new = normalize(fn(items))
        code, js = _gh_put(cfg, new, sha)
        if code in (200, 201):
            try:
                _local_save(new)  # salinan cadangan
            except Exception:
                pass
            return new
        if code in (409, 422) and attempt < 2:
            continue  # sha berubah (diedit dari perangkat lain) -> ambil ulang & coba lagi
        raise BlacklistError(f"GitHub {code}: {js.get('message', '')}")
    raise BlacklistError("Gagal menyimpan blacklist.")
