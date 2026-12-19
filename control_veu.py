"""Control per veu de l'estació de terra.

Escolta el micròfon, reconeix el que es diu en català i ho converteix en una ordre.
El reconeixement es fa a l'ordinador amb Vosk: la veu no s'envia a internet. Només cal connexió
el primer cop, per baixar el model de veu (uns 40 MB), que es guarda a la carpeta de l'usuari.

Funciona en dos passos:
  1. Escucha:      micròfon -> text ("temperatura vint-i-cinc")
  2. interpretar:  text -> ordre i valor ("limite", 25.0), buscant paraules clau
"""
import json
import math
import queue
import re
import threading
import time
from array import array

MODELO_VOZ = "vosk-model-small-ca-0.4"
TIEMPO_MAX_S = 10.0        # Si en 10 s no s'entén cap ordre, deixa d'escoltar

UNIDADES = {"un": 1, "u": 1, "una": 1, "dos": 2, "dues": 2, "tres": 3, "quatre": 4, "cinc": 5,
            "sis": 6, "set": 7, "vuit": 8, "nou": 9}
DECENAS = {"trenta": 30, "quaranta": 40, "cinquanta": 50, "seixanta": 60, "setanta": 70,
           "vuitanta": 80, "noranta": 90}


def crear_numeros():
    """Fa la llista de números que es poden dir, del 0 al 100.

    Paràmetres: cap
    Retorna: diccionari paraula -> valor, p. ex. {"vint-i-cinc": 25, ...}
    """
    numeros = {"zero": 0, "deu": 10, "onze": 11, "dotze": 12, "tretze": 13, "catorze": 14, "quinze": 15,
               "setze": 16, "disset": 17, "divuit": 18, "dinou": 19, "vint": 20, "cent": 100}
    numeros.update(UNIDADES)
    numeros.update(DECENAS)
    for unidad, valor in UNIDADES.items():
        numeros[f"vint-i-{unidad}"] = 20 + valor
        for decena, base in DECENAS.items():
            numeros[f"{decena}-{unidad}"] = base + valor
    return numeros


NUMEROS = crear_numeros()

# Paraules clau de cada tema
PARAR = {"pausa", "para", "atura"}
CONTINUAR = {"continua", "continuar", "reprèn"}
EMPEZAR = {"comença", "començar"}
TEMPERATURA = {"temperatura", "límit", "graus"}
ORBITA = {"òrbita", "orbital", "posició"}
JOYSTICK = {"joystick", "palanca"}
AUTOMATICO = {"automàtic", "automàtica"}
ESQUIVAR = {"esquiva", "esquivar", "maniobra"}
MAPA = {"mapa"}
INFORME = {"informe"}
OTRAS = {"humitat", "cada", "segons", "segon", "radar", "mitjana", "terra", "satèl·lit", "coma", "punt", "i",
         "mig", "menys", "màxima", "a", "de", "el", "la", "al", "amb", "posa", "mostra", "vull", "canvia", "que",
         "sigui", "fins", "hola"}


def vocabulario():
    """Llista de paraules que el reconeixedor pot sentir. Com menys n'hi ha, menys s'equivoca.

    Paràmetres: cap
    Retorna: llista de paraules. "[unk]" és qualsevol altra paraula
    """
    claves = PARAR | CONTINUAR | EMPEZAR | TEMPERATURA | ORBITA | JOYSTICK | AUTOMATICO | ESQUIVAR | MAPA | INFORME | OTRAS
    return sorted((claves | set(NUMEROS)) - {"u", "una"}) + ["[unk]"]     # Massa curtes: surten per error


def leer_numeros(palabras):
    """Busca els números que hi ha en una frase.

    Entén decimals ("trenta coma cinc", "trenta i mig") i negatius ("menys cinc").
    Paràmetres: palabras = llista de paraules
    Retorna: llista de (posició a la frase, número)
    """
    encontrados = []
    k = 0
    while k < len(palabras):
        if palabras[k] not in NUMEROS:
            k += 1
            continue
        posicion = k
        negativo = k > 0 and palabras[k - 1] == "menys"
        valor = float(NUMEROS[palabras[k]])
        decena = palabras[k] in DECENAS
        k += 1
        if decena and k < len(palabras) and palabras[k] in UNIDADES:            # "trenta dos" dit a poc a poc
            valor += UNIDADES[palabras[k]]
            k += 1
        if k + 1 < len(palabras) and palabras[k] in ("coma", "punt") and palabras[k + 1] in NUMEROS:
            decimales = ""
            k += 1
            while k < len(palabras) and palabras[k] in NUMEROS:                 # "coma zero cinc" = ,05
                decimales += str(NUMEROS[palabras[k]])
                k += 1
            valor += float("0." + decimales)
        elif palabras[k:k + 2] == ["i", "mig"]:
            valor += 0.5
            k += 2
        encontrados.append((posicion, -valor if negativo else valor))
    return encontrados


