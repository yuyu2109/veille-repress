# Veille repress

Toutes les ~5 min, GitHub Actions cherche les vinyles de `watchlist.json` sur les boutiques Shopify listées.
Dès qu'une variante passe en stock (repress, restock, nouvelle couleur), une notif push part sur l'appli **ntfy** (canal stocké dans le secret `NTFY_TOPIC`).

- Ajouter un disque ou une boutique : modifier `watchlist.json`.
- Tester les notifs : onglet Actions > Veille repress > Run workflow > cocher « test ».
- `state.json` = dernier état connu (ne pas modifier à la main).
