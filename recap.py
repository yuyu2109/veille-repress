"""Récap quotidien : vinyles EN STOCK des groupes de la collection, hors albums déjà
possédés ou déjà surveillés par la veille express. Écrit docs/data.json (page web) et envoie une notif."""
import hashlib, json, os, re, time
from datetime import datetime, timezone
import html, urllib.parse
from veille import norm, search, est_vinyle, notify, get_json, bigcartel, get_html, UA
import urllib.request
from exclus import exclus
from boutiques import actives
import jour

LTD = re.compile(r"\bltd\b|limited|limitée|exclusive|numbered|only \d+", re.I)
PAGE_URL = "https://yuyu2109.github.io/veille-repress/"
COLOR = re.compile(r"colou?r|splatter|marbl|clear|transparent|translucent|galaxy|picture|pearl|smoke|swirl|split|"
                   r"cloudy|neon|glow|coke bottle|half|ripple|melt|eco mix|sunrise|liquid|"
                   r"(?:\b|\dx|ever)(?:red|blue|green|yellow|orange|pink|purple|violet|white|silver|gold|bone|cream|teal|turquoise|grey|gray)(?:ish|en|er|sicle)?\b", re.I)  # mots entiers : « Greyview » n'est pas gris
FORMAT_WORDS = set("vinyl vinyle lp 2lp 2xlp 2x 12 inch 7 10 ltd limited edition colored coloured black standard "
                   "deluxe exclusive version the a of and w with".split())

ATTENTE_VUE = "_attente"  # repère dans recap-etat.json
DEEZER_USER = 6495186921  # profil Deezer public de Romain
REPO = os.environ.get("GITHUB_REPOSITORY", "yuyu2109/veille-repress")
NOT_ALBUM = re.compile(r"\b(shirt|tee|hoodie|cd|cassette|tape|poster|patch|beanie|bundle|slipmat|hat|cap|zip|longsleeve|sweat|decal|banner|slip mat|turntable|keychain|tote|figure|(?<!\+ )(?:auto-?collant|sticker)s?)\b", re.I)


def h(a, t):
    return hashlib.sha1(f"{norm(a)}|{norm(t)}".encode()).hexdigest()[:16]


def keys(artist, words):
    """Empreintes d'un titre : exact, sans les pluriels (« Fate » = « Fates ») et collé (« r e v e l a t 1 0 n s »)."""
    words = [w for w in words if w]
    stem = [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words]
    return {h(artist, " ".join(words)), h(artist, " ".join(stem)), h(artist, "#" + "".join(words))}


def album_hashes(artist, title, album=None):
    """Empreintes de tous les bouts de titre (pour reconnaître un album possédé sans l'écrire en clair)."""
    # On retire « Groupe - », « Groupe / » ou « GROUPE ‘ » en tête, sinon un album éponyme possédé masquerait tout le groupe
    title = re.sub(r"(?i)^\s*" + re.escape(artist) + r"\s*[-–—‘'\":/]+", " ", title)
    w = norm(re.sub(r"[(\[].*?[)\]]", " ", title)).split()
    out = set()
    for i in range(len(w)):
        for j in range(i + 1, min(len(w), i + 12) + 1):
            out |= keys(artist, w[i:j])
    if album:  # titre d'album fourni à part (EMP) : utile pour les albums éponymes
        out |= keys(artist, norm(re.sub(r"[(\[].*?[)\]]", " ", album)).split())
    return out


def is_colored(title):
    t = re.sub(r"(?i)\bblack\b", "", title)
    return bool(COLOR.search(t))


