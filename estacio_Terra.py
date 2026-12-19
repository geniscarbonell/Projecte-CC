import os
import time
import math
import random
import wave
import tempfile
import threading
import queue
from collections import deque
from datetime import datetime
from tkinter import *

try:
    import winsound        # So de la sirena (només existeix a Windows)
except ImportError:
    winsound = None

import numpy as np
import serial
from PIL import Image, ImageTk
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from control_veu import Escucha        # Control per veu (fitxer control_veu.py)


# --- COLORS DE LA INTERFÍCIE (negre, vermell i blau) ---
BG_MAIN = "#07090E"        # Fons general
BG_PANEL = "#0D111A"       # Fons dels panells
BG_HEADER = "#121826"      # Barra del títol de cada panell
BG_INPUT = "#151C2B"       # Botons i camps de text
BG_RADAR = "#0B101B"       # Fons del semicercle del radar
BORDER_DIM = "#1E293B"     # Línies separadores
BORDER_GLOW = "#334155"    # Vora dels botons

FG_PRIMARY = "#F1F5F9"     # Text principal
FG_MUTED = "#64748B"       # Text secundari

HUD_RED = "#FF3B4E"        # Color principal, i problemes
HUD_RED_DARK = "#3B1219"   # Botó vermell amb el ratolí a sobre
HUD_CYAN = "#38BDF8"       # Segon color, i tot va bé
HUD_CYAN_DARK = "#0C2D42"  # Botó seleccionat o amb el ratolí a sobre
HUD_YELLOW = "#FFC94D"     # Només a la pantalla d'alarma i al satèl·lit
HUD_GREEN = "#4ADE9C"      # Només al missatge "Problema resolt!"
ALARMA_OSCURO = "#4A0714"  # La pantalla d'alarma canvia entre aquests dos colors
ALARMA_MEDIO = "#A3132B"

FONT_HUD = "Segoe UI"


# --- VALORS PER DEFECTE (han de coincidir amb els de satelit.ino i estacio_terra.ino) ---
FREQ_DEFECTE_S = 5.0       # Temperatura/humitat cada 5 s
FREQ_MIN_S = 2.0           # Mínim 2 s (el DHT11 no pot mesurar més ràpid)
FREQ_MAX_S = 60.0          # Màxim 60 s
FREQ_ORBITA_DEFECTE_S = 2.5    # Posició orbital cada 2,5 s
FREQ_ORBITA_MIN_S = 1.5    # Mínim 1,5 s (el satèl·lit envia un paquet cada ~1,4 s)
FREQ_ORBITA_MAX_S = 60.0   # Màxim 60 s
LIMIT_DEFECTE_C = 30.0     # Límit de temperatura per defecte (a la mitjana)

VIDA_PUNT_RADAR = 9.0      # Segons que un punt del radar es queda a la pantalla
MAX_PUNTS_RADAR = 20       # Quants punts com a màxim es veuen alhora
LIMIT_ENLLAC_ACTIU_S = 8.0     # Sense paquets durant 8 s (n'arriba un cada ~1,3 s) amb el satèl·lit actiu = enllaç perdut
LIMIT_ENLLAC_PAUSA_S = 20.0    # Pausat només envia el heartbeat cada 15 s: 15 s + 5 s de marge
MAX_PUNTS_ORBITA = 120     # Només es dibuixen els últims 120 punts de l'òrbita (unes 5 voltes)
SALT_ORBITA_S = 4.0        # Si la posició arriba 4 s més tard del que toca = salt al rastre
DURADA_ALARMA_S = 20.0     # Segons que dura l'alarma de temperatura si no n'arriba cap de nova
DURADA_PANTALLA_S = 30.0   # La pantalla d'alarma es tanca sola al cap de 30 s (la franja s'hi queda)
DURADA_RESUELTO_S = 3.5    # Segons que es veu el missatge "Problema resolt!"

# Estat dels sensors que envia el satèl·lit dins el heartbeat (un bit per sensor)
SENSOR_DHT = 0b01
SENSOR_US = 0b10


# --- CONNEXIÓ SÈRIE ---
# Canvia el numero del COM al que et surti al arduino
device = 'COM7'
try:
    ser = serial.Serial(device, baudrate=9600, timeout=1)
except Exception as e:
    print(f"[SYS] Port {device} no disponible ({e}). Mode interfície actiu.")
    ser = None

datos_grafica = queue.Queue()   # Serveix perquè el fil de recepció i la gràfica treballin conjuntament

simulando_error = False
errores_descartados = 0         # Els errors del checksum
TIPOS_EVENTO = {"Tot": None, "Ordres": "Comando", "Alarmes": "Alarma", "Notes": "Observacio"}   # Filtre -> tipus al fitxer
IMAGEN_TIERRA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tierra.jpg")   # Foto de la NASA
LOG_FILE = "registro_eventos.txt"   # Fitxer on es guarden els esdeveniments del programa
refrescar_eventos = False       # El fil de recepció ho posa a True i el fil principal repinta el registre

# --- ESTAT DE LA TELEMETRIA ---
freq_orbita_s = FREQ_ORBITA_DEFECTE_S   # Interval de l'òrbita que s'està fent servir
estado_sensores = 0                 # Últim estat dels sensors rebut (0 = tot bé)
ultima_alarma_temp = 0.0            # time.time() de l'última alarma de temperatura
freq_actual_s = FREQ_DEFECTE_S      # Interval de temperatura/humitat que s'està fent servir
limit_actual_c = LIMIT_DEFECTE_C    # Límit de temperatura que s'està fent servir
thread_activo = False               # Evita crear dos fils de recepció si es prem INICIAR dues vegades
telemetria_iniciada = False
en_pausa = False
ultimo_paquete = None               # time.time() de l'últim paquet del satèl·lit
t_inicio_enlace = 0.0
enlace_perdido = False
alarmas_vistas = set()              # Problemes que l'operador ja ha vist i tancat
sonido_activo = True                # Sirena de l'ordinador activada

# --- VARIABLES I CONSTANTS DE L'ÒRBITA ---
R_EARTH = 6371000          # Radi de la Terra en metres
G_GRAV = 6.67430e-11       # Constant gravitacional
M_EARTH = 5.97219e24       # Massa de la Terra

orbita_x = deque(maxlen=MAX_PUNTS_ORBITA)
orbita_y = deque(maxlen=MAX_PUNTS_ORBITA)
orbita_z = deque(maxlen=MAX_PUNTS_ORBITA)

ventana_orbita = None
globo = None                # Dibuix 3D de la Terra (GloboTierra)
info_orbita = None
ultima_orbita = 0.0         # time.time() de l'última posició rebuda


def enviar_serie(comando):
    """Envia una ordre a l'Arduino de Terra pel port sèrie. Sense port, només la mostra per consola.

    Paràmetres: comando = text de l'ordre acabat en salt de línia, p. ex. "Parar\\n"
    Retorna: res
    """
    if ser is not None and ser.is_open:
        try:
            ser.write(comando.encode('utf-8'))
        except serial.SerialException as e:
            print(f"[SYS] Error enviant '{comando.strip()}': {e}")
    else:
        print(f"[TX] {comando.strip()}")


def registrar_evento(tipo, descripcion):
    """Afegeix un esdeveniment amb data i hora al fitxer de registre.

    Paràmetres: tipo = "Alarma", "Comando" o "Observacio"; descripcion = text
    Retorna: res
    """
    global refrescar_eventos
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    linea = f"{fecha_hora} | {tipo} | {descripcion}\n"   # introdueix els tres valors separats per barres
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:   # "a" és append: afegeix al final sense esborrar
            f.write(linea)
    except Exception as e:
        print("Error desant esdeveniment:", e)
    # No toquem Tkinter des del fil de recepció: només aixequem una bandera
    # i el bucle principal (actualizar_grafica) repinta el registre
    refrescar_eventos = True


def guardar_observacion():
    """Desa al registre el text que ha escrit l'operador i buida el camp.

    Paràmetres: cap
    Retorna: res
    """
    texto = entry_obs.get().strip()
    if texto:
        registrar_evento("Observacio", texto)
        entry_obs.delete(0, END)


def actualizar_vista_eventos(*args):
    """Torna a omplir el panell del registre aplicant els filtres de tipus i de data.

    Paràmetres: args = arguments que passa Tkinter (no es fan servir)
    Retorna: res
    """
    if "txt_eventos" not in globals():
        return
    filtro_t = TIPOS_EVENTO[filtro_tipo.get()]
    filtro_f = filtro_fecha.get().strip().lower()

    txt_eventos.config(state="normal")
    txt_eventos.delete("1.0", END)

    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            for linea in f:
                partes = linea.strip().split(" | ", 2)
                if len(partes) == 3:
                    fecha_h, tipo, desc = partes
                    tipo_norm = "Observacio" if tipo in ("Observacion", "Observacio") else tipo
                    if filtro_t is not None and tipo_norm != filtro_t:
                        continue
                    if filtro_f and filtro_f not in fecha_h.lower():
                        continue

                    txt_eventos.insert(END, f"{fecha_h}\t", "fecha")
                    tag_tipo = tipo_norm if tipo_norm in ("Alarma", "Comando", "Observacio") else "default"
                    etiqueta_mostrar = {"Observacio": "Nota", "Comando": "Ordre"}.get(tipo_norm, tipo_norm)
                    txt_eventos.insert(END, f"{etiqueta_mostrar}\t", tag_tipo)
                    txt_eventos.insert(END, f"{desc}\n", "desc")

    txt_eventos.delete("end-2c", END)      # Sense la línia buida del final hi cap una entrada més
    txt_eventos.see(END)
    txt_eventos.config(state="disabled")


def actualizar_sensores(nuevo_estado):
    """Registra quins sensors han fallat o s'han recuperat des de l'últim estat rebut.

    Paràmetres: nuevo_estado = enter amb un bit per sensor (SENSOR_DHT, SENSOR_US)
    Retorna: res
    """
    global estado_sensores
    for bit, nombre in ((SENSOR_DHT, "temperatura i humitat"), (SENSOR_US, "ultrasons")):
        if nuevo_estado & bit and not estado_sensores & bit:
            registrar_evento("Alarma", f"Sensor avariat: {nombre}. Revisa les connexions")
        elif estado_sensores & bit and not nuevo_estado & bit:
            registrar_evento("Alarma", f"Sensor recuperat: {nombre}")
    estado_sensores = nuevo_estado


