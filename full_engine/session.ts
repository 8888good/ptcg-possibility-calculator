/** Local, offline two-seat adapter. No account, sockets, or web server. */
import { randomInt } from 'node:crypto';
import { manager,catalog } from './catalog';
import { Store } from './vendor/twinleaf/game/store/store';
import { AddPlayerAction } from './vendor/twinleaf/game/store/actions/add-player-action';
import { ResolvePromptAction } from './vendor/twinleaf/game/store/actions/resolve-prompt-action';
import { PlayCardAction,PlayerType,SlotType } from './vendor/twinleaf/game/store/actions/play-card-action';
import { AttackAction,UseAbilityAction,UseTrainerAbilityAction,UseEnergyAbilityAction,UseStadiumAction,RetreatAction,PassTurnAction } from './vendor/twinleaf/game/store/actions/game-actions';
import { ConcedeAction } from './vendor/twinleaf/game/store/actions/concede-action';
import { GamePhase,GameWinner } from './vendor/twinleaf/game/store/state/state';
import { CardType,SuperType,SpecialCondition,Format } from './vendor/twinleaf/game/store/card/card-types';
import { DeckAnalyser } from './vendor/twinleaf/game/cards/deck-analyser';
import { StateUtils } from './vendor/twinleaf/game/store/state-utils';
import { matchesPromptFilter } from './vendor/twinleaf/game/store/prompts/prompt-card-filter';
import { CheckPokemonAttacksEffect } from './vendor/twinleaf/game/store/effects/check-effects';
import { deepClone } from './vendor/twinleaf/utils/utils';

