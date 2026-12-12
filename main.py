import json
import math
import os
import unicodedata

from kivy.app import App
from kivy.clock import mainthread
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.utils import platform
from plyer import gps, vibrator

VERT = (0.04, 0.42, 0.29, 1)
ORANGE = (0.90, 0.45, 0.05, 1)
FONCE = (0.04, 0.18, 0.13, 1)


def simple(texte):
    t = unicodedata.normalize("NFD", texte)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join(t.replace("-", " ").split())


def distance(a, b, c, d):
    x = math.radians(d - b) * math.cos(math.radians((a + c) / 2))
    return math.hypot(x, math.radians(c - a)) * 6371000


def case(lat, lon):
    return int(lat / 0.003), int(lon / 0.003)


def chercher_arrets(lignes, texte):
    """Arrets dont le nom contient le texte : {(ligne, rang): metres}."""
    mot = simple(texte)
    if len(mot) < 3:
        return {}
    return {(i, j): 0 for i, l in enumerate(lignes)
            for j, a in enumerate(l["arrets"]) if mot in simple(a[0])}


def autour(lignes, lat, lon, rayon=600):
    res = {}
    for i, l in enumerate(lignes):
        for j, a in enumerate(l["arrets"]):
            d = distance(lat, lon, a[1], a[2])
            if d <= rayon:
                res[(i, j)] = d
    return res


def itineraires(lignes, departs, arrivees):
    """Liste de trajets ; un trajet = liste de (ligne, monter, descendre)."""
    trouves = {}

    def garder(trajet):
        cle = tuple(lignes[i]["ref"] for i, _, _ in trajet)
        cout = sum(k - j for _, j, k in trajet) + sum(
            departs.get((i, j), 0) for i, j, _ in trajet[:1]) / 200
        if cle not in trouves or cout < trouves[cle][0]:
            trouves[cle] = (cout, trajet)

    fin = {}  # ligne -> rangs d'arrivee
    for i, k in arrivees:
        fin.setdefault(i, []).append(k)
    # ou monter dans une 2e ligne qui mene a destination
    grille = {}
    for i, ks in fin.items():
        for m in range(max(ks)):
            a = lignes[i]["arrets"][m]
            grille.setdefault(case(a[1], a[2]), []).append((i, m))

    for i, j in departs:
        for k in fin.get(i, []):
            if k > j:
                garder([(i, j, k)])
        for k in range(j + 1, len(lignes[i]["arrets"])):
            a = lignes[i]["arrets"][k]
            x, y = case(a[1], a[2])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for b, m in grille.get((x + dx, y + dy), []):
                        c = lignes[b]["arrets"][m]
                        if (lignes[b]["ref"] == lignes[i]["ref"]
                                or distance(a[1], a[2], c[1], c[2]) > 250):
                            continue
                        n = min(n for n in fin[b] if n > m)
                        garder([(i, j, k), (b, m, n)])

    def note(v):
        cout, trajet = v
        return len(trajet), sum(lignes[i]["prix"] for i, _, _ in trajet), cout

    return [t for _, t in sorted(trouves.values(), key=note)]


def texte_label(texte, taille="17sp", gras=False, couleur=FONCE):
    l = Label(text=texte, font_size=taille, bold=gras, color=couleur,
              size_hint_y=None, halign="left")
    l.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
           texture_size=lambda w, v: setattr(w, "height", v[1] + dp(10)))
    return l


def bouton(texte, action, couleur=VERT):
    b = Button(text=texte, size_hint_y=None, height=dp(54), font_size="16sp",
               background_normal="", background_color=couleur, halign="center")
    b.bind(size=lambda w, v: setattr(w, "text_size", (v[0] - dp(12), None)),
           on_release=lambda *_: action())
    return b


def champ(aide, chiffres=False):
    return TextInput(hint_text=aide, multiline=False, size_hint_y=None,
                     height=dp(52), font_size="18sp",
                     input_filter="int" if chiffres else None)


def colonne():
    c = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None)
    c.bind(minimum_height=c.setter("height"))
    return c


