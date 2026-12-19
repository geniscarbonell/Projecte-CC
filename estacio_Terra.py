import os
import time
import math
import threading
import queue
from collections import deque
from datetime import datetime
from tkinter import *

import numpy as np
import serial
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg


# --- PALETA HUD TÀCTIC (ESTIL SCI-FI SOBRI: NEGRE + VERMELL + CIAN) ---
BG_MAIN = "#07090E"        # Negre profund
BG_PANEL = "#0D111A"       # Gris carbó molt fosc
BG_HEADER = "#121826"      # Barra superior de cada mòdul
BG_INPUT = "#151C2B"       # Camps d'entrada i consola
BG_RADAR = "#0B101B"       # Fons del semicercle del radar
BORDER_DIM = "#1E293B"     # Vora fina estructural
BORDER_GLOW = "#334155"    # Vora de botons

FG_PRIMARY = "#F1F5F9"     # Blanc tècnic
FG_MUTED = "#64748B"       # Gris acer apagat

HUD_RED = "#FF3B4E"        # Accent tàctic principal
HUD_RED_DARK = "#3B1219"   # Fons tènue vermell
HUD_CYAN = "#38BDF8"       # Accent secundari de telemetria
HUD_CYAN_DARK = "#0C2D42"  # Fons tènue cian

FONT_HUD = "Consolas"      # Tipografia tècnica monoespaiada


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
DURADA_ALARMA_S = 20.0     # Segons que l'alarma de temperatura es queda visible a la capçalera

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

# --- VARIABLES I CONSTANTS DE L'ÒRBITA ---
R_EARTH = 6371000          # Radi de la Terra en metres
G_GRAV = 6.67430e-11       # Constant gravitacional
M_EARTH = 5.97219e24       # Massa de la Terra

orbita_x = deque(maxlen=MAX_PUNTS_ORBITA)
orbita_y = deque(maxlen=MAX_PUNTS_ORBITA)
orbita_z = deque(maxlen=MAX_PUNTS_ORBITA)

ventana_orbita = None
canvas_orbita = None
ax_orbita = None
plot_orbita = None
last_point_plot = None
info_orbita = None
lim_orbita = 7e6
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
    filtro_t = filtro_tipo.get()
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
                    if filtro_t != "Tots" and tipo_norm != filtro_t:
                        continue
                    if filtro_f and filtro_f not in fecha_h.lower():
                        continue

                    txt_eventos.insert(END, f"{fecha_h} │ ", "fecha")
                    tag_tipo = tipo_norm if tipo_norm in ("Alarma", "Comando", "Observacio") else "default"
                    etiqueta_mostrar = "OBSERVACIÓ" if tipo_norm == "Observacio" else ("COMANDA" if tipo_norm == "Comando" else tipo_norm.upper())
                    txt_eventos.insert(END, f"{etiqueta_mostrar:<11} │ ", tag_tipo)
                    txt_eventos.insert(END, f"{desc}\n", "desc")

    txt_eventos.see(END)
    txt_eventos.config(state="disabled")


def actualizar_sensores(nuevo_estado):
    """Registra quins sensors han fallat o s'han recuperat des de l'últim estat rebut.

    Paràmetres: nuevo_estado = enter amb un bit per sensor (SENSOR_DHT, SENSOR_US)
    Retorna: res
    """
    global estado_sensores
    for bit, nombre in ((SENSOR_DHT, "TEMPERATURA/HUMITAT"), (SENSOR_US, "ULTRASONS")):
        if nuevo_estado & bit and not estado_sensores & bit:
            registrar_evento("Alarma", f"SENSOR AVARIAT // {nombre}: no respon, revisa les connexions")
        elif estado_sensores & bit and not nuevo_estado & bit:
            registrar_evento("Alarma", f"SENSOR RECUPERAT // {nombre}")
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
                    registrar_evento("Alarma", f"ERROR CHECKSUM // trama corrupta descartada [{trama}]")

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
                    registrar_evento("Alarma", "CRÍTIC // LÍMIT DE TEMPERATURA SUPERAT")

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
    registrar_evento("Comando", "TX >> ATURAR TELEMETRIA")


def Reanudar():
    """Botó REPRENDRE: demana al satèl·lit que torni a enviar dades.

    Paràmetres: cap
    Retorna: res
    """
    global en_pausa, t_inicio_enlace
    en_pausa = False
    t_inicio_enlace = time.time()   # El silenci de la pausa no compta com a enllaç perdut
    enviar_serie("Reanudar\n")
    registrar_evento("Comando", "TX >> REPRENDRE TELEMETRIA")


def TerraCalcul():
    """Fa que la mitjana de temperatura es calculi a l'estació de Terra.

    Paràmetres: cap
    Retorna: res
    """
    enviar_serie("TerraCalcul\n")
    estadoCalculo.config(text="MITJANA // ES CALCULA A TERRA")
    registrar_evento("Comando", "MODE >> CÀLCUL ESTACIÓ DE TERRA")