const byKey=new Map(catalog.cards.map(c=>[c.key,c]));
const copy=(v:any)=>JSON.parse(JSON.stringify(v));
const integer=(v:any,min:number,max:number)=>Number.isInteger(v)&&v>=min&&v<=max;
const check=(b:any,message:string)=>{if(!b)throw Error(message);};
export type Command={kind:string,seat:number,[key:string]:any};
export class DuelSession {
  store:Store;
  seed:number;
  private randomState:number;
  private decks:string[][];
  private history:Command[]=[];
  private names:string[];
  constructor(decks:string[][],seed?:number,names=['玩家 1','玩家 2']){
    check(Array.isArray(decks)&&decks.length===2,'需要兩副牌組。');
    for(const deck of decks){
      check(Array.isArray(deck)&&deck.every(k=>typeof k==='string'&&byKey.has(k)),'牌組含有範圍外或未對應的卡牌。');
      check(new DeckAnalyser(deck).isValid(Format.STANDARD),'牌組須有 60 張、基礎寶可夢，並遵守同名卡及 ACE SPEC 數量限制。');
      check(deck.every(k=>!byKey.get(k)!.implementation.needsAudit),'牌組含有尚未核對的效果。');
    }
    check(Array.isArray(names)&&names.length===2&&names.every(n=>typeof n==='string'&&n.length>0&&n.length<=100),'需要兩個有效的玩家名稱。');
    this.decks=copy(decks);this.names=names.slice(0,2);
    this.seed=seed===undefined?randomInt(1,0x7fffffff):seed;
    check(integer(this.seed,1,0x7fffffff),'亂數種子超出範圍。');
    this.randomState=this.seed;
    this.store=this.createStore();
  }
  private random=()=>{
    let x=this.randomState|0;x^=x<<13;x^=x>>>17;x^=x<<5;this.randomState=x>>>0;
    return this.randomState/4294967296;
  };
  private withRandom<T>(fn:()=>T):T {
    const previous=Math.random;Math.random=this.random;
    try{return fn();}finally{Math.random=previous;}
  }
  private createStore(){
    const store=new Store({onStateChange:()=>{}});
    this.withRandom(()=>{
      store.dispatch(new AddPlayerAction(1,this.names[0],this.decks[0]));
      store.dispatch(new AddPlayerAction(2,this.names[1],this.decks[1]));
    });
    this.store=store;this.automatic();return store;
  }
  private automatic(){
    let steps=0;
    while(true){
      if(this.store.state.phase===GamePhase.FINISHED)break;
      const p=this.store.state.prompts.find(p=>p.result===undefined&&['Coin flip','Shuffle deck','Shuffle hand','Shuffle prizes','WaitPrompt'].includes(p.type));
      if(!p)break;
      check(++steps<1000,'隨機程序超過上限。');
      this.withRandom(()=>{
        let result:any;
        if(p.type==='WaitPrompt')result=true;
        else if(p.type==='Coin flip')result=this.random()<0.5;
        else{
          const player=this.store.state.players.find(x=>x.id===p.getPerspectivePlayerId())!;
          const n=p.type==='Shuffle prizes'||p.constructor.name==='ShuffleHandPrompt'
            ?player.prizes.reduce((sum,x)=>sum+x.cards.length,0)
            :p.type==='Shuffle deck'?player.deck.cards.length:player.hand.cards.length;
          result=Array.from({length:n},(_,i)=>i);
          for(let i=n-1;i>0;i--){const j=Math.floor(this.random()*(i+1));[result[i],result[j]]=[result[j],result[i]];}
        }
        this.resolve(p,result);
      });
    }
  }
  private resolve(p:any,result:any){
    const state=this.store.state;
    if(result===null)check(p.options?.allowCancel===true,'這個選擇不能取消。');
    if(Array.isArray(result)&&result.every(x=>typeof x==='number')){
      check(result.every(x=>Number.isInteger(x)&&x>=0),'選擇索引無效。');
      check(new Set(result).size===result.length,'不能重複選擇同一張卡。');
    }
    if(['Confirm','Alert','Show cards','Confirm cards','Show mulligan'].includes(p.type))check(typeof result==='boolean','請回答確認。');
    if(p.type==='Select'||p.type==='SelectOption'){
      check(result===null||integer(result,0,p.values.length-1),'選項無效。');
      check(result===null||!p.options?.disabled?.[result],'選項不可用。');
    }
    if(result!==null){
      const same=(a:any,b:any)=>a&&b&&a.player===b.player&&a.slot===b.slot&&a.index===b.index;
      const targets=this.targets(p).map(x=>x.target);
      const validTarget=(target:any,blocked:any[]=[])=>targets.some(t=>same(t,target))&&!blocked.some(t=>same(t,target));
      if(p.type==='Choose pokemon'){
        check(Array.isArray(result)&&result.every(t=>validTarget(t,p.options.blocked)),'寶可夢目標超出效果允許範圍。');
        check(new Set(result.map((t:any)=>JSON.stringify(t))).size===result.length,'不能重複選擇同一隻寶可夢。');
      }
      if(['Attach energy','Move energy','Discard energy'].includes(p.type)){
        check(Array.isArray(result),'能量選擇格式無效。');
        const owner=state.players.find(x=>x.id===p.getPerspectivePlayerId())!;
        const seen=new Set<string>();
        for(const r of result){
          if(p.type!=='Discard energy')check(validTarget(r.to,p.options.blockedTo),'附加或移動的目標無效。');
          let list:any;
          if(p.type==='Attach energy')list=p.cardList;
          else{
            check(validTarget(r.from,p.options.blockedFrom),'能量來源不符合效果條件。');
            list=StateUtils.getTarget(state,owner,r.from);
            const blocked=p.options.blockedMap?.find((b:any)=>same(b.source,r.from))?.blocked||[];
            check(!blocked.includes(r.index),'這張能量不能選擇。');
          }
          check(integer(r.index,0,list.cards.length-1),'能量索引無效。');
          const card=list.cards[r.index];check(!p.filter||matchesPromptFilter(card,p.filter),'這張能量不符合效果篩選。');
          const key=String(card.id);check(!seen.has(key),'不能重複使用同一張能量。');seen.add(key);
        }
      }
      if(p.type==='Put damage'){
        check(Array.isArray(result),'傷害分配格式無效。');
        const totals=new Map<string,number>();
        for(const r of result){
          check(validTarget(r.target,p.options.blocked)&&integer(r.damage,0,10000)&&r.damage%(p.options.damageMultiple||10)===0,'傷害分配無效。');
          const key=JSON.stringify(r.target);totals.set(key,(totals.get(key)||0)+r.damage);
        }
        for(const [key,amount] of totals){
          const cap=p.maxAllowedDamage?.find((x:any)=>same(x.target,JSON.parse(key)));
          if(cap)check(amount<=cap.damage,'分配傷害超過該目標上限。');
        }
        if(p.options.allowPlacePartialDamage)check([...totals.values()].reduce((a,b)=>a+b,0)<=p.damage,'分配傷害超過總數。');
      }
    }
    const decoded=p.decode(result,state);
    check(p.validate(decoded,state),`所選卡牌、數量、能量或目標不符合效果條件。（${p.type}）`);
    this.store.dispatch(new ResolvePromptAction(p.id,decoded));
  }
  private target(t:any){
    check(t&&[PlayerType.BOTTOM_PLAYER,PlayerType.TOP_PLAYER].includes(t.player)&&integer(t.slot,1,6)&&integer(t.index,0,59),'卡牌目標無效。');
    return t;
  }
  private execute(c:Command){
    check(integer(c.seat,0,1),'玩家位置無效。');
    const id=c.seat+1;
    this.withRandom(()=>{
      if(c.kind==='resolve'){
        check(this.store.state.phase!==GamePhase.FINISHED,'對戰已結束。');
        const p=this.store.state.prompts.find(p=>p.id===c.prompt&&p.result===undefined);
        check(p&&p.playerId===id,'這個選擇屬於另一位玩家，或已處理。');
        check(!['Coin flip','Shuffle deck','Shuffle hand','Shuffle prizes','WaitPrompt'].includes(p!.type),'隨機結果由引擎處理。');
        this.resolve(p,c.result);return;
      }
      check(this.store.state.phase===GamePhase.PLAYER_TURN||c.kind==='concede','請先完成準備、待處理效果或回合結算。');
      check(c.kind==='concede'||this.store.state.players[this.store.state.activePlayer]?.id===id,'目前不是這位玩家的回合。');
      check(this.store.state.phase!==GamePhase.FINISHED,'對戰已結束。');
      let action:any;
      switch(c.kind){
        case 'play':
          check(integer(c.hand,0,59),'手牌位置無效。');this.target(c.target);
          check(c.target.player===PlayerType.BOTTOM_PLAYER,'從手牌放置或附加的目標必須是己方；對手目標由卡牌效果另外選擇。');
          check([SlotType.ACTIVE,SlotType.BENCH].includes(c.target.slot),'放置或附加的目標必須是己方的寶可夢位置。');
          action=new PlayCardAction(id,c.hand,c.target);break;
        case 'attack':check(typeof c.name==='string','缺少招式名稱。');action=new AttackAction(id,c.name);break;
        case 'ability':
          this.target(c.target);check(c.target.player===PlayerType.BOTTOM_PLAYER,'只能發動己方寶可夢的特性。');
          {
            const player=this.store.state.players[c.seat];let source:any;
            if(c.target.slot===SlotType.ACTIVE||c.target.slot===SlotType.BENCH)source=StateUtils.getTarget(this.store.state,player,c.target).getPokemonCard();
            else if(c.target.slot===SlotType.HAND)source=player.hand.cards[c.target.index];
            else if(c.target.slot===SlotType.DISCARD)source=player.discard.cards[c.target.index];
            check(source?.superType===SuperType.POKEMON,'找不到可發動特性的寶可夢。');
          }
          action=new UseAbilityAction(id,c.name,c.target);break;
        case 'trainer_ability':
        case 'energy_ability':{
          this.target(c.target);const player=this.store.state.players[c.seat];
          check(c.target.player===PlayerType.BOTTOM_PLAYER&&[SlotType.HAND,SlotType.DISCARD].includes(c.target.slot),'效果來源必須是自己的手牌或棄牌。');
          const list=c.target.slot===SlotType.HAND?player.hand:player.discard,source=list.cards[c.target.index];
          check(source?.superType===(c.kind==='trainer_ability'?SuperType.TRAINER:SuperType.ENERGY),'效果來源種類不正確。');
          if(c.kind==='energy_ability')check(c.target.slot===SlotType.DISCARD,'這個能量效果須從棄牌區發動。');
          action=c.kind==='trainer_ability'?new UseTrainerAbilityAction(id,c.name,c.target):new UseEnergyAbilityAction(id,c.name,c.target);break;
        }
        case 'stadium':action=new UseStadiumAction(id);break;
        case 'retreat':check(integer(c.bench,0,7),'備戰位置無效。');action=new RetreatAction(id,c.bench);break;
        case 'pass':action=new PassTurnAction(id);break;
        case 'concede':action=new ConcedeAction(id);break;
        default:throw Error('未支援的對戰操作。');
      }
      this.store.dispatch(action);
    });
    this.automatic();
  }
  act(command:Command){
    const old=this.history.slice();
    try{this.execute(copy(command));this.history.push(copy(command));}
    catch(e){
      // Rebuild callbacks and RNG as well as cards. A JSON state clone loses pending effects.
      this.randomState=this.seed;this.store=this.createStore();
      for(const c of old)this.execute(c);
      throw e;
    }
  }
  export(){return {schema:'ptcg-full-duel',version:2,rulesId:catalog.rulesId,seed:this.seed,decks:copy(this.decks),names:this.names.slice(),history:copy(this.history)};}
  static load(data:any){
    check(data?.schema==='ptcg-full-duel'&&data.version===2&&Array.isArray(data.history)&&data.history.length<=50000,'無效的完整對戰檔。');
    check(data.rulesId===catalog.rulesId,'此對戰檔來自不同規則版本，請使用儲存時的程式重播。');
    const s=new DuelSession(data.decks,data.seed,data.names);
    for(const c of data.history)s.act(c);return s;
  }
  private visibleCard(c:any){return {key:c.fullName,...byKey.get(c.fullName)};}
  private board(list:any,visible:boolean){
    if(!visible)return {hidden:true,count:list.cards.length};
    return {cards:list.cards.map((c:any)=>this.visibleCard(c)),tools:list.tools.map((c:any)=>this.visibleCard(c)),
      damage:list.damage,hp:list.hp,conditions:list.specialConditions.map((x:any)=>SpecialCondition[x]),
      pokemon:list.getPokemonCard()?.fullName||null};
  }
  private targets(p:any){
    const result:any[]=[];
    const perspective=p.getPerspectivePlayerId();
    for(const playerType of [PlayerType.BOTTOM_PLAYER,PlayerType.TOP_PLAYER]){
      if(p.playerType!==undefined&&p.playerType!==PlayerType.ANY&&p.playerType!==playerType)continue;
      const player=this.store.state.players.find(x=>playerType===PlayerType.BOTTOM_PLAYER?x.id===perspective:x.id!==perspective)!;
      for(const slot of [SlotType.ACTIVE,SlotType.BENCH]){
        if(p.slots&&!p.slots.includes(slot))continue;
        const lists=slot===SlotType.ACTIVE?[player.active]:player.bench;
        lists.forEach((list,index)=>{
          if(list.cards.length){const target={player:playerType,slot,index};
            result.push({target,label:(playerType===2?'自己':'對手')+(slot===1?'戰鬥場':`備戰 ${index+1}`),board:this.board(list,!list.isSecret||player.id===p.playerId)});
          }
        });
      }
    }
    return result;
  }
  private prompt(p:any){
    const s=this.store.state;
    const out:any={id:p.id,type:p.type,seat:p.playerId-1,message:p.message,options:copy(p.options||{}),source:p.sourceCard?this.visibleCard(p.sourceCard):null};
    // Whitelist only prompt-owned revealed information. Never spread a Player or State.
    if(p.cards){const cards=Array.isArray(p.cards)?p.cards:p.cards.cards;
      if(cards)out.cards=cards.map((c:any,i:number)=>({index:i,card:this.visibleCard(c),eligible:!p.options?.blocked?.includes(i)&&(!p.filter||matchesPromptFilter(c,p.filter))}));}
    if(p.cardList)out.cards=p.cardList.cards.map((c:any,i:number)=>({index:i,card:this.visibleCard(c),eligible:!p.options?.blocked?.includes(i)&&(!p.filter||matchesPromptFilter(c,p.filter))}));
    if(p.energy)out.energy=p.energy.map((e:any,index:number)=>({index,card:this.visibleCard(e.card),provides:e.provides.map((t:any)=>CardType[t])}));
    if(p.values)out.values=p.values.slice();
    if(p.hands)out.hands=p.hands.map((h:any[])=>h.map(c=>this.visibleCard(c)));
    for(const key of ['cost','damage','maxAllowedDamage','playerType','slots'])if(p[key]!==undefined)out[key]=copy(p[key]);
    if(p.type==='Choose prize'){
      const owner=s.players.find(x=>p.options.useOpponentPrizes?x.id!==p.getPerspectivePlayerId():x.id===p.getPerspectivePlayerId())!;
      out.prizes=owner.prizes.filter(x=>x.cards.length).map((prize,index)=>({index,
        cards:p.options.isSecret||prize.isSecret?undefined:prize.cards.map(c=>this.visibleCard(c))}));
    }
    out.targets=this.targets(p);return out;
  }
  private attackChoices(seat:number){
    if(!this.store.state.players[seat].active.getPokemonCard())return [];
    const probe=new Store({onStateChange:()=>{}});probe.state=deepClone(this.store.state);
    const player=probe.state.players[seat];const attacks=[...(player.active.getPokemonCard()?.attacks||[])];
    player.bench.forEach(list=>attacks.push(...(list.getPokemonCard()?.attacks||[]).filter(a=>a.useOnBench)));
    const old=Math.random;
    try{
      Math.random=()=>{throw Error('查詢招式不應產生隨機結果。');};
      const effect=new CheckPokemonAttacksEffect(player);probe.reduceEffect(probe.state,effect);attacks.push(...effect.attacks);
    }finally{Math.random=old;}
    return [...new Map(attacks.map(a=>[a.name,a])).values()].map(a=>({name:a.name,cost:a.cost.map(t=>CardType[t]),damage:a.damage,text:a.text}));
  }
  view(seat:number){
    check(integer(seat,0,1),'玩家位置無效。');const s=this.store.state;
    return {phase:GamePhase[s.phase],turn:s.turn,activeSeat:s.activePlayer,winner:GameWinner[s.winner],availableAttacks:this.attackChoices(seat),
      players:s.players.map((p,i)=>({seat:i,name:p.name,handCount:p.hand.cards.length,
        hand:i===seat?p.hand.cards.map(c=>this.visibleCard(c)):undefined,deckCount:p.deck.cards.length,
        prizeCount:p.prizes.filter(x=>x.cards.length).length,discard:p.discard.cards.map(c=>this.visibleCard(c)),
        lostzone:p.lostzone.cards.map(c=>this.visibleCard(c)),stadium:p.stadium.cards.map(c=>this.visibleCard(c)),
        active:this.board(p.active,!p.active.isSecret||i===seat),bench:p.bench.map(x=>this.board(x,!x.isSecret||i===seat))})),
      prompts:s.phase===GamePhase.FINISHED?[]:s.prompts.filter(p=>p.result===undefined&&p.playerId===seat+1).map(p=>this.prompt(p)),
      waitingSeats:s.phase===GamePhase.FINISHED?[]:[...new Set(s.prompts.filter(p=>p.result===undefined).map(p=>p.playerId-1))]};
  }
}
