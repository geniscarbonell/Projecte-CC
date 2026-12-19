// =====================================================================
//  SATÈL·LIT - VERSIÓ 4
//  Sensors: DHT11 (temperatura/humitat) + HC-SR04 (ultrasons) + servo
//  També calcula la seva pròpia posició orbital (simulada)
//  Enllaç radio (LoRa) amb l'estació de Terra per SoftwareSerial a 9600
//
//  REGLA D'OR: aquest codi NO té cap delay() ni delayMicroseconds().
//  Tot el temps es controla amb millis() i micros().
//
//  Nota: la llibreria DHT fa una espera interna de ~20 ms cada vegada que
//  llegeix el sensor (ho exigeix el protocol del DHT11), una vegada cada 5 s.
//  No és cap delay() nostre, però és l'únic bloqueig que queda.
// ---------------------------------------------------------------------
//  FORMAT DE LES TRAMES (5 bytes, iguals en els dos sentits, menys la del radar)
//    byte 0 : 0xAA          -> sincronisme (marca on comença la trama)
//    byte 1 : TTTAAAAA      -> TTT = tipus (3 bits), AAAAA = 5 bits alts de la dada A
//    byte 2 : AAAAAAAA      -> 8 bits baixos de la dada A (la dada A té 13 bits: 0-8191)
//    byte 3 : BBBBBBBB      -> dada B (8 bits: 0-255)
//    byte 4 : checksum      -> (byte1 + byte2 + byte3) & 0xFF
//
//  TIPUS:  1 = temperatura/humitat   A = (T+40)*10     B = humitat %
//          2 = lot de radar          longitud variable (3 + 2*N bytes), vegeu a sota
//          3 = heartbeat (latido)    sense dades
//          4 = mitjana temperatura   A = (mitjana+40)*10
//          5 = alarma límit temperatura
//          6 = òrbita                longitud fixa de 9 bytes, vegeu a sota
//          7 = ordre (Terra -> Satèl·lit)   A = valor    B = identificador d'ordre
//
//  LOT DE RADAR (N mostres juntes, perquè agrupar-les estalvia molt temps d'aire)
//    0xAA | 010NNNNN | angle 1 | distància 1 | ... | angle N | distància N | checksum
//    angle en graus, distància en mitjos centímetres (0 = sense eco)
//    checksum = suma de tots els bytes entre el 0xAA i el checksum, & 0xFF
//
//  ÒRBITA (posició del satèl·lit, calculada a bord)
//    0xAA | 11000000 | x (2 bytes) | y (2 bytes) | z (2 bytes) | checksum
//    x, y, z en quilòmetres, enters amb signe, primer el byte alt
// ---------------------------------------------------------------------
//  ALIMENTACIÓ DEL SERVO (per evitar que la placa es reiniciï)
//    El servo fa pics de corrent que fan caure els 5 V de l'Arduino.
//    Es soluciona amb UNA SOLA placa Arduino:
//      - El fil vermell del servo va a una font externa de 5 V (4 piles AA,
//        powerbank o mòdul d'alimentació de protoboard), NO al pin 5V de l'Arduino.
//      - El GND de la font, el del servo i el GND de l'Arduino s'uneixen (massa comuna).
//      - Un condensador de 470-1000 uF entre 5 V i GND, a prop del servo.
//      - El fil de senyal del servo va al pin 12.
// =====================================================================

#include <SoftwareSerial.h>
#include <ServoTimer2Plus.h> // Evita conflictes d'interrupcions amb SoftwareSerial
#include <DHT.h>

SoftwareSerial mySerial(10, 11);  // RX, TX

// Sensor temperatura i humitat
#define DHTPIN 2
#define DHTTYPE DHT11
DHT dht(DHTPIN, DHTTYPE);

// Pins digitals LEDs
const int ledEnviamentPin = 7;   // S'encén 1 s cada vegada que es prepara una mesura de temperatura
const int ledErrorPin = 4;       // S'encén si el DHT11 porta 5 s sense donar dades

// Pins digitals Radar Ultrasons
const int trigPin = 9;
const int echoPin = 8;
const int servoPin = 12;

