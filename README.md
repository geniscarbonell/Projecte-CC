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
| Sensor ultrasònic | Mesura de distància |
|
| Servomotor | Orientació del sensor ultrasònic |
| LEDs | Senyalització de l'estat del sistema |
| Buzzer | Senyalització acústica d'alarma |


## ✅ Requisits

#### - 🤖 Arduino Uno, Buzzer, sensor DHT i LEDs
#### - 🐍Python 3.x amb les llibreries
#### - ⚙️Servomotor y mòdul ultrasònic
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
6. Usa els botons:<br>
   -INICIAR <br>
   -ATURAR <br>
   -REPRENDRE FLUX <br>
   -CÀLCUL ESTACIÓ TERRA <br>
   -CÀLCUL A BORD DE SATÈL·LIT <br>
   -CANVIAR FREQÜÈNCIA D'ENVIAMENT DE DADES <br>
   -RADAR <br>
   -VEURE ÒRBITA SATÈL·LIT

## 📢 Estat actual

- [x] Lectura de temperatura, humitat (DHT11) i distància (sensor ultrasònic amb servomotor)
- [x] Enviament de dades i ordres per port sèrie bidireccional (Satèl·lit ↔ Estació de Terra Arduino ↔ Python)
- [x] Gràfica en temps real (temperatura, humitat i mitjana) i radar d'ultrasons a l'estació de terra
- [x] Botons d'iniciar, parar i reprendre la recepció
- [x] Sistema de *Heartbeat* (batec cada 15 s) amb detecció i LED d'alarma per pèrdua de comunicació (7 s)
- [x] Verificació d'integritat mitjançant *checksum* i botó de simulació d'errors amb comptador de trames descartades
- [x] Posar constants als `pinMode`
- [x] L'usuari pot escollir on es calcula la mitjana de les últimes 10 lectures (Satèl·lit o Terra) i establir un límit màxim de temperatura amb alarma sonora (*buzzer*)
- [x] L'usuari pot canviar el període d'enviament de dades de temperatura i humitat
- [x] Registre d'esdeveniments (`registro_eventos.txt`) amb desat d'ordres, alarmes, observacions manuals i filtres per tipus i data/hora
- [x] Control del mode rastreig del radar (`ModoRastreo` i `Angulo:X`) tant a Python com al satèl·lit per fixar un angle estàtic
- [x] Simulador orbital a l'estació de terra amb visualització gràfica de la posició del satèl·lit (vista des del Pol Nord)
- [x] El codi està estructurat, indentat i amb comentaris clarificadors
- [ ] Fer que, en reprendre la recepció, la gràfica continuï amb l'eix del temps real en lloc de comptar mostres consecutives
- [ ] Aplicar també el canvi de freqüència d'enviament a les dades del sensor de distància