def recepcion():
    """Fil de recepció: llegeix línies de l'Arduino i posa les dades a la cua de la interfície.

    Paràmetres: cap
    Retorna: res (només acaba si falla el port sèrie)
    """
    global ultimo_paquete, ultima_alarma_temp
    if ser is None:
        return
    try:
        while True:
            if ser.in_waiting > 0:
                line = ser.readline().decode('utf-8', errors='ignore').rstrip()
                if not line:
                    continue

                trozos = line.split(':')

                # Trama 1: Temperatura i Humitat -> format "1:T:25.00:H:50.00"
                if trozos[0] == "1" and len(trozos) >= 5:
                    ultimo_paquete = time.time()
                    try:
                        temperatura = float(trozos[2])
                        humedad = float(trozos[4])
                        datos_grafica.put(("datos", temperatura, humedad))
                    except ValueError:
                        pass

                # Trama 2: Radar Ultrasons -> format "2:angulo:distancia"
                elif trozos[0] == "2" and len(trozos) >= 3:
                    ultimo_paquete = time.time()
                    try:
                        angulo = float(trozos[1])
                        distancia = float(trozos[2])
                        datos_grafica.put(("radar", angulo, distancia))
                    except ValueError:
                        pass

                # Trama 3: Heartbeat (latido) amb l'estat dels sensors -> format "3:0"
                elif trozos[0] == "3":
                    ultimo_paquete = time.time()
                    if len(trozos) >= 2 and trozos[1].isdigit():
                        actualizar_sensores(int(trozos[1]))

                # Trama 4: Mitjana -> format "4:Media:24.50"
                elif trozos[0] == "4" and len(trozos) >= 3:
                    ultimo_paquete = time.time()
                    try:
                        media = float(trozos[2])
                        datos_grafica.put(("media", media))
                    except ValueError:
                        pass

                # Trama 5: Error de checksum -> "5:ErrorChecksum:AA-40-00-A1-E9" (la trama corrupta en hexadecimal)
                elif trozos[0] == "5":
                    ultimo_paquete = time.time()   # Encara que sigui corrupta, vol dir que el satèl·lit ha parlat
                    datos_grafica.put(("error",))
                    trama = trozos[2] if len(trozos) >= 3 else "?"
                    registrar_evento("Alarma", f"Missatge amb errors descartat [{trama}]")

                # Trama 6: Posició orbital -> format "6:X:Y:Z"
                elif trozos[0] == "6" and len(trozos) >= 4:
                    ultimo_paquete = time.time()   # L'òrbita la calcula i l'envia el satèl·lit
                    try:
                        x = float(trozos[1])
                        y = float(trozos[2])
                        z = float(trozos[3])
                        datos_grafica.put(("orbita", x, y, z))
                    except ValueError:
                        pass

                # Alarma de temperatura excesiva desde Arduino/Satélite
                elif line in ("Límite temperatura", "Limit temperatura"):
                    ultimo_paquete = time.time()
                    ultima_alarma_temp = time.time()
                    registrar_evento("Alarma", "Temperatura massa alta: límit superat")

            else:
                time.sleep(0.005)   # Descansem 5 ms perquè el fil no consumeixi tota la CPU esperant dades

    except Exception as e:
        print("Fil de recepció aturat:", e)


def Iniciar():
    """Botó INICIAR: posa en marxa el fil de recepció (una sola vegada).

    Paràmetres: cap
    Retorna: res
    """
    global thread_activo, telemetria_iniciada, en_pausa, ultimo_paquete, t_inicio_enlace, enlace_perdido
    telemetria_iniciada = True
    en_pausa = False
    ultimo_paquete = None
    enlace_perdido = False
    t_inicio_enlace = time.time()

    if ser is not None and ser.is_open:
        ser.reset_input_buffer()   # Descartem el que s'hagi acumulat abans de prémer INICIAR

    if not thread_activo:
        thread_activo = True
        threading.Thread(target=recepcion, daemon=True).start()


def Parar():
    """Botó ATURAR: demana al satèl·lit que deixi d'enviar dades.

    Paràmetres: cap
    Retorna: res
    """
    global en_pausa
    en_pausa = True
    enviar_serie("Parar\n")
    registrar_evento("Comando", "Pausa: el satèl·lit deixa d'enviar dades")


def Reanudar():
    """Botó REPRENDRE: demana al satèl·lit que torni a enviar dades.

    Paràmetres: cap
    Retorna: res
    """
    global en_pausa, t_inicio_enlace
    en_pausa = False
    t_inicio_enlace = time.time()   # El silenci de la pausa no compta com a enllaç perdut
    enviar_serie("Reanudar\n")
    registrar_evento("Comando", "El satèl·lit torna a enviar dades")


def TerraCalcul():
    """Fa que la mitjana de temperatura es calculi a l'estació de Terra.

    Paràmetres: cap
    Retorna: res
    """
    enviar_serie("TerraCalcul\n")
    marcar_opcion(calculoTerraButton, calculoSatelitButton)
    registrar_evento("Comando", "La mitjana es calcula a Terra")


def SatelitCalcul():
    """Fa que la mitjana de temperatura es calculi al satèl·lit.

    Paràmetres: cap
    Retorna: res
    """
    enviar_serie("SatelitCalcul\n")
    marcar_opcion(calculoSatelitButton, calculoTerraButton)
    registrar_evento("Comando", "La mitjana es calcula al satèl·lit")


def AlternarError():
    """Activa o desactiva la simulació d'errors de transmissió.

    Paràmetres: cap
    Retorna: res
    """
    global simulando_error
    simulando_error = not simulando_error

    if simulando_error:
        enviar_serie("ErrorOn\n")
        errorButton.config(text="Simular errors: sí", bg=HUD_RED_DARK, fg=HUD_RED, highlightbackground=HUD_RED)
        registrar_evento("Comando", "Simulació d'errors activada")
    else:
        enviar_serie("ErrorOff\n")
        errorButton.config(text="Simular errors: no", bg=BG_INPUT, fg=FG_MUTED, highlightbackground=BORDER_GLOW)
        registrar_evento("Comando", "Simulació d'errors desactivada")


def leer_numero(variable):
    """Llegeix un número escrit per l'usuari. Accepta coma o punt decimal.

    Paràmetres: variable = StringVar del camp de text
    Retorna: el número (float), o None si el text no és un número vàlid
    """
    try:
        valor = float(variable.get().strip().replace(",", "."))
    except ValueError:
        return None
    return valor if math.isfinite(valor) else None


def leer_intervalo(variable, etiqueta, minimo, maximo):
    """Llegeix un interval en segons i, si no és correcte, ho explica a l'etiqueta.

    Paràmetres: variable = StringVar del camp, etiqueta = Label on s'escriu l'error,
                minimo i maximo = límits permesos en segons
    Retorna: els segons (float), o None si el valor no és correcte
    """
    segons = leer_numero(variable)
    if segons is None:
        etiqueta.config(text=f"Escriu un número (mínim {minimo:.1f})", fg=HUD_RED)
    elif segons < minimo:
        etiqueta.config(text=f"El mínim és {minimo:.1f} s", fg=HUD_RED)
    elif segons > maximo:
        etiqueta.config(text=f"El màxim és {maximo:.0f} s", fg=HUD_RED)
    else:
        return segons
    return None


def EnviarLimite():
    """Comprova i envia el límit de temperatura que ha escrit l'usuari.

    Paràmetres: cap
    Retorna: res
    """
    global limit_actual_c
    limite = leer_numero(limiteTemperatura)
    if limite is None:
        estadoLimite.config(text="Escriu un número (entre 0 i 100)", fg=HUD_RED)
        return
    if limite < 0 or limite > 100:
        estadoLimite.config(text="Ha de ser entre 0 i 100 °C", fg=HUD_RED)
        return

    enviar_serie(f"LimiteTemperatura:{limite}\n")
    limit_actual_c = limite
    limiteTemperatura.set("")      # El valor enviat ja surt a la línia de sota
    estadoLimite.config(text=f"Ara: {limite:.1f} °C (entre 0 i 100)", fg=HUD_CYAN)
    registrar_evento("Comando", f"Nou límit de temperatura: {limite} °C")


def EnviarFrecuencia():
    """Comprova i envia cada quants segons es vol la temperatura i la humitat.

    Paràmetres: cap
    Retorna: res
    """
    global freq_actual_s
    segons = leer_intervalo(frecuenciaDatos, estadoFrecuencia, FREQ_MIN_S, FREQ_MAX_S)
    if segons is None:
        return
    enviar_serie(f"Frecuencia:{int(segons * 1000)}\n")
    freq_actual_s = segons
    frecuenciaDatos.set("")
    estadoFrecuencia.config(text=f"Ara: cada {segons:.1f} s (mínim {FREQ_MIN_S:.1f})", fg=HUD_CYAN)
    registrar_evento("Comando", f"Temperatura i humitat cada {segons} s")


def EnviarFrecuenciaOrbita():
    """Comprova i envia cada quants segons es vol la posició orbital.

    Paràmetres: cap
    Retorna: res
    """
    global freq_orbita_s
    segons = leer_intervalo(frecuenciaOrbita, estadoFreqOrbita, FREQ_ORBITA_MIN_S, FREQ_ORBITA_MAX_S)
    if segons is None:
        return
    enviar_serie(f"FrecuenciaOrbita:{int(segons * 1000)}\n")
    freq_orbita_s = segons
    frecuenciaOrbita.set("")
    estadoFreqOrbita.config(text=f"Ara: cada {segons:.1f} s (mínim {FREQ_ORBITA_MIN_S:.1f})", fg=HUD_CYAN)
    registrar_evento("Comando", f"Posició orbital cada {segons} s")


def ActivarRastreo():
    """Posa el radar en escombratge automàtic.

    Paràmetres: cap
    Retorna: res
    """
    enviar_serie("ModoRastreo\n")
    marcar_opcion(radarAutoButton, radarJoystickButton)
    estadoRadar.config(text="El radar es mou sol d'un costat a l'altre")
    registrar_evento("Comando", "Radar en moviment automàtic")


def ActivarJoystick():
    """Posa el radar sota el control del joystick.

    Paràmetres: cap
    Retorna: res
    """
    enviar_serie("ModoJoystick\n")
    marcar_opcion(radarJoystickButton, radarAutoButton)
    estadoRadar.config(text="Apunta amb el joystick (clic = centre)")
    registrar_evento("Comando", "Radar controlat amb el joystick")