// --- Constants del protocol (han de ser iguals a estacio_terra.ino) ---
const uint8_t SYNC = 0xAA;        // Byte de sincronisme
const uint8_t LONG_ORBITA = 9;    // Longitud de la trama de l'òrbita
const uint8_t LONG_TRAMA = 5;     // Longitud total d'una trama (menys el lot de radar)
const uint8_t MAX_MOSTRES = 2;    // Mostres de radar per paquet: poques = paquet curt = menys latència
const unsigned long INTERVAL_MOSTRA = 600; // ms des de l'últim enviament fins a la mostra de mig cicle

const uint8_t TIPUS_TEMP_HUM = 1;
const uint8_t TIPUS_RADAR = 2;
const uint8_t TIPUS_LATIDO = 3;
const uint8_t TIPUS_MITJANA = 4;
const uint8_t TIPUS_ALARMA = 5;
const uint8_t TIPUS_ORBITA = 6;
const uint8_t TIPUS_ORDRE = 7;

const uint8_t ORD_PARAR = 1;
const uint8_t ORD_REANUDAR = 2;
const uint8_t ORD_CALCUL_SATELIT = 3;
const uint8_t ORD_CALCUL_TERRA = 4;
const uint8_t ORD_ERROR_ON = 5;
const uint8_t ORD_ERROR_OFF = 6;
const uint8_t ORD_LIMIT = 7;        // Dada A = límit en dècimes de grau
const uint8_t ORD_FREQUENCIA = 8;   // Dada A = interval en desenes de milisegons
const uint8_t ORD_RASTREIG = 9;
const uint8_t ORD_ANGLE = 10;       // Dada A = angle en graus

// --- Intervals de temps (tot amb millis(), cap delay()) ---
unsigned long intervalEnviament = 5000;                // Temp/Humitat cada 5 s (es pot canviar des de Terra)
const unsigned long minIntervalEnviament = 2000;       // Mínim 2 s (el DHT11 no pot mesurar més ràpid)
const unsigned long latido = 15000;                    // Heartbeat cada 15 s
const unsigned long intervalUltrasons = 60;            // Un mesurament d'ultrasons cada 60 ms
const unsigned long intervalServo = 50;                // El servo es mou cada 50 ms
const unsigned long intervalLed = 1000;                // El LED d'enviament dura 1 s

// --- Finestra d'escolta: silenci després d'emetre perquè Terra pugui respondre ---
// El mòdul LoRa no pot emetre i rebre alhora, i una trama pot trigar gairebé 1 s a l'aire.
// Temps mesurats amb els nostres mòduls: un paquet de n bytes triga uns 460 + 25*n ms a arribar
// (5 bytes = 580 ms, 20 = 910 ms, 58 = 1890 ms).
// Dins la finestra hi ha de cabre: la nostra emissió + l'ordre de Terra (580 ms) + marge (~160 ms).
// Si s'escurça massa, les ordres xoquen amb el paquet següent i el satèl·lit no en rep cap.
const unsigned long FINESTRA_BASE = 1200;              // ms fixos
const unsigned long FINESTRA_PER_BYTE = 25;            // ms extra per cada byte que hem enviat

// --- Variables Radar ---
ServoTimer2Plus servoMotor;
float anguloActual = 90;       // Comencem al centre: el primer moviment del servo és més curt (menys corrent)
float anguloObjetivo = 90;     // Angle al qual volem anar quan no estem en rastreig
float angulo = 1.0;            // Sentit de l'escombrat: +1 puja, -1 baixa
const float PAS_MANUAL = 6.0;  // Graus per pas en mode manual (joystick): 120 graus/segon
bool modoRastreo = true;       // true = escombrat automàtic, false = angle fix manual
unsigned long duracionServo = 0;
unsigned long ultimaMostra = 0;
uint8_t mostres[MAX_MOSTRES][2];   // Lot que s'està omplint: angle i distància (mitjos cm)
uint8_t numMostres = 0;
float distancia = 0;           // Última distància mesurada (cm). 0 = sense eco

