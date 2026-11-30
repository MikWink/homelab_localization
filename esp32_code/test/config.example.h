#pragma once
// Copy to config.h and fill in locally. Never commit credentials.
#define WIFI_SSID "YOUR_WIFI"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
#define MQTT_HOST "192.168.1.10" // Raspberry Pi LAN IP, not host.docker.internal
#define MQTT_PORT 1883
#define MQTT_USER "YOUR_MQTT_USER"
#define MQTT_PASSWORD "YOUR_MQTT_PASSWORD"
#define DEVICE_NAME "esp-wohnzimmer" // unique; only letters, numbers, _ and -
#define TARGET_UUID "7a912b10-4f21-43a8-9e12-123456789abc"
// Set only after identifying the board's controllable LED pin and polarity.
// -1 disables LED control. For a normal GPIO LED use e.g. 15 and LOW/HIGH.
#define LED_PIN -1
#define LED_ON_LEVEL LOW
