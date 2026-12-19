// =====================================================================
//  ESTACIÓ DE TERRA - VERSIÓ 4
//  Rep les trames binàries del satèl·lit (radio LoRa per SoftwareSerial),
//  les comprova amb el checksum i les passa en text cap a Python (USB).
//  També envia les ordres de Python al satèl·lit i llegeix el joystick.
//
//  REGLA D'OR: aquest codi NO té cap delay() ni delayMicroseconds().
//  Tot el temps es controla amb millis().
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
//  TEXT QUE ES PASSA A PYTHON (una línia per missatge, port sèrie USB):
//    1:T:25.0:H:50.0        temperatura i humitat
//    2:angle:distància      radar
//    3:                     heartbeat
//    4:Media:24.5           mitjana
//    5:ErrorChecksum:AA-..  trama corrupta descartada (en hexadecimal)
//    6:x:y:z                posició orbital en metres
//    Límite temperatura     alarma
// =====================================================================

#include <SoftwareSerial.h>
SoftwareSerial mySerial(10, 11); // RX, TX

// Pins digitals
const int ledStatusPin = 13;        // S'encén 1 s cada vegada que arriba temperatura/humitat
const int ledComunicacioPin = 12;   // S'encén si es perd la comunicació amb el satèl·lit
const int buzzerPin = 9;

// Joystick (VRx a A0, SW a A1, VRy a A2)
// El servo apunta cap on apunta la palanca: a un costat 0 graus, amunt 90 i a l'altre costat 180
const int joyXPin = A0;
const int joyBtnPin = A1;
const int joyYPin = A2;
const bool JOY_INVERTIT_X = false;  // Posa true si esquerra i dreta van al revés
const bool JOY_INVERTIT_Y = true;   // Canvia-ho si amunt i avall van al revés
const int JOY_CENTRE = 512;         // Lectura amb la palanca deixada anar
const float JOY_RADI_MIN = 300;     // Si la palanca és més a prop del centre, es manté l'últim angle
bool modoJoystick = false;
int anguloJoystick = 90;
unsigned long ultimLecturaJoy = 0;
unsigned long ultimBotoJoy = 0;
bool estatAnteriorBotoJoy = HIGH;

// --- Constants del protocol (han de ser iguals a satelit.ino) ---
const uint8_t SYNC = 0xAA;
const uint8_t LONG_TRAMA = 5;             // Totes les trames menys el lot de radar
const uint8_t MAX_MOSTRES = 2;    // Mostres de radar per paquet: poques = paquet curt = menys latència
const uint8_t LONG_ORBITA = 9;            // Longitud de la trama de l'òrbita
const uint8_t MAX_LONG_TRAMA = max(LONG_ORBITA, 3 + 2 * MAX_MOSTRES);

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

// --- Cua d'ordres cap al satèl·lit ---
// El satèl·lit només escolta just després d'emetre, així que les ordres
// esperen aquí fins que arriba una trama seva (finestra lliure).
const uint8_t CUA_ORDRES = 6;
uint8_t cuaId[CUA_ORDRES];
uint16_t cuaValor[CUA_ORDRES];
uint8_t cuaRep[CUA_ORDRES];         // Quantes vegades falta enviar l'ordre
uint8_t cuaIni = 0;
uint8_t cuaCnt = 0;
bool joyPendent = false;            // Hi ha un angle de joystick per enviar
uint16_t joyAngle = 90;

const unsigned long SILENCI_FI_PAQUET = 20;    // Si en 20 ms no arriba cap més byte, el paquet del satèl·lit s'ha acabat i podem respondre
const unsigned long SEGURETAT_AIRE = 3500;    // Si fa 3.5 s que ningú parla, l'aire és lliure (ha de ser més que el cicle del satèl·lit, ~1.3 s)
bool finestraPendent = false;                 // El satèl·lit acaba d'emetre: ara escolta
unsigned long ultimaActivitatEnllac = 0;      // Últim cop que s'ha usat l'aire (rebre o enviar)

// --- Recepció del satèl·lit byte a byte ---
uint8_t rxBuf[MAX_LONG_TRAMA];
uint8_t rxPos = 0;
unsigned long ultimByteRX = 0;

// --- Mostres de radar pendents de passar a Python ---
const uint8_t CUA_RADAR = 8;
uint8_t radarCua[CUA_RADAR][2];
uint8_t radarIni = 0;
uint8_t radarCnt = 0;

