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
//          3 = heartbeat (latido)    A = estat dels sensors: bit 0 = falla el DHT11, bit 1 = fallen els
//                                    ultrasons (0 = tot bé). Cada 15 s i també al moment si canvia l'estat
//          4 = mitjana temperatura   A = (mitjana+40)*10
//          5 = alarma límit temperatura
//          6 = òrbita                longitud fixa de 9 bytes, vegeu a sota
//          7 = ordre (Terra -> Satèl·lit)   A = valor    B = identificador d'ordre
//
//  ORDRES (valor de la dada B en les trames de tipus 7)
//          1 = parar l'enviament             2 = reprendre l'enviament
//          3 = mitjana al satèl·lit          4 = mitjana a Terra
//          5 = activar simulació d'errors    6 = desactivar-la
//          7 = límit de temperatura          A = dècimes de grau
//          8 = interval de temp/humitat      A = desenes de ms
//          9 = radar en escombrat automàtic  10 = radar a un angle fix, A = graus
//         11 = interval de l'òrbita          A = desenes de ms
//         12 = maniobra d'òrbita             A = nova altitud en km
//
//  TORNS: el LoRa no pot emetre i rebre alhora. El satèl·lit envia un paquet i calla; Terra respon
//  sempre amb una ordre, i quan el satèl·lit la rep torna a emetre. Si no li arriba, ho fa sol al
//  cap d'un temps màxim. Cada ordre s'envia dues vegades perquè no hi ha confirmació de recepció.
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
//  ALIMENTACIÓ DEL SERVO
//    El servo va connectat a aquesta mateixa placa: vermell a 5V, marró a GND i senyal al pin 12.
//    Quan arrenca o canvia de sentit fa pics de corrent que fan baixar els 5 V. Si la placa es
//    reinicia (l'òrbita torna a començar i el servo salta a 90 graus):
//      - Posar un condensador de 470-1000 uF entre 5V i GND, a prop del servo.
//      - O alimentar-lo amb una font externa de 5 V, amb el GND unit al de l'Arduino.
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
const int ledErrorPin = 4;       // S'encén si algun sensor no respon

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
const uint8_t ORD_FREQ_ORBITA = 11; // Dada A = interval en desenes de milisegons
const uint8_t ORD_ALTITUD = 12;     // Dada A = altitud de l'òrbita en km

const uint8_t SENSOR_DHT = 0b01;    // Bits de l'estat dels sensors (dada A del heartbeat)
const uint8_t SENSOR_US = 0b10;

// --- Intervals de temps (tot amb millis(), cap delay()) ---
unsigned long intervalEnviament = 5000;                // Temp/Humitat cada 5 s (es pot canviar des de Terra)
const unsigned long minIntervalEnviament = 2000;       // Mínim 2 s (el DHT11 no pot mesurar més ràpid)
const unsigned long latido = 15000;                    // Heartbeat cada 15 s
unsigned long intervalOrbita = 2500;                   // Òrbita cada 2,5 s (es pot canviar des de Terra)
const unsigned long minIntervalOrbita = 1500;          // Mínim 1,5 s: no pot anar més ràpid que els paquets
const unsigned long timeoutSensor = 5000;              // Si el DHT11 falla durant 5 s, avisem Terra
const unsigned long timeoutUltrasons = 3000;           // Si els ultrasons no responen durant 3 s, avisem Terra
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
unsigned long ultimEcoOK = 0;       // millis() de l'últim cop que el sensor ha respost (amb objecte o sense)

// --- Controls de temps de leds i sensor ---
unsigned long nextHT = 2000;        // El primer mesurament es fa a 2 s (el DHT11 necessita temps en arrencar)
unsigned long nextTimeoutHT = 0;
unsigned long previousMillis = 0;
unsigned long previousLatido = 0;
bool esperandoTimeout = false;
bool led = false;
bool enviarDatos = true;
uint8_t estatSensors = 0;           // Un bit per sensor avariat (0 = tot bé)

