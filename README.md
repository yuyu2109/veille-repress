# Veille repress

Deux robots GitHub Actions, avec notifications push sur l'appli **ntfy** (canal dans le secret `NTFY_TOPIC`) :

- **Veille express** (`veille.py`, toutes les ~5 min) : alerte dès qu'un disque de `watchlist.json` passe en stock (repress, restock, nouvelle couleur).
- **Récap quotidien** (`recap.py`, ~9h17 Paris) : vinyles en stock des groupes de `recap-groupes.json` + nouveaux favoris Deezer (lus à chaque run), hors albums déjà possédés. Page web : https://yuyu2109.github.io/veille-repress/

Fichiers :
- `watchlist.json` : disques surveillés, boutiques Shopify, WooCommerce (récap), merch Big Cartel, liste « officiels » (badge Officiel).
- `recap-groupes.json` : groupes suivis + empreintes des albums possédés (illisibles).
- `state.json`, `recap-etat.json`, `boutiques-statut.txt`, `docs/data.json` : écrits par les robots, ne pas modifier.