def SatelitCalcul():
    """Fa que la mitjana de temperatura es calculi al satèl·lit.

    Paràmetres: cap
    Retorna: res
    """
    enviar_serie("SatelitCalcul\n")
    estadoCalculo.config(text="MITJANA // ES CALCULA AL SATÈL·LIT")
    registrar_evento("Comando", "MODE >> CÀLCUL A BORD (SATÈL·LIT)")


def AlternarError():
    """Activa o desactiva la simulació d'errors de transmissió.

    Paràmetres: cap
    Retorna: res
    """
    global simulando_error
    simulando_error = not simulando_error

    if simulando_error:
        enviar_serie("ErrorOn\n")
        errorButton.config(text="SIMULACIÓ ERRORS: ON", bg=HUD_RED_DARK, fg=HUD_RED, highlightbackground=HUD_RED)
        registrar_evento("Comando", "DEBUG >> SIMULACIÓ D'ERRORS ACTIVADA")
    else:
        enviar_serie("ErrorOff\n")
        errorButton.config(text="SIMULACIÓ ERRORS: OFF", bg=BG_INPUT, fg=FG_MUTED, highlightbackground=BORDER_GLOW)
        registrar_evento("Comando", "DEBUG >> SIMULACIÓ D'ERRORS DESACTIVADA")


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
        etiqueta.config(text="ERR // ENTRADA NO NUMÈRICA", fg=HUD_RED)
    elif segons < minimo:
        etiqueta.config(text=f"ERR // MÍNIM {minimo:.1f} S", fg=HUD_RED)
    elif segons > maximo:
        etiqueta.config(text=f"ERR // MÀXIM {maximo:.0f} S", fg=HUD_RED)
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
        estadoLimite.config(text="ERR // ENTRADA NO NUMÈRICA", fg=HUD_RED)
        return
    if limite < 0 or limite > 100:
        estadoLimite.config(text="ERR // ENTRE 0 I 100 °C", fg=HUD_RED)
        return

    enviar_serie(f"LimiteTemperatura:{limite}\n")
    limit_actual_c = limite
    estadoLimite.config(text=f"ACTUAL // {limite:.1f} °C", fg=HUD_CYAN)
    registrar_evento("Comando", f"SET >> LÍMIT TEMPERATURA: {limite} °C")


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
    estadoFrecuencia.config(text=f"ACTUAL // {segons:.1f} S   MÍNIM // {FREQ_MIN_S:.1f} S", fg=HUD_CYAN)
    registrar_evento("Comando", f"SET >> INTERVAL TEMP/HUMITAT: {segons} s")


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
    estadoFreqOrbita.config(text=f"ACTUAL // {segons:.1f} S   MÍNIM // {FREQ_ORBITA_MIN_S:.1f} S", fg=HUD_CYAN)
    registrar_evento("Comando", f"SET >> INTERVAL POSICIÓ ORBITAL: {segons} s")


def ActivarRastreo():
    """Posa el radar en escombratge automàtic.

    Paràmetres: cap
    Retorna: res
    """
    enviar_serie("ModoRastreo\n")
    estadoRadar.config(text="ESTAT // ESCOMBRATGE CONTINU", fg=HUD_CYAN)
    registrar_evento("Comando", "RADAR >> MODE ESCOMBRATGE CONTINU")


def ActivarJoystick():
    """Posa el radar sota el control del joystick.

    Paràmetres: cap
    Retorna: res
    """
    enviar_serie("ModoJoystick\n")
    estadoRadar.config(text="ESTAT // JOYSTICK (CLIC = 90°)", fg=HUD_RED)
    registrar_evento("Comando", "RADAR >> MODE CONTROL JOYSTICK")


def cerrar_programa():
    """Tanca el port sèrie i la finestra principal.

    Paràmetres: cap
    Retorna: res
    """
    if ser is not None and ser.is_open:
        ser.close()
    window.destroy()


