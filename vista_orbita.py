"""Vistes de la Terra: el globus en 3D i el mapa pla amb el recorregut del satèl·lit."""
import math
import os
import random
import time
from tkinter import Canvas

import numpy as np
from PIL import Image, ImageTk

from calculos_orbita import (
    ESTACION, LONGITUD_ESTACION, R_TIERRA, a_bordo_de_la_tierra, angulo_tierra, avanzar, direccion_sol,
    elevacion, en_sombra, latitud_longitud, periodo, punto_orbita, radio_visible, vector, ACELERACION
)
from estilo import *

CARPETA = os.path.dirname(os.path.abspath(__file__))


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
