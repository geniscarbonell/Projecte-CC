"""Informe de missió: un PDF d'una pàgina amb el resum de la sessió."""
import math
import os
from datetime import datetime

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from PIL import Image

from calculos_orbita import LATITUD_ESTACION, LONGITUD_ESTACION, a_bordo_de_la_tierra, latitud_longitud

ROJO, AZUL, GRIS, NEGRO = "#D92D40", "#0E7FBF", "#64748B", "#0F172A"


def resumen(valores, unidad):
    """Escriu el mínim, la mitjana i el màxim d'una llista.

    Paràmetres: valores = llista de números, unidad = text de la unitat
    Retorna: text
    """
    if not valores:
        return "sense dades"
    return f"{min(valores):.1f} / {sum(valores) / len(valores):.1f} / {max(valores):.1f} {unidad}"


def dibujar_mapa(eje, posiciones, imagen):
    """Dibuixa el recorregut del satèl·lit sobre el mapa.

    Paràmetres: eje = eix de Matplotlib, posiciones = llista de (x, y, z, hora), imagen = foto de la Terra
    Retorna: res
    """
    if os.path.exists(imagen):
        with Image.open(imagen) as foto:
            colores = np.asarray(foto.convert("RGB").resize((960, 480))) / 255
        eje.imshow(colores ** 0.6, extent=(-180, 180, -90, 90))             # ** 0.6 = una mica més clara
    if posiciones:
        p = np.array(posiciones)
        latitud, longitud = latitud_longitud(a_bordo_de_la_tierra(p[:, :3], p[:, 3]))
        eje.plot(longitud, latitud, "o", color="#38BDF8", markersize=3)
    eje.plot(LONGITUD_ESTACION, LATITUD_ESTACION, "^", color=ROJO, markeredgecolor="white", markersize=8)
    eje.set(xlim=(-180, 180), ylim=(-90, 90), xticks=range(-180, 181, 60), yticks=range(-90, 91, 45))
    eje.tick_params(labelsize=7, colors=GRIS)


def crear_informe(ruta, datos):
    """Crea el PDF de l'informe.

    Paràmetres: ruta = fitxer on es desa,
                datos = diccionari amb "inicio" (datetime), "tiempo", "temperaturas", "humedades", "tiempo_media",
                "medias", "limite", "altitud" (km o None), "errores", "posiciones", "eventos" (línies del diari)
                i "imagen" (foto de la Terra)
    Retorna: res
    """
    ahora = datetime.now()
    eventos = [e.strip().split(" | ", 2) for e in datos["eventos"]]
    eventos = [e for e in eventos if len(e) == 3]
    cuenta = {tipo: sum(e[1] == tipo for e in eventos) for tipo in ("Comando", "Alarma", "Observacio")}

    hoja = Figure(figsize=(8.27, 11.69), facecolor="white")                 # Mida A4
    hoja.text(0.07, 0.95, "Informe de missió", fontsize=24, fontweight="bold", color=NEGRO)
    hoja.text(0.07, 0.93, f"Projecte sistema satèl·lit · Grup 10      {datos['inicio']:%d/%m/%Y  %H:%M} - {ahora:%H:%M}"
              f"      Durada: {(ahora - datos['inicio']).total_seconds() / 60:.0f} min", fontsize=9, color=GRIS)

    altitud = "sense dades" if datos["altitud"] is None else f"{datos['altitud']:.0f} km"
    filas = (
        ("Temperatura (mín / mitjana / màx)", resumen(datos["temperaturas"], "°C")),
        ("Humitat (mín / mitjana / màx)", resumen(datos["humedades"], "%")),
        ("Límit de temperatura", f"{datos['limite']:.1f} °C"),
        ("Lectures de temperatura", str(len(datos["temperaturas"]))),
        ("Altitud de l'òrbita", altitud),
        ("Missatges amb errors descartats", str(datos["errores"])),
        ("Ordres / alarmes / notes", f"{cuenta['Comando']} / {cuenta['Alarma']} / {cuenta['Observacio']}"),
    )
    for k, (nombre, valor) in enumerate(filas):
        y = 0.895 - k * 0.02
        hoja.text(0.07, y, nombre, fontsize=10, color=GRIS)
        hoja.text(0.45, y, valor, fontsize=10, fontweight="bold", color=NEGRO)

    eje = hoja.add_axes((0.09, 0.56, 0.84, 0.165))
    eje.set_title("Temperatura i humitat", loc="left", fontsize=11, fontweight="bold", color=NEGRO)
    eje.plot(datos["tiempo"], datos["temperaturas"], color=ROJO, label="Temperatura (°C)")
    eje.plot(datos["tiempo"], datos["humedades"], color=AZUL, label="Humitat (%)")
    eje.plot(datos["tiempo_media"], datos["medias"], "--", color=NEGRO, linewidth=1, label="Mitjana (°C)")
    eje.axhline(datos["limite"], color=ROJO, linewidth=0.8, linestyle=":", label="Límit (°C)")
    eje.set_ylim(0, 100)
    eje.set_xlabel("Temps (segons)", fontsize=8, color=GRIS)
    eje.tick_params(labelsize=7, colors=GRIS)
    eje.grid(alpha=0.25)
    eje.legend(fontsize=7, ncol=4, loc="upper right")

    eje = hoja.add_axes((0.09, 0.195, 0.84, 0.297))
    eje.set_title("Recorregut del satèl·lit (el triangle és l'estació)", loc="left", fontsize=11, fontweight="bold",
                  color=NEGRO)
    dibujar_mapa(eje, [p for p in datos["posiciones"] if not math.isnan(p[0])], datos["imagen"])

    hoja.text(0.07, 0.155, "Últimes alarmes i notes", fontsize=11, fontweight="bold", color=NEGRO)
    destacados = [e for e in eventos if e[1] != "Comando"][-8:]
    for k, (fecha, tipo, texto) in enumerate(destacados or [("", "", "Cap incidència durant la sessió.")]):
        y = 0.136 - k * 0.016
        hoja.text(0.07, y, fecha[11:], fontsize=8, color=GRIS)
        hoja.text(0.16, y, texto if len(texto) < 110 else texto[:107] + "...", fontsize=8, parse_math=False,
                  color=ROJO if tipo == "Alarma" else NEGRO)

    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with PdfPages(ruta) as pdf:
        pdf.savefig(hoja)
