"""Càlculs de l'òrbita: on és el satèl·lit, si té sol i quan passa per sobre de l'estació.

El satèl·lit envia la seva posició (x, y, z) en un sistema fix respecte de les estrelles: l'eix Z surt
pel pol nord i l'eix X apunta al punt on l'òrbita talla l'equador cap al nord. La Terra gira per sota.

El temps orbital va ACELERACION vegades més ràpid que el real, igual que a satelit.ino. En obrir el
programa, el Sol i la Terra estan tal com estan de veritat en aquell moment.

Aquest fitxer només fa números (no dibuixa res), i per això es pot provar sol:
    Tests unitaris/gràfics órbita/test_calculos.py
"""
import math
import time
from collections import deque

import numpy as np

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
