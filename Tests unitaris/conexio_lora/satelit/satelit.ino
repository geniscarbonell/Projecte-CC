#include <SoftwareSerial.h>

SoftwareSerial lora(10, 11); // RX = 10, TX = 11
const int ledPin = 13;       // LED integrat a la placa Arduino

void setup() {
  Serial.begin(9600);
  lora.begin(9600);
  pinMode(ledPin, OUTPUT);
  Serial.println("[SATELIT] Llest. Esperant 'PING' de Terra...");
}

void loop() {
  if (lora.available() > 0) {
    char c = lora.read();
    Serial.print("[SATELIT] Rebut: ");
    Serial.println(c);

    if (c == 'A') {
      // Encenem el LED 200 ms per confirmar visualment que ha rebut
      digitalWrite(ledPin, HIGH);
      delay(100); // Pausa perquè el LoRa passi de RX a TX
      lora.write('B');
      Serial.println("[SATELIT] Resposta 'B' (PONG) enviada!");
      delay(100);
      digitalWrite(ledPin, LOW);
    }
  }
}
