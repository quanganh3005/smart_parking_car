#include "gui_wifi.h"

#include <Arduino.h>
#include <WiFi.h>
#include <string.h>

#if __has_include("wifi_config.h")
#include "wifi_config.h"
#else
#include "wifi_config.example.h"
#endif

namespace GuiWifi {
namespace {

constexpr uint16_t GUI_PORT = 4210;
constexpr unsigned long GUI_IDLE_TIMEOUT_MS = 10000;
constexpr unsigned long SLOT_DEBOUNCE_MS = 60;
constexpr unsigned long REMOTE_OPEN_MS = 5000;
const IPAddress guiIp(192, 168, 4, 1);
WiFiServer guiServer(GUI_PORT);
WiFiClient guiClient;
bool guiWifiReady = false;
Hardware hardware{};

enum class Control { Rfid, Remote, Automatic };
Control control = Control::Rfid;
unsigned long remoteOpenedAt = 0;
constexpr unsigned long GATE_SETTLE_MS = 300;

struct SlotReading {
  bool occupied;
  bool sampled;
  unsigned long changedAt;
};
SlotReading guiSlots[SLOT_COUNT];

// Theo dõi một lượt qua barrier và giữ kết quả gần nhất cho GUI khi kết nối lại.
enum class Lane { None, In, Out };
enum class Passage { Active, Passed, Cancelled };
Lane reportedLane = Lane::None;
Lane sampledLane = Lane::None;
Lane passageLane = Lane::None;
Passage passageStatus = Passage::Cancelled;
char passageId[9] = "";
bool sawOppositeSensor = false;
unsigned long laneChangedAt = 0;
unsigned long passageOpenedAt = 0;
unsigned long laneClearSince = 0;
constexpr unsigned long LANE_DEBOUNCE_MS = 80;
constexpr unsigned long PASSAGE_CLEAR_MS = 250;
constexpr unsigned long PASSAGE_TIMEOUT_MS = 15000;

const char *laneName(Lane lane) {
  if (lane == Lane::In) return "IN";
  if (lane == Lane::Out) return "OUT";
  return "NONE";
}

Lane detectedLane() {
  const bool outside = hardware.entryDetected();
  const bool inside = hardware.exitDetected();
  if (hardware.gateOpen() || outside == inside) return Lane::None;
  return outside ? Lane::In : Lane::Out;
}

void reportLane() {
  if (guiClient) guiClient.printf("LANE %s\n", laneName(reportedLane));
}

void pollLane() {
  const Lane lane = detectedLane();
  const unsigned long now = millis();
  if (lane != sampledLane) {
    sampledLane = lane;
    laneChangedAt = now;
  } else if (lane != reportedLane && now - laneChangedAt >= LANE_DEBOUNCE_MS) {
    reportedLane = lane;
    reportLane();
  }
}

void reportPassage() {
  if (!guiClient) return;
  if (passageId[0] == '\0') {
    guiClient.println("AUTO NONE");
    return;
  }
  const char *result = "CANCEL";
  if (passageStatus == Passage::Active) result = "ACTIVE";
  if (passageStatus == Passage::Passed) result = "PASS";
  guiClient.printf("AUTO %s %s %s\n", result, laneName(passageLane), passageId);
}

void finishPassage() {
  hardware.closeGate();
  control = Control::Rfid;
  passageStatus = sawOppositeSensor ? Passage::Passed : Passage::Cancelled;
  reportPassage();
  delay(GATE_SETTLE_MS);
}

void handleAutoPassage() {
  const bool outside = hardware.entryDetected();
  const bool inside = hardware.exitDetected();
  const unsigned long now = millis();
  observePassage();
  if (outside || inside) laneClearSince = now;
  if (now - laneClearSince >= PASSAGE_CLEAR_MS &&
      (sawOppositeSensor || now - passageOpenedAt >= PASSAGE_TIMEOUT_MS)) {
    finishPassage();
  }
}

void startAutoPassage(const char *request) {
  Lane lane;
  if (strncmp(request, "IN ", 3) == 0) {
    lane = Lane::In;
    request += 3;
  } else if (strncmp(request, "OUT ", 4) == 0) {
    lane = Lane::Out;
    request += 4;
  } else {
    return;
  }
  if (strlen(request) != 8 || strspn(request, "0123456789abcdef") != 8) return;
  if (passageLane == lane && strcmp(request, passageId) == 0) {
    reportPassage();
    return;
  }
  bool hasFreeSlot = false;
  for (const SlotReading &slot : guiSlots) {
    if (!slot.occupied) hasFreeSlot = true;
  }
  if (reportedLane != lane || detectedLane() != lane || (lane == Lane::In && !hasFreeSlot)) {
    guiClient.printf("AUTO REJECT %s %s\n", laneName(lane), request);
    return;
  }

  memcpy(passageId, request, sizeof(passageId));
  passageLane = lane;
  passageStatus = Passage::Active;
  sawOppositeSensor = false;
  control = Control::Automatic;
  hardware.openGate();
  passageOpenedAt = millis();
  laneClearSince = passageOpenedAt;
  reportPassage();
}

void reportGuiSlot(uint8_t index) {
  if (guiClient) {
    guiClient.printf("SLOT %u %u\n", static_cast<unsigned>(index + 1),
                     static_cast<unsigned>(guiSlots[index].occupied));
  }
}

void pollGuiSlots() {
  const unsigned long now = millis();
  for (uint8_t i = 0; i < SLOT_COUNT; i++) {
    SlotReading &slot = guiSlots[i];
    const bool sampled = hardware.slotOccupied(i);
    if (sampled != slot.sampled) {
      slot.sampled = sampled;
      slot.changedAt = now;
    } else if (sampled != slot.occupied && now - slot.changedAt >= SLOT_DEBOUNCE_MS) {
      slot.occupied = sampled;
      reportGuiSlot(i);
    }
  }
}

void handleGuiCommand(const char *command) {
  if (strcmp(command, "PING") == 0) {
    guiClient.println("PONG");
  } else if (strcmp(command, "STATUS") == 0) {
    reportGate();
    for (uint8_t i = 0; i < SLOT_COUNT; i++) reportGuiSlot(i);
    reportPassage();
    reportLane();
  } else if (strncmp(command, "AUTO ", 5) == 0) {
    startAutoPassage(command + 5);
  } else if (strcmp(command, "OPEN") == 0) {
    // Nếu RFID hoặc một lượt tự động đã mở cổng, giữ lượt đang chạy.
    if (control == Control::Remote || !hardware.gateOpen()) {
      control = Control::Remote;
      hardware.openGate();
      remoteOpenedAt = millis();
    }
    guiClient.println("OK OPEN");
  } else if (strcmp(command, "CLOSE") == 0) {
    if (control == Control::Automatic) {
      if (hardware.entryDetected() || hardware.exitDetected()) {
        guiClient.println("ERR CLOSE");
      } else {
        finishPassage();
        guiClient.println("OK CLOSE");
      }
      return;
    }
    hardware.closeGate();
    control = Control::Rfid;
    guiClient.println("OK CLOSE");
  }
}

void pollGuiWiFi() {
  if (!guiWifiReady) return;
  static char command[24];
  static size_t length = 0;
  static bool invalid = false;
  static unsigned long lastSeen = 0;
  const unsigned long now = millis();
  if (!guiClient || now - lastSeen >= GUI_IDLE_TIMEOUT_MS) {
    guiClient.stop();
    guiClient = guiServer.accept();
    lastSeen = now;
    length = 0;
    invalid = false;
  }
  for (size_t i = 0; i < 64 && guiClient.available() > 0; i++) {
    const int received = guiClient.read();
    if (received < 0) break;
    lastSeen = millis();
    const char ch = static_cast<char>(received);
    if (ch == '\r') continue;
    if (ch == '\n') {
      if (!invalid && length > 0) {
        command[length] = '\0';
        handleGuiCommand(command);
      }
      length = 0;
      invalid = false;
    } else if (ch != '\0' && length < sizeof(command) - 1) {
      command[length++] = ch;
    } else {
      invalid = true;
    }
  }
}

}  // namespace

void observePassage() {
  if (control == Control::Automatic &&
      (passageLane == Lane::In ? hardware.exitDetected() : hardware.entryDetected())) {
    sawOppositeSensor = true;
  }
}

void reportGate() {
  if (guiClient) guiClient.println(hardware.gateOpen() ? "GATE OPEN" : "GATE CLOSED");
}

bool isSlotOccupied(uint8_t index) {
  return guiSlots[index].occupied;
}

void begin(const Hardware &configuration) {
  hardware = configuration;
  for (uint8_t i = 0; i < SLOT_COUNT; i++) {
    const bool occupied = hardware.slotOccupied(i);
    guiSlots[i] = {occupied, occupied, millis()};
  }

  WiFi.mode(WIFI_AP);
  guiWifiReady = WiFi.softAPConfig(guiIp, guiIp, IPAddress(255, 255, 255, 0)) &&
                 WiFi.softAP(PARKING_WIFI_SSID, PARKING_WIFI_PASSWORD, 1, false, 1);
  if (guiWifiReady) {
    guiServer.begin();
    guiServer.setNoDelay(true);
    Serial.print("Wi-Fi IP: ");
    Serial.println(WiFi.softAPIP());
  } else {
    Serial.println("Khong khoi dong duoc Wi-Fi");
  }
}

bool poll() {
  pollGuiSlots();
  pollLane();
  pollGuiWiFi();

  if (control == Control::Automatic) {
    handleAutoPassage();
    return true;
  }
  if (control == Control::Remote) {
    if (millis() - remoteOpenedAt >= REMOTE_OPEN_MS) {
      hardware.closeGate();
      control = Control::Rfid;
      delay(GATE_SETTLE_MS);
    }
    return true;
  }
  return false;
}

}  // namespace GuiWifi
