#!/usr/bin/env python3
"""Descarga grabaciones reales de Wikimedia Commons para las palabras de la app.

Busca cada sustantivo en el Wiktionary alemán, toma la primera grabación de su
sección "Hörbeispiele", la descarga de Commons, la convierte a mp3 y guarda
audio/<palabra>.mp3 más audio/index.json con autor y licencia de cada archivo.
Se puede correr varias veces: solo descarga lo que falta.
"""
import collections, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

REPO = os.environ.get("GITHUB_REPOSITORY", "AlbertoPZM/Die-Das-Der-App")
UA = f"DerDieDasStudyApp/1.1 (https://github.com/{REPO}; personal vocabulary app) python-urllib"
OUT = "audio"
os.makedirs(OUT, exist_ok=True)


def api(base, params):
    params = dict(params, format="json", formatversion="2")
    url = base + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:
            print("  reintento", attempt + 1, e)
            time.sleep(3 * (attempt + 1))
    return {}


def download(url, path):
    """Descarga con pausas: si Wikimedia pide esperar (429), espera y reintenta."""
    wait = 5
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as f:
                f.write(r.read())
            return None
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                ra = e.headers.get("Retry-After")
                pause = int(ra) if ra and ra.isdigit() else wait
                print(f"    Wikimedia pide esperar {pause}s")
                time.sleep(min(pause, 120))
                wait = min(wait * 2, 120)
                continue
            return f"HTTP {e.code}"
        except Exception as e:
            time.sleep(wait)
            last = str(e)
    return "demasiados reintentos"


def words_from_app():
    html = open("index.html", encoding="utf-8").read()
    m = re.search(r"^const RAW=(\".*\");$", html, re.M)
    if not m:
        sys.exit("No encontré la lista de palabras en index.html")
    raw = json.loads(m.group(1))
    out = []
    for line in raw.split("\n"):
        p = line.split("|")
        if len(p) >= 5 and not line.startswith("@"):
            out.append(p[1])
    return out


def slug(w):
    s = w.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def german_section(text):
    m = re.search(r"^==[^=].*\{\{Sprache\|Deutsch\}\}.*$", text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    n = re.search(r"^==[^=]", rest, re.M)
    return rest[: n.start()] if n else rest


def strip_html(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    return re.sub(r"\s+", " ", s).strip()


def main():
    words = words_from_app()
    idx_path = os.path.join(OUT, "index.json")
    index = json.load(open(idx_path, encoding="utf-8")) if os.path.exists(idx_path) else {}
    todo = [w for w in words if w not in index]
    print(f"{len(words)} palabras, {len(index)} ya tienen audio, buscando {len(todo)}")

    # 1) Wiktionary: nombre del archivo de audio de cada palabra
    found = {}
    for i in range(0, len(todo), 50):
        batch = todo[i : i + 50]
        d = api("https://de.wiktionary.org/w/api.php", {
            "action": "query", "prop": "revisions", "rvprop": "content",
            "rvslots": "main", "titles": "|".join(batch)})
        for page in d.get("query", {}).get("pages", []):
            revs = page.get("revisions")
            if not revs:
                continue
            text = revs[0]["slots"]["main"]["content"]
            sec = german_section(text)
            h = sec.find("{{Hörbeispiele}}")
            part = sec[h:] if h >= 0 else sec
            a = re.search(r"\{\{Audio\|([^|}]+)", part)
            if a:
                found[page["title"]] = a.group(1).strip()
        time.sleep(0.5)
    print(f"Wiktionary tiene grabación para {len(found)} de {len(todo)}")

    # 2) Commons: URL, autor y licencia
    names = {w: "File:" + f.replace("_", " ") for w, f in found.items()}
    info = {}
    titles = list(set(names.values()))
    for i in range(0, len(titles), 50):
        d = api("https://commons.wikimedia.org/w/api.php", {
            "action": "query", "prop": "imageinfo", "iiprop": "url|extmetadata",
            "iiextmetadatafilter": "Artist|LicenseShortName",
            "titles": "|".join(titles[i : i + 50])})
        q = d.get("query", {})
        norm = {n["from"]: n["to"] for n in q.get("normalized", [])}
        for page in q.get("pages", []):
            ii = page.get("imageinfo")
            if ii:
                info[page["title"]] = ii[0]
        for a, b in norm.items():
            if b in info:
                info[a] = info[b]
        time.sleep(0.5)

    # 3) Descargar y convertir a mp3
    ok = 0
    fails = collections.Counter()
    print(f"Commons dio datos de {sum(1 for t in names.values() if t in info)} archivos")
    for w, title in names.items():
        ii = info.get(title)
        if not ii:
            continue
        src = ii["url"]
        meta = ii.get("extmetadata", {})
        fname = slug(w) + ".mp3"
        tmp = os.path.join(OUT, "_tmp" + os.path.splitext(src)[1])
        try:
            err = download(src, tmp)
            if err:
                fails[err] += 1
                print("  falló", w, err)
                continue
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp,
                            "-ac", "1", "-ar", "44100", "-b:a", "64k",
                            os.path.join(OUT, fname)], check=True)
            index[w] = {
                "f": fname,
                "a": strip_html(meta.get("Artist", {}).get("value", "")),
                "l": strip_html(meta.get("LicenseShortName", {}).get("value", "")),
                "s": ii.get("descriptionurl", ""),
            }
            ok += 1
            print("  ok", w)
        except Exception as e:
            fails[type(e).__name__] += 1
            print("  falló", w, e)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        time.sleep(1.5)
        if ok and ok % 25 == 0:
            json.dump(index, open(idx_path, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)

    json.dump(index, open(idx_path, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    print(f"Listo: {ok} nuevas, {len(index)} palabras con audio en total")
    if fails:
        print("Fallos:", dict(fails))


if __name__ == "__main__":
    main()
