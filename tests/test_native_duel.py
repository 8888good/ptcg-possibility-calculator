import json
from collections import Counter
import pytest
from PySide6.QtCore import Qt,QMimeData
from PySide6.QtWidgets import QApplication,QMessageBox
from src.native_duel import NativeDuel
from src.native_duel_ui import NativeDuelDialog,NativePrompt,NativeSlot,HAND_MIME


def deck_for(cards):
    names={}
    for c in cards:
        if c.get('stage')=='BASIC' and not c['abilities'] and c['mark']=='H' and not c['implementation']['needsAudit']:
            names.setdefault(c['name'],c['key'])
    energy=next(c['key'] for c in cards if c.get('energyType')=='BASIC')
    return [key for key in list(names.values())[:8] for _ in range(4)]+[energy]*28


def setup_result(prompt):
    if prompt['type']=='Confirm':return True
    if prompt['type']=='Choose cards':return [c['index'] for c in prompt['cards'] if c['eligible']][:prompt['options']['min']]
    if prompt['type']=='Select':return 0
    if prompt['type'] in ('Show cards','Show mulligan','Alert'):return True
    raise AssertionError(prompt['type'])


def test_worker_replay_version_and_error_leave_game_unchanged():
    with NativeDuel() as engine:
        cards=engine.catalog()['cards'];deck=deck_for(cards)
        random_opening=engine.create([deck,deck])
        assert random_opening['phase']=='SETUP' and isinstance(engine.export()['seed'],int)
        view=engine.create([deck,deck],seed=42);before=engine.export()
        with pytest.raises(ValueError):engine.act('pass',0)
        assert engine.export()==before
        wrong={**before,'rulesId':'another-rules-build'}
        with pytest.raises(ValueError,match='不同規則版本'):engine.load(wrong)
        assert engine.export()==before
        for _ in range(100):
            if not view['waitingSeats']:break
            seat=view['waitingSeats'][0];prompt=engine.view(seat)['prompts'][0]
            view=engine.act('resolve',seat,prompt=prompt['id'],result=setup_result(prompt))
        else:pytest.fail('setup did not finish')
        assert view['phase']=='PLAYER_TURN'
        saved=engine.export();public=engine.view(0)
        engine.load(json.loads(json.dumps(saved)))
        assert engine.view(0)==public
        assert 'hand' not in public['players'][1]


def test_full_duel_widget_prepares_both_sides_and_drag_places_real_card(monkeypatch,tmp_path):
    app=QApplication.instance() or QApplication([])
    def warning(*args):raise AssertionError(str(args[-1]))
    monkeypatch.setattr(QMessageBox,'warning',warning)
    window=NativeDuelDialog();window.show();app.processEvents()
    process=window.engine.process
    try:
        deck=deck_for(window.cards);window.decks=[Counter(deck),Counter(deck)]
        create=window.engine.create
        monkeypatch.setattr(window.engine,'create',lambda decks:create(decks,seed=42))
        window.start()
        assert window.started and window.tabs.currentIndex()==1
        for _ in range(100):
            view=window.engine.view(0)
            if not view['waitingSeats']:break
            seat=view['waitingSeats'][0];prompt=window.engine.view(seat)['prompts'][0]
            dialog=NativePrompt(prompt,window,window.labels)
            try:
                if prompt['type']=='Choose cards':
                    eligible=[i for i in range(dialog.items.count()) if dialog.items.item(i).flags()&Qt.ItemFlag.ItemIsEnabled]
                    for i in eligible[:prompt['options']['min']]:dialog.items.item(i).setSelected(True)
                    result=dialog.result_value()
                elif prompt['type']=='Confirm':result=dialog.result_value()
                else:result=setup_result(prompt)
                window.engine.act('resolve',seat,prompt=prompt['id'],result=result)
            finally:dialog.close()
        else:pytest.fail('setup did not finish')
        window.viewer.setCurrentIndex(0);window.refresh_view();app.processEvents()
        assert window.hand.count()==7 and window.destination.count()==6
        own_slots=[s for s in window.board.findChildren(NativeSlot) if s.target and not s.trainer]
        assert len(own_slots)==6
        hand=window.engine.view(0)['players'][0]['hand']
        index=next(i for i,c in enumerate(hand) if c.get('stage')=='BASIC')
        slot=next(s for s in own_slots if s.target=={'player':2,'slot':2,'index':0})
        class Drop:
            accepted=False
            def source(self):return window.hand
            def mimeData(self):
                mime=QMimeData();mime.setData(HAND_MIME,str(index).encode());return mime
            def acceptProposedAction(self):self.accepted=True
            def ignore(self):self.accepted=False
        event=Drop();slot.dropEvent(event);app.processEvents()
        assert event.accepted
        view=window.engine.view(0)
        assert view['players'][0]['handCount']==6
        assert view['players'][0]['bench'][0]['pokemon']==hand[index]['key']
        window.action('pass');assert window.engine.view(1)['activeSeat']==1
        assert window.grab().save(str(tmp_path/'duel.png'))
    finally:
        window.close();app.processEvents()
    assert process.poll() is not None


def test_prompt_requires_actual_choices_and_preserves_order():
    app=QApplication.instance() or QApplication([])
    card={'key':'fixture','name':'合成選擇介面資料（非真實卡）','set':'test','number':'1','attacks':[]}
    p={'id':1,'type':'Choose cards','message':'選擇代價','cards':[
        {'index':0,'card':card,'eligible':False},{'index':1,'card':card,'eligible':True}],
        'options':{'min':1,'max':1},'targets':[]}
    dialog=NativePrompt(p)
    try:
        assert not dialog.items.item(0).flags()&Qt.ItemFlag.ItemIsEnabled
        dialog.items.item(1).setSelected(True);assert dialog.result_value()==[1]
    finally:dialog.close()
