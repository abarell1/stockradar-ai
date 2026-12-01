"""Conservative research scoring; human-reviewed evidence required for qualification."""
import math
from datetime import datetime, timezone

def assess(q, evidence, now):
    p=q.get('price'); i=q.get('indicators',{}); out=[]
    for direction in ('CALL','PUT'):
        bull=direction=='CALL'; parts=dict.fromkeys(('news','technical','volume','catalyst','options','fundamentals'))
        valid=q.get('status')=='success' and q.get('currency')=='USD' and isinstance(p,(int,float)) and p>0
        try: age=(now-datetime.fromisoformat(q['quote_time'])).total_seconds(); valid=valid and 0<=age<=3600
        except (KeyError,ValueError,TypeError): valid=False
        if valid and all(i.get(k) is not None for k in ('rsi','macd','signal','sma20','sma50','sma200')):
            parts['technical']=5*sum([50<=i['rsi']<=70 if bull else 30<=i['rsi']<=50,i['macd']>i['signal'] if bull else i['macd']<i['signal'],p>i['sma20']>i['sma50'] if bull else p<i['sma20']<i['sma50'],p>i['sma200'] if bull else p<i['sma200']])
        if valid and i.get('relative_volume') is not None and q.get('change_pct') is not None: parts['volume']=min(15,round(max(0,i['relative_volume']-1)*10)) if q['change_pct']*(1 if bull else -1)>0 else 0
        # External evidence is deliberately not inferred from RSS headlines.
        reviewed=evidence.get(q['ticker'],{}).get(direction,{})
        for k,cap in [('news',30),('catalyst',15),('fundamentals',10)]:
            e=reviewed.get(k,{})
            try:
                age=(now-datetime.fromisoformat(e['reviewed_at'])).total_seconds()
                if 0<=age<=86400 and e.get('verified') is True and e.get('url','').startswith('https://') and e.get('reason') and type(e.get('points')) is int and 0<=e['points']<=cap:parts[k]=e['points']
            except (KeyError,TypeError,ValueError):pass
        # Options require an independently timestamped bid/ask and Greeks; no invented values.
        contracts=[]
        for c in reviewed.get('contracts',[]):
            try:
                age=(now-datetime.fromisoformat(c['quote_time'])).total_seconds(); days=(datetime.fromisoformat(c['expiry']).date()-now.date()).days
                b,a,k,delta,theta,iv=[float(c[x]) for x in ('bid','ask','strike','delta','theta','iv')]; mid=(a+b)/2
                if not (valid and c.get('verified') is True and c.get('source_url','').startswith('https://') and c.get('type')==direction and c.get('multiplier')==100 and 0<=age<=900 and 14<=days<=45 and 0<b<=a<=.5 and a>=.25 and (a-b)/mid<=.15 and c['oi']>=100 and c['volume']>=20 and .3<=abs(delta)<=.65 and (delta>0)==bull and k>0 and iv>0 and math.isfinite(theta)):continue
                contracts.append(dict(c,cost=round(a*100,2),break_even=round(k+a if bull else k-a,2),max_loss=round(a*100,2),target1=round(a*1.5,2),target2=round(a*2,2),risk_exit=round(a*.65,2)))
            except (KeyError,ValueError,TypeError,ZeroDivisionError):continue
        if contracts:parts['options']=10
        score=sum(x for x in parts.values() if x is not None); complete=valid and all(x is not None for x in parts.values()); qualified=complete and score>=80 and 1<=p<=50
        label=('STRONG BUY' if score>=90 else 'BUY') if qualified and bull else ('STRONG PUT' if score>=90 else 'PUT') if qualified else 'UNCONFIRMED' if not complete else 'WATCH' if score>=70 else 'WAIT' if score>=60 else 'NO TRADE'
        out.append(dict(ticker=q['ticker'],direction=direction,score=score,coverage=sum(cap for key,cap in zip(parts,(30,20,15,15,10,10)) if parts[key] is not None),components=parts,qualified=qualified,label=label,contracts=contracts if qualified else [],evidence=reviewed,price=p,quote_time=q.get('quote_time')))
    return out

def provisional(a,d):
    """Separate discovery score; never promotes an unverified signal."""
    parts=dict(a['components']); direction=a['direction']; f=d.get('fundamentals',{})
    if parts['news'] is None and d.get('news'):
        parts['news']=min(15,5*sum(h['direction']==direction for h in d['news']))
    if parts['catalyst'] is None and d.get('events'):parts['catalyst']=5
    if parts['options'] is None and any(c['type']==direction for c in d.get('contracts',[])):parts['options']=5
    if parts['fundamentals'] is None and all(k in f for k in ('totalCash','totalDebt','revenueGrowth','profitMargins')):
        checks=[f['totalCash']>=f['totalDebt'],f['revenueGrowth']>0,f['profitMargins']>0]
        parts['fundamentals']=sum(2 for x in checks if x==(direction=='CALL'))
    a['discovery_components']=parts;a['discovery_score']=sum(v for v in parts.values() if v is not None)
    return a
