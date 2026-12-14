"""Application-wide wheel handling for editors, including modal dialogs."""
from PySide6.QtCore import QObject,QEvent,QPointF,Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication,QWidget,QAbstractSpinBox,QComboBox,QSlider,QAbstractScrollArea

class WheelScrollPolicy(QObject):
    def __init__(self,app):super().__init__(app);self.forwarding=False
    def eventFilter(self,receiver,event):
        if self.forwarding or event.type()!=QEvent.Type.Wheel or not isinstance(receiver,QWidget):return False
        widget=receiver;editor=None
        while widget:
            if isinstance(widget,(QAbstractSpinBox,QComboBox,QSlider)):editor=widget;break
            widget=widget.parentWidget()
        if editor is None:return False
        if isinstance(editor,QComboBox) and editor.view().isVisible():return False
        widget=editor.parentWidget();delta=event.angleDelta().y() or event.pixelDelta().y()
        horizontal=not delta
        if horizontal:delta=event.angleDelta().x() or event.pixelDelta().x()
        while widget:
            if isinstance(widget,QAbstractScrollArea):
                bar=widget.horizontalScrollBar() if horizontal else widget.verticalScrollBar()
                if (delta<0 and bar.value()<bar.maximum()) or (delta>0 and bar.value()>bar.minimum()):
                    viewport=widget.viewport();position=viewport.mapFromGlobal(event.globalPosition().toPoint())
                    clone=QWheelEvent(QPointF(position),event.globalPosition(),event.pixelDelta(),event.angleDelta(),event.buttons(),event.modifiers(),event.phase(),event.inverted())
                    self.forwarding=True
                    try:QApplication.sendEvent(viewport,clone)
                    finally:self.forwarding=False
                    break
            widget=widget.parentWidget()
        event.accept();return True

def install():
    app=QApplication.instance()
    if app is not None and not hasattr(app,'_wheel_scroll_policy'):
        app._wheel_scroll_policy=WheelScrollPolicy(app);app.installEventFilter(app._wheel_scroll_policy)
