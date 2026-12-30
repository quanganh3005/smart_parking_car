#pragma once

#include <stdint.h>

namespace GuiWifi {

constexpr uint8_t SLOT_COUNT = 4;

// main.cpp quản lý chân, servo và LCD. Mô-đun Wi-Fi gọi các thao tác này.
struct Hardware {
  bool (*entryDetected)();
  bool (*exitDetected)();
  bool (*slotOccupied)(uint8_t index);
  bool (*gateOpen)();
  void (*openGate)();
  void (*closeGate)();
};

void begin(const Hardware &hardware);

// Trả true khi GUI đang điều khiển cổng, để luồng RFID nhường quyền trong lượt đó.
bool poll();
bool isSlotOccupied(uint8_t index);
void reportGate();
void observePassage();

}  // namespace GuiWifi
