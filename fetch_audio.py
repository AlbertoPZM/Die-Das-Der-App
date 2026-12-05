#!/usr/bin/env python3
"""Descarga grabaciones reales de Wikimedia Commons para las palabras de la app.

Busca cada sustantivo en el Wiktionary alemán, toma la primera grabación de su
sección "Hörbeispiele", la descarga de Commons, la convierte a mp3 y guarda
audio/<palabra>.mp3 más audio/index.json con autor y licencia de cada archivo.
Se puede correr varias veces: solo descarga lo que falta.
"""
import json, os, re, subprocess, sys, time, urllib.parse, urllib.request

UA = "DerDieDasStudyApp/1.0 (personal study app; GitHub Actions)"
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
            if h < 0:
                continue
            line = sec[h : sec.find("\n", h) if sec.find("\n", h) > 0 else None]
            a = re.search(r"\{\{Audio\|([^|}]+)", line)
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
    for w, title in names.items():
        ii = info.get(title)
        if not ii:
            continue
        src = ii["url"]
        meta = ii.get("extmetadata", {})
        fname = slug(w) + ".mp3"
        tmp = os.path.join(OUT, "_tmp" + os.path.splitext(src)[1])
        try:
            req = urllib.request.Request(src, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                f.write(r.read())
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
            print("  falló", w, e)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        time.sleep(0.2)

    json.dump(index, open(idx_path, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    print(f"Listo: {ok} nuevas, {len(index)} palabras con audio en total")


if __name__ == "__main__":
    main()
