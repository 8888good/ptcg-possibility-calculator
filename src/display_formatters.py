"""User-facing labels and formatting; never mutates probability data."""
import math
from html import escape
from .typed_presentation import GOALS,HORIZONS,METHODS

def label(value,mapping):
    return mapping.get(getattr(value,'value',value),'未確認項目')

def percent(value,precision=1):
    if value is None:return 'N/A'
    if not isinstance(value,(int,float)) or not math.isfinite(value) or not 0<=value<=1:return '未確認'
    minimum=10**-precision
    if 0<value*100<minimum:return '<'+f'{minimum:.{precision}f}%'
    return f'{value*100:.{precision}f}%'

def positive(value):return isinstance(value,(int,float)) and math.isfinite(value) and value>0
def text(value):return escape(str(value))

def resource_text(cost):
    labels={'actions':'行動','cards_used':'使用卡牌','cards_discarded':'進入棄牌區','cards_consumed':'累積卡牌消耗期望值'}
    return '；'.join(f'{labels[k]} {v:.1f}' for k,v in cost.items() if k in labels) or '沒有額外消耗'

def error_text(error):
    message=str(error)
    if 'No such file' in message or 'Errno 2' in message:return '找不到指定檔案，請重新選擇有效檔案。'
    if message.startswith(('Traceback','<','{')) or any(x in message for x in ('KeyError','AttributeError','TypeError','NoneType','object at 0x','Traceback (')):return '操作未完成，請確認輸入內容；完整資訊可由除錯視窗查看。'
    return message.removeprefix('ValueError: ').removeprefix('TypeError: ')
