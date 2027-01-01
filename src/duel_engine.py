"""Transactional two-player rules and a closed, reusable effect interpreter."""
from collections import Counter
from copy import deepcopy
from .duel_models import DuelPokemon
from .duel_templates import validate_program

class DuelRulesError(ValueError):pass

def side_of(owner,side):return owner if side=='self' else 1-owner if side=='opponent' else int(side)

def matches(card,kind):
    return (kind=='any' or kind=='pokemon' and card.pokemon or kind=='basic_pokemon' and card.kind=='basic_pokemon'
        or kind=='basic_energy' and card.kind=='basic_energy' or kind=='energy' and card.kind in {'basic_energy','special_energy'}
        or kind=='supporter' and card.subtype=='支援者卡' or kind=='item' and card.subtype=='物品卡'
        or kind=='tool' and card.subtype=='寶可夢道具' or kind=='stadium' and card.subtype=='競技場卡')

class DuelEngine:
    def legal_actions(self,state,player):
        """Describe public actions without running effects or inspecting a deck."""
        if player not in {0,1} or state.phase in {'finished','draw'}:return []
        if state.pending:
            pending=state.pending
            return [{'kind':'choose','choices':list(pending['options']),'minimum':pending['min'],'maximum':pending['max']}] if player==pending['player'] else []
        p=state.players[player];actions=[]
        if state.phase=='setup':
            if p.setup_done:return []
            for token in p.hand:
                if state.card(token).kind!='basic_pokemon':continue
                if not p.active:actions.append({'kind':'setup_active','token':token})
                if len(p.bench)<self.bench_limit(state,player):actions.append({'kind':'bench','token':token})
            if p.active:actions.append({'kind':'ready'})
            return actions
        if state.phase!='main' or player!=state.active_player:return []
        for token in p.hand:
            card=state.card(token)
            if card.issues:continue
            if card.kind=='basic_pokemon' and len(p.bench)<self.bench_limit(state,player):actions.append({'kind':'bench','token':token})
            elif card.kind=='pokemon' and p.turns>1:
                for pokemon in p.board():
                    if card.evolves_from==state.card(pokemon.stack[-1]).name and pokemon.entered_turn!=state.turn and pokemon.evolved_turn!=state.turn:actions.append({'kind':'evolve','token':token,'target':pokemon.uid})
            elif card.kind in {'basic_energy','special_energy'} and not p.usage.get('energy'):
                actions.extend({'kind':'attach','token':token,'target':pokemon.uid} for pokemon in p.board())
            elif card.kind=='trainer' and card.subtype in {'物品卡','支援者卡'}:
                if card.subtype=='支援者卡' and (p.usage.get('supporter') or player==state.first_player and p.turns==1):continue
                try:self._require_effect(state,player,card.program,exclude=token)
                except DuelRulesError:continue
                actions.append({'kind':'trainer','token':token})
        for pokemon in p.board():
            for index,ability in enumerate(state.card(pokemon.stack[-1]).abilities):
                if p.usage.get(f'ability:{pokemon.stack[-1]}:{index}'):continue
                try:self._require_effect(state,player,ability['program'])
                except DuelRulesError:continue
                actions.append({'kind':'ability','source':pokemon.uid,'index':index})
        if p.active:
            active=p.active
            if not active.conditions&{'asleep','paralyzed'} and not (player==state.first_player and p.turns==1) and active.markers.get('cannot_attack_turn')!=state.turn:
                actions.extend({'kind':'attack','index':index} for index,attack in enumerate(state.card(active.stack[-1]).attacks) if self.payable(state,active,attack['cost']))
            if not p.usage.get('retreat') and not active.conditions&{'asleep','paralyzed'} and self.payable(state,active,['Colorless']*state.card(active.stack[-1]).retreat):
                actions.extend({'kind':'retreat','target':pokemon.uid} for pokemon in p.bench)
        return [*actions,{'kind':'end_turn'}]

    def act(self,state,player,action):
        """Failed actions cannot change the caller's state, RNG or paid costs."""
        state.validate()
        if state.phase in {'finished','draw'}:raise DuelRulesError('對戰已結束。')
        new=state.clone();kind=action.get('kind')
        if new.pending:
            if player!=new.pending['player'] or kind!='choose':raise DuelRulesError('請由指定玩家先完成目前選擇。')
            self._choose(new,action.get('values',[]));self._run(new);self._settle(new);new.validate();return new
        if new.phase=='setup':
            self._setup(new,player,action);new.validate();return new
        if player!=new.active_player or new.phase!='main':raise DuelRulesError('目前不是這位玩家的操作時間。')
        p=new.players[player]
        if kind=='bench':self._bench(new,player,action['token'])
        elif kind=='evolve':self._evolve(new,player,action['token'],action['target'])
        elif kind=='attach':self._attach(new,player,action['token'],action['target'])
        elif kind=='retreat':self._retreat(new,player,action['target'],action.get('discard'))
        elif kind=='trainer':self._trainer(new,player,action['token'])
        elif kind=='ability':self._ability(new,player,action['source'],action.get('index',0))
        elif kind=='attack':self._attack(new,player,action.get('index',0))
        elif kind=='end_turn':self._end_turn(new)
        else:raise DuelRulesError('未知的對戰行動。')
        self._run(new);self._settle(new);new.validate();return new

    def _setup(self,s,side,action):
        if side not in {0,1}:raise DuelRulesError('未知玩家。')
        p=s.players[side]
        if p.setup_done:raise DuelRulesError('此玩家已完成準備。')
        if action['kind'] in {'setup_active','bench'}:
            token=action['token'];self._in_hand(s,side,token)
            if s.card(token).kind!='basic_pokemon':raise DuelRulesError('準備階段只能放置基礎寶可夢。')
            if action['kind']=='setup_active':
                if p.active:raise DuelRulesError('戰鬥場已有寶可夢。')
                p.hand.remove(token);p.active=DuelPokemon(token,[token],entered_turn=0)
            else:self._bench(s,side,token)
        elif action['kind']=='ready':
            if not p.active:raise DuelRulesError('請先放置戰鬥寶可夢。')
            p.setup_done=True
            if all(player.setup_done for player in s.players):
                # Mulligan compensation is optional and chosen only after both
                # valid hands and the face-down initial field are established.
                options=[]
                for who,other in enumerate(s.players):
                    count=max(0,s.players[1-who].mulligans-other.mulligans)
                    if count:options.append({'side':who,'maximum':count})
                s.markers['mulligan_compensation']=options
                self._next_compensation(s)
        else:raise DuelRulesError('請先配置起手戰鬥場並完成準備。')

    def _next_compensation(self,s):
        rows=s.markers.get('mulligan_compensation',[])
        if rows:
            row=rows.pop(0);s.pending={'type':'mulligan','player':row['side'],'options':list(range(min(row['maximum'],len(s.players[row['side']].deck))+1)),'min':1,'max':1,'title':'選擇因對手重抽而額外抽取的張數'}
        else:s.phase='main';self._begin_turn(s)

    def _begin_turn(self,s):
        p=s.players[s.active_player];s.turn+=1;p.turns+=1;p.usage={}
        s.record('turn_started',player=s.active_player)
        if not p.deck:self._win(s,1-s.active_player,'回合開始時無法抽牌');return
        self._draw(s,s.active_player,1)

    def _in_hand(self,s,side,token):
        if token not in s.players[side].hand:raise DuelRulesError('這張卡不在該玩家手牌中。')
        if s.card(token).issues:raise DuelRulesError('此卡尚有未完成的效果，不能假定其規則已實裝。')

    def _bench(self,s,side,token):
        p=s.players[side];self._in_hand(s,side,token)
        if s.card(token).kind!='basic_pokemon' or len(p.bench)>=self.bench_limit(s,side):raise DuelRulesError('只能將基礎寶可夢放入空備戰位置。')
        p.hand.remove(token);p.bench.append(DuelPokemon(token,[token],entered_turn=s.turn));s.record('benched',player=side,card_id=s.cards[token],pokemon=token)

    def bench_limit(self,s,side):return s.markers.get('bench_limit',{}).get(str(side),5)

    def _evolve(self,s,side,token,target):
        self._in_hand(s,side,token);owner,pokemon=s.pokemon(target);c=s.card(token);previous=s.card(pokemon.stack[-1])
        p=s.players[side]
        if owner!=side or c.kind!='pokemon' or c.evolves_from!=previous.name:raise DuelRulesError('進化來源不符。')
        if p.turns<=1 or pokemon.entered_turn==s.turn or pokemon.evolved_turn==s.turn:raise DuelRulesError('自己首回合或本回合剛進場／進化的寶可夢不能再進化。')
        p.hand.remove(token);pokemon.stack.append(token);pokemon.conditions.clear();pokemon.markers.clear();pokemon.evolved_turn=s.turn
        s.record('evolved',player=side,card_id=c.card_id,pokemon=target)

    def energy_units(self,s,pokemon):
        units=[]
        for token in pokemon.energy:
            card=s.card(token)
            if card.kind=='basic_energy':units.append((token,{card.basic_energy}))
            else:raise DuelRulesError('特殊能量的提供規則尚未完成。')
        return units

    def payable(self,s,pokemon,cost,tokens=None):
        units=self.energy_units(s,pokemon)
        if tokens is not None:units=[row for row in units if row[0] in tokens]
        if len(units)<len(cost):return False
        wanted=Counter(e for e in cost if e!='Colorless')
        # This matching also supports future multi-type energy providers.
        def match(rows,needs):
            if not needs:return True
            energy=next(iter(needs))
            for i,(_,types) in enumerate(rows):
                if energy not in types:continue
                rest=needs.copy();rest[energy]-=1
                if not rest[energy]:del rest[energy]
                if match(rows[:i]+rows[i+1:],rest):return True
            return False
        return match(units,wanted)

    def _attach(self,s,side,token,target):
        self._in_hand(s,side,token);p=s.players[side];owner,pokemon=s.pokemon(target)
        if owner!=side or s.card(token).kind not in {'basic_energy','special_energy'}:raise DuelRulesError('請選擇手牌能量與自己的寶可夢。')
        if p.usage.get('energy'):raise DuelRulesError('本回合已使用一般附能。')
        p.hand.remove(token);pokemon.energy.append(token);p.usage['energy']=True;s.record('energy_attached',player=side,card_id=s.cards[token],pokemon=target)

    def _retreat(self,s,side,target,discard=None):
        p=s.players[side];active=p.active
        if p.usage.get('retreat') or not active or active.conditions&{'asleep','paralyzed'}:raise DuelRulesError('目前不能撤退。')
        replacement=next((pokemon for pokemon in p.bench if pokemon.uid==target),None)
        if not replacement:raise DuelRulesError('請選擇自己的備戰寶可夢。')
        cost=s.card(active.stack[-1]).retreat
        if discard is None and cost:
            if not self.payable(s,active,['Colorless']*cost):raise DuelRulesError('撤退能量不足。')
            s.pending={'type':'retreat','player':side,'target':target,'options':list(active.energy),'min':cost,'max':cost,'title':'選擇撤退要丟棄的能量'};return
        discard=discard or []
        if len(set(discard))!=len(discard) or any(token not in active.energy for token in discard):raise DuelRulesError('撤退代價能量不正確。')
        if not self.payable(s,active,['Colorless']*cost,discard) or any(self.payable(s,active,['Colorless']*cost,[t for t in discard if t!=token]) for token in discard):raise DuelRulesError('請支付足夠且不多餘的撤退能量。')
        for token in discard:active.energy.remove(token);p.discard.append(token)
        self._switch(s,side,target);p.usage['retreat']=True;s.record('retreated',player=side,discard=discard)

    def _switch(self,s,side,target):
        p=s.players[side];replacement=next((pokemon for pokemon in p.bench if pokemon.uid==target),None)
        if not replacement:raise DuelRulesError('沒有指定的備戰寶可夢。')
        old=p.active;p.bench.remove(replacement);p.active=replacement
        if old:old.conditions.clear();old.markers.clear();p.bench.append(old)
        s.record('switched',player=side,pokemon=target)

    def _trainer(self,s,side,token):
        self._in_hand(s,side,token);p=s.players[side];card=s.card(token)
        if card.kind!='trainer':raise DuelRulesError('這張卡不是訓練家。')
        if card.subtype=='支援者卡':
            if p.usage.get('supporter') or (side==s.first_player and p.turns==1):raise DuelRulesError('先攻首回合或本回合已使用支援者。')
            p.usage['supporter']=True
        if card.subtype in {'競技場卡','寶可夢道具'}:raise DuelRulesError('尚未結算的持續效果不能當作普通物品使用。')
        self._require_effect(s,side,card.program,exclude=token)
        p.hand.remove(token);p.discard.append(token);s.record('trainer_used',player=side,card_id=card.card_id)
        self._resolve(s,side,token,list(card.program))

    def _require_effect(self,s,side,program,exclude=None):
        if not program:raise DuelRulesError('沒有可執行的完整效果。')
        first=program[0];p=s.players[side]
        if first['op']=='draw' and (not p.deck or first.get('until',len(p.hand)+1)<=len(p.hand)):raise DuelRulesError('目前無法產生抽牌效果。')
        if first['op']=='switch' and not p.bench:raise DuelRulesError('沒有可交換的備戰寶可夢。')
        if first['op']=='choose_cards':
            pool=getattr(p,first['source']);available=[token for token in pool if token!=exclude and matches(s.card(token),first.get('filter','any'))]
            if first['source']=='deck' and not pool:raise DuelRulesError('牌庫沒有可查看的卡牌。')
            if first['source']!='deck' and (not available or len(available)<first.get('min',0)):raise DuelRulesError('目前沒有足夠的合法選擇。')

    def _ability(self,s,side,uid,index):
        owner,pokemon=s.pokemon(uid)
        if owner!=side:raise DuelRulesError('不能使用對手的特性。')
        card=s.card(pokemon.stack[-1])
        if type(index) is not int or not 0<=index<len(card.abilities):raise DuelRulesError('找不到指定特性。')
        ability=card.abilities[index];key=f'ability:{pokemon.stack[-1]}:{index}'
        if s.players[side].usage.get(key):raise DuelRulesError('本回合已使用這個特性。')
        self._require_effect(s,side,ability['program']);s.players[side].usage[key]=True
        s.record('ability_used',player=side,pokemon=uid,name=ability['name']);self._resolve(s,side,pokemon.stack[-1],ability['program'],source=uid)

    def _attack(self,s,side,index):
        p=s.players[side];pokemon=p.active
        if not pokemon or not s.players[1-side].active:raise DuelRulesError('雙方必須有戰鬥寶可夢。')
        if side==s.first_player and p.turns==1:raise DuelRulesError('先攻首回合不能使用招式。')
        if pokemon.conditions&{'asleep','paralyzed'} or pokemon.markers.get('cannot_attack_turn')==s.turn:raise DuelRulesError('寶可夢目前不能使用招式。')
        attacks=s.card(pokemon.stack[-1]).attacks
        if type(index) is not int or not 0<=index<len(attacks):raise DuelRulesError('找不到指定招式。')
        attack=attacks[index]
        if not self.payable(s,pokemon,attack['cost']):raise DuelRulesError('招式所需能量不足。')
        s.record('attack_used',player=side,pokemon=pokemon.uid,name=attack['name'])
        if 'confused' in pokemon.conditions and not s.coin():
            pokemon.damage+=30;s.record('confusion_failed',player=side);self._resolve(s,side,pokemon.stack[-1],[{'op':'end_turn'}],source=pokemon.uid);return
        program=[{'op':'damage','target':'defender','amount':attack['damage'],'weakness':True},*attack['program'],{'op':'end_turn'}]
        self._resolve(s,side,pokemon.stack[-1],program,source=pokemon.uid)

    def _resolve(self,s,side,token,program,source=None):
        validate_program(program);s.resolution={'owner':side,'token':token,'source':source,'queue':deepcopy(program),'vars':{}}

    def _draw(self,s,side,count):
        p=s.players[side];amount=min(max(0,count),len(p.deck));drawn=p.deck[:amount];del p.deck[:amount];p.hand.extend(drawn)
        s.record('cards_drawn',player=side,count=amount,cards=drawn,card_ids=[s.cards[token] for token in drawn],private_to=side)

    def _target(self,s,resolution,name):
        if name=='source':return s.pokemon(resolution['source'])
        side=resolution['owner'] if name=='self_active' else 1-resolution['owner']
        pokemon=s.players[side].active
        if not pokemon:raise DuelRulesError('沒有對應的戰鬥寶可夢。')
        return side,pokemon

    def _run(self,s):
        while s.resolution and not s.pending and s.phase not in {'finished','draw'}:
            resolution=s.resolution
            if not resolution['queue']:s.resolution=None;break
            step=resolution['queue'].pop(0);op=step['op'];owner=resolution['owner'];side=side_of(owner,step.get('side','self'));p=s.players[side]
            if op=='draw':self._draw(s,side,max(0,step['until']-len(p.hand)) if 'until' in step else step['count'])
            elif op=='shuffle':s.shuffle(p.deck);s.record('deck_shuffled',player=side)
            elif op in {'hand_to_deck','discard_hand'}:
                target=p.deck if op=='hand_to_deck' else p.discard;target.extend(p.hand);p.hand=[];s.record(op,player=side)
            elif op=='choose_cards':
                cards=[token for token in getattr(p,step['source']) if matches(s.card(token),step.get('filter','any'))]
                minimum=step.get('min',0);maximum=min(step['max'],len(cards))
                if minimum>maximum:raise DuelRulesError('效果所需選擇不足。')
                if step['source']=='deck':s.record('deck_inspected',player=side,private_to=side)
                s.pending={'type':'cards','player':side,'options':cards,'min':minimum,'max':maximum,'step':step,'title':'選擇效果要移動的卡牌','private':step['source']=='deck'}
            elif op in {'damage','heal','status','knock_out','mark'}:
                who,pokemon=self._target(s,resolution,step.get('target','defender'));card=s.card(pokemon.stack[-1])
                if op=='damage':
                    amount=step['amount']
                    if step.get('weakness'):
                        source=s.card(s.pokemon(resolution['source'])[1].stack[-1]);amount+=pokemon.markers.get('damage_increase',0)
                        if source.element==card.weakness:amount*=card.weakness_multiplier
                        if source.element==card.resistance:amount-=card.resistance_amount
                    amount=max(0,amount);pokemon.damage+=amount;s.record('damage',player=who,pokemon=pokemon.uid,amount=amount)
                elif op=='heal':pokemon.damage=max(0,pokemon.damage-step['amount'])
                elif op=='knock_out':pokemon.damage=max(pokemon.damage,card.hp)
                elif op=='status':
                    for condition in step['conditions']:
                        if condition in {'asleep','paralyzed','confused'}:pokemon.conditions-={'asleep','paralyzed','confused'}
                        pokemon.conditions.add(condition)
                elif step['key']=='cannot_attack_next':pokemon.markers['cannot_attack_turn']=s.turn+2
                else:pokemon.markers[step['key']]=step['value']
            elif op=='coin':
                heads=sum(s.coin() for _ in range(step.get('count',1)));resolution['vars'][step.get('bind','heads')]=heads
                s.record('coin_flipped',player=owner,heads=heads,count=step.get('count',1))
                resolution['queue'][:0]=deepcopy(step.get('then',[]) if heads else step.get('else',[]))
            elif op=='if':resolution['queue'][:0]=deepcopy(step.get('then',[]) if resolution['vars'].get(step['variable'])==step.get('equals',True) else step.get('else',[]))
            elif op=='switch':
                options=[pokemon.uid for pokemon in p.bench]
                if options:s.pending={'type':'switch','player':side,'options':options,'min':1,'max':1,'title':'選擇新的戰鬥寶可夢'}
            elif op=='mill':p.discard.extend(p.deck[:step['count']]);del p.deck[:step['count']]
            elif op=='end_turn':
                s.markers['end_after_resolution']=True
            else:raise DuelRulesError('尚未實作的效果模板指令：'+op)
        if not s.resolution and not s.pending and s.markers.pop('end_after_resolution',False):
            self._settle(s)
            if not s.pending and s.phase not in {'finished','draw'}:self._end_turn(s)
            else:s.markers['end_after_settle']=True

    def _choose(self,s,values):
        pending=s.pending
        if not isinstance(values,list) or len(set(values))!=len(values) or not pending['min']<=len(values)<=pending['max'] or any(value not in pending['options'] for value in values):raise DuelRulesError('選擇數量或內容不合法。')
        s.pending=None;side=pending['player'];p=s.players[side];kind=pending['type']
        if kind=='cards':
            step=pending['step'];source=getattr(p,step['source']);target=getattr(p,step['destination'])
            for token in values:source.remove(token);target.append(token)
            s.record('cards_moved',player=side,source=step['source'],destination=step['destination'],cards=values,card_ids=[s.cards[token] for token in values],private_to=side if step['destination']=='hand' and step['source']=='prizes' else None)
        elif kind in {'switch','promote'}:self._switch(s,side,values[0])
        elif kind=='retreat':self._retreat(s,side,pending['target'],values)
        elif kind=='prizes':
            for token in values:p.prizes.remove(token);p.hand.append(token)
            s.record('prizes_taken',player=side,count=len(values))
        elif kind=='mulligan':self._draw(s,side,values[0]);self._next_compensation(s)
        else:raise DuelRulesError('未知選擇階段。')

    def _settle(self,s):
        if s.pending or s.resolution or s.phase in {'setup','finished','draw'}:return
        # KO all affected Pokemon before comparing simultaneous win conditions.
        if 'prize_queue' not in s.markers:
            rewards=[0,0];knocked=[]
            for side,p in enumerate(s.players):
                for pokemon in list(p.board()):
                    if pokemon.damage<s.card(pokemon.stack[-1]).hp:continue
                    rewards[1-side]+=s.card(pokemon.stack[-1]).prizes;p.discard.extend(pokemon.tokens());knocked.append((side,pokemon.uid))
                    if p.active is pokemon:p.active=None
                    else:p.bench.remove(pokemon)
            if knocked:s.record('knockouts',pokemon=knocked)
            s.markers['prize_queue']=[{'side':side,'count':min(rewards[side],len(s.players[side].prizes))} for side in (s.active_player,1-s.active_player) if rewards[side]]
        queue=s.markers['prize_queue']
        if queue:
            award=queue.pop(0);side=award['side'];count=award['count']
            if count:s.pending={'type':'prizes','player':side,'options':list(s.players[side].prizes),'min':count,'max':count,'title':'選擇要取得的獎賞卡','private':True};return
        s.markers.pop('prize_queue',None)
        scores=[int(not p.prizes)+int(not s.players[1-side].board()) for side,p in enumerate(s.players)]
        if any(scores):
            if scores[0]==scores[1]:s.phase='draw';s.result='同時達成相同數量勝利條件，須進行決勝局';s.record('draw')
            else:self._win(s,int(scores[1]>scores[0]),'獎賞或對方場上已無寶可夢')
            return
        for side in (s.active_player,1-s.active_player):
            p=s.players[side]
            if not p.active and p.bench:
                s.pending={'type':'promote','player':side,'options':[pokemon.uid for pokemon in p.bench],'min':1,'max':1,'title':'選擇新的戰鬥寶可夢'};return
        if s.markers.pop('end_after_settle',False):self._end_turn(s)
        elif s.phase=='checkup':self._finish_checkup(s)

    def _end_turn(self,s):
        # Pokemon Checkup affects both players; poison and burn may coexist.
        ending=s.active_player
        for side,p in enumerate(s.players):
            pokemon=p.active
            if not pokemon:continue
            if 'poisoned' in pokemon.conditions:pokemon.damage+=10
            if 'burned' in pokemon.conditions:
                pokemon.damage+=20
                if s.coin():pokemon.conditions.remove('burned')
            if 'asleep' in pokemon.conditions and s.coin():pokemon.conditions.remove('asleep')
            if side==ending:pokemon.conditions.discard('paralyzed')
        s.record('pokemon_checkup');s.markers['next_player']=1-ending;s.phase='checkup'
        self._settle(s)
        if not s.pending and s.phase not in {'finished','draw'}:self._finish_checkup(s)

    def _finish_checkup(self,s):
        if s.phase=='checkup' and 'next_player' in s.markers:
            s.active_player=s.markers.pop('next_player');s.phase='main';self._begin_turn(s)

    def _win(self,s,winner,reason):
        s.winner=winner;s.result=reason;s.phase='finished';s.pending=None;s.resolution=None;s.record('game_won',player=winner,reason=reason)
