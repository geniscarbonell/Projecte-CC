import os
import re
from datetime import datetime
import threading
import time
import math
from tkinter import *
import queue

import serial
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.patches import Circle


# --- PALETA HUD TÀCTIC (ESTIL SCI-FI SOBRI: NEGRE + VERMELL + CIAN) ---
BG_MAIN = "#07090E"        # Negre profund
BG_PANEL = "#0D111A"       # Gris carbó molt fosc
BG_HEADER = "#121826"      # Barra superior de cada mòdul
BG_INPUT = "#151C2B"       # Camps d'entrada i consola
BORDER_DIM = "#1E293B"     # Vora fina estructural
BORDER_GLOW = "#334155"    # Vora de botons

FG_PRIMARY = "#F1F5F9"     # Blanc tècnic
FG_MUTED = "#64748B"       # Gris acer apagat

HUD_RED = "#FF3B4E"        # Accent tàctic principal
HUD_RED_DARK = "#3B1219"   # Fons tènue vermell
HUD_CYAN = "#38BDF8"       # Accent secundari de telemetria
HUD_CYAN_DARK = "#0C2D42"  # Fons tènue cian

FONT_HUD = "Consolas"      # Tipografia tècnica monoespaiada


# --- CONNEXIÓ SÈRIE ---
device = 'COM4'
try:
    ser = serial.Serial(device, baudrate=9600)
except Exception as e:
    print(f"[SYS] Port {device} no disponible ({e}). Mode interfície actiu.")
    ser = None

datos_grafica = queue.Queue()

simulando_error = False
errores_descartados = 0
LOG_FILE = "registro_eventos.txt"

# --- VARIABLES I CONSTANTS DE L'ÒRBITA ---
R_EARTH = 6371000
regex_orbita = re.compile(r"Position: \(X: ([\d\.-]+) m, Y: ([\d\.-]+) m, Z: ([\d\.-]+) m\)")

orbita_x = []
orbita_y = []
orbita_z = 0.0

ventana_orbita = None
canvas_orbita = None
ax_orbita = None
plot_orbita = None
scatter_ultimo = None
corte_tierra = None


def enviar_serie(comando):
    if ser is not None and ser.is_open:
        ser.write(comando.encode('utf-8'))
    else:
        print(f"[TX] {comando.strip()}")


def registrar_evento(tipo, descripcion):
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    linea = f"{fecha_hora} | {tipo} | {descripcion}\n"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(linea)
    except Exception as e:
        print("Error desant esdeveniment:", e)
    try:
        window.after(0, actualizar_vista_eventos)
    except Exception:
        pass


def guardar_observacion():
    texto = entry_obs.get().strip()
    if texto:
        registrar_evento("Observacio", texto)
        entry_obs.delete(0, END)


def actualizar_vista_eventos(*args):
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
                    # Compatibilitat amb logs antics en castellà i nous en català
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


def recepcion():
    if ser is None:
        return
    i = 0
    try:
        while True:
            if ser.in_waiting > 0:
                line = ser.readline().decode('utf-8', errors='ignore').rstrip()
                if not line:
                    continue

                match_orb = regex_orbita.search(line)
                if match_orb:
                    try:
                        x = float(match_orb.group(1))
                        y = float(match_orb.group(2))
                        z = float(match_orb.group(3))
                        datos_grafica.put(("orbita", x, y, z))
                    except ValueError:
                        pass
                    continue

                trozos = line.split(':')

                if trozos[0] == "1" and len(trozos) >= 5:
                    try:
                        temperatura = float(trozos[2])
                        humedad = float(trozos[4])
                        datos_grafica.put(("datos", i, temperatura, humedad))
                        i += 1
                    except ValueError:
                        pass

                elif trozos[0] == "2" and len(trozos) >= 3:
                    try:
                        angulo = float(trozos[1])
                        distancia = float(trozos[2])
                        datos_grafica.put(("radar", angulo, distancia))
                    except ValueError:
                        pass

                elif trozos[0] == "4" and len(trozos) >= 3:
                    try:
                        media = float(trozos[2])
                        datos_grafica.put(("media", max(0, i - 1), media))
                    except ValueError:
                        pass

                elif trozos[0] == "5":
                    datos_grafica.put(("error",))
                    registrar_evento("Alarma", f"ERROR CHECKSUM // {line}")

                elif trozos[0] == "6" and len(trozos) >= 4:
                    try:
                        x = float(trozos[1])
                        y = float(trozos[2])
                        z = float(trozos[3])
                        datos_grafica.put(("orbita", x, y, z))
                    except ValueError:
                        pass

                elif line in ("Límite temperatura", "Limit temperatura"):
                    registrar_evento("Alarma", "CRÍTIC // LÍMIT DE TEMPERATURA SUPERAT")

    except KeyboardInterrupt:
        print("Sortint...")
    finally:
        if ser and ser.is_open:
            ser.close()


