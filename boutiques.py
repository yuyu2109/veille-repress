"""Boutiques officielles des groupes suivis (chaque semaine) : les cherche à partir des sites notés sur la fiche
Discogs du groupe, puis garde celles que les robots savent lire (Shopify, Big Cartel), même sans vinyle pour l'instant :
un futur vinyle y sera repéré par eclair.py et recap.py. Écrit boutiques-groupes.json {hôte: {g, type, auto}}.
Une entrée sans « auto » a été ajoutée à la main ; « non »: true écarte définitivement une boutique."""
import json, os, re, time, urllib.parse, urllib.request
from veille import norm, get_json, get_html
from exclus import exclus

LISTE = "boutiques-groupes.json"
VUS = "boutiques-vus.json"  # {groupe: date du dernier contrôle}
REVOIR = 28 * 86400  # un groupe déjà contrôlé est revu tous les 28 jours
PAR_PASSAGE = 80


def charger(f):
    return json.load(open(f, encoding="utf-8")) if os.path.exists(f) else {}


def actives():
    """{hôte: entrée} des boutiques à lire, hors groupes exclus."""
    hors = exclus()
    return {h: v for h, v in charger(LISTE).items() if not v.get("non") and norm(v["g"]) not in hors}


def colle(s):
    return re.sub(r"^the ", "", norm(s)).replace(" ", "")


def discogs(chemin):
    req = urllib.request.Request("https://api.discogs.com" + chemin, headers={
        "User-Agent": "veille-repress/1.0", "Authorization": f"Discogs token={os.environ.get('DISCOGS_TOKEN', '')}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read().decode("utf-8"))
    time.sleep(1.1)
    return d


def sites(groupe):
    """Sites de la fiche Discogs, seulement si un seul artiste porte ce nom (sinon risque d'homonyme)."""
    q = urllib.parse.urlencode({"type": "artist", "q": groupe, "per_page": 25})
    r = [x for x in discogs("/database/search?" + q)["results"]
         if norm(re.sub(r" \(\d+\)$", "", x["title"])) == norm(groupe)]
    return discogs(f"/artists/{r[0]['id']}").get("urls", []) if len(r) == 1 else []


def hote(url):
    return (urllib.parse.urlparse(url if "//" in url else "//" + url).hostname or "").lower()


def lisible(h):
    """« shopify », « bigcartel » ou None."""
    try:
        d = get_json(f"https://{h}/products.json")
    except Exception:
        return None
    if isinstance(d, dict) and isinstance(d.get("products"), list):
        return "shopify"
    return "bigcartel" if isinstance(d, list) and h.endswith("bigcartel.com") else None


def candidats(groupe, urls):
    """Hôtes portant le nom du groupe : ses sites, puis les liens boutique de leur page d'accueil.
    Une boutique commune à plusieurs groupes (Impericon, Kings Road…) est ainsi écartée."""
    nom, vus = colle(groupe), []
    if len(nom) < 3:
        return []
    for u in urls:
        h = hote(u)
        if nom not in re.sub(r"[^a-z0-9]", "", h) or "bandcamp" in h or h in vus:
            continue
        vus.append(h)
        try:
            liens = re.findall(r'href="(https?://[^"\s]+)"', get_html(f"https://{h}/"))
        except Exception:
            continue
        for l in liens:
            hl = hote(l)
            if hl not in vus and nom in re.sub(r"[^a-z0-9]", "", hl) and re.search(r"shop|store|merch|bigcartel", hl):
                vus.append(hl)
    return vus[:6]


def main():
    liste, vus = charger(LISTE), charger(VUS)
    hors, maintenant = exclus(), int(time.time())
    noms = {norm(v["a"]): v["a"] for v in json.load(open("sorties-etat.json", encoding="utf-8")).values()}
    avec = {norm(v["g"]) for v in liste.values() if not v.get("non")}
    a_voir = sorted((k for k in noms if k and k not in hors and k not in avec and maintenant - vus.get(k, 0) > REVOIR),
                    key=lambda k: vus.get(k, 0))[:PAR_PASSAGE]
    for k in a_voir:
        try:
            urls = sites(noms[k])
        except Exception as e:
            print("[ERREUR] Discogs", noms[k], e)
            continue
        for h in candidats(noms[k], urls):
            t = None if h in liste else lisible(h)
            if t:
                liste[h] = {"g": noms[k], "type": t, "auto": time.strftime("%Y-%m-%d")}
                print("Boutique trouvée :", noms[k], h, t)
                break
        vus[k] = maintenant
    json.dump(liste, open(LISTE, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(vus, open(VUS, "w", encoding="utf-8"), indent=0, sort_keys=True)
    print(f"{len(a_voir)} groupes contrôlés, {len(liste)} boutiques")


if __name__ == "__main__":
    main()
