from PySide6.QtCore import Qt,QPoint,QPointF,QEvent
from PySide6.QtGui import QWheelEvent,QKeyEvent
from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QScrollArea,QSpinBox,QDoubleSpinBox,QSlider,QComboBox,QPushButton
from src.wheel_scroll import install

def wheel(app,widget,delta=-120):
    event=QWheelEvent(QPointF(10,10),QPointF(widget.mapToGlobal(QPoint(10,10))),QPoint(),QPoint(0,delta),Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
    app.sendEvent(widget,event);app.processEvents()

def test_focused_and_unfocused_inputs_scroll_parent_without_changing_values():
    app=QApplication.instance() or QApplication([]);install()
    scroll=QScrollArea();content=QWidget();layout=QVBoxLayout(content)
    spin=QSpinBox();double=QDoubleSpinBox();slider=QSlider();combo=QComboBox();combo.addItems([str(i) for i in range(60)])
    for w in (spin,double,slider,combo):layout.addWidget(w)
    content.setMinimumHeight(1800);scroll.setWidget(content);scroll.resize(400,300);scroll.show();app.processEvents()
    for focused in (False,True):
        for w in (spin,double,slider,combo):
            if focused:w.setFocus()
            else:w.clearFocus()
            before=w.currentIndex() if w is combo else w.value();scroll.verticalScrollBar().setValue(100)
            wheel(app,w)
            assert (w.currentIndex() if w is combo else w.value())==before
            assert scroll.verticalScrollBar().value()>100
    spin.setFocus();app.sendEvent(spin,QKeyEvent(QEvent.Type.KeyPress,Qt.Key.Key_Up,Qt.KeyboardModifier.NoModifier));assert spin.value()==1
    spin.stepUp();assert spin.value()==2
    combo.showPopup();app.processEvents();before=combo.view().verticalScrollBar().value();wheel(app,combo.view().viewport())
    assert combo.view().verticalScrollBar().value()>before
    combo.hidePopup();scroll.close();app.processEvents()

def test_no_scroll_ancestor_still_does_not_change_focused_editor():
    app=QApplication.instance() or QApplication([]);install();spin=QSpinBox();spin.setValue(5);spin.show();spin.setFocus();wheel(app,spin)
    assert spin.value()==5;spin.close()
