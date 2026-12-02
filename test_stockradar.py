import unittest
from autonomous import event_dates,apply
from financials import score
from datetime import datetime,timezone
class Tests(unittest.TestCase):
 def test_dates(self):self.assertEqual(event_dates('Earnings December 9, 2026'),['2026-12-09'])
 def test_financials(self):self.assertEqual(score(dict(current_ratio=2,revenue_growth=.1,margin=.1),'CALL'),10)
 def test_missing(self):
  a=dict(components=dict(news=None,technical=None,volume=None,catalyst=None,options=None,fundamentals=None),discovery_components={},direction='CALL',provider_validated_components={'technical':20,'volume':15},contracts=[])
  apply({'price':5},a,{},datetime.now(timezone.utc),(True,None));self.assertEqual(a['coverage'],35);self.assertFalse(a['qualified'])
if __name__=='__main__':unittest.main()