// --- Controls de temps de leds i buzzer ---
unsigned long previousMillisStatus = 0;
unsigned long previousMillisComunicacio = 0;
unsigned long previousMillisBuzzer = 0;

const long intervalLed = 1000;
const unsigned long timeoutEnllacActiu = 8000;    // El satèl·lit envia un paquet cada ~1.3 s: 8 s sense res = diversos paquets perduts
const unsigned long timeoutEnllacPausa = 20000;   // Si està pausat només envia el heartbeat cada 15 s: 15 s + 5 s de marge
const long intervalBuzzer = 500;

bool ledStatus = false;
bool buzzerActiu = false;
bool calcularMitjana = false;
bool satelitPausat = false;                       // Terra ha demanat Parar

// Variables per al càlcul de temperatura
float temperaturas[10];
float contador = 0;
float media = 0;
float mediamax = 30;
int contadormax = 0;
int i = 0;

// Línia de text que va arribant des de Python
String liniaPython = "";


// Treu el tipus (3 bits alts) del byte 1
uint8_t tipusDe(uint8_t b1) {
   return (b1 & 0b11100000) >> 5;
}

// Reconstrueix la dada A (13 bits) a partir dels bytes 1 i 2
uint16_t dadaADe(uint8_t b1, uint8_t b2) {
   return ((uint16_t)(b1 & 0b00011111) << 8) | b2;
}

// Escriu un byte en hexadecimal sempre amb 2 dígits (per mostrar les trames corruptes)
void imprimeHex(uint8_t b) {
   if (b < 16) Serial.print('0');
   Serial.print(b, HEX);
}

// Envia una trama al satèl·lit amb el mateix format que fa servir ell
void enviaTrama(uint8_t tipus, uint16_t dadaA, uint8_t dadaB) {
   if (dadaA > 8191) dadaA = 8191;
   uint8_t trama[5];
   trama[0] = SYNC;
   trama[1] = ((tipus & 0b00000111) << 5) | ((dadaA >> 8) & 0b00011111);
   trama[2] = dadaA & 0xFF;
   trama[3] = dadaB;
   trama[4] = (trama[1] + trama[2] + trama[3]) & 0xFF;

   Serial.flush();
   mySerial.write(trama, LONG_TRAMA);
}



// Guarda una mostra de radar per passar-la després a Python
void encuaMostra(uint8_t angle, uint8_t mitjosCm) {
   if (radarCnt >= CUA_RADAR) {             // Cua plena: descartem la més antiga
      radarIni = (radarIni + 1) % CUA_RADAR;
      radarCnt--;
   }
   uint8_t pos = (radarIni + radarCnt) % CUA_RADAR;
   radarCua[pos][0] = angle;
   radarCua[pos][1] = mitjosCm;
   radarCnt++;
}

// Passa les mostres a Python d'una en una, sense bloquejar mai el port sèrie
void gestionaMostresPython() {
   if (radarCnt == 0 || Serial.availableForWrite() < 20) return;

   Serial.print("2:");
   Serial.print(radarCua[radarIni][0]);               // Angle
   Serial.print(":");
   Serial.println(radarCua[radarIni][1] / 2.0, 1);    // Distància en cm
   radarIni = (radarIni + 1) % CUA_RADAR;
   radarCnt--;
}

// Posa una ordre a la cua. Les ordres es repeteixen perquè no hi ha confirmació de recepció
void programarOrdre(uint8_t id, uint16_t valor, uint8_t repeticions) {
   if (cuaCnt >= CUA_ORDRES) return;       // Cua plena: descartem l'ordre nova
   uint8_t pos = (cuaIni + cuaCnt) % CUA_ORDRES;
   cuaId[pos] = id;
   cuaValor[pos] = valor;
   cuaRep[pos] = repeticions;
   cuaCnt++;
}

// Envia la següent ordre pendent (primer la cua, després l'angle del joystick)
void enviaSeguentOrdre(unsigned long ara) {
   if (cuaCnt > 0) {
      enviaTrama(TIPUS_ORDRE, cuaValor[cuaIni], cuaId[cuaIni]);
      cuaRep[cuaIni]--;
      if (cuaRep[cuaIni] == 0) {           // Ja s'ha enviat totes les vegades: la treiem
         cuaIni = (cuaIni + 1) % CUA_ORDRES;
         cuaCnt--;
      }
   }
   else if (modoJoystick) {
      enviaTrama(TIPUS_ORDRE, joyAngle, ORD_ANGLE);
      joyPendent = false;
   }
   else {
      // Sense res pendent també responem: quan rep l'ordre, el satèl·lit sap que ja pot
      // tornar a emetre i no espera tota la finestra. Així la latència és igual en els dos modes.
      enviaTrama(TIPUS_ORDRE, 0, ORD_RASTREIG);
   }
   ultimaActivitatEnllac = ara;
}

