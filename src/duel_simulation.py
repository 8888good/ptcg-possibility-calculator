"""Whole-game policy trials, from setup only; policies receive public views."""
from .duel_models import new_duel
from .duel_engine import DuelEngine

def public_policy(view,actions):
    """A deterministic baseline, explicitly not an optimal opponent solver."""
    if not actions:raise ValueError('目前沒有可執行的合法行動。')
    pending=view.get('pending')
    if pending:
        options=pending['options'];kind=pending['type']
        if kind=='mulligan':return {'kind':'choose','values':[max(options)]}
        if kind=='cards':
            ordered=sorted(options,key=lambda option:(view['catalog'][option['card_id']].get('hp',0),option['card_id']),reverse=True)
            picks=[option['token'] for option in ordered[:pending['max']]]
        else:picks=options[:pending['min']]
        return {'kind':'choose','values':picks}
    ranks={'setup_active':100,'evolve':95,'ability':90,'trainer':85,'bench':80,'attach':70,'attack':60,'ready':50,'retreat':10,'end_turn':0}
    side=view['active_player'];hand={entry['token']:entry['card_id'] for player in view['players'] if isinstance(player['hand'],list) for entry in player['hand']}
    def score(action):
        value=ranks.get(action['kind'],-1)
        if action['kind']=='attack':
            active=view['players'][side]['active'];cid=active['stack'][-1]['card_id'];value+=view['catalog'][cid]['attacks'][action['index']]['damage']/10000
        if action['kind']=='attach':
            active=view['players'][side]['active']
            if active and action['target']==active['uid']:value+=1
        if action['kind']=='setup_active' and action['token'] in hand:value+=view['catalog'][hand[action['token']]]['hp']/10000
        return value
    return max(actions,key=score)

def play_match(catalog,decks,seed=1,first_player=0,max_actions=1000,policies=(public_policy,public_policy),cancel=None):
    state=new_duel(catalog,decks,seed=seed,first_player=first_player);engine=DuelEngine()
    for index in range(max_actions):
        if cancel and cancel():raise InterruptedError('雙方對戰試算已取消。')
        if state.phase in {'finished','draw'}:return state,index
        if state.pending:side=state.pending['player']
        elif state.phase=='setup':side=next(side for side,p in enumerate(state.players) if not p.setup_done)
        else:side=state.active_player
        action=policies[side](state.public_view(side),engine.legal_actions(state,side))
        state=engine.act(state,side,action)
    return state,max_actions

def analyze_matches(catalog,decks,samples=100,seed=1,max_actions=1000,cancel=None):
    if type(samples) is not int or not 1<=samples<=20000:raise ValueError('試算次數須為1至20000。')
    wins=[0,0];draws=incomplete=0;actions=0
    for index in range(samples):
        state,count=play_match(catalog,decks,seed=seed+index,first_player=index%2,max_actions=max_actions,cancel=cancel)
        actions+=count
        if state.phase=='finished':wins[state.winner]+=1
        elif state.phase=='draw':draws+=1
        else:incomplete+=1
    return {'samples':samples,'seed':seed,'policy':'public_baseline','optimality_proven':False,
        'scope':'whole_game_from_setup','wins':wins,'draws':draws,'incomplete':incomplete,
        'win_probability':[value/samples for value in wins] if not incomplete else None,
        'win_probability_bounds':[[value/samples,(value+incomplete)/samples] for value in wins],
        'mean_actions':actions/samples,'note':'僅針對已完整編譯卡牌與固定公開資訊政策；不代表最佳策略或未實裝卡牌的勝率。'}