def Iniciar():
    lbl_conexion.config(text="[ ENLLAÇ: ACTIU ]", fg=HUD_CYAN)
    threadRecepcion = threading.Thread(target=recepcion, daemon=True)
    threadRecepcion.start()


def Parar():
    enviar_serie("Parar\n")
    lbl_conexion.config(text="[ ENLLAÇ: PAUSAT ]", fg=HUD_RED)
    registrar_evento("Comando", "TX >> ATURAR TELEMETRIA")


def Reanudar():
    enviar_serie("Reanudar\n")
    lbl_conexion.config(text="[ ENLLAÇ: ACTIU ]", fg=HUD_CYAN)
    registrar_evento("Comando", "TX >> REPRENDRE TELEMETRIA")


def TerraCalcul():
    enviar_serie("TerraCalcul\n")
    registrar_evento("Comando", "MODE >> CÀLCUL ESTACIÓ DE TERRA")


def SatelitCalcul():
    enviar_serie("SatelitCalcul\n")
    registrar_evento("Comando", "MODE >> CÀLCUL A BORD (SATÈL·LIT)")


def AlternarError():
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


def EnviarLimite():
    try:
        limite = float(limiteTemperatura.get())
        if not math.isfinite(limite):
            estadoLimite.config(text="ERR // VALOR NO VÀLID", fg=HUD_RED)
            return

        enviar_serie(f"LimiteTemperatura:{limite}\n")
        estadoLimite.config(text=f"OK // LLINDAR: {limite} °C", fg=HUD_CYAN)
        registrar_evento("Comando", f"SET >> LÍMIT TEMPERATURA: {limite} °C")
    except ValueError:
        estadoLimite.config(text="ERR // ENTRADA NO NUMÈRICA", fg=HUD_RED)


def EnviarFrecuencia():
    try:
        segons = float(frecuenciaDatos.get())
        if not math.isfinite(segons) or segons < 1:
            estadoFrecuencia.config(text="ERR // MÍNIM 1.0 S", fg=HUD_RED)
            return

        milisegons = int(segons * 1000)
        enviar_serie(f"Frecuencia:{milisegons}\n")
        estadoFrecuencia.config(text=f"OK // INTERVAL: {segons} S", fg=HUD_CYAN)
        registrar_evento("Comando", f"SET >> FREQÜÈNCIA MOSTRATGE: {segons} s")
    except ValueError:
        estadoFrecuencia.config(text="ERR // ENTRADA NO NUMÈRICA", fg=HUD_RED)


def ActivarRastreo():
    enviar_serie("ModoRastreo\n")
    estadoRadar.config(text="ESTAT // ESCOMBRATGE CONTINU", fg=HUD_CYAN)
    registrar_evento("Comando", "RADAR >> MODE ESCOMBRATGE CONTINU")


def EnviarAngulo():
    try:
        ang = float(anguloRadarVar.get())
        if not math.isfinite(ang) or ang < 0 or ang > 180:
            estadoRadar.config(text="ERR // RANG 0° - 180°", fg=HUD_RED)
            return

        enviar_serie(f"Angulo:{ang}\n")
        estadoRadar.config(text=f"ESTAT // FIXAT A {ang}°", fg=HUD_RED)
        registrar_evento("Comando", f"RADAR >> AZIMUT FIX: {ang}°")
    except ValueError:
        estadoRadar.config(text="ERR // ANGLE NO VÀLID", fg=HUD_RED)


