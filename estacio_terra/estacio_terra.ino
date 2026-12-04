#include <SoftwareSerial.h>
SoftwareSerial mySerial(10, 11); // RX, TX

// Pins digitals  
const int ledStatusPin = 6;
const int ledComunicacioPin = 4;
const int buzzerPin = 8;

// Controls de temps de leds i buzzer
unsigned long previousMillisStatus = 0;
unsigned long previousMillisComunicacio = 0; 
unsigned long previousMillisBuzzer = 0;

const long intervalLed = 1000; 
const long intervalLedComunicacio = 7000; 
const long intervalBuzzer = 500; 

bool ledStatus = false;
bool buzzerActiu = false;
bool calcularMitjana = false;

// --- VARIABLES I CONSTANTS DEL SIMULADOR ORBITAL ---
const double G = 6.67430e-11; // Constant gravitacional (m^3 kg^-1 s^-2)
const double M = 5.97219e24; // Massa de la Terra (kg)
const double R_EARTH = 6371000; // Radi de la Terra (metres)
const double ALTITUDE = 400000; // Altitud del satèl·lit sobre la superfície (metres)
const double EARTH_ROTATION_RATE = 7.2921159e-5; // Velocitat de rotació de la Terra (rad/s)
const unsigned long MILLIS_BETWEEN_UPDATES = 1000; // Temps entre actualitzacions (ms)
const double TIME_COMPRESSION = 90.0; // Factor de compressió de temps (90x)

unsigned long nextUpdate; // Temps en ms per a la següent actualització orbital
double real_orbital_period; // Període orbital real (segons)
double r; // Distància total des del centre de la Terra al satèl·lit (metres)
// ----------------------------------------------------

// Variables per al càlcul de temperatura
float temperaturas[10];
float contador = 0;
float media = 0;
float mediamax = 30;
int contadormax = 0;
int i = 0;

byte calcularChecksum(const String &msg) {
   byte suma = 0;
   for (unsigned int k = 0; k < msg.length(); k++) {
      suma += (byte)msg[k];
   }
   return suma;
}

bool verificarChecksum(String &data) {
   int pos = data.lastIndexOf('*');
   if (pos == -1 || (unsigned int)data.length() != (unsigned int)pos + 3) 
      return false;

   char c1 = data.charAt(pos + 1);
   char c2 = data.charAt(pos + 2);
   if (!isxdigit(c1) || !isxdigit(c2)) 
      return false;

   byte rebut = (byte)strtol(data.substring(pos + 1).c_str(), NULL, 16);
   String cos = data.substring(0, pos);

   if (calcularChecksum(cos) != rebut) 
      return false;

   data = cos;
   return true;
}

void simulate_orbit(unsigned long currentMillis, double inclination, int ecef) {
   double time = (currentMillis / 1000.0) * TIME_COMPRESSION;
   double angle = 2 * PI * (time / real_orbital_period);
   double x = r * cos(angle);
   double y = r * sin(angle) * cos(inclination);
   double z = r * sin(angle) * sin(inclination);

   if (ecef) {
      double theta = EARTH_ROTATION_RATE * time;
      double x_ecef = x * cos(theta) - y * sin(theta);
      double y_ecef = x * sin(theta) + y * cos(theta);
      x = x_ecef;
      y = y_ecef;
   }

   // Format curt per no saturar el port sèrie ni bloquejar SoftwareSerial
   Serial.print("6:");
   Serial.print(x, 0);
   Serial.print(":");
   Serial.print(y, 0);
   Serial.print(":");
   Serial.println(z, 0);
}


void setup() {
   Serial.begin(9600);
   mySerial.begin(9600);
   
   mySerial.setTimeout(50);
   Serial.setTimeout(50);
   
   pinMode(ledStatusPin, OUTPUT);
   pinMode(ledComunicacioPin, OUTPUT);
   pinMode(buzzerPin, OUTPUT);

   previousMillisComunicacio = millis();

   // Inicialització del simulador orbital
   nextUpdate = MILLIS_BETWEEN_UPDATES;
   r = R_EARTH + ALTITUDE;
   real_orbital_period = 2 * PI * sqrt(pow(r, 3) / (G * M));
}

