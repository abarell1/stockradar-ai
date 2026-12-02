"""Conservative SEC XBRL scoring; same currency, comparable annual periods."""
import json
from datetime import date

def fetch(cik,get,now):
    if not cik:return None
    url='https://data.sec.gov/api/xbrl/companyfacts/CIK'+cik+'.json'
    facts=json.loads(get(url))['facts'].get('us-gaap',{})
    def rows(tags,annual=False):
        for tag in tags:
            r=[x for x in facts.get(tag,{}).get('units',{}).get('USD',[]) if x.get('form') in ('10-K','10-Q','20-F','40-F') and x.get('filed','9999')<=now.date().isoformat() and x.get('end') and isinstance(x.get('val'),(int,float))]
            if annual:r=[x for x in r if x.get('start') and 330<=(date.fromisoformat(x['end'])-date.fromisoformat(x['start'])).days<=380]
            if r:return sorted(r,key=lambda x:(x['end'],x['filed']),reverse=True)
        return []
    rev=rows(['RevenueFromContractWithCustomerExcludingAssessedTax','Revenues','SalesRevenueNet'],True); net=rows(['NetIncomeLoss','ProfitLoss'],True); assets=rows(['AssetsCurrent']); liabilities=rows(['LiabilitiesCurrent'])
    if not all((rev,net,assets,liabilities)):return None
    r=rev[0]; prior=next((x for x in rev if 330<=(date.fromisoformat(r['end'])-date.fromisoformat(x['end'])).days<=400),None); n=next((x for x in net if x['end']==r['end']),None); l=next((x for x in liabilities if x['end']==assets[0]['end']),None)
    if not prior or not n or not l or prior['val']<=0 or r['val']<=0 or l['val']<=0:return None
    if (now.date()-date.fromisoformat(r['end'])).days>550 or (now.date()-date.fromisoformat(l['end'])).days>200:return None
    return dict(url=url,revenue_growth=r['val']/prior['val']-1,margin=n['val']/r['val'],current_ratio=assets[0]['val']/l['val'],annual_end=r['end'],balance_end=l['end'])

def score(f,direction):
    bull=direction=='CALL';return sum(w for w,x in [(4,f['current_ratio']>=1),(3,f['revenue_growth']>0),(3,f['margin']>0)] if x==bull)