# --- FINESTRA EMERGENT D'ÒRBITA (HUD STYLE) ---
def abrir_ventana_orbita():
    global ventana_orbita, canvas_orbita, ax_orbita, plot_orbita, scatter_ultimo, corte_tierra

    if ventana_orbita is not None and ventana_orbita.winfo_exists():
        ventana_orbita.lift()
        return

    ventana_orbita = Toplevel(window)
    ventana_orbita.title("SEGUIMENT ORBITAL // VISTA POL NORD")
    ventana_orbita.geometry("740x700")
    ventana_orbita.configure(bg=BG_MAIN)

    def cerrar_orbita():
        global ventana_orbita
        ventana_orbita.destroy()
        ventana_orbita = None

    ventana_orbita.protocol("WM_DELETE_WINDOW", cerrar_orbita)

    Frame(ventana_orbita, bg=HUD_RED, height=2).pack(fill=X)

    fig_orb = Figure(figsize=(6.5, 6.2), dpi=100, facecolor=BG_PANEL)
    ax_orbita = fig_orb.add_subplot(111)
    ax_orbita.set_facecolor(BG_MAIN)

    plot_orbita, = ax_orbita.plot([], [], color=HUD_CYAN, marker='o', label='TRAJECTÒRIA', markersize=2.5, linewidth=1.3)
    scatter_ultimo = ax_orbita.scatter([], [], color=HUD_RED, s=75, label='POSICIÓ ACTUAL', zorder=5)

    superficie_tierra = Circle((0, 0), R_EARTH, color=HUD_CYAN, fill=True, alpha=0.06)
    borde_tierra = Circle((0, 0), R_EARTH, color=HUD_CYAN, fill=False, linewidth=1.4, label='SUPERFÍCIE TERRA')
    ax_orbita.add_patch(superficie_tierra)
    ax_orbita.add_patch(borde_tierra)

    radio_corte = (R_EARTH**2 - orbita_z**2)**0.5 if abs(orbita_z) <= R_EARTH else 0
    corte_tierra = Circle((0, 0), radio_corte, color=HUD_RED, fill=False, linestyle='--', linewidth=1.1, label='PLA DE TALL Z')
    ax_orbita.add_patch(corte_tierra)

    ax_orbita.set_xlim(-7e6, 7e6)
    ax_orbita.set_ylim(-7e6, 7e6)
    ax_orbita.set_aspect('equal', 'box')
    ax_orbita.set_xlabel('EIX X [m]', color=FG_MUTED, fontsize=9, fontfamily=FONT_HUD)
    ax_orbita.set_ylabel('EIX Y [m]', color=FG_MUTED, fontsize=9, fontfamily=FONT_HUD)
    ax_orbita.set_title('TELEMETRIA ORBITAL // PROJECCIÓ POL NORD', color=FG_PRIMARY, fontsize=11, fontweight='bold', fontfamily=FONT_HUD, pad=12)
    ax_orbita.tick_params(colors=FG_MUTED, labelsize=8)
    for spine in ax_orbita.spines.values():
        spine.set_color(BORDER_DIM)
    ax_orbita.grid(True, color=BORDER_DIM, linestyle=':', alpha=0.8)
    ax_orbita.legend(loc='upper right', facecolor=BG_PANEL, edgecolor=BORDER_DIM, labelcolor=FG_PRIMARY, fontsize=8)

    canvas_orbita = FigureCanvasTkAgg(fig_orb, master=ventana_orbita)
    canvas_orbita.draw()
    canvas_orbita.get_tk_widget().pack(fill=BOTH, expand=True, padx=10, pady=10)

    refrescar_grafica_orbita()