def preciser_couleurs(vinyles, boutiques):
    """Boutiques Shopify : un titre sans couleur peut cacher des variantes colorées (« 12" » -> « Red Splatter »).
    On lit la fiche de chaque disque cru noir ; s'il y a une couleur EN STOCK, elle passe dans le titre."""
    from eclair import variantes  # ici : eclair.py importe ce module
    pannes = {}
    for v in vinyles:
        store = v["url"].split("/")[2]
        if v["couleur"] or store not in boutiques or "/products/" not in v["url"] or pannes.get(store, 0) >= 3:
            continue
        for essai in range(2):
            try:
                p = get_json(v["url"].split("?")[0] + ".js")
                pannes[store] = 0
            except Exception as e:
                if not essai and getattr(e, "code", None) == 429:
                    delai = e.headers.get("Retry-After", "")
                    time.sleep(min(int(delai) if delai.isdigit() else 20, 60))
                    continue
                print("[ERREUR] variantes", v["url"], e)
                pannes[store] = pannes.get(store, 0) + 1  # disque laissé en noir
                break
            dispo = {str(x["id"]) for x in p.get("variants", []) if x.get("available")}
            bons = {cle for cle, *_ in variantes({**p, "product_type": p.get("type", "")})}
            couleurs = [x["title"] for x in p.get("variants", []) if str(x["id"]) in dispo & bons and is_colored(x.get("title") or "")]
            if couleurs:
                v["couleur"] = True
                v["titre"] += f" ({', '.join(couleurs)})"
            break
        time.sleep(0.4)


def core(artist, title):
    """Mots qui identifient l'album (sans le groupe, le format ni la couleur)."""
    w = set(norm(title).split()) - set(norm(artist).split()) - FORMAT_WORDS
    return {x for x in w if not COLOR.fullmatch(x)}


# Mots qui font un autre disque : « The Link Alive » n'est pas « The Link »
AUTRE_DISQUE = {"live", "alive", "instrumental", "instrumentals", "remix", "remixes", "remixed", "demos", "acoustic", "unplugged"}


def noir_standard(titre):
    """Seuls ces disques s'effacent devant une version colorée. Une édition limitée sans couleur reconnue
    (« Exclusive – Limited to 500, Grecian Vinyl ») reste affichée."""
    return not is_colored(titre) and (not LTD.search(titre) or bool(re.search(r"(?i)\b(black|noir)\b", titre)))


def same_album(a, b):
    if not a or not b or (a ^ b) & AUTRE_DISQUE:
        return False
    return len(a & b) / min(len(a), len(b)) >= 0.7


AVANT = {}  # {adresse du disque: prix avant promo}, rempli par les lecteurs de boutiques


def promo(url, prix, avant):
    """Retient l'ancien prix d'un disque soldé (remise d'au moins 5 %)."""
    try:
        prix, avant = float(prix), float(avant)
    except (TypeError, ValueError):
        return
    if 0 < prix <= avant * 0.95:
        AVANT[url] = avant


_CUR = {}


def currency(store):
    if store not in _CUR:
        try:
            _CUR[store] = get_json(f"https://{store}/cart.js").get("currency", "")
        except Exception:
            _CUR[store] = {"www.emp-online.fr": "EUR"}.get(store, "")
    return _CUR[store]


def write_page(found, new, gone, errors, exclus_albums):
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
                      "possede": v["possede"], "precommande": v.get("precommande", False), "officiel": v.get("officiel", False)})
        if v["url"] in AVANT:
            items[-1]["avant"] = AVANT[v["url"]]
    # Nouveautés des passages précédents gardées toute la journée, sauf album acheté ou ajouté aux envies depuis
    pile = [x for x in jour.lire("docs/data.json", "jour") if not album_hashes(x["groupe"], x["titre"]) & exclus_albums]
    data = {"date": time.strftime("%d/%m/%Y"), "heure": time.strftime("%H:%M", time.gmtime()),
            "maj": f"{time.time():.0f}",  # repère unique : send_notifs.py attend que la page en ligne l'affiche
            "items": items, "jour": jour.empiler(pile, [i for i in items if i["nouveau"]]), "plus_en_stock": len(gone),
            "erreurs": sorted({e.split(":")[0] for e in errors})}
    json.dump(data, open("docs/data.json", "w", encoding="utf-8"), ensure_ascii=False)


def gardes(old, found, errors):
    """Disques connus des boutiques en erreur à ce passage : gardés en mémoire, sinon tout leur stock
    repasse en « nouveautés » à leur retour (02/01/2027, après le blocage Shopify)."""
    muets = {e.split(":")[0] for e in errors}
    if "emp-online.fr" in muets:
        muets.add("emp")  # clés EMP : « emp|… »
    return [k for k in (old or []) if k != ATTENTE_VUE and k not in found and k.split("|")[0] in muets]


