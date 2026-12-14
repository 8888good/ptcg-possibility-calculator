from copy import deepcopy
from src.order_presentation import table,steps,visible_orders
from src.adaptive_presentation import flow_text


def order(fingerprint,title):
    return dict(probability=.224,held_probability=.224,used_probability=0,
                title=title,execution_fingerprint=fingerprint,branches={'routes':[]})


def test_identical_execution_is_one_procedure_in_both_shared_views():
    method={'orders':[order('same','特性優先，再使用支援者'),order('same','支援者優先，再使用特性')]}
    assert len(visible_orders(method))==1
    html=table(method)
    assert html.count('22.4%')==1
    assert '支援者優先' not in html and '95%' not in html
    assert '支援者優先' not in steps(method)


def test_equal_percentages_with_different_operations_still_show_two_orders():
    method={'orders':[order('first','特性優先'),order('second','支援者優先')]}
    assert len(visible_orders(method))==2
    assert table(method).count('22.4%')==2


def test_search_results_branch_after_shared_paid_search():
    gate='若仍缺目標，且手上有戰鬥鑼並能使用'
    def step(text):return dict(text=text,gate=gate)
    report={'routes':[
        {'steps':[step('使用「戰鬥鑼」；從牌庫檢索 太陽岩 ×1。'),step('使用月光循環。')],'success':True},
        {'steps':[step('使用「戰鬥鑼」；從牌庫檢索 基本鬥能量 ×1。')],'success':False}]}
    before=deepcopy(report);text=flow_text(report)
    assert '先使用「戰鬥鑼」；查看牌庫' in text
    assert '後續 1｜若這次檢索取得太陽岩' in text
    assert '後續 2｜若這次檢索取得基本鬥能量' in text
    assert '路線 2｜若仍缺目標' not in text
    assert text.index('查看牌庫')<text.index('若這次檢索')
    assert report==before


def test_ultra_cost_wording_omits_names_and_empty_failure_is_direct():
    from src.adaptive_presentation import simple_action_text
    text='使用「高級球」；另外棄掉 裁判 ×1、戰鬥鑼 ×1；從牌庫檢索 喵喵ex ×1。'
    assert simple_action_text(text)=='使用「高級球」；另棄2張非關鍵卡；從牌庫檢索 喵喵ex ×1。'
    report={'routes':[{'steps':[],'success':False}]}
    assert flow_text(report)=='這條後續未達成目標。'
