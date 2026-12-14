from dataclasses import replace
import json,pytest
from src.auto_support import template,support_rows
from src.models import Card
from src.training import effect_key,apply_effect,EFFECTS
from src.advanced_effects import profile,validate_search_catalogue
from src.website import parse_card_page,check_pokemon_rulebox
from src.importers import parse_rows,import_text,export_csv
from src.acquisition_probability import analyze_acquisition
from src.probability import Target
from test_effect_probability import isolated,MEGA
from test_advanced import E,RIOLU
from test_website import detail


def auto_card(text='從自己的牌庫抽出3張卡。',subtype='支援者卡'):
    return Card('new-J-card','蓋伊','J','trainer',effect_text=text,subtype=subtype)


def scenario(text='從自己的牌庫抽出3張卡。',subtype='支援者卡',first=False):
    from test_advanced import world
    cid=next(cid for cid,c in world().deck.cards.items() if c.name=='裁判')
    state=isolated({cid:1},[MEGA,E,E,E],first=first)
    state.deck.cards[cid]=replace(auto_card(text,subtype),card_id=cid)
    return state,cid


def test_new_name_and_id_get_draw_template_at_import():
    card=auto_card()
    state=parse_rows([dict(card_id=card.card_id,name=card.name,quantity=1,mark='J',kind='trainer',effect_text=card.effect_text,subtype=card.subtype)])
    assert effect_key(state.deck.cards[card.card_id])=='auto_draw'
    assert support_rows(state)[0]['status']=='已支援'
    assert template(replace(card,effect_text='從自己的牌庫抽出３張卡。'))['count']==3


@pytest.mark.parametrize('text',[
    '從自己的牌庫抽出3張卡。然後將1張卡丟棄。',
    '若對手有寶可夢，從自己的牌庫抽出3張卡。',
    '從自己的牌庫抽出3張卡。若獎賞少於3張，再抽2張。'])
def test_extra_conditions_never_partially_match(text):
    assert template(auto_card(text)) is None


def test_draw_template_enters_probability_and_respects_supporter_limit():
    state,cid=scenario()
    result=analyze_acquisition(state,[Target(frozenset({MEGA}))],samples=300)
    method=result['targets'][0]['methods'][0]
    assert .65<method['probability']<.85
    assert all(sum(step['kind']=='supporter' for step in example['steps'])==1 for example in method['examples'])
    first,cid=scenario(first=True)
    with pytest.raises(ValueError,match='先攻'):apply_effect(first,cid)
    assert analyze_acquisition(first,[Target(frozenset({MEGA}))],samples=10)['overall']['plans'][0]['probability']==0


def test_item_draw_can_be_used_first_turn_and_logs_actual_draws():
    state,cid=scenario('從自己的牌庫抽出2張卡。','物品卡',True)
    result=analyze_acquisition(state,[Target(frozenset({MEGA}))],samples=100)
    assert 0<result['overall']['plans'][0]['probability']<1
    assert all(example['steps'][0]['kind']=='item_draw' and len(example['steps'][0]['drawn'])>0 for example in result['overall']['plans'][0]['examples'])
    new=apply_effect(state,cid)
    assert sum(new.zones['hand'].values())==2 and not new.training['supporter_used']


def test_shuffle_template_and_same_text_reprint_apply_existing_mechanics():
    state,cid=scenario('將自己的手牌全部放回牌庫並重洗。然後，從牌庫抽出2張卡。')
    new=apply_effect(state,cid)
    assert sum(new.zones['hand'].values())==2 and new.training['supporter_used']
    alias=auto_card(EFFECTS['ultra_ball'][1],'物品卡')
    assert effect_key(alias)=='ultra_ball'
    assert effect_key(replace(alias,effect_text=alias.effect_text+'然後抽1張卡。')) is None


def test_same_text_search_alias_resolves_actual_search_not_only_recognition():
    from test_effect_probability import cid_for
    cid=cid_for('pokepad')
    state=isolated({cid:1},[RIOLU,E])
    state.deck.cards[cid]=replace(state.deck.cards[cid],name='同效果測試物品')
    assert effect_key(state.deck.cards[cid])=='pokepad'
    new=apply_effect(state,cid,target=RIOLU)
    assert new.zones['hand'].get(RIOLU)==1 and new.zones['discard'][cid]==state.zones['discard'][cid]+1


def test_pokemon_type_auto_import_enables_gong_without_assuming_rule_box():
    html=detail('新寶可夢',stage='基礎',subtype='招式').replace('<h3 class="commonHeader">',
         '<p class="mainInfomation"><img src="https://asia.pokemon-card.com/various_images/energy/Fighting.png"></p><h3 class="commonHeader">')
    card=parse_card_page(html,99999,'新寶可夢')
    assert profile(card)['type']=='Fighting' and profile(card)['has_rule_box'] is None
    state=parse_rows([dict(card_id=card.card_id,name=card.name,mark=card.mark,kind=card.kind,quantity=1,
         source=card.source,data_origin=card.data_origin,effect_text=card.effect_text,profile_json=card.profile_json)])
    validate_search_catalogue(state,'gong')
    with pytest.raises(ValueError):validate_search_catalogue(state,'pokepad')
    options=''.join(f'<input name="spPokemon[]" value="{key}" checked>' for key in ('6','7','8','102','103','107'))
    assert check_pokemon_rulebox(card,99999,lambda url:options+'<p class="resultNumber">0</p>') is False
    p=json.loads(card.profile_json);p['has_rule_box']=False
    state.deck.cards[card.card_id]=replace(card,profile_json=json.dumps(p))
    validate_search_catalogue(state,'pokepad')
    assert import_text(export_csv(state.deck)).deck.cards==state.deck.cards
    with pytest.raises(ValueError):replace(card,effect_text='改過的卡文').validate()


def test_full_official_import_persists_auto_metadata_and_reuses_cache(tmp_path):
    from src.website import import_website
    from test_website import fake_fetch
    options=''.join(f'<input name="spPokemon[]" value="{key}" checked>' for key in ('6','7','8','102','103','107'))
    def fetch(url):
        if 'spPokemon' in url:return options+'<p class="resultNumber">0</p>'
        html=fake_fetch(url)
        if url.endswith('/1/'):
            html=html.replace('<h3 class="commonHeader">','<p class="mainInfomation"><img src="/various_images/energy/Fighting.png"></p><h3 class="commonHeader">')
        return html
    state=import_website('aaaaaa-bbbbbb-cccccc',tmp_path,fetch=fetch)
    assert profile(state.deck.cards['TW-1'])['has_rule_box'] is False
    def cached(url):
        assert '/deck-build/' in url
        return fetch(url)
    again=import_website('aaaaaa-bbbbbb-cccccc',tmp_path,fetch=cached)
    assert again==state and len(list(tmp_path.glob('*-v3.json')))==3