def is_artist(prod, artist):
    a = norm(artist)
    if norm(prod.get("vendor", "")) == a:
        return True
    # Sinon le titre doit commencer par « Groupe - », « Groupe ‘ », « Groupe ( »…
    raw = prod.get("title", "").lower()
    return bool(re.match(re.escape(artist.lower()) + r"\s*[-–—‘'\"(:/]", raw))


def groupes_suivis(cfg):
    """Groupes de la collection + artistes ajoutés aux favoris Deezer depuis le 16/12 (hors favs_base)."""
    groupes = list(cfg["groupes"])
    vus = {norm(g) for g in groupes}
    base = set(cfg.get("favs_base", []))
    try:
        url = f"https://api.deezer.com/user/{DEEZER_USER}/artists?limit=100"
        while url:
            page = get_json(url)
            for a in page.get("data", []):
                if a["id"] not in base and norm(a["name"]) not in vus:
                    groupes.append(a["name"])
                    vus.add(norm(a["name"]))
                    print("Nouveau favori Deezer suivi :", a["name"])
            url = page.get("next")
    except Exception as e:
        print("Favoris Deezer illisibles :", e)
    hors = exclus()  # « Ne plus suivre » sur la page
    return [g for g in groupes if norm(g) not in hors]


EMP = "https://www.emp-online.fr"


def emp_artist(artist):
    """EMP (pas Shopify) : vinyles en stock d'un groupe -> [(clé, titre, prix, url, image)]."""
    links = {}
    for q in (artist, f"{artist} vinyle"):
        h = get_html(f"{EMP}/search?q=" + urllib.parse.quote(q))
        links.update(dict.fromkeys(re.findall(r'(/p/[^"\s<>]+?/\d+\.html)', h)))
        time.sleep(0.3)
    out = []
    for lk in links:
        p = get_html(EMP + lk)
        m = re.search(r"<title>([^<|]+)\|\s*([^<|]+?)\s*\|", p)
        if not m or "InStock" not in p:
            continue
        album, artfmt = html.unescape(m.group(1).strip()), html.unescape(m.group(2).strip())
        fm = re.search(r"\s((?:\d-?)?LP|Single|EP)$", artfmt)
        if not fm or norm(artfmt[:fm.start()]) != norm(artist):
            continue
        col = re.search(r"vinyle colo?r[ée]e?s?\s*\(([^)]{2,40})\)|vinyle\s+([a-zé ]{3,30}?)\s*(?:&ndash;|–|-|<|\n)",
                        html.unescape(p), re.I)
        couleur = (col.group(1) or col.group(2)).strip() if col else ""
        titre = f"{album} – {fm.group(1)}" + (f" ({couleur})" if couleur and couleur.lower() != "noir" else "")
        pr = re.search(r'"price" content="([\d.]+)', p)
        img = re.search(r'<meta property="og:image" content="([^"]+)"', p)
        old = re.search(r'previousprice[^>]*>[^<]*(?:<[^>]+>[^<\d]*)?([\d.,]+)\s*(?:€|&euro;)', p)
        if pr and old:
            promo(EMP + lk, pr.group(1), old.group(1).replace(".", "").replace(",", "."))
        out.append((f"emp|{lk}", titre, float(pr.group(1)) if pr else 0.0, EMP + lk, html.unescape(img.group(1)) if img else ""))
        time.sleep(0.3)
    return out


def woocommerce(store, artist):
    """Boutique WooCommerce (API Store publique) : vinyles en stock d'un groupe -> [(clé, titre, prix, url, image)]."""
    out = []
    for p in get_json(f"https://{store}/wp-json/wc/store/v1/products?per_page=50&search=" + urllib.parse.quote(artist)):
        name = html.unescape(p.get("name", ""))
        cats = {norm(c.get("name", "")) for c in p.get("categories", [])}
        if not p.get("is_in_stock") or not est_vinyle(name) or NOT_ALBUM.search(name):
            continue
        if norm(artist) not in cats and not norm(name).startswith(norm(artist) + " "):
            continue
        pr = p.get("prices", {})
        price = int(pr.get("price") or 0) / 10 ** int(pr.get("currency_minor_unit") or 2)
        promo(p["permalink"], price, int(pr.get("regular_price") or 0) / 10 ** int(pr.get("currency_minor_unit") or 2))
        img = (p.get("images") or [{}])[0].get("src", "")
        out.append((f"{store}|{p['id']}", name, price, p["permalink"], img))
    return out


