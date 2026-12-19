#include <Servo.h>

Servo servoTest;
const int servoPin = 3;

void setup() {
  Serial.begin(9600);
  servoTest.attach(servoPin);
  Serial.println("INICI TEST SERVO");
}

void loop() {
  Serial.println("Posicio: 0 graus");
  servoTest.write(0);
  delay(1500);

  Serial.println("Posicio: 90 graus");
  servoTest.write(90);
  delay(1500);

  Serial.println("Posicio: 180 graus");
  servoTest.write(180);
  delay(1500);

  Serial.println("Posicio: 90 graus");
  servoTest.write(90);
  delay(1500);
}
