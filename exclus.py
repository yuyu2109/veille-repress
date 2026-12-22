"""Groupes que Romain ne veut plus suivre, choisis sur la page web (« Ne plus suivre » / « Remettre »).
La page étant statique, elle prépare un ticket GitHub avec une ligne par groupe (« exclure : X », « remettre : X ») ;
exclus.yml lance ce script à l'ouverture du ticket, qui met à jour docs/exclus.json, lu par les autres robots."""
import json, os, re, time

ETAT = "docs/exclus.json"
LIGNE = re.compile(r"^\W*(exclure|remettre)\s*:\s*(.+?)\s*$", re.I)


def lire():
    return json.load(open(ETAT, encoding="utf-8")) if os.path.exists(ETAT) else {"ops": {}, "groupes": []}


def exclus():
    """Noms normalisés des groupes exclus."""
    return {k for k, v in lire()["ops"].items() if v["x"]}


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
        if k in connus:  # seulement des groupes suivis
            etat["ops"][k] = {"nom": connus[k], "x": m.group(1).lower() == "exclure", "t": int(time.time() * 1000)}
        else:
            print("Groupe inconnu ignoré")
    json.dump({"ops": etat["ops"], "groupes": sorted(connus.values(), key=str.lower)},
              open(ETAT, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    print("Groupes exclus :", ", ".join(v["nom"] for v in etat["ops"].values() if v["x"]) or "aucun")


if __name__ == "__main__":
    main()