class JeDescendsOu(App):
    title = "Je descends où ?"

    def build(self):
        Window.clearcolor = (0.95, 0.97, 0.95, 1)
        Window.softinput_mode = "below_target"
        dossier = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(dossier, "lignes.json"), encoding="utf-8") as f:
            self.lignes = json.load(f)
        self.ici = None        # position GPS de depart
        self.mode = None       # "depart", "perdu" ou "alarme"
        self.cible = None

        page = colonne()
        page.padding = dp(16)
        self.depart = champ("Je suis à (nom d'un arrêt)")
        self.arrivee = champ("Je vais à (nom d'un arrêt)")
        self.argent = champ("J'ai combien ? (F CFA)", True)
        self.aide = colonne()
        self.etat = texte_label("", "19sp", True, ORANGE)
        self.resultats = colonne()
        self.depart.bind(text=self.proposer)
        self.arrivee.bind(text=self.proposer)
        for w in (texte_label("Je descends où ?", "28sp", True),
                  self.depart,
                  bouton("Partir de ma position", lambda: self.gps("depart")),
                  self.arrivee, self.aide, self.argent,
                  bouton("TROUVER MON BUS", self.trouver, ORANGE),
                  self.etat, self.resultats,
                  bouton("Je suis perdu", lambda: self.gps("perdu")),
                  texte_label(f"{len(self.lignes)} trajets SOTRA. Données "
                              "© OpenStreetMap (ODbL), parfois anciennes. "
                              "Prix à vérifier.", "12sp")):
            page.add_widget(w)
        racine = ScrollView()
        racine.add_widget(page)
        return racine

    def on_start(self):
        if platform == "android":
            from android.permissions import request_permissions, Permission
            request_permissions([Permission.ACCESS_FINE_LOCATION,
                                 Permission.ACCESS_COARSE_LOCATION])

    def on_pause(self):
        return True

    def proposer(self, source, texte):
        if source is self.depart and texte != "Ma position":
            self.ici = None
        self.aide.clear_widgets()
        mot = simple(texte)
        if len(mot) < 3 or not source.focus:
            return
        noms = sorted({a[0] for l in self.lignes for a in l["arrets"]
                       if mot in simple(a[0])})
        if texte in noms:
            return
        for nom in noms[:4]:
            self.aide.add_widget(bouton(
                nom, lambda n=nom: self.choisir(source, n), (0.3, 0.4, 0.36, 1)))

    def choisir(self, source, nom):
        source.text = nom
        self.aide.clear_widgets()

    def trouver(self):
        self.arreter()
        self.aide.clear_widgets()
        self.resultats.clear_widgets()
        departs = (autour(self.lignes, *self.ici) if self.ici
                   else chercher_arrets(self.lignes, self.depart.text))
        arrivees = chercher_arrets(self.lignes, self.arrivee.text)
        if not departs:
            return self.dire("Départ introuvable : essaie un autre nom d'arrêt")
        if not arrivees:
            return self.dire("Destination introuvable : essaie un autre nom d'arrêt")
        trajets = itineraires(self.lignes, departs, arrivees)
        if not trajets:
            return self.dire("Aucun trajet trouvé avec 2 bus au maximum")
        argent = int(self.argent.text) if self.argent.text else None
        prix = lambda t: sum(self.lignes[i]["prix"] for i, _, _ in t)
        possibles = [t for t in trajets if argent is None or prix(t) <= argent]
        if not possibles:
            moins = min(prix(t) for t in trajets)
            return self.dire(f"Il te manque {moins - argent} F (minimum {moins} F)")
        self.dire("")
        for t in possibles[:3]:
            self.resultats.add_widget(self.carte(t, prix(t), argent))

    def carte(self, trajet, total, argent):
        bloc = colonne()
        numeros = " puis ".join(self.lignes[i]["ref"] for i, _, _ in trajet)
        reste = f" · il te reste {argent - total} F" if argent is not None else ""
        bloc.add_widget(texte_label(f"BUS {numeros}\n{total} F{reste}", "22sp", True, VERT))
        for i, j, k in trajet:
            l = self.lignes[i]
            monter, descendre = l["arrets"][j], l["arrets"][k]
            sens = l["arrets"][-1][0]
            bloc.add_widget(texte_label(
                f"Bus {l['ref']}, direction {sens}\n"
                f"Monte à : {monter[0]}\n"
                f"Descends à : {descendre[0]} (après {k - j} arrêts)"))
            bloc.add_widget(bouton(f"Réveille-moi pour {descendre[0]}",
                                   lambda a=descendre: self.alarme(a)))
            bloc.add_widget(bouton(
                "Montrer au chauffeur",
                lambda n=l["ref"], a=descendre: self.montrer(n, a), ORANGE))
        return bloc

    def montrer(self, numero, arret):
        mot = Label(text=f"S'il vous plaît,\nprévenez-moi à\n\n{arret[0]}\n\n(bus {numero})",
                    font_size="30sp", halign="center")
        mot.bind(size=lambda w, v: setattr(w, "text_size", v))
        mot.valign = "middle"
        Popup(title="Touche à côté pour fermer", content=mot,
              size_hint=(0.95, 0.8)).open()

    def dire(self, texte):
        self.etat.text = texte

    def alarme(self, arret):
        self.cible = arret
        self.gps("alarme")

    def gps(self, mode):
        self.arreter()
        try:
            gps.configure(on_location=self.position)
            gps.start(minTime=2000, minDistance=0)
        except Exception:
            return self.dire("GPS indisponible")
        self.mode = mode
        Window.allow_screensaver = False
        self.dire("Recherche GPS... (active la localisation)")
        if mode == "alarme":
            self.resultats.add_widget(bouton("Arrêter l'alarme", self.arreter, ORANGE),
                                      index=len(self.resultats.children))

    def arreter(self):
        if self.mode:
            gps.stop()
        self.mode = None
        Window.allow_screensaver = True
        self.dire("")

    @mainthread
    def position(self, **p):
        lat, lon = p["lat"], p["lon"]
        if self.mode == "alarme":
            d = distance(lat, lon, self.cible[1], self.cible[2])
            if d > 300:
                return self.dire(f"{self.cible[0]} : encore {d:.0f} m")
            nom = self.cible[0]
            self.arreter()
            self.dire(f"DESCENDS BIENTÔT : {nom}")
            try:
                vibrator.vibrate(time=4)
            except Exception:
                pass
            return
        mode = self.mode
        if not mode:
            return
        self.arreter()
        proches = autour(self.lignes, lat, lon, 1500)
        if not proches:
            return self.dire("Aucun arrêt SOTRA à moins de 1,5 km")
        (i, j), d = min(proches.items(), key=lambda x: x[1])
        nom = self.lignes[i]["arrets"][j][0]
        if mode == "depart":
            self.ici = (lat, lon) if d <= 600 else self.lignes[i]["arrets"][j][1:]
            self.depart.text = "Ma position"
            self.dire(f"Arrêt le plus proche : {nom} ({d:.0f} m)")
        else:
            refs = sorted({self.lignes[a]["ref"] for a, b in proches
                           if self.lignes[a]["arrets"][b][0] == nom})
            self.dire(f"Tu es près de : {nom} ({d:.0f} m)\nBus : {', '.join(refs)}")


if __name__ == "__main__":
    JeDescendsOu().run()
