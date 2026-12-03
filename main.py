import math
import unicodedata

from kivy.app import App
from kivy.clock import mainthread
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.storage.jsonstore import JsonStore
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.utils import platform
from plyer import gps, vibrator

VERT = (0.04, 0.42, 0.29, 1)
FONCE = (0.04, 0.18, 0.13, 1)
SEUIL = 300  # mètres


def simple(texte):
    t = unicodedata.normalize("NFD", texte)
    return "".join(c for c in t if not unicodedata.combining(c)).lower().strip()


def distance(a, b, c, d):
    x = math.radians(d - b) * math.cos(math.radians((a + c) / 2))
    y = math.radians(c - a)
    return math.hypot(x, y) * 6371000


def champ(aide, chiffres=False):
    return TextInput(hint_text=aide, multiline=False, size_hint_y=None,
                     height=dp(52), font_size="18sp",
                     input_filter="int" if chiffres else None)


def bouton(texte, action):
    b = Button(text=texte, size_hint_y=None, height=dp(56),
               background_normal="", background_color=VERT, font_size="17sp")
    b.bind(on_release=lambda *_: action())
    return b


def titre(texte, taille="18sp"):
    return Label(text=texte, color=FONCE, size_hint_y=None, height=dp(44),
                 font_size=taille, bold=True)


class JeDescendsOu(App):
    title = "Je descends où ?"

    def build(self):
        Window.clearcolor = (0.95, 0.97, 0.95, 1)
        Window.softinput_mode = "below_target"
        self.store = JsonStore(self.user_data_dir + "/trajets.json")
        self.mode = None      # "ajouter" ou "alarme"
        self.nouveau = None
        self.choix = None

        page = BoxLayout(orientation="vertical", padding=dp(16),
                         spacing=dp(8), size_hint_y=None)
        page.bind(minimum_height=page.setter("height"))

        self.dest = champ("Où vas-tu ?")
        self.budget = champ("J'ai en poche (F CFA)", True)
        self.dest.bind(text=lambda *_: self.afficher())
        self.budget.bind(text=lambda *_: self.afficher())
        self.liste = BoxLayout(orientation="vertical", spacing=dp(6),
                               size_hint_y=None)
        self.liste.bind(minimum_height=self.liste.setter("height"))
        self.etat = titre("")

        self.nom = champ("Destination")
        self.bus = champ("Numéro du bus")
        self.arret = champ("Arrêt où descendre")
        self.prix = champ("Prix (F CFA)", True)

        for w in (titre("Je descends où ?", "26sp"), self.dest, self.budget,
                  self.liste, self.etat,
                  bouton("Arrêter l'alarme", self.arreter),
                  titre("Ajouter un trajet (depuis l'arrêt de descente)", "15sp"),
                  self.nom, self.bus, self.arret, self.prix,
                  bouton("Enregistrer ici", self.ajouter)):
            page.add_widget(w)

        self.afficher()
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

    def afficher(self):
        self.liste.clear_widgets()
        mot = simple(self.dest.text)
        budget = int(self.budget.text) if self.budget.text.isdigit() else None
        for cle in self.store.keys():
            t = self.store.get(cle)
            if mot in simple(t["nom"]) and (budget is None or t["prix"] <= budget):
                texte = f"{t['nom']} · Bus {t['bus']} · {t['prix']} F"
                self.liste.add_widget(bouton(texte, lambda t=t: self.activer(t)))

    def dire(self, texte):
        self.etat.text = texte

    def demarrer_gps(self):
        try:
            gps.configure(on_location=self.position)
            gps.start(minTime=2000, minDistance=0)
            Window.allow_screensaver = False
            return True
        except Exception:
            self.dire("GPS indisponible")
            return False

    def arreter(self):
        if self.mode:
            gps.stop()
        self.mode = None
        Window.allow_screensaver = True
        self.dire("")

    def ajouter(self):
        champs = (self.nom, self.bus, self.arret, self.prix)
        if not all(c.text.strip() for c in champs) or not self.prix.text.isdigit():
            return self.dire("Remplis les 4 cases")
        self.arreter()
        self.nouveau = dict(nom=self.nom.text.strip(), bus=self.bus.text.strip(),
                            arret=self.arret.text.strip(), prix=int(self.prix.text))
        if self.demarrer_gps():
            self.mode = "ajouter"
            self.dire("Recherche GPS...")

    def activer(self, trajet):
        self.arreter()
        self.choix = trajet
        if self.demarrer_gps():
            self.mode = "alarme"
            self.dire(f"Bus {trajet['bus']} : descends à {trajet['arret']}")

    @mainthread
    def position(self, **p):
        if self.mode == "ajouter":
            if p.get("accuracy", 0) > 50:
                return self.dire("GPS pas encore précis...")
            self.nouveau.update(lat=p["lat"], lon=p["lon"])
            numero = 1
            while self.store.exists(str(numero)):
                numero += 1
            self.store.put(str(numero), **self.nouveau)
            self.arreter()
            for c in (self.nom, self.bus, self.arret, self.prix):
                c.text = ""
            self.afficher()
            self.dire("Trajet enregistré")
        elif self.mode == "alarme":
            d = distance(p["lat"], p["lon"], self.choix["lat"], self.choix["lon"])
            if d > SEUIL:
                return self.dire(f"{self.choix['arret']} : encore {d:.0f} m")
            self.arreter()
            self.dire("PRÉPARE-TOI À DESCENDRE !")
            try:
                vibrator.vibrate(time=3)
            except Exception:
                pass


if __name__ == "__main__":
    JeDescendsOu().run()
