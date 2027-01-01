"""Sorties éclair (toutes les 5 min, lancé par veille.yml) : vinyles des groupes suivis qui viennent d'être mis
en vente ou de revenir en stock, même hors liste d'envies. Une seule requête par boutique Shopify : ses 250 derniers
produits. Anciens favoris Deezer : seulement les éditions limitées ou colorées."""
import gzip, json, os, time, urllib.request
from datetime import datetime, timedelta, timezone
from veille import bigcartel, norm, notify, UA, est_vinyle
from boutiques import actives
import jour
from frein import Frein
from exclus import exclus
from recap import LTD, NOT_ALBUM, album_hashes, currency, is_artist, is_colored, promo

ETAT = "eclair-etat.json"  # {boutique: {variante: 1 en stock / 0 épuisée}}, tous groupes confondus
AGE_MAX = 180  # jours : au-delà, un produit « nouveau » est un vieux produit remis en ligne (Impericon)
MAX_ALERTES = 5  # par passage ; le reste est regroupé
PAUSE = 1  # seconde entre deux boutiques
PAR_PASSAGE = 12  # boutiques de groupes lues à chaque passage, à tour de rôle (Shopify limite le total)


def derniers(store):
    req = urllib.request.Request(f"https://{store}/products.json?limit=250", headers={**UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=20) as r:
        b = r.read()
        return json.loads(gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b)["products"]


def cartel(store):
    """Boutique Big Cartel, mise au format des produits Shopify."""
    return [{"title": nom, "handle": "", "url": url, "images": [{"src": img}],
             "variants": [{"id": cle, "title": None, "available": dispo, "price": prix}]}
            for cle, nom, dispo, prix, url, img in bigcartel(store)]


def lire(boutiques, frein):
    """Les boutiques l'une après l'autre (Shopify n'aime pas les requêtes en parallèle) -> [(boutique, produits ou None)]."""
    lus = []
    for store, genre in boutiques:
        shopify = genre != "bigcartel"
        if shopify and frein.stop:
            lus.append((store, None))
            continue
        try:
            lus.append((store, derniers(store) if shopify else cartel(store)))
            if shopify:
                frein.lue()
        except Exception as e:
            print("[ERREUR]", store, e)
            lus.append((store, None))
            if shopify:
                frein.erreur(e)
        time.sleep(PAUSE)
    return lus


def variantes(p):
    """[(clé, libellé, en stock, prix)] des variantes vinyle d'un produit."""
    out = []
    for v in p.get("variants", []):
        vt = "" if v.get("title") in (None, "Default Title") else v["title"]
        texte = f"{p['title']} {vt}"
        if NOT_ALBUM.search(texte) or not est_vinyle(texte, p.get("product_type", "")):
            continue
        out.append((str(v["id"]), p["title"] + (f" ({vt})" if vt else ""), bool(v.get("available")), v.get("price")))
    return out


def vinyles_propres(groupes, erreurs, sauf=()):
    """Vinyles en stock dans les boutiques officielles de ces groupes (pour recap.py et favoris.py)."""
    noms = {norm(g): g for g in groupes}
    for store, b in actives().items():
        artist = noms.get(norm(b["g"]))
        if not artist or store in sauf:
            continue
        try:
            produits = cartel(store) if b["type"] == "bigcartel" else derniers(store)
        except Exception as e:
            erreurs.append(f"{store}: {e}")
            continue
        for p in produits:
            dispo = [v for v in variantes(p) if v[2]]
            if dispo:
                lien = p.get("url") or f"https://{store}/products/{p['handle']}"
                promo(lien, dispo[0][3], next((v.get("compare_at_price") for v in p["variants"] if str(v["id"]) == dispo[0][0]), None))
                yield store, artist, {
                    "cle": p["handle"] or p["url"], "titre": p["title"], "prix": dispo[0][3],
                    "url": lien,
                    "image": (p.get("images") or [{}])[0].get("src", "")}, any(is_colored(v[1]) for v in dispo)
        time.sleep(1)


def comparer(store, produits, vus, groupes, sauf, maintenant, proprio=None, attente=frozenset()):
    """Met « vus » à jour -> alertes. proprio : (groupe, ancien) si la boutique est celle d'un seul groupe. vus vide = premier passage dans cette boutique, sans alerte.
    attente : albums précommandés, pas encore reçus ; leurs éditions limitées ou colorées sont signalées."""
    premier, alertes = not vus, []
    vus["_"] = 1  # boutique déjà lue, même si elle n'avait aucun vinyle récent (sinon le premier passerait inaperçu)
    for p in produits:
        for cle, titre, dispo, prix in variantes(p):
            avant = vus.get(cle)
            vus[cle] = int(dispo)
            if premier or not dispo or avant == 1:
                continue
            if avant is None and "created_at" in p and datetime.fromisoformat(p["created_at"]) < maintenant - timedelta(days=AGE_MAX):
                continue
            nom, ancien = proprio or next(((g, a) for g, a in groupes if is_artist(p, g)), (None, False))
            hs = album_hashes(nom, titre) if nom else set()
            if not nom or hs & sauf:
                continue
            if (ancien or hs & attente) and not (is_colored(titre) or LTD.search(titre)):
                continue
            alertes.append({"g": nom, "t": titre, "prix": prix, "store": store, "retour": avant == 0, "precommande": bool(hs & attente),
                            "url": p.get("url") or f"https://{store}/products/{p['handle']}?variant={cle}",
                            "cle": f"{store}|{cle}", "image": (p.get("images") or [{}])[0].get("src", "")})
    return alertes


def main():
    cfg = json.load(open("recap-groupes.json", encoding="utf-8"))
    wl = json.load(open("watchlist.json", encoding="utf-8"))
    hors = exclus()
    groupes = {norm(g): (g, False) for g in cfg["groupes"]}
    for v in json.load(open("sorties-etat.json", encoding="utf-8")).values():
        groupes.setdefault(norm(v["a"]), (v["a"], bool(v.get("ancien"))))
    parnom = {k: g for k, g in groupes.items() if k and k not in hors}
    groupes = list(parnom.values())
    attente = set(cfg.get("attente", []))
    deja, envies = set(cfg["deja"]) - attente, set(cfg["envies"])
    propres = actives()
    tour = sorted(h for h in propres if h not in wl["boutiques"])
    n = max(1, -(-len(tour) // PAR_PASSAGE))
    boutiques = [(h, "shopify") for h in wl["boutiques"]] + [(h, propres[h]["type"]) for h in tour[int(time.time() // 300) % n::n]]
    etat = json.load(open(ETAT, encoding="utf-8")) if os.path.exists(ETAT) else {}
    frein = Frein()
    lus = lire(boutiques, frein)
    frein.fin(notify)
    alertes = []
    for store, produits in lus:
        if produits:
            # Les envies ont déjà leur alerte dans les boutiques lues par veille.py
            sauf = deja | envies if store in wl["boutiques"] else deja
            proprio = parnom.get(norm(propres[store]["g"]), (propres[store]["g"], False)) if store in propres else None
            alertes += comparer(store, produits, etat.setdefault(store, {}), groupes, sauf, datetime.now(timezone.utc), proprio, attente)
    json.dump(etat, open(ETAT, "w", encoding="utf-8"), indent=0, sort_keys=True)
    for a in alertes[:MAX_ALERTES]:
        titre = a["t"] if norm(a["g"]) in norm(a["t"]) else f"{a['g']} – {a['t']}"
        notify(("🔁 De retour : " if a["retour"] else "⚡ Vient de sortir : ") + titre[:80],
               f"{titre}\n{a['store']} · {a['prix']} {currency(a['store'])}{chr(10) + 'Album déjà précommandé' if a['precommande'] else ''}\nAppuie pour ouvrir la page.", a["url"])
    if len(alertes) > MAX_ALERTES:
        notify(f"⚡ {len(alertes) - MAX_ALERTES} autre(s) vinyle(s) à l'instant",
               "\n".join(f"• {a['g']} – {a['t'][:60]}" for a in alertes[MAX_ALERTES:MAX_ALERTES + 10]), alertes[MAX_ALERTES]["url"])
    jour.alertes([{"groupe": a["g"], "titre": a["t"], "prix": float(a["prix"] or 0) or None, "devise": currency(a["store"]),
                   "boutique": a["store"], "url": a["url"], "image": a["image"], "couleur": is_colored(a["t"]),
                   "ltd": bool(LTD.search(a["t"])), "officiel": a["store"] in propres or a["store"] in wl.get("officiels", []),
                   "retour": a["retour"], "precommande": a["precommande"], "cle": a["cle"]} for a in alertes],
                 lambda cle: etat.get(cle.split("|")[0], {}).get(cle.split("|", 1)[1]))
    print(f"{sum(p is not None for _, p in lus)}/{len(lus)} boutiques, {len(alertes)} alerte(s)")


if __name__ == "__main__":
    if os.environ.get("NTFY_TOPIC"):
        main()
