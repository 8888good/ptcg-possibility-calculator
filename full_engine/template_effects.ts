/** Closed, data-driven overlays. Never execute card text or arbitrary JSON code. */
import definitions from '../config/native_effect_templates.json';
import { instantiateTemplate } from './effect_templates';
import { AttackEffect, MoveCardsEffect } from './vendor/twinleaf/game/store/effects/game-effects';
import { DiscardCardsFromOpponentsActivePokemonEffect } from './vendor/twinleaf/game/store/effects/attack-effects';
export function applyTemplates(card:any):string[] {
  const applied:string[]=[];
  for(const binding of definitions.bindings){
    if(binding.key!==card.fullName) continue;
    const attack=card.attacks.find((a:any)=>a.name===binding.attack);
    if(!attack||attack.text!==binding.expected_text) throw Error('Template binding no longer matches '+binding.key);
    const template=instantiateTemplate(binding);
    if(template.operation!=='discard_tools'||template.target!=='opponent_active') throw Error('Unknown template');
    const prior=attack.effect;
    attack.effect=(store:any,state:any,effect:any)=>{
      if(prior) state=prior(store,state,effect);
      if(effect instanceof AttackEffect){
        const source=effect.opponent.active;
        state=store.reduceEffect(state,new DiscardCardsFromOpponentsActivePokemonEffect(effect,[...source.tools]));
      }
      return state;
    };
    applied.push(binding.template);
  }
  return applied;
}