// --- Mitjana de les 10 últimes temperatures ---
// Buffer circular + suma acumulada: per cada lectura nova només cal restar la més antiga i sumar
// la nova. No es tornen a sumar els 10 valors ni es desplaça res.
const uint8_t N_MITJANA = 10;
uint16_t lecturesT[N_MITJANA];      // Temperatures com a enters, (T+40)*10: la suma és exacta
uint32_t sumaT = 0;
uint8_t posT = 0;                   // Posició de la lectura més antiga (la propera a substituir)
uint8_t numT = 0;                   // Quantes lectures hi ha (menys de 10 al principi)
float mediamax = 30;                // Límit de temperatura
uint8_t contadormax = 0;            // Quantes mitjanes seguides han superat el límit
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
const float RADI_TERRA_KM = 6371.0;                   // Radi de la Terra (km)
const float ALTITUD_MIN = 300.0;                      // Altituds que s'accepten en una maniobra (km)
const float ALTITUD_MAX = 2000.0;
const float PAS_ALTITUD = 2.0;                        // km que puja o baixa cada 100 ms durant una maniobra
const unsigned long INTERVAL_FISICA = 100;            // L'òrbita es calcula cada 100 ms
const float INCLINACIO_ORBITA = 51.6 * PI / 180.0;    // Inclinació (51.6 graus, com l'ISS)
const float TIME_COMPRESSION = 90.0;                  // El temps orbital va 90 vegades més ràpid (una volta cada ~62 s)
float altitudKm = 400.0;                              // Altitud d'ara mateix (km)
float altitudObjectiu = 400.0;                        // Altitud on s'ha d'arribar (la canvia una maniobra)
float faseOrbital = 0;                                // Angle recorregut dins l'òrbita (0 a 2*PI)
unsigned long ultimaFisica = 0;                       // millis() de l'últim càlcul de l'òrbita
unsigned long properaOrbita = 0;                      // Quan toca enviar la posició (millis)

// --- Recepció d'ordres byte a byte ---
uint8_t rxBuf[5];                   // Trama que s'està rebent
uint8_t rxPos = 0;                  // Quants bytes porta rebuts
unsigned long ultimByteRX = 0;      // millis() de l'últim byte rebut (per detectar trames a mitges)


// Converteix graus (0-180) a microsegons (750-2250) per ServoTimer2
// Paràmetres: graus = angle del servo (0-180)
// Retorna: durada del pols en microsegons
int grausAPuls(int graus) {
  return map(graus, 0, 180, 750, 2250);
}

// Passa una temperatura a un número enter de 13 bits: (T+40)*10
// Paràmetres: t = temperatura en graus
// Retorna: enter de 0 a 8191
uint16_t tempACodi(float t) {
  long v = (long)((t + 40.0) * 10.0 + 0.5);   // +0.5 per arrodonir
  if (v < 0) v = 0;
  if (v > 8191) v = 8191;
  return (uint16_t)v;
}

// Treu el tipus (3 bits alts) del byte 1
// Paràmetres: b1 = byte 1 de la trama
// Retorna: tipus de trama (0-7)
uint8_t tipusDe(uint8_t b1) {
  return (b1 & 0b11100000) >> 5;
}

// Reconstrueix la dada A (13 bits) a partir dels bytes 1 i 2
// Paràmetres: b1, b2 = bytes 1 i 2 de la trama
// Retorna: la dada A (0-8191)
uint16_t dadaADe(uint8_t b1, uint8_t b2) {
  return ((uint16_t)(b1 & 0b00011111) << 8) | b2;
}

// Buida el buffer de la mitjana i el comptador de l'alarma
void reiniciaMitjana() {
  sumaT = 0;
  posT = 0;
  numT = 0;
  contadormax = 0;
}