void loop() {
   unsigned long currentTime = millis();

   // 1. RECEPCIÓ DEL SATÈL·LIT
   if (mySerial.available()) {
      String data = mySerial.readStringUntil('\n'); 
      data.trim(); 

      if (data.length() > 0) {
         if (verificarChecksum(data)) {
            Serial.println(data);   // A Python només arriben missatges vàlids
            digitalWrite(ledComunicacioPin, LOW);
            previousMillisComunicacio = currentTime;
         } else {
            Serial.print("5:ErrorChecksum:");
            Serial.println(data);
            data = "";
         }
      }

      // Led status i càlcul de mitjana local
      if (data.startsWith("1:")) {
         digitalWrite(ledStatusPin, HIGH);
         ledStatus = true;
         previousMillisStatus = currentTime; 

         if (calcularMitjana == true) {
            int inici = data.indexOf(":T:");
            if (inici != -1) {
               inici += 3;
               int fi = data.indexOf(":", inici);
               if (fi != -1) {
                  temperaturas[i] = data.substring(inici, fi).toFloat();
                  i++;

                  if (i == 10) {
                     contador = 0;
                     for (int d = 0; d < 10; d++) {
                        contador += temperaturas[d]; 
                     }
                     
                     media = contador / 10.0;
                     Serial.print("4:Media:");
                     Serial.println(media);

                     for (int j = 0; j < 9; j++) {
                        temperaturas[j] = temperaturas[j + 1];
                     }
                     i = 9;

                     if (media > mediamax) {
                        contadormax++;
                        if (contadormax >= 3) {
                           Serial.println("Límite temperatura");
                           tone(buzzerPin, 2000);
                           buzzerActiu = true;
                           previousMillisBuzzer = currentTime;
                           contadormax = 0;
                        }
                     } else {
                        contadormax = 0;
                     }
                  }
               }
            }
         }
      }

      // Heartbeat
      if (data.startsWith("3:")) {
         digitalWrite(ledComunicacioPin, LOW);
         previousMillisComunicacio = currentTime; 
      } 

      // Alarma rebuda des del satèl·lit
      if (data == "Límite temperatura") {
         tone(buzzerPin, 2000);
         buzzerActiu = true;
         previousMillisBuzzer = currentTime;
      }
   }

   // Control de temps per al LED de Status 
   if (ledStatus && (currentTime - previousMillisStatus >= intervalLed)) {
      digitalWrite(ledStatusPin, LOW);
      ledStatus = false;
   }

   // Control de temps per al LED de fallo de comunicació 
   if (currentTime - previousMillisComunicacio >= intervalLedComunicacio) {
      digitalWrite(ledComunicacioPin, HIGH);
   }

   // Control de temps per al Buzzer 
   if (buzzerActiu && (currentTime - previousMillisBuzzer >= intervalBuzzer)) {
      noTone(buzzerPin);
      buzzerActiu = false;
   }

   // 2. RECEPCIÓ DES DE PYTHON
   if (Serial.available()) {
      String mensaje = Serial.readStringUntil('\n'); 
      mensaje.trim();
      
      if (mensaje.length() > 0) {
         mySerial.println(mensaje);

         if (mensaje == "TerraCalcul") {
            calcularMitjana = true;
            i = 0;
            contadormax = 0;
         }
         else if (mensaje.startsWith("LimiteTemperatura:")) {
            mediamax = mensaje.substring(18).toFloat();
            contadormax = 0;
         }
         else if (mensaje == "SatelitCalcul") {
            calcularMitjana = false;
            contadormax = 0;
         }
      }
   }

   // 3. SIMULADOR ORBITAL
   if (currentTime >= nextUpdate) {
      simulate_orbit(currentTime, 0, 0);
      nextUpdate = currentTime + MILLIS_BETWEEN_UPDATES;
   }
}
