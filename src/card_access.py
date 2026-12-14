"""Card categories and the public supporter allowance, without guessing text."""
def category(card):
    if card.kind in {'basic_pokemon','pokemon'}:
        return '寶可夢'
    if card.kind in {'basic_energy','special_energy'}:
        return '能量'
    return {'物品卡':'物品','寶可夢道具':'道具','競技場卡':'競技場','支援者卡':'支援者'}.get(card.subtype,'未確認種類')


def supporter_slot(state, context=None):
    t = state.training or context or {}
    if t.get('game_over'):
        return False,'牌局已結束'
    if t.get('turn',1)<1:
        return False,'尚未開始回合'
    if t.get('supporter_used'):
        return False,'本回合已使用支援者'
    if t.get('turn',1)==1 and t.get('first_player',False):
        return False,'先攻首回合不能使用支援者'
    return True,'本回合還有1次支援者使用機會'