# --- FINESTRA EMERGENT D'ÒRBITA 3D (HUD STYLE) ---
def abrir_ventana_orbita():
    """Obre la finestra 3D de l'òrbita amb la Terra, o la porta al davant si ja és oberta.

    Paràmetres: cap
    Retorna: res
    """
    global ventana_orbita, canvas_orbita, ax_orbita, plot_orbita, last_point_plot, lim_orbita, info_orbita

    # Si ja està oberta, la portem al davant
    if ventana_orbita is not None and ventana_orbita.winfo_exists():
        ventana_orbita.lift()
        return

    ventana_orbita = Toplevel(window)
    ventana_orbita.title("SEGUIMENT ORBITAL // VISTA 3D")
    ventana_orbita.geometry("780x760")
    ventana_orbita.configure(bg=BG_MAIN)

    def cerrar_orbita():
        """Tanca la finestra de l'òrbita.

        Paràmetres: cap
        Retorna: res
        """
        global ventana_orbita
        ventana_orbita.destroy()
        ventana_orbita = None

    ventana_orbita.protocol("WM_DELETE_WINDOW", cerrar_orbita)

    Frame(ventana_orbita, bg=HUD_RED, height=2).pack(fill=X)

    info_orbita = Label(
        ventana_orbita, text="ALT: -- km    LAT: --°    VEL: -- km/s",
        bg=BG_PANEL, fg=HUD_CYAN, font=(FONT_HUD, 11, "bold"), pady=6
    )
    info_orbita.pack(side=BOTTOM, fill=X)

    fig_orb = Figure(figsize=(6.8, 6.4), dpi=100, facecolor=BG_PANEL)
    ax_orbita = fig_orb.add_subplot(111, projection='3d')
    ax_orbita.set_facecolor(BG_MAIN)

    # Estil HUD per als panells i eixos 3D
    for eje in (ax_orbita.xaxis, ax_orbita.yaxis, ax_orbita.zaxis):
        eje.set_pane_color((0.027, 0.035, 0.055, 1.0))  # Color BG_MAIN en RGBA
        eje.pane.set_edgecolor(BORDER_DIM)
        eje.line.set_color(FG_MUTED)
        eje.label.set_color(FG_MUTED)
    ax_orbita.tick_params(colors=FG_MUTED, labelsize=8)

    # Esfera de la Terra: superfície tènue + malla (wireframe)
    u = np.linspace(0, 2 * np.pi, 36)
    v = np.linspace(0, np.pi, 18)
    xe = R_EARTH * np.outer(np.cos(u), np.sin(v))
    ye = R_EARTH * np.outer(np.sin(u), np.sin(v))
    ze = R_EARTH * np.outer(np.ones_like(u), np.cos(v))
    ax_orbita.plot_surface(xe, ye, ze, color=HUD_CYAN, alpha=0.07, linewidth=0, antialiased=False)
    ax_orbita.plot_wireframe(xe, ye, ze, color=HUD_CYAN, alpha=0.22, linewidth=0.5)

    # Equador ressaltat
    theta = np.linspace(0, 2 * np.pi, 200)
    ax_orbita.plot(
        R_EARTH * np.cos(theta), R_EARTH * np.sin(theta), np.zeros_like(theta),
        color=HUD_RED, linewidth=1.2, alpha=0.8, label='EQUADOR'
    )

    # Línies de trajectòria i posició actual
    plot_orbita, = ax_orbita.plot(
        [], [], [], '-', color=HUD_CYAN, linewidth=1.4,
        marker='o', markersize=2.5, label='TRAJECTÒRIA'
    )
    last_point_plot, = ax_orbita.plot(
        [], [], [], 'o', color=HUD_RED, markersize=8, label='POSICIÓ ACTUAL'
    )

    lim_orbita = 7e6
    ax_orbita.set_xlim(-lim_orbita, lim_orbita)
    ax_orbita.set_ylim(-lim_orbita, lim_orbita)
    ax_orbita.set_zlim(-lim_orbita, lim_orbita)
    ax_orbita.set_box_aspect((1, 1, 1))
    ax_orbita.view_init(elev=22, azim=-60)

    ax_orbita.set_xlabel('EIX X [m]', fontsize=8, fontfamily=FONT_HUD)
    ax_orbita.set_ylabel('EIX Y [m]', fontsize=8, fontfamily=FONT_HUD)
    ax_orbita.set_zlabel('EIX Z [m]', fontsize=8, fontfamily=FONT_HUD)
    ax_orbita.set_title(
        'TELEMETRIA ORBITAL // PROJECCIÓ 3D',
        color=FG_PRIMARY, fontsize=11, fontweight='bold', fontfamily=FONT_HUD, pad=12
    )
    ax_orbita.legend(
        loc='upper right', facecolor=BG_PANEL, edgecolor=BORDER_DIM,
        labelcolor=FG_PRIMARY, fontsize=8
    )

    canvas_orbita = FigureCanvasTkAgg(fig_orb, master=ventana_orbita)
    canvas_orbita.draw()
    canvas_orbita.get_tk_widget().pack(fill=BOTH, expand=True, padx=10, pady=(10, 4))

    # Activa la rotació interactiva amb el ratolí dins de Tkinter
    # (cal tornar-la a connectar perquè el canvas de Tk s'ha creat DESPRÉS dels eixos)
    ax_orbita.mouse_init()

    # Dibuixem les dades acumulades fins ara
    refrescar_grafica_orbita()


