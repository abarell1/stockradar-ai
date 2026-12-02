"""Optional Tradier production quotes. Entitlement and timestamp checks are mandatory."""
import os,json,urllib.request,urllib.parse,math
from datetime import datetime,timezone

def chain(t,expiry,now):
    token=os.getenv('TRADIER_TOKEN');out=[]
    if not token:return out
    url='https://api.tradier.com/v1/markets/options/chains?'+urllib.parse.urlencode({'symbol':t,'expiration':expiry,'greeks':'true'})
    req=urllib.request.Request(url,headers={'Authorization':'Bearer '+token,'Accept':'application/json'})
    with urllib.request.urlopen(req,timeout=12) as r:rows=(json.load(r).get('options') or {}).get('option') or []
    if isinstance(rows,dict):rows=[rows]
    for x in rows:
        try:
            b,a,k=map(float,(x['bid'],x['ask'],x['strike']));g=x['greeks'];delta,theta,iv=map(float,(g['delta'],g['theta'],g['mid_iv'])); ts=min(int(x['bid_date']),int(x['ask_date']));qt=datetime.fromtimestamp(ts/1000,timezone.utc);age=(now-qt).total_seconds(); direction=x['option_type'].upper();oi=int(x['open_interest']);vol=int(x['volume']);days=(datetime.fromisoformat(expiry).date()-now.date()).days
            if not all(map(math.isfinite,(b,a,k,delta,theta,iv))) or not (0<=age<=900 and .25<=a<=.50 and 0<b<=a and (a-b)/((a+b)/2)<=.15 and oi>=100 and vol>=20 and 14<=days<=45 and x.get('contract_size')==100 and x.get('root_symbol')==t and .3<=abs(delta)<=.75 and (delta>0)==(direction=='CALL') and iv>0):continue
            out.append(dict(type=direction,expiry=expiry,strike=k,bid=b,ask=a,oi=oi,volume=vol,iv=iv,delta=delta,theta=theta,quote_time=qt.isoformat(),symbol=x['symbol'],multiplier=100,verified=True,source_url='https://documentation.tradier.com/brokerage-api/markets/get-options-chains',cost=round(a*100,2),max_loss=round(a*100,2),break_even=round(k+a if direction=='CALL' else k-a,2),target1=round(a*1.5,2),target2=round(a*2,2),risk_exit=round(a*.65,2)))
        except (KeyError,ValueError,TypeError,OverflowError,ZeroDivisionError):continue
    return out
