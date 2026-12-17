"""Récap quotidien : vinyles EN STOCK des groupes de la collection, hors albums déjà
possédés ou déjà surveillés par la veille express. Écrit recap.md et envoie une notif."""
import hashlib, json, os, re, time
from datetime import datetime, timezone
from veille import norm, search, VINYL, notify, get_json, bigcartel, bandcamp

OFFICIELS = {"silentplanetmerch.com", "architectsofficial.com", "lornashoreband.com"}
LTD = re.compile(r"\bltd\b|limited|limitée|exclusive|numbered|only \d+", re.I)
PAGE_URL = "https://yuyu2109.github.io/veille-repress/"
NOUVEAUTE_JOURS = 30  # un album déjà possédé reste listé si la variante est en ligne depuis moins de 30 jours
COLOR = re.compile(r"colou?r|splatter|marbl|clear|transparent|translucent|galaxy|picture|pearl|smoke|swirl|split|"
                   r"cloudy|neon|glow|coke bottle|half|ripple|melt|eco mix|sunrise|liquid|"
                   r"red|blue|green|yellow|orange|pink|purple|violet|white|silver|gold|bone|cream|teal|turquoise|grey|gray", re.I)
FORMAT_WORDS = set("vinyl vinyle lp 2lp 2xlp 2x 12 inch 7 10 ltd limited edition colored coloured black standard "
                   "deluxe exclusive version the a of and w with".split())

REPO = os.environ.get("GITHUB_REPOSITORY", "yuyu2109/veille-repress")
NOT_ALBUM = re.compile(r"\b(shirt|tee|hoodie|cd|cassette|tape|poster|patch|beanie|bundle|slipmat|hat|cap|zip|longsleeve|sweat)\b", re.I)


def h(a, t):
    return hashlib.sha1(f"{norm(a)}|{norm(t)}".encode()).hexdigest()[:16]


def album_hashes(artist, title):
    """Empreintes de tous les bouts de titre (pour reconnaître un album possédé sans l'écrire en clair)."""
    # On retire « Groupe - » / « GROUPE ‘ » en tête, sinon un album éponyme possédé masquerait tout le groupe
    title = re.sub(r"(?i)^\s*" + re.escape(artist) + r"\s*[-–—‘'\":]+", " ", title)
    w = norm(re.sub(r"[(\[].*?[)\]]", " ", title)).split()
    return {h(artist, " ".join(w[i:j])) for i in range(len(w)) for j in range(i + 1, min(len(w), i + 9) + 1)}


def is_colored(title):
    t = re.sub(r"(?i)\bblack\b", "", title)
    return bool(COLOR.search(t))


def core(artist, title):
    """Mots qui identifient l'album (sans le groupe, le format ni la couleur)."""
    w = set(norm(title).split()) - set(norm(artist).split()) - FORMAT_WORDS
    return {x for x in w if not COLOR.fullmatch(x)}


def same_album(a, b):
    if not a or not b:
        return False
    return len(a & b) / min(len(a), len(b)) >= 0.7


def is_recent(store, handle):
    try:
        d = get_json(f"https://{store}/products/{handle}.js")
        c = datetime.fromisoformat(d["created_at"])
        return (datetime.now(timezone.utc) - c).days < NOUVEAUTE_JOURS
    except Exception:
        return False


_CUR = {}


def currency(store):
    if store not in _CUR:
        try:
            _CUR[store] = get_json(f"https://{store}/cart.js").get("currency", "")
        except Exception:
            _CUR[store] = {"www.emp-online.fr": "EUR"}.get(store, "")
    return _CUR[store]


def write_page(found, new, gone, errors):
    """docs/data.json, lu par docs/index.html (GitHub Pages)."""
    os.makedirs("docs", exist_ok=True)
    items = []
    for k, v in found.items():
        store = k.split("|")[0]
        try:
            prix = float(v["prix"])
        except (TypeError, ValueError):
            prix = None
        items.append({"groupe": v["groupe"], "titre": v["titre"], "prix": prix, "devise": currency(store),
                      "boutique": store, "url": v["url"], "image": v.get("image", ""),
                      "couleur": v["couleur"], "ltd": bool(LTD.search(v["titre"])), "nouveau": k in new,
                      "possede": v["possede"], "officiel": v.get("officiel", False)})
    data = {"date": time.strftime("%d/%m/%Y"), "heure": time.strftime("%H:%M", time.gmtime()),
            "items": items, "plus_en_stock": len(gone),
            "erreurs": sorted({e.split(":")[0] for e in errors})}
    json.dump(data, open("docs/data.json", "w", encoding="utf-8"), ensure_ascii=False)


def is_artist(prod, artist):
    a = norm(artist)
    if norm(prod.get("vendor", "")) == a:
        return True
    # Sinon le titre doit commencer par « Groupe - », « Groupe ‘ », « Groupe ( »…
    raw = prod.get("title", "").lower()
    return bool(re.match(re.escape(artist.lower()) + r"\s*[-–—‘'\"(:]", raw))


