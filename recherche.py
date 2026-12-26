"""Recherche manuelle d'un artiste depuis la page (onglet « Chercher »), comme s'il était suivi : vinyles en stock dans
toutes les boutiques du récap, boutique officielle et derniers albums. La page étant statique, elle prépare un ticket
GitHub (« chercher : Nom [id Deezer] ») ; recherche.yml lance ce script, puis la page lit docs/recherche.json.
Usage : recherche.py chercher <résultat>   puis   recherche.py sauver <résultat> (relançable après un git reset)."""
import json, os, re, sys, time, urllib.error, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from veille import norm, get_json, bigcartel
from recap import (LTD, AVANT, NOT_ALBUM, album_hashes, core, currency, emp_artist, is_colored, noir_standard, preciser_couleurs, prestashop, same_album,
                   woocommerce)
from favoris import HOMONYMES, shopify
from sorties import IGNORE
import boutiques, eclair

PAGE = "docs/recherche.json"
LIGNE = re.compile(r"^\W*chercher\s*:\s*(.+?)\s*(?:\[(\d+)\])?\s*$", re.I)
GARDEES = 8  # recherches conservées sur la page


def demande(ticket):
    for ligne in ticket.splitlines():
        m = LIGNE.match(ligne)
        if m:
            return m.group(1)[:80], m.group(2)
    return None, None


def artiste(nom, dz):
    """Fiche Deezer : par id si la page l'a donné, sinon même nom avec le plus de fans, sinon premier résultat."""
    if dz:
        a = get_json(f"https://api.deezer.com/artist/{dz}")
        if a.get("id"):
            return a
    r = get_json("https://api.deezer.com/search/artist?q=" + urllib.parse.quote(nom)).get("data", [])
    memes = [a for a in r if norm(a["name"]) == norm(nom)]
    return max(memes, key=lambda a: a.get("nb_fan", 0)) if memes else (r[0] if r else None)


def albums(dz):
    """Les 4 derniers albums ou EP, annoncés compris."""
    r = get_json(f"https://api.deezer.com/artist/{dz}/albums?limit=100").get("data", [])
    r = [a for a in r if a.get("record_type") in ("album", "ep") and not IGNORE.search(a["title"])]
    r.sort(key=lambda a: a.get("release_date") or "", reverse=True)
    return [{"t": a["title"], "type": a["record_type"], "sortie": a.get("release_date"),
             "url": f"https://www.deezer.com/album/{a['id']}", "image": a.get("cover_medium", "")} for a in r[:4]]


def lire(store, chercher, nom):
    """-> [(boutique, article)], boutique en panne ou None. Un seul nouvel essai si la boutique demande de ralentir."""
    for essai in range(2):
        try:
            return [(store, it) for it in chercher(nom)], None
        except Exception as e:
            print("[ERREUR]", store, e)
            if essai or getattr(e, "code", None) != 429:
                return [], store
            delai = e.headers.get("Retry-After", "")
            time.sleep(min(int(delai) if delai.isdigit() else 15, 30))


def officielle(nom):
    """Boutique du groupe : déjà connue, sinon cherchée avec sa fiche Discogs -> (hôte, type) ou None."""
    liste = boutiques.charger(boutiques.LISTE)
    for h, v in liste.items():
        if norm(v["g"]) == norm(nom) and not v.get("non"):
            return h, v["type"]
    for h in boutiques.candidats(nom, boutiques.sites(nom)):
        t = None if h in liste else boutiques.lisible(h)
        if t:
            return h, t
    return None


def articles_officiels(h, genre):
    """Vinyles en stock de la boutique du groupe, au format des autres boutiques."""
    out = []
    for p in eclair.cartel(h) if genre == "bigcartel" else eclair.derniers(h):
        dispo = [v for v in eclair.variantes(p) if v[2]]
        if dispo:
            url = p.get("url") or f"https://{h}/products/{p['handle']}"
            out.append((f"{h}|{p['handle'] or url}", p["title"], float(dispo[0][3] or 0), url,
                        (p.get("images") or [{}])[0].get("src", ""), any(is_colored(v[1]) for v in dispo)))
    return out


