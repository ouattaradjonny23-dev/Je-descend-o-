import json
import sys
import time
import urllib.parse
import urllib.request

ZONE = "5.15,-4.35,5.60,-3.70"  # Grand Abidjan
REQUETE = f"""[out:json][timeout:180];
relation["route"="bus"]({ZONE})->.r;
.r out body;
node(r.r);
out body;"""
SERVEURS = ["https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]


def telecharger():
    corps = urllib.parse.urlencode({"data": REQUETE}).encode()
    for essai in range(3):
        for url in SERVEURS:
            try:
                r = urllib.request.Request(url, corps, {"User-Agent": "je-descends-ou/0.2"})
                with urllib.request.urlopen(r, timeout=240) as f:
                    elements = json.load(f)["elements"]
                if elements:
                    return elements
            except Exception as e:
                print("Echec", url, e)
        time.sleep(30)
    sys.exit("ERREUR: impossible de telecharger les donnees")


def convertir(elements):
    noeuds = {e["id"]: e for e in elements if e["type"] == "node"}
    lignes, reseaux = [], {}
    for rel in (e for e in elements if e["type"] == "relation"):
        t = rel.get("tags", {})
        reseau = f"{t.get('network', '')} {t.get('operator', '')}".strip()
        reseaux[reseau] = reseaux.get(reseau, 0) + 1
        if "sotra" not in reseau.lower() or not t.get("ref"):
            continue
        arrets = []
        for m in rel.get("members", []):
            role = m.get("role", "")
            n = noeuds.get(m.get("ref"))
            if m["type"] != "node" or not n or not role.startswith(("stop", "platform")):
                continue
            a = [n.get("tags", {}).get("name", ""), n["lat"], n["lon"]]
            # stop et platform voisins = un seul arret
            if arrets and abs(arrets[-1][1] - a[1]) + abs(arrets[-1][2] - a[2]) < 0.0006:
                arrets[-1][0] = arrets[-1][0] or a[0]
                continue
            arrets.append(a)
        if len(arrets) > 1:
            express = "express" in f"{reseau} {t.get('name', '')} {t.get('service', '')}".lower()
            lignes.append({"ref": t["ref"], "nom": t.get("name", ""),
                           "prix": 500 if express else 200, "arrets": arrets})
    # donner un repere aux arrets sans nom
    nommes = [a for l in lignes for a in l["arrets"] if a[0]]
    for l in lignes:
        for a in l["arrets"]:
            if not a[0]:
                d, nom = min(((abs(a[1] - b[1]) + abs(a[2] - b[2]), b[0]) for b in nommes),
                             default=(9, ""))
                a[0] = nom if d < 0.003 else "Arrêt sans nom"
    print("Reseaux trouves:", reseaux)
    return lignes


if __name__ == "__main__":
    lignes = convertir(telecharger())
    print("Lignes SOTRA:", len(lignes),
          "| Arrets:", sum(len(l["arrets"]) for l in lignes))
    if len(lignes) < 10:
        sys.exit("ERREUR: pas assez de lignes SOTRA")
    with open("lignes.json", "w", encoding="utf-8") as f:
        json.dump(lignes, f, ensure_ascii=False)