def main():
    if not os.environ.get("NTFY_TOPIC"):
        print("Secret NTFY_TOPIC absent.")
        return
    cfg = json.load(open("recap-groupes.json", encoding="utf-8"))
    shops = json.load(open("watchlist.json", encoding="utf-8"))["boutiques"]
    deja, envies = set(cfg["deja"]), set(cfg["envies"])
    old = json.load(open("recap-etat.json")) if os.path.exists("recap-etat.json") else None
    found, errors = {}, []
    for store in shops:
        for artist in cfg["groupes"]:
            try:
                prods = search(store, f"{artist} vinyl")
            except Exception as e:
                errors.append(f"{store}: {e}")
                break
            for p in prods:
                if not p.get("available") or not is_artist(p, artist):
                    continue
                t = p.get("title", "")
                if not VINYL.search(f"{t} {p.get('type', '')}") or NOT_ALBUM.search(t):
                    continue
                hs = album_hashes(artist, t)
                handle = p["url"].split("/products/")[1].split("?")[0]
                if hs & envies:
                    continue
                recent = False
                if hs & deja:
                    if not is_recent(store, handle):
                        continue  # album déjà possédé, quelle que soit la variante
                    recent = True
                found[f"{store}|{handle}"] = {"groupe": artist, "titre": t, "prix": p.get("price"),
                                              "url": f"https://{store}/products/{handle}",
                                              "couleur": is_colored(t), "core": sorted(core(artist, t)),
                                              "possede": recent, "image": p.get("image") or "",
                                              "officiel": store in OFFICIELS}
            time.sleep(0.3)

    # Merch officiels Big Cartel (un seul groupe par boutique)
    wl = json.load(open("watchlist.json", encoding="utf-8"))
    diag = []
    officiels = [(s, g, bigcartel) for s, g in wl.get("bigcartel", {}).items()] + \
                [(s, g, bandcamp) for s, g in wl.get("bandcamp", {}).items()]
    for store, artist, lire in officiels:
        try:
            items = lire(store)
        except Exception as e:
            errors.append(f"{store}: {e}")
            continue
        diag.append(f"{store}: {len(items)} vinyle(s) vu(s), {sum(1 for i in items if i[2])} en stock")
        for key, name, avail, price, url, *rest in items:
            if not avail or NOT_ALBUM.search(name):
                continue
            hs = album_hashes(artist, name)
            if hs & envies or hs & deja:
                continue
            k = key if lire is bandcamp else "|".join(key.split("|")[:2])
            found[k] = {"groupe": artist, "titre": name, "prix": price, "url": url,
                        "couleur": is_colored(name), "core": sorted(core(artist, name)), "possede": False,
                        "image": rest[0] if rest else "", "officiel": True}

    # Standard (noir) seulement s'il n'existe aucune variante colorée du même album en stock
    for k in [k for k, v in found.items() if not v["couleur"]]:
        v = found[k]
        if any(o["couleur"] and o["groupe"] == v["groupe"] and same_album(set(o["core"]), set(v["core"]))
               for o in found.values()):
            del found[k]

    new = [k for k in found if old is not None and k not in old]
    lines = [f"# Récap vinyles du {time.strftime('%d/%m/%Y')}", "",
             f"{len(found)} vinyle(s) en stock de tes groupes, hors albums que tu as déjà. 🔁 = album que tu as déjà, mais variante mise en ligne il y a moins de 30 jours. Noir/standard affiché seulement s'il n'y a pas de version couleur en stock.", ""]
    gone = sorted(k for k in (old or []) if k not in found)
    lines.append(f"## 🆕 Nouveautés depuis le dernier récap ({len(new)})")
    lines.append("")
    if new:
        for k in sorted(new, key=lambda k: (found[k]["groupe"], found[k]["titre"])):
            v = found[k]
            lines.append(f"- **{v['groupe']}** · [{v['titre']}]({v['url']}) · {k.split('|')[0]} · {v['prix']}"
                         + (" 🔁" if v["possede"] else ""))
    else:
        lines.append("Rien de nouveau aujourd'hui.")
    lines.append("")
    if gone:
        lines.append(f"<details><summary>Plus en stock depuis le dernier récap ({len(gone)})</summary>\n")
        lines += [f"- {g.split('|')[1]} · {g.split('|')[0]}" for g in gone]
        lines += ["", "</details>", ""]
    lines += ["---", "", "# Tout ce qui est en stock", ""]
    for artist in cfg["groupes"]:
        items = sorted((k, v) for k, v in found.items() if v["groupe"] == artist)
        if not items:
            continue
        lines.append(f"## {artist}")
        for k, v in items:
            shop = k.split("|")[0]
            tag = ("🆕 " if k in new else "") + ("🔁 " if v["possede"] else "")
            lines.append(f"- {tag}[{v['titre']}]({v['url']}) · {shop} · {v['prix']}")
        lines.append("")
    if errors:
        lines += ["---", "Boutiques en erreur : " + ", ".join(sorted({e.split(':')[0] for e in errors}))]
    lines += ["", "<details><summary>Shops officiels lus</summary>", ""] + [f"- {d}" for d in diag] + ["", "</details>"]
    write_page(found, new, gone, errors)
    open("recap.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    json.dump(sorted(found), open("recap-etat.json", "w"), indent=0)

    link = PAGE_URL
    if old is None:
        notify("Récap vinyles activé", f"{len(found)} vinyles en stock de tes groupes (hors albums possédés). Appuie pour voir la liste.", link, prio="default")
    elif new:
        top = "\n".join(f"• {found[k]['groupe']} – {found[k]['titre'][:60]}" for k in new[:8])
        more = f"\n… et {len(new) - 8} autre(s)" if len(new) > 8 else ""
        notify(f"Récap vinyles : {len(new)} nouveauté(s)", top + more, link, prio="default")
    print(f"{len(found)} en stock, {len(new)} nouveaux, {len(errors)} erreurs")


if __name__ == "__main__":
    main()
