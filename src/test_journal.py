import io
import json
import unittest
from scout_journal import Journal,encode,decode,apply_guards


class JournalTests(unittest.TestCase):
    def test_lossless_history(self):
        hero=dict(node=9,sid='hero',army={'u':3},mp=25,xp=0)
        first=dict(day=1,w=20,h=20,zone=[0,1,2,20,21,50],active='1',time=1,
                   heroes={'1':hero},battle=False,res={'gold':30},new=[0,1])
        moved={**first,'time':2,'new':[],'heroes':{'1':dict(hero,node=10,mp=24)}}
        moved.pop('zone')
        joined={**moved,'time':3,'heroes':{'1':hero,'2':dict(hero,node=11)}}
        lost={**moved,'time':4,'battle':True,'res':{'gold':0}}
        rows=[first,moved,joined,lost,{**lost,'time':5,'day':2}]
        history=[]
        for row in rows:
            previous=history[-1] if history else None
            event=encode(row,previous)
            if row is moved:
                self.assertEqual(event['changes'],{'1':{'node':10,'mp':24}})
                self.assertNotIn('res',event)
            history.append(decode(json.loads(json.dumps(event)),previous))
        self.assertEqual(history,rows)

    def test_guard_events(self):
        out=io.StringIO()
        writer=Journal(out)
        one={'start':1,'ranges':{'elf_tracker_upg':'10–19'}}
        two={'start':2,'ranges':{'esquire':'10–19','esquire_upg_alt':'20–49'}}
        writer.update_guards({1:one},1)
        writer.update_guards({1:one,2:two},2)
        writer.update_guards({2:two},3)
        history=[]
        active={}
        for line in out.getvalue().splitlines():
            apply_guards(history,active,json.loads(line))
        self.assertEqual(len(history),2)
        self.assertEqual(history[0]['end'],3)
        self.assertEqual(active[2]['ranges'],two['ranges'])
        self.assertEqual(active[2]['units'],list(two['ranges']))
