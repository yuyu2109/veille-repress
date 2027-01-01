"""Veille repress : alerte push (ntfy) quand un vinyle recherché passe en stock
sur une boutique Shopify. Lancé toutes les ~5 min par GitHub Actions."""
import json, os, re, sys, time, urllib.parse, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (veille-repress)", "Accept": "application/json"}
VINYL = re.compile(r"\b(vinyls?|vinyles?|(?:\d ?x? ?)?lps?|12 inch)\b|\b(?:\dx)?1[02](?:\"|''|”|in\b)", re.I)
# « LP » seul ne suffit pas à côté d'un objet, ni devant « logo » : ce sont aussi les initiales de Linkin Park
SUR = re.compile(r"\b(vinyls?|vinyles?|\d ?x? ?lps?|12 inch)\b|\b(?:\dx)?1[02](?:\"|''|”|in\b)", re.I)
OBJET = re.compile(r"\blp (?:\w+ ){0,2}logo\b|\b(pendants?|pendentifs?|earrings?|boucles? d'oreilles?|necklaces?|colliers?|bracelets?|"
                   r"wristbands?|jewel(?:le)?ry|bijoux?|pewter|keyrings?|porte-cl[ée]s?|enamel pins?|pin badges?|mugs?|socks?|"
                   r"chaussettes|lanyards?|scarf|jersey|shorts|snapback|hoody|t-?shirts?|sweatshirts?)\b", re.I)
STATE = "state.json"
ATTENTE = "notifs-attente.jsonl"  # notifs refusées par ntfy (429 : quota partagé des serveurs GitHub), renvoyées au passage suivant


def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", s.lower().replace("&", " and "))
    return re.sub(r"\s+", " ", s).strip()


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def search(store, q):
    params = {
        "q": q,
        "resources[type]": "product",
        "resources[limit]": "10",
        "resources[options][unavailable_products]": "last",
    }
    url = f"https://{store}/search/suggest.json?" + urllib.parse.urlencode(params)
    return get_json(url)["resources"]["results"].get("products", [])


def matches(prod, disque):
    text = norm(f"{prod.get('title','')} {prod.get('vendor','')}")
    if norm(disque["groupe"]) not in text:
        return False
    if norm(disque["titre"]) not in norm(prod.get("title", "")):
        return False
    if any(norm(m) not in norm(prod.get("title", "")) for m in disque.get("mots", [])):
        return False
    return est_vinyle(prod.get("title", ""), f"{prod.get('type', '')} {prod.get('product_type', '')}")


def est_vinyle(titre, genre=""):
    if OBJET.search(titre) and not SUR.search(titre):
        return False  # même si la boutique l'a rangé au rayon vinyles
    return bool(VINYL.search(f"{titre} {genre}"))


