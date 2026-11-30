#include <WiFi.h>
#include <BLEDevice.h>
#include <BLEUtils.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>
#include "config.h"

// MQTT 3.1.1 over TCP; intended for a trusted local network only.
WiFiClient mqtt;
BLEScan* scanner;
String baseTopic;
unsigned long lastSeen = 0, lastPublish = 0, lastAttempt = 0, lastPing = 0;
bool phonePresent = false, everSeen = false, pingPending = false;
int lastRssi = 0;
uint32_t observationId = 0;
portMUX_TYPE measurementLock = portMUX_INITIALIZER_UNLOCKED;

// MQTT packets in this sketch are deliberately limited to 512 bytes.
bool sendPacket(uint8_t type, const uint8_t* data, size_t length) {
  if (!mqtt.connected() || length > 512) return false;
  uint8_t header[3] = {type, (uint8_t)(length % 128), 0};
  size_t headerLen = 2;
  if (length >= 128) { header[1] |= 0x80; header[2] = length / 128; headerLen = 3; }
  return mqtt.write(header, headerLen) == headerLen && (length == 0 || mqtt.write(data, length) == length);
}
bool addString(uint8_t* buffer, size_t& pos, size_t capacity, const String& value) {
  size_t len = value.length();
  if (len > 65535 || pos + 2 + len > capacity) return false;
  buffer[pos++] = len >> 8; buffer[pos++] = len & 255;
  memcpy(buffer + pos, value.c_str(), len); pos += len;
  return true;
}
bool publish(const String& topic, const String& payload, bool retain = false) {
  uint8_t buf[512]; size_t n = 0;
  if (!addString(buf, n, sizeof(buf), topic) || n + payload.length() > sizeof(buf)) return false;
  memcpy(buf + n, payload.c_str(), payload.length()); n += payload.length();
  return sendPacket(retain ? 0x31 : 0x30, buf, n);
}

bool connectBroker() {
  mqtt.stop();
  Serial.printf("MQTT: verbinde mit %s:%u (ESP-IP: ", MQTT_HOST, (unsigned)MQTT_PORT);
  Serial.print(WiFi.localIP()); Serial.println(")");
  if (!mqtt.connect(MQTT_HOST, MQTT_PORT, 2000)) {
    Serial.println("MQTT: TCP-Verbindung zum Broker fehlgeschlagen");
    return false;
  }
  mqtt.setTimeout(2000); // Stream read timeout is in milliseconds.
  uint8_t buf[512]; size_t n = 0;
  if (!addString(buf, n, sizeof(buf), "MQTT")) return false;
  buf[n++] = 4; buf[n++] = 0xE6; // clean session, credentials, retained QoS-0 will
  buf[n++] = 0; buf[n++] = 30;
  if (!addString(buf, n, sizeof(buf), String("localization-") + DEVICE_NAME) ||
      !addString(buf, n, sizeof(buf), baseTopic + "/status") ||
      !addString(buf, n, sizeof(buf), "offline") ||
      !addString(buf, n, sizeof(buf), MQTT_USER) ||
      !addString(buf, n, sizeof(buf), MQTT_PASSWORD) || !sendPacket(0x10, buf, n)) {
    Serial.println("MQTT: CONNECT konnte nicht aufgebaut oder gesendet werden");
    mqtt.stop(); return false;
  }
  uint8_t response[4];
  size_t received = mqtt.readBytes(response, sizeof(response));
  if (received != sizeof(response)) {
    Serial.printf("MQTT: keine vollstaendige Broker-Antwort (%u/4 Bytes)\n", (unsigned)received);
    mqtt.stop(); return false;
  }
  if (response[0] != 0x20 || response[1] != 2 || response[2] != 0 || response[3] != 0) {
    Serial.printf("MQTT: CONNACK %02x %02x %02x %02x (Code 4: Zugangsdaten, 5: nicht autorisiert)\n",
                  response[0], response[1], response[2], response[3]);
    mqtt.stop(); return false;
  }
  pingPending = false; lastPing = millis();
  if (!publish(baseTopic + "/status", "online", true) ||
      !publish(baseTopic + "/init", "{\"event\":\"connected\"}")) {
    Serial.println("MQTT: Status oder Init konnte nicht gesendet werden");
    mqtt.stop(); return false;
  }
  Serial.println("MQTT verbunden; Init gesendet");
  // Short confirmation on every successful broker connection.
  if (LED_PIN >= 0) {
    for (int i = 0; i < 3; ++i) {
      digitalWrite(LED_PIN, LED_ON_LEVEL); delay(100);
      digitalWrite(LED_PIN, !LED_ON_LEVEL); delay(100);
    }
  }
  return true;
}

