"""Tot el que té a veure amb l'òrbita: els càlculs i els dibuixos (globus en 3D i mapa de seguiment).

El satèl·lit envia la seva posició (x, y, z) en un sistema fix respecte de les estrelles: l'eix Z surt
pel pol nord i l'eix X apunta al punt on l'òrbita talla l'equador cap al nord. La Terra gira per sota.

El temps orbital va ACELERACION vegades més ràpid que el real, igual que a satelit.ino. En obrir el
programa, el Sol i la Terra estan tal com estan de veritat en aquell moment.

Els càlculs es poden provar sols, sense obrir la interfície ni connectar les plaques:
    Tests unitaris/gràfics órbita/test_calculos.py
"""
import math
import os
import random
import time
from collections import deque
from tkinter import Canvas

import numpy as np
from PIL import Image, ImageTk

CARPETA = os.path.dirname(os.path.abspath(__file__))

R_TIERRA = 6371000.0                    # Radi de la Terra en metres
G = 6.67430e-11                         # Constant gravitacional
M_TIERRA = 5.97219e24                   # Massa de la Terra
INCLINACION = math.radians(51.6)        # La mateixa que a satelit.ino
ACELERACION = 90.0                      # La mateixa que TIME_COMPRESSION a satelit.ino

LATITUD_ESTACION = 41.39                # Estació de terra: Barcelona
LONGITUD_ESTACION = 2.17

VELOCIDAD_MANIOBRA = 20.0               # km per segon real que puja o baixa en una maniobra (satelit.ino)
MARGEN_MANIOBRA = 20.0                  # Segons extra perquè arribi l'ordre i torni la posició

MAX_POSICIONES = 120                    # Últimes posicions que es guarden (unes 5 voltes)
J2000 = 946728000.0                     # 1 de gener del 2000 a les 12 h, en segons de time.time()
INICIO = time.time()                    # A partir d'aquí el temps simulat s'accelera

# Colors dels dibuixos (els mateixos que a estacio_Terra.py)
BG_MAIN = "#07090E"        # Fons general
BORDER_DIM = "#1E293B"     # Línies separadores
FG_PRIMARY = "#F1F5F9"     # Text principal
FG_MUTED = "#64748B"       # Text secundari
HUD_RED = "#FF3B4E"        # Color principal, i problemes
HUD_CYAN = "#38BDF8"       # Segon color, i tot va bé
HUD_YELLOW = "#FFC94D"     # Només a la pantalla d'alarma i al satèl·lit
FONT_HUD = "Segoe UI"


# --- CÀLCULS ---
def tiempo_simulado(t):
    """Passa de l'hora real a l'hora simulada, que va accelerada.

    Paràmetres: t = hora real, de time.time()
    Retorna: hora simulada, en el mateix format
    """
    return INICIO + (t - INICIO) * ACELERACION


def angulo_tierra(t):
    """Calcula quant ha girat la Terra sobre ella mateixa.

    Paràmetres: t = hora real (número o array)
    Retorna: angle en radians entre l'eix X i el meridià de Greenwich
    """
    dias = (tiempo_simulado(t) - J2000) / 86400
    return 2 * np.pi * ((0.7790572732640 + 1.00273781191135448 * dias) % 1.0)


def direccion_sol(t):
    """Calcula cap on és el Sol (fórmula aproximada, amb un error de menys de mig grau).

    Paràmetres: t = hora real
    Retorna: vector de longitud 1 que apunta al Sol
    """
    dias = (tiempo_simulado(t) - J2000) / 86400
    anomalia = math.radians((357.529 + 0.98560028 * dias) % 360)
    longitud = math.radians((280.459 + 0.98564736 * dias) % 360) + math.radians(
        1.915 * math.sin(anomalia) + 0.020 * math.sin(2 * anomalia))
    eje = math.radians(23.439)                                  # Inclinació de l'eix de la Terra
    return np.array([math.cos(longitud), math.cos(eje) * math.sin(longitud), math.sin(eje) * math.sin(longitud)])


def a_bordo_de_la_tierra(puntos, t):
    """Passa punts del sistema de les estrelles al sistema que gira amb la Terra.

    Paràmetres: puntos = array (..., 3), t = hora real (número, o array amb una hora per punt)
    Retorna: array igual, on l'eix X passa pel meridià de Greenwich
    """
    puntos = np.asarray(puntos, dtype=float)
    a = angulo_tierra(t)
    c, s = np.cos(a), np.sin(a)
    x, y, z = puntos[..., 0], puntos[..., 1], puntos[..., 2]
    return np.stack([c * x + s * y, c * y - s * x, z + 0 * c], axis=-1)


