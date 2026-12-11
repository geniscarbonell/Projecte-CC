#include <SoftwareSerial.h>
#include <ServoTimer2Plus.h> // Evita conflictes d'interrupcions amb SoftwareSerial
#include <DHT.h>

SoftwareSerial mySerial(10, 11);  // RX, TX

// Sensor temperatura i humitat
#define DHTPIN 2
#define DHTTYPE DHT11
DHT dht(DHTPIN, DHTTYPE);

// Pins digitals LEDs
const int ledEnviamentPin = 7;
const int ledErrorPin = 4;

// Pins digitals Radar Ultrasons
const int trigPin = 9;
const int echoPin = 8;
const int servoPin = 12;

// --- CONSTANTS DE FREQÜÈNCIA D'ENVIAMENT (MODIFICABLES) ---
const long intervalEnvioRadar = 250;     // Abans 3000 ms -> Ara cada 250 ms (4 cops/segon)
unsigned long intervalEnviament = 1000;  // Abans 5000 ms -> Ara cada 1000 ms (1 cop/segon)
const unsigned long minIntervalEnviament = 200; // Permet baixar fins a 0.2 s des de Terra
const long intervalServo = 30;           // Escombrat del servo més fluid (abans 50 ms)
const long latido = 15000;               // Heartbeat cada 15 s
// ----------------------------------------------------------

// Variables Radar
ServoTimer2Plus servoMotor;
float anguloActual = 0;
float angulo = 1.0;
bool modoRastreo = true;
unsigned long anterior = 0;
unsigned long duracionServo = 0;
unsigned long anteriorEnvioRadar = 0;
float distancia = 0;

// Controls de temps de leds i sensor
unsigned long nextHT = 0;
unsigned long nextTimeoutHT = 0;
unsigned long previousMillis = 0;
unsigned long previousLatido = 0;

const long intervalLed = 1000;
bool esperandoTimeout = false;
bool led = false;

bool enviarDatos = true;

// Declaracions per a calcular la mitjana
float temperaturas[10];
float contador = 0;
float media = 0;
float mediamax = 30;
int contadormax = 0;
int i = 0;
bool calcularMitjana = false;

bool simularError = false;

// Converteix graus (0-180) a microsegons (750-2250) per ServoTimer2
int grausAPuls(int graus) {
  return map(graus, 0, 180, 750, 2250);
}

// Compacta i envia una trama de 4 bytes (32 bits) en binari
void enviarTramaBinaria(uint8_t tipo, int datoA, uint8_t datoB) {
  uint8_t buffer[4];

  // Limitem el rang de datoA a 13 bits (0 .. 8191)
  uint16_t a = constrain(datoA, 0, 8191);

  // Empaquetament a nivell de bit:
  // Byte 0: [Tipus: 3 bits][Dada A alta: 5 bits]
  // Byte 1: [Dada A baixa: 8 bits]
  // Byte 2: [Dada B: 8 bits]
  // Byte 3: [Checksum: 8 bits]
  buffer[0] = ((tipo & 0b00000111) << 5) | ((a >> 8) & 0b00011111);
  buffer[1] = a & 0xFF;
  buffer[2] = datoB;
  buffer[3] = (buffer[0] + buffer[1] + buffer[2]) & 0xFF;

  // Simulació d'error: inverteix 1 bit aleatori DESPRÉS de calcular el checksum
  if (simularError && random(3) == 0) {
    int bytePos = random(3);
    buffer[bytePos] ^= (1 << random(8));
  }

  // Enviament en cru (binari)
  mySerial.write(buffer, 4);
}

void setup() {
  Serial.begin(9600);
  mySerial.begin(9600);
  dht.begin();
 
  mySerial.setTimeout(500);
  randomSeed(analogRead(A0));
 
  pinMode(ledEnviamentPin, OUTPUT);
  pinMode(ledErrorPin, OUTPUT);

  pinMode(trigPin, OUTPUT);
  pinMode(echoPin, INPUT);
  servoMotor.attach(servoPin);
  servoMotor.write(grausAPuls(0));
}