// Afegeix una temperatura al buffer circular i calcula la mitjana.
// Al principi, mentre no n'hi ha 10, fa la mitjana de les que hi ha.
// Paràmetres: codi = temperatura com a enter, (T+40)*10
// Retorna: la mitjana en graus
float afegeixTemperatura(uint16_t codi) {
  if (numT == N_MITJANA) {
    sumaT -= lecturesT[posT];       // Buffer ple: la lectura més antiga deixa de comptar
  } else {
    numT++;
  }
  lecturesT[posT] = codi;
  sumaT += codi;
  posT = (posT + 1) % N_MITJANA;
  return sumaT / (10.0 * numT) - 40.0;
}

// Comprova si s'ha d'activar l'alarma: 3 mitjanes seguides per sobre del límit.
// Només cal un comptador, no es guarda cap mitjana.
// Paràmetres: mitjana = l'última mitjana calculada, en graus
// Retorna: true si toca avisar
bool alarmaTemperatura(float mitjana) {
  if (mitjana <= mediamax) {
    contadormax = 0;
    return false;
  }
  contadormax++;
  if (contadormax < 3) return false;
  contadormax = 0;
  return true;
}

// Posa una trama a la cua. NO la transmet: ho fa gestionaTX() quan l'aire està lliure
// Paràmetres: tipus = tipus de trama, dadaA = valor de 13 bits, dadaB = valor de 8 bits
void encuaTrama(uint8_t tipus, uint16_t dadaA, uint8_t dadaB) {
  if (cuaComptador >= CUA_MAX) return;       // Cua plena: descartem la trama nova
  if (dadaA > 8191) dadaA = 8191;            // La dada A només té 13 bits

  uint8_t pos = (cuaInici + cuaComptador) % CUA_MAX;   // Primera posició lliure
  cuaTX[pos][0] = ((tipus & 0b00000111) << 5) | ((dadaA >> 8) & 0b00011111);
  cuaTX[pos][1] = dadaA & 0xFF;
  cuaTX[pos][2] = dadaB;
  cuaComptador++;
}

// Apunta si un sensor falla o torna a funcionar. Si ha canviat, avisa Terra de seguida.
// Paràmetres: sensor = bit del sensor (SENSOR_DHT o SENSOR_US), falla = true si no respon
void marcaSensor(uint8_t sensor, bool falla) {
  uint8_t nou = falla ? (estatSensors | sensor) : (estatSensors & ~sensor);
  if (nou == estatSensors) return;            // Cap canvi
  estatSensors = nou;
  digitalWrite(ledErrorPin, estatSensors != 0 ? HIGH : LOW);
  encuaTrama(TIPUS_LATIDO, estatSensors, 0);  // El heartbeat ho repeteix cada 15 s per si es perd

  Serial.print(sensor == SENSOR_DHT ? F("DHT11: ") : F("Ultrasons: "));
  Serial.println(falla ? F("ERROR, no respon") : F("torna a funcionar"));
}

// Treu la trama més antiga de la cua i la passa al mòdul LoRa
// Sense paràmetres ni resultat: fa servir la cua global cuaTX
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
// Sense paràmetres ni resultat: fa servir anguloActual i distancia
void guardaMostra() {
  if (numMostres >= MAX_MOSTRES) return;

  float mitjosCm = distancia * 2.0 + 0.5;             // +0.5 per arrodonir
  if (mitjosCm > 255) mitjosCm = 255;
  mostres[numMostres][0] = (uint8_t)anguloActual;
  mostres[numMostres][1] = (uint8_t)mitjosCm;
  numMostres++;

  // Serial Monitor: només si hi ha lloc al buffer, per no bloquejar el programa
  if (Serial.availableForWrite() >= 40) {
    Serial.print(F("Angle: "));
    Serial.print((int)anguloActual);
    if (distancia > 0) {
      Serial.print(F("  Distancia: "));
      Serial.print(distancia, 1);
      Serial.println(F(" cm"));
    } else {
      Serial.println(F("  Sense eco"));
    }
  }
}

