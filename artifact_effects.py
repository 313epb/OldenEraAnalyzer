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


# Dynamic game templates can require the target, buffs and the exact cast.
# Use short descriptions in the book rather than inventing a damage roll.
SPELL_SUMMARY = {
    'healing_water':'Лечит дружественный отряд без воскрешения погибших.',
    'sharp_edge':'Усиливает обычные атаки союзников.',
    'haste':'Повышает скорость союзников.',
    'favorable_wind':'Увеличивает урон от выстрелов и дальних атак.',
    'shorten_shadow':'Снижает атаку и защиту противника.',
    'cleansing_ray':'Снимает заряды контратаки противника в этом раунде.',
    'inner_light':'Сокращает действие отрицательных эффектов на союзниках.',
    'taunt':'Заставляет ближайших противников выбирать целью только указанный отряд.',
    'arinas_hymn':'Повышает инициативу и максимальное здоровье союзников.',
    'masterful_parry':'Позволяет контратаковать до удара противника.',
    'radiant_armor':'Снижает входящий обычный и магический урон.',
    'holy_arms':'Обычные атаки дополнительно наносят чистый урон и восстанавливают здоровье атакующего.',
    'vengeance':'Враг получает магический урон, когда атакует защищённый отряд в ближнем бою.',
    'judgement':'Наносит противнику магический урон за четыре удара.',
    'arinas_chosen':'Не даёт численности отряда упасть ниже порога. Урон сокращает срок защиты.',
    'night_bonus_magic_1_magic':'Повышает стоимость следующего заклинания противника и ослабляет бонус от силы магии.',
    'primal_bonus_magic_1_magic':'Снижает стоимость следующего заклинания и усиливает бонус от силы магии.',
    'pure_bolt':'Наносит магический урон за три удара.',
    'unnatural_calm':'Снижает урон обычных атак противника.',
    'web':'Снижает скорость противника.',
    'enlarge_shadow':'Повышает атаку и защиту союзников.',
    'despair':'Проклятый отряд получает чистый урон в начале хода. Эффект суммируется.',
    'shade_cloak':'Скрывает союзный отряд от выбора целью до его действия или конца раунда.',
    'deaths_grip':'Наносит чистый урон, который нельзя изменить другими эффектами.',
    'fatal_decay':'Запрещает восстанавливать здоровье. Действует даже после смерти.',
    'sleep':'Усыпляет противника. Получение урона снимает сон.',
    'twilight':'Лишает противника возможности стрелять.',
    'silence':'Блокирует способности противника и получение очков концентрации.',
    'vulnerability':'Повышает урон, получаемый противником.',
    'summon_starchild':'Призывает детей звёзд рядом с союзным отрядом до конца боя.',
    'berserker':'Заставляет отряд сразу атаковать ближайшую доступную цель, включая союзников.',
    'nairas_kiss':'Помеченная цель получает магический урон за каждое действие.',
    'deaths_call':'После получения урона отряд гибнет, если его численность упала до порога.',
    'shadow_army':'Временно увеличивает численность союзного отряда.',
    'thunderbolt':'Наносит выбранному противнику магический урон.',
    'thick_hide':'Снижает получаемый в ближнем бою урон.',
    'wean':'Сокращает действие положительных эффектов на цели.',
    'fire_globe':'Наносит магический урон всем отрядам в области взрыва.',
    'crystal_crown':'Размещает на поле боя кристаллы, которые можно разрушить атаками.',
    'ice_bolt':'Наносит магический урон и снижает инициативу цели.',
    'wall_of_flame':'Поджигает гексы. Пешие отряды получают магический урон, когда наступают на них.',
    'cave_in':'Наносит магический урон и окружает цель разрушаемыми каменными преградами.',
    'earths_rage':'Повреждает защитные сооружения и всех существ на территории замка.',
    'primordial_purity':'Защищает от заклинаний низких рангов. Защиту нельзя снять.',
    'armageddon':'Наносит магический урон всем существам на поле боя.',
    'chain_lightning':'Молния бьёт противника и перескакивает на случайные отряды поблизости.',
    'avalanche':'Поражает и отталкивает соседние отряды. Центральный гекс не задет.',
    'hksmillas_rampage':'Даёт двойной удар. Отряд наносит и получает больше урона.',
    'summon_primal_remnant':'Призывает первородных существ до конца боя.',
    'stone_fangs':'Наносит магический урон нескольким выбранным отрядам противника.',
    'early_start':'Повышает инициативу союзников.',
    'energy_explosion':'Наносит магический урон в радиусе одного гекса за каждый заряд концентрации.',
    'energyze':'Мгновенно даёт заряды концентрации.',
    'optical_illusion':'Снижает урон от выстрелов по дружественному отряду.',
    'trap_jaws':'Ставит невидимые ловушки. Наступивший на ловушку пеший отряд и его соседи получают магический урон.',
    'blink':'Перемещает отряд на другой гекс.',
    'shackles':'Лишает противника контратаки.',
    'carapace':'Создаёт барьер, который однократно поглощает входящий урон.',
    'impending_fate':'Наносит всем противникам магический урон в зависимости от ранга цели.',
    'mirror_copy':'Создаёт временную копию отряда. Она наносит меньше урона и получает больше.',
    'decimate':'Наносит магический урон в зависимости от максимального здоровья цели.',
    'rewind':'Восстанавливает здоровье союзного отряда и воскрешает погибших.',
    'black_hole':'Наносит магический урон и притягивает отряды к центру области.',
    'doreaths_tide':'Повышает скорость и инициативу союзников и снижает их у противников.',
    'trap_snare':'Невидимая ловушка прерывает движение пешего отряда и лишает его следующего хода. Не срабатывает на конечной клетке маршрута.',
    'reality_distortion':'Откладывает полученный отрядом урон до начала следующего раунда.',
    'farsight':'Рассеивает туман войны вокруг выбранной точки.',
    'back_to_garrison':'Переносит героя в выбранный подконтрольный опорный пункт.',
    'back_to_city':'Возвращает героя в ближайший свой город в пределах досягаемости. Расходует оставшиеся очки движения.',
    'mana_transfer':'Передаёт ману находящемуся поблизости союзному герою.',
    'mana_restore':'Обменивает очки движения героя на ману.',
    'units_replace':'Позволяет обменяться войсками с любым своим городом.',
    'second_sight':'Восстанавливает очки движения героя.',
    'pocket_dimension':'Создаёт временный вход в опорный пункт для передачи существ и артефактов.',
    'light_gate':'Создаёт до конца дня портал, доступный любому герою.',
    'town_portal':'Переносит героя в выбранный подконтрольный город.',
    'dimension_door':'Переносит героя в выбранную точку в пределах досягаемости.',
    'shadow_form':'До конца дня герой может перелетать через препятствия.',
    'read_minds':'Показывает точный состав нейтральных армий вокруг героя.',
    'nairas_veil':'Скрывает область вокруг героя от противников туманом войны.',
    'primordial_chaos':'Заменяет нейтральную армию случайной армией равной силы.',
    'reinforcements':'Позволяет взаимодействовать с подконтрольным внешним жилищем на расстоянии.',
    'assemble':'Позволяет взаимодействовать с союзным героем на расстоянии.',
}


