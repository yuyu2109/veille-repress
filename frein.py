"""Frein Shopify (eclair.py et veille.py) : quand les boutiques refusent le robot (403 ou 429), on n'insiste pas.
REFUS refus d'affilée -> plus aucune requête Shopify pendant PAUSE ; une notif si ça dure plus d'ALERTE, une autre au retour."""
import json, os, time

ETAT = "frein-etat.json"  # {"debut": premier refus, "pause": reprise, "averti": notif envoyée} ; {} si tout va bien
REFUS, PAUSE, ALERTE = 3, 14 * 60, 3600  # 14 min : reprise au 3e passage suivant


class Frein:
    def __init__(self, maintenant=None):
        self.t = maintenant or time.time()
        self.etat = json.load(open(ETAT, encoding="utf-8")) if os.path.exists(ETAT) else {}
        self.suite = self.lues = 0
        self.stop = self.etat.get("pause", 0) > self.t
        self.raison = "en pause après des refus" if self.stop else ""

    def lue(self):
        self.suite = 0
        self.lues += 1

    def erreur(self, e):
        """À appeler pour chaque boutique Shopify en erreur. Vrai s'il faut arrêter là."""
        if getattr(e, "code", None) not in (403, 429):
            return self.stop
        self.suite += 1
        if self.suite >= REFUS and not self.stop:
            self.stop, self.raison = True, "refus en série"
            attente = (getattr(e, "headers", None) or {}).get("Retry-After") or ""
            self.etat["pause"] = self.t + max(PAUSE, min(int(attente), 3600) if attente.isdigit() else 0)
            self.etat.setdefault("debut", self.t)
        return self.stop

    def fin(self, notify):
        if not self.stop and self.lues >= REFUS and self.etat:
            if self.etat.get("averti"):
                notify("Veille vinyles : c'est reparti", "Les boutiques Shopify répondent de nouveau au robot.", prio="default")
            self.etat = {}
        elif self.stop and not self.etat.get("averti") and self.t - self.etat.get("debut", self.t) >= ALERTE:
            notify("Veille vinyles ralentie", "Les boutiques Shopify refusent le robot depuis plus d'une heure : leurs alertes peuvent "
                   "manquer. EMP, Big Cartel et Discogs continuent. Il réessaie tout seul.", prio="default")
            self.etat["averti"] = True
        json.dump(self.etat, open(ETAT, "w", encoding="utf-8"))
        if self.stop:
            print("[FREIN]", self.raison)