def latitud_longitud(puntos):
    """Calcula la latitud i la longitud de punts que giren amb la Terra.

    Paràmetres: puntos = array (..., 3)
    Retorna: (latitud, longitud) en graus
    """
    puntos = np.asarray(puntos, dtype=float)
    distancia = np.linalg.norm(puntos, axis=-1)
    return (np.degrees(np.arcsin(np.clip(puntos[..., 2] / distancia, -1, 1))),
            np.degrees(np.arctan2(puntos[..., 1], puntos[..., 0])))


def vector(latitud, longitud):
    """Fa el contrari de latitud_longitud.

    Paràmetres: latitud i longitud en graus (números o arrays)
    Retorna: vector de longitud 1 que gira amb la Terra
    """
    la, lo = np.radians(latitud), np.radians(longitud)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


ESTACION = vector(LATITUD_ESTACION, LONGITUD_ESTACION)


def velocidad(radio):
    """Velocitat d'una òrbita circular.

    Paràmetres: radio = distància al centre de la Terra en metres
    Retorna: metres per segon
    """
    return math.sqrt(G * M_TIERRA / radio)


def periodo(radio):
    """Temps que es triga a fer una volta (tercera llei de Kepler).

    Paràmetres: radio = distància al centre de la Terra en metres
    Retorna: segons reals d'una òrbita de veritat, sense accelerar
    """
    return 2 * math.pi * radio / velocidad(radio)


def fase(posicion):
    """Angle que ha recorregut el satèl·lit dins la seva òrbita.

    Paràmetres: posicion = (x, y, z) en metres
    Retorna: radians, 0 quan travessa l'equador cap al nord
    """
    x, y, z = posicion
    return math.atan2(y * math.cos(INCLINACION) + z * math.sin(INCLINACION), x)


def punto_orbita(angulo, radio):
    """Calcula un punt de l'òrbita (la mateixa fórmula que enviaOrbita() de satelit.ino).

    Paràmetres: angulo = fase en radians (número o array), radio = en metres
    Retorna: array (..., 3) en metres
    """
    s = np.sin(angulo)
    return np.stack([np.cos(angulo), s * math.cos(INCLINACION), s * math.sin(INCLINACION)], axis=-1) * radio


def avanzar(posicion, segundos):
    """Calcula on serà el satèl·lit d'aquí una estona, si no fa cap maniobra.

    Paràmetres: posicion = (x, y, z) en metres, segundos = temps real que passa (número o array)
    Retorna: array (..., 3) en metres
    """
    radio = float(np.linalg.norm(posicion))
    paso = 2 * np.pi * ACELERACION / periodo(radio)             # Radians per segon real
    return punto_orbita(fase(posicion) + paso * np.asarray(segundos, dtype=float), radio)


def en_sombra(posicion, sol):
    """Diu si la Terra tapa el Sol al satèl·lit (eclipsi).

    Paràmetres: posicion = (x, y, z) en metres, sol = vector de direccion_sol()
    Retorna: True si és a l'ombra
    """
    hacia_sol = float(np.dot(posicion, sol))
    lejos_del_eje = np.linalg.norm(np.asarray(posicion) - hacia_sol * sol)
    return bool(hacia_sol < 0 and lejos_del_eje < R_TIERRA)


def elevacion(posicion, t):
    """Calcula a quina alçada es veu el satèl·lit al cel des de l'estació.

    Paràmetres: posicion = array (..., 3) en metres, t = hora real (número o array)
    Retorna: graus sobre l'horitzó (90 = just a sobre, negatiu = no es veu)
    """
    linea = a_bordo_de_la_tierra(posicion, t) - ESTACION * R_TIERRA
    return np.degrees(np.arcsin(np.clip(linea @ ESTACION / np.linalg.norm(linea, axis=-1), -1, 1)))


def radio_visible(altitud_m):
    """Mida de la zona de la Terra que veu el satèl·lit.

    Paràmetres: altitud_m = altitud en metres
    Retorna: radi de la zona, en radians
    """
    return math.acos(R_TIERRA / (R_TIERRA + altitud_m))


