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

// Variables Radar
ServoTimer2Plus servoMotor;
float anguloActual = 0;
float angulo = 1.0;
bool modoRastreo = true; // Controla si fa escombrat o està fix
const long intervalServo = 50;
unsigned long anterior = 0;
unsigned long duracionServo = 0;
unsigned long anteriorEnvioRadar = 0;
const long intervalEnvioRadar = 3000;
float distancia = 0;

// Controls de temps de leds i sensor
unsigned long nextHT = 0;
unsigned long nextTimeoutHT = 0;
unsigned long previousMillis = 0;
unsigned long previousLatido = 0;

unsigned long intervalEnviament = 5000;
const long intervalLed = 1000;
bool esperandoTimeout = false;
bool led = false;
const long latido = 15000;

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

byte calcularChecksum(const String &msg) {
  byte suma = 0; // Este es el numero que solo puede ir de 0 a 255
  for (unsigned int k = 0; k < msg.length(); k++) { // recorre el mensaje
    suma += (byte)msg[k]; // Coge la letra que vale k en msg, la pasa a byte y lo suma a suma
  }
  return suma;
}

void enviarMensaje(String msg) {
  // 1. Es calcula el checksum del missatge ORIGINAL
  byte cs = calcularChecksum(msg);

  // 2. Si la simulació està activa, s'altera el missatge DESPRÉS de calcular el checksum
  if (simularError && msg.length() > 0 && random(3) == 0) {
    int pos = random(msg.length());
    msg.setCharAt(pos, msg[pos] ^ 0x01);
  }

  // 3. Es transmet el missatge (potser alterat) amb el checksum original
  mySerial.print(msg);
  mySerial.print('*');
  if (cs < 16) mySerial.print('0'); // sempre 2 dígits hexadecimals
  mySerial.println(cs, HEX);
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
      if (novaFreq >= 1000) {
        intervalEnviament = novaFreq;
        nextHT = millis() + intervalEnviament;
      }
    }
    // NOU: Control del mode rastreig del radar
    else if (mensaje == "ModoRastreo") {
      modoRastreo = true;
    }
    // NOU: Fixar el radar a un angle concret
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

    // Enviament de dades del radar
    if (millis() - anteriorEnvioRadar >= intervalEnvioRadar) {
      anteriorEnvioRadar = millis();
      enviarMensaje("2:" + String((int)anguloActual) + ":" + String(distancia));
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

        enviarMensaje("1:T:" + String(t) + ":H:" + String(h));

        if (calcularMitjana) {
          temperaturas[i] = t;
          i++;

          if (i == 10) {
            contador = 0;
            for (int d = 0; d < 10; d++) {
              contador += temperaturas[d];
            }

            media = contador / 10.0;
            enviarMensaje("4:Media:" + String(media));

            for (int j = 0; j < 9; j++) {
              temperaturas[j] = temperaturas[j + 1];
            }
            i = 9;

            if (media > mediamax) {
              contadormax++;
              if (contadormax >= 3) {
                enviarMensaje("Límite temperatura");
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

  // Heartbeat
  if (millis() - previousLatido >= latido) {
    previousLatido = millis();
    enviarMensaje("3:");
  }
}
