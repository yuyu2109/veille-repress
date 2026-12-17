"""Récap quotidien : vinyles EN STOCK des groupes de la collection, hors albums déjà
possédés ou déjà surveillés par la veille express. Écrit recap.md et envoie une notif."""
import hashlib, json, os, re, time
from veille import norm, search, VINYL, notify

REPO = os.environ.get("GITHUB_REPOSITORY", "yuyu2109/veille-repress")
NOT_ALBUM = re.compile(r"\b(shirt|tee|hoodie|cd|cassette|tape|poster|patch|beanie|bundle|slipmat|hat|cap|zip|longsleeve|sweat)\b", re.I)


def h(a, t):
    return hashlib.sha1(f"{norm(a)}|{norm(t)}".encode()).hexdigest()[:16]


def album_hashes(artist, title):
    """Empreintes de tous les bouts de titre (pour reconnaître un album possédé sans l'écrire en clair)."""
    w = norm(re.sub(r"[(\[].*?[)\]]", " ", title)).split()
    return {h(artist, " ".join(w[i:j])) for i in range(len(w)) for j in range(i + 1, min(len(w), i + 9) + 1)}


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
                if hs & deja or hs & envies:
                    continue
                handle = p["url"].split("/products/")[1].split("?")[0]
                found[f"{store}|{handle}"] = {"groupe": artist, "titre": t, "prix": p.get("price"),
                                              "url": f"https://{store}/products/{handle}"}
            time.sleep(0.3)

    new = [k for k in found if old is not None and k not in old]
    lines = [f"# Récap vinyles du {time.strftime('%d/%m/%Y')}", "",
             f"{len(found)} vinyle(s) en stock de tes groupes, hors albums que tu as déjà. 🆕 = nouveau depuis hier.", ""]
    for artist in cfg["groupes"]:
        items = sorted((k, v) for k, v in found.items() if v["groupe"] == artist)
        if not items:
            continue
        lines.append(f"## {artist}")
        for k, v in items:
            shop = k.split("|")[0]
            lines.append(f"- {'🆕 ' if k in new else ''}[{v['titre']}]({v['url']}) · {shop} · {v['prix']}")
        lines.append("")
    if errors:
        lines += ["---", "Boutiques en erreur : " + ", ".join(sorted({e.split(':')[0] for e in errors}))]
    open("recap.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    json.dump(sorted(found), open("recap-etat.json", "w"), indent=0)

    link = f"https://github.com/{REPO}/blob/main/recap.md"
    if old is None:
        notify("Récap vinyles activé", f"{len(found)} vinyles en stock de tes groupes (hors albums possédés). Appuie pour voir la liste.", link, prio="default")
    elif new:
        top = "\n".join(f"• {found[k]['groupe']} – {found[k]['titre'][:60]}" for k in new[:8])
        more = f"\n… et {len(new) - 8} autre(s)" if len(new) > 8 else ""
        notify(f"Récap vinyles : {len(new)} nouveauté(s)", top + more, link, prio="default")
    print(f"{len(found)} en stock, {len(new)} nouveaux, {len(errors)} erreurs")


if __name__ == "__main__":
    main()
