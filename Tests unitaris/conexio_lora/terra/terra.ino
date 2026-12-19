#include <SoftwareSerial.h>

// CANVIA EL 11 PER 8 SI HAS MOGUT EL CABLE AL PIN 8
SoftwareSerial lora(10, 11); // RX = 10, TX = 11

unsigned long ultimPing = 0;
bool respostaRebuda = false;

void setup() {
  Serial.begin(9600);
  lora.begin(9600);
  Serial.println("[TERRA] Iniciant test bidireccional...");
}

void loop() {
  // 1. Cada 2 segons enviem un PING ('A')
  if (millis() - ultimPing >= 2000) {
    if (!respostaRebuda && ultimPing > 0) {
      Serial.println("  -> FALLADA: No ha arribat PONG del satelit.");
    }
    ultimPing = millis();
    respostaRebuda = false;
    
    lora.write('A');
    Serial.println("[TERRA] PING ('A') enviat...");
  }

  // 2. Escoltem la resposta del Satel·lit
  if (lora.available() > 0) {
    char c = lora.read();
    if (c == 'B') {
      respostaRebuda = true;
      Serial.println("  -> EXIT! PONG ('B') rebut! Comunicacio BIDIRECCIONAL OK.");
    } else {
      Serial.print("  -> Rebut byte inesperat: ");
      Serial.println(c, HEX);
    }
  }
}
