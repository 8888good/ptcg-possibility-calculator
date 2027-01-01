"""Whole-clause parsing into parameterized effect instances."""
import re
from .shared_effects import normalized

def number(token):return 1 if token=='acard' else int(re.match(r'\d+',token)[0])

def plan(scope='trainer',hand='keep',mode='fixed',count=0,**extra):
    return dict(scope=scope,hand=hand,draw=dict(mode=mode,count=count),**extra)

def compile_text(text,language='en',scope='trainer'):
    s=normalized(text).replace('’',"'")
    if scope=='ability':
        if language=='en':
            m=re.fullmatch(r'Youmustdiscard(acard|(?:[1-9]|[1-5][0-9]|60)cards)fromyourhandinordertousethisAbility\.Onceduringyourturn,youmaydraw(acard|(?:[1-9]|[1-5][0-9]|60)cards)\.',s)
            if m:return plan(scope,count=1 if m[2]=='acard' else number(m[2]),active_only=False,group='',cost={'discard_hand':1 if m[1]=='acard' else number(m[1])})
            m=re.fullmatch(r'Onceduringyourturn,(?:youmayusethisAbility\.Draw|youmaydraw)(acard|(?:[1-9]|[1-5][0-9]|60)cards?)\.',s)
            if m:return plan(scope,count=1 if m[1]=='acard' else number(m[1]),active_only=False,group='')
            m=re.fullmatch(r"Onceduringyourturn,ifthisPokemonisintheActiveSpot,youmayusethisAbility\.Draw((?:[1-9]|[1-5][0-9]|60))cards\.Youcan'tusemorethan1(.+)Abilityeachturn\.",s.replace('Pokémon','Pokemon'))
            if m:return plan(scope,count=int(m[1]),active_only=True,group=m[2])
        else:
            m=re.fullmatch(r'在自己的回合時可使用1次。從自己的牌庫抽出((?:[1-9]|[1-5][0-9]|60))張卡。',s)
            if m:return plan(scope,count=int(m[1]),active_only=False,group='')
            m=re.fullmatch(r'若這隻寶可夢在戰鬥場上,則在自己的回合時可使用1次。從自己的牌庫抽出((?:[1-9]|[1-5][0-9]|60))張卡。在使用了其他的「(.+)」的回合,這個特性無法使用。',s)
            if m:return plan(scope,count=int(m[1]),active_only=True,group=m[2])
        return None
    if language=='en':
        prefix='Ifyougofirst,youcanusethiscardonyourfirstturn.'
        first=s.startswith(prefix)
        if first:s=s[len(prefix):]
        m=re.fullmatch(r'Discard((?:[1-9]|[1-5][0-9]|60))cardsfromyourhand\.Then,draw((?:[1-9]|[1-5][0-9]|60))cards\.',s)
        if m:return plan(count=int(m[2]),first_turn=first,cost={'discard_hand':int(m[1])})
        m=re.fullmatch(r'Draw((?:[1-9]|[1-5][0-9]|60))cards\.',s)
        if m:return plan(count=int(m[1]),first_turn=first)
        m=re.fullmatch(r'Discardyourhandanddraw((?:[1-9]|[1-5][0-9]|60))cards\.',s)
        if m:return plan(hand='discard',count=int(m[1]),first_turn=first)
        m=re.fullmatch(r'Shuffleyourhandintoyourdeck\.Then,draw((?:[1-9]|[1-5][0-9]|60))cards\.',s)
        if m:return plan(hand='shuffle',count=int(m[1]),first_turn=first)
        m=re.fullmatch(r'Drawcardsuntilyouhave((?:[1-9]|[1-5][0-9]|60))cardsinyourhand\.',s)
        if m:return plan(mode='until',count=int(m[1]),first_turn=first)
        m=re.fullmatch(r'Draw((?:[1-9]|[1-5][0-9]|60))cards\.Ifyouropponenthas([0-6])(orfewer|ormore)?Prizecardsremaining,draw((?:[1-9]|[1-5][0-9]|60))morecards\.',s)
        if m:
            if int(m[1])+int(m[4])>60:return None
            p=plan(mode='opponent_prizes',count=int(m[1]),first_turn=first)
            p['draw'].update(alternative=int(m[1])+int(m[4]),threshold=int(m[2]),comparison={'orfewer':'at_most','ormore':'at_least',None:'exact'}[m[3]]);return p
        m=re.fullmatch(r'Shuffleyourhandintoyourdeck\.Then,draw((?:[1-9]|[1-5][0-9]|60))cards\.Ifyouropponenthas([0-6])(orfewer|ormore)?Prizecardsremaining,draw((?:[1-9]|[1-5][0-9]|60))cardsinstead\.',s)
        if m:
            p=plan(hand='shuffle',mode='opponent_prizes',count=int(m[1]),first_turn=first)
            p['draw'].update(alternative=int(m[4]),threshold=int(m[2]),comparison={'orfewer':'at_most','ormore':'at_least',None:'exact'}[m[3]]);return p
        m=re.fullmatch(r'Shuffleyourhandintoyourdeck\.Then,draw((?:[1-9]|[1-5][0-9]|60))cards\.Ifyouhave(?:exactly)?([0-6])(orfewer|ormore)?Prizecardsremaining,draw((?:[1-9]|[1-5][0-9]|60))cardsinstead\.',s)
        if m:
            p=plan(hand='shuffle',mode='own_prizes',count=int(m[1]),first_turn=first)
            p['draw'].update(alternative=int(m[4]),threshold=int(m[2]),comparison={'orfewer':'at_most','ormore':'at_least',None:'exact'}[m[3]]);return p
        if s=='DrawacardforeachofyourAncientPokémoninplay.':return plan(mode='ancient',count=1,first_turn=first)
    else:
        prefix='這張卡可在先攻玩家的最初回合使用。';first=s.startswith(prefix)
        if first:s=s[len(prefix):]
        m=re.fullmatch(r'這張卡必須將自己的((?:[1-9]|[1-5][0-9]|60))張手牌丟棄才可使用。從自己的牌庫抽出((?:[1-9]|[1-5][0-9]|60))張卡。',s)
        if m:return plan(count=int(m[2]),first_turn=first,cost={'discard_hand':int(m[1])})
        m=re.fullmatch(r'從自己的牌庫抽出((?:[1-9]|[1-5][0-9]|60))張卡。',s)
        if m:return plan(count=int(m[1]),first_turn=first)
        m=re.fullmatch(r'將自己的手牌全部丟棄,從牌庫抽出((?:[1-9]|[1-5][0-9]|60))張卡。',s)
        if m:return plan(hand='discard',count=int(m[1]),first_turn=first)
        m=re.fullmatch(r'將自己的手牌全部放回牌庫並重洗。然後,從牌庫抽出((?:[1-9]|[1-5][0-9]|60))張卡。',s)
        if m:return plan(hand='shuffle',count=int(m[1]),first_turn=first)
        m=re.fullmatch(r'從牌庫抽卡直到自己的手牌滿((?:[1-9]|[1-5][0-9]|60))張為止。',s)
        if m:return plan(mode='until',count=int(m[1]),first_turn=first)
        m=re.fullmatch(r'從自己的牌庫抽出((?:[1-9]|[1-5][0-9]|60))張卡。若對手剩餘獎賞卡的張數為([0-6])張(以下|以上)?,則再抽出((?:[1-9]|[1-5][0-9]|60))張卡。',s)
        if m:
            if int(m[1])+int(m[4])>60:return None
            p=plan(mode='opponent_prizes',count=int(m[1]),first_turn=first)
            p['draw'].update(alternative=int(m[1])+int(m[4]),threshold=int(m[2]),comparison={'以下':'at_most','以上':'at_least',None:'exact'}[m[3]]);return p
        m=re.fullmatch(r'將自己的手牌全部放回牌庫並重洗。然後,從牌庫抽出((?:[1-9]|[1-5][0-9]|60))張卡。若(自己|對手)剩餘獎賞卡的張數為([0-6])張(以下|以上)?,則改為抽出((?:[1-9]|[1-5][0-9]|60))張卡。',s)
        if m:
            p=plan(hand='shuffle',mode='own_prizes' if m[2]=='自己' else 'opponent_prizes',count=int(m[1]),first_turn=first)
            p['draw'].update(alternative=int(m[5]),threshold=int(m[3]),comparison={'以下':'at_most','以上':'at_least',None:'exact'}[m[4]]);return p
        if s=='從牌庫抽出與自己的場上的「古代」寶可夢相同數量的卡。':return plan(mode='ancient',count=1,first_turn=first)
    return None
