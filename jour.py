"""Nouveautés du jour : elles s'empilent sur la page au lieu d'être remplacées à chaque passage d'un robot.
Chaque robot tient sa pile dans son propre fichier (pas d'écrasement entre workflows) : « jour » de docs/data.json (recap.py)
et de docs/favoris.json (favoris.py), docs/nouveautes.json (eclair.py et veille.py). La page réunit les trois
et montre tout ce qui a été vu depuis le jour du dernier récap."""
import json, os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

FICHIER = "docs/nouveautes.json"


def paris():
    return datetime.now(ZoneInfo("Europe/Paris"))


def lire(fichier, cle):
    """Pile écrite au passage précédent."""
    try:
        return json.load(open(fichier, encoding="utf-8")).get(cle, [])
    except (OSError, ValueError):
        return []


def empiler(pile, neufs):
    """Ajoute les disques en tête avec l'heure de Paris ; oublie ceux d'avant hier (la page s'arrête au dernier récap)."""
    limite = (paris() - timedelta(days=1)).strftime("%Y-%m-%d")
    vu = paris().strftime("%Y-%m-%dT%H:%M")
    urls = {x["url"] for x in neufs}
    return [{**x, "vu": vu} for x in neufs] + [x for x in pile if x["vu"][:10] >= limite and x["url"] not in urls]


def alertes(neufs, dispo):
    """Pile des alertes immédiates. dispo(cle) -> en stock ou non, None si cette clé n'est pas connue de l'appelant."""
    from veille import est_vinyle  # ici : veille.py importe ce module
    avant = lire(FICHIER, "items")
    # Un objet entré avant un correctif du filtre (pendentif « LP ») sort de la pile au passage suivant
    pile = [x for x in empiler(avant, neufs) if est_vinyle(x["titre"], "vinyl")]
    for i, x in enumerate(pile):
        ok = dispo(x["cle"])
        if ok is not None:
            pile[i] = {**x, "epuise": not ok}
    if pile != avant:
        with open(FICHIER, "w", encoding="utf-8") as f:
            json.dump({"items": pile}, f, ensure_ascii=False, indent=0)
