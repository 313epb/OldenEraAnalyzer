from localization import tr
"""Estimates for ordinary single-cell attacks. No UI/hover input."""
import json, zipfile
from functools import lru_cache
from pathlib import Path

@lru_cache(None)
def profile(sid):
    try:
        from game_assets import z
        path = next(n for n in z.namelist() if n.startswith('DB/units/units_logics/') and n.endswith('/'+sid+'_l.json'))
        data=json.loads(z.read(path).decode('utf-8-sig'))['array'][0]
        repeat=any(p.get("data",{}).get("sequenceEffect")=="add_attack_after_counter_melee" for p in data.get("passives",[]))
        return {"value":data.get("squadValue"),"ai":data.get("ai","default"),"repeat_melee":repeat,"movement":data.get("stats",{}).get("moveType","ground") or "ground"} | {key: data.get(key,[]) for key in ('defaultAttacks','alternativeAttacks','counterAttacks')}
    except (OSError,ValueError,KeyError,StopIteration,IndexError,zipfile.BadZipFile):
        return {}

def distance(a,b):
    # Odd rows are offset half a cell to the left.
    x,y=a
    u,v=b
    dx=x-(y+1)//2-u+(v+1)//2
    return max(abs(dx),abs(y-v),abs(dx+y-v))

def count(u):
    return u['full_stacks']+u.get('temp_full_stacks',0)+int(u['top_hp']>0) if u['top_hp'] else 0