// --- Ultrasons sense bloquejar: màquina d'estats amb micros() ---
const uint8_t US_REPOS = 0;         // Esperant el proper mesurament
const uint8_t US_TRIGGER = 1;       // Pols de 10 us al pin TRIG
const uint8_t US_ESPERA_ECO = 2;    // Esperant que el pin ECHO pugi
const uint8_t US_MESURA = 3;        // ECHO està alt: comptem quant dura
const unsigned long TIMEOUT_INICI_ECO = 10000;   // us per esperar l'inici de l'eco
const unsigned long TIMEOUT_ECO = 6000;         // us màxims d'eco (~59 cm, suficient per al rang de 50 cm)
uint8_t usEstat = US_REPOS;
unsigned long usInici = 0;          // micros() de l'últim canvi d'estat
unsigned long usUltim = 0;          // millis() de l'últim mesurament acabat

// --- Controls de temps de leds i sensor ---
unsigned long nextHT = 2000;        // El primer mesurament es fa a 2 s (el DHT11 necessita temps en arrencar)
unsigned long nextTimeoutHT = 0;
unsigned long previousMillis = 0;
unsigned long previousLatido = 0;
bool esperandoTimeout = false;
bool led = false;
bool enviarDatos = true;

// --- Declaracions per a calcular la mitjana ---
float temperaturas[10];
float contador = 0;
float media = 0;
float mediamax = 30;
int contadormax = 0;
int i = 0;
bool calcularMitjana = false;

bool simularError = false;

// --- Cua de transmissió: guarda les trames fins que l'aire estigui lliure ---
const uint8_t CUA_MAX = 8;
uint8_t cuaTX[CUA_MAX][3];          // Cada posició guarda byte1, byte2 i byte3 de la trama
uint8_t cuaInici = 0;               // Posició de la trama més antiga
uint8_t cuaComptador = 0;           // Quantes trames hi ha esperant
const uint8_t MAX_TRAMES_PAQUET = 3; // Trames curtes per paquet (amb el radar i l'òrbita fan 31 bytes)
unsigned long fiFinestraRX = 0;     // Fins a quan NO podem emetre (estem escoltant Terra)

// --- Simulador orbital ---
const float G = 6.67430e-11;                          // Constant gravitacional (m^3 kg^-1 s^-2)
const float M = 5.97219e24;                           // Massa de la Terra (kg)
const float R_ORBITA = 6371000.0 + 400000.0;          // Radi de la Terra + altitud del satèl·lit (metres)
const float INCLINACIO_ORBITA = 51.6 * PI / 180.0;    // Inclinació (51.6 graus, com l'ISS)
const float TIME_COMPRESSION = 90.0;                  // El temps orbital va 90 vegades més ràpid (una volta cada ~62 s)
const uint8_t PAQUETS_PER_ORBITA = 2;                 // L'òrbita s'envia cada 2 paquets, per no allargar-los tots
float periodeOrbital = 0;                             // Període orbital real (segons)
uint8_t paquetsSenseOrbita = PAQUETS_PER_ORBITA;      // Així el primer paquet ja la porta

// --- Recepció d'ordres byte a byte ---
uint8_t rxBuf[5];                   // Trama que s'està rebent
uint8_t rxPos = 0;                  // Quants bytes porta rebuts
unsigned long ultimByteRX = 0;      // millis() de l'últim byte rebut (per detectar trames a mitges)


// Converteix graus (0-180) a microsegons (750-2250) per ServoTimer2
int grausAPuls(int graus) {
  return map(graus, 0, 180, 750, 2250);
}

// Passa una temperatura a un número enter de 13 bits: (T+40)*10
uint16_t tempACodi(float t) {
  long v = (long)((t + 40.0) * 10.0 + 0.5);   // +0.5 per arrodonir
  if (v < 0) v = 0;
  if (v > 8191) v = 8191;
  return (uint16_t)v;
}

// Treu el tipus (3 bits alts) del byte 1
uint8_t tipusDe(uint8_t b1) {
  return (b1 & 0b11100000) >> 5;
}

// Reconstrueix la dada A (13 bits) a partir dels bytes 1 i 2
uint16_t dadaADe(uint8_t b1, uint8_t b2) {
  return ((uint16_t)(b1 & 0b00011111) << 8) | b2;
}