def refrescar_grafica_orbita():
    """Torna a dibuixar el rastre, la posició actual i les dades de vol.

    Paràmetres: cap
    Retorna: res
    """
    global lim_orbita
    if ventana_orbita is None or not ventana_orbita.winfo_exists():
        return

    if orbita_x:
        xs, ys, zs = list(orbita_x), list(orbita_y), list(orbita_z)
        plot_orbita.set_data_3d(np.array(xs), np.array(ys), np.array(zs))   # Arrays: amb llistes, els forats (NaN) donen error
        last_point_plot.set_data_3d(np.array([xs[-1]]), np.array([ys[-1]]), np.array([zs[-1]]))

        # Ajustem els límits si el satèl·lit surt de rang
        max_abs = max(abs(xs[-1]), abs(ys[-1]), abs(zs[-1]))
        if max_abs > lim_orbita:
            lim_orbita = max_abs * 1.1
            ax_orbita.set_xlim(-lim_orbita, lim_orbita)
            ax_orbita.set_ylim(-lim_orbita, lim_orbita)
            ax_orbita.set_zlim(-lim_orbita, lim_orbita)

        # Dades de vol calculades a partir de la posició (x, y, z)
        dist = math.sqrt(xs[-1] ** 2 + ys[-1] ** 2 + zs[-1] ** 2)
        if dist > 0:
            altitud_km = (dist - R_EARTH) / 1000.0
            latitud = math.degrees(math.asin(max(-1.0, min(1.0, zs[-1] / dist))))
            velocitat_kms = math.sqrt(G_GRAV * M_EARTH / dist) / 1000.0
            info_orbita.config(text=f"ALT: {altitud_km:7.1f} km    LAT: {latitud:+6.1f}°    VEL: {velocitat_kms:5.2f} km/s")

    canvas_orbita.draw_idle()


# --- COMPONENTS HUD REUTILITZABLES ---
def crear_boton_hud(parent, text, command, accent="cyan", font_size=10):
    """Crea un botó amb l'estil de la interfície, que canvia de color en passar-hi el ratolí.

    Paràmetres: parent = marc on va, text = text, command = funció, accent = "cyan" o "red",
                font_size = mida de la lletra
    Retorna: el botó (Button)
    """
    if accent == "red":
        hover_bg = HUD_RED_DARK
        hover_fg = HUD_RED
        base_fg = HUD_RED
    else:
        hover_bg = HUD_CYAN_DARK
        hover_fg = HUD_CYAN
        base_fg = FG_PRIMARY

    btn = Button(
        parent,
        text=text,
        bg=BG_INPUT,
        fg=base_fg,
        activebackground=hover_bg,
        activeforeground=hover_fg,
        font=(FONT_HUD, font_size, "bold"),
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=BORDER_GLOW,
        cursor="hand2",
        command=command
    )
    # Al passar el ratolí per sobre el botó canvia de color
    btn.bind("<Enter>", lambda e: btn.config(bg=hover_bg, fg=hover_fg, highlightbackground=hover_fg))
    btn.bind("<Leave>", lambda e: btn.config(bg=BG_INPUT, fg=base_fg, highlightbackground=BORDER_GLOW))
    return btn


def crear_modulo_hud(parent, codigo, titulo, linea_roja=False):
    """Crea un panell amb barra de color i títol.

    Paràmetres: parent = finestra on va, codigo = p. ex. "MOD-01", titulo = text, linea_roja = color de la barra
    Retorna: (marc exterior, marc interior on es posen els elements)
    """
    outer = Frame(parent, bg=BG_PANEL, highlightbackground=BORDER_DIM, highlightthickness=1)

    accent_bar = Frame(outer, bg=HUD_RED if linea_roja else HUD_CYAN, height=2)
    accent_bar.pack(fill=X)

    header = Frame(outer, bg=BG_HEADER)
    header.pack(fill=X)

    Label(
        header,
        text=f" {codigo} // {titulo}",
        bg=BG_HEADER,
        fg=FG_PRIMARY,
        font=(FONT_HUD, 9, "bold"),
        anchor="w",
        pady=5
    ).pack(side=LEFT, padx=4)

    Label(
        header,
        text="■ ",
        bg=BG_HEADER,
        fg=HUD_RED if linea_roja else HUD_CYAN,
        font=(FONT_HUD, 8)
    ).pack(side=RIGHT, padx=4)

    body = Frame(outer, bg=BG_PANEL)
    body.pack(fill=BOTH, expand=True, padx=10, pady=8)
    return outer, body


