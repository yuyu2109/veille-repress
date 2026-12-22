"""Sorties éclair (toutes les 5 min, lancé par veille.yml) : vinyles des groupes suivis qui viennent d'être mis
en vente ou de revenir en stock, même hors liste d'envies. Une seule requête par boutique Shopify : ses 250 derniers
produits. Anciens favoris Deezer : seulement les éditions limitées ou colorées."""
import gzip, json, os, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from veille import norm, notify, UA, VINYL
from exclus import exclus
from recap import LTD, NOT_ALBUM, album_hashes, currency, is_artist, is_colored

ETAT = "eclair-etat.json"  # {boutique: {variante: 1 en stock / 0 épuisée}}, tous groupes confondus
AGE_MAX = 180  # jours : au-delà, un produit « nouveau » est un vieux produit remis en ligne (Impericon)
MAX_ALERTES = 5  # par passage ; le reste est regroupé


def derniers(store):
    req = urllib.request.Request(f"https://{store}/products.json?limit=250", headers={**UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=20) as r:
        b = r.read()
        return json.loads(gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b)["products"]


def lire(store):
    try:
        return store, derniers(store)
    except Exception as e:
        print("[ERREUR]", store, e)
        return store, None


def variantes(p):
    """[(clé, libellé, en stock, prix)] des variantes vinyle d'un produit."""
    out = []
    for v in p.get("variants", []):
        vt = "" if v.get("title") in (None, "Default Title") else v["title"]
        texte = f"{p['title']} {vt}"
        if NOT_ALBUM.search(texte) or not VINYL.search(f"{texte} {p.get('product_type', '')}"):
            continue
        out.append((str(v["id"]), p["title"] + (f" ({vt})" if vt else ""), bool(v.get("available")), v.get("price")))
    return out


def comparer(store, produits, vus, groupes, sauf, maintenant):
    """Met « vus » à jour -> alertes. vus vide = premier passage dans cette boutique, sans alerte."""
    premier, alertes = not vus, []
    vus["_"] = 1  # boutique déjà lue, même si elle n'avait aucun vinyle récent (sinon le premier passerait inaperçu)
    for p in produits:
        for cle, titre, dispo, prix in variantes(p):
            avant = vus.get(cle)
            vus[cle] = int(dispo)
            if premier or not dispo or avant == 1:
                continue
            if avant is None and datetime.fromisoformat(p["created_at"]) < maintenant - timedelta(days=AGE_MAX):
                continue
            nom, ancien = next(((g, a) for g, a in groupes if is_artist(p, g)), (None, False))
            if not nom or album_hashes(nom, titre) & sauf:
                continue
            if ancien and not (is_colored(titre) or LTD.search(titre)):
                continue
            alertes.append({"g": nom, "t": titre, "prix": prix, "store": store, "retour": avant == 0,
                            "url": f"https://{store}/products/{p['handle']}?variant={cle}"})
    return alertes


def main():
    cfg = json.load(open("recap-groupes.json", encoding="utf-8"))
    wl = json.load(open("watchlist.json", encoding="utf-8"))
    hors = exclus()
    groupes = {norm(g): (g, False) for g in cfg["groupes"]}
    for v in json.load(open("sorties-etat.json", encoding="utf-8")).values():
        groupes.setdefault(norm(v["a"]), (v["a"], bool(v.get("ancien"))))
    groupes = [g for k, g in groupes.items() if k and k not in hors]
    sauf = set(cfg["deja"]) | set(cfg["envies"])  # possédés ; les envies ont déjà leur alerte (veille.py)
    etat = json.load(open(ETAT, encoding="utf-8")) if os.path.exists(ETAT) else {}
    with ThreadPoolExecutor(4) as ex:
        lus = list(ex.map(lire, wl["boutiques"]))
    alertes = []
    for store, produits in lus:
        if produits:
            alertes += comparer(store, produits, etat.setdefault(store, {}), groupes, sauf, datetime.now(timezone.utc))
    json.dump(etat, open(ETAT, "w", encoding="utf-8"), indent=0, sort_keys=True)
    for a in alertes[:MAX_ALERTES]:
        titre = a["t"] if norm(a["g"]) in norm(a["t"]) else f"{a['g']} – {a['t']}"
        notify(("🔁 De retour : " if a["retour"] else "⚡ Vient de sortir : ") + titre[:80],
               f"{titre}\n{a['store']} · {a['prix']} {currency(a['store'])}\nAppuie pour ouvrir la page.", a["url"])
    if len(alertes) > MAX_ALERTES:
        notify(f"⚡ {len(alertes) - MAX_ALERTES} autre(s) vinyle(s) à l'instant",
               "\n".join(f"• {a['g']} – {a['t'][:60]}" for a in alertes[MAX_ALERTES:MAX_ALERTES + 10]), alertes[MAX_ALERTES]["url"])
    print(f"{sum(p is not None for _, p in lus)}/{len(lus)} boutiques, {len(alertes)} alerte(s)")


if __name__ == "__main__":
    if os.environ.get("NTFY_TOPIC"):
        main()
