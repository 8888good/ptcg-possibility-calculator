import overrides from './data/metadata_overrides.json';
import { CardType,Stage } from './vendor/twinleaf/game/store/card/card-types';
import { isDeepStrictEqual } from 'node:util';
const equal=isDeepStrictEqual;
export function metadataReview(key:string){
  return (overrides as any).needs_review?.find((row:any)=>row.key===key)||null;
}
export function printingMetadata(c:any){return {
  mark:c.regulationMark,stage:Stage[c.stage],hp:c.hp??null,
  types:(c.cardType||[]).map((t:any)=>CardType[t]),retreat:(c.retreat||[]).map((t:any)=>CardType[t]),
  evolvesFrom:c.evolvesFrom||'',
  weakness:(c.weakness||[]).map((w:any)=>({type:CardType[w.type],value:w.value??2,mode:w.value===undefined?'multiply':'add'})),
  resistance:(c.resistance||[]).map((w:any)=>({type:CardType[w.type],value:w.value})),
  attacks:(c.attacks||[]).map((a:any)=>({cost:(a.cost||[]).map((t:any)=>CardType[t]),damage:a.damage,calculation:a.damageCalculation||''}))
};}
export function applyMetadataOverrides(c:any){
  const rule=overrides.corrections.find((r:any)=>r.key===c.fullName);
  if(!rule)return;
  const all=printingMetadata(c) as any;
  const current=Object.fromEntries(Object.keys(rule.expected).map(k=>[k,all[k]]));
  if((rule.expected as any).weakness?.some((w:any)=>w.mode===undefined)){
    current.weakness=(current.weakness as any[]).map(({mode,...w}:any)=>w);
  }
  if(equal(current,rule.corrected))return;
  if(!equal(current,rule.expected))throw Error('卡牌資料修正與原始版本不符：'+c.fullName);
  const fixed:any=rule.corrected;
  if(!['H','I','J'].includes(fixed.mark)||!Number.isInteger(fixed.hp)||fixed.hp<10||fixed.hp>10000)throw Error('卡牌資料修正不合法。');
  if(!['BASIC','STAGE_1','STAGE_2'].includes(fixed.stage)||fixed.attacks.length!==c.attacks.length)throw Error('進化／招式資料修正不合法。');
  const convert=(values:any[])=>values.map(value=>{
    if(typeof value!=='string'||typeof CardType[value as keyof typeof CardType]!=='number')throw Error('未知的能量或屬性。');
    return CardType[value as keyof typeof CardType];
  });
  c.regulationMark=fixed.mark;c.hp=fixed.hp;c.stage=Stage[fixed.stage as keyof typeof Stage];
  c.cardType=convert(fixed.types);c.retreat=convert(fixed.retreat);
  if(fixed.evolvesFrom!==undefined){
    if(typeof fixed.evolvesFrom!=='string'||fixed.evolvesFrom.length>150)throw Error('進化來源不合法。');
    c.evolvesFrom=fixed.evolvesFrom;
  }
  if(fixed.weakness){
    if(!fixed.weakness.every((w:any)=>w.value===2&&(!w.mode||w.mode==='multiply')))throw Error('弱點數值不合法。');
    // The upstream engine encodes x2 by omitting value. A numeric value means
    // additive old-format weakness (+20 etc.), not a multiplication factor.
    c.weakness=fixed.weakness.map((w:any)=>({type:convert([w.type])[0]}));
  }
  if(fixed.resistance){
    if(!fixed.resistance.every((w:any)=>Number.isInteger(w.value)&&w.value<=0&&w.value>=-1000))throw Error('抵抗力數值不合法。');
    c.resistance=fixed.resistance.map((w:any)=>({type:convert([w.type])[0],value:w.value}));
  }
  fixed.attacks.forEach((a:any,i:number)=>{
    if(!Number.isInteger(a.damage)||a.damage<0||a.damage>10000||!['','+','×','x','-'].includes(a.calculation))throw Error('招式數值修正不合法。');
    c.attacks[i].cost=convert(a.cost);c.attacks[i].damage=a.damage;c.attacks[i].damageCalculation=a.calculation;
  });
}