@lru_cache(maxsize=2)
def definitions(kind):
    from game_assets import z
    prefixes=('DB/magics/battle_', 'DB/magics/world_') if kind=='spell' else ('DB/fractions_laws/fractions_laws_table_',)
    return {entry['id']:entry for path in z.namelist()
            if path.startswith(prefixes) and path.endswith('.json') for entry in rows(path)}


def clean(text):
    text=re.sub(r'<[^>]+>|\[icon:[^]]+\]', '', text or '')
    return re.sub(r'\s+([.,;])',r'\1',' '.join(text.split()))


def spell_effect(sid,level):
    if sid=='change_use_necromancy':sid='neutral_1_magic_change_use_necromancy'
    row=definitions('spell').get(sid,{})
    i=max(0,(level or 1)-1)
    descriptions=row.get('description') or []
    key=descriptions[min(i,len(descriptions)-1)] if descriptions else sid+'_description'
    text=clean(labels().get(key))
    if not text or '{' in text:
        short=sid.partition('_magic_')[2].removesuffix('_special')
        text=SPELL_SUMMARY.get(sid) or SPELL_SUMMARY.get(short,'')
        if short.startswith('astral_summon'):text='Призывает аватара, который погибает при получении урона.'
    meta=[]
    costs=row.get('manaCost') or []
    if costs:
        if level and i<len(costs):cost=costs[i]
        elif min(costs)==max(costs):cost=costs[0]
        else:cost=f'{min(costs)}–{max(costs)}'
        meta.append(f'Базовая стоимость маны · {cost}')
    if level:
        battle=row.get('battleMagic') or {}
        indices=battle.get('dealersPerLevels',[])
        if i<len(indices):
            dealer=battle['magicDealers'][indices[i]]
            if dealer.get('numTargets',0)>1 and sid.endswith(('wall_of_flame','trap_snare','trap_jaws')):
                meta.append(f"Гексов · {dealer['numTargets']}")
    return text,'    '.join(meta)


def law_effect(sid,level):
    row=definitions('law').get(sid,{})
    text=clean(labels().get(row.get('desc',sid+'_desc')))
    if '{' not in text:return text
    levels=row.get('parametersPerLevel',[])
    if not level or level>len(levels):return ''
    bonuses=levels[level-1].get('bonuses',[])
    # Some effects are implemented by a separate buff, not a numeric bonus.
    indirect={'demon_6':'Огненные личинки, призванные в бою, наносят больше урона при смерти.',
              'demon_8':'Герои Роя видят точный состав ближайших нейтральных армий.',
              'demon_25':'Герои Роя видят сведения о ближайших вражеских героях и городах.',
              'nature_5':'Увеличивает прирост фавнов и их урон в ближнем бою.',
              'nature_25':'Увеличивает базовый урон от удара героя.',
              'unfrozen_21':'В каждом раунде боя противник теряет ману.'}
    code=sid.removeprefix('fraction_law_')
    if code in indirect:return indirect[code]
    def number(m):
        index=int(m[1])
        if code.startswith('dungeon_') and index==0 and 'раз(а)' in text:
            return f'{1+float(bonuses[0]["parameters"][-1]):g}'.replace('.',',')
        if code in ('dungeon_18','dungeon_31','human_23','demon_23') and index==2:index=-1
        value=abs(float(bonuses[index]['parameters'][-1]))
        if text[m.end():].startswith('%') and value<=1:value*=100
        return f'{value:g}'.replace('.',',')
    return re.sub(r'\{(\d+)\}',number,text)


@lru_cache(maxsize=1024)
def effect_details(kind,sid,level):
    try:
        if kind=='law':return law_effect(sid,level),''
        if kind=='spell':return spell_effect(sid,level)
        if sid.startswith(('magic_scroll_artifact_','enchanted_magic_scroll_artifact_')):
            spell=sid.split('magic_scroll_artifact_',1)[1]
            body,_=spell_effect(spell,None)
            return ' '.join(filter(None,[clean(labels().get(sid+'_description')),body])),''
        return artifact_effect(sid),'Базовый эффект' if level and level>1 else ''
    except (ImportError,OSError,KeyError,ValueError,TypeError,IndexError,AttributeError,RuntimeError):
        return '',''