def crear_campo_envio(parent, titulo, valor, comando, estado):
    """Crea un camp de text amb el seu títol, un botó ENVIAR i una línia d'estat a sota.

    Paràmetres: parent = marc on va, titulo = text de dalt, valor = valor inicial,
                comando = funció del botó, estado = text inicial de la línia d'estat
    Retorna: (StringVar del camp, Label d'estat)
    """
    Label(parent, text=titulo, bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 8, "bold")).pack(anchor="w", pady=(2, 1))
    fila = Frame(parent, bg=BG_PANEL)
    fila.pack(fill=X, pady=1)
    variable = StringVar(value=str(valor))
    entrada = Entry(
        fila, textvariable=variable, bg=BG_INPUT, fg=HUD_CYAN,
        insertbackground=HUD_CYAN, relief="flat", highlightthickness=1, highlightbackground=BORDER_DIM,
        font=(FONT_HUD, 10, "bold"), justify=CENTER, width=9
    )
    entrada.pack(side=LEFT, fill=Y, padx=(0, 5), ipady=2)
    entrada.bind("<Return>", lambda e: comando())
    crear_boton_hud(fila, "ENVIAR", comando, accent="cyan", font_size=9).pack(side=LEFT, fill=X, expand=True, ipady=1)
    etiqueta = Label(parent, text=estado, bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 8))
    etiqueta.pack(anchor="w", pady=(0, 2))
    return variable, etiqueta


# --- CONFIGURACIÓ FINESTRA PRINCIPAL ---
window = Tk()
window.title("ESTACIÓ DE TERRA // TELEMETRIA HUD")
window.configure(bg=BG_MAIN)
window.update_idletasks()
window.attributes("-fullscreen", True)
window.bind("<Escape>", lambda e: window.attributes("-fullscreen", False))
window.bind("<F11>", lambda e: window.attributes("-fullscreen", not window.attributes("-fullscreen")))
window.protocol("WM_DELETE_WINDOW", cerrar_programa)

window.rowconfigure(0, weight=0)
window.rowconfigure(1, weight=0)
window.rowconfigure(2, weight=5)
window.rowconfigure(3, weight=2)

window.columnconfigure(0, weight=1, uniform="col")
window.columnconfigure(1, weight=1, uniform="col")
window.columnconfigure(2, weight=1, uniform="col")
window.columnconfigure(3, weight=2, uniform="col")


# --- CAPÇALERA SUPERIOR ---
header_frame = Frame(window, bg=BG_PANEL, highlightbackground=BORDER_DIM, highlightthickness=1)
header_frame.grid(row=0, column=0, columnspan=4, padx=10, pady=(10, 6), sticky="ew")

Frame(header_frame, bg=HUD_RED, height=2).pack(fill=X)

top_bar_inner = Frame(header_frame, bg=BG_PANEL)
top_bar_inner.pack(fill=X, padx=12, pady=8)

Label(
    top_bar_inner,
    text="◈  ESTACIÓ DE CONTROL DE TERRA  //  TELEMETRIA I RADAR HUD",
    bg=BG_PANEL,
    fg=FG_PRIMARY,
    font=(FONT_HUD, 15, "bold")
).pack(side=LEFT)

lbl_conexion = Label(
    top_bar_inner,
    text="[ ENLLAÇ: EN ESPERA ]",
    bg=BG_PANEL,
    fg=FG_MUTED,
    font=(FONT_HUD, 11, "bold")
)
lbl_conexion.pack(side=RIGHT, padx=(15, 0))

lbl_alarmas = Label(
    top_bar_inner,
    text="[ SENSORS: EN ESPERA ]",
    bg=BG_PANEL,
    fg=FG_MUTED,
    font=(FONT_HUD, 11, "bold")
)
lbl_alarmas.pack(side=RIGHT, padx=(15, 0))

Label(
    top_bar_inner,
    text="SYS.VER 4.0  |  [ESC] FINESTRA",
    bg=BG_PANEL,
    fg=FG_MUTED,
    font=(FONT_HUD, 9)
).pack(side=RIGHT)


# --- BARRA DE COMANDES PRINCIPALS ---
iniciarButton = crear_boton_hud(window, "▶  INICIAR TELEMETRIA", Iniciar, accent="cyan", font_size=11)
iniciarButton.grid(row=1, column=0, padx=(10, 5), pady=4, sticky="nsew", ipady=8)

pararButton = crear_boton_hud(window, "■  ATURAR / PAUSA", Parar, accent="red", font_size=11)
pararButton.grid(row=1, column=1, padx=5, pady=4, sticky="nsew", ipady=8)

reanudarButton = crear_boton_hud(window, "▸▸ REPRENDRE FLUX", Reanudar, accent="cyan", font_size=11)
reanudarButton.grid(row=1, column=2, padx=5, pady=4, sticky="nsew", ipady=8)

panel_test = Frame(window, bg=BG_PANEL, highlightbackground=BORDER_DIM, highlightthickness=1)
panel_test.grid(row=1, column=3, padx=(5, 10), pady=4, sticky="nsew")

errorButton = Button(
    panel_test,
    text="SIMULACIÓ ERRORS: OFF",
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
    text="PAQUETS DESCARTATS: 000",
    bg=BG_PANEL,
    fg=FG_MUTED,
    font=(FONT_HUD, 9)
)
erroresLabel.pack(fill=X, pady=(0, 4))


# --- 1. PANELL ESQUERRE: GRÀFICA TEMP/HUMITAT ---
outer_grafica, panel_grafica = crear_modulo_hud(window, "MOD-01", "TELEMETRIA AMBIENTAL (TEMP / HUMITAT)", linea_roja=False)
outer_grafica.grid(row=2, column=0, columnspan=2, padx=(10, 5), pady=5, sticky="nsew")

