"""Annonces de sorties (chaque jour) : nouvel album ou EP d'un groupe suivi sur Deezer
(collection + tous les favoris Deezer), hors albums possédés ou précommandés.
Remplace la partie détection de l'ancienne tâche Claude quotidienne."""
import json, os, re, sys, time, urllib.parse
from datetime import datetime, timezone
from veille import norm, notify, get_json
from recap import album_hashes, DEEZER_USER, PAGE_URL
from exclus import exclus

ETAT = "sorties-etat.json"
PAGE = "docs/sorties.json"
IGNORE = re.compile(r"\b(live|remix(es|ed)?|instrumental|acoustic|commentary|karaoke|reimagined|demo|session)s?\b", re.I)


def artistes(cfg, etat):
    """Ids Deezer à ajouter : favoris + groupes de la collection sans id -> ({id: nom}, ids des anciens favoris)."""
    connus = {norm(v["a"]) for v in etat.values()}
    ajout, anciens = {}, set()
    base = set(cfg.get("favs_base", []))
    url = f"https://api.deezer.com/user/{DEEZER_USER}/artists?limit=100"
    while url:
        page = get_json(url)
        for a in page.get("data", []):
            if str(a["id"]) not in etat and (norm(a["name"]) not in connus or not norm(a["name"])):
                ajout[str(a["id"])] = a["name"].strip()
                if a["id"] in base:
                    anciens.add(str(a["id"]))
        url = page.get("next")
    for g in cfg["groupes"]:
        if norm(g) in connus or norm(g) in map(norm, ajout.values()):
            continue
        if g in cfg.get("ajouts", {}):  # ajouté depuis la recherche manuelle, id déjà choisi
            ajout[str(cfg["ajouts"][g])] = g
            continue
        r = get_json("https://api.deezer.com/search/artist?q=" + urllib.parse.quote(g)).get("data", [])
        hit = next((a for a in r if norm(a["name"]) == norm(g)), None)
        if hit:
            ajout[str(hit["id"])] = g
    return ajout, anciens


def main():
    cfg = json.load(open("recap-groupes.json", encoding="utf-8"))
    deja = set(cfg["deja"])
    etat = json.load(open(ETAT, encoding="utf-8")) if os.path.exists(ETAT) else {}
    ajout, anciens = artistes(cfg, etat)
    for dz, nom in ajout.items():
        # Nouveau groupe suivi : on note sa discographie actuelle sans alerter
        albums = get_json(f"https://api.deezer.com/artist/{dz}/albums?limit=100").get("data", [])
        etat[dz] = {"a": nom, "k": sorted(a["id"] for a in albums)}
        if dz in anciens:
            etat[dz]["ancien"] = 1  # ancien favori : ses vinyles sont cherchés par favoris.py, pas par recap.py
        print("Nouveau groupe suivi :", nom)
        time.sleep(0.2)
    annonces, hors = [], exclus()
    for dz, v in sorted(etat.items(), key=lambda x: x[1]["a"].lower()):
        try:
            albums = get_json(f"https://api.deezer.com/artist/{dz}/albums?limit=100").get("data", [])
        except Exception as e:
            print(v["a"], e)
            continue
        connus = set(v["k"])
        for al in albums:
            if al["id"] in connus:
                continue
            connus.add(al["id"])
            if norm(v["a"]) in hors:
                continue  # noté sans alerter : pas d'avalanche si le groupe est remis
            t = al.get("title", "")
            if al.get("record_type") not in ("album", "ep") or IGNORE.search(t):
                continue
            if album_hashes(v["a"], t, album=t) & deja:
                continue  # déjà acheté ou précommandé
            annonces.append({"date": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "a": v["a"], "t": t,
                             "type": al["record_type"], "sortie": al.get("release_date"),
                             "url": f"https://www.deezer.com/album/{al['id']}", "image": al.get("cover_medium", "")})
        v["k"] = sorted(connus)
        time.sleep(0.15)
    if annonces:
        lignes = []
        for x in annonces:
            d = x["sortie"] or ""
            futur = d > datetime.now(timezone.utc).strftime("%Y-%m-%d")
            quand = f"sortie le {d[8:10]}/{d[5:7]}/{d[:4]}" if futur else "déjà sorti"
            lignes.append(f"• {x['a']} – {x['t']} ({x['type'].upper()}, {quand})")
        reste = f"\n… et {len(lignes) - 8} autre(s)" if len(lignes) > 8 else ""
        notify(f"🔔 {len(annonces)} sortie(s) annoncée(s)", "\n".join(lignes[:8]) + reste, PAGE_URL)
    hist = json.load(open(PAGE, encoding="utf-8")) if os.path.exists(PAGE) else []
    json.dump((annonces + hist)[:40], open(PAGE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(etat, open(ETAT, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    print(f"{len(etat)} groupes, {len(annonces)} annonces")


if __name__ == "__main__":
    if not os.environ.get("NTFY_TOPIC"):
        print("Secret NTFY_TOPIC absent.")
        sys.exit(0)
    main()
