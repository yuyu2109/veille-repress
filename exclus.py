"""Groupes que Romain ne veut plus suivre, choisis sur la page web (« Ne plus suivre » / « Remettre »).
La page étant statique, elle prépare un ticket GitHub avec une ligne par groupe (« exclure : X », « remettre : X ») ;
« suivre : X [id Deezer] » ajoute un artiste trouvé avec la recherche manuelle.
exclus.yml lance ce script à l'ouverture du ticket, qui met à jour docs/exclus.json, lu par les autres robots."""
import json, os, re, time

ETAT = "docs/exclus.json"
LIGNE = re.compile(r"^\W*(exclure|remettre|suivre)\s*:\s*(.+?)\s*(?:\[(\d+)\])?\s*$", re.I)


def lire():
    return json.load(open(ETAT, encoding="utf-8")) if os.path.exists(ETAT) else {"ops": {}, "groupes": []}


def exclus():
    """Noms normalisés des groupes exclus."""
    return {k for k, v in lire()["ops"].items() if v["x"]}


def ecrire(f, d, **kw):
    json.dump(d, open(f, "w", encoding="utf-8"), ensure_ascii=False, **kw)


def ajouter(nom, dz):
    """Nouveau groupe suivi (recherche manuelle) : même traitement que les groupes de la collection."""
    from veille import norm
    cfg = json.load(open("recap-groupes.json", encoding="utf-8"))
    if norm(nom) not in map(norm, cfg["groupes"]):
        cfg["groupes"] = sorted(cfg["groupes"] + [nom], key=str.lower)
    if dz:
        cfg.setdefault("ajouts", {})[nom] = int(dz)  # id choisi par Romain : pas d'homonyme dans sorties.py
    ecrire("recap-groupes.json", cfg, indent=1)
    page = json.load(open("docs/recherche.json", encoding="utf-8")) if os.path.exists("docs/recherche.json") else {"recherches": []}
    r = next((x for x in page["recherches"] if norm(x["nom"]) == norm(nom)), None)
    if not r:
        return
    # Vinyles déjà vus dans la recherche : pas annoncés comme nouveautés au prochain récap
    if os.path.exists("recap-etat.json"):
        vus = json.load(open("recap-etat.json", encoding="utf-8"))
        ecrire("recap-etat.json", sorted(set(vus) | {i["cle"] for i in r["items"]}), indent=0)
    if r.get("officielle"):
        f = "boutiques-groupes.json"
        liste = json.load(open(f, encoding="utf-8"))
        liste.setdefault(r["officielle"]["h"], {"g": nom, "type": r["officielle"]["type"], "auto": time.strftime("%Y-%m-%d")})
        ecrire(f, liste, indent=1, sort_keys=True)


def main():
    from veille import norm
    noms = json.load(open("recap-groupes.json", encoding="utf-8"))["groupes"]
    noms += [v["a"] for v in json.load(open("sorties-etat.json", encoding="utf-8")).values()]
    etat = lire()
    connus = {k: v["nom"] for k, v in etat["ops"].items()}
    for n in noms:
        if norm(n):
            connus.setdefault(norm(n), n)
    for ligne in os.environ.get("TICKET", "").splitlines():
        m = LIGNE.match(ligne)
        if not m:
            continue
        k = norm(m.group(2))
        if m.group(1).lower() == "suivre":
            if not k or len(m.group(2)) > 80:
                continue
            ajouter(m.group(2), m.group(3))
            connus[k] = m.group(2)
            if k not in etat["ops"]:
                continue  # jamais exclu : rien d'autre à noter
        if k in connus:  # seulement des groupes suivis
            etat["ops"][k] = {"nom": connus[k], "x": m.group(1).lower() == "exclure", "t": int(time.time() * 1000)}
        else:
            print("Groupe inconnu ignoré")
    json.dump({"ops": etat["ops"], "groupes": sorted(connus.values(), key=str.lower)},
              open(ETAT, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    print("Groupes exclus :", ", ".join(v["nom"] for v in etat["ops"].values() if v["x"]) or "aucun")


if __name__ == "__main__":
    main()
