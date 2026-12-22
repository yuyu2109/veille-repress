"""Notif du matin : ajoute au récap les vinyles limités ou colorés apparus dans docs/favoris.json
(écrit la nuit par favoris.py) depuis la dernière notif. Lancé par recap.yml, juste après recap.py ;
si favoris.py finit après le récap du jour, favoris.yml le lance lui-même et la notif part seule."""
import json, os, re
from veille import norm, notify
from exclus import exclus
from recap import PAGE_URL

TITRE = re.compile(r"^Récap vinyles : (\d+) nouveauté")
ETAT = "favoris-notif.json"  # adresses en stock lors de la dernière notif


def retirer_recap():
    """Reprend la notif du récap mise de côté par recap.py, pour n'en envoyer qu'une -> (nombre, texte)."""
    f = os.environ.get("NOTIF_FILE")
    if not f or not os.path.exists(f):
        return 0, ""
    notifs = [json.loads(x) for x in open(f, encoding="utf-8")]
    recap = next((x for x in notifs if TITRE.match(x["title"])), None)
    if not recap:
        return 0, ""
    with open(f, "w", encoding="utf-8") as out:
        out.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in notifs if x is not recap)
    return int(TITRE.match(recap["title"]).group(1)), recap["body"] + "\n"


def main():
    if not os.path.exists("docs/favoris.json"):
        return
    items = json.load(open("docs/favoris.json", encoding="utf-8"))["items"]
    # Premier passage : on note le stock sans alerter
    vus = set(json.load(open(ETAT, encoding="utf-8"))) if os.path.exists(ETAT) else {v["url"] for v in items}
    hors = exclus()
    new = [v for v in items if v["url"] not in vus and (v["couleur"] or v["ltd"]) and norm(v["groupe"]) not in hors]
    if new:
        top = "\n".join(f"• {v['groupe']} – {v['titre'][:60]}" for v in new[:8])
        more = f"\n… et {len(new) - 8} autre(s)" if len(new) > 8 else ""
        n, corps = retirer_recap()
        notify(f"Récap vinyles : {n + len(new)} nouveauté(s)", corps + top + more, PAGE_URL, prio="default")
    json.dump(sorted({v["url"] for v in items}), open(ETAT, "w", encoding="utf-8"), indent=0)
    print(f"{len(new)} vinyle(s) limité(s) ou coloré(s) à notifier")


if __name__ == "__main__":
    main()
