[# Odpovede na bežné otázky. Modul len číta: žiadny skript tu nič nezapína, neotvára ani si nič nepamätá.
   Každý skript vráti veta (čo dom povie) a vie (či to naozaj vedel); podľa vie sa rozhodujú iné moduly, ktoré sa sem pýtajú.
   Snímače si modul nájde až v Home Assistante podľa druhu a miestnosti, nové berie hneď. Z profilu berie len to, čo sa z druhu
   nezistí: čo je v mrazničke, čo ukazuje počasie vonku, ktorý kalendár je spoločný. #]
[% from "rano_vecer/meniny.tpl" import MENINY %]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[% set mate = ("máte" if vykanie else "máš") | safe %]
[% set skuste = ("Skúste" if vykanie else "Skús") | safe %]
[% set mraznicky = roly("chladenie.mraznicka") %]
[% set chladnicky = roly("chladenie.chladnicka") %]
[% set vonku = roly("pocasie.teplota") + ([rola("pocasie.domov")] if rola("pocasie.domov") else []) %]
[% set pocasie = rola("pocasie.domov") %]
[% set dazd = roly("pocasie.dazd") %]
[% set nehlasit = roly("dom.nehlasit") %]
[# Osobný kalendár sa neprezradí, ani keby bol omylom aj medzi spoločnými. #]
[% set kalendare = roly("kalendar.rodina") | reject("in", roly("kalendar.osobne")) | list %]
[% set ns = namespace(oblasti={}, ludia=[], priklady=[]) %]
[% for m in profil.miestnosti %]
[% set _ = ns.oblasti.update({m.id: m.oblast_ha or ""}) %]
[% endfor %]
[% for o in profil.osoby %]
[% set _ = ns.ludia.append({"id": o.id, "meno": o.oslovenie, "e": o.pritomnost or "", "host": o.rola == "host"}) %]
[% endfor %]
[# Tri až štyri príklady toho, čo tento dom naozaj vie. #]
[% for ide, veta in [(pocasie, "aké bude zajtra počasie"), (not pocasie, "kto má dnes meniny"), (modul("svetla"), "zhasni všetky svetlá"),
     (modul("casovac"), "nastav minútku na desať minút"), (modul("nakup"), "pridaj mlieko na nákup"),
     (modul("budik"), "zobuď ma o siedmej"), (modul("hudba"), "pusti rádio"), (true, "čo je otvorené"),
     (true, "ktoré batérie sú slabé"), (true, "kedy zapadá slnko")] if ide and ns.priklady | length < 4 %]
[% set ns.priklady = ns.priklady + ["„" ~ veta ~ "“"] %]
[% endfor %]
[% set priklady = ns.priklady[:-1] | join(", ") ~ " alebo " ~ ns.priklady[-1] %]
[# Teplomer, ktorý nemeria vzduch v izbe: podľa mena alebo preto, že je súčasťou zásuvky, svetla, bojlera či vysávača. #]
[% set NEIZBA = ("mrazni|mrazak|mraziak|freezer|chladni|ladnic|fridge|refriger|bojler|boiler|ohrev|ohriev|zasobnik|kotol|kotl|komin|pocitac"
     ~ "|procesor|processor|cpu|gpu|disk|nvme|ssd|server|router|bater|batter|chip|zariadeni|device|podlah|floor|vod[ay]|water|akvari"
     ~ "|bazen|pool|radiator|tlaciar|printer|ciel|target|setpoint|nastaven|vonk|outdoor|extern|rosn|dew|pocit|feels|menic|invert"
     ~ "|saun|umyvack|prack|susick|kavovar|(^|_)(rura|pec|ups|nas)(_|$)") | safe %]
[% set NIE_IZBOVE = ["switch", "light", "water_heater", "vacuum", "lawn_mower", "camera"] %]
[# Dvierka spotrebiča nie sú dvere, na ktoré sa človek pýta. #]
[% set NIE_DVERE = "prack|susick|umyvack|chladni|mrazni|mrazak|rura|skrin|washer|dryer|dish|fridge|freezer|oven|cabinet" | safe %]

[# Spoločné pre všetky odpovede. ticho(e, hodin) je prázdne, keď sa zariadenie ozýva, inak „od pol tretej“ alebo „už tri dni“.
   Ozvať sa môže ktorákoľvek časť prístroja, bez hodín sa posúdi len to, či je dostupný. #]
[% macro spolocne() %]
{%- from 'redimo_domov.jinja' import kde as kde_je, zoznam_slovom, pocet_slovom, cislo_slovom, teplota_slovom, cas_slovom, sviatok -%}
{%- set MESIACE = ['januára', 'februára', 'marca', 'apríla', 'mája', 'júna', 'júla', 'augusta', 'septembra', 'októbra',
    'novembra', 'decembra'] -%}
{%- set TYZDEN = ['pondelok', 'utorok', 'streda', 'stvrtok', 'piatok', 'sobota', 'nedela'] -%}
{%- macro velke(t) -%}{%- set t = t | string | trim -%}{{- t[:1] | upper ~ t[1:] -}}{%- endmacro -%}
{%- macro odkedy(kedy) -%}
{%- set dni = now().toordinal() - as_local(kedy).toordinal() -%}
{%- if dni <= 0 -%}od{{ (cas_slovom(as_local(kedy), 'o', true) | string | trim)[1:] }}
{%- elif dni == 1 -%}od včera
{%- elif dni < 14 -%}už {{ pocet_slovom(dni, 'deň', 'dni', 'dní', 'm') }}
{%- else -%}už {{ pocet_slovom(dni // 7, 'týždeň', 'týždne', 'týždňov', 'm') }}
{%- endif -%}
{%- endmacro -%}
{%- macro ticho(e, hodin=0) -%}
{%- set s = states[e] -%}
{%- if s is none -%}vôbec
{%- elif s.state in ['unavailable', 'unknown', ''] -%}{{- odkedy(s.last_changed) -}}
{%- elif hodin -%}
{%- set z = namespace(t=s.last_reported | default(s.last_updated)) -%}
{%- for d in (device_entities(device_id(e)) if device_id(e) else []) if states(d) not in ['unavailable', 'unknown'] -%}
{%- set z.t = [z.t, states[d].last_reported | default(states[d].last_updated)] | max -%}
{%- endfor -%}
{{- odkedy(z.t) if (now() - z.t).total_seconds() > hodin * 3600 else '' -}}
{%- endif -%}
{%- endmacro -%}
{%- macro v_dome(e) -%}{{- kde_je(area_id(e)) if area_id(e) else '' -}}{%- endmacro -%}
{%- macro posun(kedy) -%}
{{- (TYZDEN.index(kedy) - now().weekday()) % 7 if kedy in TYZDEN else {'zajtra': 1, 'pozajtra': 2}.get(kedy, 0) -}}
{%- endmacro -%}
{%- macro datum_slovom(den, mesiac) -%}
{%- set dna = ['', 'prvého', 'druhého', 'tretieho', 'štvrtého', 'piateho', 'šiesteho', 'siedmeho', 'ôsmeho', 'deviateho', 'desiateho',
    'jedenásteho', 'dvanásteho', 'trinásteho', 'štrnásteho', 'pätnásteho', 'šestnásteho', 'sedemnásteho', 'osemnásteho',
    'devätnásteho', 'dvadsiateho'] -%}
{%- set d = den | int -%}
{{- dna[d] if d <= 20 else ('tridsiateho' if d == 30 else ('tridsiateho ' if d > 30 else 'dvadsiateho ') ~ dna[d % 10]) }} {{ MESIACE[mesiac | int - 1] -}}
{%- endmacro -%}
{#- Deň o toľko dní neskôr: dnes, zajtra, v sobotu, dvadsiateho januára. -#}
{%- macro den_slovom(o) -%}
{%- set d = now() + timedelta(days=o) -%}
{{- ['dnes', 'zajtra', 'pozajtra'][o] if 0 <= o < 3 else (['v pondelok', 'v utorok', 'v stredu', 'vo štvrtok', 'v piatok',
    'v sobotu', 'v nedeľu'][d.weekday()] if 0 <= o < 7 else datum_slovom(d.day, d.month)) -}}
{%- endmacro -%}
{%- set dnes = now().weekday() -%}
{%- set VIKEND = [5 - dnes, 6 - dnes] if dnes < 6 else [0] -%}
[% endmacro %]

[% macro koniec(vie) %]
- variables:
    vysledok:
      veta: "{{ veta }}"
      vie: "{{ [[ vie | safe ]] }}"
- stop: "Hotovo."
  response_variable: vysledok
[% endmacro %]
[% set neviem = "not (veta | string).startswith('Neviem')" %]
# Modul otazky, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
script:
  # Teplota alebo vlhkosť: v miestnosti, vonku, v mrazničke a v chladničke, alebo kde je v dome najteplejšie.
  redimo_domov_otazky_meranie:
    alias: "Otázky: teplota a vlhkosť"
    mode: parallel
    max: 10
    sequence:
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set OBLASTI = [[ ns.oblasti | y ]] -%}
            {%- set vlhkost = druh | default('teplota', true) == 'vlhkost' -%}
            {%- set co = 'vlhkosť' if vlhkost else 'teplotu' -%}
            {%- set mimo = namespace(e=[[ roly("pocasie.teplota") | y ]]) -%}
            {%- for e in [[ (mraznicky + chladnicky) | y ]] -%}
            {%- set mimo.e = mimo.e + [e] + ((device_entities(device_id(e)) if device_id(e) else []) | list) -%}
            {%- endfor -%}
            {%- macro izbovy(e) -%}
            {%- set z = namespace(ano=e not in mimo.e and not is_hidden_entity(e)
                and not (e ~ '_' ~ states[e].name) | slugify | regex_search('[[ NEIZBA ]]')) -%}
            {%- for d in (device_entities(device_id(e)) if device_id(e) else []) if d.split('.')[0] in [[ NIE_IZBOVE | y ]] -%}
            {%- set z.ano = false -%}
            {%- endfor -%}
            {{- 'true' if z.ano else '' -}}
            {%- endmacro -%}
            {#- Viac teplomerov dá prostrednú hodnotu, jeden pri okne ju nepokazí. Termostat platí, len keď teplomer nie je. -#}
            {%- macro meraj(oblast) -%}
            {%- set z = namespace(x=[], ma=false, ticho='', bolo=none) -%}
            {%- set veci = (area_entities(oblast) if oblast else []) | sort -%}
            {%- for e in veci if e.startswith('sensor.') and state_attr(e, 'device_class') == ('humidity' if vlhkost else 'temperature')
                and izbovy(e) == 'true' -%}
            {%- set h, mlci = states(e) | float(none), ticho(e, 3) | string | trim -%}
            {%- set z.ma = true -%}
            {%- if h is not none and not mlci -%}{%- set z.x = z.x + [h] -%}
            {%- elif not z.ticho -%}{%- set z.ticho = mlci -%}{%- set z.bolo = h -%}
            {%- endif -%}
            {%- endfor -%}
            {%- if not z.x -%}
            {%- for e in veci if e.startswith('climate.') -%}
            {%- set h = state_attr(e, 'current_humidity' if vlhkost else 'current_temperature') | float(none) -%}
            {%- set z.ma = z.ma or h is not none or not vlhkost -%}
            {%- if h is not none and states(e) not in ['unavailable', 'unknown'] -%}{%- set z.x = z.x + [h] -%}
            {%- elif not z.ticho and not vlhkost -%}{%- set z.ticho = ticho(e) | string | trim -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endif -%}
            {%- set u, n = z.x | sort, z.x | length -%}
            {{- {'x': (u[(n - 1) // 2] + u[n // 2]) / 2 if n else none, 'ma': z.ma, 'ticho': z.ticho, 'bolo': z.bolo} | to_json -}}
            {%- endmacro -%}
            {%- macro slovom(x) -%}
            {{- pocet_slovom(x | round(0) | int, 'percento', 'percentá', 'percent') if vlhkost else teplota_slovom(x) -}}
            {%- endmacro -%}
            {%- macro je(tu, x) -%}
            {{- tu }} {{ 'je vlhkosť' if vlhkost else ('sú' if (x * 2) | round(0) | int | abs in [4, 6, 8] else 'je') }} {{ slovom(x) -}}
            {%- endmacro -%}
            {#- „Je v spálni zima?“ je otázka na pocit. Dom povie, čo nameral, a len opatrne to zaradí. -#}
            {%- macro pocitovo(x, von) -%}
            {%- if pocit | default('', true) -%}
            {%- set ano = x < (10 if von else 19) if pocit == 'zima' else x >= (20 if von else 23) -%}
            {{- 'Áno, ' if ano else 'Skôr nie, ' -}}
            {%- endif -%}
            {%- endmacro -%}
            {%- macro z_miesta(tu, m) -%}
            {%- if m.x is not none -%}{{ velke(pocitovo(m.x, false) ~ je(tu, m.x)) }}.
            {%- elif not m.ma -%}Neviem, {{ tu }} nemám čím merať {{ co }}.
            {%- elif m.bolo is not none -%}Neviem, {{ 'vlhkomer' if vlhkost else 'teplomer' }} {{ tu }} sa neozýva {{ m.ticho }}. Naposledy ukazoval {{ slovom(m.bolo) }}.
            {%- else -%}Neviem, {{ 'vlhkomer' if vlhkost else 'teplomer' }} {{ tu }} sa {{ 'neozýva ' ~ m.ticho if m.ticho else 'ozýva, ale nič neukazuje' }}.
            {%- endif -%}
            {%- endmacro -%}
            {%- set odtial = namespace(id='') -%}
            {%- for id_, o in OBLASTI.items() if o and odkial | default('', true) == o -%}{%- set odtial.id = id_ -%}{%- endfor -%}
            {%- set miesto = kde | default('', true) -%}
            {%- if not miesto and odtial.id and (meraj(OBLASTI[odtial.id]) | from_json).x is not none -%}
            {%- set miesto = odtial.id -%}
            {%- endif -%}
            {%- if miesto == 'vonku' -%}
            {%- set z = namespace(x=none, predpoved=false, ticho='') -%}
            {%- for e in [[ vonku | unique | list | y ]] if z.x is none -%}
            {%- set z.predpoved = e.startswith('weather.') -%}
            {%- set mlci = ticho(e, 0 if z.predpoved else 3) | string | trim -%}
            {%- set h = (state_attr(e, 'humidity' if vlhkost else 'temperature') if z.predpoved else (none if vlhkost else states(e))) | float(none) -%}
            {%- if h is not none and not mlci -%}{%- set z.x = h -%}
            {%- else -%}{%- set z.ticho = z.ticho or mlci -%}
            {%- endif -%}
            {%- endfor -%}
            {%- from 'redimo_domov.jinja' import vonkajsia_teplota, meranie -%}
            {%- set von = vonkajsia_teplota() | from_json -%}
            {%- if not vlhkost -%}
            {%- set z.x = von.merana if von.doma else (z.x if z.predpoved else von.pred) -%}
            {%- set z.predpoved = not von.doma -%}
            {%- elif von.doma -%}
            {%- set h = meranie('[[ rola("pocasie.vlhkost") or "" ]]', 0, 100) | float(none) -%}
            {%- if h is not none -%}{%- set z.x = h -%}{%- set z.predpoved = false -%}{%- endif -%}
            {%- endif -%}
            {%- if z.x is not none -%}{{ velke(pocitovo(z.x, true) ~ je('vonku', z.x)) }}{{ ' podľa predpovede' if z.predpoved }}.
            {%- elif z.ticho -%}Neviem, {{ 'predpoveď' if z.predpoved else 'teplomer vonku' }} sa neozýva {{ z.ticho }}.
            {%- else -%}Neviem, vonku nemám čím merať {{ co }}.
            {%- endif -%}
            {%- elif miesto in ['mraznicka', 'chladnicka'] -%}
            {%- set tu = 'v mrazničke' if miesto == 'mraznicka' else 'v chladničke' -%}
            {%- set z = namespace(x=[], ticho='') -%}
            {%- for e in ([[ mraznicky | y ]] if miesto == 'mraznicka' else [[ chladnicky | y ]]) -%}
            {%- set h, mlci = states(e) | float(none), ticho(e, 3) | string | trim -%}
            {%- if h is not none and not mlci -%}{%- set z.x = z.x + [h] -%}{%- else -%}{%- set z.ticho = z.ticho or mlci -%}{%- endif -%}
            {%- endfor -%}
            {%- if z.x -%}{{ velke(je(tu, z.x | max)) }}{{ ', to je najteplejšia z nich' if z.x | length > 1 }}.
            {%- elif z.ticho -%}Neviem, teplomer {{ tu }} sa neozýva {{ z.ticho }}.
            {%- else -%}Neviem, {{ tu }} nemám teplomer.
            {%- endif -%}
            {%- elif miesto and miesto in OBLASTI -%}
            {{- z_miesta(kde_je(miesto) | string | trim, meraj(OBLASTI[miesto]) | from_json) -}}
            {%- else -%}
            {%- set z = namespace(v=[]) -%}
            {%- for id_, o in OBLASTI.items() -%}
            {%- set m = meraj(o) | from_json -%}
            {%- if m.x is not none -%}{%- set z.v = z.v + [{'x': m.x, 'tu': kde_je(id_) | string | trim}] -%}{%- endif -%}
            {%- endfor -%}
            {%- set u = z.v | sort(attribute='x') -%}
            {%- if not u -%}Neviem, v izbách nemám čím merať {{ co }}, alebo sa to neozýva.
            {%- elif u | length == 1 -%}{{ velke(je(u[0].tu, u[0].x)) }}.
            {%- elif slovom(u[0].x) == slovom(u[-1].x) -%}V každej izbe, kde meriam, {{ je('', u[0].x) | trim }}.
            {%- else -%}{{ 'Najvlhkejšie' if vlhkost else 'Najteplejšie' }} je {{ u[-1].tu }}, {{ slovom(u[-1].x) }}. {{ 'Najsuchšie' if vlhkost else 'Najchladnejšie' }} je {{ u[0].tu }}, {{ slovom(u[0].x) }}.
            {%- endif -%}
            {%- endif -%}
      [[ koniec(neviem) | trim | indent(6) ]]

  # Okná, dvere, garáž, brána a zámky. Len číta a otvorenie ani odomknutie nikdy neponúkne.
  redimo_domov_otazky_otvorene:
    alias: "Otázky: čo je otvorené"
    mode: parallel
    max: 10
    sequence:
      - variables:
          najdene: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set VCHODY, GARAZE = [[ roly("dvere.vchod") | y ]], [[ roly("dvere.garaz") | y ]] -%}
            {%- set oblast = [[ ns.oblasti | y ]].get(kde | default('', true), '') -%}
            {%- set z = namespace(v=[]) -%}
            {%- for s in states.binary_sensor | list + states.cover | list + states.lock | list -%}
            {%- set e, dc, meno = s.entity_id, s.attributes.get('device_class') or '', s.name | slugify -%}
            {%- set d = 'vchod' if e in VCHODY else 'garaz' if e in GARAZE or dc in ['garage_door', 'garage'] else 'zamok' if e.startswith('lock.')
                else {'window': 'okno', 'door': 'dvere', 'gate': 'brana'}.get(dc, '') -%}
            {%- set d = ('okno' if meno | regex_search('okn|window') else 'dvere') if dc == 'opening' and not d else d -%}
            {%- if d and not is_hidden_entity(e) and not (d == 'dvere' and (e in [[ nehlasit | y ]] or (e ~ meno) | regex_search('[[ NIE_DVERE ]]')))
                and (not oblast or area_id(e) == oblast) -%}
            {%- set z.bat = false -%}
            {%- for b in (device_entities(device_id(e)) if device_id(e) else []) if state_attr(b, 'device_class') == 'battery' -%}
            {%- set z.bat = true -%}
            {%- endfor -%}
            {#- Okno hlási len zmenu. Týždeň ticha je podozrivý, len keď je v prístroji batéria, ktorá sa mala ozvať. -#}
            {%- set mlci = ticho(e, 168 if z.bat else 0) | string | trim -%}
            {%- set tu = v_dome(e) | string | trim -%}
            {%- set z.v = z.v + [{'d': d, 'tu': tu, 'ticho': mlci, 'jam': s.state == 'jammed', 'pohyb': s.state if s.state in ['opening', 'closing'] else '',
                'o': not mlci and s.state in ['on', 'open', 'opening', 'closing', 'unlocked', 'unlocking'],
                'co': {'vchod': 'vchodové dvere', 'garaz': 'garáž', 'brana': 'brána'}.get(d)
                    or ({'okno': 'okno ', 'dvere': 'dvere ', 'zamok': 'zámok '}[d] ~ tu if tu else s.name)}] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- set chcem = {'okno': ['okno'], 'dvere': ['dvere', 'vchod'], 'vchod': ['vchod'], 'garaz': ['garaz'], 'zamok': ['zamok'],
                'brana': ['brana'] if z.v | selectattr('d', 'eq', 'brana') | list else ['garaz']}.get(co, [])
                or ['okno', 'dvere', 'vchod', 'garaz', 'brana', 'zamok'] -%}
            {{ z.v | selectattr('d', 'in', chcem) | list }}
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set tu = kde_je(kde | default('', true)) | string | trim -%}
            {%- set o = najdene | selectattr('o') | rejectattr('d', 'eq', 'zamok') | list -%}
            {%- set odomknute = najdene | selectattr('o') | selectattr('d', 'eq', 'zamok') | list -%}
            {%- set mlci = najdene | selectattr('ticho') | list -%}
            {%- set zaseknute = najdene | selectattr('jam') | list -%}
            {%- macro menovite(veci) -%}
            {%- set m = veci | map(attribute='co') | unique | list -%}
            {{- zoznam_slovom(m) if m | length <= 4 else m[:3] | join(', ') ~ ' a ešte ' ~ pocet_slovom(m | length - 3, 'ďalšie', 'ďalšie', 'ďalších') -}}
            {%- endmacro -%}
            {%- macro nevidno(veci, slovo) -%}
            {%- if veci | length == 1 -%}
            {%- set viac = veci[0].d in ['dvere', 'vchod'] -%}
            {{- velke(veci[0].co) }} sa {{ 'neozývajú' if viac else 'neozýva' }} {{ veci[0].ticho }}, neviem, či {{ 'sú' if viac else 'je' }} {{ slovo }}.
            {%- else -%}Neozýva sa mi: {{ menovite(veci) }}. Neviem, či je tam {{ slovo }}.
            {%- endif -%}
            {%- endmacro -%}
            {%- if not najdene -%}
            Neviem, {{ {'garaz': 'na garáži', 'brana': 'na bráne', 'okno': 'na okne' if tu else 'na oknách', 'dvere': 'na dverách',
                'vchod': 'na vchodových dverách'}.get(co, 'na oknách ani dverách') ~ (' ' ~ tu if tu else '') ~ ' nemám snímač' if co != 'zamok'
                else 'nemám pripojený zámok, ktorý by to povedal' }}.
            {%- elif co == 'zamok' -%}
            {%- if zaseknute -%}Pozor, {{ zaseknute[0].co }} sa zasekol. Neviem, či je zamknuté.
            {%- elif odomknute -%}{{ 'Je odomknuté' if najdene | length == 1 else 'Odomknuté: ' ~ menovite(odomknute) }}.
            {%- elif mlci -%}{{ nevidno(mlci, 'zamknuté') }}
            {%- else -%}{{ 'Je zamknuté.' if najdene | length == 1 else 'Všetky zámky sú zamknuté.' }}
            {%- endif -%}
            {%- elif co in ['garaz', 'brana'] -%}
            {%- set vec = 'Garáž' if najdene[0].d == 'garaz' else 'Brána' -%}
            {%- set ide = o | map(attribute='pohyb') | select | list -%}
            {%- if ide -%}{{ vec }} sa práve {{ 'otvára' if ide[0] == 'opening' else 'zatvára' }}.
            {%- elif o -%}{{ vec }} je otvorená.
            {%- elif mlci -%}{{ vec }} sa neozýva {{ mlci[0].ticho }}, neviem, či je zatvorená.
            {%- else -%}{{ vec }} je zatvorená.
            {%- endif -%}
            {%- else -%}
            {%- set z = namespace(v=[]) -%}
            {%- if o | length == 1 and o[0].tu and o[0].d in ['okno', 'dvere'] -%}
            {%- set z.v = [velke(o[0].tu) ~ (' je otvorené okno.' if o[0].d == 'okno' else ' sú otvorené dvere.')] -%}
            {%- elif o -%}{%- set z.v = ['Otvorené: ' ~ menovite(o) ~ '.'] -%}
            {%- endif -%}
            {%- set z.v = z.v + (['Odomknuté: ' ~ menovite(odomknute) ~ '.'] if odomknute else []) -%}
            {%- set z.v = z.v + ([nevidno(mlci, 'zatvorené') | string] if mlci else []) -%}
            {%- if z.v -%}{{ z.v[:2] | join(' ') }}
            {%- elif co == 'vchod' -%}Vchodové dvere sú zatvorené.
            {%- elif co in ['okno', 'dvere'] and tu -%}
            {{ 'Okno ' ~ tu ~ ' je' if co == 'okno' and najdene | length == 1 else ('Okná ' if co == 'okno' else 'Dvere ') ~ tu ~ ' sú' }} zatvorené.
            {%- elif co in ['okno', 'dvere'] -%}Všetky {{ 'okná' if co == 'okno' else 'dvere' }}, na ktorých mám snímač, sú zatvorené.
            {%- else -%}Všetko, na čom mám snímač, je zatvorené.
            {%- endif -%}
            {%- endif -%}
      - variables:
          vysledok:
            veta: "{{ veta }}"
            vie: "{{ najdene | rejectattr('ticho') | list | length > 0 }}"
            zle: "{{ najdene | selectattr('o') | list | length > 0 }}"
      - stop: "Hotovo."
        response_variable: vysledok

  # Počasie teraz a predpoveď na deň, aj či bude pršať.
  redimo_domov_otazky_pocasie:
    alias: "Otázky: počasie"
    mode: parallel
    max: 10
    sequence:
[% if pocasie %]
      - action: weather.get_forecasts
        continue_on_error: true
        target:
          entity_id: [[ pocasie ]]
        data:
          type: daily
        response_variable: predpoved
      - variables:
          dni: >-
            {%- set p = predpoved if predpoved is defined and predpoved is mapping else {} -%}
            {%- set z = namespace(v={}) -%}
            {%- for f in (p.get('[[ pocasie ]]') or {}).get('forecast') or []
                if as_datetime(f.get('datetime') or '', none) is not none -%}
            {%- set den = as_local(as_datetime(f.datetime)).strftime('%Y-%m-%d') -%}
            {%- if den not in z.v -%}
            {%- set z.v = dict(z.v, **{den: {'ako': f.get('condition') or '', 'hore': f.get('temperature') | float(none),
                'dole': f.get('templow') | float(none), 'sanca': f.get('precipitation_probability') | float(none),
                'mokro': f.get('precipitation') | float(0)}}) -%}
            {%- endif -%}
            {%- endfor -%}
            {{ z.v }}
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set TERAZ = {'clear-night': 'je jasno', 'sunny': 'je slnečno', 'partlycloudy': 'je polooblačno', 'cloudy': 'je oblačno',
                'fog': 'je hmla', 'rainy': 'prší', 'pouring': 'silno prší', 'lightning': 'je búrka', 'lightning-rainy': 'je búrka a prší',
                'snowy': 'sneží', 'snowy-rainy': 'sneží a prší', 'hail': 'padajú krúpy', 'windy': 'fúka vietor',
                'windy-variant': 'fúka vietor a je oblačno'} -%}
            {%- set BUDE = {'clear-night': 'má byť jasno', 'sunny': 'má byť slnečno', 'partlycloudy': 'má byť polooblačno',
                'cloudy': 'má byť oblačno', 'fog': 'má byť hmla', 'rainy': 'má pršať', 'pouring': 'má silno pršať',
                'lightning': 'majú byť búrky', 'lightning-rainy': 'majú byť búrky s dažďom', 'snowy': 'má snežiť',
                'snowy-rainy': 'má pršať aj snežiť', 'hail': 'majú padať krúpy', 'windy': 'má byť veterno',
                'windy-variant': 'má byť veterno a oblačno'} -%}
            {%- set DAZD = ['rainy', 'pouring', 'lightning-rainy', 'snowy-rainy', 'hail'] -%}
            {%- set kedy = den | default('teraz', true) -%}
            {%- set stav = states('[[ pocasie ]]') -%}
            {%- set teplo = state_attr('[[ pocasie ]]', 'temperature') | float(none) -%}
            {%- set mlci = ticho('[[ pocasie ]]') | string | trim -%}
            {%- set z = namespace(prsi=stav in DAZD) -%}
            {%- for e in [[ dazd | y ]] if is_state(e, 'on') or states(e) in DAZD -%}{%- set z.prsi = true -%}{%- endfor -%}
            {#- Bude v ten deň mokro? ano, sneh, mozno, nie, alebo nevie. -#}
            {%- macro mokro(f) -%}
            {%- if not f -%}nevie
            {%- elif f.ako == 'snowy' -%}sneh
            {%- elif f.ako in DAZD or (f.sanca is not none and f.sanca >= 50) or (f.sanca is none and f.mokro >= 1) -%}ano
            {%- elif f.sanca is not none and f.sanca >= 25 -%}mozno
            {%- else -%}nie
            {%- endif -%}
            {%- endmacro -%}
            {%- macro o_dni(o) -%}
            {%- set f = dni.get((now() + timedelta(days=o)).strftime('%Y-%m-%d')) -%}
            {%- set Den = velke(den_slovom(o)) -%}
            {%- set m = mokro(f) | string | trim -%}
            {%- if m == 'nevie' -%}Neviem, predpoveď na tento deň nemám.
            {%- elif co | default('', true) == 'dazdnik' -%}
            {{- {'ano': 'Áno, dáždnik sa zíde, ' ~ den_slovom(o) ~ ' má pršať.', 'sneh': Den ~ ' má snežiť, dáždnik sa môže zísť.',
                'mozno': 'Radšej áno, ' ~ den_slovom(o) ~ ' môže pršať.', 'nie': 'Dáždnik netreba, ' ~ den_slovom(o) ~ ' pršať nemá.'}[m] -}}
            {%- elif co | default('', true) == 'dazd' -%}
            {{- {'ano': Den ~ ' má pršať.', 'sneh': Den ~ ' má snežiť.', 'mozno': Den ~ ' môže pršať, pravdepodobnosť je '
                ~ pocet_slovom(f.sanca | default(0, true) | round(0) | int, 'percento', 'percentá', 'percent') ~ '.', 'nie': Den ~ ' pršať nemá.'}[m] -}}
            {%- else -%}
            {{- [Den ~ ' ' ~ BUDE.get(f.ako, 'nemám opis počasia'), 'najviac ' ~ teplota_slovom(f.hore | round(0)) if f.hore is not none else '',
                'najmenej ' ~ teplota_slovom(f.dole | round(0)) if f.dole is not none and kedy != 'vikend' else ''] | select | join(', ') }}.
            {%- endif -%}
            {%- endmacro -%}
            {%- if co | default('', true) in ['dazd', 'dazdnik'] and kedy in ['teraz', 'dnes'] and z.prsi -%}
            Áno, práve {{ 'prší' if stav not in TERAZ or stav not in DAZD else TERAZ[stav] | replace('je ', '') }}.
            {%- elif mlci and not dni -%}Neviem, predpoveď počasia sa neozýva {{ mlci }}.
            {%- elif kedy == 'vikend' -%}
            {{- o_dni(VIKEND[0]) }}{{ ' ' ~ o_dni(VIKEND[1]) if VIKEND | length > 1 and dni.get((now() + timedelta(days=VIKEND[1])).strftime('%Y-%m-%d')) else '' -}}
            {%- elif kedy == 'teraz' and not co | default('', true) -%}
            {%- if stav in TERAZ -%}Vonku {{ TERAZ[stav] }}{{ ', teplota je ' ~ teplota_slovom(teplo) if teplo is not none }}.
            {%- elif not mlci and teplo is not none -%}Vonku je {{ teplota_slovom(teplo) }}.
            {%- endif -%}
            {{- ' ' ~ o_dni(0) if dni.get(now().strftime('%Y-%m-%d')) else ('' if stav in TERAZ or teplo is not none else 'Neviem, predpoveď počasia nič neukazuje.') -}}
            {%- elif kedy == 'teraz' -%}{{ 'Teraz neprší. ' if stav in TERAZ else '' }}{{ o_dni(0) }}
            {%- else -%}{{ o_dni(posun(kedy) | int) }}
            {%- endif -%}
[% else %]
      - variables:
          veta: "Neviem, v dome treba najprv pridať predpoveď počasia a určiť ju v profile."
[% endif %]
      - variables:
          veta: "{{ veta | string | trim }}"
      [[ koniec(neviem) | trim | indent(6) ]]

  # Udalosti zo spoločných kalendárov. Osobný kalendár sa sem nedostane.
  redimo_domov_otazky_kalendar:
    alias: "Otázky: kalendár"
    mode: parallel
    max: 10
    sequence:
      - if: "{{ is_state('input_boolean.redimo_domov_hostia', 'on') }}"
        then:
          - variables:
              vysledok: {vie: false, veta: "Pred návštevou kalendár nečítam. Pozrite si ho v telefóne."}
          - stop: "Máme hostí."
            response_variable: vysledok
[% if kalendare %]
      - variables:
          rozsah: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set kedy = den | default('dnes', true) -%}
            {%- set prvy = VIKEND[0] if kedy == 'vikend' else posun(kedy) | int -%}
            {%- set dni = 60 if kedy == 'najblizsie' else (VIKEND | length if kedy == 'vikend' else 1) -%}
            {%- set z = today_at('00:00') + timedelta(days=prvy) -%}
            {{ {'od': (now() if prvy == 0 else z).strftime('%Y-%m-%d %H:%M:%S'), 'koniec': (z + timedelta(days=dni)).strftime('%Y-%m-%d %H:%M:%S'),
                'prvy': prvy} }}
[% for e in kalendare %]
      - action: calendar.get_events
        continue_on_error: true
        target:
          entity_id: [[ e ]]
        data:
          start_date_time: "{{ rozsah.od }}"
          end_date_time: "{{ rozsah.koniec }}"
        response_variable: kalendar_[[ loop.index ]]
[% endfor %]
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set kedy = den | default('dnes', true) -%}
            {%- set z = namespace(u=[], zle=0) -%}
[% for e in kalendare %]
            {%- set k = kalendar_[[ loop.index ]] if kalendar_[[ loop.index ]] is defined and kalendar_[[ loop.index ]] is mapping else {} -%}
            {%- if k.get('[[ e ]]') is mapping and k['[[ e ]]'].get('events') is sequence
                and k['[[ e ]]'].events is not string and states('[[ e ]]') not in ['unknown', 'unavailable'] -%}
            {%- for u in (k['[[ e ]]'].get('events') or [])[:500] if u.get('visibility', '') | lower != 'private' and not (u.get('summary', '') | string | regex_search([[ skryt_udalost | y ]])) -%}
            {%- set nazov = (u.get('summary', '') | string | regex_replace('\\s+', ' ') | trim | regex_replace('[.!?;:, ]+$', ''))[:60] | trim or 'udalosť bez názvu' -%}
            {%- set zac = u.get('start', '') | string -%}
            {%- set cely = zac | length <= 10 -%}
            {%- set zac = zac ~ 'T00:00' if cely else as_local(as_datetime(zac)).strftime('%Y-%m-%dT%H:%M') -%}
            {%- set o = strptime(zac[:10], '%Y-%m-%d').toordinal() - now().toordinal() -%}
            {%- set bezi = zac[:10] < rozsah.od[:10] or not cely and zac < rozsah.od[:10] ~ 'T' ~ rozsah.od[11:16] -%}
            {%- set kedy_je = 'celý deň' if cely else ('teraz' if bezi else cas_slovom(zac[11:16], 'o') | string | trim) -%}
            {%- if not (kedy == 'najblizsie' and bezi) -%}
            {%- set z.u = z.u + [(zac, nazov, kedy_je, [o, rozsah.prvy] | max)] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- else -%}{%- set z.zle = z.zle + 1 -%}
            {%- endif -%}
[% endfor %]
            {%- set u = z.u | unique | sort -%}
            {%- if z.zle and not u -%}Neviem, kalendár sa mi nepodarilo prečítať.
            {%- elif kedy == 'najblizsie' and u -%}Najbližšie je v kalendári {{ u[0][1] }}, {{ den_slovom(u[0][3]) }} {{ u[0][2] }}.
            {%- elif u -%}
            {%- set v = namespace(z=[]) -%}
            {%- for x in u[:3] -%}{%- set v.z = v.z + [(den_slovom(x[3]) ~ ' ' if kedy == 'vikend' else '') ~ x[2] ~ ' ' ~ x[1]] -%}{%- endfor -%}
            {{ 'Cez víkend' if kedy == 'vikend' else velke(den_slovom(rozsah.prvy)) }} [[ mate ]] v kalendári: {{ zoznam_slovom(v.z) if u | length <= 3
                else v.z | join(', ') ~ ' a ešte ' ~ pocet_slovom(u | length - 3, 'ďalšiu udalosť', 'ďalšie udalosti', 'ďalších udalostí', 'z') | replace('jedna', 'jednu') }}.
            {%- else -%}
            {{ 'Cez víkend' if kedy == 'vikend' else ('Najbližšie dva mesiace' if kedy == 'najblizsie' else velke(den_slovom(rozsah.prvy))) }} v spoločnom kalendári nič nie je.
            {%- endif -%}
            {{- ' Jeden kalendár sa mi však nepodarilo prečítať.' if u and 0 < z.zle < [[ kalendare | length ]] else '' -}}
[% else %]
      - variables:
          veta: "Neviem, v profile domu nie je určený spoločný kalendár."
[% endif %]
      [[ koniec(neviem) | trim | indent(6) ]]

  # Kto má meniny v daný deň, alebo kedy ich má dané meno.
  redimo_domov_otazky_meniny:
    alias: "Otázky: meniny"
    mode: parallel
    max: 10
    sequence:
      - variables:
          meniny_mesiace: [[ MENINY | y ]]
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- macro o_dni(kedy, d, m) -%}
            {%- set mena = (meniny_mesiace[m - 1].split('|') + ['', '', ''])[d - 1].split(',') | select | list -%}
            {{- velke(kedy) }} {{ 'nemá meniny nikto' if not mena else ('majú' if mena | length > 1 else 'má') ~ ' meniny ' ~ zoznam_slovom(mena) }}.
            {%- endmacro -%}
            {%- set hladam = meno | default('', true) | string | regex_replace('[^\\w -]', '') | trim -%}
            {%- set kedy = den | default('dnes', true) -%}
            {%- if hladam -%}
            {%- set z = namespace(v='') -%}
            {%- for dni in meniny_mesiace -%}
            {%- set m = loop.index -%}
            {%- for mena in dni.split('|') -%}
            {%- set d = loop.index -%}
            {%- for x in mena.split(',') if x and x | slugify == hladam | slugify and not z.v -%}
            {%- set dnes_je = now().day == d and now().month == m -%}
            {%- set z.v = x ~ ' má meniny ' ~ ('dnes, ' if dnes_je else '') ~ datum_slovom(d, m) ~ '.' -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- endfor -%}
            {{ z.v or 'Neviem, meno ' ~ velke(hladam[:40]) ~ ' v kalendári menín nemám.' }}
            {%- elif den_mesiaca | default(0) | int(0) and mesiac | default(0) | int(0) -%}
            {{ o_dni(datum_slovom(den_mesiaca, mesiac), den_mesiaca | int, mesiac | int) }}
            {%- else -%}
            {%- for o in (VIKEND if kedy == 'vikend' else [posun(kedy) | int]) -%}
            {%- set d = now() + timedelta(days=o) -%}
            {{ ' ' if not loop.first }}{{ o_dni(den_slovom(o), d.day, d.month) }}
            {%- endfor -%}
            {%- endif -%}
      [[ koniec(neviem) | trim | indent(6) ]]

  redimo_domov_otazky_slnko:
    alias: "Otázky: východ a západ slnka"
    mode: parallel
    max: 10
    sequence:
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set vychod = co | default('', true) == 'vychod' -%}
            {%- set t = as_datetime(state_attr('sun.sun', 'next_rising' if vychod else 'next_setting') or '', none) -%}
            {%- if t is none -%}Neviem, čas {{ 'východu' if vychod else 'západu' }} slnka mi dom nedal.
            {%- else -%}
            {%- set t = as_local(t) -%}
            {%- set o = t.toordinal() - now().toordinal() -%}
            {%- set cas = cas_slovom(t, 'o') -%}
            {%- set robi = 'vyjde' if vychod else 'zapadne' -%}
            {%- set chcem = {'zajtra': 1, 'pozajtra': 2}.get(den | default('', true), 0) -%}
            {%- if chcem -%}{{ velke(den_slovom(chcem)) }} slnko {{ robi }} {{ 'približne ' if o != chcem }}{{ cas }}.
            {%- elif o == 0 -%}Slnko dnes {{ robi }} {{ cas }}.
            {%- else -%}Slnko dnes už {{ 'vyšlo' if vychod else 'zapadlo' }}. {{ velke(den_slovom(o)) }} {{ robi }} {{ cas }}.
            {%- endif -%}
            {%- endif -%}
      [[ koniec(neviem) | trim | indent(6) ]]

  redimo_domov_otazky_sviatok:
    alias: "Otázky: sviatok"
    mode: parallel
    max: 10
    sequence:
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set kedy = den | default('dnes', true) -%}
            {%- set d, m = den_mesiaca | default(0) | int(0), mesiac | default(0) | int(0) -%}
            {%- if kedy == 'najblizsie' -%}
            {%- set z = namespace(v='') -%}
            {%- for o in range(200) if not z.v -%}
            {%- set nazov = sviatok((now() + timedelta(days=o)).strftime('%Y-%m-%d')) | string | trim -%}
            {%- if nazov -%}{%- set z.v = 'Najbližší sviatok je ' ~ den_slovom(o) ~ ', ' ~ nazov ~ '.' -%}{%- endif -%}
            {%- endfor -%}
            {{ z.v or 'Neviem, najbližší sviatok som v kalendári nenašla.' }}
            {%- else -%}
            {%- for o in (VIKEND if kedy == 'vikend' else [posun(kedy) | int]) -%}
            {%- set cas = now() + timedelta(days=o) -%}
            {%- set kluc = '%02d-%02d' % (m, d) if d and m else cas.strftime('%m-%d') -%}
            {%- set rok = now().year + (1 if d and m and kluc < now().strftime('%m-%d') else 0) if d and m else cas.year -%}
            {%- set nazov = sviatok(rok ~ '-' ~ kluc) | string | trim -%}
            {{ ' ' if not loop.first }}{{ velke(datum_slovom(d, m) if d and m else den_slovom(o)) }} {{ 'je sviatok, ' ~ nazov if nazov else 'nie je sviatok, v ktorý sa nepracuje' }}.
            {%- endfor -%}
            {%- endif -%}
      [[ koniec(neviem) | trim | indent(6) ]]

  # Otázka „kedy je…“, ktorú dostal modul s pamäťou a nič k nej nemá zapísané. Čo nie je o dni, to nevie.
  redimo_domov_otazky_kedy:
    alias: "Otázky: kedy to je"
    mode: parallel
    max: 10
    sequence:
      - variables:
          hladam: "{{ co | default('', true) | string | slugify }}"
          vysledok: {veta: "To neviem.", vie: false}
      - choose:
          - conditions: "{{ hladam is search('(vychod|zapad)_slnka') }}"
            sequence:
              - action: script.redimo_domov_otazky_slnko
                data:
                  co: "{{ 'vychod' if 'vychod' in hladam else 'zapad' }}"
                  den: "{{ 'pozajtra' if 'pozajtra' in hladam else 'zajtra' if 'zajtra' in hladam else '' }}"
                response_variable: vysledok
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ hladam is search('^((najblizsi|dalsi|statny|cirkevny)_)*sviatok$') }}"
            sequence:
              - action: script.redimo_domov_otazky_sviatok
                data:
                  den: najblizsie
                response_variable: vysledok
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ hladam is search('^((najblizs|dals)[a-z]+_)?(udalost|nieco)(_v_kalendari|_naplanovane)?$') }}"
            sequence:
              - action: script.redimo_domov_otazky_kalendar
                data:
                  den: najblizsie
                response_variable: vysledok
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ hladam is search('.+_meniny$') }}"
            sequence:
              - action: script.redimo_domov_otazky_meniny
                data:
                  meno: "{{ (co | string | trim)[:-6] | trim }}"
                response_variable: vysledok
              - stop: "Hotovo."
                response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok

  # Kto je doma. Len z ľudí a prítomnosti v profile; o kom to nič nehlási, o tom dom povie, že to nevie.
  redimo_domov_otazky_doma:
    alias: "Otázky: kto je doma"
    mode: parallel
    max: 10
    sequence:
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set z = namespace(doma=[], prec=[], nevie=[], hlasi=false) -%}
            {%- for o in [[ ns.ludia | y ]] -%}
            {%- set s = states(o.e) if o.e else 'unknown' -%}
            {%- if s in ['home', 'on'] -%}{%- set z.doma = z.doma + [o.meno] -%}
            {%- elif s not in ['unknown', 'unavailable'] -%}{%- set z.prec = z.prec + [o.meno] -%}
            {%- elif not o.host -%}{%- set z.nevie = z.nevie + [o.meno] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- set hladam = ([[ ns.ludia | y ]] | selectattr('id', 'eq', kto | default('', true)) | list + [none])[0] -%}
            {%- if hladam is not none -%}
            {%- if hladam.meno in z.doma -%}Áno, {{ hladam.meno }} je doma.
            {%- elif hladam.meno in z.prec -%}Nie, {{ hladam.meno }} nie je doma.
            {%- elif hladam.e -%}Neviem, či je {{ hladam.meno }} doma, telefón sa neozýva {{ ticho(hladam.e) }}.
            {%- else -%}Neviem, či je {{ hladam.meno }} doma, nič mi to nehlási.
            {%- endif -%}
            {%- elif not z.doma and not z.prec -%}Neviem, kto je doma, nič mi to nehlási.
            {%- else -%}
            {{ 'Doma je ' ~ zoznam_slovom(z.doma) if z.doma else ('Nikto nie je doma' if not z.nevie else 'O nikom neviem, že by bol doma') }}.
            {{- ' Či ' ~ ('je' if z.nevie | length == 1 else 'sú') ~ ' doma aj ' ~ zoznam_slovom(z.nevie) ~ ', neviem.' if z.nevie else '' -}}
            {%- endif -%}
      [[ koniec(neviem) | trim | indent(6) ]]

  # Slabé batérie, alebo koľko percent má jedna z nich.
  redimo_domov_otazky_baterie:
    alias: "Otázky: batérie"
    mode: parallel
    max: 10
    sequence:
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set z = namespace(v=[]) -%}
            {%- for s in states.sensor | list + states.binary_sensor | list if s.attributes.get('device_class') == 'battery'
                and not is_hidden_entity(s.entity_id) -%}
            {%- set meno = s.name | regex_replace('(?i)[ _]*(úroveň batérie|stav batérie|batéria|bateria|battery)( level)?$', '') or s.name -%}
            {%- set mlci = ticho(s.entity_id) | string | trim -%}
            {%- set cele = (device_entities(device_id(s.entity_id)) if device_id(s.entity_id) else []) | join(' ') -%}
            {%- set z.v = z.v + [{'meno': meno, 'h': none if s.entity_id.startswith('binary') else s.state | float(none), 'ticho': mlci,
                'nabija': cele is search('(device_tracker|vacuum|lawn_mower)[.]'), 'slaba': s.entity_id.startswith('binary') and s.state == 'on',
                'kde': meno | slugify ~ '_' ~ v_dome(s.entity_id) | slugify}] -%}
            {%- endfor -%}
            {%- set hladam = meno | default('', true) | string | slugify -%}
            {%- if not z.v -%}Neviem, stav batérií mi nič nehlási.
            {%- elif hladam -%}
            {#- Názov zariadenia človek ohne po svojom, porovnáva sa preto len začiatok každého slova. -#}
            {%- set n = namespace(z=z.v) -%}
            {%- for slovo in hladam.split('_') if slovo | length > 2 -%}
            {%- set zaciatok = slovo[:[3, slovo | length - 2] | max] -%}
            {%- set n.z = n.z | selectattr('kde', 'search', '(^|_)' ~ zaciatok) | list -%}
            {%- endfor -%}
            {%- set mam = n.z | rejectattr('h', 'none') | list -%}
            {%- if mam | length > 3 -%}Takých batérií je viac. [[ ("Povedzte presnejšie, ktorú myslíte" if vykanie else "Povedz presnejšie, ktorú myslíš") | safe ]].
            {%- elif mam -%}
            {%- for b in mam -%}{{ ' ' if not loop.first }}{{ velke(b.meno) }}: {{ pocet_slovom(b.h | round(0) | int, 'percento', 'percentá', 'percent') }}.{%- endfor -%}
            {%- elif n.z and n.z[0].ticho -%}Neviem, {{ n.z[0].meno }} sa neozýva {{ n.z[0].ticho }}.
            {%- elif n.z -%}{{ velke(n.z[0].meno) }} percentá nehlási, batéria je {{ 'slabá' if n.z[0].slaba else 'v poriadku' }}.
            {%- else -%}Neviem, takú batériu medzi zariadeniami nemám.
            {%- endif -%}
            {%- else -%}
            {%- set strazene = z.v | rejectattr('nabija') | list -%}
            {%- set n = namespace(slabe=[], ticho=[]) -%}
            {%- for b in strazene -%}
            {%- if b.ticho -%}{%- set n.ticho = n.ticho + [b.meno] -%}
            {%- elif b.slaba or (b.h is not none and b.h < 15) -%}{%- set n.slabe = n.slabe + [b.meno] -%}
            {%- endif -%}
            {%- endfor -%}
            {{ 'Slabú batériu má: ' ~ zoznam_slovom(n.slabe[:5] + ([pocet_slovom(n.slabe | length - 5, 'ďalšie', 'ďalšie', 'ďalších')] if n.slabe | length > 5 else [])) ~ '.' if n.slabe
                else ('Slabú batériu mi teraz nič nehlási.' if strazene | length > n.ticho | length else 'Neviem, batérie sa neozývajú.') }}
            {{- ' Neozýva sa: ' ~ zoznam_slovom(n.ticho[:3]) ~ ('' if n.ticho | length <= 3 else ' a ďalšie') ~ '.' if n.ticho and strazene | length > n.ticho | length else '' -}}
            {%- endif -%}
      - variables:
          vysledok:
            veta: "{{ veta }}"
            vie: "{{ [[ neviem | safe ]] }}"
            zle: "{{ (veta | string).startswith('Slabú batériu má') }}"
      - stop: "Hotovo."
        response_variable: vysledok

  # Voda na podlahe, dym a plyn. Bez snímača dom neupokojuje, povie, že to nevie.
  redimo_domov_otazky_nebezpecenstvo:
    alias: "Otázky: voda, dym a plyn"
    mode: parallel
    max: 10
    sequence:
      - variables:
          najdene: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set DRUHY = {'moisture': 'voda', 'smoke': 'dym', 'gas': 'plyn', 'carbon_monoxide': 'plyn'} -%}
            {%- set oblast = [[ ns.oblasti | y ]].get(kde | default('', true), '') -%}
            {%- set z = namespace(v=[]) -%}
            {%- for s in states.binary_sensor if DRUHY.get(s.attributes.get('device_class') or '') and s.entity_id not in [[ (nehlasit + dazd) | y ]]
                and co | default('vsetko', true) in ['vsetko', DRUHY[s.attributes.device_class]] and (not oblast or area_id(s.entity_id) == oblast) -%}
            {%- set z.v = z.v + [{'d': DRUHY[s.attributes.device_class], 'on': s.state == 'on', 'ticho': ticho(s.entity_id) | string | trim,
                'tu': v_dome(s.entity_id) | string | trim or 'snímač ' ~ s.name}] -%}
            {%- endfor -%}
            {{ z.v }}
      - variables:
          veta: >-
            [[ spolocne() | trim | indent(12) ]]
            {%- set tu = kde_je(kde | default('', true)) | string | trim -%}
            {%- set druh = co | default('vsetko', true) -%}
            {%- set on, mlci = najdene | selectattr('on') | list, najdene | selectattr('ticho') | list -%}
            {%- set von = '[[ ("Keď ho cítite, choďte von a volajte stodvanásť." if vykanie else "Keď ho cítiš, choď von a volaj stodvanásť.") | safe ]]' -%}
            {%- if on -%}
            Pozor, {{ {'voda': 'voda na podlahe', 'dym': 'dym', 'plyn': 'plyn'}[on[0].d] }}: {{ zoznam_slovom(on | selectattr('d', 'eq', on[0].d) | map(attribute='tu') | unique) }}.
            {{- ' [[ ("Choďte von a volajte stodvanásť." if vykanie else "Choď von a volaj stodvanásť.") | safe ]]' if on[0].d != 'voda' }}
            {%- elif not najdene -%}
            Neviem, {{ tu ~ ' ' if tu }}nemám snímač {{ {'voda': 'vody', 'dym': 'dymu', 'plyn': 'plynu'}.get(druh, 'vody ani dymu') }}.
            {%- elif mlci | length == najdene | length -%}
            Neviem, snímač {{ {'voda': 'vody', 'dym': 'dymu', 'plyn': 'plynu'}[mlci[0].d] }} sa neozýva {{ mlci[0].ticho }}.
            {%- else -%}
            {{ {'voda': 'Vodu', 'dym': 'Dym', 'plyn': 'Plyn'}.get(druh, 'Vodu ani dym') }} mi {{ tu ~ ' ' if tu }}žiadny snímač nehlási
            {{- ', ale ' ~ pocet_slovom(mlci | length, 'snímač sa neozýva', 'snímače sa neozývajú', 'snímačov sa neozýva', 'm') if mlci }}.
            {%- endif -%}
            {{- ' ' ~ von if not on and druh in ['dym', 'plyn'] else '' -}}
      - variables:
          vysledok:
            veta: "{{ veta }}"
            vie: "{{ [[ neviem | safe ]] }}"
            zle: "{{ najdene | selectattr('on') | list | length > 0 }}"
      - stop: "Hotovo."
        response_variable: vysledok
[% if not modul("dohlad") %]

  # „Je všetko v poriadku?“ bez modulu dohlad: nebezpečenstvo, čo je otvorené a slabé batérie.
  redimo_domov_otazky_poriadok:
    alias: "Otázky: je všetko v poriadku"
    mode: parallel
    max: 10
    sequence:
      - action: script.redimo_domov_otazky_nebezpecenstvo
        response_variable: nebezpecenstvo
      - action: script.redimo_domov_otazky_otvorene
        data:
          co: vsetko
        response_variable: otvorene
      - action: script.redimo_domov_otazky_baterie
        response_variable: baterie
      - variables:
          veta: >-
            {%- set casti = [nebezpecenstvo, otvorene, baterie] -%}
            {%- set zle = casti | selectattr('zle') | map(attribute='veta') | list -%}
            {%- if zle -%}{{ zle[:2] | join(' ') }}
            {%- elif not casti | selectattr('vie') | list -%}Neviem, na dverách, oknách ani pri vode nemám snímače, ktoré by sa ozývali.
            {%- elif nebezpecenstvo.vie and otvorene.vie -%}Áno, voda, dym, okná aj dvere sú podľa snímačov v poriadku.
            {%- else -%}O ničom zlom neviem. {{ (casti | rejectattr('vie') | list)[0].veta }}
            {%- endif -%}
      [[ koniec(neviem) | trim | indent(6) ]]
[% endif %]

[# AI dostane každý zámer ako nástroj, len keď platí pre jej zariadenia. Kto je doma ani čo je v kalendári sa k nej touto cestou
   dostať nemá, preto je pri každom platforms. #]
intent_script:
[% for zamer, skript, data, chyba in [
    ("Teplota", "meranie", {"kde": "{{ kde | default('') }}", "odkial": "{{ preferred_area_id | default('') }}",
                            "pocit": "{{ pocit | default('') }}"}, "Teplotu sa mi nepodarilo zistiť."),
    ("Vlhkost", "meranie", {"druh": "vlhkost", "kde": "{{ kde | default('') }}", "odkial": "{{ preferred_area_id | default('') }}"},
     "Vlhkosť sa mi nepodarilo zistiť."),
    ("Otvorene", "otvorene", {"co": "{{ co | default('vsetko') }}", "kde": "{{ kde | default('') }}"}, "Neviem, čo je otvorené."),
    ("Pocasie", "pocasie", {"co": "{{ co | default('') }}", "den": "{{ den | default('') }}"}, "Počasie sa mi nepodarilo zistiť."),
    ("Kalendar", "kalendar", {"den": "{{ den | default('') }}"}, "Kalendár sa mi nepodarilo prečítať."),
    ("Meniny", "meniny", {"den": "{{ den | default('') }}", "den_mesiaca": "{{ den_mesiaca | default(0) }}",
                          "mesiac": "{{ mesiac | default(0) }}", "meno": "{{ meno | default('') }}"}, "Meniny sa mi nepodarilo zistiť."),
    ("Slnko", "slnko", {"co": "{{ co }}", "den": "{{ den | default('') }}"}, "To sa mi nepodarilo zistiť."),
    ("Sviatok", "sviatok", {"den": "{{ den | default('') }}", "den_mesiaca": "{{ den_mesiaca | default(0) }}",
                            "mesiac": "{{ mesiac | default(0) }}"}, "Sviatok sa mi nepodarilo zistiť."),
    ("Doma", "doma", {"kto": "{{ kto | default('') }}"}, "Neviem, kto je doma."),
    ("Baterie", "baterie", {"meno": "{{ meno | default('') }}"}, "Stav batérií sa mi nepodarilo zistiť."),
    ("Nebezpecenstvo", "nebezpecenstvo", {"co": "{{ co }}", "kde": "{{ kde | default('') }}"}, "Neviem, snímače sa mi neozvali.")]
    + ([] if modul("dohlad") else [("Poriadok", "poriadok", {}, "Stav domu sa mi nepodarilo zistiť.")]) %]
  RedimoDomovOtazky[[ zamer ]]:
    platforms: [redimo_domov]
    action:
      - action: script.redimo_domov_otazky_[[ skript ]]
[% if data %]
        data:
[% for meno, hodnota in data.items() %]
          [[ meno ]]: "[[ hodnota | safe ]]"
[% endfor %]
[% endif %]
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else '[[ chyba | safe ]]' }}"
[% endfor %]
  # Vstavaná odpoveď Home Assistanta hovorí „je 12:13“ a „Dnes je 25. Decembra 2026“.
  RedimoDomovOtazkyCas:
    platforms: [redimo_domov]
    speech:
      text: >-
        {%- from 'redimo_domov.jinja' import cas_slovom -%}
        {%- set t = cas_slovom() | string | trim -%}{{ t[:1] | upper ~ t[1:] }}.
  RedimoDomovOtazkyDatum:
    platforms: [redimo_domov]
    speech:
      text: >-
        [[ spolocne() | trim | indent(8) ]]
        {%- set o = 1 if den | default('dnes') == 'zajtra' else 0 -%}
        {%- set d = now() + timedelta(days=o) -%}
        {%- set nazov = sviatok(d.strftime('%Y-%m-%d')) | string | trim -%}
        {{ 'Zajtra bude' if o else 'Dnes je' }} {{ ['pondelok', 'utorok', 'streda', 'štvrtok', 'piatok', 'sobota', 'nedeľa'][d.weekday()] }} {{ datum_slovom(d.day, d.month) ~ (', ' ~ nazov if nazov else '') }}.
  RedimoDomovOtazkyKtoSi:
    platforms: [redimo_domov]
    speech:
      text: [[ ("Som " ~ profil.asistentka.meno ~ ", umelá inteligencia, ktorá pomáha v tomto dome. Človek nie som.") | y ]]
  RedimoDomovOtazkyCoVies:
    platforms: [redimo_domov]
    speech:
      text: >-
        {%- set co = tema | default('') -%}
        {%- set ns = namespace(vety=[]) -%}
        {%- if not co -%}
        {%- set ns.vety = ['[[ skuste ]] napríklad: [[ priklady | safe ]].'] -%}
        {%- endif -%}
[% for tema, nazov, domena in [("svetla", "Svetlá", "light"), ("kurenie", "Kúrenie", "climate"), ("hudba", "Hudba", "media_player")] %]
        {%- if not co or co == '[[ tema ]]' -%}
[% if modul(tema) %]
        {%- set veci = namespace(v=[]) -%}
        {%- for s in states.[[ domena ]] if not is_hidden_entity(s.entity_id) -%}
        {%- set veci.v = veci.v + [s] -%}
        {%- endfor -%}
        {%- set veci = veci.v -%}
        {%- set zle = veci | selectattr('state', 'in', ['unavailable', 'unknown']) | list -%}
        {%- set ns.vety = ns.vety + ['Modul [[ nazov | safe ]]' ~ (' teraz neviem overiť.' if not veci else
            ' je bez spojenia.' if zle | length == veci | length else ' funguje len čiastočne.' if zle else ' má dostupné zariadenia.')] -%}
[% else %]
        {%- if co -%}{%- set ns.vety = ns.vety + ['Modul [[ nazov | safe ]] nie je zapnutý.'] -%}{%- endif -%}
[% endif %]
        {%- endif -%}
[% endfor %]
        {%- if not co or co == 'hlas' -%}
        {%- set h = state_attr('sensor.redimo_domov_samokontrola', 'hlas') or {} -%}
        {%- set ns.vety = ns.vety + ['Stav hlasu neviem overiť.' if now().timestamp() - h.get('cas', 0) | float(0) > 3700
            else 'Časť hlasu má poruchu.' if h.get('nejde') else 'Kontrola hlasu je v poriadku.'] -%}
        {%- endif -%}
        {%- if co == 'ochrana' -%}
[% for druh, nazov in [("zamky", "zámku"), ("brany", "brány"), ("alarm", "alarmu"), ("ohrev", "ohrevu")] %]
[% if not profil.citlive_povolene(druh) %]
        {%- set ns.vety = ns.vety + ['Ovládanie [[ nazov | safe ]] hlasom nie je povolené.'] -%}
[% endif %]
[% endfor %]
        {%- endif -%}
        {%- if not co or co == 'ochrana' -%}
        {%- set ns.vety = ns.vety + ['Bez potvrdenia neodomknem, neotvorím bránu, nevypnem alarm ani nezapnem ohrev.'] -%}
        {%- endif -%}
        {%- if co -%}{{ ns.vety | join(' ') | replace('. ', ', ') }}
        {%- else -%}{{ ns.vety[0] }} {{ (ns.vety[1:] | join(' ') | replace('. ', ', ')) }}
        {%- endif -%}
  RedimoDomovOtazkyNudza:
    platforms: [redimo_domov]
    speech:
      text: [[ nudza | y ]]
  RedimoDomovOtazkyDakujem:
    platforms: [redimo_domov]
    speech:
      text: "Rado sa stalo."
[% if not hlas.rozhovor %]
  RedimoDomovOtazkyPozdrav:
    platforms: [redimo_domov]
    speech:
      text: "{{ pozdrav | default('Dobrý deň') }}."
[% endif %]