def proximo_paso(posicion, t, horas=24):
    """Busca quan tornarà a passar el satèl·lit per sobre de l'estació.

    Paràmetres: posicion = (x, y, z) en metres a l'hora t, t = hora real, horas = hores simulades que es miren
    Retorna: (segons reals que falten, elevació màxima en graus), amb 0 segons si ja es veu,
             o None si no passa en tot aquest temps
    """
    futuro = np.arange(0, horas * 3600 / ACELERACION, 0.25)
    alturas = elevacion(avanzar(posicion, futuro), t + futuro)
    visibles = np.flatnonzero(alturas > 0)
    if not len(visibles):
        return None
    inicio = visibles[0]
    cortes = np.flatnonzero(alturas[inicio:] <= 0)
    final = inicio + cortes[0] if len(cortes) else len(alturas)
    return float(futuro[inicio]), float(alturas[inicio:final].max())


class Orbita:
    """Guarda les posicions que envia el satèl·lit i calcula on és entre una i la següent."""

    def __init__(self):
        """Comença sense cap posició.

        Paràmetres: cap
        Retorna: res
        """
        self.posiciones = deque(maxlen=MAX_POSICIONES)          # (x, y, z, hora). NaN = forat en el recorregut
        self.altitud_objetivo = None                            # km de l'última maniobra demanada, o None
        self.final_maniobra = 0.0                               # Hora en què ja hauria d'haver acabat
        self.margen = 6.5                                       # Segons que es pot calcular la posició sense rebre'n cap

    def nueva(self, x, y, z, t):
        """Afegeix una posició rebuda.

        Si fa massa que no n'arribava cap (pausa o enllaç perdut), el satèl·lit ha seguit orbitant:
        hi deixa un forat perquè el recorregut no travessi la Terra en línia recta.
        Paràmetres: x, y, z = metres, t = hora real
        Retorna: res
        """
        if not (x or y or z):
            return                                              # El centre de la Terra no és una posició vàlida
        if self.posiciones and t - self.posiciones[-1][3] > self.margen:
            self.posiciones.append((math.nan, math.nan, math.nan, t))
        self.posiciones.append((x, y, z, t))

    def actual(self, t):
        """Calcula on és ara, avançant l'última posició rebuda.

        Si fa massa que no arriba res, es queda a l'última posició coneguda.
        Paràmetres: t = hora real
        Retorna: (posició en metres, hora d'aquesta posició), o None si encara no n'ha arribat cap
        """
        if not self.posiciones:
            return None
        *posicion, hora = self.posiciones[-1]
        posicion = np.array(posicion)
        if t - hora > self.margen:
            return posicion, hora
        return avanzar(posicion, t - hora), t

    def altitud_km(self):
        """Altitud de l'última posició rebuda.

        Paràmetres: cap
        Retorna: quilòmetres, o None si encara no n'ha arribat cap
        """
        if not self.posiciones:
            return None
        return (math.dist(self.posiciones[-1][:3], (0, 0, 0)) - R_TIERRA) / 1000

    def pedir_altitud(self, km, t):
        """Apunta que s'ha demanat una maniobra i calcula quan hauria d'acabar.

        Paràmetres: km = nova altitud, t = hora real
        Retorna: res
        """
        diferencia = abs(km - (self.altitud_km() or km))
        self.altitud_objetivo = km
        self.final_maniobra = t + diferencia / VELOCIDAD_MANIOBRA + MARGEN_MANIOBRA

    def maniobrando(self, t):
        """Diu si el satèl·lit encara no ha arribat a l'altitud que se li ha demanat.

        Si passa massa estona (s'ha perdut l'ordre o s'ha reiniciat el satèl·lit), deixa d'esperar-la.
        Paràmetres: t = hora real
        Retorna: True si està pujant o baixant
        """
        altitud = self.altitud_km()
        return (self.altitud_objetivo is not None and altitud is not None and t < self.final_maniobra
                and abs(altitud - self.altitud_objetivo) > 3)


# --- DIBUIXOS ---
def mezclar(color_a, color_b, f):
    """Barreja dos colors.

    Paràmetres: color_a i color_b = colors "#rrggbb", f = proporció de color_b (0 a 1)
    Retorna: el color barrejat "#rrggbb"
    """
    canales = []
    for k in (1, 3, 5):
        a, b = int(color_a[k:k + 2], 16), int(color_b[k:k + 2], 16)
        canales.append(int(a + (b - a) * f))
    return "#{:02x}{:02x}{:02x}".format(*canales)


