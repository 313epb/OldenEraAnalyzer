"""Shared adventure and battle archive faction markers."""
FACTIONS=('human','demon','undead','nature','dungeon','unfrozen')
ALIASES={'humans':'human','demons':'demon','necros':'undead','necro':'undead',
         'necromancer':'undead'}

def archive_heading(title,fac,hero,names):
    multiplayer=title.endswith(' · Сеть')
    title=title.removesuffix(' · Сеть')
    if title=='Jebus Cross':title='JC'
    from localization import display_title
    parts=[display_title(title)]
    if multiplayer:parts.append('M')
    parts.extend([names.get(fac+'_name',fac) if fac else '—',names.get(hero,hero) if hero else '—'])
    return ' - '.join(parts)

def faction(sid):
    key=ALIASES.get(sid,sid)
    return key if key in FACTIONS else None

def hero_faction(sid):
    prefix,sep,_=(sid or '').partition('_hero_')
    return faction(prefix) if sep else None
