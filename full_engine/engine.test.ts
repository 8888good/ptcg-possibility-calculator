import test from 'node:test';
import assert from 'node:assert/strict';
import { catalog,manager } from './catalog';
import { DuelSession } from './session';
import { Store } from './vendor/twinleaf/game/store/store';
import { Player } from './vendor/twinleaf/game/store/state/player';
import { PokemonCardList } from './vendor/twinleaf/game/store/state/pokemon-card-list';
import { CardList } from './vendor/twinleaf/game/store/state/card-list';
import { GamePhase } from './vendor/twinleaf/game/store/state/state';
import { SuperType,SpecialCondition,Stage } from './vendor/twinleaf/game/store/card/card-types';
import { AttackEffect,MoveCardsEffect } from './vendor/twinleaf/game/store/effects/game-effects';
import { PutDamageEffect } from './vendor/twinleaf/game/store/effects/attack-effects';
import { PlayCardAction } from './vendor/twinleaf/game/store/actions/play-card-action';
import { AttackAction,PassTurnAction,UseAbilityAction } from './vendor/twinleaf/game/store/actions/game-actions';
import { ShuffleDeckPrompt } from './vendor/twinleaf/game/store/prompts/shuffle-prompt';
import { OrderCardsPrompt } from './vendor/twinleaf/game/store/prompts/order-cards-prompt';
import { Card } from './vendor/twinleaf/game/store/card/card';
import { ResolvePromptAction } from './vendor/twinleaf/game/store/actions/resolve-prompt-action';
import { BoardEffect,CardType } from './vendor/twinleaf/game/store/card/card-types';
import sharedDefinitions from '../config/shared_card_effects.json';
import { PowerEffect } from './vendor/twinleaf/game/store/effects/game-effects';
import { EndTurnEffect } from './vendor/twinleaf/game/store/effects/game-phase-effects';
import { instantiateTemplate } from './effect_templates';
import { applySharedEffects } from './shared_effects';

