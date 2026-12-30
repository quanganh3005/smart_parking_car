#include <Arduino.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <SPI.h>
#include <MFRC522.h>
#include <ESP32Servo.h>
#include "gui_wifi.h"

// ===================== KHAI BÁO CHÂN =====================
#define Servo_PIN 32
#define IR1_PIN 17      // cảm biến phía ngoài (cửa vào)
#define IR2_PIN 16      // cảm biến phía trong (cửa ra)

// 4 IR dùng để nhận biết từng ô đỗ trên LCD và GUI.
#define SLOT1_PIN 25
#define SLOT2_PIN 26
#define SLOT3_PIN 27
#define SLOT4_PIN 14

#define MOSI_PIN 23
#define MISO_PIN 19
#define SS_PIN 5
#define SCK_PIN 18
#define RST_PIN 4
#define LCD_SDA_PIN 21
#define LCD_SCL_PIN 22

// ===================== CẤU HÌNH =====================
#define IR_ACTIVE LOW           // IR phát hiện vật thì xuất mức LOW (đổi thành HIGH nếu module của bạn ngược lại)
// Servo 0 độ đang lệch -20 độ so với phương ngang (thanh chắn chạm đất)
// => cổng ĐÓNG (nằm ngang) = 20 độ, cổng MỞ (dựng đứng, quay thêm 90 độ) = 110 độ
// Nếu thanh chắn còn lệch thì chỉnh 2 số này (mỗi lần 2-3 độ)
#define GATE_CLOSED_ANGLE 20
#define GATE_OPEN_ANGLE 110
#define MAX_SLOTS 4
static_assert(MAX_SLOTS == GuiWifi::SLOT_COUNT, "GUI slot count differs from firmware");

const uint8_t slotPins[MAX_SLOTS] = {SLOT1_PIN, SLOT2_PIN, SLOT3_PIN, SLOT4_PIN};

// Số chỗ còn lại: giảm 1 khi quẹt thẻ vào thành công, tăng 1 khi quẹt thẻ ra thành công
// (được cập nhật tự động trong addCard() và removeCard())
int parking_slot = MAX_SLOTS;

LiquidCrystal_I2C lcd(0x27, 16, 2);
MFRC522 rfid(SS_PIN, RST_PIN);
Servo mg90s;

// ===================== LƯU THẺ CỦA XE ĐANG Ở TRONG BÃI =====================
struct CardInfo {
  byte uid[10];
  byte size;
  bool used;
};
CardInfo cards[MAX_SLOTS];

// ===================== MÁY TRẠNG THÁI =====================
enum State {
  IDLE,
  WAIT_CARD_IN,     // xe ở cổng vào, chờ quẹt thẻ
  GATE_OPEN_IN,     // đã mở cổng, chờ xe đi vào qua IR2
  WAIT_CARD_OUT,    // xe ở cổng ra, chờ quẹt thẻ
  GATE_OPEN_OUT     // đã mở cổng, chờ xe đi ra qua IR1
};
State state = IDLE;
int ignorePin = -1;       // sau khi đóng cổng, bỏ qua cảm biến này cho tới khi xe đi khỏi
int currentCard = -1;     // vị trí thẻ đang xử lý trong mảng cards
bool gateOpen = false;

// ===================== HÀM PHỤ =====================
bool detected(uint8_t pin) {
  return digitalRead(pin) == IR_ACTIVE;
}

String lastL1 = "", lastL2 = "";
void showLcd(const String &l1, const String &l2 = "") {
  if (l1 == lastL1 && l2 == lastL2) return;   // tránh nhấp nháy màn hình
  lastL1 = l1;
  lastL2 = l2;
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(l1);
  lcd.setCursor(0, 1);
  lcd.print(l2);
}

void moveGate(int from, int to) {
  if (from < to) {
    for (int a = from; a < to; a += 3) {
      mg90s.write(a);
      GuiWifi::observePassage();
      delay(20);
    }
  } else {
    for (int a = from; a > to; a -= 3) { mg90s.write(a); delay(20); }
  }
  mg90s.write(to);
}
void open_gate() {
  if (gateOpen) return;
  moveGate(GATE_CLOSED_ANGLE, GATE_OPEN_ANGLE);
  gateOpen = true;
  GuiWifi::reportGate();
}

