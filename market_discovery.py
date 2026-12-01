"""Rotate through exchange-listed symbols; retain a bounded hourly workload."""
import csv,io,os,re
from datetime import timezone

def universe(get,core,now):
    symbols=set(); errors=[]
    for file,col in [('nasdaqlisted.txt','Symbol'),('otherlisted.txt','ACT Symbol')]:
        try:
            rows=csv.DictReader(io.StringIO(get('https://www.nasdaqtrader.com/dynamic/SymDir/'+file).decode()),delimiter='|')
            for r in rows:
                t=r.get(col,''); name=r.get('Security Name','')
                if re.fullmatch('[A-Z]{1,5}',t) and r.get('Test Issue')=='N' and r.get('ETF')=='N' and (file=='nasdaqlisted.txt' or r.get('Exchange')=='N') and not re.search(r'warrant|preferred|rights|units|depositary shares',name,re.I):symbols.add(t)
        except Exception as e:errors.append(str(e))
    pool=sorted(symbols-set(core)); n=24; start=(int(now.timestamp()//3600)*n)%max(1,len(pool)); batch=(pool+pool)[start:start+min(n,len(pool))]
    return list(dict.fromkeys(core+batch)),{'universe_size':len(symbols),'rotation_size':len(batch),'errors':errors,'note':'Rotating exchange directory, not full-market hourly coverage'}