def refrescar_grafica_orbita():
    global corte_tierra
    if ventana_orbita is None or not ventana_orbita.winfo_exists():
        return

    if orbita_x and orbita_y:
        plot_orbita.set_data(orbita_x, orbita_y)
        scatter_ultimo.set_offsets([[orbita_x[-1], orbita_y[-1]]])

        if corte_tierra is not None:
            corte_tierra.remove()
        radio_corte = (R_EARTH**2 - orbita_z**2)**0.5 if abs(orbita_z) <= R_EARTH else 0
        corte_tierra = Circle((0, 0), radio_corte, color=HUD_RED, fill=False, linestyle='--', linewidth=1.1)
        ax_orbita.add_patch(corte_tierra)

        max_coord = max(max(abs(x) for x in orbita_x), max(abs(y) for y in orbita_y))
        xlim = ax_orbita.get_xlim()
        if max_coord > abs(xlim[1]):
            nuevo_lim = max_coord * 1.1
            ax_orbita.set_xlim(-nuevo_lim, nuevo_lim)
            ax_orbita.set_ylim(-nuevo_lim, nuevo_lim)

    canvas_orbita.draw_idle()


# --- COMPONENTS HUD REUTILITZABLES ---
def crear_boton_hud(parent, text, command, accent="cyan", font_size=10):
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
    btn.bind("<Enter>", lambda e: btn.config(bg=hover_bg, fg=hover_fg, highlightbackground=hover_fg))
    btn.bind("<Leave>", lambda e: btn.config(bg=BG_INPUT, fg=base_fg, highlightbackground=BORDER_GLOW))
    return btn


def crear_modulo_hud(parent, codigo, titulo, linea_roja=False):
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


# --- CONFIGURACIÓ FINESTRA PRINCIPAL ---
window = Tk()
window.title("ESTACIÓ DE TERRA // TELEMETRIA HUD")
window.configure(bg=BG_MAIN)
window.update_idletasks()
window.attributes("-fullscreen", True)
window.bind("<Escape>", lambda e: window.attributes("-fullscreen", False))
window.bind("<F11>", lambda e: window.attributes("-fullscreen", not window.attributes("-fullscreen")))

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

Label(
    top_bar_inner,
    text="SYS.VER 2.6  |  [ESC] FINESTRA",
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

eje_unico.set_xlabel("MOSTRES / TEMPS [s]", color=FG_MUTED, fontsize=8, fontfamily=FONT_HUD)
eje_unico.set_ylabel("MAGNITUD [°C / %]", color=FG_MUTED, fontsize=8, fontfamily=FONT_HUD)
eje_unico.set_xlim(0, 100)
eje_unico.set_ylim(0, 100)
eje_unico.set_xticks(range(0, 101, 20))
eje_unico.set_yticks(range(0, 101, 20))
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
crear_boton_hud(panel_controles, "CÀLCUL: A BORD SATÈL·LIT", SatelitCalcul, accent="cyan", font_size=9).pack(fill=X, pady=(0, 8), ipady=4)

Frame(panel_controles, bg=BORDER_DIM, height=1).pack(fill=X, pady=4)

Label(panel_controles, text="LLINDAR TEMPERATURA [°C]:", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 8, "bold")).pack(anchor="w", pady=(2, 2))
frame_lim = Frame(panel_controles, bg=BG_PANEL)
frame_lim.pack(fill=X, pady=2)

limiteTemperatura = StringVar()
Entry(
    frame_lim, textvariable=limiteTemperatura, bg=BG_INPUT, fg=HUD_CYAN,
    insertbackground=HUD_CYAN, relief="flat", highlightthickness=1, highlightbackground=BORDER_DIM,
    font=(FONT_HUD, 10, "bold"), justify=CENTER, width=9
).pack(side=LEFT, fill=Y, padx=(0, 5), ipady=3)
crear_boton_hud(frame_lim, "ENVIAR", EnviarLimite, accent="cyan", font_size=9).pack(side=LEFT, fill=X, expand=True, ipady=2)

estadoLimite = Label(panel_controles, text="ESTAT // NOMINAL", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 8))
estadoLimite.pack(anchor="w", pady=(1, 3))

Label(panel_controles, text="FREQÜÈNCIA ENVIAMENT [S]:", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 8, "bold")).pack(anchor="w", pady=(2, 2))
frame_freq = Frame(panel_controles, bg=BG_PANEL)
frame_freq.pack(fill=X, pady=2)

