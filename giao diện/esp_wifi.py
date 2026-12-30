"""Kết nối ESP32 qua TCP trên mạng Wi-Fi của bãi đỗ."""

import time

from PyQt5.QtCore import QObject, QTimer, pyqtSignal
from PyQt5.QtNetwork import QAbstractSocket, QTcpSocket


ESP_HOST = "192.168.4.1"
ESP_PORT = 4210
ESP_TIMEOUT_SECONDS = 6


class EspLink(QObject):
    status = pyqtSignal(str, bool)
    line = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.host = ""
        self.busy = False
        self.connected = False
        self.deadline = 0.0

        self.socket = QTcpSocket(self)
        self.socket.setReadBufferSize(1024)
        self.socket.connected.connect(self._ping)
        self.socket.readyRead.connect(self._read)
        self.socket.errorOccurred.connect(self._socket_error)
        self.socket.disconnected.connect(self._socket_disconnected)

        self.ping_timer = QTimer(self)
        self.ping_timer.timeout.connect(self._ping)

    def connect_to(self, host, port):
        if self.busy:
            return
        self.host = host
        self.busy = True
        self.deadline = time.monotonic() + ESP_TIMEOUT_SECONDS
        self.status.emit(f"Đang kết nối Wi-Fi ESP32 tại {host}…", False)
        self.ping_timer.start(1000)
        self.socket.connectToHost(host, port)

    def disconnect(self, message="Đã ngắt kết nối Wi-Fi ESP32"):
        if not self.busy:
            return
        self.busy = False
        self.connected = False
        self.ping_timer.stop()
        self.socket.abort()
        self.status.emit(message, False)

    def send(self, command):
        if not self.connected:
            return False
        if self.socket.write((command + "\n").encode("ascii")) >= 0:
            return True
        self.disconnect("Không gửi được lệnh tới ESP32")
        return False

    def _ping(self):
        if time.monotonic() > self.deadline:
            self.disconnect("ESP32 không phản hồi. Kiểm tra Wi-Fi SmartParking-ESP32.")
        elif self.socket.state() == QAbstractSocket.ConnectedState:
            self.socket.write(b"PING\n")

    def _read(self):
        while self.busy and self.socket.canReadLine():
            text = bytes(self.socket.readLine()).decode(errors="replace").strip()
            if text == "PONG":
                self.deadline = time.monotonic() + ESP_TIMEOUT_SECONDS
                if not self.connected:
                    self.connected = True
                    self.status.emit(f"Đã kết nối Wi-Fi ESP32 tại {self.host}", True)
            elif text and self.connected:
                self.line.emit(text)
        if self.socket.bytesAvailable() >= self.socket.readBufferSize():
            self.disconnect("Bản tin ESP32 không hợp lệ")

    def _socket_error(self, _error):
        self.disconnect(f"Lỗi Wi-Fi ESP32: {self.socket.errorString()}")

    def _socket_disconnected(self):
        self.disconnect("Mất kết nối Wi-Fi ESP32")
