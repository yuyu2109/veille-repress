"""Veille Discogs (toutes les heures) : occasions des albums de la liste d'envies.
Alerte quand un nouvel exemplaire d'un pressage suivi est mis en vente, ou que son prix
le plus bas passe sous le budget. Jeton Discogs : secret DISCOGS_TOKEN.
Discogs ne donne ni le port ni le pays du vendeur, mais son prix d'origine tombe juste dans sa monnaie
(54,35 € = 90,00 $ australiens) : on en déduit la monnaie, et seules les offres en euros sont signalées (choix de Romain, 22/12/2026)."""
import json, os, re, sys, time, urllib.request
from datetime import datetime, timezone
from veille import notify

API = "https://api.discogs.com"
UA = {"User-Agent": "veille-repress/1.0 +https://github.com/yuyu2109/veille-repress"}
BUDGET = 90  # € tout compris max (Romain, 22/12/2026 : marge pour négocier)
PORT = 15  # € estimés, volontairement prudents : l'API ne donne pas le port (seulement par annonce, dont elle ne donne pas la liste)
AUTRES = ("GBP", "USD", "AUD", "CAD", "JPY", "CHF", "SEK", "NZD")
BAISSE = 0.95  # en dessous de 5 %, c'est le taux de change qui bouge, pas le vendeur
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


def rond(x):
    """0 = quelconque ; plus c'est haut, plus le prix a l'air choisi à la main (75,00 > 58,00 > 58,50)."""
    c = round(x * 100)
    return 4 if c % 500 == 0 else 3 if c % 100 == 0 or c % 500 == 499 else 2 if c % 100 in (95, 99) else 1 if c % 100 == 50 else 0


def devise(rid, p):
    """Monnaie probable du vendeur le moins cher : celle où son prix tombe juste (EUR si rien ne tombe juste)."""
    if rond(p) >= 2:
        return "EUR"
    notes = {"EUR": rond(p)}
    for c in AUTRES:
        prix = (get(f"/marketplace/stats/{rid}?curr_abbr={c}").get("lowest_price") or {}).get("value")
        notes[c] = rond(prix) if prix else 0
    return max(notes, key=notes.get)  # à égalité : EUR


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
            avant = (old or {}).get(str(v["id"])) or [0, None]
            on, op = avant[:2]
            if not n or p is None or p + PORT > BUDGET:
                new[str(v["id"])] = [n, p]
                continue
            # même annonce qu'au passage précédent (au taux de change près) : monnaie déjà connue
            stable = op is not None and BAISSE * op <= p <= op / BAISSE
            dev = avant[2] if stable and n == on and len(avant) > 2 else devise(v["id"], p)
            new[str(v["id"])] = [n, p, dev]
            if old is None:
                continue
            if dev == "EUR" and (n > on or avant[2:] not in ([], ["EUR"]) or not stable and (op is None or p < op or op + PORT > BUDGET)):
                alerts.append((album, f"{desc}\n{n} en vente, dès {p:.0f} €, environ {p + PORT:.0f} € port compris (estimation)", v["id"]))
    for album, texte, rid in alerts:
        notify(f"Discogs : {album['a']} – {album['t']}", texte,
               f"https://www.discogs.com/sell/release/{rid}?ships_to=France")
    if old is None:
        dispo = sum(1 for n, p, *_ in new.values() if n and p is not None and p + PORT <= BUDGET)
        notify("Veille Discogs activée", f"{len(new)} pressages de ta liste d'envies suivis toutes les heures, "
               f"{dispo} en vente aujourd'hui sous {BUDGET} €.", prio="default")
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
