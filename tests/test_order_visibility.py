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


def test_repeated_bug_gate_shares_paid_action_before_selection_results():
    gate='若仍缺莉莉艾，且手上有捕蟲組合'
    report={'routes':[
        dict(steps=[dict(text='使用「捕蟲組合」；從牌庫檢索 基本草能量 ×1。',gate=gate)],success=False),
        dict(steps=[dict(text='使用「捕蟲組合」；從牌庫檢索 基本草能量 ×2。',gate=gate)],success=False),
        dict(steps=[dict(text='使用碧草之舞。',gate='若特性與代價足夠')],success=True)]}
    text=flow_text(report)
    assert text.count('使用「捕蟲組合」')==1
    assert '後續 1.1｜若這次檢索取得基本草能量 ×1' in text
    assert '後續 1.2｜若這次檢索取得基本草能量 ×2' in text
    assert '\n\n' in text


def test_terminal_branches_keep_public_success_and_missing_conditions():
    steps=[dict(text='使用碧草之舞抽1張。',gate='若可以抽牌')]
    report={'routes':[
        dict(steps=steps,success=True,ending_gate='若操作後已達成本次目標'),
        dict(steps=steps,success=False,ending_gate='若操作後仍缺「莉莉艾的決意」×1，且沒有可接續的受支援操作')]}
    text=flow_text(report)
    assert '若操作後已達成本次目標' in text and '仍缺「莉莉艾的決意」×1' in text
    assert '完成上述操作後' not in text


def test_meow_gate_failure_is_not_claimed_to_be_missing_goal_cards():
    from src.order_comparison import stats,record,finish
    from src.probability import Target
    from test_grass_zones import world,cid,E
    oger=cid('厄鬼椪 碧草面具ex');lillie=cid('莉莉艾的決意')
    state=world({oger:1,lillie:1},[E])
    targets=[Target(frozenset({k})) for k in (oger,lillie)]
    report=stats('ability_first','特性優先')
    record(report,state,state,[],False,targets,'AND',require_meow=True)
    selected,_=finish([report],[0]);text=flow_text(selected['branches'])
    assert selected['successes']==0 and '目標卡條件已達成，但尚未發動喵喵ex' in text
    assert '這條後續未達成目標' not in text


def test_four_candidates_choose_complete_policy_rate_not_per_trial_winners():
    from src.order_comparison import stats,finish
    rows=[[1,0,0,0],[0,1,0,0]];reports=[]
    for index in range(4):
        report=stats(str(index),'做法'+str(index));report['denominator']=2
        report['successes']=report['held_successes']=sum(row[index] for row in rows)
        report['_execution_hash'].update(str(index).encode())
        reports.append(report)
    selected,comparison=finish(reports,rows)
    assert selected['probability']==.5 and comparison['difference']==0
    assert comparison['kind']=='entry_and_order'
    assert '各種做法分別完整試算' in table(selected)


def test_four_candidates_merge_identical_execution_pairs_only():
    method={'orders':[order('A','喵喵先用／特性優先'),order('A','喵喵先用／支援者優先'),
                      order('B','抽牌先用／特性優先'),order('B','抽牌先用／支援者優先')]}
    assert len(visible_orders(method))==2
    assert table(method).count('22.4%')==2


def test_bug_shared_action_does_not_claim_to_view_the_whole_deck():
    report={'routes':[dict(steps=[dict(text='使用「捕蟲組合」；查看牌庫上方最多7張後，從牌庫檢索 '+outcome+'。',gate='若能使用捕蟲組合')],success=success)
                      for outcome,success in [('無',False),('厄鬼椪 碧草面具ex ×1',True)]]}
    text=flow_text(report)
    assert '查看牌庫上方最多7張後，選擇本次要取得的卡牌' in text
    assert '查看牌庫並選擇檢索目標' not in text


def test_mixed_held_and_used_targets_display_overall_rate_without_changing_columns():
    from src.order_comparison import stats,record,finish
    from src.advanced_effects import play_hand_to_slot
    from src.probability import Target
    from test_grass_zones import world,cid,E
    oger=cid('厄鬼椪 碧草面具ex');lillie=cid('莉莉艾的決意')
    before=world({oger:1,lillie:1},[E]);after=play_hand_to_slot(before,oger,'bench1')
    report=stats('ability_first','先使用碧草之舞')
    record(report,before,after,[],False,[Target(frozenset({k})) for k in (oger,lillie)],'AND')
    selected,_=finish([report],[0]);html=table(selected)
    assert selected['probability']==selected['mixed_probability']==1
    assert selected['held_probability']==selected['used_probability']==0
    assert '整體達成' in html and '100%' in html
    assert '最後仍持有' in html and '本回合已使用' in html
