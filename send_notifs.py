"""Envoie les notifs mises de côté pendant le récap (NOTIF_FILE), seulement quand la page
web en ligne montre déjà les nouvelles données : un appui sur la notif ouvre une page à jour."""
import json, os, sys, time, urllib.request

PAGE = "https://yuyu2109.github.io/veille-repress/data.json"


def page_a_jour(maj):
    try:
        req = urllib.request.Request(f"{PAGE}?t={time.time():.0f}", headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8")).get("maj") == maj
    except Exception:
        return False


def main():
    fichier = sys.argv[1]
    if not os.path.exists(fichier) or not os.path.getsize(fichier):
        print("Aucune notif à envoyer.")
        return
    maj = json.load(open("docs/data.json", encoding="utf-8")).get("maj")
    debut = time.time()
    while maj and not page_a_jour(maj) and time.time() - debut < 600:
        time.sleep(15)
    print(f"Page à jour après {time.time() - debut:.0f} s" if maj and page_a_jour(maj) else "Page pas encore à jour : envoi quand même")
    os.environ.pop("NOTIF_FILE", None)
    from veille import notify
    for ligne in open(fichier, encoding="utf-8"):
        n = json.loads(ligne)
        notify(n["title"], n["body"], n.get("url"), prio=n.get("prio", "high"))


if __name__ == "__main__":
    main()
