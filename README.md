# Veille repress

Robots GitHub Actions gratuits, avec notifications push sur l'appli **ntfy** (canal dans le secret `NTFY_TOPIC`). Lancement par cron-job.org (jeton GitHub fine-grained, expire le 21/03/2027) ; les horaires GitHub des workflows ne servent que de secours.

## `veille.yml` (toutes les 5 min)
- `veille.py` : alerte dès qu'un disque de `watchlist.json` (`disques`, `mots` = filtre de variante) passe en stock dans les boutiques Shopify (une moitié de la liste par passage, donc toutes les 10 min), EMP et Big Cartel.
- `eclair.py` : vinyle d'un groupe suivi (hors exclus et possédés) tout juste mis en vente ou revenu en stock, d'après les 250 derniers produits de chaque boutique Shopify. Anciens favoris : éditions limitées ou colorées seulement.
- `frein.py` : si les boutiques Shopify refusent le robot (403/429), pause de 15 min au lieu d'insister ; notif si ça dure plus d'une heure, puis au retour. État : `frein-etat.json`.
- `discogs.py` (une fois par heure, secret `DISCOGS_TOKEN`) : pressages vinyle des masters de `watchlist.json` (`discogs`) ; offres en euros seulement (monnaie déduite du prix), alerte si prix + 15 € de port estimé ≤ 90 €.

## `exclus.yml` (à l'ouverture d'un ticket)
- `exclus.py` : la page prépare un ticket « Groupes suivis » (exclure / remettre) ; celui du propriétaire du dépôt met à jour `docs/exclus.json`, appliqué par le récap, les annonces et `favoris.py`. La liste d'envies (`veille.py`) n'est pas concernée.

## `recherche.yml` (à l'ouverture d'un ticket « Recherche »)
- `recherche.py` : onglet « Chercher un artiste » (`#recherche`) de la page. Cherche un artiste comme s'il était suivi (toutes les boutiques du récap, boutique officielle, derniers albums Deezer) → `docs/recherche.json`, 8 dernières recherches. « Suivre cet artiste » passe par un ticket « Groupes suivis » (`- suivre : Nom [id Deezer]`) : `exclus.py` l'ajoute à `recap-groupes.json` (`groupes`, et `ajouts` = son id Deezer).

## `recap.yml` (9h17 Paris)
- `sorties.py` : nouveaux albums/EP Deezer des groupes suivis et de tous les favoris Deezer (hors live/remix et albums déjà possédés) → section « Sorties annoncées » de la page.
- `recap.py` : vinyles en stock des groupes de `recap-groupes.json` + favoris Deezer, dans les boutiques Shopify, EMP, WooCommerce, PrestaShop et Big Cartel, hors albums possédés ou précommandés.
- `promos.py` : offres et codes promo affichés sur la page d'accueil des boutiques → `docs/promos.json`, onglet « Bons plans » (`#promos`), avec les vinyles soldés (champ `avant` = ancien prix, écrit par `recap.py` et `favoris.py`). Pas de notif. Les coupons personnels ne vont jamais ici (dépôt public).
- `send_notifs.py` : envoie les notifs seulement quand la page en ligne est à jour.

## `favoris.yml` (chaque nuit)
- `favoris.py` : vinyles en stock des favoris Deezer sans disque dans la collection (anciens favoris, `favs_base`), boutiques européennes seulement → mêlés au récap sur la page (filtre « Autres favoris Deezer »).
- `favoris_notif.py` (lancé par `recap.yml`) : ajoute leurs nouveautés limitées ou colorées à la notif du récap. Si `favoris.py` finit après le récap du jour, `favoris.yml` envoie lui-même la notif. Départ donné chaque matin par `veille.yml` (premier passage après 4 h UTC), cron GitHub en secours.

## `boutiques.yml` (lundi)
- `boutiques.py` : cherche la boutique officielle de chaque groupe suivi (sites de sa fiche Discogs + liens boutique de leur page d'accueil) et garde celles en Shopify ou Big Cartel, même sans vinyle → `boutiques-groupes.json`, lu par `eclair.py` (à tour de rôle), `recap.py` et `favoris.py`. Ajout à la main : `"hôte": {"g": "Groupe", "type": "shopify"}` ; `"non": true` écarte une boutique.

## Nouveautés du jour
- `jour.py` : les nouveautés s'empilent sur la page avec leur heure, jusqu'au premier récap du lendemain. Trois piles réunies par la page : `jour` de `docs/data.json` (récap) et de `docs/favoris.json`, `docs/nouveautes.json` (alertes immédiates de `eclair.py` et `veille.py`, avec « Déjà épuisé » si le disque est reparti). Les occasions Discogs n'y sont pas.

Page web : https://yuyu2109.github.io/veille-repress/

## Fichiers
- `watchlist.json` : `disques`, `discogs`, `boutiques` (Shopify), `woocommerce`, `prestashop`, `bigcartel`, `officiels` (badge Officiel).
- `recap-groupes.json` : groupes suivis, envies et empreintes des albums possédés (régénéré par la tâche du samedi).
- Écrits par les robots, ne pas modifier : `state.json`, `discogs-etat.json`, `eclair-etat.json`, `frein-etat.json`, `recap-etat.json`, `sorties-etat.json`, `boutiques-statut.txt`, `notifs-attente.jsonl`, `docs/data.json`, `docs/sorties.json`, `docs/favoris.json`, `docs/exclus.json`, `docs/recherche.json`, `docs/promos.json`, `docs/nouveautes.json`, `favoris-notif.json`.