figura = Figure(figsize=(5.5, 4), dpi=100, facecolor=BG_PANEL)
eje_unico = figura.add_subplot(111)
eje_unico.set_facecolor(BG_MAIN)

eje_unico.set_xlabel("TEMPS DE MOSTREIG [s]", color=FG_MUTED, fontsize=8, fontfamily=FONT_HUD)
eje_unico.set_ylabel("MAGNITUD [°C / %]", color=FG_MUTED, fontsize=8, fontfamily=FONT_HUD)
eje_unico.set_xlim(0, 100)
eje_unico.set_ylim(0, 100)
eje_unico.tick_params(colors=FG_MUTED, labelsize=8)

for spine in eje_unico.spines.values():
    spine.set_color(BORDER_DIM)

eje_unico.grid(True, color=BORDER_DIM, linestyle=':', alpha=0.8)

linea_temperatura, = eje_unico.plot([], [], color=HUD_RED, linewidth=1.8, label='TEMP [°C]')
linea_humedad, = eje_unico.plot([], [], color=HUD_CYAN, linewidth=1.8, label='HUMITAT [%]')
linea_media, = eje_unico.plot([], [], color=FG_PRIMARY, linewidth=1.2, linestyle='--', alpha=0.75, label='MITJANA [°C]')
eje_unico.legend(facecolor=BG_PANEL, edgecolor=BORDER_DIM, labelcolor=FG_PRIMARY, fontsize=8, loc='upper right')
figura.tight_layout(pad=1.5)

canvas = FigureCanvasTkAgg(figura, master=panel_grafica)
canvas.draw()
canvas.get_tk_widget().pack(fill=BOTH, expand=True)


# --- 2. PANELL CENTRAL: CONTROLS ---
outer_controles, panel_controles = crear_modulo_hud(window, "MOD-02", "CONTROL I PARÀMETRES", linea_roja=True)
outer_controles.grid(row=2, column=2, padx=5, pady=5, sticky="nsew")

crear_boton_hud(panel_controles, "CÀLCUL: ESTACIÓ TERRA", TerraCalcul, accent="cyan", font_size=9).pack(fill=X, pady=(0, 5), ipady=4)
crear_boton_hud(panel_controles, "CÀLCUL: A BORD SATÈL·LIT", SatelitCalcul, accent="cyan", font_size=9).pack(fill=X, pady=(0, 3), ipady=4)
estadoCalculo = Label(panel_controles, text="MITJANA // ES CALCULA A TERRA", bg=BG_PANEL, fg=HUD_CYAN, font=(FONT_HUD, 8))
estadoCalculo.pack(anchor="w")

Frame(panel_controles, bg=BORDER_DIM, height=1).pack(fill=X, pady=4)

limiteTemperatura, estadoLimite = crear_campo_envio(
    panel_controles, "LÍMIT DE TEMPERATURA [°C]:", LIMIT_DEFECTE_C, EnviarLimite,
    f"ACTUAL // {LIMIT_DEFECTE_C:.1f} °C"
)
frecuenciaDatos, estadoFrecuencia = crear_campo_envio(
    panel_controles, "ENVIAR TEMP/HUMITAT CADA [S]:", FREQ_DEFECTE_S, EnviarFrecuencia,
    f"ACTUAL // {FREQ_DEFECTE_S:.1f} S   MÍNIM // {FREQ_MIN_S:.1f} S"
)
frecuenciaOrbita, estadoFreqOrbita = crear_campo_envio(
    panel_controles, "ENVIAR POSICIÓ ORBITAL CADA [S]:", FREQ_ORBITA_DEFECTE_S, EnviarFrecuenciaOrbita,
    f"ACTUAL // {FREQ_ORBITA_DEFECTE_S:.1f} S   MÍNIM // {FREQ_ORBITA_MIN_S:.1f} S"
)

Frame(panel_controles, bg=BORDER_DIM, height=1).pack(fill=X, pady=5)

crear_boton_hud(panel_controles, "RADAR: ESCOMBRATGE AUTO", ActivarRastreo, accent="cyan", font_size=9).pack(fill=X, pady=(2, 5), ipady=4)
crear_boton_hud(panel_controles, "RADAR: CONTROL JOYSTICK", ActivarJoystick, accent="red", font_size=9).pack(fill=X, pady=(0, 4), ipady=4)

estadoRadar = Label(panel_controles, text="ESTAT // ESCOMBRATGE CONTINU", bg=BG_PANEL, fg=HUD_CYAN, font=(FONT_HUD, 8))
estadoRadar.pack(anchor="w", pady=(3, 6))