def elegir_numero(palabras):
    """Tria el número de l'ordre: el que va després de la paraula clau.

    Així "vull UN límit de temperatura de divuit" és 18. Si no n'hi ha cap després, val el d'abans
    ("trenta graus de temperatura"), però mai un "un" solt, que segurament és un article.
    Paràmetres: palabras = llista de paraules
    Retorna: (número o None, True si n'hi ha més d'un i no se sap quin és el bo)
    """
    tema = next((k for k, p in enumerate(palabras) if p in TEMPERATURA | ORBITA | {"humitat"}), -1)
    numeros = leer_numeros(palabras)
    candidatos = [valor for k, valor in numeros if k > tema]
    if not candidatos:
        candidatos = [valor for k, valor in numeros if not (valor == 1 and palabras[k] in UNIDADES)]
    if len(candidatos) > 1:
        return None, True
    return (candidatos[0] if candidatos else None), False


def interpretar(texto):
    """Converteix una frase en una ordre, buscant-hi paraules clau.

    Paràmetres: texto = frase reconeguda, p. ex. "posa la temperatura a trenta graus"
    Retorna: (ordre, valor) o None si no s'entén. L'ordre és "limite", "frecuencia", "frecuencia_orbita"
             (aquestes tres amb un número), "ver_orbita", "parar", "continuar", "empezar", "radar_auto",
             "radar_joystick", "media_tierra", "media_satelite", "esquivar" o "informe" (valor None)
    """
    palabras = texto.lower().replace("'", " ").split()
    for k in range(len(palabras) - 1):               # "temperatura" dita de pressa s'entén "atura"
        if palabras[k] == "atura" and (palabras[k + 1] in NUMEROS or palabras[k + 1] in ("menys", "cada")):
            palabras[k] = "temperatura"
    dichas = set(palabras)
    numero, dudoso = elegir_numero(palabras)
    if dudoso:
        return None
    if palabras and palabras[-1] in ("coma", "punt"):
        return None                                  # Encara falten els decimals
    tema = next((k for k, p in enumerate(palabras) if p in TEMPERATURA | {"humitat"}), 0)
    intervalo = bool(dichas & {"segons", "segon"}) or "cada" in palabras[tema:]

    if numero is not None:
        if dichas & ORBITA:
            return "frecuencia_orbita", numero
        if intervalo and dichas & (TEMPERATURA | {"humitat"}):
            return "frecuencia", numero
        if not intervalo and dichas & TEMPERATURA:
            return "limite", numero
        return None
    if dichas & TEMPERATURA or intervalo:
        return None                                  # Encara falta el número
    if "mitjana" in dichas:
        if "terra" in dichas:
            return "media_tierra", None
        if "satèl·lit" in dichas:
            return "media_satelite", None
        return None
    if dichas & JOYSTICK:
        return "radar_joystick", None
    if dichas & AUTOMATICO:
        return "radar_auto", None
    if dichas & ESQUIVAR:
        return "esquivar", None
    if dichas & INFORME:
        return "informe", None
    if dichas & (ORBITA | MAPA):
        return "ver_orbita", None
    if dichas & PARAR:
        return "parar", None
    if dichas & CONTINUAR:
        return "continuar", None
    if dichas & EMPEZAR:
        return "empezar", None
    return None


