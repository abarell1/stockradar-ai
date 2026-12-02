"""Research ranking, not a calibrated prediction. Never upgrades verification."""
import math,re
from datetime import datetime
ALIASES={'NVDA':'Nvidia','AMD':'Advanced Micro Devices','SMCI':'Super Micro','INTC':'Intel','INFQ':'Infleqtion','SOUN':'SoundHound','BBAI':'BigBear','QBTS':'D-Wave','RGTI':'Rigetti','IONQ':'IonQ','CAPR':'Capricor','FLGT':'Fulgent','VERU':'Veru','MDWD':'MediWound','CHPT':'ChargePoint','PLUG':'Plug Power','HUT':'Hut 8','SMR':'NuScale','OKLO':'Oklo','VSNT':'Versant','NIO':'Nio','BULL':'Webull','SOFI':'SoFi','RKLB':'Rocket Lab'}
def classify(t,h):
    title=h['title']; alias=ALIASES.get(t,t)
    if not re.search(r'(?<!\w)(?:'+re.escape(alias)+'|'+re.escape(t)+r')(?!\w)',title,re.I):return None
    pos=re.search(r'\b(approv(?:al|ed)|raises guidance|beats estimates|wins contract|buyback|expand(?:s|ed)? collaboration|partnership|multiyear.{0,35}deal|chip deal|begins high.volume production|launches|unveiled|awarded contract|acquisition|insider purchase|positive trial results|upgraded)\b',title,re.I)
    neg=re.search(r'\b(rejection|rejected|cuts guidance|misses estimates|offering|bankruptcy|downgrade|clinical hold|negative trial results|dilution)\b',title,re.I)
    return dict(h,impact=10 if re.search(r'FDA|guidance|acquisition|bankruptcy|clinical hold',title,re.I) else 5,direction='CALL' if pos and not neg and not re.search(r'\b(could|may|rumor|reportedly|considers|eyes)\b',title,re.I) else 'PUT' if neg and not pos else 'neutral',reason='Headline heuristic; relevance and impact require original-source review')
def enrich(q,d,a,now):
    p=q.get('price'); bull=a['direction']=='CALL'; direction=a['direction']; parts=dict(a['components']); i=q.get('indicators',{})
    # Completed-session research remains visible after market close; never fresh qualification.
    if q.get('status')=='success' and q.get('currency')=='USD' and p and all(i.get(k) is not None for k in ('rsi','macd','signal','sma20','sma50','sma200')):
        parts['technical']=5*sum([50<=i['rsi']<=70 if bull else 30<=i['rsi']<=50,i['macd']>i['signal'] if bull else i['macd']<i['signal'],p>i['sma20']>i['sma50'] if bull else p<i['sma20']<i['sma50'],p>i['sma200'] if bull else p<i['sma200']])
        if i.get('relative_volume') is not None:parts['volume']=min(15,round(max(0,i['relative_volume']-1)*10)) if (q.get('change_pct') or 0)*(1 if bull else -1)>0 else 0
    news=[h for h in (d.get('news') or []) if isinstance(h,dict)]; matches=[h for h in news if h.get('direction')==direction]; opposite=[h for h in news if h.get('direction') in ('CALL','PUT') and h.get('direction')!=direction]
    if parts['news'] is None and news:parts['news']=max(0,min(30,max((h.get('impact',5) for h in matches),default=0)-max((h.get('impact',5) for h in opposite),default=0))) # avoid stacking duplicate coverage
    if parts['catalyst'] is None and d.get('events'):parts['catalyst']=min(15,max(3 if not e.get('verified') else min(15,e.get('impact',5)) for e in d['events'])) # timing only, not directional evidence
    f=d.get('fundamentals',{}); keys=('totalCash','totalDebt','revenueGrowth','profitMargins')
    if parts['fundamentals'] is None and all(k in f for k in keys):parts['fundamentals']=sum(w for w,x in zip((4,3,3),(f['totalCash']>=f['totalDebt'],f['revenueGrowth']>0,f['profitMargins']>0)) if x==bull)
    contracts=[]
    if p and q.get('status')=='success':
        for c in d.get('contracts',[]):
            if c['type']!=direction:continue
            days=(datetime.fromisoformat(c['expiry']).date()-now.date()).days
            if days<=0:continue
            move=(c['break_even']/p-1)*100*(1 if bull else -1); otm=max(0,(c['strike']/p-1)*(1 if bull else -1)); spread=(c['ask']-c['bid'])/((c['ask']+c['bid'])/2)
            if otm>.12 or move>15 or move< -20 or c['cost']<25:continue
            # Reject gross intrinsic-value inconsistencies; adjusted deliverables still require independent verification.
            intrinsic=max(0,(p-c['strike'])*(1 if bull else -1))
            if c['ask']+max(.05,.02*p)<intrinsic:continue
            # Black-Scholes approximation, zero dividend, assumed 4% rate; not observed Greeks.
            s=p;k=c['strike'];v=c['iv'];T=days/365;r=.04;d1=(math.log(s/k)+(r+v*v/2)*T)/(v*math.sqrt(T));d2=d1-v*math.sqrt(T);N=lambda x:(1+math.erf(x/math.sqrt(2)))/2;pdf=math.exp(-d1*d1/2)/math.sqrt(2*math.pi);delta=N(d1) if bull else N(d1)-1;theta=(-s*pdf*v/(2*math.sqrt(T))+(-r*k*math.exp(-r*T)*N(d2) if bull else r*k*math.exp(-r*T)*N(-d2)))/365
            if abs(delta)<.20:continue
            contracts.append(dict(c,required_move=round(move,2),estimated_delta=round(delta,3),estimated_theta=round(theta,4),spread_pct=round(spread*100,2),days=days,rank=round(abs(delta)*30+min(c['oi']/1000,10)+min(c['volume']/100,10)-spread*30-max(0,move),2)))
    contracts.sort(key=lambda c:c['rank'],reverse=True)
    if parts['options'] is None and contracts:
        c=contracts[0]; parts['options']=sum((3 if c['spread_pct']<=5 else 2 if c['spread_pct']<=10 else 1, 2 if c['oi']>=1000 else 1, 2 if c['volume']>=200 else 1, 2 if abs(c['estimated_delta'])>=.45 else 1, 1 if c['required_move']<=5 else 0))
    a.update(discovery_components=parts,discovery_score=sum(v for v in parts.values() if v is not None),research_coverage=sum(cap for k,cap in zip(parts,(30,20,15,15,10,10)) if parts[k] is not None),research_contracts=contracts[:3],research_news=matches[:3],research_events=d.get('events',[]),research_label='Bullish research' if bull else 'Bearish research')
    if p and q.get('status')=='success':
        risk=p*.04; sign=1 if bull else -1;a['scenario']={'entry':round(p,2),'exit':round(p-sign*risk,2),'target1':round(p+sign*2*risk,2),'target2':round(p+sign*3*risk,2),'method':'Illustrative 4% risk / 2R and 3R, not technical levels or forecasts'}
    return a
