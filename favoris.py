"""Groupes que tu écoutes (chaque jour) : vinyles EN STOCK des favoris Deezer qui ne sont pas
encore suivis par le récap (anciens favoris, sans disque dans la collection).
Écrit docs/favoris.json, lu par la page ; la notif du matin est faite par favoris_notif.py."""
import json, os, time
from concurrent.futures import ThreadPoolExecutor
from veille import norm, search, VINYL, get_json
from exclus import exclus
from recap import (DEEZER_USER, LTD, NOT_ALBUM, album_hashes, core, currency, emp_artist, is_artist,
                   is_colored, prestashop, same_album, woocommerce)

PAGE = "docs/favoris.json"
# Boutiques européennes seulement : ces groupes sont des idées, pas une veille complète
SHOPIFY = ["www.impericon.com", "kingsroadmerch.eu", "europe.unfdstore.com"]
ECHECS_MAX = 3  # erreurs de suite avant d'abandonner une boutique
# Autres groupes au nom presque identique : début de titre à ignorer
HOMONYMES = ("barren?",)  # punk français, rien à voir avec BARREN


def favoris(cfg, suivis):
    """Favoris Deezer hors groupes déjà cherchés par recap.py (même id Deezer ou même nom)."""
    noms = {norm(g) for g in cfg["groupes"]} | exclus()
    base = set(cfg.get("favs_base", []))
    out, url = {}, f"https://api.deezer.com/user/{DEEZER_USER}/artists?limit=100"
    while url:
        page = get_json(url)
        if "data" not in page:
            raise RuntimeError(f"favoris Deezer illisibles : {page}")
        for a in page["data"]:
            nom = a["name"].strip()
            # Hors favs_base = favori récent, déjà pris par recap.py
            if a["id"] in base and str(a["id"]) not in suivis and norm(nom) and norm(nom) not in noms:
                out[norm(nom)] = nom
        url = page.get("next")
    return sorted(out.values(), key=str.lower)


def shopify(store, artist):
    out = []
    for p in search(store, f"{artist} vinyl"):
        t = p.get("title", "")
        if (p.get("available") and is_artist(p, artist) and VINYL.search(f"{t} {p.get('type', '')}")
                and not NOT_ALBUM.search(t)):
            handle = p["url"].split("/products/")[1].split("?")[0]
            out.append((f"{store}|{handle}", t, float(p.get("price") or 0), f"https://{store}/products/{handle}",
                        p.get("image") or ""))
    return out


def sources(wl):
    """[(boutique, fonction de recherche par groupe)]"""
    src = [(s, lambda a, s=s: shopify(s, a)) for s in SHOPIFY if s in wl["boutiques"]]
    src.append(("emp", emp_artist))
    src += [(s, lambda a, s=s: woocommerce(s, a)) for s in wl.get("woocommerce", [])]
    src += [(s, lambda a, s=s: prestashop(s, a)) for s in wl.get("prestashop", [])]
    return src


def parcourir(store, chercher, groupes):
    """Cherche tous les groupes dans une boutique -> ([(groupe, article)], en panne ?)"""
    lus, echecs = [], 0
    for artist in groupes:
        try:
            lus += [(artist, it) for it in chercher(artist)]
            echecs = 0
        except Exception as e:
            print("[ERREUR]", store, artist, e)
            echecs += 1
            if echecs >= ECHECS_MAX:
                return lus, True
        time.sleep(0.3)
    return lus, False


def main():
    cfg = json.load(open("recap-groupes.json", encoding="utf-8"))
    wl = json.load(open("watchlist.json", encoding="utf-8"))
    # Ids des groupes de recap.py (les anciens favoris ont aussi leurs annonces dans cet état)
    suivis = {i for i, v in json.load(open("sorties-etat.json", encoding="utf-8")).items() if not v.get("ancien")}
    avant = json.load(open(PAGE, encoding="utf-8")) if os.path.exists(PAGE) else None
    exclus = set(cfg["deja"]) | set(cfg["envies"])
    groupes = favoris(cfg, suivis)
    print(len(groupes), "groupes :", ", ".join(groupes))

    # Une file par boutique : elles avancent en parallèle, chacune garde son rythme tranquille
    src = sources(wl)
    with ThreadPoolExecutor(len(src)) as ex:
        resultats = list(ex.map(lambda s: (s[0], *parcourir(*s, groupes)), src))
    found, pannes = {}, []
    for store, lus, panne in resultats:
        if panne:
            pannes.append(store)
        for artist, (_, titre, prix, url, image) in lus:
            if titre.lower().startswith(HOMONYMES):
                continue
            if album_hashes(artist, titre, album=titre.split(" – ")[0] if store == "emp" else None) & exclus:
                continue
            couleur = is_colored(titre) or (store == "emp" and "(" in titre)
            found[url] = {"groupe": artist, "titre": titre, "prix": prix or None,
                          "devise": currency(store) if store in SHOPIFY else "EUR", "boutique": store, "url": url,
                          "image": image, "couleur": couleur, "ltd": bool(LTD.search(titre)),
                          "core": core(artist, titre)}

    # Standard (noir) seulement s'il n'existe aucune variante colorée du même album en stock
    colores = [v for v in found.values() if v["couleur"]]
    items = [v for v in found.values() if v["couleur"] or not any(
        o["groupe"] == v["groupe"] and same_album(o["core"], v["core"]) for o in colores)]
    # Boutique en panne : on garde ce qu'on y avait vu la dernière fois
    anciens = avant["items"] if avant else []
    items += [v for v in anciens if v["boutique"] in pannes and v["url"] not in found and v["groupe"] in groupes]
    connus = {v["url"] for v in anciens}
    for v in items:
        v.pop("core", None)
        v["nouveau"] = avant is not None and v["url"] not in connus
    # Limitées colorées d'abord, puis colorées, puis standard
    items.sort(key=lambda v: (v["groupe"].lower(), -(v["couleur"] + (v["couleur"] and v["ltd"])), v["prix"] or 999))
    data = {"date": time.strftime("%d/%m/%Y"), "groupes": len(groupes), "items": items, "erreurs": pannes}
    json.dump(data, open(PAGE, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"{len(items)} vinyles en stock, {len({v['groupe'] for v in items})} groupes, pannes : {pannes}")


if __name__ == "__main__":
    main()
