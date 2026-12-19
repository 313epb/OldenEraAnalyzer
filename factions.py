"""Shared adventure and battle archive faction markers."""
FACTIONS=('human','demon','undead','nature','dungeon','unfrozen')
ALIASES={'humans':'human','demons':'demon','necros':'undead','necro':'undead',
         'necromancer':'undead'}

def faction(sid):
    key=ALIASES.get(sid,sid)
    return key if key in FACTIONS else None

def hero_faction(sid):
    prefix,sep,_=(sid or '').partition('_hero_')
    return faction(prefix) if sep else None