def prestashop(store, artist):
    """Boutique PrestaShop (ex. Ciel Rouge Dijon) : vinyles neufs en stock d'un groupe -> [(clé, titre, prix, url, image)].
    Titres au format « Groupe : Album (12'' vinyl) »."""
    req = urllib.request.Request(f"https://{store}/?controller=search&resultsPerPage=50&s=" + urllib.parse.quote(artist),
                                 headers={**UA, "Accept": "application/json", "X-Requested-With": "XMLHttpRequest"})
    with urllib.request.urlopen(req, timeout=25) as r:
        prods = json.loads(r.read().decode("utf-8")).get("products", [])
    out = []
    for p in prods:
        name = html.unescape(p.get("name", ""))
        art, _, titre = name.partition(" : ")
        if norm(art) != norm(artist) or not titre or not p.get("add_to_cart_url"):
            continue
        if not re.search(r"vinyl|\blp\b", titre, re.I) or "etat-occasion" in p.get("url", ""):
            continue
        img = ((p.get("cover") or {}).get("large") or {}).get("url", "")
        promo(p.get("url", "").split("#")[0], p.get("price_amount"), p.get("regular_price_amount"))
        out.append((f"{store}|{p['id_product']}", titre, float(p.get("price_amount") or 0), p.get("url", "").split("#")[0], img))
    return out


