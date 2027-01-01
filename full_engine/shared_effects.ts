/** Closed effect IR, also interpreted by src/shared_effects.py.
 * Only whole-text, pinned bindings may override a native effect.
 */
import definitions from '../config/shared_card_effects.json';
import { instantiateTemplate } from './effect_templates';
import { TrainerEffect,PlayPokemonEffect } from './vendor/twinleaf/game/store/effects/play-card-effects';
import { PowerEffect,EvolveEffect } from './vendor/twinleaf/game/store/effects/game-effects';
import { EndTurnEffect } from './vendor/twinleaf/game/store/effects/game-phase-effects';
import { ABILITY_USED,DRAW_CARDS,MOVE_CARDS,SHUFFLE_HAND_INTO_DECK_THEN_DRAW } from './vendor/twinleaf/game/store/prefabs/prefabs';
import { CardTag,TrainerType } from './vendor/twinleaf/game/store/card/card-types';
import { GameError } from './vendor/twinleaf/game/game-error';
import { GameMessage } from './vendor/twinleaf/game/game-message';
import { ChooseCardsPrompt } from './vendor/twinleaf/game/store/prompts/choose-cards-prompt';

const normalize=(s:string)=>s.normalize('NFKC').replace(/\s/g,'').replace(/爲/g,'為');
const bindings=new Map<string,any[]>();
for(const row of definitions.native_bindings){
  const rows=bindings.get(row.key)||[];rows.push(row);bindings.set(row.key,rows);
}
export function sharedDrawCount(p:any,state:any,player:any,source:any):number {
  const held=p.hand==='keep'?player.hand.cards.filter((c:any)=>c!==source).length:0;
  const prizes=player.prizes.filter((pile:any)=>pile.cards.length>0).length;
  const opponent=state.players.find((other:any)=>other!==player);
  const condition=(n:number)=>p.draw.comparison==='exact'?n===p.draw.threshold:p.draw.comparison==='at_most'?n<=p.draw.threshold:n>=p.draw.threshold;
  switch(p.draw.mode){
    case 'fixed':return p.draw.count;
    case 'until':return Math.max(0,p.draw.count-held);
    case 'own_prizes':return condition(prizes)?p.draw.alternative:p.draw.count;
    case 'opponent_prizes':return condition(opponent.prizes.filter((pile:any)=>pile.cards.length>0).length)?p.draw.alternative:p.draw.count;
    case 'ancient':return [player.active,...player.bench].filter(list=>list.getPokemonCard()?.tags.includes(p.draw.tag)).length*p.draw.count;
    default:throw Error('Unknown shared draw mode');
  }
}
function playable(p:any,state:any,player:any,source:any){
  const available=player.deck.cards.length+(p.hand==='shuffle'?player.hand.cards.filter((c:any)=>c!==source).length:0);
  return available>0&&sharedDrawCount(p,state,player,source)>0&&player.hand.cards.filter((c:any)=>c!==source).length>=(p.cost?.discard_hand||0);
}
function payAndRun(p:any,store:any,state:any,player:any,source:any,activate:()=>void=()=>{}){
  const cost=p.cost?.discard_hand||0;
  if(!cost){activate();return run(p,store,state,player,source);}
  // Supporters may still be in hand when TrainerEffect runs. Move the played
  // card before constructing the live-list prompt so cost indices stay stable.
  if(p.scope==='trainer'&&player.hand.cards.includes(source))state=MOVE_CARDS(store,state,player.hand,player.supporter,{cards:[source],sourceCard:source});
  return store.prompt(state,new ChooseCardsPrompt(player,GameMessage.CHOOSE_CARD_TO_DISCARD,player.hand,{},
    {min:cost,max:cost,allowCancel:false,allowDifferentSuperTypes:true,blocked:player.hand.cards.map((c:any,i:number)=>c===source?i:-1).filter((i:number)=>i>=0)}),(cards:any[])=>{
      state=MOVE_CARDS(store,state,player.hand,player.discard,{cards,sourceCard:source});
      activate();state=run(p,store,state,player,source);
    });
}
function run(p:any,store:any,state:any,player:any,source:any){
  const n=sharedDrawCount(p,state,player,source);
  if(p.hand==='shuffle')return SHUFFLE_HAND_INTO_DECK_THEN_DRAW(store,state,player,{excludeCard:source,sourceCard:source,drawCount:n});
  if(p.hand==='discard'){
    const cards=player.hand.cards.filter((c:any)=>c!==source);
    if(cards.length)state=MOVE_CARDS(store,state,player.hand,player.discard,{cards,sourceCard:source});
  }
  return DRAW_CARDS(store,state,player,n);
}
export function applySharedEffects(card:any,rows:any[]=bindings.get(card.fullName)||[]):string[]{
  const applied:string[]=[];
  for(const row of rows){
    if(row.key!==card.fullName)throw Error('Shared printing identity changed');
    const p=instantiateTemplate(row);
    const text=row.scope==='trainer'?card.text:card.powers[row.index]?.text;
    if(typeof text!=='string'||normalize(text)!==normalize(row.expected_text))throw Error('Shared binding changed: '+card.fullName);
    if(row.scope==='trainer'){
      card.firstTurn=!!p.first_turn;
      card.canPlay=function(store:any,state:any,player:any){
        return !(this.trainerType===TrainerType.SUPPORTER&&player.supporterTurn>0)&&playable(p,state,player,this);
      };
    }
    const prior=card.reduceEffect;
    // Use dynamic this: CardManager clones definitions into physical copies.
    card.reduceEffect=function(store:any,state:any,effect:any){
      const marker='SHARED_DRAW:'+(p.group?'group:'+p.group:row.template+':'+row.index);
      if(row.scope==='ability'){
        if(effect instanceof EndTurnEffect){
          for(const player of state.players)player.marker.removeMarker(marker);
        }
        if(!p.group&&((effect instanceof PlayPokemonEffect&&effect.pokemonCard===this)||(effect instanceof EvolveEffect&&effect.pokemonCard===this))){
          effect.player.marker.removeMarker(marker,this);
        }
        if(effect instanceof PowerEffect&&effect.card===this&&effect.power===this.powers[row.index]){
          const player=effect.player;
          const cost=p.cost?.discard_hand||0;
          if((p.active_only&&player.active.getPokemonCard()!==this)||player.marker.hasMarker(marker,p.group?undefined:this)||player.hand.cards.length<cost||!playable(p,state,player,this))throw new GameError(GameMessage.CANNOT_USE_POWER);
          const activate=()=>{
            ABILITY_USED(player,this);
            if(p.group)player.marker.addMarkerToState(marker);
            // This per-copy use limit survives switching out of the Active Spot.
            else player.marker.addMarker(marker,this,'ability','player');
          };
          return payAndRun(p,store,state,player,this,activate);
        }
      }else if(effect instanceof TrainerEffect&&effect.trainerCard===this){
        if(!this.canPlay(store,state,effect.player))throw new GameError(GameMessage.CANNOT_PLAY_THIS_CARD);
        return payAndRun(p,store,state,effect.player,this);
      }
      return prior.call(this,store,state,effect);
    };
    applied.push(row.template);
  }
  return applied;
}
