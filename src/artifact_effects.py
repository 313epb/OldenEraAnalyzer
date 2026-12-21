from localization import tr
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
        return tr('Эффект не найден в данных игры.')


# Dynamic game templates can require the target, buffs and the exact cast.
# Use short descriptions in the book rather than inventing a damage roll.
SPELL_SUMMARY = {
    'healing_water':tr('Лечит дружественный отряд без воскрешения погибших.'),
    'sharp_edge':tr('Усиливает обычные атаки союзников.'),
    'haste':tr('Повышает скорость союзников.'),
    'favorable_wind':tr('Увеличивает урон от выстрелов и дальних атак.'),
    'shorten_shadow':tr('Снижает атаку и защиту противника.'),
    'cleansing_ray':tr('Снимает заряды контратаки противника в этом раунде.'),
    'inner_light':tr('Сокращает действие отрицательных эффектов на союзниках.'),
    'taunt':tr('Заставляет ближайших противников выбирать целью только указанный отряд.'),
    'arinas_hymn':tr('Повышает инициативу и максимальное здоровье союзников.'),
    'masterful_parry':tr('Позволяет контратаковать до удара противника.'),
    'radiant_armor':tr('Снижает входящий обычный и магический урон.'),
    'holy_arms':tr('Обычные атаки дополнительно наносят чистый урон и восстанавливают здоровье атакующего.'),
    'vengeance':tr('Враг получает магический урон, когда атакует защищённый отряд в ближнем бою.'),
    'judgement':tr('Наносит противнику магический урон за четыре удара.'),
    'arinas_chosen':tr('Не даёт численности отряда упасть ниже порога. Урон сокращает срок защиты.'),
    'night_bonus_magic_1_magic':tr('Повышает стоимость следующего заклинания противника и ослабляет бонус от силы магии.'),
    'primal_bonus_magic_1_magic':tr('Снижает стоимость следующего заклинания и усиливает бонус от силы магии.'),
    'pure_bolt':tr('Наносит магический урон за три удара.'),
    'unnatural_calm':tr('Снижает урон обычных атак противника.'),
    'web':tr('Снижает скорость противника.'),
    'enlarge_shadow':tr('Повышает атаку и защиту союзников.'),
    'despair':tr('Проклятый отряд получает чистый урон в начале хода. Эффект суммируется.'),
    'shade_cloak':tr('Скрывает союзный отряд от выбора целью до его действия или конца раунда.'),
    'deaths_grip':tr('Наносит чистый урон, который нельзя изменить другими эффектами.'),
    'fatal_decay':tr('Запрещает восстанавливать здоровье. Действует даже после смерти.'),
    'sleep':tr('Усыпляет противника. Получение урона снимает сон.'),
    'twilight':tr('Лишает противника возможности стрелять.'),
    'silence':tr('Блокирует способности противника и получение очков концентрации.'),
    'vulnerability':tr('Повышает урон, получаемый противником.'),
    'summon_starchild':tr('Призывает детей звёзд рядом с союзным отрядом до конца боя.'),
    'berserker':tr('Заставляет отряд сразу атаковать ближайшую доступную цель, включая союзников.'),
    'nairas_kiss':tr('Помеченная цель получает магический урон за каждое действие.'),
    'deaths_call':tr('После получения урона отряд гибнет, если его численность упала до порога.'),
    'shadow_army':tr('Временно увеличивает численность союзного отряда.'),
    'thunderbolt':tr('Наносит выбранному противнику магический урон.'),
    'thick_hide':tr('Снижает получаемый в ближнем бою урон.'),
    'wean':tr('Сокращает действие положительных эффектов на цели.'),
    'fire_globe':tr('Наносит магический урон всем отрядам в области взрыва.'),
    'crystal_crown':tr('Размещает на поле боя кристаллы, которые можно разрушить атаками.'),
    'ice_bolt':tr('Наносит магический урон и снижает инициативу цели.'),
    'wall_of_flame':tr('Поджигает гексы. Пешие отряды получают магический урон, когда наступают на них.'),
    'cave_in':tr('Наносит магический урон и окружает цель разрушаемыми каменными преградами.'),
    'earths_rage':tr('Повреждает защитные сооружения и всех существ на территории замка.'),
    'primordial_purity':tr('Защищает от заклинаний низких рангов. Защиту нельзя снять.'),
    'armageddon':tr('Наносит магический урон всем существам на поле боя.'),
    'chain_lightning':tr('Молния бьёт противника и перескакивает на случайные отряды поблизости.'),
    'avalanche':tr('Поражает и отталкивает соседние отряды. Центральный гекс не задет.'),
    'hksmillas_rampage':tr('Даёт двойной удар. Отряд наносит и получает больше урона.'),
    'summon_primal_remnant':tr('Призывает первородных существ до конца боя.'),
    'stone_fangs':tr('Наносит магический урон нескольким выбранным отрядам противника.'),
    'early_start':tr('Повышает инициативу союзников.'),
    'energy_explosion':tr('Наносит магический урон в радиусе одного гекса за каждый заряд концентрации.'),
    'energyze':tr('Мгновенно даёт заряды концентрации.'),
    'optical_illusion':tr('Снижает урон от выстрелов по дружественному отряду.'),
    'trap_jaws':tr('Ставит невидимые ловушки. Наступивший на ловушку пеший отряд и его соседи получают магический урон.'),
    'blink':tr('Перемещает отряд на другой гекс.'),
    'shackles':tr('Лишает противника контратаки.'),
    'carapace':tr('Создаёт барьер, который однократно поглощает входящий урон.'),
    'impending_fate':tr('Наносит всем противникам магический урон в зависимости от ранга цели.'),
    'mirror_copy':tr('Создаёт временную копию отряда. Она наносит меньше урона и получает больше.'),
    'decimate':tr('Наносит магический урон в зависимости от максимального здоровья цели.'),
    'rewind':tr('Восстанавливает здоровье союзного отряда и воскрешает погибших.'),
    'black_hole':tr('Наносит магический урон и притягивает отряды к центру области.'),
    'doreaths_tide':tr('Повышает скорость и инициативу союзников и снижает их у противников.'),
    'trap_snare':tr('Невидимая ловушка прерывает движение пешего отряда и лишает его следующего хода. Не срабатывает на конечной клетке маршрута.'),
    'reality_distortion':tr('Откладывает полученный отрядом урон до начала следующего раунда.'),
    'farsight':tr('Рассеивает туман войны вокруг выбранной точки.'),
    'back_to_garrison':tr('Переносит героя в выбранный подконтрольный опорный пункт.'),
    'back_to_city':tr('Возвращает героя в ближайший свой город в пределах досягаемости. Расходует оставшиеся очки движения.'),
    'mana_transfer':tr('Передаёт ману находящемуся поблизости союзному герою.'),
    'mana_restore':tr('Обменивает очки движения героя на ману.'),
    'units_replace':tr('Позволяет обменяться войсками с любым своим городом.'),
    'second_sight':tr('Восстанавливает очки движения героя.'),
    'pocket_dimension':tr('Создаёт временный вход в опорный пункт для передачи существ и артефактов.'),
    'light_gate':tr('Создаёт до конца дня портал, доступный любому герою.'),
    'town_portal':tr('Переносит героя в выбранный подконтрольный город.'),
    'dimension_door':tr('Переносит героя в выбранную точку в пределах досягаемости.'),
    'shadow_form':tr('До конца дня герой может перелетать через препятствия.'),
    'read_minds':tr('Показывает точный состав нейтральных армий вокруг героя.'),
    'nairas_veil':tr('Скрывает область вокруг героя от противников туманом войны.'),
    'primordial_chaos':tr('Заменяет нейтральную армию случайной армией равной силы.'),
    'reinforcements':tr('Позволяет взаимодействовать с подконтрольным внешним жилищем на расстоянии.'),
    'assemble':tr('Позволяет взаимодействовать с союзным героем на расстоянии.'),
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
        if short.startswith('astral_summon'):text=tr('Призывает аватара, который погибает при получении урона.')
    meta=[]
    costs=row.get('manaCost') or []
    if costs:
        if level and i<len(costs):cost=costs[i]
        elif min(costs)==max(costs):cost=costs[0]
        else:cost=f'{min(costs)}–{max(costs)}'
        meta.append(f'{tr('Базовая стоимость маны ·')} {cost}')
    if level:
        battle=row.get('battleMagic') or {}
        indices=battle.get('dealersPerLevels',[])
        if i<len(indices):
            dealer=battle['magicDealers'][indices[i]]
            if dealer.get('numTargets',0)>1 and sid.endswith(('wall_of_flame','trap_snare','trap_jaws')):
                meta.append(f"{tr('Гексов ·')} {dealer['numTargets']}")
    return text,'    '.join(meta)


def law_effect(sid,level):
    row=definitions('law').get(sid,{})
    text=clean(labels().get(row.get('desc',sid+'_desc')))
    if '{' not in text:return text
    levels=row.get('parametersPerLevel',[])
    if not level or level>len(levels):return ''
    bonuses=levels[level-1].get('bonuses',[])
    # Some effects are implemented by a separate buff, not a numeric bonus.
    indirect={'demon_6':tr('Огненные личинки, призванные в бою, наносят больше урона при смерти.'),
              'demon_8':tr('Герои Роя видят точный состав ближайших нейтральных армий.'),
              'demon_25':tr('Герои Роя видят сведения о ближайших вражеских героях и городах.'),
              'nature_5':tr('Увеличивает прирост фавнов и их урон в ближнем бою.'),
              'nature_25':tr('Увеличивает базовый урон от удара героя.'),
              'unfrozen_21':tr('В каждом раунде боя противник теряет ману.')}
    code=sid.removeprefix('fraction_law_')
    if code in indirect:return indirect[code]
    def number(m):
        index=int(m[1])
        if code.startswith('dungeon_') and index==0 and ('раз(а)' in text or 'times' in text):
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
        return artifact_effect(sid),tr('Базовый эффект') if level and level>1 else ''
    except (ImportError,OSError,KeyError,ValueError,TypeError,IndexError,AttributeError,RuntimeError):
        return '',''
