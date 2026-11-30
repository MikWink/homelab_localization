#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient_iiot.h>
#include "Zigbee.h"

// ==========================================
// WiFi configuration
// ==========================================

const char* WIFI_SSID = "Vodafone-75FC";
const char* WIFI_PASSWORD = "RqHk2fd9ybTLcZhX";

// ==========================================
// MQTT configuration
// ==========================================

const char* MQTT_SERVER = "192.168.1.69";
const uint16_t MQTT_PORT = 1883;

const char* MQTT_USER = "miwi";
const char* MQTT_PASSWORD = "ax0074reH";

const char* MQTT_CLIENT_ID = "esp-zigbee-gateway";

const char* TOPIC_COMMAND = "zigbee/steckdose/set";
const char* TOPIC_STATE = "zigbee/steckdose/state";
const char* TOPIC_STATUS = "zigbee/steckdose/status";

const char* TOPIC_DISCOVERY =
    "homeassistant/switch/sonoff_s60/config";

// ==========================================
// Zigbee configuration
// ==========================================

#define SWITCH_ENDPOINT 5

ZigbeeSwitch zbSwitch(SWITCH_ENDPOINT);

// ==========================================
// Global variables
// ==========================================

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

unsigned long lastMQTTAttempt = 0;
unsigned long lastWiFiCheck = 0;

bool previouslyBound = false;

// ==========================================
// WiFi initialization
// ==========================================

bool initializeWiFi() {

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(false);
  WiFi.disconnect();

  delay(1000);

  Serial.println("[WIFI] Scanning networks...");

  int n = WiFi.scanNetworks();

  Serial.printf("[WIFI] Networks found: %d\n", n);

  for (int i = 0; i < n; i++) {

    Serial.printf(
      "%2d | %-32s | RSSI: %4d dBm | Channel: %d\n",
      i + 1,
      WiFi.SSID(i).c_str(),
      WiFi.RSSI(i),
      WiFi.channel(i)
    );
  }

  WiFi.scanDelete();

  Serial.printf(
    "\n[WIFI] Connecting to %s\n",
    WIFI_SSID
  );

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  unsigned long start = millis();

  while (WiFi.status() != WL_CONNECTED &&
         millis() - start < 30000) {

    delay(500);
    Serial.print(".");
  }

  Serial.println();

  if (WiFi.status() != WL_CONNECTED) {

    Serial.println("[WIFI] Connection FAILED");

    Serial.printf(
      "[WIFI] Status: %d\n",
      WiFi.status()
    );

    return false;
  }

  Serial.println("[WIFI] Connected");

  Serial.print("[WIFI] IP address: ");
  Serial.println(WiFi.localIP());

  Serial.printf(
    "[WIFI] Channel: %d\n",
    WiFi.channel()
  );

  Serial.printf(
    "[WIFI] RSSI: %d dBm\n",
    WiFi.RSSI()
  );

  // Enable modem sleep for coexistence
  WiFi.setSleep(true);

  Serial.println("[WIFI] Modem sleep enabled");

  delay(2000);

  return true;
}

// ==========================================
// WiFi event logging
// ==========================================

void registerWiFiEvents() {

  WiFi.onEvent([](WiFiEvent_t event,
                  WiFiEventInfo_t info) {

    switch (event) {

      case ARDUINO_EVENT_WIFI_STA_CONNECTED:

        Serial.println("[WIFI EVENT] Connected to AP");
        break;

      case ARDUINO_EVENT_WIFI_STA_GOT_IP:

        Serial.print("[WIFI EVENT] IP: ");
        Serial.println(WiFi.localIP());
        break;

      case ARDUINO_EVENT_WIFI_STA_DISCONNECTED:

        Serial.printf(
          "[WIFI EVENT] Disconnected. Reason: %d\n",
          info.wifi_sta_disconnected.reason
        );

        break;

      default:
        break;
    }
  });
}

// ==========================================
// Zigbee initialization
// ==========================================

bool initializeZigbee() {

  zbSwitch.setManufacturerAndModel(
    "ESP32",
    "MQTT Zigbee Gateway"
  );

  // Only allow one bound Zigbee device
  zbSwitch.allowMultipleBinding(false);

  Zigbee.addEndpoint(&zbSwitch);

  Serial.println("[ZIGBEE] Starting coordinator");

  if (!Zigbee.begin(ZIGBEE_COORDINATOR)) {

    Serial.println("[ZIGBEE] Startup FAILED");

    return false;
  }

  Serial.println("[ZIGBEE] Coordinator started");

  delay(2000);

  Serial.printf(
    "[WIFI] After Zigbee startup: %s\n",
    WiFi.status() == WL_CONNECTED
      ? "Connected"
      : "Disconnected"
  );

  return true;
}

// ==========================================
// Home Assistant MQTT discovery
// ==========================================

