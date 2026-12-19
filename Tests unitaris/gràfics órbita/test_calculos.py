"""Prova dels càlculs de l'òrbita (calculos_orbita.py). No cal tenir les plaques connectades.

S'executa amb:  python "Tests unitaris/gràfics órbita/test_calculos.py"
"""
import math
import os
import sys
import unittest
from datetime import datetime, timezone

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import calculos_orbita as co

RADIO = co.R_TIERRA + 400e3


class ProbarOrbita(unittest.TestCase):
    """Compara els càlculs amb valors coneguts."""

    def test_kepler(self):
        """A 400 km una volta dura uns 92,5 minuts, a uns 7,67 km/s (com l'ISS)."""
        self.assertAlmostEqual(co.periodo(RADIO) / 60, 92.4, delta=0.2)
        self.assertAlmostEqual(co.velocidad(RADIO) / 1000, 7.67, delta=0.01)

    def test_mas_alto_mas_lento(self):
        """Com més amunt, més lent i més triga a fer la volta."""
        self.assertLess(co.velocidad(RADIO + 300e3), co.velocidad(RADIO))
        self.assertGreater(co.periodo(RADIO + 300e3), co.periodo(RADIO))

    def test_fase(self):
        """fase() desfà el que fa punto_orbita()."""
        for angulo in (-3, -1, 0, 0.5, 2, 3):
            self.assertAlmostEqual(co.fase(co.punto_orbita(angulo, RADIO)), angulo, places=9)

    def test_una_vuelta(self):
        """Després d'un període sencer el satèl·lit torna a ser al mateix lloc."""
        inicio = co.punto_orbita(1.0, RADIO)
        final = co.avanzar(inicio, co.periodo(RADIO) / co.ACELERACION)
        self.assertLess(np.linalg.norm(final - inicio), 1)

    def test_sol(self):
        """El Sol és sobre el tròpic de Capricorn al solstici d'hivern i sobre l'equador a l'equinocci."""
        for fecha, latitud in (((2026, 12, 21, 20), -23.44), ((2026, 6, 21, 8), 23.44), ((2026, 3, 20, 15), 0)):
            t = self.hora_real(datetime(*fecha, tzinfo=timezone.utc))
            self.assertAlmostEqual(float(co.latitud_longitud(co.direccion_sol(t))[0]), latitud, delta=0.1)

    def test_giro_tierra(self):
        """A les 12 h UTC el Sol és sobre el meridià de Greenwich (amb un marge de 4,5 graus segons l'època de l'any)."""
        for mes in range(1, 13):
            t = self.hora_real(datetime(2026, mes, 15, 12, tzinfo=timezone.utc))
            sol = co.a_bordo_de_la_tierra(co.direccion_sol(t), t)
            self.assertLess(abs(float(co.latitud_longitud(sol)[1])), 4.5)

    def test_eclipse(self):
        """Hi ha ombra just darrere la Terra, però no al costat del Sol ni als laterals."""
        sol = np.array([1.0, 0, 0])
        self.assertTrue(co.en_sombra((-RADIO, 0, 0), sol))
        self.assertFalse(co.en_sombra((RADIO, 0, 0), sol))
        self.assertFalse(co.en_sombra((0, RADIO, 0), sol))

    def test_elevacion(self):
        """El satèl·lit es veu a 90 graus si és just a sobre de l'estació, i no es veu des de l'altra banda."""
        t = co.INICIO
        giro = float(co.angulo_tierra(t))
        x, y, z = co.ESTACION * RADIO
        encima = np.array([x * math.cos(giro) - y * math.sin(giro), x * math.sin(giro) + y * math.cos(giro), z])
        self.assertAlmostEqual(float(co.elevacion(encima, t)), 90, places=3)
        self.assertLess(float(co.elevacion(-encima, t)), 0)

    def test_proximo_paso(self):
        """En el moment que diu proximo_paso() el satèl·lit surt per l'horitzó."""
        for angulo in range(6):
            posicion = co.punto_orbita(angulo, RADIO)
            espera, maxima = co.proximo_paso(posicion, co.INICIO)
            if espera > 0:
                despues = float(co.elevacion(co.avanzar(posicion, espera), co.INICIO + espera))
                antes = float(co.elevacion(co.avanzar(posicion, espera - 0.5), co.INICIO + espera - 0.5))
                self.assertLess(antes, 0)
                self.assertGreater(despues, 0)
                self.assertGreaterEqual(maxima, despues)

    def test_hueco(self):
        """Si fa massa que no arriben dades, queda un forat i la posició no s'inventa."""
        orbita = co.Orbita()
        self.assertIsNone(orbita.actual(0))
        orbita.nueva(*co.punto_orbita(0, RADIO), 100)
        self.assertEqual(orbita.actual(102)[1], 102)
        self.assertEqual(orbita.actual(130)[1], 100)
        orbita.nueva(*co.punto_orbita(2, RADIO), 130)
        self.assertEqual(len(orbita.posiciones), 3)
        self.assertTrue(math.isnan(orbita.posiciones[1][0]))

    @staticmethod
    def hora_real(fecha):
        """Busca quina hora real correspon a una data simulada.

        Paràmetres: fecha = data simulada
        Retorna: hora real, en el format de time.time()
        """
        return co.INICIO + (fecha.timestamp() - co.INICIO) / co.ACELERACION


if __name__ == "__main__":
    unittest.main()