def get_html(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (veille-repress)"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "replace")


def emp(disque):
    """EMP (pas Shopify) : recherche, puis pages produit dont l'adresse contient le titre."""
    base = "https://www.emp-online.fr"
    h = get_html(f"{base}/search?q=" + urllib.parse.quote(f"{disque['groupe']} {disque['titre']}"))
    links = dict.fromkeys(re.findall(r'(/p/[^"\s<>]+?\.html)', h))
    out = []
    for lk in links:
        slug = norm(urllib.parse.unquote(lk.split("/")[2]).replace("-", " "))
        if norm(disque["titre"]) not in slug:
            continue
        p = get_html(base + lk)
        m = re.search(r"<title>([^<|]+)\|\s*([^<|]+?)\s*\|", p)
        if not m:
            continue
        artfmt = m.group(2).strip()
        name = f"{artfmt} - {m.group(1).strip()}"
        if norm(disque["groupe"]) not in norm(artfmt) or not re.search(r"\b(\d-?LP|LP|Single|EP|Vinyl)$", artfmt, re.I) or "CD" in artfmt:
            continue
        if any(norm(w) not in norm(name + " " + p[:200000]) for w in disque.get("mots", [])):
            continue
        pr = re.search(r'"price" content="([\d.]+)', p)
        out.append((f"emp|{lk}", name, "InStock" in p, float(pr.group(1)) if pr else 0.0, base + lk))
        time.sleep(0.3)
    return out


def bigcartel(store):
    """Merch officiel Big Cartel : [(clé, nom, dispo, prix, url)] pour les vinyles."""
    out = []
    for p in get_json(f"https://{store}/products.json"):
        if not est_vinyle(p.get("name", "")):
            continue
        for o in p.get("options", []) or [{"id": 0, "name": p["name"], "sold_out": True}]:
            avail = p.get("status") != "sold-out" and not o.get("sold_out")
            name = p["name"] if o.get("name") in (None, p["name"]) else f"{p['name']} ({o['name']})"
            img = (p.get("images") or [{}])[0].get("url", "")
            out.append((f"{store}|{p['permalink']}|{o.get('id')}", name, avail, float(p.get("price") or 0),
                        f"https://{store}{p['url']}", img))
    return out


def notify(title, body, url=None, prio="high"):
    topic = os.environ.get("NTFY_TOPIC")
    print(f"[NOTIF] {title} :: {body} {url or ''}")
    if os.environ.get("NOTIF_FILE"):
        # Notif différée : envoyée par send_notifs.py une fois la page web à jour
        with open(os.environ["NOTIF_FILE"], "a", encoding="utf-8") as f:
            f.write(json.dumps({"title": title, "body": body, "url": url, "prio": prio}, ensure_ascii=False) + "\n")
        return
    if not topic:
        return
    headers = {"Title": title.encode("utf-8"), "Priority": prio, "Tags": "cd,rotating_light",
               "Icon": "https://yuyu2109.github.io/veille-repress/icon-192.png?v=3"}
    if url:
        headers["Click"] = url
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"),
                                 headers=headers, method="POST")
    for pause in (4, 12, 0):
        try:
            urllib.request.urlopen(req, timeout=20).read()
            return
        except OSError as e:
            print("[ERREUR] ntfy", e)
            time.sleep(pause)
    with open(ATTENTE, "a", encoding="utf-8") as f:
        f.write(json.dumps({"title": title, "body": body, "url": url, "prio": prio}, ensure_ascii=False) + "\n")


def renvoyer():
    """Notifs restées en attente ; celles qui échouent encore retournent dans le fichier."""
    if not os.path.exists(ATTENTE):
        return
    lignes = open(ATTENTE, encoding="utf-8").read().splitlines()
    open(ATTENTE, "w").close()
    for n in map(json.loads, lignes):
        notify(n["title"], n["body"], n.get("url"), prio=n.get("prio", "high"))