frecuenciaDatos = StringVar()
Entry(
    frame_freq, textvariable=frecuenciaDatos, bg=BG_INPUT, fg=HUD_CYAN,
    insertbackground=HUD_CYAN, relief="flat", highlightthickness=1, highlightbackground=BORDER_DIM,
    font=(FONT_HUD, 10, "bold"), justify=CENTER, width=9
).pack(side=LEFT, fill=Y, padx=(0, 5), ipady=3)
crear_boton_hud(frame_freq, "ENVIAR", EnviarFrecuencia, accent="cyan", font_size=9).pack(side=LEFT, fill=X, expand=True, ipady=2)

estadoFrecuencia = Label(panel_controles, text="ESTAT // PER DEFECTE", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 8))
estadoFrecuencia.pack(anchor="w", pady=(1, 3))

Frame(panel_controles, bg=BORDER_DIM, height=1).pack(fill=X, pady=5)

crear_boton_hud(panel_controles, "RADAR: ESCOMBRATGE AUTO", ActivarRastreo, accent="cyan", font_size=9).pack(fill=X, pady=(2, 5), ipady=4)

frame_angulo = Frame(panel_controles, bg=BG_PANEL)
frame_angulo.pack(fill=X, pady=2)

Label(frame_angulo, text="AZIMUT [0-180°]:", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_HUD, 8)).pack(side=LEFT)
anguloRadarVar = StringVar()
Entry(
    frame_angulo, textvariable=anguloRadarVar, bg=BG_INPUT, fg=HUD_CYAN,
    insertbackground=HUD_CYAN, relief="flat", highlightthickness=1, highlightbackground=BORDER_DIM,
    font=(FONT_HUD, 10, "bold"), width=5, justify=CENTER
).pack(side=LEFT, padx=5, ipady=3)
crear_boton_hud(frame_angulo, "FIXAR", EnviarAngulo, accent="red", font_size=9).pack(side=LEFT, fill=X, expand=True, ipady=2)

estadoRadar = Label(panel_controles, text="ESTAT // ESCOMBRATGE CONTINU", bg=BG_PANEL, fg=HUD_CYAN, font=(FONT_HUD, 8))
estadoRadar.pack(anchor="w", pady=(3, 6))

orbitaButton = crear_boton_hud(panel_controles, "◈  VEURE ÒRBITA SATÈL·LIT", abrir_ventana_orbita, accent="red", font_size=9)
orbitaButton.pack(fill=X, side=BOTTOM, pady=(6, 0), ipady=6)


# --- 3. PANELL DRET: ESCÀNER D'ULTRASONS (AUTOAJUSTABLE SENSE TALLS) ---
outer_radar, panel_radar = crear_modulo_hud(window, "MOD-03", "RADAR ULTRASONS // ABÀST 50 CM", linea_roja=True)
outer_radar.grid(row=2, column=3, padx=(5, 10), pady=5, sticky="nsew")

canvas_radar = Canvas(panel_radar, bg=BG_MAIN, highlightthickness=0)
canvas_radar.pack(expand=True, fill=BOTH)

# Variables dinàmiques del radar (s'adapten a l'amplada i alçada reals del Canvas)
radar_geom = {"cx": 250, "cy": 300, "radio_max": 180}
distancia_max = 50
ultimo_angulo_radar = 0.0
puntos_detectados = []  # Llista de tuples (angulo, distancia, timestamp)
linea_servo = None


def dibujar_radar_completo(event=None):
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
        fill="#0B101B", outline=""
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

    # Redibuixar punts actius amb la nova escala
    ahora = time.time()
    for ang_p, dist_p, ts_p in puntos_detectados:
        if ahora - ts_p < 9.0:
            r_p = dist_p * radio_max / distancia_max
            rad_p = math.radians(ang_p)
            x_obj = cx + r_p * math.cos(rad_p)
            y_obj = cy - r_p * math.sin(rad_p)
            canvas_radar.create_oval(
                x_obj - 5, y_obj - 5,
                x_obj + 5, y_obj + 5,
                fill=HUD_RED, outline=FG_PRIMARY, width=1, tags="blip"
            )

    # Línia del servo en l'últim angle conegut
    rad_s = math.radians(ultimo_angulo_radar)
    x_servo = cx + radio_max * math.cos(rad_s)
    y_servo = cy - radio_max * math.sin(rad_s)
    linea_servo = canvas_radar.create_line(cx, cy, x_servo, y_servo, fill=HUD_CYAN, width=2.5)

    # Emissor central
    canvas_radar.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill=HUD_RED, outline="")