// Posa una trama a la cua. NO la transmet: ho fa gestionaTX() quan l'aire està lliure
void encuaTrama(uint8_t tipus, uint16_t dadaA, uint8_t dadaB) {
  if (cuaComptador >= CUA_MAX) return;       // Cua plena: descartem la trama nova
  if (dadaA > 8191) dadaA = 8191;            // La dada A només té 13 bits

  uint8_t pos = (cuaInici + cuaComptador) % CUA_MAX;   // Primera posició lliure
  cuaTX[pos][0] = ((tipus & 0b00000111) << 5) | ((dadaA >> 8) & 0b00011111);
  cuaTX[pos][1] = dadaA & 0xFF;
  cuaTX[pos][2] = dadaB;
  cuaComptador++;
}

// Treu la trama més antiga de la cua i la passa al mòdul LoRa
void enviaPrimeraTrama() {
  uint8_t trama[5];
  trama[0] = SYNC;
  trama[1] = cuaTX[cuaInici][0];
  trama[2] = cuaTX[cuaInici][1];
  trama[3] = cuaTX[cuaInici][2];
  trama[4] = (trama[1] + trama[2] + trama[3]) & 0xFF;   // Checksum del missatge ORIGINAL

  cuaInici = (cuaInici + 1) % CUA_MAX;
  cuaComptador--;

  // Si la simulació està activa, alterem un bit DESPRÉS de calcular el checksum
  if (simularError && random(3) == 0) {
    trama[2 + random(2)] ^= (1 << random(8));
  }

  mySerial.write(trama, LONG_TRAMA);
}

// Guarda la posició i la distància d'ara mateix al lot que s'enviarà
void guardaMostra() {
  if (numMostres >= MAX_MOSTRES) return;

  float mitjosCm = distancia * 2.0 + 0.5;             // +0.5 per arrodonir
  if (mitjosCm > 255) mitjosCm = 255;
  mostres[numMostres][0] = (uint8_t)anguloActual;
  mostres[numMostres][1] = (uint8_t)mitjosCm;
  numMostres++;
}

// Pren una mostra a mig cicle. L'altra la fa gestionaTX() just abans d'enviar, perquè arribi fresca
void gestionaMostres(unsigned long ara) {
  if (numMostres == 0 && ara - ultimaMostra >= INTERVAL_MOSTRA) {
    guardaMostra();
  }
}

// Envia totes les mostres de radar guardades en una sola trama. Retorna els bytes enviats
uint8_t enviaLotRadar() {
  uint8_t trama[3 + 2 * MAX_MOSTRES];
  uint8_t n = 0;
  trama[n++] = SYNC;
  trama[n++] = (TIPUS_RADAR << 5) | numMostres;
  for (uint8_t k = 0; k < numMostres; k++) {
    trama[n++] = mostres[k][0];
    trama[n++] = mostres[k][1];
  }
  uint8_t cs = 0;
  for (uint8_t k = 1; k < n; k++) cs += trama[k];
  trama[n++] = cs;

  // Simulació d'errors: alterem un bit d'una mostra DESPRÉS de calcular el checksum
  if (simularError && random(3) == 0) {
    trama[2 + random(2 * numMostres)] ^= (1 << random(8));
  }

  numMostres = 0;
  mySerial.write(trama, n);
  return n;
}

// Calcula on és ara el satèl·lit i ho envia. Retorna els bytes enviats.
// La posició depèn només del temps: en pausa no s'envia res, però el satèl·lit continua
// orbitant i, en reprendre, apareix allà on és de veritat.
uint8_t enviaOrbita() {
  float temps = (millis() / 1000.0) * TIME_COMPRESSION;
  float angle = 2.0 * PI * fmod(temps, periodeOrbital) / periodeOrbital;
  float radiKm = R_ORBITA / 1000.0;
  int16_t pos[3];
  pos[0] = (int16_t)round(radiKm * cos(angle));
  pos[1] = (int16_t)round(radiKm * sin(angle) * cos(INCLINACIO_ORBITA));
  pos[2] = (int16_t)round(radiKm * sin(angle) * sin(INCLINACIO_ORBITA));

  uint8_t trama[LONG_ORBITA];
  trama[0] = SYNC;
  trama[1] = TIPUS_ORBITA << 5;
  uint8_t cs = trama[1];
  for (uint8_t k = 0; k < 3; k++) {
    trama[2 + 2 * k] = (uint16_t)pos[k] >> 8;         // Byte alt
    trama[3 + 2 * k] = (uint16_t)pos[k] & 0xFF;       // Byte baix
    cs += trama[2 + 2 * k] + trama[3 + 2 * k];
  }
  trama[8] = cs;

  if (simularError && random(3) == 0) {
    trama[2 + random(6)] ^= (1 << random(8));
  }

  mySerial.write(trama, LONG_ORBITA);
  return LONG_ORBITA;
}

