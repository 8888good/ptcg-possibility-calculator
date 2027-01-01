import json
import pytest
from dataclasses import asdict
from src.hij_catalog import parse_listing,parse_definition
from src.duel_templates import compile_card,compile_effect,registry,validate_program
from manage_hij import coverage

HTML='''<h1 class="pageHeader cardDetail"><span class="evolveMarker">基礎</span>合成解析測試（非真實卡）</h1>
<section class="cardInformationColumn"><p class="mainInfomation"><span class="number">60</span><img src="/energy/Grass.png"></p>
<div class="skillInformation"><h3 class="commonHeader">招式</h3><div class="skill"><span class="skillName">合成招式</span><span class="skillCost"><img src="/energy/Grass.png"></span><span class="skillDamage">20</span><p class="skillEffect">從自己的牌庫抽出1張卡。</p></div></div>
<td class="weakpoint"><img src="/energy/Fire.png">×2</td><td class="resist">--</td><td class="escape"><img src="/energy/Colorless.png"></td></section>
<section class="expansionColumn"><span class="alpha">H</span><span class="collectorNumber">001/001</span></section>'''

def test_official_record_retains_attack_cost_damage_hp_and_metadata():
    record=parse_definition(HTML,1)
    assert record['hp']==60 and record['attacks'][0]['cost']==['Grass']
    assert record['attacks'][0]['damage']=='20' and record['retreat']==1
    assert record['weakness']['types']==['Fire'] and record['printing']['mark']=='H'
    assert record['source'].endswith('/detail/1/') and len(record['source_sha256'])==64
    card=compile_card(record)
    assert card.attacks[0]['program']==[{'op':'draw','side':'self','count':1}]
    assert '規則寶可夢獎賞數尚未核對' in card.issues
    record['profile']['has_rule_box']=False
    card=compile_card(record);assert not card.issues and card.hp==60 and card.weakness=='Fire'

def test_scope_and_list_totals_are_checked():
    with pytest.raises(ValueError,match='範圍'):parse_definition(HTML.replace('>H<','>G<'),1)
    total,ids=parse_listing('<p class="resultNumber">2</p><p class="resultNumber">2</p><a href="/tw/card-search/detail/1/">甲</a><a href="/tw/card-search/detail/2/">乙</a>')
    assert total==2 and ids=={1:'甲',2:'乙'}
    with pytest.raises(ValueError):parse_listing('<p class="resultNumber">2</p><p class="resultNumber">3</p>')

@pytest.mark.parametrize('text,op',[('從自己的牌庫抽出3張卡。','draw'),('將這隻寶可夢恢復「30」HP。','heal'),('這隻寶可夢也受到20點傷害。','damage'),('將自己的戰鬥寶可夢與備戰寶可夢互換。','switch')])
def test_data_templates_bind_typed_parameters(text,op):
    program,unknown=compile_effect(text);assert not unknown and program[0]['op']==op
    validate_program(program)

def test_partial_catalog_cannot_be_reported_as_all_cards_complete(tmp_path):
    cards=tmp_path/'cards';cards.mkdir();record=parse_definition(HTML,1);record['profile']['has_rule_box']=False
    (cards/'TW-1.json').write_text(json.dumps(record,ensure_ascii=False),encoding='utf-8')
    index=tmp_path/'index.json';index.write_text(json.dumps({'official_total':5738,'ids':[1],'index_complete':False}),encoding='utf-8')
    report,compiled=coverage(cards,index)
    assert report['fully_compiled_printings']==1 and report['loaded_printings']==1
    assert not report['all_hij_complete'] and report['official_index_total']==5738
    assert len(report['template_ids'])>=8 and 'TW-1' in compiled

def test_template_parameters_cannot_be_executable_or_negative():
    with pytest.raises(ValueError):validate_program([{'op':'draw','side':'self','count':-1}])
    with pytest.raises(ValueError):validate_program([{'op':'choose_cards','source':'__dict__','destination':'hand','min':0,'max':1}])
    with pytest.raises(ValueError):validate_program([{'op':'if','then':[{'op':'exec'}]}])