void loop() {

  // 1. Recepción de órdenes de la estación Tierra
  if (mySerial.available()) {
    String mensaje = mySerial.readStringUntil('\n');
    mensaje.trim();

    if (mensaje == "Parar") {
      enviarDatos = false;
    }
    else if (mensaje == "Reanudar") {
      enviarDatos = true;
    }
    else if (mensaje == "SatelitCalcul") {
      calcularMitjana = true;
      i = 0;
      contadormax = 0;
    }
    else if (mensaje == "TerraCalcul") {
      calcularMitjana = false;
      i = 0;
      contadormax = 0;
    }
    else if (mensaje == "ErrorOn") {
      simularError = true;
    }
    else if (mensaje == "ErrorOff") {
      simularError = false;
    }
    else if (mensaje.startsWith("LimiteTemperatura:")) {
      mediamax = mensaje.substring(18).toFloat();
      contadormax = 0;
    }
    else if (mensaje.startsWith("Frecuencia:")) {
      unsigned long novaFreq = mensaje.substring(11).toInt();
      if (novaFreq >= minIntervalEnviament) {
        intervalEnviament = novaFreq;
        nextHT = millis() + intervalEnviament;
      }
    }
    else if (mensaje == "ModoRastreo") {
      modoRastreo = true;
    }
    else if (mensaje.startsWith("Angulo:")) {
      float nouAngle = mensaje.substring(7).toFloat();
      if (nouAngle >= 0 && nouAngle <= 180) {
        modoRastreo = false;
        anguloActual = nouAngle;
        servoMotor.write(grausAPuls((int)anguloActual));
      }
    }
  }

  // 2. Enviament de dades quan està actiu
  if (enviarDatos == true) {

    // Ultrasons cada 60 ms
    if (millis() - anterior >= 60) {
      anterior = millis();
      digitalWrite(trigPin, LOW);
      delayMicroseconds(2);
      digitalWrite(trigPin, HIGH);
      delayMicroseconds(10);
      digitalWrite(trigPin, LOW);

      distancia = pulseIn(echoPin, HIGH, 15000) * 0.034 / 2;
    }

    // Escombrat continu NOMÉS si modoRastreo és true
    if (modoRastreo && (millis() - duracionServo >= intervalServo)) {
      duracionServo = millis();
      anguloActual = anguloActual + angulo;

      if (anguloActual >= 180) {
        anguloActual = 180;
        angulo = -angulo;
      } else if (anguloActual <= 0) {
        anguloActual = 0;
        angulo = -angulo;
      }
      servoMotor.write(grausAPuls((int)anguloActual));
    }

    // Enviament de dades del radar (Tipus 2: Distància * 10, Angle)
    if (millis() - anteriorEnvioRadar >= intervalEnvioRadar) {
      anteriorEnvioRadar = millis();
      enviarTramaBinaria(2, (int)(distancia * 10), (uint8_t)anguloActual);
    }

    // Temperatura i humitat
    if (millis() >= nextHT) {
      nextHT = millis() + intervalEnviament;

      float h = dht.readHumidity();
      float t = dht.readTemperature();

      if (isnan(h) || isnan(t)) {
        if (!esperandoTimeout) {
          esperandoTimeout = true;
          nextTimeoutHT = millis() + 5000;
        }
      } else {
        esperandoTimeout = false;
        led = true;

        digitalWrite(ledErrorPin, LOW);
        digitalWrite(ledEnviamentPin, HIGH);
        previousMillis = millis();

        // Tipus 1: Temp amb offset +40°C i 2 decimals, Humitat entera
        enviarTramaBinaria(1, (int)((t + 40.0) * 100), (uint8_t)h);

        if (calcularMitjana) {
          temperaturas[i] = t;
          i++;

          if (i == 10) {
            contador = 0;
            for (int d = 0; d < 10; d++) {
              contador += temperaturas[d];
            }

            media = contador / 10.0;
            // Tipus 4: Mitjana amb offset +40°C i 2 decimals
            enviarTramaBinaria(4, (int)((media + 40.0) * 100), 0);

            for (int j = 0; j < 9; j++) {
              temperaturas[j] = temperaturas[j + 1];
            }
            i = 9;

            if (media > mediamax) {
              contadormax++;
              if (contadormax >= 3) {
                // Tipus 5: Alarma de temperatura
                enviarTramaBinaria(5, 0, 0);
                contadormax = 0;
              }
            } else {
              contadormax = 0;
            }
          }
        }
      }
    }

    if (esperandoTimeout && (millis() >= nextTimeoutHT)) {
      digitalWrite(ledErrorPin, HIGH);
    }
  }

  if (led && (millis() - previousMillis >= intervalLed)) {
    digitalWrite(ledEnviamentPin, LOW);
    led = false;
  }

  // Heartbeat (Tipus 3)
  if (millis() - previousLatido >= latido) {
    previousLatido = millis();
    enviarTramaBinaria(3, 0, 0);
  }
}