// Envia el lot de radar, l'òrbita i les trames pendents en un sol paquet, i després calla per escoltar Terra
void gestionaTX(unsigned long ara) {
  if (cuaComptador == 0 && !enviarDatos) return;      // No hi ha res a enviar
  if (ara < fiFinestraRX) return;                     // Encara estem escoltant Terra
  if (rxPos > 0 || mySerial.available() > 0) return;  // Està arribant una ordre: no la trepitgem
  if (usEstat != US_REPOS) return;                    // No parem el sensor d'ultrasons a mitja mesura

  uint8_t bytes = 0;
  if (enviarDatos) {
    guardaMostra();                                   // Posició del servo en aquest mateix instant
    bytes += enviaLotRadar();
    ultimaMostra = millis();

    paquetsSenseOrbita++;
    if (paquetsSenseOrbita >= PAQUETS_PER_ORBITA) {
      bytes += enviaOrbita();
      paquetsSenseOrbita = 0;
    }
  }
  for (uint8_t k = 0; k < MAX_TRAMES_PAQUET && cuaComptador > 0; k++) {
    enviaPrimeraTrama();
    bytes += LONG_TRAMA;
  }
  // millis() i no "ara": la finestra comença quan hem acabat de passar els bytes al mòdul
  fiFinestraRX = millis() + FINESTRA_BASE + FINESTRA_PER_BYTE * bytes;
}

// Executa una ordre que ha arribat de Terra (ja amb el checksum verificat)
void executaOrdre(uint8_t b1, uint8_t b2, uint8_t b3) {
  if (tipusDe(b1) != TIPUS_ORDRE) return;     // Només acceptem trames d'ordre
  uint16_t valor = dadaADe(b1, b2);
  uint8_t id = b3;

  // Cada ordre arriba dues vegades (Terra la repeteix per seguretat), així que
  // totes estan fetes perquè repetir-les no tingui cap efecte extra.
  if (id == ORD_PARAR) {
    enviarDatos = false;
    numMostres = 0;
  }
  else if (id == ORD_REANUDAR) {
    if (!enviarDatos) {
      enviarDatos = true;
      paquetsSenseOrbita = PAQUETS_PER_ORBITA; // I enviem de seguida on ha arribat l'òrbita
      nextHT = millis();                      // En reprendre, mesurem de seguida
    }
  }
  else if (id == ORD_CALCUL_SATELIT) {
    if (!calcularMitjana) {
      calcularMitjana = true;
      i = 0;
      contadormax = 0;
    }
  }
  else if (id == ORD_CALCUL_TERRA) {
    if (calcularMitjana) {
      calcularMitjana = false;
      i = 0;
      contadormax = 0;
    }
  }
  else if (id == ORD_ERROR_ON) {
    simularError = true;
  }
  else if (id == ORD_ERROR_OFF) {
    simularError = false;
  }
  else if (id == ORD_LIMIT) {
    mediamax = valor / 10.0;
    contadormax = 0;
  }
  else if (id == ORD_FREQUENCIA) {
    unsigned long novaFreq = (unsigned long)valor * 10;
    if (novaFreq >= minIntervalEnviament && novaFreq != intervalEnviament) {   // Mai per sota de 2 s
      intervalEnviament = novaFreq;
      nextHT = millis() + intervalEnviament;
    }
  }
  else if (id == ORD_RASTREIG) {
    modoRastreo = true;
  }
  else if (id == ORD_ANGLE) {
    if (valor <= 180) {
      modoRastreo = false;
      anguloObjetivo = (float)valor;
    }
  }
}

