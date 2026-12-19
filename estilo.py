"""Colors, lletra i dibuixos que comparteixen totes les finestres de la interfície."""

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
