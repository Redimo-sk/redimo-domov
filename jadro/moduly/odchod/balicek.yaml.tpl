[# Odchod a príchod. Roly: svetla.prichod, svetla.nezhasinat, svetla.pohyb_<izba>, tv.televizory, dvere.vchod,
   dvere.garaz, odchod.kontrola, dom.nehlasit, pocasie.dazd. Prítomnosť je z osôb v profile. #]
[% set osoby = profil.osoby | rejectattr("rola", "equalto", "host") | selectattr("pritomnost") | map(attribute="pritomnost") | list %]
[% set hostia = profil.osoby | selectattr("rola", "equalto", "host") | selectattr("pritomnost") | map(attribute="pritomnost") | list %]
[# Keď prítomnosť nemá nikto z domácnosti, odchod je len na povel. #]
[% set sleduje = osoby | length > 0 %]
[% set vchody = roly("dvere.vchod") if sleduje and suhlas("navsteva") else [] %]
[% set clenovia = profil.osoby | rejectattr("rola", "equalto", "host") | list %]
[% set rychlo = vchody and osoby | unique | list | length == clenovia | length %]
[% set spravcovia = clenovia | selectattr("rola", "equalto", "vlastnik") | list %]
[% set ns = namespace(pohyb=[]) %]
[% for m in profil.miestnosti %]
[% set ns.pohyb = ns.pohyb + roly("svetla.pohyb_" ~ m.id) %]
[% endfor %]
[% set oblasti = profil.miestnosti | map(attribute="oblast_ha") | select | list %]
[% set televizory = roly("tv.televizory") %]
[% set nechat = roly("svetla.nezhasinat") %]
[% set prichod = roly("svetla.prichod") %]
[# Mokrý dažďový snímač nie je voda v dome. #]
[% set nehlasit = roly("dom.nehlasit") + roly("pocasie.dazd") %]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[% set hovori = profil.miestnosti | selectattr("hlasenia") | selectattr("satelit") | list
     + profil.miestnosti | selectattr("hlasenia") | selectattr("reproduktor") | list %]
[# Snímače pohybu: z profilu a všetky v miestnostiach domu. Dvorový snímač mimo miestností sa neráta. #]
[% macro snimace() %]
{%- set ns = namespace(z=[[ ns.pohyb | y ]]) -%}
{%- for s in states.binary_sensor if s.attributes.get('device_class') in ['motion', 'occupancy']
    and area_id(s.entity_id) in [[ oblasti | y ]] and s.entity_id not in ns.z -%}
{%- set ns.z = ns.z + [s.entity_id] -%}
{%- endfor -%}
[%- endmacro %]
[# Je niekto doma, hoci to telefóny nehovoria? Pohyb za posledné sekundy alebo hrajúci televízor. #]
[% macro dokaz(sekundy) %]
[[ snimace() ]]
{%- set je = namespace(doma=false) -%}
{%- for e in ns.z if is_state(e, 'on') or (is_state(e, 'off') and (now() - states[e].last_changed).total_seconds() < [[ sekundy ]]) -%}
{%- set je.doma = true -%}
{%- endfor -%}
{%- for s in states.media_player if (s.attributes.get('device_class') == 'tv' or s.entity_id in [[ televizory | y ]])
    and s.state in ['on', 'playing', 'buffering'] -%}
{%- set je.doma = true -%}
{%- endfor -%}
{{ je.doma }}
[%- endmacro %]
[% macro navsteva() %]
(is_state('input_boolean.redimo_domov_hostia', 'on')
 or is_state('sensor.redimo_domov_odchod_hostia', now().strftime('%Y-%m-%d'))
 or [[ hostia | y ]] | reject('is_state', ['not_home', 'off']) | list | length > 0)
[%- endmacro %]
[% macro pohyb() %]
[[ snimace() ]]
{{ ns.z | reject('is_state', 'off') | list | length > 0 }}
[%- endmacro %]
[% macro rychly() %]
{%- set cas = now().timestamp() -%}
{%- set dvere = states('sensor.redimo_domov_odchod_vchod') | float(0) -%}
{%- set stopy = state_attr('sensor.redimo_domov_odchod_vchod', 'telefony') or {} -%}
{%- set p = namespace(ok=true, posledny=0) -%}
{%- for o in [[ osoby | y ]] -%}
{%- set par = stopy.get(o, {}) if stopy is mapping else {} -%}
{%- set od = par.get('od', 0) | float(0) if par is mapping else 0 -%}
{%- set kedy = par.get('dvere', 0) | float(0) if par is mapping else 0 -%}
{%- set p.ok = p.ok and 0 < od <= cas - 600 and 0 < kedy <= dvere and (od - kedy) | abs <= 600 -%}
{%- set p.posledny = [p.posledny, od] | max -%}
{%- endfor -%}
[[ snimace() ]]
{{ p.ok and 120 <= cas - dvere and (p.posledny - dvere) | abs <= 600
   and [[ vchody | y ]] | reject('is_state', 'off') | list | length == 0
   and ns.z and ns.z | reject('is_state', 'off') | list | length == 0
   and state_attr('sensor.redimo_domov_odchod', 'pohyb') | float(0) <= dvere + 120 }}
[%- endmacro %]
[# Prázdny dom podľa telefónov aspoň toľko sekúnd. Neznámy telefón člena znamená, že doma je. #]
[% macro prazdny(sekundy) %]
{%- set p = namespace(dom=true) -%}
{%- for o in [[ osoby | y ]] if [% if vchody %]states(o) not in ['not_home', 'off'][% else %]states(o) in ['home', 'on', 'unknown', 'unavailable'][% endif %]
    or (now() - states[o].last_changed).total_seconds() < [[ sekundy ]] -%}
{%- set p.dom = false -%}
{%- endfor -%}
[% if not vchody %]
{%- for o in [[ hostia | y ]] if states(o) not in ['unknown', 'unavailable'] and (states(o) in ['home', 'on']
    or (now() - states[o].last_changed).total_seconds() < [[ sekundy ]]) -%}
{%- set p.dom = false -%}
{%- endfor -%}
[% endif %]
{{ p.dom }}
[%- endmacro %]
[# Ozval sa niekto po ohlásení? Pohyb, televízor, slovo do hlasovej jednotky, telefón, ktorý sa vrátil, alebo prepínač. #]
[% macro ozval_sa() %]
{%- set uplynulo = now().timestamp() - zaciatok -%}
{%- set doma -%}
[[ dokaz("uplynulo") ]]
{%- endset -%}
{%- set vonku -%}
[[ prazdny(0) ]]
{%- endset -%}
{{ doma | trim == 'True' or vonku | trim != 'True'
   or states.assist_satellite | selectattr('state', 'in', ['listening', 'processing']) | list | length > 0
   or is_state('input_boolean.redimo_domov_odchod_niekto_doma', 'on') or is_state('input_boolean.redimo_domov_odchod_prec', 'on') }}
[%- endmacro %]
[# Čo ostalo otvorené, odomknuté alebo tečie a čo sa nedá overiť. Okná vynechá, keď ich človek na dnes nechce počuť. #]
[% macro kontrola() %]
{%- from 'redimo_domov.jinja' import zoznam_slovom, pocet_slovom, vypnute_dnes -%}
{%- set bez_okien = vypnute_dnes('okna') == 'true' -%}
{%- macro vymenuj(z) -%}
{{- zoznam_slovom(z) if z | length <= 4 else z[:3] | join(', ') ~ ' a ešte ' ~ pocet_slovom(z | length - 3, 'ďalšia vec', 'ďalšie veci', 'ďalších vecí', 'z') -}}
{%- endmacro -%}
{%- set ns = namespace(voda=[], tecie=[], otvorene=[], odomknute=[], ine=[], alarm=false, mlci=[]) -%}
{%- set extra = [[ roly("odchod.kontrola") | y ]] -%}
{%- set vchod = [[ roly("dvere.vchod") | y ]] -%}
{%- set garaz = [[ roly("dvere.garaz") | y ]] -%}
{%- set nehlasit = [[ nehlasit | y ]] -%}
{%- for s in states if s.entity_id not in nehlasit and not is_hidden_entity(s.entity_id) -%}
{%- set e, d, v, n = s.entity_id, s.domain, s.state, s.name -%}
{%- set c = s.attributes.get('device_class') -%}
{%- set nevie = v in ['unavailable', 'unknown'] -%}
{%- if e in extra -%}
{%- if nevie -%}{%- set ns.mlci = ns.mlci + [n] -%}
{%- elif v in ['on', 'open', 'opening'] -%}{%- set ns.ine = ns.ine + [n] -%}{%- endif -%}
{%- elif c == 'window' and bez_okien and d in ['binary_sensor', 'cover'] -%}
{%- elif d == 'binary_sensor' and (c in ['moisture', 'window', 'opening', 'garage_door'] or e in garaz
    or (c == 'door' and (not vchod or e in vchod))) -%}
{%- if nevie -%}{%- set ns.mlci = ns.mlci + [n] -%}
{%- elif v == 'on' and c == 'moisture' -%}{%- set ns.voda = ns.voda + [n] -%}
{%- elif v == 'on' -%}{%- set ns.otvorene = ns.otvorene + [n] -%}{%- endif -%}
{%- elif d == 'cover' and (c in ['garage', 'gate', 'door', 'window'] or e in garaz) -%}
{%- if nevie -%}{%- set ns.mlci = ns.mlci + [n] -%}
{%- elif v in ['open', 'opening'] -%}{%- set ns.otvorene = ns.otvorene + [n] -%}{%- endif -%}
{%- elif d == 'lock' -%}
{%- if nevie or v == 'jammed' -%}{%- set ns.mlci = ns.mlci + [n] -%}
{%- elif v in ['unlocked', 'unlocking', 'open'] -%}{%- set ns.odomknute = ns.odomknute + [n] -%}{%- endif -%}
{%- elif d == 'sensor' and c == 'volume_flow_rate' and v | float(0) > 0 -%}{%- set ns.tecie = ns.tecie + [n] -%}
{%- elif d == 'alarm_control_panel' and v == 'disarmed' -%}{%- set ns.alarm = true -%}
{%- endif -%}
{%- endfor -%}
{%- set vety = namespace(z=[]) -%}
{%- for zoznam, uvod in [(ns.voda, 'Pozor, vodu hlási '), (ns.tecie, 'Tečie voda, meria to '), (ns.otvorene, 'Otvorené ostalo: '),
    (ns.odomknute, 'Odomknuté ostalo: '), (ns.ine, 'Zapnuté alebo otvorené je ešte: ')] if zoznam -%}
{%- set vety.z = vety.z + [uvod ~ vymenuj(zoznam) ~ '.'] -%}
{%- endfor -%}
{%- if ns.alarm -%}{%- set vety.z = vety.z + ['Alarm nie je zapnutý.'] -%}{%- endif -%}
{{ {'nalez': vety.z | join(' '), 'mlci': '' if not ns.mlci else ('Neozýva sa mi ' ~ ns.mlci[0] ~ ', preto to neviem overiť.'
    if ns.mlci | length == 1 else 'Neozývajú sa mi ' ~ vymenuj(ns.mlci) ~ ', preto ich neviem overiť.')} }}
[%- endmacro %]
[# Jedna užitočná veta po návrate: voda, inak otvorené okno. Dvere a garáž práve niekto použil. #]
[% macro tip() %]
{%- from 'redimo_domov.jinja' import zoznam_slovom, vypnute_dnes -%}
{%- set bez_okien = vypnute_dnes('okna') == 'true' -%}
{%- set ns = namespace(voda=[], tecie=[], okna=[]) -%}
{%- for s in states if s.entity_id not in [[ nehlasit | y ]] and not is_hidden_entity(s.entity_id) -%}
{%- set c = s.attributes.get('device_class') -%}
{%- if s.domain == 'binary_sensor' and s.state == 'on' and c == 'moisture' -%}{%- set ns.voda = ns.voda + [s.name] -%}
{%- elif s.domain == 'binary_sensor' and s.state == 'on' and (c == 'opening' or c == 'window' and not bez_okien) -%}{%- set ns.okna = ns.okna + [s.name] -%}
{%- elif s.domain == 'sensor' and c == 'volume_flow_rate' and s.state | float(0) > 0 -%}{%- set ns.tecie = ns.tecie + [s.name] -%}
{%- endif -%}
{%- endfor -%}
{%- if ns.voda -%}Pozor, vodu hlási {{ zoznam_slovom(ns.voda[:3]) }}.
{%- elif ns.tecie -%}Tečie voda, meria to {{ zoznam_slovom(ns.tecie[:3]) }}.
{%- elif ns.okna -%}Otvorené ostalo: {{ zoznam_slovom(ns.okna[:3]) }}.
{%- endif -%}
[%- endmacro %]
[# Trvá ešte odchod s touto značkou? Značka je čas odchodu. Bez pamäte (premenovaná entita) rozhoduje len prepínač. #]
[% set PREC = "input_boolean.redimo_domov_odchod_prec" %]
[% macro trva(znacka) %]
is_state('[[ PREC ]]', 'on') and state_attr('sensor.redimo_domov_odchod', 'kedy') in [none, [[ znacka ]]]
[%- endmacro %]
[# Svetlá, ktoré pri odchode zhasne: svetlá domu a príchodu okrem tých, čo majú svietiť stále. #]
[% macro svetla_odchodu() %]
{%- from 'redimo_domov.jinja' import svetla_domu -%}
{%- set svetla = (svetla_domu().split(',') | select | list + [[ prichod | y ]]) | unique | reject('in', [[ nechat | y ]]) | list -%}
[%- endmacro %]
[# Vykonalo zariadenie povel, ktorý zhasína, pozastavuje alebo zastavuje? #]
[% macro poslusne() %]
(is_state(komu, ['off', 'standby']) if sluzba.endswith('.turn_off')
   else states(komu) not in ['playing', 'buffering', 'unavailable', 'unknown'])
[%- endmacro %]
[# Povel, správa a hlásenie na pozadí. Chyba zariadenia alebo hlásenia by inak odchod aj príchod nechala napoly: svetlá zhasnuté,
   ale dom si myslí, že je niekto doma. Vstupy sú služba a výrazy pre Home Assistant. Povel, ktorý zhasína alebo zastavuje, nesie
   značku odchodu a platí, len kým odchod trvá. Povel pri príchode ju nemá. #]
[% macro povel(sluzba, komu, odchod="0") %]
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_odchod_povel
  data:
    variables:
      sluzba: [[ sluzba ]]
      komu: "{{ [[ komu ]] }}"
      odchod: "{{ [[ odchod ]] }}"
[% endmacro %]
[% macro napis(text) %]
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_napis
  data:
    variables:
      text: "{{ [[ text ]] }}"
[% endmacro %]
[# Začala sa správa naozaj posielať? Skript, ktorý niekto premenoval alebo má priveľa behov, sa potichu nespustí. Premenná
   zaciatok je čas tesne pred ňou. #]
[% macro odislo() %]
as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) >= zaciatok
[%- endmacro %]
[% macro povedz(text) %]
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_povedz
  data:
    variables:
      text: [[ text ]]
      miestnost: dom
[% endmacro %]
# Modul odchod, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
[% set dovolenka = roly("svetla.dovolenka") | reject("in", nechat) | reject("in", profil.urcene_zariadenia() | dictsort | rejectattr("1", "eq", "bezne") | map(attribute="0") | list) | list if suhlas("svetla_dovolenka") and sleduje else [] %]
[% if dovolenka %]
input_datetime:
[% for k, nazov in [("od", "Cez dovolenku rozsvietiť najskôr od"), ("do", "Cez dovolenku zhasnúť najneskôr do")] %]
  redimo_domov_odchod_svetla_[[ k ]]:
    name: [[ nazov | y ]]
    has_date: false
    has_time: true
[% endfor %]
[% endif %]
input_boolean:
[% if dovolenka %]
  redimo_domov_odchod_svetla:
    name: "Večerné svetlá počas dovolenky"
    icon: mdi:lightbulb-auto
[% endif %]
  redimo_domov_odchod_prec:
    name: "Nikto nie je doma"
    icon: mdi:home-export-outline
[% if sleduje %]
  redimo_domov_odchod_niekto_doma:
    name: "Niekto je doma aj bez telefónu"
    icon: mdi:paw
[% endif %]

# Čo si dom pamätá o poslednom odchode. Prežije reštart. Človek to nenastavuje.
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_odchod
    sensor:
      - name: "Redimo Domov odchod"
        unique_id: redimo_domov_odchod
        icon: mdi:home-clock
        state: "{{ trigger.event.data.get('stav', this.state) }}"
        attributes:
          kedy: "{{ trigger.event.data.get('kedy', this.attributes.get('kedy', 0)) }}"
          prietok: "{{ trigger.event.data.get('prietok', this.attributes.get('prietok', false)) }}"
          nezhasnute: "{{ trigger.event.data.get('nezhasnute', this.attributes.get('nezhasnute', [])) }}"
          hudba: "{{ trigger.event.data.get('hudba', this.attributes.get('hudba', [])) }}"
          caka: "{{ trigger.event.data.get('caka', this.attributes.get('caka', false)) }}"
          odisli: "{{ trigger.event.data.get('odisli', this.attributes.get('odisli', false)) }}"
          navrat: "{{ trigger.event.data.get('navrat', this.attributes.get('navrat', 0)) }}"
          mlci: "{{ trigger.event.data.get('mlci', this.attributes.get('mlci', '')) }}"
          ozval: "{{ trigger.event.data.get('ozval', this.attributes.get('ozval', 0)) }}"
          neposlane: "{{ trigger.event.data.get('neposlane', this.attributes.get('neposlane', '')) }}"
[% if vchody %]
          otazka: "{{ trigger.event.data.get('otazka', this.attributes.get('otazka', 0)) }}"
          pohyb: "{{ trigger.event.data.get('pohyb', this.attributes.get('pohyb', 0)) }}"
  - triggers:
      - trigger: event
        event_type: redimo_domov_odchod_hostia
      - trigger: state
        entity_id: input_boolean.redimo_domov_hostia
        from: "off"
        to: "on"
    sensor:
      - name: "Redimo Domov odchod hostia"
        unique_id: redimo_domov_odchod_hostia
        state: "{{ trigger.event.data.den if trigger.platform == 'event' else '' }}"
[% endif %]
[% if rychlo %]
  # Časy skutočných prechodov prežijú štart. Obnovený stav nie je nové zavretie ani odchod.
  - triggers:
[% for e in vchody + osoby %]
      - trigger: state
        entity_id: [[ e | y ]]
[% endfor %]
    sensor:
      - name: "Redimo Domov odchod vchod"
        unique_id: redimo_domov_odchod_vchod
        state: >-
          {{ trigger.to_state.last_changed.timestamp() if trigger.entity_id in [[ vchody | y ]]
             and trigger.from_state and trigger.from_state.state == 'on' and trigger.to_state and trigger.to_state.state == 'off'
             else this.state }}
        attributes:
          telefony: >-
            {%- set stare = this.attributes.get('telefony', {}) -%}
            {%- set z = namespace(pary=[]) -%}
            {%- set e = trigger.entity_id -%}
            {%- set zo = trigger.from_state.state if trigger.from_state else '' -%}
            {%- set na = trigger.to_state.state if trigger.to_state else '' -%}
            {%- set cas = trigger.to_state.last_changed.timestamp() if trigger.to_state else 0 -%}
            {%- for o in [[ osoby | y ]] -%}
            {%- set par = stare.get(o, {}) if stare is mapping else {} -%}
            {%- set od = par.get('od', 0) | float(0) if par is mapping else 0 -%}
            {%- set d = par.get('dvere', 0) | float(0) if par is mapping else 0 -%}
            {%- if e == o and na != zo and trigger.from_state -%}
            {%- if zo in ['home', 'on'] and na in ['not_home', 'off'] -%}
            {%- set od, d = cas, this.state | float(0) -%}
            {%- elif na not in ['not_home', 'off'] -%}
            {%- set od, d = 0, 0 -%}
            {%- endif -%}
            {%- elif e in [[ vchody | y ]] and zo == 'on' and na == 'off' and 0 <= cas - od <= 600 -%}
            {%- set d = cas -%}
            {%- endif -%}
            {%- set z.pary = z.pary + [(o, {'od': od, 'dvere': d})] -%}
            {%- endfor -%}
            {{ dict(z.pary) }}
[% endif %]
  # Čo pri odchode zhasína skript. Udalosť vie poslať aj aplikácia v telefóne, preto sa zoznam z nijakej neberie: dom si ho
  # spíše sám podľa toho, čo svieti, keď skript prepne dom na prázdny. Keď prepínač zapne človek, dom nič nezhasol.
  - triggers:
      - trigger: state
        entity_id: input_boolean.redimo_domov_odchod_prec
        from: "off"
        to: "on"
    sensor:
      - name: "Redimo Domov odchod zhasnuté"
        unique_id: redimo_domov_odchod_zhasnute
        icon: mdi:lightbulb-off-outline
        state: "{{ now().isoformat() }}"
        attributes:
          svetla: >-
            [[ svetla_odchodu() | trim | indent(12) ]]
            {{ svetla | select('is_state', 'on') | list if is_state('script.redimo_domov_odchod_odchadzame', 'on') else [] }}

script:
  redimo_domov_odchod_odchadzame:
    alias: "Odchádzame"
    description: >-
      Keď ľudia odchádzajú z domu: zhasne svetlá, zastaví hudbu a televízor, povie a napíše, čo ostalo otvorené. Nič
      nezamyká a alarm nezapína. Vráti vetu, ako to dopadlo.
    icon: mdi:home-export-outline
    mode: queued
    max: 3
    variables:
      sam: "{{ automaticky | default(false) | bool(false) }}"
      # Skúška nanečisto: povie, čo by spravil, a skončí skôr, než čokoľvek zmení alebo zapíše.
      skusam: "{{ nanecisto | default(false) | bool(false) }}"
      znacka: "{{ now().timestamp() }}"
      svetla: >-
        [[ svetla_odchodu() | trim | indent(8) ]]
        {{ svetla }}
      # „Dnes nezhasínaj“ platí pre prázdny dom, ktorý spoznal dom sám. Kto povie „odchádzame“, chce zhasnúť.
      zhasnut: >-
        {%- from 'redimo_domov.jinja' import vypnute_dnes -%}
        {{ [] if sam and vypnute_dnes('zhasinanie') == 'true' else svetla | select('is_state', 'on') | list }}
      media: >-
        {%- set ns = namespace(pauza=[], stop=[], vypnut=[], nejde=[]) -%}
        {%- for s in states.media_player if not is_hidden_entity(s.entity_id) -%}
        {%- set f = s.attributes.get('supported_features', 0) | int(0) -%}
        {%- set tv = s.attributes.get('device_class') == 'tv' or s.entity_id in [[ televizory | y ]] -%}
        {%- set hra = s.state in ['playing', 'buffering'] -%}
        {%- if tv and s.state not in ['off', 'standby', 'unavailable', 'unknown'] and f | bitwise_and(256) -%}
        {%- set ns.vypnut = ns.vypnut + [s.entity_id] -%}
        {%- elif hra and f | bitwise_and(1) -%}{%- set ns.pauza = ns.pauza + [s.entity_id] -%}
        {%- elif hra and f | bitwise_and(4096) -%}{%- set ns.stop = ns.stop + [s.entity_id] -%}
        {%- elif hra and f | bitwise_and(256) -%}{%- set ns.vypnut = ns.vypnut + [s.entity_id] -%}
        {%- elif hra -%}{%- set ns.nejde = ns.nejde + [s.entity_id] -%}
        {%- endif -%}
        {%- endfor -%}
        {{ {'pauza': ns.pauza, 'stop': ns.stop, 'vypnut': ns.vypnut, 'nejde': ns.nejde} }}
    sequence:
      - if: "{{ skusam }}"
        then:
          - variables:
              stav_domu: >-
                [[ kontrola() | trim | indent(16) ]]
              vysledok:
                ok: true
                veta: >-
                  {%- from 'redimo_domov.jinja' import pocet_slovom, zoznam_slovom -%}
                  {%- set v = [] -%}
                  {%- if zhasnut -%}{%- set v = v + ['zhasla ' ~ pocet_slovom(zhasnut | length, 'svetlo', 'svetlá', 'svetiel')] -%}{%- endif -%}
                  {%- if media.pauza + media.stop + media.vypnut -%}{%- set v = v + ['zastavila prehrávanie'] -%}{%- endif -%}
                  {%- if stav_domu.nalez -%}{%- set v = v + ['napísala, čo ostalo otvorené'] -%}{%- endif -%}
                  {{- 'Pri odchode by som ' ~ (zoznam_slovom(v) if v else 'nič nezhasínala ani nezastavovala') ~ '.'
                      ~ (' ' ~ stav_domu.nalez if stav_domu.nalez else '') ~ (' ' ~ stav_domu.mlci if stav_domu.mlci else '')
                      ~ ' Nič nezamknem a alarm nezapnem.' -}}
          - stop: "Len skúška nanečisto."
            response_variable: vysledok
      - condition: template
        value_template: >-
          {% from 'redimo_domov.jinja' import poplach_svetiel %}
          {{ not sam or (not poplach_svetiel(true)
[% if vchody %]
             and not [[ navsteva() | indent(13) ]]
             and [[ osoby | y ]] | reject('is_state', ['not_home', 'off']) | list | length == 0
[% endif %]
          ) }}
      # Najprv si dom zapíše, že je prázdny, až potom zhasína. Kto sa vráti, tým povely, ktoré ešte bežia, zruší.
      - event: redimo_domov_odchod
        event_data:
          stav: "{{ 'prec_sam' if sam else 'prec_povel' }}"
          kedy: "{{ znacka }}"
          nezhasnute: "{{ zhasnut }}"
          hudba: "{{ media.pauza }}"
          caka: false
[% if vchody %]
          otazka: 0
[% endif %]
          odisli: false
          navrat: 0
          neposlane: ""
      - action: input_boolean.turn_on
        continue_on_error: true
        target:
          entity_id: input_boolean.redimo_domov_odchod_prec
      - wait_template: "{{ [[ trva("znacka") ]] }}"
        timeout: 2
        continue_on_timeout: true
      # Každé zariadenie zvlášť. Prehrávač, ktorý povel nepozná, by inak nechal hrať aj všetky ostatné.
[% for sluzba, komu in [("homeassistant.turn_off", "zhasnut"), ("media_player.media_pause", "media.pauza"),
                        ("media_player.media_stop", "media.stop"), ("media_player.turn_off", "media.vypnut")] %]
      - repeat:
          for_each: "{{ [[ komu ]] }}"
          sequence:
            [[ povel(sluzba, "repeat.item", "znacka") | trim | indent(12) ]]
[% endfor %]
      - wait_template: >-
          {{ not ([[ trva("znacka") ]]) or (zhasnut | reject('is_state', 'off') | list | length == 0
             and (media.pauza + media.stop + media.vypnut) | select('is_state', ['playing', 'buffering']) | list | length == 0) }}
        timeout: 8
        continue_on_timeout: true
      - if: "{{ not ([[ trva("znacka") ]]) }}"
        then:
          - variables:
              vysledok: {ok: false, veta: "Odchod som nedokončila, medzitým je zase niekto doma."}
          - stop: "Niekto sa vrátil."
            response_variable: vysledok
      - variables:
          stav_domu: >-
            [[ kontrola() | trim | indent(12) ]]
          dnes: "{{ now().strftime('%Y-%m-%d') }}"
          # Snímač, ktorý sa neozýva, do telefónu píše raz za deň.
          mlci_novy: "{{ stav_domu.mlci != '' and state_attr('sensor.redimo_domov_odchod', 'mlci') != dnes }}"
          nezhaslo: >-
            {%- set ns = namespace(svieti=[], mlci=[]) -%}
            {%- for e in svetla -%}
            {%- set meno = state_attr(e, 'friendly_name') or e -%}
            {%- if e in zhasnut and is_state(e, 'on') -%}{%- set ns.svieti = ns.svieti + [meno] -%}
            {%- elif not is_state(e, ['on', 'off']) -%}{%- set ns.mlci = ns.mlci + [meno] -%}{%- endif -%}
            {%- endfor -%}
            {{ (['Nezhaslo: ' ~ ns.svieti[:8] | join(', ') ~ '.' if ns.svieti else '',
                 'Zhasnutie neviem overiť: ' ~ ns.mlci[:8] | join(', ') ~ '.' if ns.mlci else ''] | select | join(' ')) }}
          nalezy: "{{ [nezhaslo, stav_domu.nalez, stav_domu.mlci if mlci_novy else ''] | select | join(' ') }}"
          sprava: "{{ ('Dom je prázdny. ' if sam else 'Pri odchode: ') ~ nalezy if nalezy else '' }}"
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ sprava != '' }}"
        then:
          [[ napis("sprava") | trim | indent(10) ]]
      # Správu, ktorá neodišla, a svetlá, ktoré nezhasli, skúša ďalej automatizácia, čo beží každú minútu.
      - event: redimo_domov_odchod
        event_data:
          neposlane: "{{ '' if [[ odislo() ]] else sprava }}"
          # Svetlo, ktoré už zhaslo a človek si ho hneď zase zapol, sem nepatrí.
          nezhasnute: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for e in zhasnut if not is_state(e, ['on', 'off']) or (is_state(e, 'on')
                and states[e].last_changed.timestamp() <= znacka) -%}{%- set ns.z = ns.z + [e] -%}{%- endfor -%}
            {{ ns.z }}
          mlci: "{{ dnes if mlci_novy else state_attr('sensor.redimo_domov_odchod', 'mlci') or '' }}"
      - variables:
          vysledok:
            ok: >-
              {{ zhasnut | reject('is_state', 'off') | list | length == 0
                 and (media.pauza + media.stop + media.vypnut + media.nejde) | select('is_state', ['playing', 'buffering']) | list | length == 0 }}
            veta: >-
              {%- from 'redimo_domov.jinja' import pocet_slovom -%}
              {%- set svieti = zhasnut | select('is_state', 'on') | list | length -%}
              {%- set ciele = media.pauza + media.stop + media.vypnut + media.nejde -%}
              {%- set hra = ciele | select('is_state', ['playing', 'buffering']) | list | length -%}
              {%- set zhasla = zhasnut | length > 0 and not svieti and zhasnut | reject('is_state', 'off') | list | length == 0 -%}
              {%- set stichla = ciele | length > 0 and not hra -%}
              {%- set mrtve = svetla | reject('is_state', ['on', 'off']) | list | length -%}
              {{- [[ ("Dobre, majte sa." if vykanie else "Dobre, maj sa.") | y ]] -}}
              {%- if zhasla and stichla %} Zhasla som svetlá a zastavila prehrávanie.
              {%- elif zhasla %} Zhasla som svetlá.
              {%- elif stichla %} Zastavila som prehrávanie.
              {%- endif -%}
              {%- if svieti %} Nepodarilo sa mi zhasnúť {{ pocet_slovom(svieti, 'svetlo', 'svetlá', 'svetiel') }}.{% endif -%}
              {%- if hra %} Prehrávanie sa mi nepodarilo zastaviť.{% endif -%}
              {%- if mrtve %} {{ pocet_slovom(mrtve, 'svetlo', 'svetlá', 'svetiel') | capitalize }}
              {{- ' neodpovedajú' if 2 <= mrtve <= 4 else ' neodpovedá' }}, o {{ 'ňom' if mrtve == 1 else 'nich' }} neviem.
              {%- endif -%}
              {{- ' ' ~ stav_domu.nalez if stav_domu.nalez -}}
              {{- ' ' ~ stav_domu.mlci if stav_domu.mlci -}}
      - stop: "Hotovo."
        response_variable: vysledok

  # Jedno zariadenie, pri príchode všetky svetlá naraz. Kto sa vie len pozastaviť, ostane pozastavený.
  redimo_domov_odchod_povel:
    alias: "Redimo Domov: povel pri odchode a príchode"
    mode: parallel
    max: 200
    variables:
      vrat: >-
        {{ {'homeassistant.turn_off': 'homeassistant.turn_on', 'media_player.turn_off': 'media_player.turn_on',
            'media_player.media_pause': 'media_player.media_play',
            'media_player.media_stop': 'media_player.media_play'}.get(sluzba, '') }}
    sequence:
      # Práve môže znieť poplach, aj dlhý. Prehrávač sa zastaví až po ňom.
      - if: "{{ odchod > 0 and sluzba.startswith('media_player.') }}"
        then:
          - wait_template: "{{ not is_state('script.redimo_domov_povedz', 'on') }}"
            timeout: 900
            continue_on_timeout: false
      - condition: template
        value_template: >-
          {{ odchod == 0 or ([[ trva("odchod") ]]
[% if vchody %]
             and (not is_state('sensor.redimo_domov_odchod', 'prec_sam') or not [[ navsteva() | indent(13) ]])
[% endif %]
          ) }}
      # Rozsvietiť pri príchode smie dom aj počas poplachu dymu alebo vody, zastaví ho len plyn. Zhasínať pri poplachu nebude.
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_svetiel, poplach_prehravaca %}{{ not (poplach_prehravaca() if sluzba.startswith('media_player.') else poplach_svetiel(sluzba == 'homeassistant.turn_on')) }}"
      - action: "{{ sluzba }}"
        target:
          entity_id: "{{ komu }}"
      - condition: template
        value_template: "{{ odchod > 0 and vrat != '' }}"
      # Zariadenie môže poslúchnuť až o niekoľko sekúnd. Čo zhaslo alebo stíchlo až po návrate, sa hneď zase zapne.
      - wait_template: >-
          {{ [[ poslusne() | trim | indent(10) ]] }}
        timeout: 15
        continue_on_timeout: true
      - condition: template
        value_template: >-
          {{ is_state('[[ PREC ]]', 'off') and [[ poslusne() | trim | indent(10) ]]
             and states[komu].last_changed >= states['[[ PREC ]]'].last_changed }}
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_svetiel, poplach_prehravaca %}{{ not (poplach_prehravaca() if sluzba.startswith('media_player.') else poplach_svetiel(vrat == 'homeassistant.turn_on')) }}"
      - action: "{{ vrat }}"
        target:
          entity_id: "{{ komu }}"

  redimo_domov_odchod_prisli:
    alias: "Prišli sme"
    description: >-
      Keď sa niekto vrátil domov alebo je doma, hoci dom si myslí, že nikto: potme rozsvieti pri príchode a zruší režim
      prázdneho domu. Vráti krátke privítanie.
    icon: mdi:home-import-outline
    mode: queued
    max: 3
    variables:
      rozsvietit: >-
        {{ [[ prichod | y ]] | select('is_state', 'off') | list
           if state_attr('sun.sun', 'elevation') | float(-90) < 4 else [] }}
    sequence:
      # Najprv koniec odchodu, inak by povely, ktoré ešte bežia, zhasli dom, do ktorého sa práve niekto vrátil.
      - action: input_boolean.turn_off
        continue_on_error: true
        target:
          entity_id: input_boolean.redimo_domov_odchod_prec
      - event: redimo_domov_odchod
        event_data:
          stav: "doma"
          caka: false
[% if vchody %]
          otazka: 0
[% endif %]
          odisli: false
          navrat: "{{ now().timestamp() if is_state('input_boolean.redimo_domov_dovolenka', 'on') else 0 }}"
      - if: "{{ rozsvietit | length > 0 }}"
        then:
          [[ povel("homeassistant.turn_on", "rozsvietit") | trim | indent(10) ]]
      - if: "{{ rozsvietit | length > 0 }}"
        then:
          - wait_template: "{{ rozsvietit | reject('is_state', 'on') | list | length == 0 }}"
            timeout: 5
            continue_on_timeout: true
      - variables:
          tip: >-
            [[ tip() | trim | indent(12) ]]
      - variables:
          vysledok:
            ok: "{{ rozsvietit | reject('is_state', 'on') | list | length == 0 }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import je_noc, pocet_slovom -%}
              {%- set tma = rozsvietit | reject('is_state', 'on') | list | length -%}
              {{- [[ ("Vitajte doma." if vykanie else "Vitaj doma.") | y ]] -}}
              {%- if tma %} Nepodarilo sa mi rozsvietiť {{ pocet_slovom(tma, 'svetlo', 'svetlá', 'svetiel') }}.{% endif -%}
              {{- ' ' ~ tip if tip and not je_noc() -}}
      - stop: "Hotovo."
        response_variable: vysledok

  # Skúška nanečisto (redimo_domov_nanecisto). Odpovedá ten istý skript, ktorý pri odchode zhasína, len skončí pred prvou zmenou.
  redimo_domov_odchod_nanecisto:
    alias: "Redimo Domov: odchod nanečisto"
    mode: parallel
    max: 5
    sequence:
      - if: "{{ kedy != 'odchod' }}"
        then:
          - variables:
              vysledok: {veta: ""}
          - stop: "Netýka sa odchodu."
            response_variable: vysledok
      - action: script.redimo_domov_odchod_odchadzame
        data:
          nanecisto: true
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok

automation:
[% if dovolenka %]
  - id: redimo_domov_odchod_dovolenka_svetla
    alias: "Odchod: večerné svetlá na dovolenke"
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_odchod_svetla', 'on') and is_state('input_boolean.redimo_domov_dovolenka', 'on') }}"
    actions:
      - variables:
          okno: >-
            {%- set a = states('input_datetime.redimo_domov_odchod_svetla_od') -%}
            {%- set b = states('input_datetime.redimo_domov_odchod_svetla_do') -%}
            {%- if a[2:3] == ':' and b[2:3] == ':' -%}
            {%- set od = a[:2] | int * 60 + a[3:5] | int -%}
            {%- set do = b[:2] | int * 60 + b[3:5] | int -%}
            {%- set dlzka = [60, (do - od - 10) // 3] | min -%}
            {%- if dlzka > 0 -%}
            {%- set den = now().date().toordinal() -%}
            {%- set zac = od + (den * 37) % (dlzka + 1) -%}
            {%- set kon = do - 4 - (den * 23) % (dlzka + 1) -%}
            {%- set t = now().hour * 60 + now().minute -%}
            {{ 'on' if zac <= t < zac + 5 else 'off' if kon <= t < kon + 5 else '' }}
            {%- endif -%}
            {%- endif -%}
      - condition: template
        value_template: "{{ okno in ['on', 'off'] }}"
      - repeat:
          for_each: [[ dovolenka | y ]]
          sequence:
            - condition: template
              value_template: >-
                {%- from 'redimo_domov.jinja' import niekto_doma, poplach_svetiel, hostia -%}
                {%- set doma -%}
                [[ dokaz(600) | trim | indent(16) ]]
                {%- endset -%}
                {{ is_state('[[ PREC ]]', 'on') and is_state('input_boolean.redimo_domov_odchod_niekto_doma', 'off')
                   and is_state('input_boolean.redimo_domov_dovolenka', 'on') and is_state('input_boolean.redimo_domov_odchod_svetla', 'on')
                   [% if vchody %]and not [[ navsteva() | indent(19) ]][% endif %]
                   and not niekto_doma() and not hostia() and doma | trim != 'True' and not poplach_svetiel()
                   and is_state(repeat.item, 'off' if okno == 'on' else 'on') }}
            - action: "light.turn_{{ okno }}"
              continue_on_error: true
              target:
                entity_id: "{{ repeat.item }}"
[% endif %]

[% if sleduje %]
[% if rychlo %]
  - id: redimo_domov_odchod_pohyb
    alias: "Odchod: posledný pohyb v dome"
    triggers:
      - trigger: template
        value_template: >-
          [[ pohyb() | trim | indent(10) ]]
      - trigger: template
        value_template: >-
          {%- set aktivny -%}
          [[ pohyb() | trim | indent(10) ]]
          {%- endset -%}
          {{ aktivny | trim != 'True' }}
    actions:
      - event: redimo_domov_odchod
        event_data:
          pohyb: "{{ now().timestamp() }}"
[% endif %]
[% if vchody %]
  - id: redimo_domov_odchod_telefon
    alias: "Odchod: návrat člena ruší otázku predošlého odchodu"
    triggers:
      - trigger: state
        entity_id: [[ osoby | y ]]
        to: ["home", "on"]
      - trigger: state
        entity_id: [[ osoby | y ]]
        from: ["home", "on"]
        to: ["not_home", "off"]
    conditions:
      - "{{ is_state('[[ PREC ]]', 'off') }}"
    actions:
      - event: redimo_domov_odchod
        event_data: {otazka: 0, caka: true}

  - id: redimo_domov_odchod_odpoved
    alias: "Odchod: správca potvrdil prázdny dom"
    mode: single
    triggers:
      - trigger: event
        event_type: mobile_app_notification_action
    conditions:
      - >-
        {%- set cislo = state_attr('sensor.redimo_domov_odchod', 'otazka') | int(0) -%}
        {{ cislo > 0 and trigger.event.data.get('action') == 'REDIMO_DOMOV_ODCHOD_' ~ cislo
           and state_attr('sensor.redimo_domov_odchod', 'caka') == true
           and is_state('[[ PREC ]]', 'off') and is_state('input_boolean.redimo_domov_odchod_niekto_doma', 'off') }}
      - >-
        {%- set ucet = trigger.event.context.user_id if trigger.event.context is defined else none -%}
        {%- set spravca = namespace(ok=false) -%}
        {%- for s in states.person if ucet and s.attributes.get('user_id') == ucet -%}
        {%- if ([s.entity_id] + (s.attributes.get('device_trackers') or []) | list)
            | select('in', [[ spravcovia | map(attribute="pritomnost") | select | list | y ]]) | list -%}
        {%- set spravca.ok = true -%}
        {%- endif -%}
        {%- endfor -%}
        {{ spravca.ok }}
      - >-
        [[ prazdny(0) | trim | indent(8) ]]
      - >-
        {% from 'redimo_domov.jinja' import poplach_svetiel %}
        {{ not poplach_svetiel(true) and [[ navsteva() | indent(8) ]] }}
    actions:
      - action: script.redimo_domov_odchod_odchadzame
[% endif %]
  - id: redimo_domov_odchod_prazdny_dom
    alias: "Odchod: keď je dom prázdny"
    description: >-
      Po desiatich minútach bez telefónov a hodine bez pohybu to povie v dome a dve minúty počká. Keď sa nikto neozve,
      urobí to isté ako „odchádzame“. Zapnutý televízor znamená, že doma niekto je.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_odchod_prec', 'off') }}"
      - "{{ is_state('input_boolean.redimo_domov_odchod_niekto_doma', 'off') }}"
      # Raz za prázdny dom: znova až po tom, čo bol niektorý telefón doma.
      - "{{ state_attr('sensor.redimo_domov_odchod', 'caka') | default(false, true) | bool(false) }}"
      - >-
[% if rychlo %]
        {%- set rychly -%}
        [[ rychly() | trim | indent(8) ]]
        {%- endset -%}
        {%- set vonku -%}
        [[ prazdny(600) | trim | indent(8) ]]
        {%- endset -%}
        {{ vonku | trim == 'True' or (rychly | trim == 'True'
           and [[ osoby | y ]] | reject('is_state', ['not_home', 'off']) | list | length == 0) }}
[% else %]
        [[ prazdny(600) | trim | indent(8) ]]
[% endif %]
      - >-
        {% from 'redimo_domov.jinja' import poplach_svetiel %}
        {{ not poplach_svetiel(true) }}
      # Kto sa ozval po ohlásení, je doma. Hodinu sa ho dom už nepýta.
      - "{{ now().timestamp() - state_attr('sensor.redimo_domov_odchod', 'ozval') | float(0) >= 3600 }}"
    actions:
      - variables:
          zaciatok: "{{ now().timestamp() }}"
[% if vchody %]
      - if: >-
          {{ [[ navsteva() | indent(10) ]] }}
        then:
          - condition: template
            value_template: "{{ not state_attr('sensor.redimo_domov_odchod', 'otazka') }}"
          - variables:
              cislo: "{{ (zaciatok * 1000000) | int }}"
          - event: redimo_domov_odchod
            event_data:
              otazka: "{{ cislo }}"
          - action: script.redimo_domov_napis
            data:
              osoby: [[ spravcovia | map(attribute="id") | list | y ]]
              sukromne: true
              potichu: true
              text: "Doma možno zostali hostia. Ak je dom prázdny, mám zhasnúť a zastaviť prehrávanie?"
              tlacidla: "{{ [{'action': 'REDIMO_DOMOV_ODCHOD_' ~ cislo, 'title': 'Áno, dom je prázdny'}] }}"
          - stop: "O odchode rozhodne správca."
[% endif %]
[% if rychlo %]
      - if: >-
          [[ rychly() | trim | indent(10) ]]
        then:
          - condition: template
            value_template: >-
              {%- set doma -%}
              [[ dokaz(0) | trim | indent(14) ]]
              {%- endset -%}
              {{ doma | trim != 'True' }}
          - action: script.redimo_domov_odchod_odchadzame
            data:
              automaticky: true
          - stop: "Odchod podľa telefónov a dverí."
[% endif %]
      - condition: template
        value_template: >-
          {%- set doma -%}
          [[ dokaz(3600) | trim | indent(10) ]]
          {%- endset -%}
          {{ doma | trim != 'True' }}
[% if rychlo %]
      # Výpadok snímača nesmie skrátiť hodinu od posledného pohybu.
      - condition: template
        value_template: "{{ zaciatok - state_attr('sensor.redimo_domov_odchod', 'pohyb') | float(0) >= 3600 }}"
[% endif %]
[% if hovori %]
      # Dieťa bez telefónu môže doma ticho čítať.
      [[ povedz(("Vyzerá to, že doma nikto nie je. O dve minúty zhasnem a zastavím hudbu. " ~
                 ("Ak ste doma, ozvite sa mi alebo sa pohnite." if vykanie else "Ak si doma, ozvi sa mi alebo sa pohni.")) | y)
         | trim | indent(6) ]]
      # Dve minúty plynú, až keď to dopovie.
      - wait_template: "{{ not is_state('script.redimo_domov_povedz', 'on') }}"
        timeout: 90
        continue_on_timeout: true
[% endif %]
      - wait_template: >-
          [[ ozval_sa() | trim | indent(10) ]]
        timeout:
          minutes: 2
        continue_on_timeout: true
      - if: "{{ wait.completed }}"
        then:
          - if: >-
              [[ prazdny(0) | trim | indent(14) ]]
            then:
              - event: redimo_domov_odchod
                event_data:
                  ozval: "{{ now().timestamp() }}"
          - stop: "Niekto je doma."
      - action: script.redimo_domov_odchod_odchadzame
        data:
          automaticky: true

  - id: redimo_domov_odchod_navrat
    alias: "Odchod: návrat domov"
    description: "Keď sa vráti prvý človek, rozsvieti a cez deň privíta, ak je čo povedať."
    mode: restart
    triggers:
      - trigger: state
        id: telefon
        entity_id: [[ (osoby + hostia) | y ]]
        to: ["home", "on"]
      - trigger: time_pattern
        id: minuta
        minutes: "/1"
    conditions:
      # Pohyb pri príchode býva skôr než telefón a odchod vtedy už zrušil. Rozsvietiť treba aj tak.
      - >-
        {{ is_state('input_boolean.redimo_domov_odchod_prec', 'on')
           or (trigger.id == 'telefon' and is_state('sensor.redimo_domov_odchod', 'pohyb')
               and (now() - states['sensor.redimo_domov_odchod'].last_changed).total_seconds() < 900) }}
      # Po povele „odchádzame“ môžu byť telefóny ešte doma, preto sa čaká na ich skutočný príchod.
      - >-
        {%- set stav = states('sensor.redimo_domov_odchod') -%}
        {%- set odisli = state_attr('sensor.redimo_domov_odchod', 'odisli') | default(false, true) | bool(false) -%}
        {%- if trigger.id == 'minuta' -%}
        {{ (stav == 'prec_sam' or odisli) and [[ (osoby + hostia) | y ]] | select('is_state', ['home', 'on']) | list | length > 0 }}
        {%- else -%}
        {{ stav != 'prec_povel' or odisli or trigger.from_state.state not in ['unknown', 'unavailable'] }}
        {%- endif -%}
    actions:
      - action: script.redimo_domov_odchod_prisli
      # V noci sa len rozsvieti.
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import je_noc %}{{ je_noc() != 'true' }}"
      - variables:
          snimace: >-
            [[ snimace() | trim | indent(12) ]]
            {{ ns.z }}
      # Telefón býva „doma“ skôr, než človek vojde. Privíta až pri pohybe, bez snímača po minúte.
      - if: "{{ snimace | length > 0 }}"
        then:
          - wait_template: "{{ snimace | select('is_state', 'on') | list | length > 0 }}"
            timeout:
              minutes: 10
            continue_on_timeout: false
        else:
          - delay:
              minutes: 1
      - variables:
          tip: >-
            [[ tip() | trim | indent(12) ]]
      - condition: template
        value_template: >-
          {% from 'redimo_domov.jinja' import je_noc %}{{ tip != '' and je_noc() != 'true'
             and is_state('input_boolean.redimo_domov_odchod_prec', 'off') }}
      - action: script.redimo_domov_povedz
        data:
          text: >-
            {{ [[ ("Vitajte doma." if vykanie else "Vitaj doma.") | y ]] ~ ' ' ~ tip }}
          miestnost: dom

  - id: redimo_domov_odchod_omyl
    alias: "Odchod: niekto je predsa doma"
    description: >-
      Po samočinnom odchode: pohyb alebo televízor znamenajú, že telefón sa mýlil. Do minúty vráti, čo vypla.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: template
        id: dokaz
        value_template: >-
          [[ dokaz(0) | trim | indent(10) ]]
      - trigger: time_pattern
        id: minuta
        minutes: "/1"
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_odchod_prec', 'on') }}"
      - "{{ is_state('sensor.redimo_domov_odchod', 'prec_sam') }}"
      - >-
        [[ dokaz(0) | trim | indent(8) ]]
    actions:
      - variables:
          # Po hodine už svetlá ani hudbu nevracia, len prestane šetriť.
          cerstve: "{{ now().timestamp() - state_attr('sensor.redimo_domov_odchod', 'kedy') | float(0) < 3600 }}"
      # Najprv koniec odchodu, až potom sa zisťuje, čo zhaslo. Čo zhasne ešte neskôr, vráti samotný povel.
      - action: input_boolean.turn_off
        continue_on_error: true
        target:
          entity_id: input_boolean.redimo_domov_odchod_prec
      - event: redimo_domov_odchod
        event_data:
          # Po hodine je to skôr návrat než omyl; na telefón ešte štvrť hodiny čaká.
          stav: "{{ 'doma' if cerstve else 'pohyb' }}"
          caka: false
[% if vchody %]
          otazka: 0
[% endif %]
      - variables:
          # Len svetlá, ktoré zhasol dom. Čo pred odchodom nesvietilo, ostane zhasnuté.
          svetla: >-
            {{ (state_attr('sensor.redimo_domov_odchod_zhasnute', 'svetla') or []) | select('is_state', 'off') | list
               if cerstve else [] }}
          hudba: >-
            {{ (state_attr('sensor.redimo_domov_odchod', 'hudba') or []) | select('is_state', 'paused') | list
               if cerstve else [] }}
      - if: "{{ svetla | length > 0 }}"
        then:
          [[ povel("homeassistant.turn_on", "svetla") | trim | indent(10) ]]
      - repeat:
          for_each: "{{ hudba }}"
          sequence:
            [[ povel("media_player.media_play", "repeat.item") | trim | indent(12) ]]

[% endif %]
  - id: redimo_domov_odchod_minuta
    alias: "Odchod: pamäť a ponuka vypnúť dovolenku"
    description: "Po hodine doma raz ponúkne vypnúť zabudnutú dovolenku."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    variables:
      prec: "{{ is_state('input_boolean.redimo_domov_odchod_prec', 'on') }}"
      stav: "{{ states('sensor.redimo_domov_odchod') }}"
      navrat: "{{ state_attr('sensor.redimo_domov_odchod', 'navrat') | float(0) }}"
      neposlane: "{{ state_attr('sensor.redimo_domov_odchod', 'neposlane') or '' }}"
      kedy: "{{ state_attr('sensor.redimo_domov_odchod', 'kedy') | float(0) }}"
      # Len svetlá domu, pamäť vie zapísať aj telefón člena, ktorý iné ovládať nesmie.
      nezhasnute: >-
        {%- from 'redimo_domov.jinja' import svetla_domu -%}
        {{ (state_attr('sensor.redimo_domov_odchod', 'nezhasnute') or [])
           | select('in', svetla_domu().split(',') + [[ prichod | y ]]) | list }}
    actions:
      - variables:
          voda: >-
            {%- set ns = namespace(tecie=false, mlci=false) -%}
            {%- for s in states.sensor if s.attributes.get('device_class') == 'volume_flow_rate'
                and s.entity_id not in [[ nehlasit | y ]] and not is_hidden_entity(s.entity_id) -%}
            {%- set ns.tecie = ns.tecie or s.state | float(0) > 0 -%}
            {%- set ns.mlci = ns.mlci or s.state | float(none) is none -%}
            {%- endfor -%}
            {{ {'tecie': ns.tecie, 'mlci': ns.mlci} }}
          pisala: "{{ state_attr('sensor.redimo_domov_odchod', 'prietok') == true }}"
      - if: "{{ prec and voda.tecie and not pisala }}"
        then:
          - variables:
              zaciatok: "{{ now().timestamp() }}"
              vyzva: "V prázdnom dome tečie voda. Skontrolujte, prosím, kohútiky a prívod vody."
          [[ napis("vyzva") | trim | indent(10) ]]
          - if: "{{ [[ odislo() ]] }}"
            then:
              - event: redimo_domov_odchod
                event_data: {prietok: true}
      - if: "{{ pisala and (not prec or (not voda.tecie and not voda.mlci)) }}"
        then:
          - event: redimo_domov_odchod
            event_data: {prietok: false}
      # Povel zhasnúť zanikol s reštartom Home Assistanta alebo ho svetlo nevykonalo. Čo raz zhaslo, zo zoznamu vypadne: keď si
      # to potom niekto rozsvieti, ostane svietiť. Po návrate už nezhasne nič.
      - if: >-
          {{ prec and stav in ['prec_sam', 'prec_povel'] and kedy > 0 and nezhasnute | length > 0
             and not is_state('script.redimo_domov_odchod_odchadzame', 'on') }}
        then:
          - repeat:
              for_each: "{{ nezhasnute | select('is_state', 'on') | list }}"
              sequence:
                [[ povel("homeassistant.turn_off", "repeat.item", "kedy") | trim | indent(16) ]]
          - event: redimo_domov_odchod
            event_data:
              nezhasnute: "{{ nezhasnute | reject('is_state', 'off') | list }}"
      # Správa o odchode, ktorá sa nezačala posielať. Po návrate už nemá zmysel.
      - if: "{{ neposlane != '' }}"
        then:
          - variables:
              zaciatok: "{{ now().timestamp() }}"
          - if: "{{ prec }}"
            then:
              [[ napis("neposlane") | trim | indent(14) ]]
          - event: redimo_domov_odchod
            event_data:
              neposlane: "{{ neposlane if prec and not [[ odislo() ]] else '' }}"
      # Prepínač vypol človek v aplikácii.
      - if: "{{ not prec and stav in ['prec_sam', 'prec_povel'] }}"
        then:
          - event: redimo_domov_odchod
            event_data:
              stav: "doma"
[% if sleduje %]
      - if: >-
          {{ not prec and not state_attr('sensor.redimo_domov_odchod', 'caka') | default(false, true) | bool(false)
             and [[ (osoby + hostia) | y ]] | select('is_state', ['home', 'on']) | list | length > 0 }}
        then:
          - event: redimo_domov_odchod
            event_data:
              caka: true
      - variables:
          vonku: >-
            [[ prazdny(0) | trim | indent(12) ]]
      - if: >-
          {{ prec and stav == 'prec_povel' and vonku
             and not state_attr('sensor.redimo_domov_odchod', 'odisli') | default(false, true) | bool(false) }}
        then:
          - event: redimo_domov_odchod
            event_data:
              odisli: true
      # Odišiel len ten, kto to povedal. Dom ostatných nešetrí celý deň.
      - if: >-
          {{ prec and stav == 'prec_povel' and not vonku
             and not state_attr('sensor.redimo_domov_odchod', 'odisli') | default(false, true) | bool(false)
             and now().timestamp() - state_attr('sensor.redimo_domov_odchod', 'kedy') | float(0) >= 1800
             and [[ (osoby + hostia) | y ]] | select('is_state', ['home', 'on']) | list | length > 0 }}
        then:
          - action: input_boolean.turn_off
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_odchod_prec
          - event: redimo_domov_odchod
            event_data:
              stav: "doma"
[% endif %]
      - if: "{{ navrat > 0 and not is_state('input_boolean.redimo_domov_dovolenka', 'on') }}"
        then:
          - event: redimo_domov_odchod
            event_data:
              navrat: 0
      - condition: template
        value_template: >-
          {% from 'redimo_domov.jinja' import je_noc %}{{ navrat > 0 and now().timestamp() - navrat >= 3600 and not prec
             and is_state('input_boolean.redimo_domov_dovolenka', 'on') and je_noc() != 'true' }}
      [[ povedz(("Dovolenka je stále zapnutá. " ~ ("Ak ste už doma, povedzte" if vykanie else "Ak si už doma, povedz")
                 ~ ": vypni dovolenku.") | y) | trim | indent(6) ]]
      - event: redimo_domov_odchod
        event_data:
          navrat: 0

intent_script:
  RedimoDomovOdchodOdchadzame:
    action:
      - action: script.redimo_domov_odchod_odchadzame
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Odchod sa mi nepodaril. Svetlá a okná si radšej pozrite.' }}"
  RedimoDomovOdchodPrisli:
    action:
      - action: script.redimo_domov_odchod_prisli
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Príchod sa mi nepodarilo nastaviť.' }}"