def main():
    if not os.environ.get("NTFY_TOPIC"):
        print("Secret NTFY_TOPIC absent.")
        return
    cfg = json.load(open("recap-groupes.json", encoding="utf-8"))
    wl = json.load(open("watchlist.json", encoding="utf-8"))
    shops, officiels = wl["boutiques"], set(wl.get("officiels", []))
    # « attente » : albums précommandés, pas encore reçus ; leurs éditions limitées ou colorées restent visibles
    attente = set(cfg.get("attente", []))
    deja, envies = set(cfg["deja"]) - attente, set(cfg["envies"])
    groupes = groupes_suivis(cfg)
    old = json.load(open("recap-etat.json")) if os.path.exists("recap-etat.json") else None
    found, errors = {}, []
    # Boutiques d'un seul groupe : une requête suffit, et tout ce qu'elles vendent est à lui
    from eclair import vinyles_propres
    propres = actives()
    for store, artist, p, couleur in vinyles_propres(groupes, errors, sauf=wl.get("bigcartel", {})):
        hs = album_hashes(artist, p["titre"])
        if hs & envies or hs & deja:
            continue
        found[f"{store}|{p['cle']}"] = {"groupe": artist, "titre": p["titre"], "prix": p["prix"], "url": p["url"],
                                        "couleur": couleur, "core": sorted(core(artist, p["titre"])),
                                        "possede": False, "image": p["image"], "officiel": True}
    for store in shops:
        if store in propres:
            continue
        for artist in groupes:
            try:
                prods = search(store, f"{artist} vinyl")
            except Exception as e:
                errors.append(f"{store}: {e}")
                break
            for p in prods:
                if not p.get("available") or not is_artist(p, artist):
                    continue
                t = p.get("title", "")
                if not est_vinyle(t, p.get("type", "")) or NOT_ALBUM.search(t):
                    continue
                hs = album_hashes(artist, t)
                handle = p["url"].split("/products/")[1].split("?")[0]
                if hs & envies:
                    continue
                if hs & deja:
                    continue  # album déjà possédé, quelle que soit la variante
                promo(f"https://{store}/products/{handle}", p.get("price_min") or p.get("price"), p.get("compare_at_price_min"))
                found[f"{store}|{handle}"] = {"groupe": artist, "titre": t, "prix": p.get("price"),
                                              "url": f"https://{store}/products/{handle}",
                                              "couleur": is_colored(t), "core": sorted(core(artist, t)),
                                              "possede": False, "image": p.get("image") or "",
                                              "officiel": store in officiels}
            time.sleep(0.3)

    # EMP (scraping de la recherche)
    for artist in groupes:
        try:
            items = emp_artist(artist)
        except Exception as e:
            errors.append(f"emp-online.fr: {e}")
            break
        for key, name, price, url, img in items:
            hs = album_hashes(artist, name, album=name.split(" – ")[0])
            if hs & envies or hs & deja:
                continue
            found[key] = {"groupe": artist, "titre": name, "prix": price, "url": url,
                          "couleur": is_colored(name) or "(" in name, "core": sorted(core(artist, name)),
                          "possede": False, "image": img, "officiel": False}

    # Boutiques WooCommerce
    for store in wl.get("woocommerce", []):
        for artist in groupes:
            try:
                items = woocommerce(store, artist)
            except Exception as e:
                errors.append(f"{store}: {e}")
                break
            for key, name, price, url, img in items:
                hs = album_hashes(artist, name)
                if hs & envies or hs & deja:
                    continue
                found[key] = {"groupe": artist, "titre": name, "prix": price, "url": url,
                              "couleur": is_colored(name), "core": sorted(core(artist, name)),
                              "possede": False, "image": img, "officiel": False}
            time.sleep(0.3)

    # Boutiques PrestaShop (disquaires)
    for store in wl.get("prestashop", []):
        for artist in groupes:
            try:
                items = prestashop(store, artist)
            except Exception as e:
                errors.append(f"{store}: {e}")
                break
            for key, name, price, url, img in items:
                hs = album_hashes(artist, name)
                if hs & envies or hs & deja:
                    continue
                found[key] = {"groupe": artist, "titre": name, "prix": price, "url": url,
                              "couleur": is_colored(name), "core": sorted(core(artist, name)),
                              "possede": False, "image": img, "officiel": False}
            time.sleep(0.3)

    # Merch officiels Big Cartel (un seul groupe par boutique)
    for store, artist, lire in [(s, g, bigcartel) for s, g in wl.get("bigcartel", {}).items() if g in groupes]:
        try:
            items = lire(store)
        except Exception as e:
            errors.append(f"{store}: {e}")
            continue
        for key, name, avail, price, url, *rest in items:
            if not avail or NOT_ALBUM.search(name):
                continue
            hs = album_hashes(artist, name)
            if hs & envies or hs & deja:
                continue
            k = "|".join(key.split("|")[:2])
            found[k] = {"groupe": artist, "titre": name, "prix": price, "url": url,
                        "couleur": is_colored(name), "core": sorted(core(artist, name)), "possede": False,
                        "image": rest[0] if rest else "", "officiel": True}

    preciser_couleurs(found.values(), set(shops) | set(propres))

    for k, v in list(found.items()):
        album = v["titre"].split(" – ")[0] if k.startswith("emp|") else None
        if album_hashes(v["groupe"], v["titre"], album=album) & attente:
            v["precommande"] = True
            if not v["couleur"] and not LTD.search(v["titre"]):
                del found[k]

    # Standard (noir) seulement s'il n'existe aucune variante colorée du même album en stock
    for k in [k for k, v in found.items() if not v["couleur"] and noir_standard(v["titre"])]:
        v = found[k]
        if any(o["couleur"] and o["groupe"] == v["groupe"] and same_album(set(o["core"]), set(v["core"]))
               for o in found.values()):
            del found[k]

    new = [k for k in found if old is not None and k not in old]
    if ATTENTE_VUE not in (old or []):  # 1er passage avec cette règle : les éditions déjà en vente ne sont pas des nouveautés
        new = [k for k in new if not found[k].get("precommande")]
    muettes = gardes(old, found, errors)
    gone = sorted(k for k in (old or []) if k not in found and k not in muettes and k != ATTENTE_VUE)
    write_page(found, new, gone, errors, deja | envies)
    json.dump(sorted([*found, *muettes, ATTENTE_VUE]), open("recap-etat.json", "w"), indent=0)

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