const basics=catalog.cards.filter(c=>c.energyType==='BASIC');
const vanilla=catalog.cards.filter(c=>c.stage==='BASIC'&&!c.abilities.length&&c.mark==='H'&&!c.implementation.needsAudit).slice(0,8);
const deck=vanilla.flatMap(c=>Array(4).fill(c.key)).concat(Array(28).fill(basics[0].key));
test('one family executes different discard/draw counts for synthetic Trainers',()=>{
  for(const [cost,draw] of [[0,1],[1,2],[2,4],[3,6]]){
    const f=fixture();f.active(0,vanilla[0].key);f.active(1,vanilla[1].key);
    const c:any=f.make(catalog.cards.find(c=>c.name==='Carmine')!.key);
    c.text=`Discard ${cost} cards from your hand. Then, draw ${draw} cards.`;
    applySharedEffects(c,[{key:c.fullName,scope:'trainer',template:'shared-discard-draw',parameters:{discard_mode:'choose',discard_count:cost,draw_count:draw},expected_text:c.text}]);
    f.p.hand.cards=[c,...basics.slice(0,3).map(c=>f.make(c.key))];
    f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0}));
    drain(f.store,p=>p.type==='Choose cards'?p.cards.cards.map((_:any,i:number)=>i).filter((i:number)=>!p.options.blocked.includes(i)).slice(0,cost):undefined);
    assert.equal(f.p.hand.cards.length,3-cost+draw);assert.equal(f.p.deck.cards.length,20-draw);
    assert.equal(f.p.discard.cards.length,cost+1);
  }
});
test('parameter validation rejects invalid values and undefined fields',()=>{
  for(const p of [{discard_count:-1},{draw_count:true},{draw_count:61},{draw_count:1.5},{execute:'anything'}]){
    assert.throws(()=>instantiateTemplate({template:'shared-discard-draw',parameters:p}));
  }
});
test('every shared native binding installs the same pinned effect program',()=>{
  for(const row of sharedDefinitions.native_bindings){
    const card=catalog.cards.find(c=>c.key===row.key);assert.ok(card,row.key);
    assert.ok(card.implementation.templates.includes(row.template),row.key);
  }
});
test('shared Carmine permits first turn and discards the actual hand before drawing five',()=>{
  const f=fixture();f.state.turn=1;f.active(0,vanilla[0].key);f.active(1,vanilla[1].key);
  const card=catalog.cards.find(c=>c.name==='Carmine'&&c.implementation.templates.some(t=>t.startsWith('shared-')))!;
  const source=f.make(card.key),other=f.make(vanilla[2].key);f.p.hand.cards=[source,other];
  f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0}));drain(f.store);
  assert.equal(f.p.hand.cards.length,5);assert.equal(f.p.deck.cards.length,15);
  assert.ok(f.p.discard.cards.includes(other));assert.ok(f.p.discard.cards.includes(source));
  f.p.hand.cards.push(f.make(card.key));assert.throws(()=>f.store.dispatch(new PlayCardAction(1,5,{player:2,slot:1,index:0})));
});
test('shared Lacey draws four or eight according to actual opponent prizes',()=>{
  const card=catalog.cards.find(c=>c.name==='Lacey'&&c.implementation.templates.some(t=>t.startsWith('shared-')))!;
  for(const [prizes,draw] of [[6,4],[3,8]]){
    const f=fixture();f.active(0,vanilla[0].key);f.active(1,vanilla[1].key);
    f.o.prizes.slice(prizes).forEach(pile=>pile.moveTo(f.o.discard));
    f.p.hand.cards=[f.make(card.key),f.make(basics[1].key)];
    f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0}));drain(f.store);
    assert.equal(f.p.hand.cards.length,draw);assert.equal(f.p.deck.cards.length,21-draw);
    assert.equal(f.p.discard.cards.filter(c=>c.fullName===card.key).length,1);
  }
});
test('shared pure draw powers use physical copies and reset next turn',()=>{
  const card=catalog.cards.find(c=>c.name==='Rapidash'&&c.implementation.templates.some(t=>t.startsWith('shared-')))!;
  const f=fixture(),first=f.active(0,card.key);f.active(1,vanilla[0].key);
  const second=f.make(card.key);f.p.bench[0].cards=[second];
  f.store.dispatch(new UseAbilityAction(1,card.abilities[0].name,{player:2,slot:1,index:0}));drain(f.store);
  assert.equal(f.p.hand.cards.length,1);
  assert.ok(f.p.active.boardEffect.includes(BoardEffect.ABILITY_USED));
  assert.throws(()=>{f.store.dispatch(new UseAbilityAction(1,card.abilities[0].name,{player:2,slot:1,index:0}));drain(f.store);});
  f.store.dispatch(new UseAbilityAction(1,card.abilities[0].name,{player:2,slot:2,index:0}));drain(f.store);
  assert.equal(f.p.hand.cards.length,2);
  f.store.reduceEffect(f.state,new EndTurnEffect(f.p));
  f.store.reduceEffect(f.state,new PowerEffect(f.p,(first as any).powers[0],first as any));
  assert.equal(f.p.hand.cards.length,3);
});
test('shared Run Errand is active only and shared across all copies',()=>{
  const card=catalog.cards.find(c=>c.name==='Mega Kangaskhan ex'&&c.implementation.templates.some(t=>t.startsWith('shared-')))!;
  const f=fixture(),a=f.active(0,card.key);f.active(1,vanilla[0].key);
  const b=f.make(card.key);f.p.bench[0].cards=[b];
  assert.throws(()=>f.store.reduceEffect(f.state,new PowerEffect(f.p,(b as any).powers[0],b as any)));
  f.store.reduceEffect(f.state,new PowerEffect(f.p,(a as any).powers[0],a as any));
  assert.equal(f.p.hand.cards.length,2);
  f.p.active.cards=[b];f.p.bench[0].cards=[a];
  assert.throws(()=>f.store.reduceEffect(f.state,new PowerEffect(f.p,(b as any).powers[0],b as any)));
});
test('shared Trade and Ripen Charge discard exact hand costs before drawing',()=>{
  for(const [name,cost,draw] of [["N's Zoroark ex",1,2],["Team Rocket's Porygon-Z",2,1]] as const){
    const card=catalog.cards.find(c=>c.name===name&&c.implementation.templates.some(t=>t.startsWith('shared-')))!;
    const f=fixture();f.active(0,card.key);f.active(1,vanilla[0].key);
    f.p.hand.cards=[f.make(basics[0].key),f.make(basics[1].key),f.make(basics[2].key)];
    const discarded=f.p.hand.cards.slice(0,cost);
    f.store.dispatch(new UseAbilityAction(1,card.abilities[0].name,{player:2,slot:1,index:0}));
    drain(f.store,p=>p.type==='Choose cards'?Array.from({length:cost},(_,i)=>i):undefined);
    assert.equal(f.p.hand.cards.length,3-cost+draw);assert.equal(f.p.deck.cards.length,20-draw);
    assert.ok(discarded.every(c=>f.p.discard.cards.includes(c)));
    assert.throws(()=>{f.store.dispatch(new UseAbilityAction(1,card.abilities[0].name,{player:2,slot:1,index:0}));drain(f.store);});
  }
});
function finishSetup(s:DuelSession){
  for(let n=0;n<200;n++){
    const view=s.view(0);if(!view.waitingSeats.length)return;
    const seat=view.waitingSeats[0],p=s.view(seat).prompts[0];let result:any;
    if(p.type==='Confirm')result=true;
    else if(p.type==='Choose cards')result=p.cards.filter((c:any)=>c.eligible).slice(0,p.options.min).map((c:any)=>c.index);
    else if(p.type==='Select')result=0;
    else if(['Show mulligan','Show cards','Alert'].includes(p.type))result=true;
    else throw Error('Unanswered setup '+p.type);
    s.act({kind:'resolve',seat,prompt:p.id,result});
  }
  throw Error('Setup did not finish');
}
function fixture(){
  const store=new Store({onStateChange:()=>{}});const state=store.state;
  state.phase=GamePhase.PLAYER_TURN;state.turn=3;state.activePlayer=0;
  const make=(key:string)=>{const c=manager.getCardByName(key)!;assert.ok(c,key);c.id=state.cardNames.length;state.cardNames.push(key);return c;};
  for(let i=0;i<2;i++){
    const p=new Player();p.id=i+1;p.name='P'+(i+1);
    p.bench=Array.from({length:5},()=>new PokemonCardList());p.prizes=Array.from({length:6},()=>new CardList());
    for(let j=0;j<20;j++)p.deck.cards.push(make(basics[0].key));
    p.prizes.forEach(prize=>prize.cards.push(make(basics[0].key)));
    state.players.push(p);
  }
  function active(seat:number,key:string){const c=make(key);const p=state.players[seat];p.active.cards=[c];p.active.hp=(c as any).hp;p.active.pokemonPlayedTurn=0;return c;}
  return {store,state,make,active,p:state.players[0],o:state.players[1]};
}
function drain(store:Store,choose?:(p:any)=>any){
  for(let i=0;i<200;i++){
    const p:any=store.state.prompts.find(p=>p.result===undefined);if(!p)return;
    let raw=choose?.(p);
    if(raw===undefined){
      if(p.type==='Shuffle deck'){
        const player=store.state.players.find(x=>x.id===p.playerId)!;
        raw=player.deck.cards.map((_:any,i:number)=>i);
      }else if(p.type==='WaitPrompt'||p.type==='Show cards'||p.type==='Confirm cards'||p.type==='Alert')raw=true;
      else if(p.type==='Coin flip')raw=false;
      else if(p.type==='Choose prize')raw=Array.from({length:p.options.count},(_,i)=>i);
      else throw Error('Unhandled '+p.type+' '+p.message);
    }
    const decoded=p.decode(raw,store.state);assert.equal(p.validate(decoded,store.state),true,p.type);
    store.dispatch(new ResolvePromptAction(p.id,decoded));
  }
  throw Error('Prompt loop');
}