// Si una trama falla, descartem el primer byte i busquem un altre 0xAA dins la resta
void resincronitza() {
  uint8_t k = 1;
  while (k < LONG_TRAMA && rxBuf[k] != SYNC) {
    k++;
  }
  rxPos = 0;
  while (k < LONG_TRAMA) {            // Copiem des del 0xAA trobat fins al final
    rxBuf[rxPos] = rxBuf[k];
    rxPos++;
    k++;
  }
}

// Processa UN byte rebut. Quan hi ha 5 bytes comprova el checksum
void processaByteRX(uint8_t b, unsigned long ara) {
  ultimByteRX = ara;
  if (rxPos == 0 && b != SYNC) return;        // Fins que no arriba el 0xAA, ignorem els bytes
  rxBuf[rxPos] = b;
  rxPos++;
  if (rxPos < LONG_TRAMA) return;             // Trama encara incompleta

  uint8_t csCalculat = (rxBuf[1] + rxBuf[2] + rxBuf[3]) & 0xFF;
  if (csCalculat == rxBuf[4]) {
    rxPos = 0;
    executaOrdre(rxBuf[1], rxBuf[2], rxBuf[3]);
    // Terra només envia una ordre per finestra: si ja ha arribat, no cal esperar més per emetre
    if (tipusDe(rxBuf[1]) == TIPUS_ORDRE) fiFinestraRX = ara;
  } else {
    resincronitza();                          // Trama corrupta: la descartem i ens tornem a sincronitzar
  }
}

// Màquina d'estats del sensor d'ultrasons (substitueix delayMicroseconds i pulseIn)
void gestionaUltrasons(unsigned long ara) {
  if (usEstat == US_REPOS) {
    // Només comencem un mesurament nou si l'enviament està actiu; si no, la màquina queda en repòs
    if (enviarDatos && ara - usUltim >= intervalUltrasons) {
      digitalWrite(trigPin, HIGH);            // Comença el pols de 10 us
      usInici = micros();
      usEstat = US_TRIGGER;
    }
  }
  else if (usEstat == US_TRIGGER) {
    if (micros() - usInici >= 10) {
      digitalWrite(trigPin, LOW);             // Fi del pols
      usInici = micros();
      usEstat = US_ESPERA_ECO;
    }
  }
  else if (usEstat == US_ESPERA_ECO) {
    if (digitalRead(echoPin) == HIGH) {       // L'eco ha començat: arrenquem el cronòmetre
      usInici = micros();
      usEstat = US_MESURA;
    } else if (micros() - usInici > TIMEOUT_INICI_ECO) {
      distancia = 0;                          // El sensor no ha respost
      usUltim = ara;
      usEstat = US_REPOS;
    }
  }
  else if (usEstat == US_MESURA) {
    if (digitalRead(echoPin) == LOW) {        // L'eco ha acabat: la durada és el temps d'anada i tornada
      unsigned long duracio = micros() - usInici;
      distancia = duracio * 0.034 / 2.0;      // 0.034 cm/us és la velocitat del so
      usUltim = ara;
      usEstat = US_REPOS;
    } else if (micros() - usInici > TIMEOUT_ECO) {
      distancia = 0;                          // Res dins del rang
      usUltim = ara;
      usEstat = US_REPOS;
    }
  }
}

// Mou el servo: escombrat continu o anada suau cap a l'angle objectiu
void gestionaServo(unsigned long ara) {
  if (!enviarDatos) {
    if (servoMotor.attached()) servoMotor.detach();
    return;
  }
  if (!servoMotor.attached()) servoMotor.attach(servoPin);

  if (ara - duracionServo < intervalServo) return;
  duracionServo = ara;

  if (modoRastreo) {
    anguloActual = anguloActual + angulo;
    if (anguloActual >= 180) {
      anguloActual = 180;
      angulo = -angulo;
    } else if (anguloActual <= 0) {
      anguloActual = 0;
      angulo = -angulo;
    }
  } else {
    if (anguloActual < anguloObjetivo) {
      anguloActual += PAS_MANUAL;
      if (anguloActual > anguloObjetivo) anguloActual = anguloObjetivo;
    } else if (anguloActual > anguloObjetivo) {
      anguloActual -= PAS_MANUAL;
      if (anguloActual < anguloObjetivo) anguloActual = anguloObjetivo;
    }
  }
  servoMotor.write(grausAPuls((int)anguloActual));
}


