"""Veille Discogs (toutes les heures) : occasions des albums de la liste d'envies.
Alerte quand un nouvel exemplaire d'un pressage suivi est mis en vente, ou que son prix
le plus bas passe sous le budget. Discogs ne donne pas le port : le prix est « hors port ». Jeton Discogs : secret DISCOGS_TOKEN."""
import json, os, re, sys, time, urllib.request
from datetime import datetime, timezone
from veille import notify

API = "https://api.discogs.com"
UA = {"User-Agent": "veille-repress/1.0 +https://github.com/yuyu2109/veille-repress"}
BUDGET = 80  # € tout compris max (règle de Romain) ; ici sans le port
ETAT = "discogs-etat.json"


def get(path):
    for essai in range(3):
        try:
            h = dict(UA)
            if os.environ.get("DISCOGS_TOKEN"):
                h["Authorization"] = "Discogs token=" + os.environ["DISCOGS_TOKEN"]
            req = urllib.request.Request(API + path, headers=h)
            with urllib.request.urlopen(req, timeout=30) as r:
                time.sleep(1.1 if "Authorization" in h else 2.6)  # 60 / 25 requêtes par minute
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(30)
                continue
            raise
    raise RuntimeError("Discogs : trop de requêtes")


def describe(rel):
    f = (rel.get("formats") or [{}])[0]
    bits = [f.get("text", "")] + [d for d in f.get("descriptions", []) if d not in ("LP", "Album", "Stereo")]
    return ", ".join(b for b in bits if b) or "pressage"


def main():
    force = "--force" in sys.argv
    if not force and datetime.now(timezone.utc).minute >= 5:
        return  # une fois par heure seulement
    cfg = json.load(open("watchlist.json", encoding="utf-8")).get("discogs", [])
    old = json.load(open(ETAT)) if os.path.exists(ETAT) else None
    new, alerts = {}, []
    for album in cfg:
        versions = get(f"/masters/{album['master']}/versions?per_page=100&format=Vinyl").get("versions", [])
        for v in versions:
            if "Test Pressing" in (v.get("format") or ""):
                continue
            rel = get(f"/releases/{v['id']}?curr_abbr=EUR")
            desc = describe(rel)
            mots = album.get("mots")
            if mots and not any(m.lower() in json.dumps(rel.get("formats", [])).lower() for m in mots):
                continue
            n, p = rel.get("num_for_sale") or 0, rel.get("lowest_price")
            new[str(v["id"])] = [n, p]
            if old is None or not n or p is None or p > BUDGET:
                continue
            on, op = (old.get(str(v["id"])) or [0, None])
            if n > on or (op is not None and p < op) or op is None or op > BUDGET:
                alerts.append((album, desc, n, p, v["id"]))
    for album, desc, n, p, rid in alerts:
        notify(f"Discogs : {album['a']} – {album['t']}",
               f"{desc}\n{n} en vente, dès {p:.0f} € hors port (budget {BUDGET} € port compris)",
               f"https://www.discogs.com/sell/release/{rid}?ships_to=France")
    if old is None:
        dispo = sum(1 for n, p in new.values() if n and p is not None and p <= BUDGET)
        notify("Veille Discogs activée", f"{len(new)} pressages de ta liste d'envies suivis toutes les heures, "
               f"{dispo} en vente aujourd'hui sous {BUDGET} € (hors port).", prio="default")
    json.dump(new, open(ETAT, "w"), indent=0, sort_keys=True)
    print(f"{len(new)} pressages, {len(alerts)} alertes")


if __name__ == "__main__":
    if not os.environ.get("NTFY_TOPIC"):
        print("Secret NTFY_TOPIC absent.")
        sys.exit(0)
    if not os.environ.get("DISCOGS_TOKEN"):
        print("Secret DISCOGS_TOKEN absent : Discogs refuse les robots sans jeton.")
        sys.exit(0)
    main()
