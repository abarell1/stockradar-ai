"""Free-source discovery. Provider observations are not independently verified evidence."""
import math, re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor

def discover(t, headlines, now):
    import yfinance as yf
    from signals import assess
    obj=yf.Ticker(t); result={'news':[], 'events':[], 'fundamentals':{}, 'contracts':[], 'errors':{}}
    for h in headlines:
        try:
            dt=parsedate_to_datetime(h['published']); age=(now-dt).total_seconds()
            if not 0<=age<=72*3600: continue
        except (ValueError,TypeError,KeyError): continue
        title=h['title']; pos=bool(re.search(r'\b(approval|approved|raises guidance|beats estimates|wins contract|buyback)\b',title,re.I)); neg=bool(re.search(r'\b(rejection|rejected|cuts guidance|misses estimates|offering|bankruptcy)\b',title,re.I))
        result['news'].append(dict(h,direction='CALL' if pos and not neg else 'PUT' if neg and not pos else 'neutral',reason='Headline keyword match only; verify original announcement'))
    try:
        cal=obj.calendar
        for d in (cal or {}).get('Earnings Date',[]):
            days=(d-now.date()).days if not isinstance(d,datetime) else (d.date()-now.date()).days
            if 0<=days<=30:result['events'].append({'date':str(d),'type':'Earnings (provider estimate; confirm IR)','url':f'https://finance.yahoo.com/quote/{t}/calendar/'})
    except Exception as e:result['errors']['calendar']=str(e)
    try:
        info=obj.info
        for k in ('marketCap','totalCash','totalDebt','revenueGrowth','profitMargins','shortPercentOfFloat','beta','exchange','currency'):
            v=info.get(k)
            if isinstance(v,(int,float)) and math.isfinite(v) or isinstance(v,str):result['fundamentals'][k]=v
        if not result['fundamentals']:raise ValueError('No fundamentals returned')
    except Exception as e:result['errors']['fundamentals']=str(e)
    try:
        expiries=[x for x in obj.options if 14<=(datetime.fromisoformat(x).date()-now.date()).days<=45][:2]
        for exp in expiries:
            chain=obj.option_chain(exp)
            for direction,frame in [('CALL',chain.calls),('PUT',chain.puts)]:
                for _,r in frame.iterrows():
                    try:
                        b,a,k,oi,v,iv=[float(r[x]) for x in ('bid','ask','strike','openInterest','volume','impliedVolatility')]
                        if not all(map(math.isfinite,(b,a,k,oi,v,iv))) or not (0<b<=a<=.5 and (a-b)/((a+b)/2)<=.15 and oi>=100 and v>=20 and iv>0 and k>0 and r.get('contractSize')=='REGULAR' and r.get('currency')=='USD'):continue
                        result['contracts'].append(dict(type=direction,expiry=exp,strike=k,bid=b,ask=a,oi=int(oi),volume=int(v),iv=iv,cost=round(a*100,2),break_even=round(k+a if direction=='CALL' else k-a,2),symbol=str(r['contractSymbol']),last_trade=str(r.get('lastTradeDate')),retrieved_at=datetime.now(timezone.utc).isoformat(),quote_time=None,delta=None,theta=None,verified=False,source_url=f'https://finance.yahoo.com/quote/{t}/options/',reason='Bid/ask timestamp and Greeks unavailable; research only'))
                    except (ValueError,TypeError,KeyError,ZeroDivisionError):continue
        result['contracts']=sorted(result['contracts'],key=lambda c:(c['ask']-c['bid'])/((c['ask']+c['bid'])/2))[:12]
        result['expiries_checked']=expiries
    except Exception as e:result['errors']['options']=str(e)
    return result

def collect_all(quotes,results,sources,now):
    def one(q):
        t=q['ticker']
        if q.get('status')!='success':return t,{'errors':{'quote':'Unavailable'},'news':[],'events':[],'fundamentals':{},'contracts':[]}
        try:return t,discover(t,results.get('News '+t,[]) if sources.get('News '+t,{}).get('status')=='success' else [],now)
        except Exception as e:return t,{'errors':{'discovery':str(e)},'news':[],'events':[],'fundamentals':{},'contracts':[]}
    with ThreadPoolExecutor(max_workers=2) as pool:return dict(pool.map(one,quotes))
