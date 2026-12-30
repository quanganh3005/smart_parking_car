from PyQt5.QtCore import QSize
from PyQt5.QtWidgets import QPushButton, QStyle, QStyleOptionButton, QStylePainter


class VerticalButton(QPushButton):
    """Nút bấm có chữ xoay 90° (đọc từ dưới lên)."""

    def paintEvent(self, event):
        painter = QStylePainter(self)
        painter.rotate(-90)
        painter.translate(-self.height(), 0)   # dời gốc tọa độ sau khi xoay

        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        opt.rect.setSize(QSize(self.height(), self.width()))   # đổi chiều rộng ↔ cao
        painter.drawControl(QStyle.CE_PushButton, opt)

    def sizeHint(self):
        s = super().sizeHint()
        return QSize(s.height(), s.width())