orbitaButton = crear_boton_hud(panel_controles, "◈  VEURE ÒRBITA SATÈL·LIT", abrir_ventana_orbita, accent="red", font_size=9)
orbitaButton.pack(fill=X, side=BOTTOM, pady=(6, 0), ipady=6)


# --- 3. PANELL DRET: ESCÀNER D'ULTRASONS (AUTOAJUSTABLE SENSE TALLS) ---
outer_radar, panel_radar = crear_modulo_hud(window, "MOD-03", "RADAR ULTRASONS // ABÀST 50 CM", linea_roja=True)
outer_radar.grid(row=2, column=3, padx=(5, 10), pady=5, sticky="nsew")

# Lectura en directe de l'última trama de radar: serveix per saber si arriben dades
radarInfo = Label(
    panel_radar, text="ANGLE: ---°    DIST: -- cm    (SENSE DADES)",
    bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9, "bold")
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
    # Barregem el vermell HUD amb el fons del radar: com més vell és el punt, més s'esvaeix
    f = max(0.0, 1.0 - edad / VIDA_PUNT_RADAR)    # 1 = punt nou, 0 = a punt de desaparèixer
    r = int(11 + (255 - 11) * f)
    g = int(16 + (59 - 16) * f)
    b = int(27 + (78 - 27) * f)
    return f"#{r:02x}{g:02x}{b:02x}", f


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
        radi = 4 + 3 * f     # Els punts nous són més grans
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
        color_arco = "#4C1D24" if distancia == 50 else "#1E293B"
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

    # Marques de mira HUD a la cantonada superior esquerra
    canvas_radar.create_line(12, 12, 30, 12, fill=HUD_RED, width=2)
    canvas_radar.create_line(12, 12, 12, 30, fill=HUD_RED, width=2)
    canvas_radar.create_text(38, 19, text="ESCÀNER ACTIU [CM]", anchor="w", font=(FONT_HUD, 8), fill=FG_MUTED)

    # Línia del servo en l'últim angle conegut
    rad_s = math.radians(ultimo_angulo_radar)
    x_servo = cx + radio_max * math.cos(rad_s)
    y_servo = cy - radio_max * math.sin(rad_s)
    linea_servo = canvas_radar.create_line(cx, cy, x_servo, y_servo, fill=HUD_CYAN, width=2.5)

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
        radarInfo.config(text=f"ANGLE: {angulo:03.0f}°    SENSOR D'ULTRASONS AVARIAT", fg=HUD_RED)
    elif distancia <= 0:
        radarInfo.config(text=f"ANGLE: {angulo:03.0f}°    DIST: -- cm    (SENSE ECO)", fg=FG_MUTED)
    elif distancia > distancia_max:
        radarInfo.config(text=f"ANGLE: {angulo:03.0f}°    DIST: {distancia:4.1f} cm    (FORA D'ABAST)", fg=FG_MUTED)
    else:
        radarInfo.config(text=f"ANGLE: {angulo:03.0f}°    DIST: {distancia:4.1f} cm    (OBJECTE)", fg=HUD_RED)

    # Només es dibuixa un punt si l'objecte és dins l'abast (entre 0 i 50 cm)
    if 0 < distancia <= distancia_max:
        puntos_detectados.append((angulo, distancia, time.time()))
        if len(puntos_detectados) > MAX_PUNTS_RADAR:
            puntos_detectados.pop(0)

    redibujar_blips()


# --- 4. PANELL INFERIOR: REGISTRE D'ESDEVENIMENTS ---
outer_eventos, panel_eventos = crear_modulo_hud(window, "MOD-04", "REGISTRE D'ESDEVENIMENTS I BITÀCOLA DE MISSIÓ", linea_roja=False)
outer_eventos.grid(row=3, column=0, columnspan=4, padx=10, pady=(5, 10), sticky="nsew")

frame_top_ev = Frame(panel_eventos, bg=BG_PANEL)
frame_top_ev.pack(fill=X, pady=(0, 6))

Label(frame_top_ev, text="OBSERVACIÓ:", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9, "bold")).pack(side=LEFT)
entry_obs = Entry(
    frame_top_ev, bg=BG_INPUT, fg=FG_PRIMARY, insertbackground=HUD_CYAN,
    relief="flat", highlightthickness=1, highlightbackground=BORDER_DIM, font=(FONT_HUD, 9)
)
entry_obs.pack(side=LEFT, fill=X, expand=True, padx=8, ipady=3)
entry_obs.bind("<Return>", lambda e: guardar_observacion())
crear_boton_hud(frame_top_ev, "+ DESAR", guardar_observacion, accent="cyan", font_size=8).pack(side=LEFT, padx=(0, 15), ipady=2)