class Escucha:
    """Escolta el micròfon en un fil a part, perquè la interfície no s'aturi.

    Avisa del que va passant amb la funció "avisar", que rep (estat, dada):
      "preparando", None        carregant el model de veu
      "escuchando", text        ja es pot parlar; text = el que s'ha entès fins ara
      "orden", (text, ordre)    s'ha entès una ordre (vegeu interpretar)
      "nada", text              s'ha acabat el temps sense entendre cap ordre
      "error", explicació       no es pot escoltar
      "parado", None            l'usuari ha cancel·lat
    """

    def __init__(self, avisar):
        """Prepara el control per veu, sense engegar el micròfon.

        Paràmetres: avisar = funció que rep (estat, dada). Es crida des d'un altre fil
        Retorna: res
        """
        self.avisar = avisar
        self.modelo = None                           # Es carrega el primer cop que s'escolta
        self.nivel = 0.0                             # Volum del micròfon (0 a 1), per a l'animació
        self.hilo = None
        self.parar = threading.Event()

    def activa(self):
        """Diu si ara mateix s'està escoltant.

        Paràmetres: cap
        Retorna: True o False
        """
        return self.hilo is not None and self.hilo.is_alive()

    def empezar(self):
        """Comença a escoltar, si no ho feia ja.

        Paràmetres: cap
        Retorna: res
        """
        if not self.activa():
            self.parar.clear()
            self.hilo = threading.Thread(target=self._trabajar, daemon=True)
            self.hilo.start()

    def cancelar(self):
        """Deixa d'escoltar.

        Paràmetres: cap
        Retorna: res
        """
        self.parar.set()

    def _trabajar(self):
        """Feina del fil: carrega el model, escolta i avisa del resultat.

        Paràmetres: cap
        Retorna: res
        """
        try:
            import sounddevice
            import vosk
        except (ImportError, OSError):
            self.avisar("error", "Falta instal·lar: pip install vosk sounddevice")
            return
        try:
            self.avisar("preparando", None)
            if self.modelo is None:
                vosk.SetLogLevel(-1)
                self.modelo = vosk.Model(model_name=MODELO_VOZ)        # El primer cop el baixa
        except (Exception, SystemExit) as e:         # Vosk fa sys.exit() si no troba el model
            print(f"[VEU] No es pot carregar el model: {e}")
            self.avisar("error", "No s'ha pogut preparar la veu. El primer cop cal internet.")
            return
        try:
            self._escuchar(sounddevice, vosk)
        except Exception as e:
            print(f"[VEU] Error del micròfon: {e}")
            self.avisar("error", "No puc fer servir el micròfon. Comprova que estigui connectat i permès.")
        finally:
            self.nivel = 0.0

    def _escuchar(self, sounddevice, vosk):
        """Escolta fins que entén una ordre, s'acaba el temps o es cancel·la.

        Paràmetres: sounddevice i vosk = biblioteques ja importades
        Retorna: res
        """
        audio = queue.Queue()
        frecuencia = int(sounddevice.query_devices(kind="input")["default_samplerate"])
        with sounddevice.RawInputStream(samplerate=frecuencia, blocksize=frecuencia // 10, dtype="int16", channels=1,
                                        callback=lambda datos, n, t, estado: audio.put(bytes(datos))):
            # Només les paraules que el model coneix (en falta alguna, com "cinquanta-u")
            palabras = [p for p in vocabulario() if p == "[unk]" or self.modelo.vosk_model_find_word(p) >= 0]
            reconocedor = vosk.KaldiRecognizer(self.modelo, frecuencia, json.dumps(palabras, ensure_ascii=False))
            self.avisar("escuchando", "")
            self.reconocer(reconocedor, audio)

    def reconocer(self, reconocedor, audio):
        """Passa l'àudio pel reconeixedor i avisa del resultat.

        Paràmetres: reconocedor = KaldiRecognizer, audio = cua amb trossos d'àudio de 16 bits
        Retorna: res
        """
        fin = time.monotonic() + TIEMPO_MAX_S
        dicho = ""                                   # Frases ja acabades ("temperatura" ... "trenta")
        ultimo = ""
        while not self.parar.is_set():
            acabado = time.monotonic() > fin
            try:
                datos = audio.get(timeout=0.3)
            except queue.Empty:
                datos = b""
            if datos:
                muestras = array("h", datos)
                volumen = math.sqrt(sum(m * m for m in muestras[::8]) / len(muestras[::8])) / 32768
                self.nivel = min(1.0, volumen * 8)

            if acabado or (datos and reconocedor.AcceptWaveform(datos)):
                resultado = reconocedor.FinalResult() if acabado else reconocedor.Result()
                frase = limpiar(json.loads(resultado)["text"])
                dicho = limpiar(dicho + " " + frase)
                orden = interpretar(frase) or interpretar(dicho)     # La frase sola, o ajuntada amb les d'abans
                if orden is not None:
                    self.avisar("orden", (dicho, orden))
                    return
                if acabado:
                    self.avisar("nada", dicho)
                    return
            elif datos:
                parcial = limpiar(dicho + " " + json.loads(reconocedor.PartialResult())["partial"])
                if parcial != ultimo:
                    ultimo = parcial
                    self.avisar("escuchando", parcial)
        self.avisar("parado", None)


def limpiar(texto):
    """Treu les paraules desconegudes i els espais de més.

    Paràmetres: texto = text del reconeixedor
    Retorna: el text net
    """
    return re.sub(r"\s+", " ", texto.replace("[unk]", " ")).strip()
