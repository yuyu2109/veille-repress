"""Notif du matin pour « Groupes que tu écoutes » : vinyles limités ou colorés apparus dans
docs/favoris.json (écrit la nuit par favoris.py) depuis la dernière notif. Lancé par recap.yml."""
import json, os
from veille import norm, notify
from exclus import exclus
from recap import PAGE_URL

ETAT = "favoris-notif.json"  # adresses en stock lors de la dernière notif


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
        notify(f"🎧 Groupes que tu écoutes : {len(new)} nouveauté(s)", top + more, PAGE_URL + "#ecoute", prio="default")
    json.dump(sorted({v["url"] for v in items}), open(ETAT, "w", encoding="utf-8"), indent=0)
    print(f"{len(new)} vinyle(s) limité(s) ou coloré(s) à notifier")


if __name__ == "__main__":
    main()