Label(frame_top_ev, text="FILTRE:", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9)).pack(side=LEFT)
filtro_tipo = StringVar(value="Tots")
menu_tipo = OptionMenu(frame_top_ev, filtro_tipo, "Tots", "Comando", "Alarma", "Observacio", command=actualizar_vista_eventos)
menu_tipo.config(
    bg=BG_INPUT, fg=FG_PRIMARY, activebackground=HUD_CYAN_DARK, activeforeground=HUD_CYAN,
    relief="flat", highlightthickness=1, highlightbackground=BORDER_DIM, font=(FONT_HUD, 8)
)
menu_tipo["menu"].config(bg=BG_INPUT, fg=FG_PRIMARY, font=(FONT_HUD, 8))
menu_tipo.pack(side=LEFT, padx=5)

Label(frame_top_ev, text="DATA / HORA:", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 9)).pack(side=LEFT, padx=(10, 4))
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

txt_eventos.tag_config("fecha", foreground=FG_MUTED)
txt_eventos.tag_config("Alarma", foreground=HUD_RED, font=(FONT_HUD, 9, "bold"))
txt_eventos.tag_config("Comando", foreground=HUD_CYAN, font=(FONT_HUD, 9, "bold"))
txt_eventos.tag_config("Observacio", foreground=FG_PRIMARY, font=(FONT_HUD, 9, "bold"))
txt_eventos.tag_config("desc", foreground="#CBD5E1")

actualizar_vista_eventos()


# --- ESTAT DE L'ENLLAÇ (es calcula amb l'hora de l'últim paquet rebut) ---
def actualizar_estado_enlace():
    """Mostra si l'enllaç amb el satèl·lit és actiu, pausat o perdut, i registra els canvis.

    Paràmetres: cap
    Retorna: res
    """
    global enlace_perdido

    if ser is None:
        lbl_conexion.config(text="[ ENLLAÇ: SENSE PORT SÈRIE ]", fg=HUD_RED)
        return
    if not telemetria_iniciada:
        lbl_conexion.config(text="[ ENLLAÇ: EN ESPERA ]", fg=FG_MUTED)
        return

    limite = LIMIT_ENLLAC_PAUSA_S if en_pausa else LIMIT_ENLLAC_ACTIU_S
    ahora = time.time()
    # Comptem des de l'últim paquet, o des que s'ha premut INICIAR o REPRENDRE si és més recent
    edad = ahora - max(ultimo_paquete or 0, t_inicio_enlace)

    if edad > limite:
        lbl_conexion.config(text="[ ENLLAÇ: PERDUT ]", fg=HUD_RED)
        if not enlace_perdido:
            enlace_perdido = True
            registrar_evento("Alarma", f"ENLLAÇ PERDUT // {edad:.0f} s sense rebre res del satèl·lit")
    elif ultimo_paquete is None:
        lbl_conexion.config(text="[ ENLLAÇ: CERCANT SENYAL... ]", fg=FG_MUTED)
    else:
        estat = "PAUSAT" if en_pausa else "ACTIU"
        lbl_conexion.config(text=f"[ ENLLAÇ: {estat} · fa {edad:.1f} s ]", fg=HUD_RED if en_pausa else HUD_CYAN)
        if enlace_perdido:
            enlace_perdido = False
            registrar_evento("Alarma", "ENLLAÇ RECUPERAT // torna a arribar informació")


def actualizar_alarmas():
    """Mostra a la capçalera el més important: alarma de temperatura, sensors avariats o tot bé.

    Paràmetres: cap (fa servir ultima_alarma_temp i estado_sensores)
    Retorna: res
    """
    if time.time() - ultima_alarma_temp < DURADA_ALARMA_S:
        lbl_alarmas.config(text="[ ALARMA: TEMPERATURA MASSA ALTA ]", fg=BG_MAIN, bg=HUD_RED)
        return
    averiados = []
    if estado_sensores & SENSOR_DHT:
        averiados.append("TEMP/HUMITAT")
    if estado_sensores & SENSOR_US:
        averiados.append("ULTRASONS")
    if averiados:
        lbl_alarmas.config(text=f"[ SENSOR AVARIAT: {' + '.join(averiados)} ]", fg=HUD_RED, bg=BG_PANEL)
    elif ultimo_paquete is None:
        lbl_alarmas.config(text="[ SENSORS: EN ESPERA ]", fg=FG_MUTED, bg=BG_PANEL)
    else:
        lbl_alarmas.config(text="[ SENSORS: OK ]", fg=HUD_CYAN, bg=BG_PANEL)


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
    global errores_descartados, refrescar_eventos, ultimo_refresco_enlace, ultima_orbita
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
            actualizado_dht = True

        elif dato[0] == "media":
            # La mitjana es dibuixa al mateix instant que l'última mostra
            eje_x_media.append(eje_x[-1] if eje_x else 0.0)
            medias.append(dato[1])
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

        elif dato[0] == "error":
            errores_descartados += 1
            erroresLabel.config(text=f"PAQUETS DESCARTATS: {errores_descartados:03d}", fg=HUD_RED)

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

    window.after(50, actualizar_grafica)


actualizar_grafica()
window.mainloop()
