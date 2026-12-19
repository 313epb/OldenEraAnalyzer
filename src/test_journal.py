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

class EquipmentTests(unittest.TestCase):
    def test_equipment_frames(self):
        from equipment import unpack_doll,SLOTS
        slots=[dict(type=t,items=[-1]*n) for t,n in SLOTS]
        slots[7]['items']=[1,0]
        slots[8]['items'][3]=2
        gear=unpack_doll(slots,lambda i:dict(id=i,configSid='artifact'+str(i),level=i+1))
        self.assertEqual(len(gear),14)
        self.assertEqual(gear[7:9],[['artifact1',2],['artifact0',1]])
        self.assertEqual(gear[12],['artifact2',3])
        before=dict(day=1,time=1,active='0',res={},w=4,h=4,new=[],battle=False,heroes={'0':dict(equipment=gear)})
        after=dict(before,time=2,heroes={'0':dict(equipment=[None]*14)})
        self.assertEqual(decode(encode(after,before),before),after)
        self.assertIsNotNone(before['heroes']['0']['equipment'][7])
        with self.assertRaises(ValueError):unpack_doll(slots[:-1],None)

    def test_live_doll_layout(self):
        import struct,sys
        from types import SimpleNamespace
        from unittest.mock import patch
        from equipment import equipment,SLOTS
        data=bytearray(16000)
        def put(addr,fmt,*args):struct.pack_into('<'+fmt,data,addr,*args)
        def string(addr,value):
            put(addr+16,'i',len(value))
            data[addr+20:addr+20+len(value)*2]=value.encode('utf-16le')
        put(100+128,'Q',400)
        put(416,'Q',500)
        string(500,'hero_doll')
        put(432,'Q',600)
        put(624,'i',10)
        for i,(kind,n) in enumerate(SLOTS):
            addr=1000+i*200
            put(632+i*8,'Q',addr)
            put(addr+16,'i',kind)
            put(addr+32,'Q',addr+100)
            put(addr+124,'i',n)
            put(addr+132,str(n)+'i',*([0] if kind==4 else [-1]*n))
        put(4000+64,'Q',5000)
        put(5016,'Q',6000)
        put(6024,'i',1)
        put(6032,'Q',7000)
        put(7016,'iiQ',0,2,8000)
        string(8000,'helmet_artifact')
        api=SimpleNamespace(name=lambda _: 'T[]',q=lambda p:struct.unpack_from('<Q',data,p)[0],
                            read=lambda p,n:bytes(data[p:p+n]))
        with patch.dict(sys.modules,oe_log=api):
            self.assertEqual(equipment(4000,100)[3],['helmet_artifact',2])
            put(624,'i',9)
            self.assertIsNone(equipment(4000,100))