// Decideix quan es pot enviar al satèl·lit
void gestionaOrdres(unsigned long ara) {
   bool hiHaOrdres = (cuaCnt > 0 || joyPendent);

   // a) El satèl·lit acaba d'emetre i escolta: li responem de seguida que s'acaba el paquet
   if (finestraPendent && ara - ultimByteRX >= SILENCI_FI_PAQUET) {
      finestraPendent = false;
      enviaSeguentOrdre(ara);
   }

   // b) Seguretat: si fa més de 3.5 s que no passa res, enviem directe
   if (hiHaOrdres && (ara - ultimaActivitatEnllac > SEGURETAT_AIRE)) {
      enviaSeguentOrdre(ara);
   }
}


// El satèl·lit ha emès una trama (vàlida o no): obrim la finestra per respondre
void obreFinestra(unsigned long ara) {
   ultimaActivitatEnllac = ara;
   finestraPendent = true;
}

void activaBuzzer(unsigned long ara) {
   tone(buzzerPin, 2000);
   buzzerActiu = true;
   previousMillisBuzzer = ara;
}

// Tracta una trama de 5 bytes que ha arribat del satèl·lit amb el checksum correcte
void tramaValida(uint8_t b1, uint8_t b2, uint8_t b3, unsigned long ara) {
   digitalWrite(ledComunicacioPin, LOW);
   previousMillisComunicacio = ara;

   uint8_t tipus = tipusDe(b1);
   uint16_t datoA = dadaADe(b1, b2);
   uint8_t datoB = b3;

   if (tipus == TIPUS_TEMP_HUM) {
      float t = (datoA / 10.0) - 40.0;
      float h = (float)datoB;
      Serial.print("1:T:");
      Serial.print(t, 1);
      Serial.print(":H:");
      Serial.println(h, 1);

      digitalWrite(ledStatusPin, HIGH);
      ledStatus = true;
      previousMillisStatus = ara;

      // Càlcul de la mitjana a l'estació de Terra
      if (calcularMitjana) {
         temperaturas[i] = t;
         i++;
         if (i == 10) {
            contador = 0;
            for (int d = 0; d < 10; d++) {
               contador += temperaturas[d];
            }

            media = contador / 10.0;
            Serial.print("4:Media:");
            Serial.println(media);

            // Finestra mòbil: descartem la mesura més antiga
            for (int j = 0; j < 9; j++) {
               temperaturas[j] = temperaturas[j + 1];
            }
            i = 9;

            if (media > mediamax) {
               contadormax++;
               if (contadormax >= 3) {
                  Serial.println("Límite temperatura");
                  activaBuzzer(ara);
                  contadormax = 0;
               }
            } else {
               contadormax = 0;
            }
         }
      }
   }
   else if (tipus == TIPUS_LATIDO) {
      Serial.println("3:");
   }
   else if (tipus == TIPUS_MITJANA) {
      float med = (datoA / 10.0) - 40.0;
      Serial.print("4:Media:");
      Serial.println(med, 1);
   }
   else if (tipus == TIPUS_ALARMA) {
      Serial.println("Límite temperatura");
      activaBuzzer(ara);
   }
}

// Reconstrueix la posició orbital (3 enters de 16 bits, en km) i la passa a Python en metres
void passaOrbita() {
   Serial.print("6");
   for (uint8_t k = 2; k < LONG_ORBITA - 1; k += 2) {
      int16_t km = (int16_t)(((uint16_t)rxBuf[k] << 8) | rxBuf[k + 1]);
      Serial.print(":");
      Serial.print(km * 1000L);
   }
   Serial.println();
}

// Longitud que ha de tenir la trama segons el seu byte 1 (tipus + N)
uint8_t longitudTrama(uint8_t b1) {
   uint8_t n = b1 & 0b00011111;
   if (tipusDe(b1) == TIPUS_RADAR && n >= 1 && n <= MAX_MOSTRES) return 3 + 2 * n;
   if (tipusDe(b1) == TIPUS_ORBITA && n == 0) return LONG_ORBITA;
   return LONG_TRAMA;
}

