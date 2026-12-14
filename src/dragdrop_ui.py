"""Local-card drag and drop. External text/URLs never become card commands."""
import json
from PySide6.QtCore import Qt, QMimeData, QPoint
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QPushButton, QFrame, QApplication

CARD_MIME = 'application/x-ptcg-local-card-v1'


class DragCardButton(QPushButton):
    def __init__(self, text, card_id, source, token):
        super().__init__(text)
        self.payload = {'card_id':card_id, 'source':source, 'token':token}
        self.origin = QPoint()
        self.dragged = False

    def mousePressEvent(self, event):
        self.origin = event.position().toPoint()
        self.dragged = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton and (event.position().toPoint()-self.origin).manhattanLength() >= QApplication.startDragDistance():
            self.dragged = True
            self.setDown(False)
            mime = QMimeData()
            mime.setData(CARD_MIME, json.dumps(self.payload).encode('utf-8'))
            drag = QDrag(self.window())
            drag.setMimeData(mime)
            drag.setPixmap(self.grab())
            drag.exec(Qt.DropAction.MoveAction)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.dragged:
            self.dragged = False
            event.accept()
            return
        super().mouseReleaseEvent(event)


class CardDropFrame(QFrame):
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.decode_drop = None
        self.on_drop = None

    def parsed(self, mime):
        if not mime.hasFormat(CARD_MIME) or self.decode_drop is None:
            return None
        raw = bytes(mime.data(CARD_MIME))
        return self.decode_drop(raw) if len(raw) <= 2048 else None

    def highlight(self, value):
        self.setProperty('dropActive', value)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event):
        if self.parsed(event.mimeData()):
            self.highlight(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self.parsed(event.mimeData()): event.acceptProposedAction()
        else: event.ignore()

    def dragLeaveEvent(self, event):
        self.highlight(False)
        event.accept()

    def dropEvent(self, event):
        data = self.parsed(event.mimeData())
        self.highlight(False)
        if not data or self.on_drop is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self.on_drop(data['source'], data['card_id'])
