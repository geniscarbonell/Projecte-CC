# 🛰️ Projecte sistema satèl·lit · Grup 10

<img width="1472" height="741" alt="image" src="https://github.com/user-attachments/assets/3fff2dde-c11a-4fae-b26d-3ff34995d63e" />


**✍️ Autors:** Ariadna Lidón, Hector Bolinches i Genís Carbonell

## Descripció<br>


#### Sistema de telemetria format per una unitat embarcada en un simulador de satèl·lit i una estació base a terra que rep les dades i les mostra en una gràfica en temps real. El satèl·lit recull paràmetres de l'entorn i els transmet mitjançant un mòdul LoRa. A terra, l'estació rep, valida i processa aquesta informació i la presenta mitjançant una interfície digital organitzada y futurista.
<br>

## 🏗️ Estructura del projecte

| Component | Funció | Imatge |
| :--- | :--- | :---: |
| **Satèl·lit** | Un sensor de temperatura i humitat mesura les dades i les envia per radiofreqüència a l'estació de terra amb el mòdul LoRa. Un sensor ultrasònic pot detectar els objectes propers escombrant amb un angle de 180º i mostra els valors en una gràfica radar. | ![Sensor](ruta-de-la-imatge.png) |
| **Estació de terra** | Programa en Python que llegeix les dades i les representa en una gràfica. Permet iniciar, parar, reprendre la recepció, calcular mitjanes, valors màxims i avisar a l'usuari quan es detecta un error de comunicació o de detecció. | — |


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
