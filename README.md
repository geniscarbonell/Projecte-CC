# 🛰️ Projecte sistema satèl·lit · Grup 10

<img width="1472" height="741" alt="image" src="https://github.com/user-attachments/assets/3fff2dde-c11a-4fae-b26d-3ff34995d63e" />


**✍️ Autors:** Ariadna Lidón, Hector Bolinches i Genís Carbonell

## Descripció<br>


#### Aquest projecte tracta de desenvolupar un sistema de monitoratge i telemetria que inclou un satèl·lit i una estació de terra. L’objectiu és simular alguns dels paràmetres de comunicació que es fan servir als satèl·lits reals en òrbita.

#### El sistema recull dades ambientals i de distància amb diversos sensors del satèl·lit, les envia a l'estació de terra i les mostra en temps real amb una interfície gràfica feta en Python.

#### També inclou sistemes per detectar errors de comunicació, un registre d'esdeveniments i un simulador orbital que mostra gràficament on és el satèl·lit.
<br>

## 🏗️ Arquitectua del sistema

| Component | Funció | Imatge |
| :--- | :--- | :---: |
| **Satèl·lit** | És l'encarregat de captar les dades de l'entorn i transmetre-les a l'estació terra:<br><br>**Monitoratge ambiental<br>Detecció d'objectes<br>Gestió d'alarmes<br>Comunicació**.|<img width="1100" height="600" alt="Satélite dorado sobre la Tierra" src="https://github.com/user-attachments/assets/60074559-ec5d-4c24-8798-4f2ccc271499" />|
| **Estació de terra** | Programa en Python que s'encarrega de processar i representar la informació enviada pel satèl·lit:<br><br>**Interpretació de dades<br>Visualització temperatura i humitat<br>Radar ultrasònic<br>Control recepció de dades<br>Càlcul mitjanes i màxims<br>Detecció d'errors de comunicació<br>Simulació orbital**| <img width="1672" height="941" alt="Centro de Control Terra en Órbita" src="https://github.com/user-attachments/assets/eb3526d0-1ec6-475e-bf35-f39ca30fdd2a" /> |

## ⚙️ 4. Components i tecnologies

### Hardware

| Component | Funció | Imatge |
| :--- | :--- | :---: |
| Arduino Uno | Unitat de control del satèl·lit |<img width="293" height="144" alt="2075382-501" src="https://github.com/user-attachments/assets/618b66cf-6899-406b-8cba-d98dabb01868" />|
| Sensor DHT11 | Mesura de temperatura i humitat |<img width="293" height="144" alt="image-7-696x392" src="https://github.com/user-attachments/assets/29a9582b-3258-46fa-8110-05eb7fc46e47" />|
| Sensor ultrasònic | Mesura de distància |<img width="293" height="144" alt="Sensor ultrasónico HC-SR04 azul" src="https://github.com/user-attachments/assets/c123a711-63c6-4fa0-bcd5-6e2f57f6579a" />|
| Servomotor | Orientació del sensor ultrasònic |<img width="293" height="200" alt="img-0085" src="https://github.com/user-attachments/assets/1ddbc09b-3b31-4d95-8a50-38711a020de8" />|
| LEDs | Senyalització de l'estat del sistema|<img width="293" height="144" alt="0010947_diodo-led-en-5-colores-5-y-3mm-100uds_600" src="https://github.com/user-attachments/assets/1e3dab5a-3ca7-4a86-b347-fd9359e3a29d" />|
| Buzzer | Senyalització acústica d'alarma |<img width="293" height="240" alt="618UbjGY7UL" src="https://github.com/user-attachments/assets/cf838c99-16e6-42a3-8b10-a962c568987b" />|

## 🚨 5. Funcionalitats implementades
### 1.Monitoratge ambiental🌍
El sistema recopila les dades de temperatura i humitat del satèl·lit i les transmet a l'estació terra.<br>Aquestes dades es mostren gràficament juntament amb les mitjanes i els valors màxims.
### 2. Radar ultrasònic📡
Mitjançant un sensor ultrasònic instal·lat sobre un servomotor, el sistema pot detectar objectes y la seva distància segons l'angle d'orientació. Aquesta funcionalitat pot ser útil per detectar possible brossa espacial que estigui amenaçant la integritat del nostre satèl·lit.<br>A més a més, es pot establir un angle fix de funcionament.
### Comunicació i detecció d'errors⚠️
**-Heartbeat:** Enviament de dades cada 15 segons per comprovar que la comunicació continúa activa<br>
**-Checksum:** Verificació de la veracitat de les dades rebudes<br>
**-Detecció d'errors:** Identificació i recompte de dades incorrectes<br>
**-Sistema d'alarma:** Notificació dels errors
### Control de les dades🕹️
**Gràcies a l'interficie gràfica podem controlar i modificar les dades que rebem del satèl·lit**
-Iniciar, parar i reprende la recepció de dades
-Modificar el període de enviament
-Establir un límit de temperatura
-Seleccionar on es calculen les mitjanes
-Establir un angle fix per al radar ultrasònic


## ✅ Requisits software

#### - 🤖 Arduino IDE
#### - 🐍Python 3.x amb les llibreries
```
  pip install pyserial matplotlib
```


## Com executar-ho

1. Carrega el codi del satèl·lit a l'Arduino 
2. Comprova el port COM a Arduino
3. Modifica la variable `COM` al codi de l'estació de terra amb aquest port
4. Tanca el Monitor Sèrie de l'Arduino IDE (si no, el port estarà ocupat)
5. Executa l'estació de terra:
```
   estacio_Terra.py
```
