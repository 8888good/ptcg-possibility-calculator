from time import monotonic
from PySide6.QtCore import QTimer,Slot
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QProgressBar

class AnalysisProgressWidget(QWidget):
    def __init__(self,cancel,parent=None):
        super().__init__(parent);self.analysis_id=None;self.started=None;self.last={};self.has_run=False;self.cancel=cancel
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        row=QHBoxLayout();self.stage=QLabel('尚未分析');self.stage.setWordWrap(True);row.addWidget(self.stage,1);row.addWidget(cancel);layout.addLayout(row)
        self.bar=QProgressBar();self.bar.setRange(0,1000);self.bar.setValue(0);layout.addWidget(self.bar)
        self.detail=QLabel();self.detail.setWordWrap(True);layout.addWidget(self.detail)
        self.timer=QTimer(self);self.timer.setInterval(500);self.timer.timeout.connect(self.tick)
        self.bar.hide();self.detail.hide()
        self.hide()
    def begin(self,analysis_id):
        self.has_run=True;self.show();self.cancel.show()
        self.analysis_id=analysis_id;self.started=monotonic();self.last={};self.stage.setText('驗證牌組與遊戲狀態…')
        self.bar.show();self.detail.show();self.bar.setRange(0,0);self.timer.start();self.tick()
    @Slot(object)
    def update_work(self,data):
        if data.get('analysis_id')!=self.analysis_id:return
        self.last=data;self.stage.setText(data['stage']);value=data.get('percentage')
        if value is None:self.bar.setRange(0,0)
        else:self.bar.setRange(0,1000);self.bar.setValue(int(value*10));self.bar.setFormat(f'本階段 {value:.1f}%')
        self.tick()
    def tick(self):
        if self.started is None:return
        d=self.last;parts=[f'已用 {monotonic()-self.started:.1f} 秒']
        if d.get('total_work'):parts.append(f"模擬 {d['completed_work']}／{d['total_work']}（策略試驗）")
        if d.get('processed_nodes'):
            stage=d.get('stage','')
            parts.append(f"已記錄路徑節點 {d['processed_nodes']}" if '共用' in stage else f"已搜尋決策節點 {d['processed_nodes']}" if stage.startswith('搜尋') else f"已檢查分支候選 {d['processed_nodes']}" if stage.startswith('列舉') else f"已追蹤事件 {d['processed_nodes']}（非搜尋樹節點）")
        else:parts.append('搜尋節點：此模式未提供完整樹節點總數')
        if d.get('estimated_remaining_seconds') is not None:parts.append(f"估計剩餘 {d['estimated_remaining_seconds']:.0f} 秒（依目前速度）")
        self.detail.setText('  ·  '.join(parts))
    def finish(self,success,message=''):
        self.timer.stop();self.tick()
        elapsed=monotonic()-self.started if self.started is not None else 0
        self.stage.setText(((message or '分析完成 · 100%') if success else (message or '分析未完成'))+f' · {elapsed:.1f} 秒')
        self.bar.setRange(0,1000)
        if success:self.bar.setValue(1000)
        self.bar.hide();self.detail.hide();self.cancel.hide();self.analysis_id=None