def cerrar_programa():
    """Tanca el port sèrie i la finestra principal.

    Paràmetres: cap
    Retorna: res
    """
    escucha.cancelar()
    if ser is not None and ser.is_open:
        ser.close()
    window.destroy()


# --- FINESTRA DE L'ÒRBITA EN 3D ---
class GloboTierra(Canvas):
    """Globus terraqüi en 3D amb una imatge real de la NASA i l'òrbita del satèl·lit.

    Per a cada píxel del cercle es calcula quin punt de la Terra s'hi veu (latitud i longitud)
    i s'agafa el color d'aquell punt de la imatge. Arrossegant amb el ratolí es gira i amb la
    roda s'apropa o s'allunya.
    """

    def __init__(self, parent):
        """Crea el globus i connecta el ratolí.

        Paràmetres: parent = finestra on va
        Retorna: res
        """
        super().__init__(parent, bg=BG_MAIN, highlightthickness=0, cursor="fleur")
        try:
            with Image.open(IMAGEN_TIERRA) as imagen:
                colores = np.asarray(imagen.convert("RGB"), dtype=np.float32) / 255
        except OSError as e:
            print(f"[SYS] No es pot obrir la imatge de la Terra ({e}). Es dibuixa una esfera blava.")
            colores = np.full((2, 4, 3), (0.05, 0.15, 0.4), dtype=np.float32)
        # Aclarim la imatge, amb una mica més de blau: el mar original és gairebé negre
        self.textura = np.clip(colores ** 0.7 * np.array([0.88, 1.0, 1.15], dtype=np.float32), 0, 1)
        self.azimut = math.radians(-20)       # Des d'on mirem la Terra
        self.elevacion = math.radians(22)
        self.zoom = 1.0
        self.raton = None                     # Última posició del ratolí mentre s'arrossega
        self.pendiente = False                # True si ja hi ha un dibuix demanat
        self.foto = None                      # Tkinter necessita que guardem la imatge
        self.geometrias = {}                  # Geometria de l'esfera ja calculada per a cada radi
        self.bind("<Configure>", lambda e: self.pedir_dibujo())
        self.bind("<ButtonPress-1>", self.empezar_arrastre)
        self.bind("<B1-Motion>", self.arrastrar)
        self.bind("<ButtonRelease-1>", self.soltar)
        self.bind("<MouseWheel>", self.acercar)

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
        """Calcula el que només depèn de la mida de l'esfera: els punts visibles, la llum i la vora.

        Paràmetres: radio = radi en píxels
        Retorna: (màscara del cercle, punts, llum, atmosfera, transparència)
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
            luz = 0.3 + 0.85 * np.clip(-0.4 * x + 0.45 * y + 0.8 * z, 0, 1)            # Llum des de dalt a l'esquerra
            borde = 0.45 * (1 - z) ** 3                                                # Atmosfera: vora blavosa
            atmosfera = borde[:, None] * np.array([90, 190, 255], dtype=np.float32)
            luz = (luz * (1 - borde) * 255)[:, None]
            self.geometrias[radio] = (dentro, np.stack([x, y, z], axis=1), luz, atmosfera, alfa)
        return self.geometrias[radio]

    def imagen_esfera(self, radio, vista):
        """Genera la imatge de la Terra vista des de l'angle actual.

        Mentre s'arrossega la calcula a la meitat de resolució, perquè giri amb fluïdesa.
        Paràmetres: radio = radi en píxels, vista = matriu d'ejes_vista()
        Retorna: PhotoImage de mida 2*radio
        """
        r = radio // 2 if self.raton is not None else radio
        dentro, puntos, luz, atmosfera, alfa = self.geometria_esfera(r)

        p = puntos @ vista.astype(np.float32)                       # Punt de la Terra de cada píxel
        alto, ancho = self.textura.shape[:2]
        fila = ((0.5 - np.arcsin(np.clip(p[:, 2], -1, 1)) / np.pi) * alto).astype(np.int32)
        columna = ((np.arctan2(p[:, 1], p[:, 0]) / (2 * np.pi) + 0.5) * ancho).astype(np.int32)
        color = self.textura[np.clip(fila, 0, alto - 1), columna % ancho] * luz + atmosfera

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
        """Dibuixa les estrelles, la Terra, l'equador, el recorregut i el satèl·lit.

        Paràmetres: cap (fa servir orbita_x, orbita_y i orbita_z)
        Retorna: res
        """
        self.pendiente = False
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or h < 50:
            return
        self.delete("all")
        centro = (w / 2, h / 2)
        radio = max(40, int(min(w, h) * 0.39 * self.zoom))
        vista = self.ejes_vista()

        azar = random.Random(10)              # Sempre la mateixa llavor: les estrelles no es mouen
        for _ in range(140):
            x, y, r = azar.random() * w, azar.random() * h, azar.choice((0.5, 0.5, 1, 1.5))
            self.create_oval(x - r, y - r, x + r, y + r, outline="", fill=mezclar(BG_MAIN, FG_PRIMARY, azar.uniform(0.3, 0.9)))

        self.foto = self.imagen_esfera(radio, vista)
        self.create_image(*centro, image=self.foto)

        angulo = np.linspace(0, 2 * np.pi, 121)
        ecuador = np.stack([np.cos(angulo), np.sin(angulo), np.zeros_like(angulo)], axis=1) * 1.002
        self.dibujar_linea(ecuador, vista, centro, radio, HUD_RED, 1)

        if orbita_x:
            posiciones = np.array([orbita_x, orbita_y, orbita_z]).T / R_EARTH
            for tramo in tramos_orbita(posiciones):
                self.dibujar_linea(tramo, vista, centro, radio, HUD_CYAN, 2)
            x, y, z = vista @ posiciones[-1]
            px, py = centro[0] + x * radio, centro[1] - y * radio
            if z < 0 and x * x + y * y < 1:
                self.create_oval(px - 7, py - 7, px + 7, py + 7, outline=HUD_RED, width=2, dash=(3, 3))
                self.create_text(px, py + 18, text="darrere la Terra", fill=FG_PRIMARY, font=(FONT_HUD, 9))
            else:
                dibujar_satelite(self, px, py, 0.6)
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


def abrir_ventana_orbita():
    """Obre la finestra 3D de l'òrbita amb la Terra, o la porta al davant si ja és oberta.

    Paràmetres: cap
    Retorna: res
    """
    global ventana_orbita, globo, info_orbita

    if ventana_orbita is not None and ventana_orbita.winfo_exists():
        ventana_orbita.lift()
        return

    ventana_orbita = Toplevel(window)
    ventana_orbita.title("Òrbita del satèl·lit")
    ventana_orbita.geometry("780x760")
    ventana_orbita.configure(bg=BG_MAIN)

    Frame(ventana_orbita, bg=HUD_RED, height=3).pack(fill=X)
    info_orbita = Label(
        ventana_orbita, text="Esperant la posició del satèl·lit...",
        bg=BG_PANEL, fg=HUD_CYAN, font=(FONT_HUD, 12, "bold"), pady=8
    )
    info_orbita.pack(side=BOTTOM, fill=X)

    globo = GloboTierra(ventana_orbita)
    globo.pack(fill=BOTH, expand=True)
    refrescar_grafica_orbita()


def refrescar_grafica_orbita():
    """Torna a dibuixar el globus i actualitza les dades de vol, si la finestra és oberta.

    Paràmetres: cap
    Retorna: res
    """
    if ventana_orbita is None or not ventana_orbita.winfo_exists():
        return
    globo.pedir_dibujo()
    if not orbita_x:
        return

    # Dades de vol calculades a partir de la posició (x, y, z)
    x, y, z = orbita_x[-1], orbita_y[-1], orbita_z[-1]
    dist = math.sqrt(x ** 2 + y ** 2 + z ** 2)
    if dist > 0:
        altitud_km = (dist - R_EARTH) / 1000.0
        latitud = math.degrees(math.asin(max(-1.0, min(1.0, z / dist))))
        velocitat_kms = math.sqrt(G_GRAV * M_EARTH / dist) / 1000.0
        info_orbita.config(text=f"Altitud: {altitud_km:.0f} km      Latitud: {latitud:+.1f}°      Velocitat: {velocitat_kms:.2f} km/s")


# --- COMPONENTS REUTILITZABLES ---
def crear_boton_hud(parent, text, command, accent="cyan", font_size=10):
    """Crea un botó amb l'estil de la interfície, que canvia de color en passar-hi el ratolí.

    Paràmetres: parent = marc on va, text = text, command = funció, accent = "cyan" o "red",
                font_size = mida de la lletra
    Retorna: el botó (Button)
    """
    if accent == "red":
        hover_bg = HUD_RED_DARK
        base_fg = HUD_RED
    else:
        hover_bg = HUD_CYAN_DARK
        base_fg = FG_PRIMARY

    btn = Button(
        parent,
        text=text,
        bg=BG_INPUT,
        fg=base_fg,
        activebackground=hover_bg,
        activeforeground=FG_PRIMARY,
        font=(FONT_HUD, font_size, "bold"),
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=BORDER_GLOW,
        cursor="hand2",
        command=command
    )
    # Al passar el ratolí per sobre el botó canvia de color
    btn.color_base = BG_INPUT      # marcar_opcion() el canvia quan el botó està seleccionat
    btn.bind("<Enter>", lambda e: btn.config(bg=hover_bg))
    btn.bind("<Leave>", lambda e: btn.config(bg=btn.color_base))
    return btn


def marcar_opcion(activo, inactivo):
    """Ressalta el botó de l'opció que es fa servir i apaga l'altre.

    Paràmetres: activo = botó triat, inactivo = l'altre botó
    Retorna: res
    """
    activo.color_base = HUD_CYAN_DARK
    inactivo.color_base = BG_INPUT
    activo.config(bg=HUD_CYAN_DARK, fg=HUD_CYAN)
    inactivo.config(bg=BG_INPUT, fg=FG_MUTED)


def crear_pareja_botones(parent, titulo, texto_a, comando_a, texto_b, comando_b):
    """Crea un títol i dos botons de costat per triar una de dues opcions.

    Paràmetres: parent = marc on va, titulo = text de dalt, texto_a/b = text de cada botó,
                comando_a/b = funció de cada botó
    Retorna: (botó A, botó B). El botó A comença seleccionat
    """
    Label(parent, text=titulo, bg=BG_PANEL, fg=FG_PRIMARY, font=(FONT_HUD, 10, "bold")).pack(anchor="w", pady=(0, 2))
    fila = Frame(parent, bg=BG_PANEL)
    fila.pack(fill=X)
    fila.columnconfigure((0, 1), weight=1, uniform="opcio")
    boton_a = crear_boton_hud(fila, texto_a, comando_a)
    boton_a.grid(row=0, column=0, sticky="ew", padx=(0, 3), ipady=1)
    boton_b = crear_boton_hud(fila, texto_b, comando_b)
    boton_b.grid(row=0, column=1, sticky="ew", padx=(3, 0), ipady=1)
    marcar_opcion(boton_a, boton_b)
    return boton_a, boton_b


def crear_tarjeta(parent, titulo, color):
    """Crea una targeta amb un valor en gran.

    Paràmetres: parent = marc on va, titulo = text de dalt, color = color del valor
    Retorna: el Label del valor
    """
    marco = Frame(parent, bg=BG_HEADER)
    marco.pack(side=LEFT, fill=X, expand=True, padx=4)
    Label(marco, text=titulo, bg=BG_HEADER, fg=FG_MUTED, font=(FONT_HUD, 10)).pack(pady=(4, 0))
    valor = Label(marco, text="--", width=7, bg=BG_HEADER, fg=color, font=(FONT_HUD, 24, "bold"))
    valor.pack(pady=(0, 4))
    return valor


def crear_modulo_hud(parent, titulo, color=HUD_CYAN):
    """Crea un panell amb barra de color i títol.

    Paràmetres: parent = finestra on va, titulo = text, color = color de la barra
    Retorna: (marc exterior, marc interior on es posen els elements)
    """
    outer = Frame(parent, bg=BG_PANEL, highlightbackground=BORDER_DIM, highlightthickness=1)
    Frame(outer, bg=color, height=3).pack(fill=X)
    Label(outer, text=titulo, bg=BG_HEADER, fg=FG_PRIMARY, font=(FONT_HUD, 11, "bold"),
          anchor="w", padx=12, pady=4).pack(fill=X)
    body = Frame(outer, bg=BG_PANEL)
    body.pack(fill=BOTH, expand=True, padx=10, pady=8)
    return outer, body


def crear_campo_envio(parent, titulo, comando, estado):
    """Crea un camp de text buit amb el seu títol, un botó Enviar i una línia d'estat a sota.

    Paràmetres: parent = marc on va, titulo = text de dalt,
                comando = funció del botó, estado = text inicial de la línia d'estat
    Retorna: (StringVar del camp, Label d'estat)
    """
    Label(parent, text=titulo, bg=BG_PANEL, fg=FG_PRIMARY, font=(FONT_HUD, 10, "bold")).pack(anchor="w")
    fila = Frame(parent, bg=BG_PANEL)
    fila.pack(fill=X, pady=1)
    variable = StringVar()
    entrada = Entry(
        fila, textvariable=variable, bg=BG_MAIN, fg=HUD_CYAN,
        insertbackground=HUD_CYAN, relief="flat", highlightthickness=1, highlightbackground=BORDER_GLOW,
        font=(FONT_HUD, 10, "bold"), justify=CENTER, width=9
    )
    entrada.pack(side=LEFT, fill=Y, padx=(0, 5), ipady=2)
    entrada.bind("<Return>", lambda e: comando())
    crear_boton_hud(fila, "Enviar", comando, font_size=9).pack(side=LEFT, fill=X, expand=True, ipady=1)
    etiqueta = Label(parent, text=estado, bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9))
    etiqueta.pack(anchor="w", pady=(0, 1))
    return variable, etiqueta


# --- PANTALLA D'ALARMA ---
class PantallaAlarma:
    """Alarma a pantalla completa: franges de perill, un dibuix animat del problema i un botó.

    Quan l'operador la tanca, si el problema continua hi queda una franja vermella a dalt.
    El color canvia a poc a poc (menys d'un cop per segon) perquè no molesti la vista.
    """

    def __init__(self, ventana, cabecera):
        """Prepara els elements de l'alarma, encara amagats.

        Paràmetres: ventana = finestra principal, cabecera = marc de la capçalera (on va la franja)
        Retorna: res
        """
        self.ventana = ventana
        self.problema = None        # Problema que s'està ensenyant (tupla) o None
        self.resuelto = False       # True mentre es veu el missatge verd
        self.inicio = 0.0
        self.texto_franja = ""
        self.lienzo = Canvas(ventana, bg=ALARMA_OSCURO, highlightthickness=0)
        self.boton = Button(
            self.lienzo, text="D'acord, ho reviso", command=self.aceptar, cursor="hand2",
            bg=FG_PRIMARY, fg=ALARMA_OSCURO, activebackground=HUD_YELLOW, activeforeground=ALARMA_OSCURO,
            font=(FONT_HUD, 16, "bold"), relief="flat", padx=30, pady=8
        )
        self.lienzo.bind("<Return>", lambda e: self.aceptar())
        self.cabecera = cabecera
        self.franja = Canvas(cabecera, height=40, bg=HUD_RED, highlightthickness=0, cursor="hand2")
        self.franja.bind("<Button-1>", lambda e: alarmas_vistas.clear())   # Clic = torna a obrir l'alarma

    def mostrar(self, problema):
        """Obre l'alarma a pantalla completa i fa sonar la sirena.

        Paràmetres: problema = (clau, dibuix, títol, explicació, consell)
        Retorna: res
        """
        self.problema = problema
        self.resuelto = False
        self.inicio = time.time()
        self.lienzo.place(x=0, y=0, relwidth=1, relheight=1)
        self.lienzo.tk.call("raise", self.lienzo._w)     # En un Canvas, lift() només mou els dibuixos
        self.ventana.lift()                              # Davant de la finestra de l'òrbita
        self.boton.place(relx=0.5, rely=0.875, anchor=CENTER)
        self.lienzo.focus_set()
        sonar_sirena()

    def aceptar(self):
        """Tanca la pantalla i recorda que l'operador ja ha vist el problema.

        Paràmetres: cap
        Retorna: res
        """
        if self.problema is not None:
            alarmas_vistas.add(self.problema[0])
        self.problema = None
        self.resuelto = False
        self.lienzo.place_forget()
        self.ventana.focus_set()

    def resolver(self):
        """Canvia l'alarma pel missatge verd, que es tanca sol al cap d'uns segons.

        Paràmetres: cap
        Retorna: res
        """
        self.resuelto = True
        self.inicio = time.time()
        self.boton.place_forget()

    def actualizar_franja(self, texto):
        """Mostra o amaga la franja vermella de dalt.

        Paràmetres: texto = problema pendent, o "" per amagar-la
        Retorna: res
        """
        if texto and not self.texto_franja:
            self.franja.pack(fill=X, before=self.cabecera.pack_slaves()[0])
        elif not texto and self.texto_franja:
            self.franja.pack_forget()
        self.texto_franja = texto

    def animar(self):
        """Dibuixa el fotograma següent. La crida el bucle de la interfície cada 50 ms.

        Paràmetres: cap
        Retorna: res
        """
        ahora = time.time()
        if self.texto_franja:
            c = self.franja
            c.delete("all")
            ancho = c.winfo_width()
            c.config(bg=mezclar(HUD_RED, ALARMA_MEDIO, 0.5 + 0.5 * math.sin(ahora * 3)))
            c.create_text(ancho / 2, 20, text=f"⚠   {self.texto_franja}   ⚠      (clica per veure'n els detalls)",
                          fill=FG_PRIMARY, font=(FONT_HUD, 13, "bold"))
        if self.problema is None:
            return

        t = ahora - self.inicio
        if t > (DURADA_RESUELTO_S if self.resuelto else DURADA_PANTALLA_S):
            self.aceptar()
            return

        c = self.lienzo
        w, h = c.winfo_width(), c.winfo_height()
        c.delete("all")
        if self.resuelto:
            self._dibujar_resuelto(c, w, h)
            return

        clave, dibujo, titulo, explicacion, consejo = self.problema
        pulso = 0.5 + 0.5 * math.sin(t * 4)
        c.config(bg=mezclar(ALARMA_OSCURO, ALARMA_MEDIO, pulso))
        cx, cy = w / 2, h * 0.33

        # Ones que surten del dibuix
        for k in range(4):
            fase = (t * 0.5 + k / 4) % 1
            radio = 70 + fase * w * 0.45
            c.create_oval(cx - radio, cy - radio, cx + radio, cy + radio, width=3,
                          outline=mezclar(HUD_RED, ALARMA_MEDIO, fase))

        # Franges de perill que es mouen a dalt i a baix
        alto = 38
        for y0 in (0, h - alto):
            c.create_rectangle(0, y0, w, y0 + alto, fill="#1A1206", outline="")
            desplazamiento = (t * 60) % 80
            for x in range(-160, int(w) + 80, 80):
                x1 = x + desplazamiento
                c.create_polygon(x1, y0 + alto, x1 + 40, y0 + alto, x1 + 80, y0, x1 + 40, y0,
                                 fill=HUD_YELLOW, outline="")

        c.create_oval(cx - 105, cy - 105, cx + 105, cy + 105, fill=ALARMA_OSCURO, outline=HUD_RED, width=5)
        {"temperatura": self._termometro, "sensor": self._cable, "enlace": self._satelite}[dibujo](c, cx, cy, t)

        c.create_text(cx, h * 0.57, text="ALERTA", fill=HUD_YELLOW, font=(FONT_HUD, 20, "bold"))
        c.create_text(cx, h * 0.65, text=titulo, fill=FG_PRIMARY, font=(FONT_HUD, 38, "bold"), width=w * 0.92, justify=CENTER)
        c.create_text(cx, h * 0.74, text=explicacion, fill="#FFD9DE", font=(FONT_HUD, 17), width=w * 0.8, justify=CENTER)
        c.create_text(cx, h * 0.79, text=consejo, fill=HUD_YELLOW, font=(FONT_HUD, 15), width=w * 0.8, justify=CENTER)

    def _dibujar_resuelto(self, c, w, h):
        """Dibuixa la pantalla verda de problema resolt.

        Paràmetres: c = Canvas, w i h = mida en píxels
        Retorna: res
        """
        c.config(bg="#0C3B2E")
        cx, cy = w / 2, h * 0.4
        c.create_oval(cx - 95, cy - 95, cx + 95, cy + 95, outline=HUD_GREEN, width=8)
        c.create_line(cx - 45, cy + 2, cx - 12, cy + 38, cx + 50, cy - 35, fill=HUD_GREEN, width=14,
                      capstyle=ROUND, joinstyle=ROUND)
        c.create_text(cx, h * 0.65, text="Problema resolt!", fill=FG_PRIMARY, font=(FONT_HUD, 38, "bold"))
        c.create_text(cx, h * 0.74, text="Encara queda algun altre problema per revisar." if self.texto_franja
                      else "El satèl·lit torna a funcionar amb normalitat.", fill=HUD_GREEN, font=(FONT_HUD, 17))

    def _termometro(self, c, x, y, t):
        """Dibuixa un termòmetre que s'omple.

        Paràmetres: c = Canvas, x i y = centre, t = segons des que s'ha obert l'alarma
        Retorna: res
        """
        nivel = 15 + 80 * min(1, t / 1.5) + 5 * math.sin(t * 6)
        c.create_line(x, y - 65, x, y + 35, fill=FG_PRIMARY, width=34, capstyle=ROUND)
        c.create_oval(x - 30, y + 18, x + 30, y + 78, fill=FG_PRIMARY, outline="")
        c.create_line(x, y - 65, x, y + 35, fill="#3A1A24", width=22, capstyle=ROUND)
        c.create_line(x, y + 40 - nivel, x, y + 40, fill=HUD_RED, width=20, capstyle=ROUND)
        c.create_oval(x - 23, y + 25, x + 23, y + 71, fill=HUD_RED, outline="")
        for k in range(4):
            c.create_line(x + 24, y - 55 + k * 22, x + 38, y - 55 + k * 22, fill=FG_PRIMARY, width=3)

    def _cable(self, c, x, y, t):
        """Dibuixa un cable desendollat amb espurnes.

        Paràmetres: c = Canvas, x i y = centre, t = segons des que s'ha obert l'alarma
        Retorna: res
        """
        d = 14 + 8 * math.sin(t * 3)
        c.create_line(x - 95, y + 25, x - 70, y, x - 48 - d / 2, y, fill=FG_PRIMARY, width=9, smooth=True)
        c.create_line(x + 95, y - 25, x + 70, y, x + 48 + d / 2, y, fill=FG_PRIMARY, width=9, smooth=True)
        c.create_rectangle(x - 55 - d / 2, y - 24, x - 22 - d / 2, y + 24, fill=HUD_CYAN, outline="")
        c.create_rectangle(x + 22 + d / 2, y - 24, x + 55 + d / 2, y + 24, fill=HUD_CYAN, outline="")
        for dy in (-11, 11):
            c.create_line(x - 22 - d / 2, y + dy, x - 6 - d / 2, y + dy, fill=FG_PRIMARY, width=6)
        for k in range(6):
            a = math.radians(k * 60 + 30)
            largo = 34 + 14 * math.sin(t * 5 + k * 2)
            c.create_line(x + 40 * math.cos(a) * 0.5, y + 34 * math.sin(a),
                          x + largo * math.cos(a), y + (34 + largo * 0.7) * math.sin(a), fill=HUD_YELLOW, width=4)

    def _satelite(self, c, x, y, t):
        """Dibuixa el satèl·lit sense senyal.

        Paràmetres: c = Canvas, x i y = centre, t = segons des que s'ha obert l'alarma
        Retorna: res
        """
        dibujar_satelite(c, x, y - 18 + 5 * math.sin(t * 2), 1.5)
        for k in range(3):
            r = 18 + k * 16
            visible = int(t * 2.5) % 4 > k
            c.create_arc(x - r, y + 32 - r, x + r, y + 32 + r, start=235, extent=70, style=ARC, width=5,
                         outline=HUD_YELLOW if visible else "#6B2A35")
        c.create_line(x - 24, y + 34, x + 24, y + 82, fill=HUD_RED, width=8, capstyle=ROUND)
        c.create_line(x + 24, y + 34, x - 24, y + 82, fill=HUD_RED, width=8, capstyle=ROUND)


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


def preparar_sirena():
    """Crea el so de l'alarma (dos tons que s'alternen) en un fitxer temporal.

    Paràmetres: cap
    Retorna: la ruta del fitxer, o None si no es pot fer (p. ex. fora de Windows)
    """
    if winsound is None:
        return None
    try:
        ruta = os.path.join(tempfile.gettempdir(), "sirena_estacio_terra.wav")
        muestras = np.arange(int(22050 * 2.4)) / 22050
        tono = np.where((muestras / 0.4).astype(int) % 2 == 0, 660.0, 880.0)
        volumen = np.minimum(1, np.minimum(muestras, muestras[-1] - muestras) / 0.05)
        onda = (np.sin(2 * np.pi * np.cumsum(tono) / 22050) * volumen * 9000).astype("<i2")
        with wave.open(ruta, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(22050)
            f.writeframes(onda.tobytes())
        return ruta
    except OSError:
        return None


def sonar_sirena():
    """Fa sonar la sirena sense aturar el programa, si el so està activat.

    Paràmetres: cap
    Retorna: res
    """
    if not sonido_activo or ruta_sirena is None:
        return
    try:
        winsound.PlaySound(ruta_sirena, winsound.SND_FILENAME | winsound.SND_ASYNC)
    except RuntimeError:
        pass


def AlternarSonido():
    """Botó del so: activa o silencia la sirena.

    Paràmetres: cap
    Retorna: res
    """
    global sonido_activo
    sonido_activo = not sonido_activo
    sonidoButton.config(text="So: sí" if sonido_activo else "So: no")
    if not sonido_activo and winsound is not None:
        winsound.PlaySound(None, winsound.SND_PURGE)


def problemas_actuales():
    """Fa la llista de problemes que hi ha ara mateix, del més greu al menys greu.

    Paràmetres: cap (fa servir l'estat de l'enllaç, dels sensors i de la temperatura)
    Retorna: llista de tuples (clau, dibuix, títol, explicació, consell)
    """
    if enlace_perdido:     # Sense enllaç no sabem res dels sensors: només ensenyem aquest problema
        return [("enlace", "enlace", "Hem perdut el satèl·lit!", "Fa estona que no arriba cap senyal.",
                 "Comprova que tingui corrent i que les antenes estiguin ben posades.")]
    lista = []
    if time.time() - ultima_alarma_temp < max(DURADA_ALARMA_S, 4 * freq_actual_s):
        lista.append(("temperatura", "temperatura", "Massa calor al satèl·lit!",
                      f"La mitjana de temperatura ha superat els {limit_actual_c:.1f} °C tres vegades seguides.",
                      "Refreda el sensor o canvia el límit de temperatura."))
    if estado_sensores & SENSOR_DHT:
        lista.append(("dht", "sensor", "Sensor de temperatura avariat", "El sensor de temperatura i humitat no respon.",
                      "Revisa que els seus cables estiguin ben connectats."))
    if estado_sensores & SENSOR_US:
        lista.append(("us", "sensor", "El radar s'ha quedat cec!", "El sensor d'ultrasons no respon.",
                      "Revisa que els seus cables estiguin ben connectats."))
    return lista


def actualizar_alarmas():
    """Decideix quina alarma s'ha d'ensenyar i actualitza la franja i l'indicador dels sensors.

    Paràmetres: cap
    Retorna: res
    """
    problemas = problemas_actuales()
    claves = {p[0] for p in problemas}
    if not enlace_perdido:
        alarmas_vistas.intersection_update(claves)     # Si un problema torna a passar, tornem a avisar

    if pantalla_alarma.problema is not None and not pantalla_alarma.resuelto:
        clave = pantalla_alarma.problema[0]
        if clave not in claves:
            # Només diem "resolt" si ho sabem segur: hi ha enllaç i, si era la temperatura, ja ha baixat
            if enlace_perdido or ultimo_paquete is None or (clave == "temperatura" and ultima_alarma_temp > 0):
                pantalla_alarma.aceptar()
            else:
                pantalla_alarma.resolver()
    if pantalla_alarma.problema is None or pantalla_alarma.resuelto:
        nuevos = [p for p in problemas if p[0] not in alarmas_vistas]
        if nuevos:
            pantalla_alarma.mostrar(nuevos[0])

    pantalla_alarma.actualizar_franja("   ·   ".join(p[2] for p in problemas))

    if estado_sensores:
        lbl_alarmas.config(text="● Sensors: revisar", fg=HUD_RED)
    elif ultimo_paquete is None:
        lbl_alarmas.config(text="● Sensors: en espera", fg=FG_MUTED)
    else:
        lbl_alarmas.config(text="● Sensors: bé", fg=HUD_CYAN)


# --- CONFIGURACIÓ FINESTRA PRINCIPAL ---
window = Tk()
window.title("Estació de Terra · Grup 10")
window.configure(bg=BG_MAIN)
window.update_idletasks()
window.attributes("-fullscreen", True)
window.bind("<Escape>", lambda e: window.attributes("-fullscreen", False))
window.bind("<F11>", lambda e: window.attributes("-fullscreen", not window.attributes("-fullscreen")))
window.protocol("WM_DELETE_WINDOW", cerrar_programa)

window.rowconfigure(0, weight=0)
window.rowconfigure(1, weight=0)
window.rowconfigure(2, weight=1)     # Panells: l'alçada que necessiten i poca cosa més
window.rowconfigure(3, weight=4)     # Diari: gairebé tot l'espai que sobra

window.columnconfigure(0, weight=1, uniform="col")
window.columnconfigure(1, weight=1, uniform="col")
window.columnconfigure(2, weight=1, uniform="col")
window.columnconfigure(3, weight=2, uniform="col")


# --- CAPÇALERA SUPERIOR ---
header_frame = Frame(window, bg=BG_PANEL, highlightbackground=BORDER_DIM, highlightthickness=1)
header_frame.grid(row=0, column=0, columnspan=4, padx=10, pady=(10, 6), sticky="ew")

Frame(header_frame, bg=HUD_RED, height=2).pack(fill=X)

top_bar_inner = Frame(header_frame, bg=BG_PANEL)
top_bar_inner.pack(fill=X, padx=12, pady=4)

canvas_satelite = Canvas(top_bar_inner, width=120, height=56, bg=BG_PANEL, highlightthickness=0)
canvas_satelite.pack(side=LEFT, padx=(0, 10))

Label(top_bar_inner, text="Estació de Terra", bg=BG_PANEL, fg=FG_PRIMARY, font=(FONT_HUD, 20, "bold")).pack(side=LEFT)

lbl_conexion = Label(top_bar_inner, text="● Satèl·lit: en espera", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 12, "bold"))
lbl_conexion.pack(side=RIGHT, padx=(18, 0))

lbl_alarmas = Label(top_bar_inner, text="● Sensors: en espera", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 12, "bold"))
lbl_alarmas.pack(side=RIGHT, padx=(18, 0))

sonidoButton = crear_boton_hud(top_bar_inner, "So: sí", AlternarSonido)
sonidoButton.pack(side=RIGHT, padx=(18, 0), ipadx=8)

Label(top_bar_inner, text="Esc: sortir de pantalla completa", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9)).pack(side=RIGHT)

pantalla_alarma = PantallaAlarma(window, header_frame)
ruta_sirena = preparar_sirena()


def animar_satelite():
    """Mou el satèl·lit de la capçalera i li dibuixa ones mentre arriben dades.

    Paràmetres: cap
    Retorna: res
    """
    activo = ultimo_paquete is not None and not enlace_perdido and not en_pausa
    t = time.time()
    canvas_satelite.delete("all")
    for x, y in ((8, 12), (30, 48), (108, 10), (98, 50), (70, 5)):
        canvas_satelite.create_oval(x, y, x + 2, y + 2, fill=FG_MUTED, outline="")
    dibujar_satelite(canvas_satelite, 60, 28 + (3 * math.sin(t * 2) if activo else 0), 0.85)
    if activo:
        for k in range(2):
            radio = 8 + ((t * 0.8 + k / 2) % 1) * 18
            canvas_satelite.create_arc(60 - radio, 34 - radio, 60 + radio, 34 + radio, start=235, extent=70,
                                       style=ARC, outline=HUD_CYAN, width=2)


# --- BARRA DE COMANDES PRINCIPALS ---
iniciarButton = crear_boton_hud(window, "▶  Començar", Iniciar, font_size=13)
iniciarButton.grid(row=1, column=0, padx=(10, 5), pady=4, sticky="nsew", ipady=4)

pararButton = crear_boton_hud(window, "❚❚  Pausa", Parar, accent="red", font_size=13)
pararButton.grid(row=1, column=1, padx=5, pady=4, sticky="nsew", ipady=4)

reanudarButton = crear_boton_hud(window, "▶▶  Continuar", Reanudar, font_size=13)
reanudarButton.grid(row=1, column=2, padx=5, pady=4, sticky="nsew", ipady=4)

panel_test = Frame(window, bg=BG_PANEL, highlightbackground=BORDER_DIM, highlightthickness=1)
panel_test.grid(row=1, column=3, padx=(5, 10), pady=4, sticky="nsew")

errorButton = Button(
    panel_test,
    text="Simular errors: no",
    bg=BG_INPUT,
    fg=FG_MUTED,
    activebackground=HUD_RED_DARK,
    activeforeground=HUD_RED,
    font=(FONT_HUD, 10, "bold"),
    relief="flat",
    highlightthickness=1,
    highlightbackground=BORDER_GLOW,
    cursor="hand2",
    command=AlternarError
)
errorButton.pack(fill=BOTH, expand=True, padx=6, pady=(5, 2))

erroresLabel = Label(
    panel_test,
    text="Missatges amb errors: 0",
    bg=BG_PANEL,
    fg=FG_MUTED,
    font=(FONT_HUD, 9)
)
erroresLabel.pack(fill=X, pady=(0, 4))


# --- 1. PANELL ESQUERRE: GRÀFICA TEMP/HUMITAT ---
outer_grafica, panel_grafica = crear_modulo_hud(window, "Temperatura i humitat")
outer_grafica.grid(row=2, column=0, columnspan=2, padx=(10, 5), pady=5, sticky="nsew")

fila_tarjetas = Frame(panel_grafica, bg=BG_PANEL)
fila_tarjetas.pack(fill=X)
valorTemperatura = crear_tarjeta(fila_tarjetas, "Temperatura", HUD_RED)
valorHumedad = crear_tarjeta(fila_tarjetas, "Humitat", HUD_CYAN)
valorMedia = crear_tarjeta(fila_tarjetas, "Mitjana (10 últimes)", FG_PRIMARY)

figura = Figure(figsize=(5.5, 2.8), dpi=100, facecolor=BG_PANEL)
eje_unico = figura.add_subplot(111)
eje_unico.set_facecolor(BG_MAIN)

eje_unico.set_xlabel("Temps (segons)", color=FG_MUTED, fontsize=9, fontfamily=FONT_HUD)
eje_unico.set_ylabel("°C  /  %", color=FG_MUTED, fontsize=9, fontfamily=FONT_HUD)
eje_unico.set_xlim(0, 100)
eje_unico.set_ylim(0, 100)
eje_unico.tick_params(colors=FG_MUTED, labelsize=8)

for spine in eje_unico.spines.values():
    spine.set_color(BORDER_DIM)

eje_unico.grid(True, color=BORDER_DIM, linestyle=':', alpha=0.8)

linea_temperatura, = eje_unico.plot([], [], color=HUD_RED, linewidth=2.5, label='Temperatura (°C)')
linea_humedad, = eje_unico.plot([], [], color=HUD_CYAN, linewidth=2.5, label='Humitat (%)')
linea_media, = eje_unico.plot([], [], color=FG_PRIMARY, linewidth=1.5, linestyle='--', alpha=0.85, label='Mitjana (°C)')
eje_unico.legend(facecolor=BG_PANEL, edgecolor=BORDER_DIM, labelcolor=FG_PRIMARY, fontsize=8, loc='upper right')
figura.tight_layout(pad=1.5)

canvas = FigureCanvasTkAgg(figura, master=panel_grafica)
canvas.draw()
canvas.get_tk_widget().pack(fill=BOTH, expand=True)


# --- 2. PANELL CENTRAL: CONTROLS ---
outer_controles, panel_controles = crear_modulo_hud(window, "Controls", HUD_RED)
outer_controles.grid(row=2, column=2, padx=5, pady=5, sticky="nsew")

calculoTerraButton, calculoSatelitButton = crear_pareja_botones(
    panel_controles, "Qui calcula la mitjana?", "Terra", TerraCalcul, "Satèl·lit", SatelitCalcul
)

Frame(panel_controles, bg=BORDER_DIM, height=1).pack(fill=X, pady=4)

limiteTemperatura, estadoLimite = crear_campo_envio(
    panel_controles, "Avisa'm si la mitjana passa de (°C)", EnviarLimite,
    f"Ara: {LIMIT_DEFECTE_C:.1f} °C (entre 0 i 100)"
)
frecuenciaDatos, estadoFrecuencia = crear_campo_envio(
    panel_controles, "Temperatura i humitat cada (s)", EnviarFrecuencia,
    f"Ara: cada {FREQ_DEFECTE_S:.1f} s (mínim {FREQ_MIN_S:.1f})"
)
frecuenciaOrbita, estadoFreqOrbita = crear_campo_envio(
    panel_controles, "Posició orbital cada (s)", EnviarFrecuenciaOrbita,
    f"Ara: cada {FREQ_ORBITA_DEFECTE_S:.1f} s (mínim {FREQ_ORBITA_MIN_S:.1f})"
)

Frame(panel_controles, bg=BORDER_DIM, height=1).pack(fill=X, pady=5)

radarAutoButton, radarJoystickButton = crear_pareja_botones(
    panel_controles, "Qui mou el radar?", "Automàtic", ActivarRastreo, "Joystick", ActivarJoystick
)
estadoRadar = Label(panel_controles, text="El radar es mou sol d'un costat a l'altre", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9))
estadoRadar.pack(anchor="w")

orbitaButton = crear_boton_hud(panel_controles, "Veure l'òrbita en 3D", abrir_ventana_orbita, accent="red", font_size=12)
orbitaButton.pack(fill=X, side=BOTTOM, pady=(4, 0), ipady=2)


# --- 3. PANELL DRET: ESCÀNER D'ULTRASONS (AUTOAJUSTABLE SENSE TALLS) ---
outer_radar, panel_radar = crear_modulo_hud(window, "Radar d'objectes (fins a 50 cm)", HUD_RED)
outer_radar.grid(row=2, column=3, padx=(5, 10), pady=5, sticky="nsew")

# Lectura en directe de l'última trama de radar: serveix per saber si arriben dades
radarInfo = Label(
    panel_radar, text="Esperant dades del radar...",
    bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 13, "bold")
)
radarInfo.pack(side=BOTTOM, fill=X, pady=(4, 0))

canvas_radar = Canvas(panel_radar, bg=BG_MAIN, highlightthickness=0)
canvas_radar.pack(expand=True, fill=BOTH)

# Variables dinàmiques del radar (s'adapten a l'amplada i alçada reals del Canvas)
radar_geom = {"cx": 250, "cy": 300, "radio_max": 180}
distancia_max = 50
ultimo_angulo_radar = 0.0
puntos_detectados = []  # Llista de tuples (angulo, distancia, timestamp)
linea_servo = None
ultimo_redibujo_blips = 0.0


def color_blip(edad):
    """Calcula el color d'un punt del radar: com més vell, més s'esvaeix.

    Paràmetres: edad = segons des que es va detectar
    Retorna: (color en hexadecimal, intensitat entre 0 i 1)
    """
    f = max(0.0, 1.0 - edad / VIDA_PUNT_RADAR)    # 1 = punt nou, 0 = a punt de desaparèixer
    return mezclar(BG_RADAR, HUD_RED, f), f


def redibujar_blips():
    """Esborra i torna a dibuixar tots els punts del radar segons la seva edat.

    Paràmetres: cap
    Retorna: res
    """
    # Esborra i torna a dibuixar tots els punts amb el seu color segons l'edat
    global ultimo_redibujo_blips
    ultimo_redibujo_blips = time.time()
    canvas_radar.delete("blip")

    cx = radar_geom["cx"]
    cy = radar_geom["cy"]
    radio_max = radar_geom["radio_max"]
    ahora = time.time()

    for ang_p, dist_p, ts_p in puntos_detectados:
        color, f = color_blip(ahora - ts_p)
        r_p = dist_p * radio_max / distancia_max
        rad_p = math.radians(ang_p)
        x_obj = cx + r_p * math.cos(rad_p)
        y_obj = cy - r_p * math.sin(rad_p)
        radi = 5 + 4 * f     # Els punts nous són més grans
        canvas_radar.create_oval(
            x_obj - radi, y_obj - radi, x_obj + radi, y_obj + radi,
            fill=color, outline=FG_PRIMARY if f > 0.6 else color, width=1, tags="blip"
        )

    if linea_servo is not None:
        canvas_radar.tag_raise(linea_servo)


def dibujar_radar_completo(event=None):
    """Dibuixa tot el radar adaptat a la mida actual del panell.

    Paràmetres: event = esdeveniment de Tkinter (no es fa servir)
    Retorna: res
    """
    global linea_servo
    w = canvas_radar.winfo_width()
    h = canvas_radar.winfo_height()
    if w < 50 or h < 50:
        return

    # Marges suficients perquè 0°, 180°, 90° i "50" mai quedin tallats
    margen_x = 42
    margen_top = 45
    margen_bottom = 28

    radio_por_ancho = (w - 2 * margen_x) / 2.0
    radio_por_alto = h - margen_top - margen_bottom
    radio_max = max(60, min(radio_por_ancho, radio_por_alto))

    cx = w / 2.0
    cy = h - margen_bottom

    radar_geom["cx"] = cx
    radar_geom["cy"] = cy
    radar_geom["radio_max"] = radio_max

    canvas_radar.delete("all")

    # Fons semicircular fosc
    canvas_radar.create_arc(
        cx - radio_max, cy - radio_max,
        cx + radio_max, cy + radio_max,
        start=0, extent=180,
        fill=BG_RADAR, outline=""
    )

    # Arcs concèntrics de distància (10, 20, 30, 40, 50 cm)
    for distancia in range(10, 51, 10):
        radio = distancia * radio_max / distancia_max
        color_arco = "#4C1D24" if distancia == 50 else BORDER_DIM
        canvas_radar.create_arc(
            cx - radio, cy - radio,
            cx + radio, cy + radio,
            start=0, extent=180,
            style=ARC,
            outline=color_arco,
            width=1.5 if distancia == 50 else 1
        )
        canvas_radar.create_text(
            cx + radio, cy + 13,
            text=f"{distancia}",
            font=(FONT_HUD, 8),
            fill=FG_MUTED
        )

    # Línies d'angle cada 30°
    for angulo in range(0, 181, 30):
        rad = math.radians(angulo)
        x = cx + radio_max * math.cos(rad)
        y = cy - radio_max * math.sin(rad)
        canvas_radar.create_line(cx, cy, x, y, fill="#172033", dash=(2, 4))

        xt = cx + (radio_max + 22) * math.cos(rad)
        yt = cy - (radio_max + 16) * math.sin(rad)
        canvas_radar.create_text(
            xt, yt,
            text=f"{angulo}°",
            font=(FONT_HUD, 8, "bold"),
            fill=HUD_CYAN
        )

    # Línia del servo en l'últim angle conegut
    rad_s = math.radians(ultimo_angulo_radar)
    x_servo = cx + radio_max * math.cos(rad_s)
    y_servo = cy - radio_max * math.sin(rad_s)
    linea_servo = canvas_radar.create_line(cx, cy, x_servo, y_servo, fill=HUD_CYAN, width=3)

    # Emissor central
    canvas_radar.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill=HUD_RED, outline="")

    # Redibuixar punts actius amb la nova escala
    redibujar_blips()


canvas_radar.bind("<Configure>", dibujar_radar_completo)


def actualizar_radar(angulo, distancia):
    """Mou la línia del servo i afegeix un punt si hi ha un objecte dins l'abast.

    Paràmetres: angulo = graus (0-180), distancia = cm (0 = sense eco)
    Retorna: res
    """
    global ultimo_angulo_radar
    ultimo_angulo_radar = angulo

    cx = radar_geom["cx"]
    cy = radar_geom["cy"]
    radio_max = radar_geom["radio_max"]
    rad = math.radians(angulo)

    x_servo = cx + radio_max * math.cos(rad)
    y_servo = cy - radio_max * math.sin(rad)

    if linea_servo is not None:
        canvas_radar.coords(linea_servo, cx, cy, x_servo, y_servo)

    # Lectura en directe sota el radar
    if estado_sensores & SENSOR_US:
        radarInfo.config(text="El sensor del radar no respon", fg=HUD_RED)
    elif distancia <= 0:
        radarInfo.config(text=f"{angulo:.0f}°  ·  Camí lliure", fg=FG_MUTED)
    elif distancia > distancia_max:
        radarInfo.config(text=f"{angulo:.0f}°  ·  Massa lluny ({distancia:.1f} cm)", fg=FG_MUTED)
    else:
        radarInfo.config(text=f"{angulo:.0f}°  ·  Objecte a {distancia:.1f} cm", fg=HUD_RED)

    # Només es dibuixa un punt si l'objecte és dins l'abast (entre 0 i 50 cm)
    if 0 < distancia <= distancia_max:
        puntos_detectados.append((angulo, distancia, time.time()))
        if len(puntos_detectados) > MAX_PUNTS_RADAR:
            puntos_detectados.pop(0)

    redibujar_blips()


# --- 4. PANELL INFERIOR: REGISTRE D'ESDEVENIMENTS ---
fila_inferior = Frame(window, bg=BG_MAIN)
fila_inferior.grid(row=3, column=0, columnspan=4, padx=10, pady=(5, 10), sticky="nsew")

# El control per veu va a la dreta; el diari ocupa la resta
outer_voz, panel_voz = crear_modulo_hud(fila_inferior, "Control per veu", HUD_RED)
outer_voz.pack(side=RIGHT, fill=Y, padx=(10, 0))

outer_eventos, panel_eventos = crear_modulo_hud(fila_inferior, "Diari de la missió")
outer_eventos.pack(side=LEFT, fill=BOTH, expand=True)

frame_top_ev = Frame(panel_eventos, bg=BG_PANEL)
frame_top_ev.pack(fill=X, pady=(0, 6))

Label(frame_top_ev, text="Escriu una nota:", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9, "bold")).pack(side=LEFT)
entry_obs = Entry(
    frame_top_ev, bg=BG_INPUT, fg=FG_PRIMARY, insertbackground=HUD_CYAN,
    relief="flat", highlightthickness=1, highlightbackground=BORDER_DIM, font=(FONT_HUD, 9)
)
entry_obs.pack(side=LEFT, fill=X, expand=True, padx=8, ipady=3)
entry_obs.bind("<Return>", lambda e: guardar_observacion())
crear_boton_hud(frame_top_ev, "Desar", guardar_observacion, font_size=9).pack(side=LEFT, padx=(0, 15), ipady=2)

Label(frame_top_ev, text="Mostra:", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9)).pack(side=LEFT)
filtro_tipo = StringVar(value="Tot")
menu_tipo = OptionMenu(frame_top_ev, filtro_tipo, *TIPOS_EVENTO, command=actualizar_vista_eventos)
menu_tipo.config(
    bg=BG_INPUT, fg=FG_PRIMARY, activebackground=HUD_CYAN_DARK, activeforeground=HUD_CYAN,
    relief="flat", highlightthickness=1, highlightbackground=BORDER_DIM, font=(FONT_HUD, 8)
)
menu_tipo["menu"].config(bg=BG_INPUT, fg=FG_PRIMARY, font=(FONT_HUD, 8))
menu_tipo.pack(side=LEFT, padx=5)

Label(frame_top_ev, text="Data o hora:", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9)).pack(side=LEFT, padx=(10, 4))
filtro_fecha = StringVar()
filtro_fecha.trace_add("write", actualizar_vista_eventos)
Entry(
    frame_top_ev, textvariable=filtro_fecha, bg=BG_INPUT, fg=HUD_CYAN, insertbackground=HUD_CYAN,
    relief="flat", highlightthickness=1, highlightbackground=BORDER_DIM, font=(FONT_HUD, 9), width=18
).pack(side=LEFT, ipady=3)

frame_lista_ev = Frame(panel_eventos, bg=BG_MAIN, highlightbackground=BORDER_DIM, highlightthickness=1)
frame_lista_ev.pack(fill=BOTH, expand=True)

scroll_ev = Scrollbar(frame_lista_ev)
scroll_ev.pack(side=RIGHT, fill=Y)

txt_eventos = Text(
    frame_lista_ev, height=5, bg=BG_MAIN, fg=FG_PRIMARY,
    font=(FONT_HUD, 9), relief="flat", padx=8, pady=6,
    state="disabled", yscrollcommand=scroll_ev.set
)
txt_eventos.pack(side=LEFT, fill=BOTH, expand=True)
scroll_ev.config(command=txt_eventos.yview)
txt_eventos.bind("<Configure>", lambda e: txt_eventos.see(END))    # Si canvia de mida, es continua veient l'última entrada

txt_eventos.config(tabs=(150, 220))     # Columnes: data, tipus i descripció
txt_eventos.tag_config("fecha", foreground=FG_MUTED)
txt_eventos.tag_config("Alarma", foreground=HUD_RED, font=(FONT_HUD, 9, "bold"))
txt_eventos.tag_config("Comando", foreground=HUD_CYAN, font=(FONT_HUD, 9, "bold"))
txt_eventos.tag_config("Observacio", foreground=FG_PRIMARY, font=(FONT_HUD, 9, "bold"))
txt_eventos.tag_config("desc", foreground="#CBD5E1")

actualizar_vista_eventos()


# --- 5. CONTROL PER VEU ---
AYUDA_VOZ = "Prem el micròfon i digues, per exemple:\n«temperatura trenta»\n«òrbita cada quatre segons»\n«pausa»  ·  «continua»  ·  «joystick»"
MICRO_PX = 92              # Mida del botó del micròfon

escucha = Escucha(lambda estado, dato: datos_grafica.put(("voz", estado, dato)))
t_ayuda_voz = 0.0          # Quan s'ha de tornar a ensenyar l'ajuda (0 = ja s'ensenya)

canvas_micro = Canvas(panel_voz, width=MICRO_PX, height=MICRO_PX, bg=BG_PANEL, highlightthickness=0, cursor="hand2")
canvas_micro.pack(side=LEFT, padx=(0, 10))
lbl_voz = Label(panel_voz, text=AYUDA_VOZ, bg=BG_PANEL, fg=FG_PRIMARY, font=(FONT_HUD, 10), justify=LEFT, anchor="w",
                width=35, wraplength=250)
lbl_voz.pack(side=LEFT, fill=BOTH, expand=True)


def AlternarVoz(event=None):
    """Botó del micròfon: comença a escoltar o, si ja escoltava, ho cancel·la.

    Paràmetres: event = clic del ratolí (no es fa servir)
    Retorna: res
    """
    if escucha.activa():
        escucha.cancelar()
    else:
        if winsound is not None:
            winsound.PlaySound(None, winsound.SND_PURGE)       # La sirena no deixaria sentir la veu
        escucha.empezar()


canvas_micro.bind("<Button-1>", AlternarVoz)


def ejecutar_orden_voz(orden, valor):
    """Fa el que s'ha demanat per veu, amb les mateixes funcions que els botons.

    Paràmetres: orden i valor = resultat d'interpretar() (vegeu control_veu.py)
    Retorna: (text amb el resultat, True si s'ha pogut fer)
    """
    campos = {
        "limite": (limiteTemperatura, EnviarLimite, estadoLimite, "Límit de temperatura"),
        "frecuencia": (frecuenciaDatos, EnviarFrecuencia, estadoFrecuencia, "Temperatura i humitat"),
        "frecuencia_orbita": (frecuenciaOrbita, EnviarFrecuenciaOrbita, estadoFreqOrbita, "Posició orbital"),
    }
    if orden in campos:
        variable, enviar, etiqueta, nombre = campos[orden]
        variable.set(f"{valor:g}")
        enviar()
        correcto = variable.get() == ""            # Les funcions d'enviar buiden la capsa si el valor és correcte
        variable.set("")
        return f"{nombre}\n{etiqueta.cget('text')}", correcto

    acciones = {
        "ver_orbita": (abrir_ventana_orbita, "Obrint l'òrbita en 3D"),
        "parar": (Parar, "Satèl·lit en pausa"),
        "continuar": (Reanudar, "El satèl·lit continua enviant dades"),
        "empezar": (Iniciar, "Comencem a rebre dades"),
        "radar_auto": (ActivarRastreo, "Radar automàtic"),
        "radar_joystick": (ActivarJoystick, "Radar amb joystick"),
        "media_tierra": (TerraCalcul, "La mitjana es calcula a Terra"),
        "media_satelite": (SatelitCalcul, "La mitjana es calcula al satèl·lit"),
    }
    accion, mensaje = acciones[orden]
    accion()
    return mensaje, True


def actualizar_voz(estado, dato):
    """Ensenya el que passa amb el control per veu i executa l'ordre quan s'ha entès.

    Paràmetres: estado i dato = avís de la classe Escucha (vegeu control_veu.py)
    Retorna: res
    """
    global t_ayuda_voz
    t_ayuda_voz = time.time() + 7
    if estado == "preparando":
        lbl_voz.config(text="Preparant el micròfon...\n(el primer cop es baixa el model de veu i triga una mica)", fg=FG_MUTED)
    elif estado == "escuchando":
        lbl_voz.config(text=f"T'escolto...\n«{dato}»" if dato else "T'escolto...\nDigues una ordre", fg=HUD_CYAN)
    elif estado == "orden":
        texto, (orden, valor) = dato
        registrar_evento("Comando", f"Ordre per veu: «{texto}»")
        resultado, correcto = ejecutar_orden_voz(orden, valor)
        lbl_voz.config(text=f"«{texto}»\n{resultado}", fg=HUD_CYAN if correcto else HUD_RED)
    elif estado == "nada":
        detalle = f"He sentit: «{dato}»" if dato else "No he sentit cap ordre."
        lbl_voz.config(text=f"No t'he entès.\n{detalle}\nTorna-ho a provar.", fg=HUD_RED)
    elif estado == "error":
        lbl_voz.config(text=dato, fg=HUD_RED)
    else:
        t_ayuda_voz = 1.0          # Cancel·lat: l'ajuda torna de seguida


def animar_micro():
    """Dibuixa el botó del micròfon. Mentre escolta, l'anella creix amb el volum de la veu.

    Paràmetres: cap
    Retorna: res
    """
    global t_ayuda_voz
    if t_ayuda_voz and time.time() > t_ayuda_voz and not escucha.activa():
        t_ayuda_voz = 0.0
        lbl_voz.config(text=AYUDA_VOZ, fg=FG_PRIMARY)

    activo = escucha.activa()
    c, m = canvas_micro, MICRO_PX / 2
    color = HUD_CYAN if activo else FG_PRIMARY
    c.delete("all")
    if activo:
        radio = 35 + 10 * escucha.nivel
        c.create_oval(m - radio, m - radio, m + radio, m + radio, fill=HUD_CYAN_DARK, outline="")
    c.create_oval(m - 34, m - 34, m + 34, m + 34, fill=BG_INPUT, outline=HUD_CYAN if activo else HUD_RED, width=3)
    c.create_line(m, m - 14, m, m - 1, fill=color, width=14, capstyle=ROUND)                      # Càpsula
    c.create_arc(m - 13, m - 14, m + 13, m + 12, start=180, extent=180, style=ARC, outline=color, width=3)
    c.create_line(m, m + 12, m, m + 20, fill=color, width=3)                                       # Peu
    c.create_line(m - 8, m + 20, m + 8, m + 20, fill=color, width=3, capstyle=ROUND)


# --- ESTAT DE L'ENLLAÇ (es calcula amb l'hora de l'últim paquet rebut) ---
def actualizar_estado_enlace():
    """Mostra si l'enllaç amb el satèl·lit és actiu, pausat o perdut, i registra els canvis.

    Paràmetres: cap
    Retorna: res
    """
    global enlace_perdido

    if ser is None:
        lbl_conexion.config(text="● Arduino no connectat", fg=HUD_RED)
        return
    if not telemetria_iniciada:
        lbl_conexion.config(text="● Satèl·lit: en espera", fg=FG_MUTED)
        return

    limite = LIMIT_ENLLAC_PAUSA_S if en_pausa else LIMIT_ENLLAC_ACTIU_S
    ahora = time.time()
    # Comptem des de l'últim paquet, o des que s'ha premut INICIAR o REPRENDRE si és més recent
    edad = ahora - max(ultimo_paquete or 0, t_inicio_enlace)

    if edad > limite:
        lbl_conexion.config(text="● Satèl·lit: sense senyal", fg=HUD_RED)
        if not enlace_perdido:
            enlace_perdido = True
            registrar_evento("Alarma", f"Enllaç perdut: {edad:.0f} s sense rebre res del satèl·lit")
    elif ultimo_paquete is None:
        lbl_conexion.config(text="● Buscant el satèl·lit...", fg=FG_MUTED)
    else:
        if en_pausa:
            lbl_conexion.config(text="● Satèl·lit: en pausa", fg=HUD_RED)
        else:
            lbl_conexion.config(text="● Satèl·lit: connectat", fg=HUD_CYAN)
        if enlace_perdido:
            enlace_perdido = False
            registrar_evento("Alarma", "Enllaç recuperat: torna a arribar informació")


# --- BUCLE D'ACTUALITZACIÓ ---
eje_x = []
temperaturas = []
humedades = []
eje_x_media = []
medias = []
ultimo_refresco_enlace = 0.0


def actualizar_grafica():
    """Bucle de la interfície: cada 50 ms passa les dades rebudes a les gràfiques i als avisos.

    Paràmetres: cap
    Retorna: res
    """
    global errores_descartados, refrescar_eventos, ultimo_refresco_enlace, ultima_orbita, ultima_alarma_temp
    actualizado_dht = False
    actualizado_orbita = False

    while not datos_grafica.empty():
        dato = datos_grafica.get()

        if dato[0] == "datos":
            # L'eix X són els segons de mostreig: cada mostra suma l'interval actual.
            # Si es pausa i es reprèn, la gràfica continua just on s'havia quedat.
            x_nou = eje_x[-1] + freq_actual_s if eje_x else 0.0
            eje_x.append(x_nou)
            temperaturas.append(dato[1])
            humedades.append(dato[2])
            valorTemperatura.config(text=f"{dato[1]:.1f} °C")
            valorHumedad.config(text=f"{dato[2]:.0f} %")
            actualizado_dht = True

        elif dato[0] == "media":
            # La mitjana es dibuixa al mateix instant que l'última mostra
            eje_x_media.append(eje_x[-1] if eje_x else 0.0)
            medias.append(dato[1])
            valorMedia.config(text=f"{dato[1]:.1f} °C")
            if dato[1] <= limit_actual_c:
                ultima_alarma_temp = 0.0       # Ha tornat a baixar del límit: s'acaba l'alarma
            actualizado_dht = True

        elif dato[0] == "radar":
            actualizar_radar(dato[1], dato[2])

        elif dato[0] == "orbita":
            # Si fa estona que no arriba cap posició (pausa o enllaç perdut), el satèl·lit ha seguit
            # orbitant: deixem un forat (NaN) perquè el rastre salti i no travessi la Terra en línia recta
            if orbita_x and time.time() - ultima_orbita > freq_orbita_s + SALT_ORBITA_S:
                for eje in (orbita_x, orbita_y, orbita_z):
                    eje.append(math.nan)
            ultima_orbita = time.time()
            orbita_x.append(dato[1])
            orbita_y.append(dato[2])
            orbita_z.append(dato[3])
            actualizado_orbita = True

        elif dato[0] == "voz":
            actualizar_voz(dato[1], dato[2])

        elif dato[0] == "error":
            errores_descartados += 1
            erroresLabel.config(text=f"Missatges amb errors: {errores_descartados}", fg=HUD_RED)

    if actualizado_dht:
        if eje_x:
            linea_temperatura.set_data(eje_x, temperaturas)
            linea_humedad.set_data(eje_x, humedades)
            eje_unico.set_xlim(0, max(100, eje_x[-1] + 5))

        if eje_x_media:
            linea_media.set_data(eje_x_media, medias)

        canvas.draw_idle()

    if actualizado_orbita:
        refrescar_grafica_orbita()

    if refrescar_eventos:
        refrescar_eventos = False
        actualizar_vista_eventos()

    # Esvaïm i netegem els punts del radar (cada 100 ms)
    if puntos_detectados:
        ahora = time.time()
        puntos_detectados[:] = [p for p in puntos_detectados if ahora - p[2] < VIDA_PUNT_RADAR]
        if ahora - ultimo_redibujo_blips >= 0.1:
            redibujar_blips()

    # Estat de l'enllaç (cada 250 ms)
    if time.time() - ultimo_refresco_enlace >= 0.25:
        ultimo_refresco_enlace = time.time()
        actualizar_estado_enlace()
        actualizar_alarmas()

    pantalla_alarma.animar()
    animar_satelite()
    animar_micro()

    window.after(50, actualizar_grafica)


actualizar_grafica()
window.mainloop()
