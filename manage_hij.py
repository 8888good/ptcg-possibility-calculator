"""Offline card coverage and two-player rule inspection; never downloads data."""
from pathlib import Path
from dataclasses import asdict
from collections import Counter
import argparse,json
from src.hij_catalog import load_catalog
from src.duel_templates import compile_card,basic_energies,registry
from src.duel_models import DuelCard,DuelState,new_duel
from src.duel_engine import DuelEngine

def coverage(directory,index=None):
    records=load_catalog(directory);cards={};issues=[]
    for cid,record in records.items():
        try:
            card=compile_card(record);cards[cid]=card
            issues.append({'card_id':cid,'name':card.name,'mark':card.mark,'complete':not card.issues,'issues':list(card.issues),'template_bindings':list(card.bindings),'source':card.source,'source_hash':card.source_hash})
        except (ValueError,KeyError,TypeError) as exc:
            issues.append({'card_id':cid,'name':record['printing']['name'],'mark':record['printing']['mark'],'complete':False,'issues':['資料／模板驗證失敗：'+str(exc)]})
    manifest=json.loads(Path(index).read_text(encoding='utf-8-sig')) if index and Path(index).exists() else {}
    complete=sum(row['complete'] for row in issues)
    report={'schema_version':1,'scope':{'marks':['H','I','J'],'attacks':True,'both_players':True},
        'official_index_total':manifest.get('official_total'),'indexed_count':len(manifest.get('ids',[])),
        'index_complete':manifest.get('index_complete',False),'source_scope':manifest.get('source_scope','unverified'),'loaded_printings':len(records),
        'fully_compiled_printings':complete,'unresolved_printings':len(issues)-complete,
        'all_hij_complete':False,'template_ids':[entry[0] for entry in registry()],
        'marks':dict(Counter(row['mark'] for row in issues)),
        'issues_summary':dict(Counter(reason for row in issues for reason in row['issues'])),
        'template_matches':dict(Counter(binding['template_id'] for row in issues for binding in row.get('template_bindings',[]))),
        'cards':issues,'acquisition_failures':manifest.get('failures',[])}
    # Catalogue completion requires both a complete source snapshot and every
    # printing, not just the small subset whose text happens to compile.
    report['all_hij_complete']=bool(manifest.get('collection_scope_verified') and manifest.get('acquisition_complete') and manifest.get('index_complete') and len(records)==manifest.get('hij_printing_count') and complete==len(records) and records)
    return report,{**basic_energies(),**cards}

def main():
    parser=argparse.ArgumentParser(description='H／I／J卡牌覆蓋與雙方對戰規則工具（離線）')
    commands=parser.add_subparsers(dest='command',required=True)
    audit=commands.add_parser('audit');audit.add_argument('--cards',type=Path,required=True);audit.add_argument('--index',type=Path);audit.add_argument('--output',type=Path,required=True);audit.add_argument('--compiled',type=Path)
    create=commands.add_parser('new-duel');create.add_argument('--catalog',type=Path,required=True);create.add_argument('--decks',type=Path,required=True);create.add_argument('--seed',type=int,default=1);create.add_argument('--output',type=Path,required=True)
    action=commands.add_parser('act');action.add_argument('--state',type=Path,required=True);action.add_argument('--player',type=int,required=True);action.add_argument('--action',type=Path,required=True);action.add_argument('--output',type=Path,required=True)
    view=commands.add_parser('view');view.add_argument('--state',type=Path,required=True);view.add_argument('--player',type=int,required=True);view.add_argument('--output',type=Path,required=True)
    actions=commands.add_parser('actions');actions.add_argument('--state',type=Path,required=True);actions.add_argument('--player',type=int,required=True);actions.add_argument('--output',type=Path,required=True)
    simulate=commands.add_parser('simulate');simulate.add_argument('--catalog',type=Path,required=True);simulate.add_argument('--decks',type=Path,required=True);simulate.add_argument('--samples',type=int,default=100);simulate.add_argument('--seed',type=int,default=1);simulate.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.command=='audit':
        report,cards=coverage(args.cards,args.index);data=report
        if args.compiled:args.compiled.write_text(json.dumps({cid:asdict(card) for cid,card in cards.items()},ensure_ascii=False,indent=2),encoding='utf-8')
        print(f"已讀取 {report['loaded_printings']} 個印刷版本；完整編譯 {report['fully_compiled_printings']}；全卡完成：{report['all_hij_complete']}")
    elif args.command=='new-duel':
        catalog={cid:DuelCard(**card) for cid,card in json.loads(args.catalog.read_text(encoding='utf-8-sig')).items()}
        data=new_duel(catalog,json.loads(args.decks.read_text(encoding='utf-8-sig')),seed=args.seed).to_dict()
    elif args.command=='simulate':
        from src.duel_simulation import analyze_matches
        catalog={cid:DuelCard(**card) for cid,card in json.loads(args.catalog.read_text(encoding='utf-8-sig')).items()}
        data=analyze_matches(catalog,json.loads(args.decks.read_text(encoding='utf-8-sig')),samples=args.samples,seed=args.seed)
    else:
        state=DuelState.from_dict(json.loads(args.state.read_text(encoding='utf-8-sig')))
        if args.command=='view':data=state.public_view(args.player)
        elif args.command=='actions':data=DuelEngine().legal_actions(state,args.player)
        else:data=DuelEngine().act(state,args.player,json.loads(args.action.read_text(encoding='utf-8-sig'))).to_dict()
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
