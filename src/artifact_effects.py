"""Base item effects from the installed game, without upgrades or set bonuses."""
import json
import re
from functools import lru_cache
from replay import labels


def rows(path):
    from game_assets import z
    return json.loads(z.read(path).decode('utf-8-sig'), strict=False)['array']


@lru_cache(maxsize=1)
def items():
    from game_assets import z
    return {r['id']: r for path in z.namelist()
            if path.startswith('DB/items/items/') and path.endswith('.json')
            for r in rows(path) if r['id'].endswith('_artifact')}


@lru_cache(maxsize=1)
def abilities():
    path = 'DB/heroes_abilities/heroes_abilities_bonuses/hero_abilities_bonuses.json'
    return {r['id']: r['levels'][0]['damageDealer'] for r in rows(path)
            if r['id'].endswith('_artifact_delta') and 'damageDealer' in r['levels'][0]}


def values(sid, bonuses):
    params = [b['parameters'] for b in bonuses
              if b.get('activationLevel', 1) <= 1 and b.get('parameters')]
    if sid == 'chain_link_artifact':
        # The stored parameter is the first allowed rank.
        return list(range(1, int(params[0][-1])))
    if sid == 'ethereal_knowledge_vortex_dress_artifact':
        buffs = rows('DB/side_buffs/side_buff_base/side_buffs_items.json')
        buff = next(b for b in buffs if b['id'] == sid+'_hero_bonus')
        return [buff['mechanics'][0]['values'][2]]
    if params and params[0][0] == 'hero_ability':
        damage = abilities()['skill_warrior_and_mage_'+sid+'_delta']
        if 'minBaseDmg' in damage:
            return [damage['minBaseDmg']]
        effect = damage['targetMechanics'][0]
        if effect['mech'] == 'change_mana':
            return [effect['values'][2]]
        return effect['values']
    return [p[-1] for p in params]


@lru_cache(maxsize=512)
def artifact_effect(sid):
    if not sid.endswith('_artifact'):
        return ''
    try:
        item = items()[sid]
        text = labels()[item['description']]
        text = re.sub(r'<[^>]+>|\[icon:[^]]+\]', '', text)
        text = re.sub(r'\s+([.,;])', r'\1', ' '.join(text.split()))
        if '{' not in text:
            return text
        numbers = values(sid, item['bonuses'])
        def substitute(match):
            # The localized template already includes the sign of the bonus.
            number = abs(float(numbers[int(match[1])]))
            if text[match.end():].startswith('%'):
                number *= 100
            return f'{number:g}'.replace('.', ',')
        return re.sub(r'\{(\d+)\}', substitute, text)
    except (OSError, KeyError, ValueError, IndexError, StopIteration, TypeError):
        return 'Эффект не найден в данных игры.'