class MyCallbacks : public BLEAdvertisedDeviceCallbacks {
  void onResult(BLEAdvertisedDevice device) override {
    if (!device.haveManufacturerData()) return;
    auto data = device.getManufacturerData();
    if (data.length() < 25) return;
    const uint8_t* raw = (const uint8_t*)data.c_str();
    if (raw[0] != 0x4c || raw[1] != 0 || raw[2] != 2 || raw[3] != 0x15) return;
    char uuid[37];
    snprintf(uuid, sizeof(uuid), "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",
      raw[4], raw[5], raw[6], raw[7], raw[8], raw[9], raw[10], raw[11],
      raw[12], raw[13], raw[14], raw[15], raw[16], raw[17], raw[18], raw[19]);
    if (String(TARGET_UUID).equalsIgnoreCase(uuid)) {
      portENTER_CRITICAL(&measurementLock);
      lastSeen = millis(); lastRssi = device.getRSSI(); everSeen = true; ++observationId;
      portEXIT_CRITICAL(&measurementLock);
    }
  }
};

void setup() {
  Serial.begin(115200);
  if (LED_PIN >= 0) { pinMode(LED_PIN, OUTPUT); digitalWrite(LED_PIN, !LED_ON_LEVEL); }
  baseTopic = String("localization/") + DEVICE_NAME;
  WiFi.mode(WIFI_STA); WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  BLEDevice::init("");
  scanner = BLEDevice::getScan();
  scanner->setAdvertisedDeviceCallbacks(new MyCallbacks(), true);
  scanner->setActiveScan(false); scanner->setInterval(100); scanner->setWindow(99);
  Serial.println("BLE gestartet; verbinde WLAN und MQTT");
}

void loop() {
  unsigned long now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    if (mqtt.connected()) mqtt.stop();
    if (now - lastAttempt >= 5000) { lastAttempt = now; WiFi.reconnect(); }
  } else if (!mqtt.connected() && now - lastAttempt >= 5000) {
    lastAttempt = now;
    if (!connectBroker()) { Serial.println("MQTT-Verbindung fehlgeschlagen"); mqtt.stop(); }
    else lastPublish = millis() - 5000;
  }

  // Handle PINGRESP. No subscriptions are used, so no other packets are expected.
  if (mqtt.connected()) {
    while (mqtt.available() >= 2) {
      int first = mqtt.read(), second = mqtt.read();
      if (first == 0xd0 && second == 0) pingPending = false;
      else { mqtt.stop(); break; }
    }
    now = millis();
    if (pingPending && now - lastPing >= 10000) mqtt.stop();
    else if (!pingPending && now - lastPing >= 15000) {
      if (sendPacket(0xc0, nullptr, 0)) { pingPending = true; lastPing = now; }
      else mqtt.stop();
    }
  }

  scanner->start(1, false);
  scanner->clearResults();
  now = millis();
  unsigned long seen; int rssi; bool seenOnce; uint32_t sampleId;
  portENTER_CRITICAL(&measurementLock);
  seen = lastSeen; rssi = lastRssi; seenOnce = everSeen; sampleId = observationId;
  portEXIT_CRITICAL(&measurementLock);
  bool present = seenOnce && now - seen < 30000;
  if (present != phonePresent) {
    phonePresent = present;
    Serial.println(present ? "Handy erkannt" : "Handy nicht mehr erkannt");
    lastPublish = now - 5000;
  }
  // Solid LED = phone present; off = absent. Broker confirmation blinks separately.
  if (LED_PIN >= 0) digitalWrite(LED_PIN, present ? LED_ON_LEVEL : !LED_ON_LEVEL);
  if (mqtt.connected() && now - lastPublish >= 5000) {
    String payload = String("{\"phone_present\":") + (present ? "true" : "false") +
      ",\"rssi\":" + (present ? String(rssi) : String("null")) +
      ",\"sample_age_ms\":" + (present ? String(now - seen) : String("null")) +
      ",\"sample_id\":" + (present ? String(sampleId) : String("null")) + "}";
    if (publish(baseTopic + "/measurement", payload)) {
      Serial.println(baseTopic + "/measurement " + payload); lastPublish = now;
    } else mqtt.stop();
  }
}