test('only H/I/J plus eight basic energies; audit gaps are explicit',()=>{
  assert.ok(catalog.cards.filter(c=>['H','I','J'].includes(c.mark)).length>2000);
  assert.equal(basics.length,8);assert.equal(new Set(basics.map(c=>c.provides[0])).size,8);
  assert.ok(catalog.cards.every(c=>['H','I','J'].includes(c.mark)||c.energyType==='BASIC'));
  assert.equal(catalog.complete,false);
  assert.ok(catalog.cards.some(c=>c.implementation.needsAudit));
  assert.ok(catalog.cards.filter(c=>c.implementation.metadataReview).every(c=>c.implementation.needsAudit));
});
test('real 60-card setup deals seven then six prizes and starts with natural draw',()=>{
  const s=new DuelSession([deck,deck],42);finishSetup(s);const view=s.view(0);
  assert.equal(view.phase,'PLAYER_TURN');assert.equal(view.turn,1);
  for(const p of view.players){assert.equal(p.prizeCount,6);assert.equal(p.active.cards.length,1);assert.equal(p.deckCount+p.handCount+p.prizeCount+1,60);}
  assert.equal(view.players[0].handCount,7);assert.equal(view.players[1].handCount,6);
});
test('hide opponent hand, deck order, seed, and facedown prizes',()=>{
  const s=new DuelSession([deck,deck],12);finishSetup(s);const v=s.view(0);
  assert.equal(v.players[1].hand,undefined);assert.equal((v.players[1] as any).deck,undefined);
  assert.equal((v as any).seed,undefined);assert.equal((v.players[0] as any).prizes,undefined);
});
test('save replay restores pending prompts and random outcome',()=>{
  const s=new DuelSession([deck,deck],65),data=s.export();
  assert.deepEqual(DuelSession.load(data).view(0),s.view(0));
  finishSetup(s);const r=DuelSession.load(s.export());assert.deepEqual(r.view(1),s.view(1));
  s.act({kind:'pass',seat:s.view(0).activeSeat});r.act({kind:'pass',seat:r.view(0).activeSeat});
  assert.deepEqual(r.view(0),s.view(0));
});
test('invalid commands roll back exact cards, choices, and RNG',()=>{
  const s=new DuelSession([deck,deck],12);finishSetup(s);const old=s.export(),before=s.view(0);
  assert.throws(()=>s.act({kind:'play',seat:0,hand:0,target:{player:1,slot:1,index:0}}));
  assert.deepEqual(s.export(),old);assert.deepEqual(s.view(0),before);
  assert.throws(()=>s.act({kind:'pass',seat:1}));assert.deepEqual(s.view(0),before);
});
test('reject unknown, out-of-range, malformed, and over-four copies',()=>{
  assert.throws(()=>new DuelSession([Array(60).fill('missing'),deck],1));
  assert.throws(()=>new DuelSession([deck.slice(1),deck],1));
  assert.throws(()=>new DuelSession([Array(5).fill(vanilla[0].key).concat(Array(55).fill(basics[0].key)),deck],1));
  assert.throws(()=>new DuelSession([deck,deck],0));
});
test('numeric shuffle and order validators accept 60 cards and reject duplicates',()=>{
  const f=fixture(),p=f.p;const order=Array.from({length:p.deck.cards.length},(_,i)=>i).reverse();
  assert.equal(new ShuffleDeckPrompt(p.id).validate(order,f.state),true);
  assert.equal(new ShuffleDeckPrompt(p.id).validate(Array(order.length).fill(0),f.state),false);
  assert.equal(new OrderCardsPrompt(p.id,'TEST' as any,p.deck).validate(order),true);
});
test('Arven Skwovet template removes defending tools before its base damage',()=>{
  const f=fixture(),c=f.active(0,"Arven's Skwovet DRI");f.active(1,vanilla[0].key);
  const toolName=catalog.cards.find(c=>c.name==="Hero's Cape")!.key;
  const tool=f.make(toolName);f.o.active.tools.push(tool);
  const attack=new AttackEffect(f.p,f.o,c.attacks[0]);f.store.reduceEffect(f.state,attack);
  assert.equal(f.o.active.tools.length,0);assert.ok(f.o.discard.cards.includes(tool));assert.equal(attack.damage,10);
});
test('basic energy attachment is limited to once per turn',()=>{
  const f=fixture();f.active(0,vanilla[0].key);f.active(1,vanilla[1].key);
  f.p.hand.cards.push(f.make(basics[0].key),f.make(basics[0].key));
  f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0}));
  assert.equal(f.p.active.cards.filter(c=>c.superType===SuperType.ENERGY).length,1);
  assert.throws(()=>f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0})));
});
test('supporter blocks first player first turn and second supporter same turn',()=>{
  const f=fixture();f.active(0,vanilla[0].key);f.active(1,vanilla[1].key);
  const key=catalog.cards.find(c=>c.name==='Judge')!.key;f.p.hand.cards.push(f.make(key),f.make(key));
  f.state.turn=1;assert.throws(()=>f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0})));
  assert.equal(f.p.hand.cards.length,2);
  const g=fixture();g.active(0,vanilla[0].key);g.active(1,vanilla[1].key);
  g.p.hand.cards.push(g.make(key));
  g.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0}));drain(g.store);
  g.p.hand.cards.push(g.make(key));
  assert.throws(()=>g.store.dispatch(new PlayCardAction(1,g.p.hand.cards.length-1,{player:2,slot:1,index:0})));
});
test('pass alternates player and draws exactly one card',()=>{
  const s=new DuelSession([deck,deck],42);finishSetup(s);const before=s.view(0);
  const next=before.activeSeat^1;s.act({kind:'pass',seat:before.activeSeat});const after=s.view(next);
  assert.equal(after.turn,2);assert.equal(after.activeSeat,next);
  assert.equal(after.players[next].handCount,before.players[next].handCount+1);
});
test('actual attack applies weakness before passing the turn',()=>{
  const attacker=catalog.cards.find(c=>c.stage==='BASIC'&&!c.abilities.length&&c.attacks.length&&c.attacks[0].damage>0&&c.attacks[0].damage<=30&&!c.attacks[0].text)!;
  const defender=catalog.cards.find(c=>c.stage==='BASIC'&&!c.abilities.length&&c.hp!>attacker.attacks[0].damage*2&&c.weakness.some(w=>w.type===CardType[attacker.types[0] as keyof typeof CardType]))!;
  assert.ok(attacker);assert.ok(defender);
  const f=fixture();f.active(0,attacker.key);f.active(1,defender.key);
  for(const cost of attacker.attacks[0].cost){const energy=basics.find(c=>c.provides.includes(cost))||basics[0];f.p.active.cards.push(f.make(energy.key));}
  f.store.dispatch(new AttackAction(1,attacker.attacks[0].name));drain(f.store);
  assert.equal(f.o.active.damage,attacker.attacks[0].damage*2);assert.equal(f.state.activePlayer,1);
});
test('attack cannot be used without its energy cost',()=>{
  const attacker=catalog.cards.find(c=>c.stage==='BASIC'&&!c.abilities.length&&c.attacks[0]?.cost.length&&!c.attacks[0].text)!;
  const f=fixture();f.active(0,attacker.key);f.active(1,vanilla[0].key);
  assert.throws(()=>f.store.dispatch(new AttackAction(1,attacker.attacks[0].name)));
  assert.equal(f.o.active.damage,0);
});
test('Teal Dance attaches Grass Energy, draws one, and cannot activate twice',()=>{
  const f=fixture();f.active(0,'Teal Mask Ogerpon ex TWM');f.active(1,vanilla[0].key);
  const grass=basics.find(c=>c.provides.includes('GRASS'))!;f.p.hand.cards.push(f.make(grass.key),f.make(grass.key));
  const old=f.p.deck.cards.length;
  f.store.dispatch(new UseAbilityAction(1,'Teal Dance',{player:2,slot:1,index:0}));
  drain(f.store,p=>p.type==='Choose cards'?[0]:undefined);
  assert.equal(f.p.deck.cards.length,old-1);assert.equal(f.p.hand.cards.length,2);
  assert.equal(f.p.active.cards.filter(c=>c.superType===SuperType.ENERGY).length,1);
  assert.throws(()=>{f.store.dispatch(new UseAbilityAction(1,'Teal Dance',{player:2,slot:1,index:0}));drain(f.store);});
});
test('Night Stretcher recovers a real discarded Pokemon and consumes the item',()=>{
  const f=fixture();f.active(0,vanilla[0].key);f.active(1,vanilla[1].key);
  const recovered=f.make('Teal Mask Ogerpon ex TWM');f.p.discard.cards.push(recovered);
  const item=f.make('Night Stretcher SFA');f.p.hand.cards.push(item);
  f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0}));
  drain(f.store,p=>p.type==='Choose cards'?[0]:undefined);
  assert.ok(f.p.hand.cards.includes(recovered));assert.ok(f.p.discard.cards.includes(item));
  assert.ok(!f.p.discard.cards.includes(recovered));
});
test('poison deals ten damage during checkup',()=>{
  const f=fixture();f.active(0,vanilla[0].key);f.active(1,vanilla[1].key);
  f.p.active.specialConditions=[SpecialCondition.POISONED];
  f.store.dispatch(new PassTurnAction(1));drain(f.store);
  assert.equal(f.p.active.damage,10);assert.ok(f.p.active.specialConditions.includes(SpecialCondition.POISONED));
});
test('unable to draw on next player turn loses the duel',()=>{
  const f=fixture();f.active(0,vanilla[0].key);f.active(1,vanilla[1].key);
  f.o.deck.moveTo(f.o.discard);f.store.dispatch(new PassTurnAction(1));drain(f.store);
  assert.equal(f.state.phase,GamePhase.FINISHED);assert.equal(f.state.winner,0);
});
function evolutionFamily(){
  const all=manager.getAllCards() as any[];
  for(const n of catalog.cards.filter(c=>c.stage==='STAGE_2')){
    const second=manager.getCardByName(n.key) as any;
    for(const middle of all.filter(c=>c.stage===Stage.STAGE_1&&c.name===second.evolvesFrom)){
      const first=catalog.cards.find(c=>c.stage==='BASIC'&&c.name===middle.evolvesFrom);
      if(first)return {basic:first.key,second:n.key};
    }
  }
  throw Error('No registered evolution family');
}
test('modern Rare Candy does not allow Stage 1 or either first turn',()=>{
  const family=evolutionFamily();
  for(const turn of [1,2]){
    const f=fixture();f.active(0,family.basic);f.active(1,vanilla[0].key);f.state.turn=turn;
    f.p.hand.cards.push(f.make('Rare Candy MEG'),f.make(family.second));
    assert.throws(()=>f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0})));
  }
  const f=fixture();f.active(0,family.basic);f.active(1,vanilla[0].key);
  const stage1=catalog.cards.find(c=>c.stage==='STAGE_1')!;
  f.p.hand.cards.push(f.make('Rare Candy MEG'),f.make(stage1.key));
  assert.throws(()=>f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0})));
});
test('modern Rare Candy evolves directly to valid Stage 2 and keeps damage',()=>{
  const family=evolutionFamily(),f=fixture();f.active(0,family.basic);f.active(1,vanilla[0].key);
  f.p.active.damage=10;f.p.hand.cards.push(f.make('Rare Candy MEG'),f.make(family.second));
  f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0}));
  drain(f.store,p=>p.type==='Choose pokemon'?[{player:2,slot:1,index:0}]:p.type==='Choose cards'?[0]:undefined);
  assert.equal(f.p.active.getPokemonCard()?.fullName,family.second);assert.equal(f.p.active.damage,10);
  assert.equal(f.p.active.cards.filter(c=>c.superType===SuperType.POKEMON).length,2);
  assert.ok(f.p.discard.cards.some(c=>c.fullName==='Rare Candy MEG'));
});
test('knocking out Pokemon ex takes two prizes and promotes a Benched Pokemon',()=>{
  const f=fixture();f.active(0,"Arven's Skwovet DRI");const ex:any=f.active(1,'Teal Mask Ogerpon ex TWM');
  f.p.active.cards.push(f.make(basics[0].key));f.o.active.damage=ex.hp-10;
  const bench=f.make(vanilla[0].key);f.o.bench[0].cards.push(bench);f.o.bench[0].hp=(bench as any).hp;
  f.store.dispatch(new AttackAction(1,'Gnaw Through'));
  drain(f.store,p=>p.type==='Choose pokemon'?[{player:2,slot:2,index:0}]:undefined);
  assert.equal(f.p.prizes.filter(p=>p.cards.length).length,4);
  assert.ok(f.o.discard.cards.includes(ex));assert.equal(f.o.active.getPokemonCard(),bench);
});
test('Tauros counts injured Pokemon, not damage counters or damage HP',()=>{
  const f=fixture(),c=f.active(0,'Paldean Tauros M2');f.active(1,vanilla[0].key);f.p.active.damage=20;
  f.p.bench[0].cards.push(f.make('Paldean Tauros M2'));f.p.bench[0].damage=30;
  f.p.bench[1].cards.push(f.make('Paldean Tauros M2'));
  const attack=new AttackEffect(f.p,f.o,c.attacks[0]);f.store.reduceEffect(f.state,attack);
  assert.equal(attack.damage,80);
});
test('Round counts Wigglytuff on the Bench as well as Active',()=>{
  const f=fixture(),c=f.active(0,'Wigglytuff M2');f.active(1,vanilla[0].key);
  f.p.bench[0].cards.push(f.make('Wigglytuff M2'));
  const attack=new AttackEffect(f.p,f.o,c.attacks[0]);f.store.reduceEffect(f.state,attack);
  assert.equal(attack.damage,80);
});
test('Toxtricity attaches only to a Dark Benched Pokemon and places two counters',()=>{
  const f=fixture();f.active(0,'Toxtricity M2');f.active(1,vanilla[0].key);
  const bench:any=f.make('Toxtricity M2');f.p.bench[0].cards.push(bench);f.p.bench[0].hp=bench.hp;
  const dark=basics.find(c=>c.provides.includes('DARK'))!;f.p.deck.cards.push(f.make(dark.key));
  f.store.dispatch(new UseAbilityAction(1,'Sinister Surge',{player:2,slot:1,index:0}));
  drain(f.store,p=>{
    if(p.type==='Attach energy'){
      assert.deepEqual(p.slots,[2]);
      return [{index:p.cardList.cards.findIndex((c:any)=>c.fullName===dark.key),to:{player:2,slot:2,index:0}}];
    }
  });
  assert.equal(f.p.bench[0].damage,20);assert.ok(f.p.bench[0].cards.some(c=>c.fullName===dark.key));
  assert.equal(f.p.active.cards.filter(c=>c.superType===SuperType.ENERGY).length,0);
});
test('Watchog selects one card per heads and does not add a phantom attack',()=>{
  const f=fixture(),c=f.active(0,'Watchog M4');f.active(1,vanilla[0].key);
  f.o.hand.cards.push(f.make(basics[0].key),f.make(basics[0].key),f.make(basics[0].key));
  const effect=new AttackEffect(f.p,f.o,c.attacks[0]);
  const random=Math.random;Math.random=()=>0.1;
  try{
    f.store.reduceEffect(f.state,effect);
    drain(f.store,p=>{
      if(p.type==='Coin flip')return true;
      if(p.type==='Choose cards'){
        assert.equal(p.options.min,3);assert.equal(p.options.max,3);assert.equal(p.validate([],f.state),false);
        return [0,1,2];
      }
    });
  }finally{Math.random=random;}
  assert.equal(effect.damage,0);assert.equal(f.o.hand.cards.length,0);assert.equal(f.o.active.damage,0);
  assert.equal(c.attacks[1].cost.length,1);
});
test('Sonic Double deals fifty once to each of two distinct targets',()=>{
  const f=fixture();f.active(0,"Steven's Skarmory DRI");f.active(1,'Teal Mask Ogerpon ex TWM');
  const key=catalog.cards.find(c=>c.stage==='BASIC'&&c.hp!>80&&!c.abilities.length&&!c.implementation.needsAudit)!.key;
  const bench:any=f.make(key);f.o.bench[0].cards.push(bench);f.o.bench[0].hp=bench.hp;
  const metal=basics.find(c=>c.provides.includes('METAL'))!;
  f.p.active.cards.push(f.make(metal.key),f.make(metal.key),f.make(basics[0].key));
  f.store.dispatch(new AttackAction(1,'Sonic Double'));
  drain(f.store,p=>{
    if(p.type==='Choose pokemon'){
      assert.equal(p.options.min,2);return [{player:1,slot:1,index:0},{player:1,slot:2,index:0}];
    }
  });
  assert.equal(f.o.active.damage,50);assert.equal(f.o.bench[0].damage,50);
});
test('Whimsicott Energy Gift resolves three attachments before one shuffle',()=>{
  const f=fixture();f.active(0,'Whimsicott ex SV11W');f.active(1,vanilla[0].key);
  const grass=basics.find(c=>c.provides.includes('GRASS'))!;f.p.active.cards.push(f.make(grass.key));
  const before=f.p.deck.cards.length;f.store.dispatch(new AttackAction(1,'Energy Gift'));
  let shuffles=0;
  drain(f.store,p=>{
    if(p.type==='Attach energy')return [0,1,2].map(index=>({index,to:{player:2,slot:1,index:0}}));
    if(p.type==='Shuffle deck'){shuffles++;assert.equal(f.p.deck.cards.length,before-3);}
  });
  assert.equal(shuffles,1);assert.equal(f.p.active.cards.filter(c=>c.superType===SuperType.ENERGY).length,4);
});
test('Walking Wake selecting zero counters does zero attack damage',()=>{
  const f=fixture();f.active(0,'Walking Wake TWM');f.active(1,'Teal Mask Ogerpon ex TWM');
  const water=basics.find(c=>c.provides.includes('WATER'))!;
  f.p.active.cards.push(f.make(water.key),f.make(water.key),f.make(basics[0].key));
  f.store.dispatch(new AttackAction(1,'Undulating Slice'));
  drain(f.store,p=>p.type==='Put damage'?[]:undefined);
  assert.equal(f.o.active.damage,0);assert.equal(f.p.active.damage,0);
});
test('Discharge discards physical Lightning-providing cards including wildcard energy once',()=>{
  const f=fixture(),c=f.active(0,'Galvantula SV11W');f.active(1,vanilla[0].key);
  const lightning=basics.find(c=>c.provides.includes('LIGHTNING'))!;
  const legacy=catalog.cards.find(c=>c.name==='Legacy Energy')!;
  const a=f.make(lightning.key),b=f.make(legacy.key);f.p.active.cards.push(a,b);
  const effect=new AttackEffect(f.p,f.o,c.attacks[0]);f.store.reduceEffect(f.state,effect);
  assert.equal(effect.damage,100);assert.ok(f.p.discard.cards.includes(a));assert.ok(f.p.discard.cards.includes(b));
  assert.equal(f.p.active.cards.filter(c=>c.superType===SuperType.ENERGY).length,0);
});
test('Jellicent blocks opposing Item and Tool play but not their own Item',()=>{
  const f=fixture();f.active(0,'Jellicent ex SV11W');f.active(1,vanilla[0].key);
  f.o.hand.cards.push(f.make('Night Stretcher SFA'));f.o.discard.cards.push(f.make(vanilla[1].key));
  f.state.activePlayer=1;
  assert.throws(()=>f.store.dispatch(new PlayCardAction(2,0,{player:2,slot:1,index:0})));
  f.o.hand.cards=[f.make(catalog.cards.find(c=>c.name==="Hero's Cape")!.key)];
  assert.throws(()=>f.store.dispatch(new PlayCardAction(2,0,{player:2,slot:1,index:0})));
  const g=fixture();g.active(0,'Jellicent ex SV11W');g.active(1,vanilla[0].key);
  const recovered=g.make(vanilla[1].key);g.p.discard.cards.push(recovered);g.p.hand.cards.push(g.make('Night Stretcher SFA'));
  g.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0}));drain(g.store,p=>p.type==='Choose cards'?[0]:undefined);
  assert.ok(g.p.hand.cards.includes(recovered));
});
test('concession ends unresolved setup and prevents old prompt resolution',()=>{
  const s=new DuelSession([deck,deck],42);const pending=s.view(0).prompts[0];assert.ok(pending);
  s.act({kind:'concede',seat:0});assert.equal(s.view(0).phase,'FINISHED');assert.equal(s.view(0).winner,'PLAYER_2');
  assert.deepEqual(s.view(0).waitingSeats,[]);
  assert.throws(()=>s.act({kind:'resolve',seat:0,prompt:pending.id,result:true}));
  assert.equal(s.view(0).winner,'PLAYER_2');
});
test('Forest allows same-turn Grass evolution after first turn, with one Pokemon stack per slot',()=>{
  const second=catalog.cards.find(c=>c.stage==='STAGE_1'&&c.types.includes('GRASS')&&!c.implementation.needsAudit&&
    catalog.cards.some(b=>b.stage==='BASIC'&&b.types.includes('GRASS')&&b.name===c.evolvesFrom))!;
  const first=catalog.cards.find(c=>c.stage==='BASIC'&&c.name===second.evolvesFrom)!;assert.ok(first);
  for(const turn of [1,3]){
    const f=fixture();f.state.turn=turn;f.active(0,first.key);f.active(1,vanilla[0].key);
    f.p.active.pokemonPlayedTurn=turn;f.p.stadium.cards.push(f.make('Forest of Vitality MEG'));
    f.p.hand.cards.push(f.make(second.key));
    if(turn===1)assert.throws(()=>f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0})));
    else{
      f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0}));
      assert.equal(f.p.active.getPokemonCard()?.name,second.name);assert.equal(f.p.active.cards.length,2);
      f.p.hand.cards.push(f.make(first.key));
      assert.throws(()=>f.store.dispatch(new PlayCardAction(1,0,{player:2,slot:1,index:0})));
    }
  }
});