// Si una trama falla, descartem el primer byte i busquem un altre 0xAA dins la resta
void resincronitza() {
   uint8_t total = rxPos;
   uint8_t k = 1;
   while (k < total && rxBuf[k] != SYNC) {
      k++;
   }
   rxPos = 0;
   while (k < total) {                      // Copiem des del 0xAA trobat fins al final
      rxBuf[rxPos] = rxBuf[k];
      rxPos++;
      k++;
   }
}

// Treu "n" bytes del principi del buffer (trama ja tractada)
void consumeix(uint8_t n) {
   for (uint8_t k = n; k < rxPos; k++) rxBuf[k - n] = rxBuf[k];
   rxPos -= n;
   if (rxPos > 0 && rxBuf[0] != SYNC) resincronitza();
}

// Processa UN byte rebut del satèl·lit. Quan la trama és completa comprova el checksum
void processaByteRX(uint8_t b, unsigned long ara) {
   ultimByteRX = ara;
   if (rxPos == 0 && b != SYNC) return;     // Fins que no arriba el 0xAA, ignorem els bytes
   rxBuf[rxPos] = b;
   rxPos++;

   // Bucle: després de resincronitzar, dins el buffer hi pot haver quedat una altra trama sencera
   while (rxPos >= 2 && rxPos >= longitudTrama(rxBuf[1])) {
      uint8_t llarg = longitudTrama(rxBuf[1]);
      obreFinestra(ara);                    // El satèl·lit està emetent, sigui vàlida o no la trama

      uint8_t cs = 0;
      for (uint8_t k = 1; k < llarg - 1; k++) cs += rxBuf[k];

      if (cs == rxBuf[llarg - 1]) {         // A Python només arriben dades vàlides
         if (tipusDe(rxBuf[1]) == TIPUS_RADAR) {
            digitalWrite(ledComunicacioPin, LOW);
            previousMillisComunicacio = ara;
            for (uint8_t k = 2; k < llarg - 1; k += 2) encuaMostra(rxBuf[k], rxBuf[k + 1]);
         } else if (tipusDe(rxBuf[1]) == TIPUS_ORBITA) {
            passaOrbita();
         } else {
            tramaValida(rxBuf[1], rxBuf[2], rxBuf[3], ara);
         }
         consumeix(llarg);
      } else {
         // Avisem a Python amb el principi de la trama corrupta en hexadecimal i ens tornem a sincronitzar
         Serial.print("5:ErrorChecksum:");
         for (uint8_t k = 0; k < llarg && k < 8; k++) {
            if (k > 0) Serial.print('-');
            imprimeHex(rxBuf[k]);
         }
         if (llarg > 8) Serial.print("...");
         Serial.println();
         resincronitza();
      }
   }
}

// Tracta una línia de text que ha arribat de Python
void processaComandaPython(String mensaje) {
   mensaje.trim();
   if (mensaje.length() == 0) return;

   if (mensaje == "Parar") {
      satelitPausat = true;
      programarOrdre(ORD_PARAR, 0, 2);
   }
   else if (mensaje == "Reanudar") {
      satelitPausat = false;
      previousMillisComunicacio = millis();   // El silenci de la pausa no compta com a enllaç perdut
      programarOrdre(ORD_REANUDAR, 0, 2);
   }
   else if (mensaje == "SatelitCalcul") {
      calcularMitjana = false;
      i = 0;
      contadormax = 0;
      programarOrdre(ORD_CALCUL_SATELIT, 0, 2);
   }
   else if (mensaje == "TerraCalcul") {
      calcularMitjana = true;
      i = 0;
      contadormax = 0;
      programarOrdre(ORD_CALCUL_TERRA, 0, 2);
   }
   else if (mensaje == "ErrorOn") {
      programarOrdre(ORD_ERROR_ON, 0, 2);
   }
   else if (mensaje == "ErrorOff") {
      programarOrdre(ORD_ERROR_OFF, 0, 2);
   }
   else if (mensaje.startsWith("LimiteTemperatura:")) {
      mediamax = mensaje.substring(18).toFloat();
      contadormax = 0;
      long decimes = (long)(mediamax * 10.0 + 0.5);
      if (decimes < 0) decimes = 0;
      programarOrdre(ORD_LIMIT, (uint16_t)decimes, 2);
   }
   else if (mensaje.startsWith("Frecuencia:")) {
      long ms = mensaje.substring(11).toInt();
      if (ms < 0) ms = 0;
      programarOrdre(ORD_FREQUENCIA, (uint16_t)(ms / 10), 2);
   }
   else if (mensaje == "ModoRastreo") {
      modoJoystick = false;
      joyPendent = false;
      programarOrdre(ORD_RASTREIG, 0, 2);
   }
   else if (mensaje == "ModoJoystick") {
      modoJoystick = true;
      anguloJoystick = 90;
      joyAngle = 90;
      programarOrdre(ORD_ANGLE, 90, 1);
   }
}