void close_gate() {
  if (!gateOpen) return;
  moveGate(GATE_OPEN_ANGLE, GATE_CLOSED_ANGLE);
  gateOpen = false;
  GuiWifi::reportGate();
}

// ---- quản lý danh sách thẻ + đếm chỗ còn lại ----
int countCards() {
  int n = 0;
  for (int i = 0; i < MAX_SLOTS; i++) if (cards[i].used) n++;
  return n;
}

int findCard(const byte *uid, byte size) {
  for (int i = 0; i < MAX_SLOTS; i++) {
    if (cards[i].used && cards[i].size == size && memcmp(cards[i].uid, uid, size) == 0) return i;
  }
  return -1;
}

int addCard(const byte *uid, byte size) {
  for (int i = 0; i < MAX_SLOTS; i++) {
    if (!cards[i].used) {
      memcpy(cards[i].uid, uid, size);
      cards[i].size = size;
      cards[i].used = true;
      parking_slot--;            // có xe vào -> giảm 1 chỗ
      return i;
    }
  }
  return -1;
}

void removeCard(int idx) {
  if (idx >= 0 && idx < MAX_SLOTS && cards[idx].used) {
    cards[idx].used = false;
    parking_slot++;              // có xe ra (hoặc hủy lượt vào) -> tăng 1 chỗ
  }
}

// ---- đọc thẻ RFID ----
bool readCard(byte *uid, byte &size) {
  if (!rfid.PICC_IsNewCardPresent()) return false;
  if (!rfid.PICC_ReadCardSerial()) return false;
  size = rfid.uid.size;
  if (size > 10) size = 10;
  memcpy(uid, rfid.uid.uidByte, size);
  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();
  return true;
}

// chuỗi hiển thị trạng thái từng ô bằng cảm biến IR: T = trống, X = có xe
String slotStatusLine() {
  String s = "";
  for (int i = 0; i < MAX_SLOTS; i++) {
    s += String(i + 1) + ":" + (GuiWifi::isSlotOccupied(i) ? "X" : "T");
    if (i < MAX_SLOTS - 1) s += " ";
  }
  return s;
}

int countFreeSlots() {
  int free = 0;
  for (int i = 0; i < MAX_SLOTS; i++) {
    if (!GuiWifi::isSlotOccupied(i)) free++;
  }
  return free;
}

void showParkingStatus() {
  showLcd("Con trong: " + String(countFreeSlots()), slotStatusLine());
}

void goIdle() {
  state = IDLE;
  currentCard = -1;
  delay(300);   // tránh bị kích lại ngay sau khi đóng cổng
}

// ===================== XỬ LÝ TỪNG TRẠNG THÁI =====================
void handleIdle() {
  bool ir1 = detected(IR1_PIN);
  bool ir2 = detected(IR2_PIN);

  // sau khi đóng cổng, bỏ qua cảm biến vừa kích hoạt cho tới khi xe đi khỏi nó
  if (ignorePin == IR1_PIN) { if (ir1) ir1 = false; else ignorePin = -1; }
  if (ignorePin == IR2_PIN) { if (ir2) ir2 = false; else ignorePin = -1; }

  // xe đến cổng vào
  if (ir1) {
    if (parking_slot > 0 && countFreeSlots() > 0) {
      state = WAIT_CARD_IN;
    } else {
      showLcd("Bai xe da day", slotStatusLine());
    }
    return;
  }

  // xe từ trong bãi ra tới cổng
  if (ir2 && countCards() > 0) {
    state = WAIT_CARD_OUT;
    return;
  }

  // màn hình chờ
  showParkingStatus();
}