def estimate(a,t,mult=1.0):
    s,h=a['stats'],t['stats']['hp']
    gap=s['attack']-t['stats']['defence']
    ratio=1+.04*gap if gap>=0 else 1/(1-.04*gap)
    if s.get('tier_threshold') and t['stats'].get('tier',0)>=s['tier_threshold']:
        mult*=1+s.get('tier_bonus',0)
    mult*=(1+s.get('out_all',0))*(1+t['stats'].get('in_all',0))
    dmg=[max(1,round(count(a)*s[k]*ratio*mult)) for k in ('damage_min','damage_max')]
    killed=[min(count(t),max(0,(x+h-t['top_hp'])//h)) for x in dmg]
    result=dict(damage=dmg,kills=killed)
    if s.get('luck',0)>0:
        result['lucky_damage']=[max(1,round(count(a)*s[k]*ratio*mult*1.5)) for k in ('damage_min','damage_max')]
    return result

def wounded(unit,damage):
    """Return a combat-only copy; temporary bodies are included in total HP."""
    hp=unit['stats']['hp']
    left=max(0,(count(unit)-1)*hp+unit['top_hp']-damage)
    full,top=divmod(left-1,hp) if left else (0,-1)
    return dict(unit,full_stacks=full,temp_full_stacks=0,top_hp=top+1)

def exchange(a,t,first,counter=True,repeat=False,mult=1):
    """Bound a basic exchange using low/high rolls. No probabilities or on-hit buffs."""
    counters=profile(t['unit']).get('counterAttacks',[])
    retaliate=next((x for x in counters if x.get('attackType_')=='melee'),None)
    can=counter and not t.get('shackled') and t.get('counter_candidate',1)>0 and retaliate is not None
    scale=retaliate['damageDealer'].get('statDmgMult',1) if can else 0
    def bounds(hit):
        return {hit['damage'][0],hit.get('lucky_damage',hit['damage'])[1]}
    cases=[]
    for hit in bounds(first):
        enemy=wounded(t,hit)
        replies=bounds(estimate(enemy,a,scale)) if can and count(enemy) else [0]
        for reply in replies:
            actor=wounded(a,reply)
            again=bounds(estimate(actor,enemy,mult)) if repeat and count(actor) and count(enemy) else [0]
            for follow in again:
                final=wounded(enemy,follow)
                cases.append((reply,count(a)-count(actor),follow,count(t)-count(final)))
    result={k:[min(v),max(v)] for k,v in zip(('retaliation','losses','follow_up','total_kills'),zip(*cases))}
    result['wipe_possible']=result['losses'][1]==count(a)
    return result

def predict(frame,options):
    if not options:return []
    units={u['uid']:u for u in frame['units'] if count(u) and u['cell'] is not None}
    a=units.get(options['uid'])
    if not a:return []
    enemies=[u for u in units.values() if u['side']!=a['side']]
    cfg=profile(a['unit'])
    default=(cfg.get('defaultAttacks') or [{}])[0]
    mode=a.get('basic_attack') or default.get('attackType_')
    choices=[]
    if mode=='shoot' and not any(distance(a['cell'],u['cell'])==1 for u in enemies):
        dealer=default.get('damageDealer',{})
        for t in enemies:
            n=distance(a['cell'],t['cell'])
            limit=dealer.get('shootRange',-1)
            if 0<limit<n:continue
            steps=min(max(n-dealer.get('shootThreshold',4),0),dealer.get('shootRedCount',5))
            mult=(1+steps*dealer.get('shootDmgBuff',-.1))*dealer.get('statDmgMult',1)
            choices.append(dict(mode='shoot',target=t['uid'],distance=n,from_cell=a['cell'],
                                multiplier=round(mult,4),**estimate(a,t,mult)))
    melee=default if mode=='melee' and default.get('attackType_','melee')=='melee' else next((r for r in cfg.get('alternativeAttacks',[]) if r.get('attackType_')=='melee'),None)
    if melee:
        dealer=melee.get('damageDealer',{})
        mult=dealer.get('statDmgMult',1)
        for option in options['melee_geometry']:
            t=units.get(option['target'])
            if not t:continue
            outcome=estimate(a,t,mult)
            risk=bool(not t.get("shackled") and dealer.get('triggerCounter',True) and t.get('counter_candidate',t['stats'].get('counters',1)) and outcome['kills'][0]<count(t))
            result=exchange(a,t,outcome,risk,cfg.get('repeat_melee',False),mult)
            choices.append(dict(**option,mode='melee',counter_possible=result['retaliation'][1]>0,multiplier=mult,**outcome,**result))
    return choices

def report(folder):
    folder=Path(folder)
    from replay import Replay
    replay=Replay(folder)
    result=[]
    for i in range(1,len(replay.frames)+1):
        f=replay.frame(i-1)
        if not f.get('options'):continue
        row=dict(uid=f['active'],choices=predict(f,f['options']))
        if result and row==result[-1]['prediction']:continue
        result.append(dict(frame=i,after_event=f['after_event'],prediction=row))
    (folder/'predictions.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    return result

def write_table(path,frame):
    a=frame.get("active")
    lines=[f"{tr('Активный отряд #')}{a} {tr('· обычная атака (оценка)')}", tr("Цель | Вид | Клетка удара | Урон | Погибнет | Риск ответки")]
    for row in frame["predictions"]:
        mode=tr("Выстрел") if row["mode"]=="shoot" else tr("Ближний бой")
        risk=tr("Возможна") if row.get("counter_possible") else "—"
        dmg,kills=["–".join(map(str,row[k])) for k in ("damage","kills")]
        if 'lucky_damage' in row:
            dmg+=tr(' (удача ')+'–'.join(map(str,row['lucky_damage']))+')'
        if row.get('counter_possible') is False and any(t['uid']==row['target'] and t.get('shackled') for t in frame['units']):
            risk=tr('Оковы')
        if row.get('counter_possible'):
            risk='–'.join(map(str,row['retaliation']))+tr(' HP, потери ')+'–'.join(map(str,row['losses']))
            if row['wipe_possible']:risk+=' (!)'
        if row.get('follow_up',[0,0])[1]:
            dmg+=' + '+'–'.join(map(str,row['follow_up']))
            kills='–'.join(map(str,row['total_kills']))
        lines.append(f"#{row['target']} | {mode} | {tuple(row['from_cell'])} | {dmg} | {kills} | {risk}")
    if not frame["predictions"]:lines.append(tr("Модель не нашла обычных атак."))
    path.write_text("\n".join(lines)+"\n",encoding="utf-8-sig")