void publishDiscovery() {

  const char* discovery = R"json(
  {
    "name": "Steckdose Wohnzimmer",
    "unique_id": "esp_zigbee_sonoff_s60",
    "command_topic": "zigbee/steckdose/set",
    "availability_topic": "zigbee/steckdose/status",
    "payload_on": "ON",
    "payload_off": "OFF",
    "payload_available": "online",
    "payload_not_available": "offline",
    "optimistic": true,
    "retain": false,
    "device": {
      "identifiers": ["esp_zigbee_sonoff_s60"],
      "name": "Sonoff S60 Zigbee",
      "manufacturer": "SONOFF",
      "model": "S60ZBTPF"
    }
  }
  )json";

  if (mqtt.publish(
        TOPIC_DISCOVERY,
        discovery,
        true
      )) {

    Serial.println("[MQTT] Discovery published");

  } else {

    Serial.println("[MQTT] Discovery publish FAILED");
  }
}

// ==========================================
// Zigbee outlet control
// ==========================================

void controlOutlet(bool turnOn) {

  if (!zbSwitch.bound()) {

    Serial.println("[ZIGBEE] No outlet paired!");

    return;
  }

  if (turnOn) {

    zbSwitch.lightOn();

    Serial.println("[ZIGBEE] ON command sent");

    if (mqtt.connected()) {

      mqtt.publish(TOPIC_STATE, "ON", true);
    }

  } else {

    zbSwitch.lightOff();

    Serial.println("[ZIGBEE] OFF command sent");

    if (mqtt.connected()) {

      mqtt.publish(TOPIC_STATE, "OFF", true);
    }
  }
}

// ==========================================
// Incoming MQTT messages
// ==========================================

void mqttCallback(
  char* topic,
  byte* payload,
  unsigned int length
) {

  String message;

  for (unsigned int i = 0; i < length; i++) {

    message += (char)payload[i];
  }

  message.trim();

  Serial.printf(
    "[MQTT] Received %s: %s\n",
    topic,
    message.c_str()
  );

  if (String(topic) == TOPIC_COMMAND) {

    if (message == "ON") {

      controlOutlet(true);

    } else if (message == "OFF") {

      controlOutlet(false);

    } else {

      Serial.println("[MQTT] Unknown command");
    }
  }
}

// ==========================================
// MQTT initialization
// ==========================================

void initializeMQTT() {

  mqtt.setServer(MQTT_SERVER, MQTT_PORT);
  mqtt.setCallback(mqttCallback);
  mqtt.setBufferSize(2048);
  mqtt.setKeepAlive(30);
  mqtt.setSocketTimeout(3);

  Serial.printf(
    "[MQTT] Broker: %s:%d\n",
    MQTT_SERVER,
    MQTT_PORT
  );
}

// ==========================================
// MQTT connection and reconnection
// ==========================================

void connectMQTT() {

  if (mqtt.connected()) {
    return;
  }

  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  if (millis() - lastMQTTAttempt < 5000) {
    return;
  }

  lastMQTTAttempt = millis();

  Serial.println("[MQTT] Connecting...");

  bool connected;

  // MQTT authentication
  if (strlen(MQTT_USER) > 0) {

    connected = mqtt.connect(
      MQTT_CLIENT_ID,
      MQTT_USER,
      MQTT_PASSWORD,
      TOPIC_STATUS,
      1,
      true,
      "offline"
    );

  } else {

    connected = mqtt.connect(
      MQTT_CLIENT_ID,
      TOPIC_STATUS,
      1,
      true,
      "offline"
    );
  }

  if (connected) {

    Serial.println("[MQTT] Connected");

    mqtt.subscribe(TOPIC_COMMAND);

    Serial.printf(
      "[MQTT] Subscribed to %s\n",
      TOPIC_COMMAND
    );

    publishDiscovery();

    mqtt.publish(
      TOPIC_STATUS,
      zbSwitch.bound() ? "online" : "offline",
      true
    );

  } else {

    Serial.printf(
      "[MQTT] Connection FAILED. State: %d\n",
      mqtt.state()
    );
  }
}

// ==========================================
// Monitor WiFi connection
// ==========================================

void monitorWiFi() {

  if (millis() - lastWiFiCheck < 5000) {
    return;
  }

  lastWiFiCheck = millis();

  if (WiFi.status() == WL_CONNECTED) {

    Serial.printf(
      "[WIFI] Connected | RSSI: %d dBm | Channel: %d\n",
      WiFi.RSSI(),
      WiFi.channel()
    );

  } else {

    Serial.printf(
      "[WIFI] Disconnected | Status: %d\n",
      WiFi.status()
    );
  }
}

// ==========================================
// Monitor Zigbee binding
// ==========================================

void monitorZigbee() {

  bool currentlyBound = zbSwitch.bound();

  if (currentlyBound == previouslyBound) {
    return;
  }

  previouslyBound = currentlyBound;

  if (currentlyBound) {

    Serial.println("[ZIGBEE] Device bound!");

    if (mqtt.connected()) {

      mqtt.publish(TOPIC_STATUS, "online", true);
    }

  } else {

    Serial.println("[ZIGBEE] No bound device");

    if (mqtt.connected()) {

      mqtt.publish(TOPIC_STATUS, "offline", true);
    }
  }
}

