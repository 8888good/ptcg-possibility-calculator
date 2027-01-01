"""Official printing metadata, kept separate from executable effect programs."""
from dataclasses import asdict
from pathlib import Path
import hashlib,json,re
from .website import DetailParser,parse_card_page,clean,BASE

def parse_listing(html):
    parser=DetailParser();parser.feed(html);root=parser.root
    totals={clean(n.text()) for n in root.nodes('p','resultNumber')}
    if len(totals)!=1 or not next(iter(totals)).isdigit():raise ValueError('官方卡牌索引的總數無法確認。')
    cards={}
    for link in root.nodes('a'):
        match=re.fullmatch(r'/tw/card-search/detail/(\d+)/',link.attrs.get('href',''))
        if match:cards[int(match[1])]=clean(link.text())
    return int(next(iter(totals))),cards

def _energy(node):
    return [Path(n.attrs.get('src','')).stem for n in node.nodes('img') if '/energy/' in n.attrs.get('src','')]

def parse_definition(html,official_id):
    parser=DetailParser();parser.feed(html);root=parser.root
    headers=root.nodes('h1','pageHeader')
    if len(headers)!=1:raise ValueError('卡牌名稱無法確認。')
    header=headers[0]
    name=clean(''.join(child if isinstance(child,str) else child.text() if 'evolveMarker' not in child.attrs.get('class','').split() else '' for child in header.children))
    card=parse_card_page(html,official_id,name)
    if card.kind=='basic_energy':return None
    info=root.nodes('section','cardInformationColumn')[0]
    profile=json.loads(card.profile_json) if card.profile_json else {}
    attacks=[];abilities=[];clauses=[]
    for block in info.nodes('div','skillInformation'):
        kinds=block.nodes('h3','commonHeader');kind=clean(kinds[0].text()) if kinds else ''
        skills=block.nodes('div','skill')
        if not skills:skills=[block]
        for skill in skills:
            names=skill.nodes('span','skillName');effects=skill.nodes('p','skillEffect');damage=skill.nodes('span','skillDamage')
            text='\n'.join(clean(n.text()) for n in effects)
            row={'name':clean(names[0].text()) if names else kind,'text':text}
            if kind=='招式':
                costs=skill.nodes('span','skillCost')
                attacks.append({**row,'cost':_energy(costs[0]) if costs else [],'damage':clean(damage[0].text()) if damage else ''})
            elif kind=='特性':abilities.append(row)
            elif text:clauses.append({'kind':kind,**row})
    hp_nodes=info.nodes('p','mainInfomation');hp=hp_nodes[0].nodes('span','number') if hp_nodes else []
    weak=info.nodes('td','weakpoint');resist=info.nodes('td','resist');retreat=info.nodes('td','escape')
    expansion=root.nodes('section','expansionName')
    definition={'schema_version':1,'printing':asdict(card),'source':card.source,'retrieved_at':card.retrieved_at,
        'source_sha256':hashlib.sha256(html.encode('utf-8')).hexdigest(),'profile':profile,
        'hp':int(clean(hp[0].text())) if hp and clean(hp[0].text()).isdigit() else None,
        'attacks':attacks,'abilities':abilities,'other_clauses':clauses,
        'weakness':{'types':_energy(weak[0]),'value':clean(weak[0].text())} if weak else None,
        'resistance':{'types':_energy(resist[0]),'value':clean(resist[0].text())} if resist else None,
        'retreat':len(_energy(retreat[0])) if retreat else None}
    return definition

def load_catalog(directory):
    path=Path(directory)
    return {data['printing']['card_id']:data for file in sorted(path.glob('TW-*.json'))
            if (data:=json.loads(file.read_text(encoding='utf-8')))['printing']['mark'] in {'H','I','J'}}