def dibujar_satelite(c, x, y, escala, etiqueta="satelite"):
    """Dibuixa un satèl·lit petit amb dos panells solars.

    Paràmetres: c = Canvas, x i y = centre, escala = mida, etiqueta = tag dels dibuixos
    Retorna: res
    """
    e = escala
    c.create_line(x - 48 * e, y, x + 48 * e, y, fill=FG_MUTED, width=2 * e, tags=etiqueta)
    for lado in (-1, 1):
        for k in range(3):
            x0 = x + lado * (18 + k * 11) * e
            c.create_rectangle(x0, y - 11 * e, x0 + lado * 9 * e, y + 11 * e, fill="#3A7BFF", outline=HUD_CYAN, tags=etiqueta)
    c.create_rectangle(x - 13 * e, y - 13 * e, x + 13 * e, y + 13 * e, fill=HUD_YELLOW, outline="", tags=etiqueta)
    c.create_oval(x - 6 * e, y - 6 * e, x + 6 * e, y + 6 * e, fill=BG_MAIN, outline=FG_PRIMARY, tags=etiqueta)
    c.create_line(x, y - 13 * e, x, y - 22 * e, fill=FG_PRIMARY, width=2, tags=etiqueta)
    c.create_oval(x - 3 * e, y - 26 * e, x + 3 * e, y - 20 * e, fill=HUD_RED, outline="", tags=etiqueta)


def cargar_texturas():
    """Obre les dues fotos de la NASA: la Terra de dia i la Terra de nit.

    Paràmetres: cap
    Retorna: (dia, nit), dos arrays de colors entre 0 i 1
    """
    texturas = []
    for nombre, defecto in (("tierra.jpg", (0.05, 0.15, 0.4)), ("tierra_noche.jpg", (0.02, 0.02, 0.05))):
        try:
            with Image.open(os.path.join(CARPETA, nombre)) as imagen:
                colores = np.asarray(imagen.convert("RGB"), dtype=np.float32) / 255
        except OSError as e:
            print(f"[SYS] No es pot obrir {nombre} ({e}). Es fa servir un color llis.")
            colores = np.full((2, 4, 3), defecto, dtype=np.float32)
        texturas.append(colores)
    dia, noche = texturas
    # Aclarim la imatge de dia, amb una mica més de blau: el mar original és gairebé negre
    dia = np.clip(dia ** 0.7 * np.array([0.88, 1.0, 1.15], dtype=np.float32) + np.array([0.0, 0.06, 0.1], dtype=np.float32), 0, 1)
    return dia, np.clip(noche ** 1.5 * 1.8, 0, 1)                   # ** 1.5 enfosqueix la terra i deixa les llums


def colores_tierra(puntos, sol, dia, noche):
    """Calcula el color de cada punt de la Terra: la foto de dia on toca el Sol i la de nit on no.

    Paràmetres: puntos = array Nx3 de longitud 1 que gira amb la Terra, sol = direcció del Sol en el mateix
                sistema, dia i noche = resultat de cargar_texturas()
    Retorna: array Nx3 de colors entre 0 i 1
    """
    altura = puntos @ sol.astype(np.float32)                        # 1 = Sol a dalt de tot, 0 = horitzó
    claridad = np.clip((altura + 0.1) / 0.25, 0, 1)[:, None]        # Franja del capvespre
    luz = (0.45 + 0.65 * np.sqrt(np.clip(altura, 0, 1)))[:, None]
    capas = []
    for textura in (dia, noche):
        alto, ancho = textura.shape[:2]
        fila = ((0.5 - np.arcsin(np.clip(puntos[:, 2], -1, 1)) / np.pi) * alto).astype(np.int32)
        columna = ((np.arctan2(puntos[:, 1], puntos[:, 0]) / (2 * np.pi) + 0.5) * ancho).astype(np.int32)
        capas.append(textura[np.clip(fila, 0, alto - 1), columna % ancho])
    return np.clip(capas[0] * luz * claridad + (capas[1] + capas[0] * 0.07) * (1 - claridad), 0, 1)