// ==========================================
// Open Zigbee network for pairing
// ==========================================

void openPairing() {

  Serial.println("[ZIGBEE] Pairing enabled");
  Serial.println("[ZIGBEE] Window: 180 seconds");

  Zigbee.openNetwork(180);
}

// ==========================================
// Print system status
// ==========================================

void printStatus() {

  Serial.println();
  Serial.println("========== SYSTEM STATUS ==========");

  Serial.printf(
    "WiFi: %s\n",
    WiFi.status() == WL_CONNECTED
      ? "Connected"
      : "Disconnected"
  );

  if (WiFi.status() == WL_CONNECTED) {

    Serial.print("IP address: ");
    Serial.println(WiFi.localIP());

    Serial.printf(
      "WiFi RSSI: %d dBm\n",
      WiFi.RSSI()
    );

    Serial.printf(
      "WiFi channel: %d\n",
      WiFi.channel()
    );
  }

  Serial.printf(
    "MQTT: %s\n",
    mqtt.connected()
      ? "Connected"
      : "Disconnected"
  );

  Serial.printf(
    "Zigbee outlet: %s\n",
    zbSwitch.bound()
      ? "Bound"
      : "Not bound"
  );

  Serial.printf(
    "Free heap: %lu bytes\n",
    (unsigned long)ESP.getFreeHeap()
  );

  Serial.println("===================================");
}

// ==========================================
// Print available serial commands
// ==========================================

void printHelp() {

  Serial.println();
  Serial.println("Available commands:");
  Serial.println("pair   - Start Zigbee pairing");
  Serial.println("on     - Switch outlet on");
  Serial.println("off    - Switch outlet off");
  Serial.println("status - Show gateway status");
  Serial.println("wifi   - Retry WiFi connection");
  Serial.println("reboot - Restart ESP32");
  Serial.println("reset  - Factory reset Zigbee");
  Serial.println("help   - Show commands");
  Serial.println();
}

// ==========================================
// Serial command interface
// ==========================================

void handleSerial() {

  if (!Serial.available()) {
    return;
  }

  String command = Serial.readStringUntil('\n');

  command.trim();
  command.toLowerCase();

  if (command.length() == 0) {

    return;

  } else if (command == "pair") {

    openPairing();

  } else if (command == "on") {

    controlOutlet(true);

  } else if (command == "off") {

    controlOutlet(false);

  } else if (command == "status") {

    printStatus();

  } else if (command == "wifi") {

    if (WiFi.status() == WL_CONNECTED) {

      Serial.println("[WIFI] Already connected");

    } else {

      Serial.println("[WIFI] Manual connection retry");

      WiFi.reconnect();
    }

  } else if (command == "reboot") {

    Serial.println("[SYSTEM] Restarting");

    delay(500);

    ESP.restart();

  } else if (command == "reset") {

    Serial.println("[ZIGBEE] Factory reset");

    if (mqtt.connected()) {

      mqtt.publish(TOPIC_STATUS, "offline", true);
    }

    delay(500);

    Zigbee.factoryReset();

  } else {

    printHelp();
  }
}


void testTCP() {
  WiFiClient testClient;

  Serial.println("[TCP] Testing broker connection...");

  Serial.print("[TCP] Local IP: ");
  Serial.println(WiFi.localIP());

  Serial.print("[TCP] Gateway: ");
  Serial.println(WiFi.gatewayIP());

  unsigned long start = millis();

  if (testClient.connect(IPAddress(192, 168, 1, 69),
                         1883, 5000)) {

    Serial.printf("[TCP] SUCCESS after %lu ms\n",
                  millis() - start);

    testClient.stop();

  } else {

    Serial.printf("[TCP] FAILED after %lu ms\n",
                  millis() - start);
  }
}


// ==========================================
// Setup
// ==========================================

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(100);
  delay(2000);

  Serial.println("ESP32-C6 Zigbee MQTT Gateway");

  if (!initializeWiFi()) {
    Serial.println("[SYSTEM] WiFi failed");

    while (true) {
      delay(1000);
    }
  }

  registerWiFiEvents();

  // Test TCP before starting Zigbee
  Serial.println("=== TEST A: BEFORE ZIGBEE ===");
  testTCP();

  if (!initializeZigbee()) {
    Serial.println("[SYSTEM] Zigbee failed");
    delay(3000);
    ESP.restart();
  }

  // Test TCP after starting Zigbee
  Serial.println("=== TEST B: AFTER ZIGBEE ===");
  testTCP();

  initializeMQTT();

  Serial.println("[SYSTEM] Gateway ready");

  printStatus();
  printHelp();
}

// ==========================================
// Main loop
// ==========================================

void loop() {

  // Process MQTT connection

  connectMQTT();

  if (mqtt.connected()) {

    mqtt.loop();
  }

  // Process serial commands

  handleSerial();

  // Monitor connections

  monitorWiFi();
  monitorZigbee();

  delay(10);
}