// Llegeix el DHT11, encua les trames i calcula la mitjana si toca
void gestionaTempHum(unsigned long ara) {
  if (ara < nextHT) return;
  if (ara < fiFinestraRX) return;             // Llegir el DHT11 atura les interrupcions i podria espatllar una ordre
  if (usEstat != US_REPOS) return;            // Esperem que acabi el mesurament d'ultrasons
  nextHT = ara + intervalEnviament;

  float h = dht.readHumidity();
  float t = dht.readTemperature();

  if (isnan(h) || isnan(t)) {
    if (!esperandoTimeout) {
      esperandoTimeout = true;
      nextTimeoutHT = millis() + 5000;
    }
    return;
  }

  esperandoTimeout = false;
  led = true;
  digitalWrite(ledErrorPin, LOW);
  digitalWrite(ledEnviamentPin, HIGH);
  previousMillis = millis();

  encuaTrama(TIPUS_TEMP_HUM, tempACodi(t), (uint8_t)(h + 0.5));

  if (calcularMitjana) {
    temperaturas[i] = t;
    i++;

    if (i == 10) {
      contador = 0;
      for (int d = 0; d < 10; d++) {
        contador += temperaturas[d];
      }

      media = contador / 10.0;
      encuaTrama(TIPUS_MITJANA, tempACodi(media), 0);

      // Finestra mòbil: descartem la mesura més antiga i en deixem lloc a la nova
      for (int j = 0; j < 9; j++) {
        temperaturas[j] = temperaturas[j + 1];
      }
      i = 9;

      if (media > mediamax) {
        contadormax++;
        if (contadormax >= 3) {               // 3 mitjanes seguides per sobre del límit
          encuaTrama(TIPUS_ALARMA, 0, 0);
          contadormax = 0;
        }
      } else {
        contadormax = 0;
      }
    }
  }
}

void setup() {
  mySerial.begin(9600);
  dht.begin();

  randomSeed(analogRead(A0));

  // Tercera llei de Kepler. Escrita amb r*r*r en passos perquè no se surti del rang dels float
  periodeOrbital = 2.0 * PI * sqrt(R_ORBITA / G * R_ORBITA / M * R_ORBITA);

  pinMode(ledEnviamentPin, OUTPUT);
  pinMode(ledErrorPin, OUTPUT);

  pinMode(trigPin, OUTPUT);
  pinMode(echoPin, INPUT);
  digitalWrite(trigPin, LOW);
  servoMotor.attach(servoPin);
  servoMotor.write(grausAPuls((int)anguloActual));
}

void loop() {
  unsigned long ara = millis();

  // 1. Recepció d'ordres de la estació Tierra (byte a byte, sense esperar)
  while (mySerial.available() > 0) {
    processaByteRX((uint8_t)mySerial.read(), ara);
  }
  if (rxPos > 0 && ara - ultimByteRX > 500) {
    rxPos = 0;                                // Trama a mitges des de fa massa: l'abandonem
  }

  // 2. Sensors i moviment (només quan l'enviament de dades està actiu)
  gestionaUltrasons(ara);   // Sempre s'executa: acaba el mesurament que tingui a mitges encara que Terra hagi pausat
  gestionaServo(ara);
  if (enviarDatos) {

    // Mostra de radar (angle + distància) a mig cicle
    gestionaMostres(ara);

    // Temperatura i humitat (cada 5 s per defecte)
    gestionaTempHum(ara);

    // Si el DHT11 porta 5 s sense respondre, encenem el LED d'error
    if (esperandoTimeout && (millis() >= nextTimeoutHT)) {
      digitalWrite(ledErrorPin, HIGH);
    }
  }

  // El LED d'enviament s'apaga després d'1 s
  if (led && (millis() - previousMillis >= intervalLed)) {
    digitalWrite(ledEnviamentPin, LOW);
    led = false;
  }

  // Heartbeat cada 15 s, SEMPRE (també si Terra ha aturat les dades)
  if (ara - previousLatido >= latido) {
    previousLatido = ara;
    encuaTrama(TIPUS_LATIDO, 0, 0);
  }

  // 3. Transmissió: una trama de la cua cada vegada que l'aire està lliure
  gestionaTX(ara);
}