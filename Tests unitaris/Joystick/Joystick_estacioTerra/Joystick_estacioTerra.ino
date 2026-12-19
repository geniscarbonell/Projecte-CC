const int joyXPin = A0;
const int joyBtnPin = A1;

void setup() {
  Serial.begin(9600);
  pinMode(joyBtnPin, INPUT_PULLUP);
  Serial.println("INICI TEST JOYSTICK");
}

void loop() {
  int x = analogRead(joyXPin);
  int boto = digitalRead(joyBtnPin);

  Serial.print("Eix X (A0): ");
  Serial.print(x);
  Serial.print("  |  Boto (A1): ");
  Serial.println(boto == LOW ? "PREMUT (90 graus)" : "Lliure");

  delay(250);
}
