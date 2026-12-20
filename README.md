# 🛰️ Projecte sistema satèl·lit · Grup 10

<img width="1800" height="1000" alt="bbc40f2d-f5c1-4e3d-9b39-28e96a3f0f7b" src="https://github.com/user-attachments/assets/f8300843-1551-4c33-907e-753aa8425772" />

**✍️ Autors:** Ariadna Lidón, Hector Bolinches i Genís Carbonell

## Descripció<br>


#### Aquest projecte tracta de desenvolupar un sistema de monitoratge i telemetria que inclou un satèl·lit i una estació de terra. L’objectiu és simular alguns dels paràmetres de comunicació que es fan servir als satèl·lits reals en òrbita.

#### El sistema recull dades ambientals i de distància amb diversos sensors del satèl·lit, les envia per ràdio LoRa a l'estació de terra i les mostra en temps real amb una interfície gràfica feta en Python.

#### També inclou sistemes per detectar errors de comunicació, un registre d'esdeveniments i un simulador orbital: el satèl·lit calcula la seva posició i l'estació de terra la mostra en una vista 3D.
<br>

Videos explicatius de cada versió:<br>

[V1](https://drive.google.com/file/d/1mpNESqypEljED7twuoe2ZcxBVlP1gg7g/view?usp=sharing)<br>
[V2](https://drive.google.com/file/d/1YVK6f3NRIM-fzeQEjJVQF9k6bBLmN8r8/view?usp=sharing)<br>
[V3](https://drive.google.com/file/d/1wd3rKkS2o32PjCbaubxpiFoKldzLqmoj/view?usp=sharing)<br>
[V4](https://drive.google.com/file/d/1IxPArAs64kB_Wm2NW2kBqALpkxVLKvAg/view?usp=sharing)<br>


## 🏗️ Arquitectura del sistema

| Component | Funció | Imatge |
| :--- | :--- | :---: |
| **Satèl·lit** | És l'encarregat de captar les dades de l'entorn i transmetre-les a l'estació terra:<br><br>**Monitoratge ambiental<br>Detecció d'objectes<br>Gestió d'alarmes<br>Càlcul de l'òrbita<br>Càlcul de mitjanes<br>Comunicació per ràdio LoRa**.|<img width="1100" height="600" alt="Satélite dorado sobre la Tierra" src="https://github.com/user-attachments/assets/60074559-ec5d-4c24-8798-4f2ccc271499" />|
| **Estació de terra** | Una placa Arduino que rep la ràdio i llegeix el joystick, i un programa en Python que s'encarrega de processar i representar la informació enviada pel satèl·lit:<br><br>**Interpretació de dades<br>Visualització temperatura i humitat<br>Radar ultrasònic<br>Control recepció de dades<br>Càlcul de mitjanes<br>Detecció d'errors de comunicació<br>Seguiment de l'òrbita en 3D i en un mapa<br>Maniobres per esquivar deixalles<br>Control per veu<br>Informe de missió<br>Control del radar amb joystick<br>Registre d'esdeveniments**| <img width="1672" height="941" alt="Centro de Control Terra en Órbita" src="https://github.com/user-attachments/assets/eb3526d0-1ec6-475e-bf35-f39ca30fdd2a" /> |

## ⚙️ 4. Components i tecnologies

### Hardware

| Component | Funció | Imatge |
| :--- | :--- | :---: |
| 2 plaques Arduino | Una controla el satèl·lit i l'altra, l'estació de terra |<img width="200" height="144" alt="2075382-501" src="https://github.com/user-attachments/assets/618b66cf-6899-406b-8cba-d98dabb01868" />|
| 2 mòduls LoRa SX1276 (433 MHz) amb antena | Enllaç de ràdio entre el satèl·lit i la terra |<img width="250" height="185" alt="10062" src="https://github.com/user-attachments/assets/849f380c-7fae-4b8f-8a56-ea63c2211869" />|
| Sensor DHT11 | Mesura de temperatura i humitat |<img width="250" height="144" alt="image-7-696x392" src="https://github.com/user-attachments/assets/29a9582b-3258-46fa-8110-05eb7fc46e47" />|
| Sensor ultrasònic | Mesura de distància |<img width="293" height="144" alt="Sensor ultrasónico HC-SR04 azul" src="https://github.com/user-attachments/assets/c123a711-63c6-4fa0-bcd5-6e2f57f6579a" />|
| Servomotor | Orientació del sensor ultrasònic |<img width="293" height="200" alt="img-0085" src="https://github.com/user-attachments/assets/1ddbc09b-3b31-4d95-8a50-38711a020de8" />|
| LEDs | Senyalització de l'estat del sistema|<img width="293" height="144" alt="0010947_diodo-led-en-5-colores-5-y-3mm-100uds_600" src="https://github.com/user-attachments/assets/1e3dab5a-3ca7-4a86-b347-fd9359e3a29d" />|
| Buzzer | Senyalització acústica d'alarma |<img width="150" height="120" alt="618UbjGY7UL" src="https://github.com/user-attachments/assets/cf838c99-16e6-42a3-8b10-a962c568987b" />|
| Joystick | Control manual de l'angle del radar | <img width="250" height="250" alt="modulo_joystick_compatible_con_arduino" src="https://github.com/user-attachments/assets/78ac593f-1a5b-452a-9380-abae929edaad" />|

### Connexions

**Satèl·lit**

| Element | Pin |
| :--- | :--- |
| LoRa TX / RX | 10 / 11 |
| DHT11 | 2 |
| Ultrasons TRIG / ECHO | 9 / 8 |
| Servomotor (senyal / alimentació) | 12 / 5V i GND |
| LED d'enviament | 7 |
| LED d'error dels sensors | 4 |

**Estació de terra**

| Element | Pin |
| :--- | :--- |
| LoRa TX / RX | 10 / 11 |
| LED de dades rebudes | 13 |
| LED de comunicació perduda | 12 |
| Buzzer | 9 |
| Joystick VRx / VRy / SW | A0 / A2 / A1 |

> ⚠️ El servomotor s'alimenta des de la placa del satèl·lit. Si els seus pics de corrent la reinicien, cal posar un condensador de 470-1000 µF entre 5V i GND, a prop del servo, o alimentar-lo amb una font de 5 V a part **amb el GND unit al de la placa**.

## 🚨 5. Funcionalitats implementades

<img width="900" alt="Pantalla principal de l'estació de terra" src="imatges/principal.png" />

### 1.Monitoratge ambiental🌍
El sistema recopila les dades de temperatura i humitat del satèl·lit i les transmet a l'estació terra.<br>Aquestes dades es mostren gràficament juntament amb la mitjana de les 10 últimes temperatures.
### 2. Radar ultrasònic📡
Mitjançant un sensor ultrasònic instal·lat sobre un servomotor, el sistema pot detectar objectes i la seva distància segons l'angle d'orientació. Aquesta funcionalitat pot ser útil per detectar possible brossa espacial que estigui amenaçant la integritat del nostre satèl·lit.<br>Té dos modes de funcionament:<br>
**-Escombratge automàtic:** el radar va i ve de 0° a 180°<br>
**-Control amb joystick:** el radar apunta cap on apunta la palanca. Si es deixa anar, es queda a l'última posició, i amb el botó torna a 90°
### 3. Seguiment de l'òrbita🌍
<img width="900" alt="Finestra de seguiment de l'òrbita" src="imatges/seguiment.png" />

El satèl·lit calcula la seva posició en una òrbita a 400 km d'altitud i 51,6° d'inclinació, amb el temps accelerat 90 vegades (una volta cada 62 segons, aproximadament). L'estació de terra la mostra en una finestra de seguiment amb:
- **Globus terraqüi 3D**, que es pot girar amb el ratolí. La Terra gira, i el dia i la nit són els reals: a la part fosca es veuen els llums de les ciutats
- **Mapa de seguiment**, com els dels centres de control: per on ha passat el satèl·lit, per on passarà i quina zona de la Terra veu
- **Dades de vol:** altitud, velocitat, durada d'una volta, coordenades i si és al sol o a l'ombra de la Terra (eclipsi)
- **Proper pas:** compte enrere fins que el satèl·lit torna a passar per sobre de l'estació, i a quina alçada es veurà

Entre una posició rebuda i la següent, la terra calcula on és el satèl·lit perquè es mogui amb suavitat. Si s'atura la telemetria, el satèl·lit continua orbitant i, en reprendre-la, la gràfica salta a la posició real.

#### Maniobres i deixalles espacials☄️
<img width="900" alt="Alarma de perill de xoc" src="imatges/alarma.png" />

Si el radar detecta un objecte a menys de 10 cm, salta l'alarma de perill de xoc. Amb **Esquivar-la**, la terra envia una ordre per ràdio i el satèl·lit canvia d'òrbita: puja 150 km a poc a poc i, com que és més amunt, va més lent (tercera llei de Kepler). També es pot demanar qualsevol altitud entre 300 i 2000 km des de la finestra de seguiment.
### 4. Comunicació i detecció d'errors⚠️
**-Heartbeat:** Enviament d'un senyal cada 15 segons per comprovar que la comunicació continua activa, fins i tot en pausa<br>
**-Checksum:** Verificació de la veracitat de les dades rebudes<br>
**-Detecció d'errors:** Identificació i recompte de dades incorrectes. També es poden simular errors des de la interfície<br>
**-Sensors avariats:** Si el sensor de temperatura o el d'ultrasons deixa de respondre, el satèl·lit avisa la terra, que obre la pantalla d'alarma i ho registra<br>
**-Enllaç perdut:** Pantalla d'alarma i avís amb un LED si deixen d'arribar dades<br>
**-Sistema d'alarma:** Notificació dels errors, i pantalla d'alarma animada amb sirena si tres mitjanes seguides de temperatura superen el límit
### 5. Control de les dades🕹️
**Gràcies a la interfície gràfica podem controlar i modificar les dades que rebem del satèl·lit**
- Iniciar, parar i reprendre la recepció de dades
- Modificar el període d'enviament de la temperatura i la humitat (mínim 2 segons)
- Modificar cada quant s'envia la posició orbital (mínim 1,5 segons)
- Establir un límit de temperatura
- Seleccionar on es calculen les mitjanes (satèl·lit o terra)
- Triar el mode del radar: escombratge automàtic o joystick
- Obrir el seguiment de l'òrbita
- Canviar l'altitud de l'òrbita o esquivar una deixalla

### 6. Control per veu🎙️
Prement el botó del micròfon es poden donar ordres en català. El programa busca paraules clau i, si cal, un número:

| Què es diu (exemples) | Què fa |
| :--- | :--- |
| «temperatura trenta» · «límit de vint-i-cinc coma cinc graus» | Canvia el límit de temperatura |
| «temperatura cada tres segons» | Canvia cada quant s'envien la temperatura i la humitat |
| «òrbita cada quatre segons» | Canvia cada quant s'envia la posició orbital |
| «mostra l'òrbita» · «mapa» | Obre el seguiment de l'òrbita |
| «esquiva» · «maniobra» | Fa la maniobra d'evasió |
| «informe» | Crea l'informe de missió |
| «comença» · «pausa» · «continua» | Controla la recepció de dades |
| «radar automàtic» · «joystick» | Tria el mode del radar |
| «mitjana a terra» · «mitjana al satèl·lit» | Tria on es calcula la mitjana |

El reconeixement es fa a l'ordinador amb [Vosk](https://alphacephei.com/vosk/), sense enviar la veu a internet. El primer cop cal connexió per baixar el model de veu (uns 40 MB).

### 7. Registre d'esdeveniments📝
Les comandes, les alarmes i les observacions de l'usuari es guarden amb data i hora al fitxer `registro_eventos.txt`. Des de la interfície es poden filtrar per tipus i per data.

### 8. Informe de missió📄
El botó **Informe PDF** crea un resum de la sessió en una pàgina: estadístiques, gràfica de temperatura i humitat, recorregut del satèl·lit i últimes alarmes i notes. Es desa a la carpeta `informes/` i s'obre sol.

## 📶 6. Protocol de comunicació

El satèl·lit i la terra es comuniquen amb trames binàries, que ocupen molt menys que el text.

| Tipus | Contingut | Bytes |
| :---: | :--- | :---: |
| 1 | Temperatura i humitat | 5 |
| 2 | Radar: 2 mostres d'angle i distància | 7 |
| 3 | Heartbeat amb l'estat dels sensors | 5 |
| 4 | Mitjana de temperatura | 5 |
| 5 | Alarma de temperatura | 5 |
| 6 | Posició orbital (x, y, z) | 9 |
| 7 | Ordre de la terra al satèl·lit | 5 |

Els mòduls LoRa no poden emetre i rebre alhora. Per això s'alternen: el satèl·lit envia un paquet i calla, la terra respon amb una ordre i el satèl·lit torna a emetre. Si la terra no respon, el satèl·lit continua sol al cap d'un moment.

Mesures fetes amb els nostres mòduls:
- Un paquet de 5 bytes triga uns 0,58 segons a arribar, i un de 20, uns 0,9
- La posició del radar s'actualitza cada 1,4 segons aproximadament
- La posició orbital s'envia cada 2,5 segons per defecte, i l'usuari ho pot canviar

La descripció completa del protocol, byte a byte i amb totes les ordres, és al principi de `satelit/satelit.ino` i `estacio_terra/estacio_terra.ino`.

## 📁 7. Estructura del repositori

| Fitxer o carpeta | Contingut |
| :--- | :--- |
| `satelit/satelit.ino` | Codi de l'Arduino del satèl·lit |
| `estacio_terra/estacio_terra.ino` | Codi de l'Arduino de l'estació de terra |
| `estacio_Terra.py` | Interfície gràfica (programa principal) |
| `orbita.py` | Tot el de l'òrbita: càlculs (Kepler, posició del Sol, eclipsis, propers passos), globus 3D i mapa de seguiment |
| `informe.py` | Informe de missió en PDF |
| `control_veu.py` | Control per veu: escolta el micròfon i ho converteix en ordres |
| `tierra.jpg` | Imatge de la Terra per a la vista 3D ([Blue Marble](https://commons.wikimedia.org/wiki/File:Blue_Marble_2002.png), NASA Goddard Space Flight Center, imatge de Reto Stöckli, domini públic) |
| `tierra_noche.jpg` | La Terra de nit ([The Earth at Night](https://commons.wikimedia.org/wiki/File:The_earth_at_night.jpg), NASA Earth Observatory, domini públic) |
| `imatges/` | Captures de la interfície |
| `Tests unitaris/` | Proves de cada component per separat. Els càlculs de l'òrbita es comproven sols amb `python "Tests unitaris/gràfics órbita/test_calculos.py"` |


## 🔍 Veure les dades del satèl·lit directament

El satèl·lit també escriu les lectures dels sensors pel port USB. Per veure-les, connecta'l a l'ordinador i obre el Monitor Sèrie de l'Arduino IDE a 9600 bps.

## ✅ Requisits software

#### - 🤖 Arduino IDE
#### - 🐍Python 3.x amb les llibreries
```
  pip install pyserial matplotlib numpy pillow vosk sounddevice
```
#### - 📚 Llibreries d'Arduino (des del gestor de llibreries de l'IDE)
- DHT kxn
- Adafruit Unified Sensor
- ServoTimer2Plus


## Com executar-ho

> La posició de l'estació (Barcelona) es pot canviar a `orbita.py`, amb `LATITUD_ESTACION` i `LONGITUD_ESTACION`.

1. Configura els dos mòduls LoRa amb els mateixos paràmetres (freqüència, velocitat...) i el port sèrie a 9600 bps
2. Carrega `satelit/satelit.ino` a la placa del satèl·lit
3. Carrega `estacio_terra/estacio_terra.ino` a la placa de l'estació de terra
4. Comprova a l'Arduino IDE el port COM de la placa de terra
5. Modifica la variable `device` a `estacio_Terra.py` amb aquest port
6. Tanca el Monitor Sèrie de l'Arduino IDE (si no, el port estarà ocupat)
7. Executa l'estació de terra i prem **Començar**:
```
   python estacio_Terra.py
```

> Els dos `.ino` han de ser de la mateixa versió: si canvies el format de les trames, torna a carregar la placa del satèl·lit i la de terra.
