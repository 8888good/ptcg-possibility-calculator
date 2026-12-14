"""Instrument real cache lookups, including across lazy path forks."""
class AnalysisCache(dict):
    def __init__(self,*args,hits=0,misses=0,**kwargs):
        super().__init__(*args,**kwargs);self.hits=hits;self.misses=misses
    def __contains__(self,key):
        found=super().__contains__(key)
        if found:self.hits+=1
        else:self.misses+=1
        return found
    def fork(self):return AnalysisCache(self,hits=self.hits,misses=self.misses)
    def statistics(self):
        total=self.hits+self.misses
        return dict(hits=self.hits,misses=self.misses,hit_rate=self.hits/total if total else None)
