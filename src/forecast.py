"""Heuristic v1. The scorer sees only the board before an ordinary attack."""
from statistics import mean
from damage import profile,distance,count

def next_enemy(f):
    order=[f.get('active')]+(f.get('queue') or [])+(f.get('secondary_queue') or [])
    enemies={u['uid']:u for u in f['units'] if u['side']==1 and u.get('top_hp') and u.get('cell')}
    return next((enemies[i] for i in order if i in enemies),None)

def value(u):
    return profile(u['unit']).get('value') or u['stats']['hp']

def cost(u,hits,kills):
    hp=u['stats']['hp']
    remaining=count(u)-1+u['top_hp']/hp
    return value(u)*(.7*mean(kills)+.3*min(remaining,mean(hits)/hp))

def rank(f,a,groups):
    units={u['uid']:u for u in f['units']}
    result=[]
    for uid,rows in groups.items():
        t=units[uid]
        scores=[]
        for p in rows:
            gain=cost(t,p['damage'],p['kills'])
            risk=cost(a,p.get('retaliation',[0]),p.get('losses',[0]))
            scores.append(gain-.5*risk)
        result.append(dict(uid=uid,score=max(scores),near=-distance(a['cell'],t['cell']),
                           damage=max(mean(p['damage']) for p in rows),
                           kills=max(mean(p['kills']) for p in rows)))
    return sorted(result,key=lambda x:(-x['score'],x['uid']))

def evaluate(raw):
    from target_window import attacks,position,candidates
    for attack in attacks(raw):
        start,end,actor,target=attack
        row=dict(battle=raw.folder.name,event=start,actor=actor,target=target)
        f,_,t=position(raw,attack)
        if not f or not all(u.get('stats') for u in f['units']):
            yield dict(row,status='missing_stats');continue
        if f['after_event']!=start-1:
            yield dict(row,status='gap');continue
        a=next_enemy(f)
        if not a or a['uid']!=f.get('active'):
            yield dict(row,status='no_active_enemy');continue
        from replay import name
        if f"{name(a)} ({count(a)})"!=actor or not t:
            yield dict(row,status='unmatched');continue
        ranked=rank(f,a,candidates(raw,f,a))
        if not ranked:
            yield dict(row,status='no_options');continue
        row.update(status='choice' if len(ranked)>1 else 'single',actual=t['uid'],options=len(ranked))
        for key in ('score','near','damage','kills'):
            row[key]=min(ranked,key=lambda x:(-x[key],x['uid']))['uid']
        best=next(u for u in f['units'] if u['uid']==row['score'])
        row.update(prediction=f"{name(best)} {best['cell']}",hit=int(best is t))
        yield row

if __name__=='__main__':
    from replay import Replay,archive
    from collections import Counter
    import csv
    rows=[row for d in archive() for row in evaluate(Replay(d))]
    print(Counter(r['status'] for r in rows))
    for k in ['score','near','damage','kills']:
        for status in ['choice','single']:
            sample=[r for r in rows if r['status']==status]
            print(k,status,sum(r[k]==r['actual'] for r in sample),len(sample))
    for d in archive():
        sample=[r for r in rows if r['battle']==d.name and r['status']=='choice']
        print(d.name,sum(r['score']==r['actual'] for r in sample),len(sample))
    with open('target_check.csv','w',encoding='utf-8-sig',newline='') as out:
        writer=csv.DictWriter(out,'battle event actor target status prediction hit actual options score near damage kills'.split(),delimiter=';')
        writer.writeheader()
        writer.writerows(rows)