// Llegeix el port sèrie de Python sense esperar: afegeix lletres fins al salt de línia
void llegeixPython() {
   while (Serial.available() > 0) {
      char c = (char)Serial.read();
      if (c == '\n') {
         processaComandaPython(liniaPython);
         liniaPython = "";
      }
      else if (c != '\r' && liniaPython.length() < 40) {
         liniaPython += c;
      }
   }
}

// Llegeix el joystick: prepara el nou angle perquè surti a la propera finestra
void gestionaJoystick(unsigned long ara) {
   if (!modoJoystick) return;

   // Botó: torna a 90 graus (només en el moment de prémer)
   bool estatActualBoto = digitalRead(joyBtnPin);
   if (estatActualBoto == LOW && estatAnteriorBotoJoy == HIGH && (ara - ultimBotoJoy > 200)) {
      anguloJoystick = 90;
      joyAngle = 90;
      joyPendent = true;
      ultimBotoJoy = ara;
   }
   estatAnteriorBotoJoy = estatActualBoto;

   // Cada 100 ms mirem cap on apunta la palanca
   if (ara - ultimLecturaJoy >= 100) {
      ultimLecturaJoy = ara;
      float x = JOY_CENTRE - analogRead(joyXPin);
      float y = JOY_CENTRE - analogRead(joyYPin);
      if (JOY_INVERTIT_X) x = -x;
      if (JOY_INVERTIT_Y) y = -y;

      // Palanca a prop del centre (deixada anar): el servo es queda a l'última posició
      if (sqrt(x * x + y * y) < JOY_RADI_MIN) return;

      int nouAngle = round(atan2(y, x) * 180.0 / PI);
      if (nouAngle < 0) {                          // Apunta avall: el servo no hi arriba, anem a l'extrem més proper
         nouAngle = (x >= 0) ? 0 : 180;
      }

      if (abs(nouAngle - anguloJoystick) >= 2) {   // Ignorem els tremolors d'1 grau
         anguloJoystick = nouAngle;
         joyAngle = anguloJoystick;
         joyPendent = true;
      }
   }
}

void setup() {
   Serial.begin(9600);
   mySerial.begin(9600);

   pinMode(ledStatusPin, OUTPUT);
   pinMode(ledComunicacioPin, OUTPUT);
   pinMode(buzzerPin, OUTPUT);
   pinMode(joyBtnPin, INPUT_PULLUP);

   previousMillisComunicacio = millis();
}

void loop() {
   unsigned long currentTime = millis();

   // 1. RECEPCIÓ DEL SATÈL·LIT (byte a byte, sense esperar)
   while (mySerial.available() > 0) {
      processaByteRX((uint8_t)mySerial.read(), currentTime);
   }
   if (rxPos > 0 && currentTime - ultimByteRX > 500) {
      rxPos = 0;                                   // Trama a mitges des de fa massa: l'abandonem
   }

   // 2. RECEPCIÓ DES DE PYTHON
   llegeixPython();

   // 3. JOYSTICK i ENVIAMENT D'ORDRES AL SATÈL·LIT
   gestionaJoystick(currentTime);
   gestionaOrdres(currentTime);
   gestionaMostresPython();

   // Control de temps per al LED de Status
   if (ledStatus && (currentTime - previousMillisStatus >= intervalLed)) {
      digitalWrite(ledStatusPin, LOW);
      ledStatus = false;
   }

   // Control de temps per al LED de fallo de comunicació
   // (si el satèl·lit està pausat només parla cada 15 s, així que li donem més marge)
   unsigned long timeoutEnllac = satelitPausat ? timeoutEnllacPausa : timeoutEnllacActiu;
   if (currentTime - previousMillisComunicacio >= timeoutEnllac) {
      digitalWrite(ledComunicacioPin, HIGH);
   }

   // Control de temps per al Buzzer
   if (buzzerActiu && (currentTime - previousMillisBuzzer >= intervalBuzzer)) {
      noTone(buzzerPin);
      buzzerActiu = false;
   }
}