void handleWaitCardIn() {
  if (!detected(IR1_PIN)) {      // xe quay đầu đi mất
    goIdle();
    return;
  }
  if (countFreeSlots() == 0) {
    showLcd("Bai xe da day", slotStatusLine());
    return;
  }
  showLcd("Xin moi quet the", slotStatusLine());

  byte uid[10], size;
  if (readCard(uid, size)) {
    if (findCard(uid, size) >= 0) {          // thẻ này đang ở trong bãi rồi
      showLcd("The dang su dung", "trong bai!");
      delay(1500);
      return;
    }
    int idx = addCard(uid, size);            // lưu ID thẻ, parking_slot giảm 1
    if (idx < 0) {
      showLcd("Full Slot", "");
      delay(1500);
      return;
    }
    currentCard = idx;
    showLcd("Moi xe vao", "");
    open_gate();
    state = GATE_OPEN_IN;
  }
}

void handleGateOpenIn() {
  showLcd("Moi xe vao", slotStatusLine());
  // cổng mở cho tới khi IR2 nhận tín hiệu (xe đã vào trong) thì đóng
  if (detected(IR2_PIN)) {
    close_gate();
    ignorePin = IR2_PIN;
    goIdle();
  }
}

void handleWaitCardOut() {
  showLcd("Quet the xe ra", slotStatusLine());

  if (!detected(IR2_PIN)) {      // xe quay đầu
    goIdle();
    return;
  }

  byte uid[10], size;
  if (readCard(uid, size)) {
    int idx = findCard(uid, size);
    if (idx >= 0) {              // trùng ID lúc vào
      currentCard = idx;
      showLcd("Tam biet!", "");
      open_gate();
      state = GATE_OPEN_OUT;
    } else {
      showLcd("The khong hop le", "");
      delay(1500);
    }
  }
}

void handleGateOpenOut() {
  showLcd("Tam biet!", slotStatusLine());
  // cổng mở cho tới khi IR1 nhận tín hiệu (xe đã ra ngoài) thì đóng
  if (detected(IR1_PIN)) {
    close_gate();
    removeCard(currentCard);     // xe đã ra -> xóa thẻ, parking_slot tăng 1
    ignorePin = IR1_PIN;
    goIdle();
  }
}

// ===================== NỐI PHẦN CỨNG VỚI GUI =====================
void openGateFromGui() {
  state = IDLE;
  currentCard = -1;
  open_gate();
}

void closeGateFromGui() {
  if (state == GATE_OPEN_OUT && detected(IR1_PIN)) removeCard(currentCard);
  close_gate();
  state = IDLE;
  currentCard = -1;
}

// ===================== SETUP / LOOP =====================
void setup() {
  Serial.begin(115200);

  Wire.begin(LCD_SDA_PIN, LCD_SCL_PIN);
  lcd.init();
  lcd.backlight();
  lcd.clear();

  SPI.begin(SCK_PIN, MISO_PIN, MOSI_PIN, SS_PIN);
  rfid.PCD_Init();

  pinMode(IR1_PIN, INPUT);
  pinMode(IR2_PIN, INPUT);
  for (int i = 0; i < MAX_SLOTS; i++) pinMode(slotPins[i], INPUT);

  mg90s.setPeriodHertz(50);
  mg90s.attach(Servo_PIN, 500, 2400);
  mg90s.write(GATE_CLOSED_ANGLE);

  for (int i = 0; i < MAX_SLOTS; i++) cards[i].used = false;
  parking_slot = MAX_SLOTS;
  GuiWifi::begin({
    [] { return detected(IR1_PIN); },
    [] { return detected(IR2_PIN); },
    [](uint8_t index) { return detected(slotPins[index]); },
    [] { return gateOpen; },
    openGateFromGui,
    closeGateFromGui,
  });
  showParkingStatus();
}

void loop() {
  if (GuiWifi::poll()) {
    if (gateOpen) showLcd("Barrier open", slotStatusLine());
    else showParkingStatus();
    delay(20);
    return;
  }
  switch (state) {
    case IDLE:          handleIdle();        break;
    case WAIT_CARD_IN:  handleWaitCardIn();  break;
    case GATE_OPEN_IN:  handleGateOpenIn();  break;
    case WAIT_CARD_OUT: handleWaitCardOut(); break;
    case GATE_OPEN_OUT: handleGateOpenOut(); break;
  }
  delay(20);
}
