"""Bons plans (chaque jour, lancé par recap.yml) : offres et codes promo affichés sur la page d'accueil des
boutiques suivies. Écrit docs/promos.json, lu par l'onglet « Bons plans » de la page. Les disques soldés, eux,
viennent de recap.py et favoris.py (champ « avant »)."""
import html, json, os, re, time
from concurrent.futures import ThreadPoolExecutor
from boutiques import actives
from exclus import exclus
from veille import get_html, norm

PAGE = "docs/promos.json"
MAX_PAR_BOUTIQUE = 4
POURCENT = r"(?<!\d)\d{1,2}\s?%"
OFFRE = re.compile(
    rf"(extra|up to|save|get|enjoy|jusqu.{{1,3}}|profite[zr]?|remise|rabais|réduction|-)\s*(an?\s|de\s|d.une\s\w+\sde\s|à\s)?(extra\s)?-?\s?{POURCENT}"
    rf"|{POURCENT}\s*(extra\s)?(off\b|discount|de (remise|réduction|rabais)|sur\b)"
    r"|\b(black friday|cyber|holiday|x-?mas|christmas|winter|summer|spring|boxing day|warehouse|clearance|flash|end of year|new year)\b.{0,20}\b(sales?|deals?)\b"
    r"|\bsoldes d|ventes? flash|code promo|\bbuy \d.{0,15}get \d"
    r"|free (\w+ )?shipping|livraison (gratuite|offerte)|(frais de port|port) (offerts?|gratuits?)", re.I)
# Le mot « code » dans n'importe quelle casse, mais le code lui-même en majuscules
CODE = re.compile(r"(?i:\b(?:code|coupon)\b(?:\s+promo)?)\s*[:«\"“']?\s*([A-Z][A-Z0-9_-]{3,})\b")
BIENVENUE = re.compile(r"newsletter|sign.?up|subscri|abonn|inscri|first order|première commande|e-?mail|\bsms\b|étudiant|student|^get an? \d+\s?% discount\W*$", re.I)
# Étiquette collée sur un produit (« Save 18% », « -20 % »), pas une offre de la boutique
ETIQUETTE = re.compile(rf"^\W*(save|sale|extra|jusqu.à)?\W*{POURCENT}\W*(off|de réduction)?\W*$", re.I)


def offres(page):
    """Textes d'offres d'une page d'accueil -> [{"t", "code"?, "bienvenue"?}]"""
    page = re.sub(r"(?is)<(script|style|noscript|svg|template|select)\b.*?</\1>|<!--.*?-->", " ", page)
    # Une phrase coupée par une simple mise en forme (<b>, <span>…) reste entière
    page = re.sub(r"(?i)</?(b|strong|em|i|u|span|font)\b[^>]*>", " ", page)
    vus, out = set(), []
    for t in re.split(r"<[^>]+>", page):
        t = re.sub(r"\s+", " ", html.unescape(t)).strip(" |·•–-")
        code = CODE.search(t)
        if not 8 <= len(t) <= 220 or ETIQUETTE.match(t) or not (OFFRE.search(t) or code):
            continue
        cles = {norm(t)} | ({code.group(1)} if code else set())
        if cles & vus:  # texte répété, ou même code annoncé autrement
            continue
        vus |= cles
        o = {"t": t}
        if code:
            o["code"] = code.group(1)
        elif BIENVENUE.search(t):
            o["bienvenue"] = True
        out.append(o)
    codes = [o["code"] for o in out if "code" in o]
    out = [o for o in out if "code" in o or not any(c in o["t"] for c in codes)]
    # Codes d'abord ; une seule remise de bienvenue par boutique (elles se répètent dans la page)
    normales = sorted((o for o in out if not o.get("bienvenue")), key=lambda o: "code" not in o)[:MAX_PAR_BOUTIQUE]
    return normales + [o for o in out if o.get("bienvenue")][:1]


def lire(store):
    try:
        return store, offres(get_html(f"https://{store}/"))
    except Exception as e:
        print("[ERREUR]", store, e)
        return store, None


def main():
    wl = json.load(open("watchlist.json", encoding="utf-8"))
    hors = exclus()
    groupes = {h: b["g"] for h, b in actives().items() if norm(b["g"]) not in hors}
    stores = list(dict.fromkeys(wl["boutiques"] + ["www.emp-online.fr"] + wl.get("woocommerce", [])
                                + wl.get("prestashop", []) + list(groupes)))
    avant = json.load(open(PAGE, encoding="utf-8"))["offres"] if os.path.exists(PAGE) else []
    dates = {(o["boutique"], norm(o["t"])): o["depuis"] for o in avant}
    jour, out, pannes = time.strftime("%Y-%m-%d"), [], []
    with ThreadPoolExecutor(4) as ex:
        for store, lus in ex.map(lire, stores):
            nom = "emp" if store == "www.emp-online.fr" else store
            if lus is None:  # injoignable : on garde ce qu'on y avait vu, 3 jours au plus
                pannes.append(nom)
                out += [o for o in avant if o["boutique"] == nom and o["vu"] >= time.strftime("%Y-%m-%d", time.gmtime(time.time() - 3 * 86400))]
                continue
            for o in lus:
                o.update(boutique=nom, url=f"https://{store}/", depuis=dates.get((nom, norm(o["t"])), jour), vu=jour)
                if store in groupes:
                    o["groupe"] = groupes[store]
                out.append(o)
    json.dump({"date": time.strftime("%d/%m/%Y"), "boutiques": len(stores), "offres": out, "erreurs": pannes},
              open(PAGE, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(f"{len(out)} offres dans {len(stores)} boutiques, pannes : {pannes}")


if __name__ == "__main__":
    main()