class GloboTierra(Canvas):
    """Globus terraqüi en 3D amb una imatge real de la NASA i l'òrbita del satèl·lit.

    Per a cada píxel del cercle es calcula quin punt de la Terra s'hi veu (latitud i longitud)
    i s'agafa el color d'aquell punt de la imatge. Arrossegant amb el ratolí es gira i amb la
    roda s'apropa o s'allunya. La cara il·luminada és la que toca segons l'hora, i a la part fosca
    es veuen els llums de les ciutats.
    """

    def __init__(self, parent, orbita, texturas):
        """Crea el globus i connecta el ratolí.

        Paràmetres: parent = finestra on va, orbita = objecte Orbita, texturas = resultat de cargar_texturas()
        Retorna: res
        """
        super().__init__(parent, bg=BG_MAIN, highlightthickness=0, cursor="fleur")
        self.orbita = orbita
        self.dia, self.noche = texturas
        self.azimut = self.azimut_inicial()   # Des d'on mirem la Terra
        self.elevacion = math.radians(22)
        self.zoom = 1.0
        self.raton = None                     # Última posició del ratolí mentre s'arrossega
        self.pendiente = False                # True si ja hi ha un dibuix demanat
        self.foto = None                      # Tkinter necessita que guardem la imatge
        self.clave_foto = None                # Amb què s'ha fet la imatge, per no repetir-la si no cal
        self.geometrias = {}                  # Geometria de l'esfera ja calculada per a cada radi
        self.bind("<Configure>", lambda e: self.pedir_dibujo())
        self.bind("<ButtonPress-1>", self.empezar_arrastre)
        self.bind("<B1-Motion>", self.arrastrar)
        self.bind("<ButtonRelease-1>", self.soltar)
        self.bind("<MouseWheel>", self.acercar)

    def azimut_inicial(self):
        """Tria una vista on es vegi l'estació i també la frontera entre el dia i la nit.

        Paràmetres: cap
        Retorna: angle en radians
        """
        t = time.time()
        sol = direccion_sol(t)
        frontera = [math.atan2(sol[1], sol[0]) + signo * 1.25 for signo in (-1, 1)]
        estacion = float(angulo_tierra(t)) + math.radians(LONGITUD_ESTACION)
        return max(frontera, key=lambda a: math.cos(a - estacion))

    def empezar_arrastre(self, event):
        """Guarda on s'ha clicat per començar a girar.

        Paràmetres: event = clic del ratolí
        Retorna: res
        """
        self.raton = (event.x, event.y)

    def arrastrar(self, event):
        """Gira el globus segons el moviment del ratolí.

        Paràmetres: event = moviment del ratolí
        Retorna: res
        """
        if self.raton is None:
            return
        dx, dy = event.x - self.raton[0], event.y - self.raton[1]
        self.raton = (event.x, event.y)
        self.azimut -= dx * 0.008 / self.zoom
        self.elevacion = max(-1.5, min(1.5, self.elevacion + dy * 0.008 / self.zoom))
        self.pedir_dibujo()

    def soltar(self, event):
        """Acaba de girar i torna a dibuixar la Terra amb tota la qualitat.

        Paràmetres: event = moment de deixar anar el botó
        Retorna: res
        """
        self.raton = None
        self.pedir_dibujo()

    def acercar(self, event):
        """Apropa o allunya la vista amb la roda del ratolí.

        Paràmetres: event = gir de la roda
        Retorna: res
        """
        self.zoom = max(0.6, min(2.0, self.zoom * (1.1 if event.delta > 0 else 1 / 1.1)))
        self.pedir_dibujo()

    def pedir_dibujo(self):
        """Demana un dibuix nou. Si ja n'hi ha un de pendent no en fa un altre.

        Paràmetres: cap
        Retorna: res
        """
        if not self.pendiente:
            self.pendiente = True
            self.after_idle(self.dibujar)

    def ejes_vista(self):
        """Calcula cap on apunten la dreta, el dalt i l'observador.

        Paràmetres: cap
        Retorna: matriu 3x3, amb un vector a cada fila
        """
        ca, sa = math.cos(self.azimut), math.sin(self.azimut)
        ce, se = math.cos(self.elevacion), math.sin(self.elevacion)
        return np.array([[-sa, ca, 0], [-se * ca, -se * sa, ce], [ce * ca, ce * sa, se]])

    def geometria_esfera(self, radio):
        """Calcula el que només depèn de la mida de l'esfera: els punts visibles i la vora.

        Paràmetres: radio = radi en píxels
        Retorna: (màscara del cercle, punts, brillantor, atmosfera, transparència)
        """
        if radio not in self.geometrias:
            if len(self.geometrias) > 4:      # No guardem totes les mides per on ha passat la finestra
                self.geometrias.clear()
            eje = (np.arange(2 * radio, dtype=np.float32) + 0.5 - radio) / radio
            x, y = np.meshgrid(eje, -eje)
            distancia = np.sqrt(x * x + y * y)
            alfa = (np.clip((1 - distancia) * radio, 0, 1) * 255).astype(np.uint8)     # Vora suau
            dentro = np.flatnonzero(distancia < 1)
            x, y = x.ravel()[dentro], y.ravel()[dentro]
            z = np.sqrt(1 - x * x - y * y)
            borde = 0.45 * (1 - z) ** 3                                                # Atmosfera: vora blavosa
            atmosfera = borde[:, None] * np.array([90, 190, 255], dtype=np.float32)
            brillo = ((1 - borde) * 255)[:, None]
            self.geometrias[radio] = (dentro, np.stack([x, y, z], axis=1), brillo, atmosfera, alfa)
        return self.geometrias[radio]

    def imagen_esfera(self, radio, vista, t):
        """Genera la imatge de la Terra vista des de l'angle actual.

        Mentre s'arrossega la calcula a la meitat de resolució, perquè giri amb fluïdesa.
        Paràmetres: radio = radi en píxels, vista = matriu d'ejes_vista(), t = hora real
        Retorna: PhotoImage de mida 2*radio
        """
        r = radio // 2 if self.raton is not None else radio
        dentro, puntos, brillo, atmosfera, alfa = self.geometria_esfera(r)

        p = a_bordo_de_la_tierra(puntos @ vista.astype(np.float32), t).astype(np.float32)   # Punt de la Terra de cada píxel
        color = colores_tierra(p, a_bordo_de_la_tierra(direccion_sol(t), t), self.dia, self.noche) * brillo + atmosfera

        pixeles = np.zeros((4 * r * r, 4), dtype=np.uint8)
        pixeles[dentro, :3] = np.minimum(color, 255)
        pixeles = pixeles.reshape(2 * r, 2 * r, 4)
        pixeles[..., 3] = alfa
        imagen = Image.fromarray(pixeles)
        if r != radio:
            imagen = imagen.resize((2 * radio, 2 * radio), Image.Resampling.BILINEAR)
        return ImageTk.PhotoImage(imagen, master=self)

    def dibujar_linea(self, puntos, vista, centro, escala, color, grosor):
        """Dibuixa una línia 3D. La part que queda darrere la Terra surt fina i puntejada.

        Paràmetres: puntos = array Nx3 en radis terrestres, vista = matriu d'ejes_vista(),
                    centro = (x, y) en píxels, escala = píxels per radi, color i grosor = de la línia
        Retorna: res
        """
        if len(puntos) < 2:
            return
        p = puntos @ vista.T
        oculto = (p[:, 2] < 0) & (p[:, 0] ** 2 + p[:, 1] ** 2 < 1)
        xy = np.stack([centro[0] + p[:, 0] * escala, centro[1] - p[:, 1] * escala], axis=1)
        inicio = 0
        for k in range(1, len(p)):            # Tallem la línia cada cop que s'amaga o torna a sortir
            if k == len(p) - 1 or oculto[k] != oculto[inicio]:
                tramo = xy[inicio:k + 1].ravel().tolist()
                if oculto[inicio]:
                    self.create_line(*tramo, fill=mezclar(BG_MAIN, color, 0.5), width=1, dash=(2, 5))
                else:
                    self.create_line(*tramo, fill=color, width=grosor)
                inicio = k

    def dibujar(self):
        """Dibuixa les estrelles, la Terra, l'equador, l'estació, el recorregut i el satèl·lit.

        Paràmetres: cap
        Retorna: res
        """
        self.pendiente = False
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or h < 50:
            return
        t = time.time()
        self.delete("all")
        centro = (w / 2, h / 2)
        radio = max(40, int(min(w, h) * 0.4 * self.zoom))
        vista = self.ejes_vista()

        azar = random.Random(10)              # Sempre la mateixa llavor: les estrelles no es mouen
        for _ in range(140):
            x, y, r = azar.random() * w, azar.random() * h, azar.choice((0.5, 0.5, 1, 1.5))
            self.create_oval(x - r, y - r, x + r, y + r, outline="", fill=mezclar(BG_MAIN, FG_PRIMARY, azar.uniform(0.3, 0.9)))

        clave = (radio, self.azimut, self.elevacion, self.raton is not None, int(t))
        if clave != self.clave_foto:          # La Terra gira a poc a poc: n'hi ha prou amb una imatge per segon
            self.foto = self.imagen_esfera(radio, vista, t)
            self.clave_foto = clave
        self.create_image(*centro, image=self.foto)

        angulo = np.linspace(0, 2 * np.pi, 121)
        ecuador = np.stack([np.cos(angulo), np.sin(angulo), np.zeros_like(angulo)], axis=1) * 1.002
        self.dibujar_linea(ecuador, vista, centro, radio, HUD_RED, 1)

        giro = float(angulo_tierra(t))
        estacion = np.array([ESTACION[0] * math.cos(giro) - ESTACION[1] * math.sin(giro),
                             ESTACION[0] * math.sin(giro) + ESTACION[1] * math.cos(giro), ESTACION[2]])
        ex, ey, ez = vista @ estacion
        ex, ey = centro[0] + ex * radio, centro[1] - ey * radio

        maniobrando = self.orbita.maniobrando(t)
        if maniobrando:                       # Òrbita on ha d'arribar la maniobra
            destino = punto_orbita(angulo, 1 + self.orbita.altitud_objetivo * 1000 / R_TIERRA)
            self.dibujar_linea(destino, vista, centro, radio, HUD_YELLOW, 1)

        ahora = self.orbita.actual(t)
        if ahora is not None:
            posicion = ahora[0] / R_TIERRA
            recorrido = np.array([p[:3] for p in self.orbita.posiciones] + [posicion * R_TIERRA]) / R_TIERRA
            for tramo in tramos_orbita(recorrido):
                self.dibujar_linea(tramo, vista, centro, radio, HUD_CYAN, 2)
            x, y, z = vista @ posicion
            px, py = centro[0] + x * radio, centro[1] - y * radio
            tapado = z < 0 and x * x + y * y < 1
            if ez > 0 and not tapado and elevacion(*ahora) > 0:
                self.create_line(ex, ey, px, py, fill=HUD_YELLOW, width=2, dash=(4, 4))    # Es veuen l'un a l'altre
            if tapado:
                self.create_oval(px - 7, py - 7, px + 7, py + 7, outline=HUD_RED, width=2, dash=(3, 3))
                self.create_text(px, py + 18, text="darrere la Terra", fill=FG_PRIMARY, font=(FONT_HUD, 9))
            else:
                if maniobrando:
                    largo = 20 + 8 * math.sin(t * 25)
                    self.create_polygon(px - 7, py + 7, px + 7, py + 7, px, py + 7 + largo, fill=HUD_YELLOW, outline=HUD_RED)
                dibujar_satelite(self, px, py, 0.6)
                if en_sombra(ahora[0], direccion_sol(t)):
                    self.create_text(px, py + 24, text="a l'ombra de la Terra", fill=FG_PRIMARY, font=(FONT_HUD, 9))
        if ez > 0:
            self.create_oval(ex - 4, ey - 4, ex + 4, ey + 4, fill=HUD_RED, outline=FG_PRIMARY)
            self.create_text(ex, ey + 13, text="Estació", fill=FG_PRIMARY, font=(FONT_HUD, 9, "bold"))
        self.create_text(12, h - 14, text="Arrossega per girar  ·  Roda per apropar", anchor="w", fill=FG_MUTED, font=(FONT_HUD, 9))


