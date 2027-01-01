import { registrySets } from './registry.generated';
import { CardManager } from './vendor/twinleaf/game/cards/card-manager';
import { CardType, SuperType, EnergyType, Stage, TrainerType } from './vendor/twinleaf/game/store/card/card-types';
import { Card } from './vendor/twinleaf/game/store/card/card';
import { applyTemplates } from './template_effects';
import { applySharedEffects } from './shared_effects';
import { createHash } from 'node:crypto';
import { applyMetadataOverrides,printingMetadata,metadataReview } from './metadata_overrides';
import { RULES_ID } from './build_identity';
import { discoverAdditionalModels,discoveryIssues } from './models.generated';

const allowed=new Set(['H','I','J']);
const cards:any[]=[];const names=new Set<string>();const duplicates:any[]=[];
const basicTypes=new Set<number>();
const templateBindings=new Map<string,string[]>();
export const rawPrintingMetadata:any[]=[];
const allModels=[...registrySets,discoverAdditionalModels(registrySets)];
for(const set of allModels) for(const card of set){
  rawPrintingMetadata.push({key:card.fullName,name:card.name,set:card.set,number:card.setNumber,category:SuperType[card.superType],
    ...printingMetadata(card),text:card.text||'',
    attacks:(card.attacks||[]).map((a:any)=>({name:a.name,text:a.text||'',cost:(a.cost||[]).map((t:any)=>CardType[t]),damage:a.damage,calculation:a.damageCalculation||''})),
    abilities:(card.powers||[]).map((p:any)=>({name:p.name,text:p.text||''})),customReducer:card.reduceEffect!==Card.prototype.reduceEffect});
  applyMetadataOverrides(card);
  if(!allowed.has(card.regulationMark)&&!(card.superType===SuperType.ENERGY&&card.energyType===EnergyType.BASIC))continue;
  if(card.superType===SuperType.ENERGY&&card.energyType===EnergyType.BASIC){
    const type=card.provides[0];
    if(type===CardType.FAIRY||basicTypes.has(type))continue;
    basicTypes.add(type);
  }
  if(names.has(card.fullName)){duplicates.push({name:card.fullName,set:card.set,number:card.setNumber});continue;}
  templateBindings.set(card.fullName,[...applyTemplates(card),...applySharedEffects(card)]);
  names.add(card.fullName);cards.push(card);
}
export const manager=CardManager.getInstance();
for(const card of cards) manager.defineCard(card);
// Evolution-family references are rules data, not selectable deck entries.
// A legal Stage 2 can use Rare Candy even if its Stage 1's older printing is
// outside H/I/J. The session's deck validator still accepts only catalog keys.
for(const set of allModels)for(const card of set){
  if(card.superType===SuperType.POKEMON&&card.stage===Stage.STAGE_1&&!manager.isCardDefined(card.fullName))manager.defineCard(card);
}
function metadata(c:any){
  const prototype=Object.getPrototypeOf(c);
  const custom=c.reduceEffect!==Card.prototype.reduceEffect;
  const reducerBody=c.reduceEffect.toString().replace(/\/\*[\s\S]*?\*\/|\/\/[^\n]*/g,'');
  const emptyReducer=custom&&/\{\s*return\s+\w+\s*;?\s*\}\s*$/.test(reducerBody);
  const inline=(c.attacks||[]).some((a:any)=>typeof a.effect==='function')||(c.powers||[]).some((p:any)=>typeof p.effect==='function');
  const hasEffect=(c.attacks||[]).some((a:any)=>a.text)||(c.powers||[]).some((p:any)=>p.text)||(c.text||'').length>0;
  const review=metadataReview(c.fullName);
  const signature=createHash('sha256').update(JSON.stringify({name:c.name,mark:c.regulationMark,stage:c.stage,evolvesFrom:c.evolvesFrom,
    hp:c.hp,types:c.cardType,weakness:c.weakness,resistance:c.resistance,retreat:c.retreat,
    attacks:c.attacks,powers:c.powers,text:c.text,tags:c.tags,energy:c.provides,
    reducer:c.reduceEffect.toString(),inline:(c.attacks||[]).map((a:any)=>a.effect?.toString())})).digest('hex');
  return {key:c.fullName,name:c.name,set:c.set,number:c.setNumber,mark:c.regulationMark,
    category:SuperType[c.superType],stage:Stage[c.stage],evolvesFrom:c.evolvesFrom||'',hp:c.hp||null,
    types:(c.cardType||[]).map((t:any)=>CardType[t]),weakness:c.weakness||[],resistance:c.resistance||[],
    retreat:(c.retreat||[]).map((t:any)=>CardType[t]),trainerType:TrainerType[c.trainerType],
    energyType:EnergyType[c.energyType],provides:(c.provides||[]).map((t:any)=>CardType[t]),
    attacks:(c.attacks||[]).map((a:any)=>({name:a.name,cost:(a.cost||[]).map((t:any)=>CardType[t]),damage:a.damage,calculation:a.damageCalculation||'',text:a.text})),
    abilities:(c.powers||[]).map((p:any)=>({name:p.name,type:p.powerType,text:p.text,
      useWhenInPlay:!!p.useWhenInPlay,useFromHand:!!p.useFromHand,useFromDiscard:!!p.useFromDiscard})),text:c.text||'',tags:c.tags,
    implementation:{className:prototype.constructor.name,customReducer:custom,inlineEffect:inline,
      templates:templateBindings.get(c.fullName)||[],signature,
      metadataReview:review?{reason:review.reason,source:review.english_source}:null,
      needsAudit:!!review||(hasEffect&&(!custom||emptyReducer)&&!inline)}}
}
export const catalog={scope:['H','I','J'],rulesId:RULES_ID,complete:false,
  verification:'source implementations plus regression-tested adapters; not a complete per-card rules certification',
  cards:cards.map(metadata),duplicates,discoveryIssues};