canvas_radar.bind("<Configure>", dibujar_radar_completo)


def actualizar_radar(angulo, distancia):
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

    if 0 < distancia <= distancia_max:
        puntos_detectados.append((angulo, distancia, time.time()))
        if len(puntos_detectados) > 6:
            puntos_detectados.pop(0)

        # Redibuixem només els punts
        canvas_radar.delete("blip")
        for ang_p, dist_p, _ in puntos_detectados:
            r_p = dist_p * radio_max / distancia_max
            rad_p = math.radians(ang_p)
            x_obj = cx + r_p * math.cos(rad_p)
            y_obj = cy - r_p * math.sin(rad_p)
            canvas_radar.create_oval(
                x_obj - 5, y_obj - 5,
                x_obj + 5, y_obj + 5,
                fill=HUD_RED, outline=FG_PRIMARY, width=1, tags="blip"
            )

    if linea_servo is not None:
        canvas_radar.tag_raise(linea_servo)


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


# --- BUCLE D'ACTUALITZACIÓ ---
eje_x = []
temperaturas = []
humedades = []
eje_x_media = []
medias = []


def actualizar_grafica():
    global errores_descartados, orbita_z
    actualizado_dht = False
    actualizado_orbita = False

    while not datos_grafica.empty():
        dato = datos_grafica.get()

        if dato[0] == "datos":
            eje_x.append(dato[1])
            temperaturas.append(dato[2])
            humedades.append(dato[3])
            actualizado_dht = True

        elif dato[0] == "media":
            eje_x_media.append(dato[1])
            medias.append(dato[2])
            actualizado_dht = True

        elif dato[0] == "radar":
            actualizar_radar(dato[1], dato[2])

        elif dato[0] == "orbita":
            orbita_x.append(dato[1])
            orbita_y.append(dato[2])
            orbita_z = dato[3]
            actualizado_orbita = True

        elif dato[0] == "error":
            errores_descartados += 1
            erroresLabel.config(text=f"PAQUETS DESCARTATS: {errores_descartados:03d}", fg=HUD_RED)

    if actualizado_dht:
        if eje_x:
            linea_temperatura.set_data(eje_x, temperaturas)
            linea_humedad.set_data(eje_x, humedades)
            eje_unico.set_xlim(0, max(100, eje_x[-1] + 1))

        if eje_x_media:
            linea_media.set_data(eje_x_media, medias)

        eje_unico.relim()
        eje_unico.autoscale_view(scalex=False, scaley=True)
        canvas.draw_idle()

    if actualizado_orbita:
        refrescar_grafica_orbita()

    # Netejar punts antics (> 9 segons)
    if puntos_detectados:
        ahora = time.time()
        activos = [p for p in puntos_detectados if ahora - p[2] < 9.0]
        if len(activos) != len(puntos_detectados):
            puntos_detectados[:] = activos
            canvas_radar.delete("blip")
            cx = radar_geom["cx"]
            cy = radar_geom["cy"]
            radio_max = radar_geom["radio_max"]
            for ang_p, dist_p, _ in puntos_detectados:
                r_p = dist_p * radio_max / distancia_max
                rad_p = math.radians(ang_p)
                x_obj = cx + r_p * math.cos(rad_p)
                y_obj = cy - r_p * math.sin(rad_p)
                canvas_radar.create_oval(
                    x_obj - 5, y_obj - 5,
                    x_obj + 5, y_obj + 5,
                    fill=HUD_RED, outline=FG_PRIMARY, width=1, tags="blip"
                )
            if linea_servo is not None:
                canvas_radar.tag_raise(linea_servo)

    window.after(50, actualizar_grafica)


actualizar_grafica()
window.mainloop()