def main():
    if "--test" in sys.argv:
        notify("Test veille repress", "Si tu lis ça, les alertes arrivent bien sur ton téléphone.", prio="default")
        return
    if not os.environ.get("NTFY_TOPIC"):
        print("Secret NTFY_TOPIC absent : rien à faire tant qu'il n'est pas ajouté.")
        return
    cfg = json.load(open("watchlist.json", encoding="utf-8"))
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    first_run = not state
    renvoyer()
    seen, alerts, errors = {}, [], []
    from frein import Frein
    frein = Frein()
    # Une moitié de la liste d'envies par passage : chaque disque est contrôlé toutes les 10 min, avec deux fois moins de requêtes
    disques = cfg["disques"] if first_run else cfg["disques"][int(time.time() // 300) % 2::2]

    for store in cfg["boutiques"]:
        if frein.stop:
            errors.append(f"{store}: non lue, {frein.raison}")
            continue
        for d in disques:
            try:
                prods = search(store, " ".join([d["groupe"], d["titre"], *d.get("mots", [])]))
            except Exception as e:
                errors.append(f"{store}: {e}")
                frein.erreur(e)
                break  # boutique injoignable : on passe à la suivante
            frein.lue()
            for p in prods:
                if not matches(p, d):
                    continue
                handle = p["url"].split("/products/")[1].split("?")[0]
                try:
                    full = get_json(f"https://{store}/products/{handle}.js")
                except Exception as e:
                    errors.append(f"{store}/{handle}: {e}")
                    continue
                for v in full.get("variants", []):
                    key = f"{store}|{handle}|{v['id']}"
                    avail = bool(v.get("available"))
                    name = full["title"] + ("" if v.get("title") in (None, "Default Title") else f" ({v['title']})")
                    seen[key] = {"ok": avail, "name": name}
                    if avail and not state.get(key, {}).get("ok"):
                        price = v.get("price", 0) / 100
                        alerts.append((name, store, price, f"https://{store}/products/{handle}?variant={v['id']}", key, d["groupe"]))
            time.sleep(0.5)

    frein.fin(notify)

    officiels = [(s, g, bigcartel) for s, g in cfg.get("bigcartel", {}).items()]
    for store, groupe, lire in officiels:
        if not any(norm(d["groupe"]) == norm(groupe) for d in cfg["disques"]):
            continue
        try:
            items = lire(store)
        except Exception as e:
            errors.append(f"{store}: {e}")
            continue
        for d in cfg["disques"]:
            if norm(d["groupe"]) != norm(groupe):
                continue
            for key, name, avail, price, url, *_ in items:
                if norm(d["titre"]) not in norm(name) or any(norm(m) not in norm(name) for m in d.get("mots", [])):
                    continue
                seen[key] = {"ok": avail, "name": name}
                if avail and not state.get(key, {}).get("ok"):
                    alerts.append((name, store, price, url, key, d["groupe"]))

    if cfg.get("emp", True):
        for d in cfg["disques"]:
            try:
                for key, name, avail, price, url, *_ in emp(d):
                    seen[key] = {"ok": avail, "name": name}
                    if avail and not state.get(key, {}).get("ok"):
                        alerts.append((name, "EMP", price, url, key, d["groupe"]))
            except Exception as e:
                errors.append(f"www.emp-online.fr: {e}")
                break

    # On garde en mémoire les variantes non revues ce coup-ci (boutique en panne, recherche capricieuse)
    for k, v in state.items():
        seen.setdefault(k, v)

    if first_run:
        dispo = [a for a in alerts]
        body = "Veille en place. Déjà en stock : " + ("; ".join(f"{n} @ {s}" for n, s, *_ in dispo) if dispo else "rien pour l'instant.")
        notify("Veille repress activée", body[:3000], prio="default")
    else:
        for name, store, price, url, *_ in alerts:
            notify("EN STOCK : " + name[:80], f"{name}\n{store} · {price:.2f} {'€' if store in ('EMP', 'www.impericon.com', 'kingsroadmerch.eu') else '(devise de la boutique)'}\nAppuie pour ouvrir la page.", url, prio="urgent")

    # Pile des nouveautés du jour sur la page (import ici : recap.py importe veille.py)
    import jour
    from recap import LTD, currency, is_colored
    jour.alertes([] if first_run else [
        {"groupe": g, "titre": n, "prix": p or None, "devise": "EUR" if s == "EMP" else currency(s), "boutique": "emp" if s == "EMP" else s,
         "url": u, "image": "", "couleur": is_colored(n), "ltd": bool(LTD.search(n)), "envie": True, "cle": f"envie:{k}"}
        for n, s, p, u, k, g in alerts],
        lambda cle: seen.get(cle.removeprefix("envie:"), {}).get("ok") if cle.startswith("envie:") else None)

    json.dump(seen, open(STATE, "w"), ensure_ascii=False, indent=0, sort_keys=True)
    for e in errors:
        print("[ERREUR]", e)
    bad = sorted({e.split(":")[0].split("/")[0] for e in errors})
    ok = [b for b in cfg["boutiques"] + list(cfg.get("bigcartel", {})) + ["www.emp-online.fr"] if b not in bad]
    with open("boutiques-statut.txt", "w", encoding="utf-8") as f:
        f.write("Boutiques lues : " + ", ".join(ok) + "\n")
        f.write("Boutiques en erreur : " + (", ".join(bad) or "aucune") + "\n")
        f.write(f"Variantes suivies : {len(seen)}\n")
    print(f"{len(seen)} variantes suivies, {len(alerts)} nouvelle(s) dispo, {len(errors)} erreur(s)")


if __name__ == "__main__":
    main()
