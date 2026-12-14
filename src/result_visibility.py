"""Display filtering only: preserve full calculation and exported audit data."""
from .result_presentation import percent


def positive(result):
    probability=result.get('probability')
    return result.get('available',True) and probability is not None and probability>0


def rate(value):
    return percent(value) if value is not None and value>0 else '—'


EMPTY='本次沒有可顯示的成功做法，條件與限制請看「規則說明」。'


def display_name(value):
    return (value.replace('兩種順序與四分支','操作順序與後續路線')
            .replace('莉莉艾先用：分支1＋2','莉莉艾先用')
            .replace('月光循環先用：分支3＋4','月光循環先用'))