def tramos_orbita(posiciones):
    """Converteix les posicions rebudes en corbes suaus que segueixen l'òrbita.

    Entre dues posicions afegeix punts intermedis perquè la línia no travessi la Terra.
    Talla el recorregut on hi ha un forat (NaN) o un salt massa gran.
    Paràmetres: posiciones = array Nx3 en radis terrestres
    Retorna: llista d'arrays Mx3, un per cada tram seguit
    """
    tramos, actual = [], []
    f = np.linspace(0, 1, 7)[1:, None]
    for p in posiciones:
        if np.isnan(p).any():
            tramos.append(actual)
            actual = []
            continue
        if actual:
            a, ra, rp = actual[-1], np.linalg.norm(actual[-1]), np.linalg.norm(p)
            if ra == 0 or rp == 0 or np.dot(a, p) / (ra * rp) < -0.5:     # Més de 120°: no sabem per on ha passat
                tramos.append(actual)
                actual = [p]
                continue
            recta = a + (p - a) * f
            radios = ra + (rp - ra) * f
            actual.extend(recta / np.linalg.norm(recta, axis=1, keepdims=True) * radios)
        else:
            actual.append(p)
    tramos.append(actual)
    return [np.array(t) for t in tramos if len(t) > 1]


class MapaTierra(Canvas):
    """Mapa pla de seguiment, com els dels centres de control.

    Ensenya on és de dia i on és de nit, per on ha passat el satèl·lit, per on passarà a la propera
    volta i quina zona de la Terra veu ara mateix.
    """

    def __init__(self, parent, orbita, texturas):
        """Crea el mapa.

        Paràmetres: parent = marc on va, orbita = objecte Orbita, texturas = resultat de cargar_texturas()
        Retorna: res
        """
        super().__init__(parent, bg=BG_MAIN, highlightthickness=1, highlightbackground=BORDER_DIM, height=300)
        self.orbita = orbita
        self.dia, self.noche = texturas
        self.foto = None
        self.clave_foto = None
        latitudes = 90 - (np.arange(240) + 0.5) * 180 / 240         # Es calcula petit i després s'amplia
        longitudes = (np.arange(480) + 0.5) * 360 / 480 - 180
        lo, la = np.meshgrid(longitudes, latitudes)
        self.puntos = vector(la.ravel(), lo.ravel()).astype(np.float32)

    def a_pixeles(self, latitud, longitud):
        """Passa de latitud i longitud a píxels del mapa.

        Paràmetres: latitud i longitud en graus (números o arrays)
        Retorna: (x, y)
        """
        ancho, alto = self.mida
        return self.x0 + (longitud + 180) / 360 * ancho, self.y0 + (90 - latitud) / 180 * alto

    def dibujar_recorrido(self, puntos, color, grosor, dash=()):
        """Dibuixa una línia sobre el mapa. La talla quan surt per un costat i entra per l'altre.

        Paràmetres: puntos = array Nx3 que gira amb la Terra, color, grosor i dash = estil de la línia
        Retorna: res
        """
        latitud, longitud = latitud_longitud(puntos)
        x, y = self.a_pixeles(latitud, longitud)
        cortes = np.flatnonzero(np.abs(np.diff(longitud)) > 180) + 1
        for xs, ys in zip(np.split(x, cortes), np.split(y, cortes)):
            if len(xs) > 1:
                self.create_line(*np.stack([xs, ys], axis=1).ravel().tolist(), fill=color, width=grosor, dash=dash)

    def dibujar(self):
        """Dibuixa el mapa sencer.

        Paràmetres: cap
        Retorna: res
        """
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or h < 50:
            return
        t = time.time()
        ancho = min(w, 2 * h)                                       # El mapa sempre fa el doble d'ample que d'alt
        self.mida = (ancho, ancho // 2)
        self.x0, self.y0 = (w - ancho) // 2, (h - ancho // 2) // 2
        self.delete("all")

        clave = (self.mida, int(t))
        if clave != self.clave_foto:
            sol = a_bordo_de_la_tierra(direccion_sol(t), t)
            color = colores_tierra(self.puntos, sol, self.dia, self.noche).reshape(240, 480, 3)
            imagen = Image.fromarray((color * 255).astype(np.uint8)).resize(self.mida, Image.Resampling.BILINEAR)
            self.foto = ImageTk.PhotoImage(imagen, master=self)
            self.clave_foto = clave
        self.create_image(self.x0, self.y0, image=self.foto, anchor="nw")

        ahora = self.orbita.actual(t)
        if ahora is not None:
            posicion, hora = ahora
            radio = float(np.linalg.norm(posicion))

            futuro = np.linspace(0, periodo(radio) / ACELERACION, 90)       # La propera volta
            self.dibujar_recorrido(a_bordo_de_la_tierra(avanzar(posicion, futuro), hora + futuro), FG_PRIMARY, 1, (3, 4))

            pasado = np.array(list(self.orbita.posiciones)[-50:] + [(*posicion, hora)])
            for tramo in tramos_orbita(a_bordo_de_la_tierra(pasado[:, :3], pasado[:, 3]) / R_TIERRA):
                self.dibujar_recorrido(tramo, HUD_CYAN, 2)

            # Zona que veu el satèl·lit: un cercle al voltant del punt que té a sota
            centro = a_bordo_de_la_tierra(posicion, hora) / radio
            lado = np.cross(centro, (0, 0, 1))
            lado /= np.linalg.norm(lado)
            vuelta = np.linspace(0, 2 * np.pi, 73)[:, None]
            abertura = radio_visible(radio - R_TIERRA)
            zona = centro * math.cos(abertura) + (lado * np.cos(vuelta) + np.cross(centro, lado) * np.sin(vuelta)) * math.sin(abertura)
            visible = elevacion(posicion, hora) > 0
            self.dibujar_recorrido(zona, HUD_YELLOW if visible else HUD_CYAN, 2 if visible else 1)
            dibujar_satelite(self, *self.a_pixeles(*latitud_longitud(centro)), 0.4)

        x, y = self.a_pixeles(*latitud_longitud(ESTACION))
        self.create_oval(x - 4, y - 4, x + 4, y + 4, fill=HUD_RED, outline=FG_PRIMARY)
        self.create_text(x, y + 13, text="Estació", fill=FG_PRIMARY, font=(FONT_HUD, 8, "bold"))