def chercher(nom, dz=None):
    cfg = json.load(open("recap-groupes.json", encoding="utf-8"))
    wl = json.load(open("watchlist.json", encoding="utf-8"))
    demandee = nom
    a = artiste(nom, dz)
    if a:
        nom = a["name"].strip()
    # Une boutique d'un seul groupe ne sert à rien pour les autres
    seules = {h for h, v in boutiques.charger(boutiques.LISTE).items() if norm(v["g"]) != norm(nom)}

    def file_shopify():
        """Boutique officielle puis boutiques communes, l'une après l'autre (Shopify limite le total)."""
        out, off = [], None
        try:
            off = officielle(nom)
        except Exception as e:
            print("[ERREUR] boutique officielle", e)
        if off:
            out.append(lire(off[0], lambda _: articles_officiels(*off), nom))
        for s in wl["boutiques"]:
            if s not in seules and not (off and s == off[0]):
                out.append(lire(s, lambda x, s=s: shopify(s, x), nom))
                time.sleep(0.5)
        return out, off

    autres = [("emp", emp_artist)]
    autres += [(s, lambda x, s=s: woocommerce(s, x)) for s in wl.get("woocommerce", [])]
    autres += [(s, lambda x, s=s: prestashop(s, x)) for s in wl.get("prestashop", [])]
    with ThreadPoolExecutor(len(autres) + 1) as ex:
        shop = ex.submit(file_shopify)
        res = list(ex.map(lambda s: lire(*s, nom), autres))
        lus, off = shop.result()
    res = lus + res

    connus, items, masques = set(cfg["deja"]) | set(cfg["envies"]), {}, 0
    for store, (cle, titre, prix, url, image, *coul) in (x for r, _ in res for x in r):
        est_off = bool(off) and store == off[0]
        if NOT_ALBUM.search(titre) or titre.lower().startswith(HOMONYMES) or url in items:
            continue
        if album_hashes(nom, titre, album=titre.split(" – ")[0] if store == "emp" else None) & connus:
            masques += 1
            continue
        shopify_ = est_off or store in wl["boutiques"]
        items[url] = {"groupe": nom, "titre": titre, "prix": prix or None, "devise": currency(store) if shopify_ else "EUR",
                      "boutique": store, "url": url, "image": image, "ltd": bool(LTD.search(titre)),
                      "couleur": coul[0] if coul else is_colored(titre) or (store == "emp" and "(" in titre),
                      "officiel": est_off or store in wl.get("officiels", []), "cle": cle}
        if url in AVANT:
            items[url]["avant"] = AVANT[url]
    c = {u: core(nom, v["titre"]) for u, v in items.items()}  # avant d'ajouter les couleurs au titre
    preciser_couleurs(items.values(), set(wl["boutiques"]) | ({off[0]} if off else set()))
    # Standard (noir) seulement s'il n'existe aucune variante colorée du même album en stock, comme le récap
    garde = [v for u, v in items.items() if v["couleur"] or not noir_standard(v["titre"]) or
             not any(o["couleur"] and same_album(c[w], c[u]) for w, o in items.items())]
    garde.sort(key=lambda v: (-(v["couleur"] + (v["couleur"] and v["ltd"])), v["prix"] or 999))

    suivis = cfg["groupes"] + [v["a"] for v in json.load(open("sorties-etat.json", encoding="utf-8")).values()]
    r = {"nom": nom, "demande": demandee, "id": a["id"] if a else None, "t": int(time.time() * 1000), "items": garde,
         "image": a.get("picture_medium", "") if a else "", "fans": a.get("nb_fan") if a else None, "albums": [],
         "masques": masques, "erreurs": sorted(p for _, p in res if p), "suivi": norm(nom) in map(norm, suivis)}
    if off:
        r["officielle"] = {"h": off[0], "type": off[1]}
    if a:
        try:
            r["albums"] = albums(a["id"])
        except Exception as e:
            print("[ERREUR] albums", e)
    return r


def recherches():
    return json.load(open(PAGE, encoding="utf-8"))["recherches"] if os.path.exists(PAGE) else []


def main(action, fichier):
    if action == "chercher":
        nom, dz = demande(os.environ.get("TICKET", ""))
        if not nom:
            sys.exit("Aucun artiste dans le ticket")
        r = chercher(nom, dz)
        json.dump(r, open(fichier, "w", encoding="utf-8"), ensure_ascii=False)
        print(f"{r['nom']} : {len(r['items'])} vinyles, {r['masques']} masqués, pannes : {r['erreurs']}")
    else:
        r = json.load(open(fichier, encoding="utf-8"))
        L = [r] + [x for x in recherches() if norm(x["nom"]) != norm(r["nom"]) or x["id"] != r["id"]]
        json.dump({"recherches": L[:GARDEES]}, open(PAGE, "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    main(*sys.argv[1:3])