// Pren una mostra a mig cicle. L'altra la fa gestionaTX() just abans d'enviar, perquè arribi fresca
// Paràmetres: ara = millis() actual
void gestionaMostres(unsigned long ara) {
  // Només amb els ultrasons en repòs: escriure al Serial enmig d'un eco falsejaria la distància
  if (numMostres == 0 && ara - ultimaMostra >= INTERVAL_MOSTRA && usEstat == US_REPOS) {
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

// Fa avançar el satèl·lit per la seva òrbita i, si hi ha una maniobra, el puja o el baixa a poc a poc.
// També s'executa en pausa: no s'envia res, però el satèl·lit continua orbitant i, en reprendre,
// apareix allà on és de veritat.
// Paràmetres: ara = millis() actual
void actualitzaOrbita(unsigned long ara) {
  if (ara - ultimaFisica < INTERVAL_FISICA) return;
  float segons = (ara - ultimaFisica) / 1000.0 * TIME_COMPRESSION;
  ultimaFisica = ara;

  if (altitudKm < altitudObjectiu) altitudKm = min(altitudKm + PAS_ALTITUD, altitudObjectiu);
  else if (altitudKm > altitudObjectiu) altitudKm = max(altitudKm - PAS_ALTITUD, altitudObjectiu);

  // Tercera llei de Kepler: com més amunt, més lent. El període és 2*PI*r*sqrt(r/GM), o sigui que
  // en aquests segons avança segons/(r*sqrt(r/GM)) radians. Escrit així no se surt del rang dels float.
  float radi = (RADI_TERRA_KM + altitudKm) * 1000.0;
  faseOrbital += segons / (radi * sqrt(radi / G / M));
  if (faseOrbital >= 2.0 * PI) faseOrbital -= 2.0 * PI;
}

// Envia on és ara el satèl·lit. Retorna els bytes enviats
uint8_t enviaOrbita() {
  float angle = faseOrbital;
  float radiKm = RADI_TERRA_KM + altitudKm;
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
// Paràmetres: ara = millis() actual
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

    if (ara >= properaOrbita) {
      bytes += enviaOrbita();
      properaOrbita += intervalOrbita;                // += manté el ritme mitjà encara que esperem el torn
      if (properaOrbita <= ara) properaOrbita = ara + intervalOrbita;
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
// Paràmetres: b1, b2, b3 = bytes 1 a 3 de la trama rebuda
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
      properaOrbita = millis();               // I enviem de seguida on ha arribat l'òrbita
      ultimEcoOK = millis();                  // El temps en pausa no compta com a fallada dels sensors
      esperandoTimeout = false;
      nextHT = millis();                      // En reprendre, mesurem de seguida
    }
  }
  else if (id == ORD_CALCUL_SATELIT) {
    if (!calcularMitjana) {
      calcularMitjana = true;
      reiniciaMitjana();
    }
  }
  else if (id == ORD_CALCUL_TERRA) {
    calcularMitjana = false;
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
  else if (id == ORD_FREQ_ORBITA) {
    unsigned long nou = (unsigned long)valor * 10;
    if (nou >= minIntervalOrbita && nou != intervalOrbita) {
      intervalOrbita = nou;
      properaOrbita = millis();
    }
  }
  else if (id == ORD_ALTITUD) {
    if (valor >= ALTITUD_MIN && valor <= ALTITUD_MAX) altitudObjectiu = valor;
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
// Sense paràmetres ni resultat: modifica rxBuf i rxPos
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
// Paràmetres: b = byte rebut, ara = millis() actual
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
// Paràmetres: ara = millis() actual. El resultat queda a la variable distancia (cm, 0 = sense eco)
void gestionaUltrasons(unsigned long ara) {
  if (usEstat == US_REPOS) {
    // Només comencem un mesurament nou si l'enviament està actiu; si no, la màquina queda en repòs
    if (enviarDatos && ara - usUltim >= intervalUltrasons) {
      if (digitalRead(echoPin) == HIGH) {     // ECHO encara ocupat (o cable desconnectat): no mesurem
        distancia = 0;
        usUltim = ara;
        return;
      }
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
      ultimEcoOK = ara;                       // El sensor respon, encara que no hi hagi cap objecte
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
// Paràmetres: ara = millis() actual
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
// Paràmetres: ara = millis() actual
void gestionaTempHum(unsigned long ara) {
  if (ara < nextHT) return;
  if (ara < fiFinestraRX) return;             // Llegir el DHT11 atura les interrupcions i podria espatllar una ordre
  if (usEstat != US_REPOS) return;            // Esperem que acabi el mesurament d'ultrasons
  nextHT += intervalEnviament;                // += manté el ritme mitjà encara que esperem el torn
  if (nextHT < ara + minIntervalEnviament) nextHT = ara + minIntervalEnviament;

  float h = dht.readHumidity();
  float t = dht.readTemperature();

  if (isnan(h) || isnan(t)) {
    nextHT = ara + minIntervalEnviament;      // Ho tornem a provar aviat
    if (!esperandoTimeout) {
      esperandoTimeout = true;
      nextTimeoutHT = millis() + timeoutSensor;
    }
    return;
  }

  esperandoTimeout = false;
  marcaSensor(SENSOR_DHT, false);
  led = true;
  digitalWrite(ledEnviamentPin, HIGH);
  previousMillis = millis();

  encuaTrama(TIPUS_TEMP_HUM, tempACodi(t), (uint8_t)(h + 0.5));
  Serial.print(F("Temperatura: "));
  Serial.print(t, 1);
  Serial.print(F(" C  Humitat: "));
  Serial.print(h, 0);
  Serial.println(F(" %"));

  if (calcularMitjana) {
    float mitjana = afegeixTemperatura(tempACodi(t));
    encuaTrama(TIPUS_MITJANA, tempACodi(mitjana), 0);
    if (alarmaTemperatura(mitjana)) encuaTrama(TIPUS_ALARMA, 0, 0);
  }
}

// Comprova si fa massa temps que algun sensor no respon
// Sense paràmetres ni resultat: el resultat queda a estatSensors
void vigilaSensors() {
  unsigned long ara = millis();   // Hora d'ara mateix: ultimEcoOK pot ser més recent que l'inici del loop
  if (esperandoTimeout && ara >= nextTimeoutHT) marcaSensor(SENSOR_DHT, true);
  marcaSensor(SENSOR_US, ara - ultimEcoOK > timeoutUltrasons);
}

// Configura els pins, els ports sèrie i els sensors. S'executa una sola vegada en engegar
void setup() {
  Serial.begin(9600);       // Serial Monitor (USB)
  mySerial.begin(9600);     // Mòdul LoRa
  dht.begin();

  randomSeed(analogRead(A0));

  pinMode(ledEnviamentPin, OUTPUT);
  pinMode(ledErrorPin, OUTPUT);

  pinMode(trigPin, OUTPUT);
  pinMode(echoPin, INPUT_PULLUP);   // Amb el cable desconnectat es llegeix sempre HIGH i es detecta la fallada
  digitalWrite(trigPin, LOW);
  servoMotor.attach(servoPin);
  servoMotor.write(grausAPuls((int)anguloActual));
}

// Bucle principal: rep ordres, llegeix sensors i emet. Cap pas espera, tots es controlen amb millis()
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
  actualitzaOrbita(ara);
  if (enviarDatos) {

    // Mostra de radar (angle + distància) a mig cicle
    gestionaMostres(ara);

    // Temperatura i humitat (cada 5 s per defecte)
    gestionaTempHum(ara);

    // Avisem Terra si algun sensor ha deixat de respondre
    vigilaSensors();
  }

  // El LED d'enviament s'apaga després d'1 s
  if (led && (millis() - previousMillis >= intervalLed)) {
    digitalWrite(ledEnviamentPin, LOW);
    led = false;
  }

  // Heartbeat cada 15 s, SEMPRE (també si Terra ha aturat les dades)
  if (ara - previousLatido >= latido) {
    previousLatido = ara;
    encuaTrama(TIPUS_LATIDO, estatSensors, 0);
  }

  // 3. Transmissió: un paquet cada vegada que l'aire està lliure
  gestionaTX(ara);
}