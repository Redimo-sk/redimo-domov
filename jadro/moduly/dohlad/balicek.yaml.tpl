[# Snímače nebezpečenstva, okná a garážové brány si modul nájde až v Home Assistante podľa druhu (device_class).
   Profil hovorí len to, čo sa z druhu nezistí.

   Čo si modul pamätá v sensor.redimo_domov_dohlad (prežije reštart):
     poplachy   snímač → druh, miesto, odkedy, kedy naposledy zaznelo a kedy sa písalo
     skoncene   poplach, ktorý už skončil a o ktorom ešte neprišla správa → druh, miesto, od, do (None: snímač mlčí);
                najviac 20, ďalšie len počtom pod kľúčom navyse
     viem       snímač → začiatok poplachu, ktorý človek stíšil; zapisuje len „viem o tom“, preto ho beh nič neprepíše
     veci       dôležitá vec → odkedy trvá, či je napísaná (p) a povedaná (h)
     videne     snímač, ktorý je nedostupný → odkedy a či predtým niečo poslal
     hodnoty    teplomer a vlhkomer, ktorý sa vyše dňa nepohol → hodnota a odkedy
     nahlasene  nálezy údržby, o ktorých už správa išla, a udrzba_den
     noc        začiatok noci, na ktorú sa už skontrolovalo, čo ostalo otvorené
     baterie    batéria pod 60 % → [deň prvého záznamu, hodnota vtedy, deň poslednej zmeny, hodnota vtedy, koľkokrát vyskočila],
                dni sú od roku 1970, zapisuje sa raz denne (baterie_den), zabudne sa, až keď batéria z dohľadu zmizne
     vypadky    zariadenie, ktoré tento týždeň zmizlo → [odkedy chýba alebo 0, koľkokrát, koľko sekúnd spolu]; tyzden je začiatok
                týždňa, start posledný štart Home Assistanta
     voda       vodomer → posledná hodnota, kedy naposledy pribudla, odkedy tečie a pri ktorom tečení išla správa (záporné, keď sa
                tlačidlo pod ňou už použilo)
     elektrina  stav elektromera o polnoci, spotreba poslednej noci, posledných 14 nocí a správa, ktorá čaká na ráno
   Čo je v poriadku, si nepamätá. Pri stovkách zariadení by inak pamäť narástla nad to, čo Home Assistant uloží. #]
[% set uzaver = rola("voda.uzaver") %]
[% set zatvara = uzaver is not none and profil.citlive_povolene("ventily") %]
[% set mraznicky = roly("chladenie.mraznicka") %]
[% set chladnicky = roly("chladenie.chladnicka") %]
[% set vynechat = roly("dom.nehlasit") + roly("pocasie.dazd") %]
[# Poplach zaznie všade, kde je čím hovoriť. Ostatné správy len v izbách, ktoré majú hlásenia zapnuté. #]
[% set vie_hovorit = profil.miestnosti | selectattr("satelit") | list + profil.miestnosti | selectattr("reproduktor") | list %]
[% set ns = namespace(hovori=false) %]
[% for m in profil.miestnosti if m.hlasenia and (m.satelit or m.reproduktor) %]
[% set ns.hovori = true %]
[% endfor %]
[% set tyka = profil.asistentka.oslovovanie == "tykanie" %]
[% set oblasti = namespace(id={}) %]
[% for m in profil.miestnosti if m.oblast_ha %]
[% set _ = oblasti.id.update({m.oblast_ha: m.id}) %]
[% endfor %]
[% set izby_oblasti = oblasti.id %]
[# Kde sa večer býva. Kto zhasol tu, ide spať. V spálni, na chodbe a v kúpeľni sa vtedy ešte svieti. #]
[% set vecer = namespace(izby=[]) %]
[% for m in profil.miestnosti %]
[% set iny = namespace(ano="izba" in m.id and "obyv" not in m.id) %]
[% for cast in ["spal", "detsk", "host", "chodb", "predsien", "zadver", "schod", "kupel", "wc", "zachod", "toalet", "satnik"]
   if cast in m.id %]
[% set iny.ano = true %]
[% endfor %]
[% if not iny.ano %][% set vecer.izby = vecer.izby + [m.id] %][% endif %]
[% endfor %]
[% set chodte = "Choď von a vezmi všetkých" if tyka else "Choďte všetci von" %]
[% set zavolajte = "zavolaj" if tyka else "zavolajte" %]
[% set nezapinajte = "Nič nezapínaj ani nevypínaj" if tyka else "Nič nezapínajte ani nevypínajte" %]
[% set zatvorte = "zatvor" if tyka else "zatvorte" %]
[% set Zatvorte = "Zatvor" if tyka else "Zatvorte" %]
[% set viete = "Keď o tom vieš, povedz" if tyka else "Keď o tom viete, povedzte" %]
[# Spotreba. Vodomer s druhom voda nájde dom sám, elektromer celého domu len z roly. Zatvoriť vodu ponúkne tlačidlom v telefóne,
   len keď to správca povolil (citlive.ventily). Stlačiť ho smie len vlastník alebo dospelý z profilu. #]
[% set vodomery = roly("spotreba.vodomer") %]
[% set elektromer = rola("spotreba.elektromer") %]
[% set ponuka = zatvara and profil.roly_zoznam("oznamenia.telefony") | length > 0 %]
[% set nesmu = profil.osoby | selectattr("rola", "in", ["dieta", "host"]) | selectattr("pritomnost") | map(attribute="pritomnost") | list %]
[% set smu = profil.osoby | selectattr("rola", "in", ["vlastnik", "dospely"]) | selectattr("pritomnost") | map(attribute="pritomnost") | list %]
[% set ludia = namespace(kto={}) %]
[% for o in profil.osoby if o.pritomnost %]
[% set _ = ludia.kto.update({o.pritomnost: o.id}) %]
[% endfor %]
[% set rady = {"bateria": "vymeň batériu" if tyka else "vymeňte batériu", "signal": "pridaj opakovač" if tyka else "pridajte opakovač",
               "blizsie": "daj ho bližšie k prijímaču" if tyka else "dajte ho bližšie k prijímaču"} %]
[# Čo modul stráži. Spoločné pre automatizácie aj skripty, aby hlas hovoril o tom istom, čo dom stráži. #]
[% macro zoznamy() %]
nestrazit: [[ roly("dom.nehlasit") | y ]]
vynechat: [[ vynechat | y ]]
snimace: >-
  {%- set ns = namespace(z=[]) -%}
  {%- for s in states.binary_sensor if s.entity_id not in vynechat -%}
  {%- set d = {'moisture': 'voda', 'smoke': 'dym', 'gas': 'plyn', 'carbon_monoxide': 'co'}.get(s.attributes.get('device_class')) -%}
  {%- if d -%}{%- set ns.z = ns.z + [(s.entity_id, d)] -%}{%- endif -%}
  {%- endfor -%}
  {{ dict(ns.z) }}
okna: >-
  {%- set ns = namespace(z=[]) -%}
  {%- for s in states.binary_sensor if s.attributes.get('device_class') == 'window' and s.entity_id not in nestrazit -%}
  {%- set ns.z = ns.z + [s.entity_id] -%}
  {%- endfor -%}
  {{ ns.z }}
garaze: >-
  {%- set ns = namespace(z=[[ roly("dvere.garaz") | y ]]) -%}
  {%- for s in states.binary_sensor if s.attributes.get('device_class') == 'garage_door' -%}
  {%- set ns.z = ns.z + [s.entity_id] -%}
  {%- endfor -%}
  {%- for s in states.cover if s.attributes.get('device_class') == 'garage' -%}
  {%- set ns.z = ns.z + [s.entity_id] -%}
  {%- endfor -%}
  {{ ns.z | unique | reject('in', nestrazit) | list }}
vchody: [[ roly("dvere.vchod") | y ]]
mraznicky: [[ mraznicky | y ]]
chladnicky: [[ chladnicky | y ]]
[% endmacro %]
[# Po koľkých sekundách ticha je snímač na batériu podozrivý. Vstup sú casti (entity zariadenia) a snimace, výsledok je
   ns.hranica. Okno, dvere a pohyb hlásia len zmenu, preto týždeň. Kto sám od seba posiela teplotu alebo stále tú istú
   batériu, ozýva sa pravidelne, preto deň. Voda, dym a plyn dva dni. #]
[% macro hranica() %]
{%- set kontakty = ['window', 'door', 'opening', 'garage_door', 'motion', 'occupancy', 'presence', 'vibration'] -%}
{%- set druhy = casti | map('state_attr', 'device_class') | list -%}
{%- set ns.hranica = 172800 if casti | select('in', snimace) | list
    else 604800 if druhy | select('in', kontakty) | list and not druhy | select('in', ['temperature', 'humidity']) | list else 86400 -%}
{%- if ns.hranica == 604800 -%}
{%- set ns.zmena = 0 -%}
{%- for d in casti if state_attr(d, 'device_class') in kontakty -%}
{%- set ns.zmena = [ns.zmena, states[d].last_changed.timestamp()] | max -%}
{%- endfor -%}
{%- for d in casti if state_attr(d, 'device_class') == 'battery' and states(d) not in ['unavailable', 'unknown'] -%}
{%- set ohlasene = (states[d].last_reported | default(states[d].last_updated)).timestamp() -%}
{%- if ohlasene > states[d].last_updated.timestamp() and ohlasene - ns.zmena > 3600 -%}{%- set ns.hranica = 86400 -%}{%- endif -%}
{%- endfor -%}
{%- endif -%}
[% endmacro %]
[# Hlásenie na pozadí. Za ohlásené platí, až keď sa naozaj začalo: skript, ktorý niekto premenoval alebo má priveľa behov, sa
   potichu nespustí. Premenná zaciatok je čas tesne pred hlásením a odislo() sa pýta až po ňom. #]
[% macro hlas(skript, text, ine={}, vyrazy={}) %]
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_[[ skript ]]
  data:
    variables:
      text: "{{ [[ text | safe ]] }}"
[% for meno, hodnota in ine.items() %]
      [[ meno ]]: [[ hodnota | y ]]
[% endfor %]
[% for meno, vyraz in vyrazy.items() %]
      [[ meno ]]: "{{ [[ vyraz | safe ]] }}"
[% endfor %]
[% endmacro %]
[% macro odislo(skript) %]
as_timestamp(state_attr('script.redimo_domov_[[ skript ]]', 'last_triggered'), 0) >= zaciatok
[%- endmacro %]
[# Výraz: je entita x v dom.nehlasit celým zariadením? Stačí, že je tam ktorákoľvek jeho časť. Potrebuje nestrazit. #]
[% macro nehlasi(x) %](device_entities(device_id([[ x ]])) if device_id([[ x ]]) else [ [[ x ]] ]) | select('in', nestrazit) | list | count > 0[% endmacro %]
[# Batérie, ktoré dohľad stráži, v bat.z. Telefóny, vysávač a kosačka sa nabíjajú samy. Potrebuje nestrazit. #]
[% macro baterie() %]
{%- set bat = namespace(z=[]) -%}
{%- for s in (states.sensor | list + states.binary_sensor | list)
    if s.attributes.get('device_class') == 'battery' and s.entity_id not in nestrazit -%}
{%- set z = device_id(s.entity_id) -%}
{%- if not (z and device_entities(z) | select('match', '(device_tracker|vacuum|lawn_mower)[.]') | list)
    and not ([[ nehlasi("s.entity_id") ]]) -%}
{%- set bat.z = bat.z + [s.entity_id] -%}
{%- endif -%}
{%- endfor -%}
[%- endmacro %]
[# Meno zariadenia z mena jeho batérie. #]
[% macro bez_baterie(x) %][[ x ]] | regex_replace('(?i)[ _]*(batéria|bateria|battery)( level)?$', '')[% endmacro %]
[# Za koľko dní sa batéria minie (pod 10 %), z jej záznamu r a dňa den. Výsledok je od.dni, alebo od.preco: skace, stoji
   (mesiace bez zmeny) a malo (menej než týždeň alebo takmer bez poklesu). Odhad je priamka od prvého záznamu po dnešok. #]
[% macro odhad() %]
{%- set od = namespace(dni=none, preco='') -%}
{%- if r[4] >= 3 -%}{%- set od.preco = 'skace' -%}
{%- elif den - r[2] >= 60 -%}{%- set od.preco = 'stoji' -%}
{%- elif den - r[0] < 7 or r[1] - r[3] < 3 -%}{%- set od.preco = 'malo' -%}
{%- else -%}{%- set od.dni = [((r[3] - 10) * (den - r[0]) / (r[1] - r[3])) | int, 1] | max -%}
{%- endif -%}
[%- endmacro %]
[# Typ batérie entity e, keď ho Home Assistant pozná (Battery Notes: battery_type, ZHA: battery_size), v bt.t. #]
[% macro typ() %]
{%- set bt = namespace(t='') -%}
{%- for d in [e] + (device_entities(device_id(e)) if device_id(e) else []) | list -%}
{%- set t = state_attr(d, 'battery_type') or state_attr(d, 'battery_size') -%}
{%- if not bt.t and t is string and t | lower | trim not in ['', 'unknown', 'other', 'none', 'unavailable'] -%}
{%- set q = state_attr(d, 'battery_quantity') | int(1) -%}
{%- set bt.t = (q ~ '× ' if q > 1 else '') ~ t | trim -%}
{%- endif -%}
{%- endfor -%}
[%- endmacro %]
[# Píše dohľad večer, čo ostalo otvorené? Spoločné pre automatizáciu aj skúšku nanečisto. #]
[% macro noc_pise() %]is_state('input_boolean.redimo_domov_dohlad_noc', 'on')[% endmacro %]
[# Vec pre modul Prosba v pevnom tvare (docs/MODULY.md, Prosba o pomoc). Položka je repeat.item. #]
[% macro prosba() %]
- event: redimo_domov_prosba
  event_data:
[% for pole in ["vec", "co", "miesto", "preco", "hotovo", "deti"] %]
    [[ pole ]]: "{{ repeat.item.[[ pole ]] }}"
[% endfor %]
[% endmacro %]
# Modul dohlad, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
  redimo_domov_dohlad_svetla:
    name: "Rozsvietiť vybrané svetlá pri poplachu"
    icon: mdi:alarm-light

  redimo_domov_dohlad_noc:
    name: "Večer napísať, čo ostalo otvorené"
    icon: mdi:door-open

input_datetime:
  redimo_domov_dohlad_noc_cas:
    name: "Čo ostalo otvorené, najskôr o"
    icon: mdi:clock-outline
    has_date: false
    has_time: true
  redimo_domov_dohlad_udrzba:
    name: "Správa o údržbe o"
    icon: mdi:wrench-clock
    has_date: false
    has_time: true

[% if mraznicky or chladnicky %]
input_number:
[% if mraznicky %]
  redimo_domov_dohlad_mraznicka:
    name: "Mraznička je príliš teplá nad"
    icon: mdi:snowflake-thermometer
    min: -30
    max: 0
    step: 1
    unit_of_measurement: "°C"
    mode: box
[% endif %]
[% if chladnicky %]
  redimo_domov_dohlad_chladnicka:
    name: "Chladnička je príliš teplá nad"
    icon: mdi:fridge
    min: 2
    max: 15
    step: 1
    unit_of_measurement: "°C"
    mode: box
[% endif %]

[% endif %]
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_dohlad_zapis
    sensor:
      - name: "Redimo Domov dohľad"
        unique_id: redimo_domov_dohlad
        icon: mdi:shield-home
        state: "{{ now().isoformat() }}"
        attributes:
[% for cast in ["poplachy", "skoncene", "viem", "veci", "videne", "hodnoty", "nahlasene", "baterie", "vypadky", "voda", "elektrina"] %]
          [[ cast ]]: >-
            {{ dict(dict((this.attributes.get('[[ cast ]]') or {}).items() | list
               + (trigger.event.data.get('[[ cast ]]') or {}).items() | list).items() | rejectattr('1', 'none') | list) }}
[% endfor %]
          udrzba: "{{ trigger.event.data.get('udrzba', this.attributes.get('udrzba', [])) }}"
          tiche: "{{ trigger.event.data.get('tiche', this.attributes.get('tiche', [])) }}"
          nedavne: "{{ trigger.event.data.get('nedavne', this.attributes.get('nedavne') or {}) }}"
          udrzba_den: "{{ trigger.event.data.get('udrzba_den') or this.attributes.get('udrzba_den') or '' }}"
          noc: "{{ trigger.event.data.get('noc') or this.attributes.get('noc') or 0 }}"
[% for cast in ["baterie_den", "tyzden", "start", "hromadne"] %]
          [[ cast ]]: "{{ trigger.event.data.get('[[ cast ]]') or this.attributes.get('[[ cast ]]') or 0 }}"
[% endfor %]

[% set hlavne = roly("svetla.poplach") | reject("in", profil.urcene_zariadenia() | dictsort | rejectattr("1", "eq", "bezne") | map(attribute="0") | list) | list %]
[% set alarm = rola("dohlad.alarm") %]
automation:
[% if hlavne %]
  # Iba skutočný prechod z pokoja. Obnovenie neznámeho stavu ani štart domu svetlá nezapne.
  - id: redimo_domov_dohlad_rozsviet
    alias: "Dohľad: svetlá pri poplachu"
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: event
        event_type: state_changed
    conditions:
      - >-
        {%- set d = trigger.event.data -%}
        {{ d.entity_id.startswith('binary_sensor.') and d.old_state is not none and d.new_state is not none
           and d.old_state.state == 'off' and d.new_state.state == 'on'
           and d.new_state.attributes.get('device_class') in ['moisture', 'smoke', 'carbon_monoxide']
           and d.entity_id not in [[ vynechat | y ]] and is_state('input_boolean.redimo_domov_dohlad_svetla', 'on') }}
    actions:
      - parallel:
[% for e in hlavne %]
          - sequence:
              - variables:
                  e: [[ e | y ]]
                  povodne: "{{ states(e) }}"
                  jas: "{{ state_attr(e, 'brightness') }}"
                  stmieva: "{{ (state_attr(e, 'supported_color_modes') or []) | reject('in', ['onoff', 'unknown']) | list | length > 0 }}"
              - condition: template
                value_template: >-
                  {%- from 'redimo_domov.jinja' import poplach_svetiel -%}
                  {{ not poplach_svetiel(true) and is_state(trigger.event.data.entity_id, 'on')
                     and (povodne == 'off' or (povodne == 'on' and stmieva and jas is number and jas < 255)) }}
              - if: "{{ stmieva }}"
                then:
                  - action: light.turn_on
                    continue_on_error: true
                    target: {entity_id: [[ e | y ]]}
                    data: {brightness_pct: 100}
                else:
                  - action: light.turn_on
                    continue_on_error: true
                    target: {entity_id: [[ e | y ]]}
              - wait_template: "{{ is_state(e, 'on') and (not stmieva or state_attr(e, 'brightness') == 255) }}"
                timeout: 5
              - condition: template
                value_template: "{{ wait.completed }}"
              - variables:
                  zmena: "{{ states[e].last_updated.timestamp() }}"
                  farba: "{{ [state_attr(e, 'color_temp_kelvin'), state_attr(e, 'hs_color')] }}"
              - wait_template: >-
                  {%- from 'redimo_domov.jinja' import poplach_svetiel -%}
                  {{ not poplach_svetiel() and is_state(trigger.event.data.entity_id, 'off')
[% if alarm %]
                     and states('[[ alarm ]]') in ['disarmed', 'armed_home', 'armed_away', 'armed_night', 'armed_vacation', 'armed_custom_bypass']
[% endif %]
                  }}
                timeout: 7195
              - condition: template
                value_template: >-
                  {%- from 'redimo_domov.jinja' import poplach_svetiel -%}
                  {{ wait.completed and not poplach_svetiel() and is_state(e, 'on') and states[e].last_updated.timestamp() == zmena
                     and (not stmieva or state_attr(e, 'brightness') == 255)
                     and farba == [state_attr(e, 'color_temp_kelvin'), state_attr(e, 'hs_color')] }}
              - if: "{{ povodne == 'off' }}"
                then:
                  - action: light.turn_off
                    continue_on_error: true
                    target: {entity_id: [[ e | y ]]}
                else:
                  - action: light.turn_on
                    continue_on_error: true
                    target: {entity_id: [[ e | y ]]}
                    data: {brightness: "{{ jas }}"}
[% endfor %]
[% endif %]
  # Nebezpečenstvo: hneď, všade a aj v noci. Opakuje po piatich minútach, najviac hodinu. Správu o konci píše samostatná
  # automatizácia nižšie, aby chyba v nej nezastavila poplach.
  - id: redimo_domov_dohlad_nebezpecenstvo
    alias: "Dohľad: nebezpečenstvo"
    description: "Voda na zemi, dym, plyn a oxid uhoľnatý. Povie nahlas, napíše do telefónov a opakuje, kým to niekto nevezme na vedomie."
    initial_state: true
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
[% for druh in ["moisture", "smoke", "gas", "carbon_monoxide"] %]
      - trigger: template
        value_template: >-
          {{ states.binary_sensor | selectattr('attributes.device_class', 'defined')
             | selectattr('attributes.device_class', 'eq', '[[ druh ]]') | selectattr('state', 'eq', 'on')
             | rejectattr('entity_id', 'in', [[ vynechat | y ]]) | list | count > 0 }}
[% endfor %]
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
    actions:
      # Výpočet je tu, nie v premenných automatizácie: beh z radu musí čítať pamäť, ktorú zapísal ten pred ním.
      - variables:
[[ zoznamy() | indent(10, true) ]]
          p: >-
            {%- from 'redimo_domov.jinja' import kde -%}
            {%- set pam = state_attr('sensor.redimo_domov_dohlad', 'poplachy') or {} -%}
            {%- set viem = state_attr('sensor.redimo_domov_dohlad', 'viem') or {} -%}
            {%- set pamata = states['sensor.redimo_domov_dohlad'] is not none and states('sensor.redimo_domov_dohlad') != 'unavailable' -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set ns = namespace(zapis=[], aktivne=[], hlasit=false, pisat=false, voda=none, viem=[], skoncene=[]) -%}
            {%- for e in (snimace.keys() | list + pam.keys() | list) | unique -%}
            {%- set s = states[e] -%}
            {%- set stav = s.state if s is not none else 'unavailable' -%}
            {%- set r = pam.get(e) -%}
            {%- if r is none and stav == 'on' -%}
            {%- set miesto = kde(area_id(e)) | string -%}
            {%- set r = {'druh': snimace[e], 'od': teraz, 'naposledy': 0,
                         'kde': miesto if miesto else ', hlási snímač ' ~ s.name} -%}
            {#- Krátke preblesnutie nie je koniec. Snímač, ktorý počas poplachu stíchne, poplach neruší. -#}
            {%- elif r is not none and (e in vynechat or (stav == 'off' and (now() - s.last_changed).total_seconds() >= 60)
                or (stav not in ['on', 'off'] and teraz - r.od >= 3600
                    and (s is none or (now() - s.last_changed).total_seconds() >= 3600))) -%}
            {%- set ns.zapis = ns.zapis + [(e, none)] -%}
            {#- Len záznam pre správu o konci, ktorú píše dohľad po poplachu. Prichádza, len keď do telefónov odišla aj správa
                o poplachu. Mlčiaci snímač koniec nepotvrdil. -#}
            {%- if e not in vynechat and r.get('pisane', r.get('naposledy')) | int(0) > 0 -%}
            {%- set ns.skoncene = ns.skoncene + [(e ~ ' ' ~ r.get('od'), {'druh': r.get('druh'), 'kde': r.get('kde'),
                'od': r.get('od'), 'koniec': s.last_changed.timestamp() | int if stav == 'off' else none})] -%}
            {%- endif -%}
            {%- set r = none -%}
            {%- endif -%}
            {%- if r is none and e in viem -%}{%- set ns.viem = ns.viem + [(e, none)] -%}{%- endif -%}
            {%- if r is not none and r.druh == 'voda' and teraz - r.od < 3600 -%}
            {%- set ns.voda = r.od if ns.voda is none else [ns.voda, r.od] | min -%}
            {%- endif -%}
            {#- Hlas aj správa majú vlastný čas. Čo sa nepodarilo, skúsi sa o minútu, čo odišlo, zopakuje sa až po piatich. -#}
            {%- if r is not none and stav != 'off' and teraz - r.od < 3600 and viem.get(e) != r.od -%}
            {%- set ns.aktivne = ns.aktivne + [dict(r, e=e)] -%}
            {%- set ns.hlasit = ns.hlasit or teraz - r.naposledy >= 270 -%}
            {%- set ns.pisat = ns.pisat or teraz - r.get('pisane', r.naposledy) >= 270 -%}
            {%- endif -%}
            {%- endfor -%}
            {#- Bez pamäti (premenovaná entita) radšej opakuje po piatich minútach, než aby mlčal alebo kričal každú minútu. -#}
            {%- if not pamata and trigger.platform != 'template' and now().minute % 5 != 0 -%}
            {%- set ns.hlasit = false -%}{%- set ns.pisat = false -%}
            {%- endif -%}
            {#- Pamäť má strop: dvadsať skončených poplachov, ďalšie len počtom. -#}
            {%- if ns.skoncene -%}
            {%- set bolo = state_attr('sensor.redimo_domov_dohlad', 'skoncene') or {} -%}
            {%- set volne = [20 - bolo | reject('eq', 'navyse') | list | count, 0] | max -%}
            {%- set navyse = ns.skoncene[volne:] | count -%}
            {%- set ns.skoncene = ns.skoncene[:volne] + ([('navyse', bolo.get('navyse') | int(0) + navyse)] if navyse else []) -%}
            {%- endif -%}
            {{ {'hlasit': ns.hlasit, 'pisat': ns.pisat, 'aktivne': ns.aktivne, 'zapis': dict(ns.zapis), 'viem': dict(ns.viem),
                'teraz': teraz, 'voda': ns.voda,
                'len_voda': ns.aktivne | rejectattr('druh', 'eq', 'voda') | list | count == 0,
                'skoncene': dict(ns.skoncene)} }}
      - condition: template
        value_template: "{{ p.hlasit or p.pisat or p.zapis | count > 0 or p.viem | count > 0 }}"
[% if zatvara %]
      # Vlastník to povolil v profile (citlive.ventily). Len zatvára; uzáver, ktorý sa od začiatku úniku pohol, už nechá človeku.
      # Povel beží na pozadí, aby chyba ventilu nezastavila poplach. Keď sa nezatvorí, skúsi to pri každom opakovaní.
      - if: >-
          {%- from 'redimo_domov.jinja' import poplach_svetiel -%}
          {{ not poplach_svetiel(true) and (p.hlasit or p.pisat) and p.aktivne | selectattr('druh', 'eq', 'voda') | list | count > 0
             and states('[[ uzaver ]]') in ['open', 'opening'] and states['[[ uzaver ]]'].last_changed.timestamp() < p.voda }}
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_dohlad_zatvor_vodu
          # Pri dyme a plyne sa s hlásením nečaká.
          - if: "{{ p.len_voda }}"
            then:
              - wait_template: "{{ is_state('[[ uzaver ]]', 'closed') }}"
                timeout: 15
                continue_on_timeout: true
[% endif %]
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.hlasit or p.pisat }}"
        then:
          - variables:
              veta: >-
                {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
                {%- set ns = namespace(v=[], d=[]) -%}
                {%- for druh, co in [('plyn', 'uniká plyn'), ('co', 'oxid uhoľnatý'), ('dym', 'dym'), ('voda', 'voda na zemi')] -%}
                {%- set miesta = p.aktivne | selectattr('druh', 'eq', druh) | map(attribute='kde') | unique | list -%}
                {%- if miesta -%}
                {%- set ns.d = ns.d + [druh] -%}
                {%- set ns.v = ns.v + ['Pozor, ' ~ co ~ ('' if miesta[0][0] == ',' else ' ') ~ zoznam_slovom(miesta) ~ '.'] -%}
                {%- endif -%}
                {%- endfor -%}
                {%- if 'plyn' in ns.d -%}
                {%- set ns.v = ns.v + [ [[ nezapinajte | y ]] ~ '. ' ~ [[ chodte | y ]] ~ ' a zvonku ' ~ [[ zavolajte | y ]] ~ ' stodvanásť.'] -%}
                {%- elif 'co' in ns.d or 'dym' in ns.d -%}
                {%- set ns.v = ns.v + [ [[ chodte | y ]] ~ ' a ' ~ [[ zavolajte | y ]] ~ ' stodvanásť.'] -%}
                {%- elif 'voda' in ns.d -%}
[% if uzaver %]
                {%- set u = states('[[ uzaver ]]') -%}
                {%- set ns.v = ns.v + ['Uzáver vody je zatvorený.' if u == 'closed' else 'Uzáver vody sa zatvára.' if u == 'closing'
                    else 'Uzáver vody neodpovedá, ' ~ [[ zatvorte | y ]] ~ ' ho ručne.' if u in ['unavailable', 'unknown']
                    else 'Uzáver vody je otvorený, ' ~ [[ zatvorte | y ]] ~ ' ho ručne.'] -%}
[% else %]
                {%- set ns.v = ns.v + [ [[ Zatvorte | y ]] ~ ' hlavný uzáver vody ručne.'] -%}
[% endif %]
                {%- endif -%}
                {{ (ns.v + [ [[ viete | y ]] ~ ': viem o tom.']) | join(' ') }}
          - if: "{{ p.pisat }}"
            then:
              [[ hlas("napis", "veta | replace('stodvanásť', '112')") | trim | indent(14) ]]
[% if vie_hovorit %]
          - if: "{{ p.hlasit }}"
            then:
              # Aj v izbách s vypnutými hláseniami, v noci, v tichom režime a cez dovolenku.
              [[ hlas("povedz", "veta", {"miestnost": "dom", "naliehave": true, "vsade": true}) | trim | indent(14) ]]
[% endif %]
      - event: redimo_domov_dohlad_zapis
        event_data:
          viem: "{{ p.viem }}"
          poplachy: >-
            {%- set pisane = p.pisat and [[ odislo("napis") ]] -%}
            {%- set hovorene = [% if vie_hovorit %]p.hlasit and [[ odislo("povedz") ]][% else %]pisane[% endif %] -%}
            {%- set ns = namespace(z=p.zapis.items() | list) -%}
            {%- for a in p.aktivne -%}
            {%- set ns.z = ns.z + [(a.e, {'druh': a.druh, 'od': a.od, 'kde': a.kde,
                'naposledy': p.teraz if hovorene else a.naposledy,
                'pisane': p.teraz if pisane else a.get('pisane', a.naposledy)})] -%}
            {%- endfor -%}
            {{ dict(ns.z) }}
          skoncene: "{{ p.skoncene }}"

  # Po poplachu: jedna správa o konci. Samostatne, aby chyba pri jej zostavení nezastavila poplach. Len píše do telefónov,
  # nikdy nehovorí nahlas a nič neovláda. Poplachy nemení. Koniec a jeho čas zapísal poplach, keď záznam vyradil.
  - id: redimo_domov_dohlad_po_poplachu
    alias: "Dohľad: koniec poplachu"
    description: "Napíše, keď posledný poplach skončí."
    initial_state: true
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      # Hneď po zápise do pamäte, aby správa o konci neprišla až o minútu.
      - trigger: state
        entity_id: sensor.redimo_domov_dohlad
    actions:
      - variables:
          p: >-
            {%- from 'redimo_domov.jinja' import dlzka_slovom -%}
            {%- set pam = state_attr('sensor.redimo_domov_dohlad', 'poplachy') or {} -%}
            {%- set skoncene = state_attr('sensor.redimo_domov_dohlad', 'skoncene') or {} -%}
            {%- macro co_kde(druh, miesto) -%}
            {{- {'plyn': 'únik plynu', 'co': 'oxid uhoľnatý', 'dym': 'dym', 'voda': 'voda na zemi'}.get(druh, 'poplach')
                ~ ('' if miesto[:1] == ',' else ' ') ~ miesto -}}
            {%- endmacro -%}
            {#- Kto poplach stíšil, dom nevie, preto to ani netvrdí. Viac poplachov je jedna správa, až keď skončí posledný. -#}
            {%- set ko = namespace(z=[], kluce=[], navyse=0) -%}
            {%- if not pam -%}
            {%- set ko.navyse = skoncene.get('navyse') | int(0) -%}
            {%- for kluc, x in skoncene.items() | rejectattr('0', 'eq', 'navyse') | sort(attribute='1.od') -%}
            {%- set ko.kluce = ko.kluce + [kluc] -%}
            {%- if loop.index > 20 -%}{%- set ko.navyse = ko.navyse + 1 -%}
            {%- else -%}
            {%- set t = co_kde(x.druh, x.kde) -%}
            {%- set ko.z = ko.z + [t[:1] | upper ~ t[1:] ~ (': snímač sa neozýva, koniec nie je potvrdený.' if x.koniec is none
                else ', trvalo to ' ~ dlzka_slovom(x.koniec - x.od, 'na') ~ '.')] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endif -%}
            {%- set koniec = ('Dom už nehlási poplach. ' ~ (ko.z | unique | list + (['Dom už nehlási ani ďalšie poplachy: ' ~ ko.navyse ~ '. Či sa naozaj skončili, overte, prosím, na mieste.']
                if ko.navyse else [])) | join(' ')) if ko.z or ko.navyse else '' -%}
            {{ {'koniec': koniec, 'kluce': ko.kluce, 'navyse': 0 if pam else skoncene.get('navyse') | int(0)} }}
      - condition: template
        value_template: "{{ p.koniec != '' }}"
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      [[ hlas("napis", "p.koniec") | trim | indent(6) ]]
      # Správa, ktorá neodišla, sa o minútu skúsi znova.
      - condition: template
        value_template: "{{ [[ odislo("napis") ]] }}"
      - event: redimo_domov_dohlad_zapis
        event_data:
          skoncene: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for kluc in p.kluce -%}{%- set ns.z = ns.z + [(kluc, none)] -%}{%- endfor -%}
            {#- Čo pribudlo, kým správa odchádzala, v nej nebolo a ostáva na ďalšiu. -#}
            {%- set ostava = (state_attr('sensor.redimo_domov_dohlad', 'skoncene') or {}).get('navyse') | int(0) - p.navyse -%}
            {%- set ns.z = ns.z + [('navyse', ostava if ostava > 0 else none)] -%}
            {{ dict(ns.z) }}

  # Dôležité veci: napíše hneď, ako trvajú dosť dlho, a raz povie, keď je deň a niekto doma.
  - id: redimo_domov_dohlad_dolezite
    alias: "Dohľad: mraznička, dvere a okná"
    description: "Teplá mraznička alebo chladnička, otvorená garáž alebo vchod a okno pri odchode, v daždi alebo v mraze."
    mode: queued
    max: 5
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
    actions:
      - variables:
[[ zoznamy() | indent(10, true) ]]
          # Bez roly počasia poslúži predpoveď, ktorú Home Assistant má.
          dazdove: >-
            {{ [[ roly("pocasie.dazd") | y ]] or states.weather | map(attribute='entity_id') | list }}
          teplomery: >-
            {{ [[ roly("pocasie.teplota") | y ]] or states.weather | map(attribute='entity_id') | list }}
          prsi: >-
            {%- set ns = namespace(ano=false) -%}
            {%- for e in dazdove -%}
            {%- if states(e) in (['rainy', 'pouring', 'lightning-rainy', 'snowy-rainy', 'hail'] if e.startswith('weather.') else ['on']) -%}
            {%- set ns.ano = true -%}
            {%- endif -%}
            {%- endfor -%}
            {{ ns.ano }}
          mrzne: >-
            {%- set ns = namespace(ano=false) -%}
            {%- for e in teplomery -%}
            {%- set t = (state_attr(e, 'temperature') if e.startswith('weather.') else states(e)) | float(none) -%}
            {%- if t is not none and t <= 0 -%}{%- set ns.ano = true -%}{%- endif -%}
            {%- endfor -%}
            {{ ns.ano }}
          p: >-
            {%- from 'redimo_domov.jinja' import kde, teplota_slovom, zoznam_slovom, niekto_doma, je_ticho, vypnute_dnes -%}
            {%- set veci = state_attr('sensor.redimo_domov_dohlad', 'veci') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set doma = niekto_doma() == 'true' -%}
            {%- set smie = doma and je_ticho() != 'true' -%}
            {#- Kandidát: druh, entita, stav (áno, nie, neviem), odkedy pri novom, po koľkých sekundách, miesto, teplota. -#}
            {%- set ns = namespace(k=[], zapis=[], pis=[], povedz=[], pisane=[], hovorene=[], mam=[], prosby=[], prosene=[]) -%}
            {%- set chladenie = [] -%}
[% if mraznicky %]
            {%- set chladenie = chladenie + [('mraznicka', mraznicky, states('input_number.redimo_domov_dohlad_mraznicka') | float(-10))] -%}
[% endif %]
[% if chladnicky %]
            {%- set chladenie = chladenie + [('chladnicka', chladnicky, states('input_number.redimo_domov_dohlad_chladnicka') | float(8))] -%}
[% endif %]
            {%- for druh, zoznam, prah in chladenie -%}
            {%- for e in zoznam -%}
            {%- set s = states[e] -%}
            {%- set t = s.state | float(none) if s is not none and s.attributes.get('unit_of_measurement') == '°C' else none -%}
            {%- set ns.k = ns.k + [(druh, e, none if t is none else t > prah, teraz, 1800,
                kde(area_id(e)) | string, teplota_slovom(t) | string if t is not none else '')] -%}
            {%- endfor -%}
            {%- endfor -%}
            {#- „Dnes nekontroluj okná“ neplatí, keď vonku mrzne. -#}
            {%- for druh, zoznam in [('garaz', garaze), ('vchod', vchody),
                ('okno', okna if mrzne or vypnute_dnes('okna') != 'true' else [])] -%}
            {%- for e in zoznam -%}
            {%- set s = states[e] -%}
            {%- set otvorene = true if s is not none and s.state in ['on', 'open', 'opening', 'closing']
                else false if s is not none and s.state in ['off', 'closed'] else none -%}
            {%- set od = s.last_changed.timestamp() | int if otvorene else teraz -%}
            {%- if druh == 'okno' -%}
[% if modul("kurenie") %]
            {#- O okne v mraze píše Kúrenie, keď je v tej izbe termostat. Mimo zimy Kúrenie o okne mlčí. -#}
            {%- set kuri = mrzne and now().month in [11, 12, 1, 2, 3]
                and [[ izby_oblasti | y ]].get(area_id(e)) in (state_attr('sensor.redimo_domov_kurenie', 'okna') or {}) -%}
[% else %]
            {%- set kuri = false -%}
[% endif %]
            {%- set ns.k = ns.k + [('pocasie', e, otvorene, od, none if kuri else 300 if prsi else 900 if mrzne else none,
                kde(area_id(e)) | string, '')] -%}
[% if not modul("odchod") %]
            {%- set ns.k = ns.k + [('odchod', e, false if doma else otvorene, teraz, 300, kde(area_id(e)) | string, '')] -%}
[% endif %]
[% if modul("odchod") %]
            {%- elif druh == 'garaz' -%}
            {#- O garáži otvorenej pri odchode píše Odchod. Dohľad ju pripomenie až hodinu po ňom. Kým Odchod na prázdny dom
                ešte len čaká, dostane dve hodiny. Garáž, ktorú niekto otvoril až potom, sa hlási po štvrťhodine ako vždy. -#}
            {%- set od_kedy = (veci.get('garaz ' ~ e) or {'od': od}).od -%}
            {%- set odchod = state_attr('sensor.redimo_domov_odchod', 'kedy') | float(0) | int -%}
            {%- set ns.k = ns.k + [(druh, e, otvorene, od, odchod - od_kedy + 3600 if od_kedy <= odchod
                else 900 if doma or is_state('input_boolean.redimo_domov_odchod_prec', 'on') else 7200, '', '')] -%}
[% endif %]
            {%- else -%}
            {%- set ns.k = ns.k + [(druh, e, otvorene, od, 900, kde(area_id(e)) | string, '')] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- for druh, e, plati, od, po, miesto, teplota in ns.k -%}
            {%- set kluc = druh ~ ' ' ~ e -%}
            {%- set r = veci.get(kluc) -%}
            {%- set ns.mam = ns.mam + [kluc] -%}
            {%- if plati == false -%}
            {%- if r is not none -%}{%- set ns.zapis = ns.zapis + [(kluc, none)] -%}{%- endif -%}
            {%- elif plati == true -%}
            {%- set n = r if r is not none else {'od': od, 'p': false, 'h': false} -%}
            {%- set uz = po is not none and teraz - n.od >= po -%}
            {%- set polozka = (druh, miesto if miesto else states[e].name, miesto != '',
                teplota if druh != 'garaz' else 'hodiny' if teraz - n.od >= 3600 else 'štvrťhodiny') -%}
[% if modul("prosba") %]
            {#- Čo dostal alebo práve dostane modul Prosba, to sa už nepíše. Prosba však prosí len toho, kto je doma a nie je
                ticho. Keď všetci odídu alebo nastane ticho, napíše Dohľad do telefónov ako bez nej. -#}
            {%- set prosi = druh in ['mraznicka', 'chladnicka', 'pocasie'] and smie -%}
[% else %]
            {%- set prosi = false -%}
[% endif %]
            {%- if uz and not n.p and not prosi -%}
            {%- set ns.pis = ns.pis + [polozka] -%}{%- set ns.pisane = ns.pisane + [kluc] -%}
            {%- endif -%}
[% if modul("prosba") %]
            {#- Mrazničku a okno v daždi alebo v mraze rieši s jedným človekom modul Prosba, celému domu to preto nehovorí. -#}
            {%- if uz and not n.h and smie and druh in ['mraznicka', 'chladnicka', 'pocasie'] -%}
            {%- set ns.prosby = ns.prosby + [(kluc, druh, e, n.od, polozka)] -%}{%- set ns.prosene = ns.prosene + [kluc] -%}
            {%- endif -%}
[% endif %]
[% if ns.hovori %]
            {%- if uz and not n.h and smie and kluc not in ns.prosene -%}
            {%- set ns.povedz = ns.povedz + [polozka] -%}{%- set ns.hovorene = ns.hovorene + [kluc] -%}
            {%- endif -%}
[% endif %]
            {#- Otvorené okno, keď je vonku pekne, nie je nič, čo si treba pamätať. -#}
            {%- if r is none and (po is not none or druh != 'pocasie') or kluc in ns.pisane + ns.hovorene + ns.prosene -%}
            {%- set ns.zapis = ns.zapis + [(kluc, n)] -%}
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for kluc in veci if kluc not in ns.mam -%}{%- set ns.zapis = ns.zapis + [(kluc, none)] -%}{%- endfor -%}
            {%- macro vety(polozky) -%}
            {%- set v = namespace(z=[]) -%}
            {%- for druh, miesto, je_miesto, teplota in polozky if druh in ['mraznicka', 'chladnicka'] -%}
            {%- set v.z = v.z + [('Mraznička' if druh == 'mraznicka' else 'Chladnička') ~ (' ' ~ miesto if je_miesto else ', snímač ' ~ miesto ~ ',')
                ~ ' je už vyše pol hodiny príliš teplá, ukazuje ' ~ teplota ~ '.'] -%}
            {%- endfor -%}
            {%- for druh, zaciatok, koniec in [('garaz', 'Garáž je otvorená vyše ', ''),
                ('vchod', 'Vchodové dvere sú otvorené vyše štvrťhodiny', ''),
                ('pocasie', 'Prší' if prsi else 'Vonku mrzne', ' a je otvorené okno'),
                ('odchod', 'Nikto nie je doma a ostalo otvorené okno', '')] -%}
            {%- set x = polozky | selectattr('0', 'eq', druh) | list -%}
            {%- if x -%}
            {%- set miesta = x | selectattr('2') | map(attribute='1') | unique | list -%}
            {%- set mena = x | rejectattr('2') | map(attribute='1') | unique | list -%}
            {%- set kde_vsade = ((' ' ~ zoznam_slovom(miesta)) if miesta else '') ~ ((', snímač ' ~ zoznam_slovom(mena)) if mena else '') -%}
            {%- set v.z = v.z + [zaciatok ~ koniec ~ (kde_vsade if druh != 'garaz' else x | map(attribute='3') | sort | first) ~ '.'] -%}
            {%- endif -%}
            {%- endfor -%}
            {{- v.z | join(' ') -}}
            {%- endmacro -%}
            {%- set pd = namespace(z=[]) -%}
            {%- for kluc, druh, e, od, polozka in ns.prosby -%}
            {%- set chlad = {'mraznicka': 'mrazničku', 'chladnicka': 'chladničku'}.get(druh) -%}
            {%- set pd.z = pd.z + [{'vec': 'dohlad ' ~ kluc ~ ' ' ~ od, 'miesto': area_id(e) or '', 'deti': druh == 'pocasie',
                'co': ('pozrieť ' ~ chlad ~ ', či je dobre zatvorená' if chlad else 'zavrieť okno')
                    ~ ('' if polozka[2] else ', snímač ' ~ polozka[1]),
                'preco': ('Je už vyše pol hodiny príliš teplá, ukazuje ' ~ polozka[3] ~ '.') if chlad
                    else ('Prší.' if prsi else 'Vonku mrzne.'),
                'hotovo': {} if chlad else {'entita': e, 'stav': ['off', 'closed']}}] -%}
            {%- endfor -%}
            {{ {'zapis': dict(ns.zapis), 'pis': vety(ns.pis) | string, 'povedz': vety(ns.povedz) | string,
                'pisane': ns.pisane, 'hovorene': ns.hovorene, 'prosby': pd.z, 'prosene': ns.prosene} }}
      - condition: template
        value_template: "{{ p.zapis | count > 0 }}"
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.pis != '' }}"
        then:
          [[ hlas("napis", "p.pis") | trim | indent(10) ]]
[% if ns.hovori %]
      - if: "{{ p.povedz != '' }}"
        then:
          [[ hlas("povedz", "p.povedz", {"miestnost": "dom"}) | trim | indent(10) ]]
[% endif %]
[% if modul("prosba") %]
      - repeat:
          for_each: "{{ p.prosby }}"
          sequence:
            [[ prosba() | trim | indent(12) ]]
      # Modul Prosba prijme vec zvyčajne hneď. Keď má plný rad, neprijme ju a o minútu sa skúsi znova.
      - delay: 1
      - action: redimo_domov.prosby
        response_variable: prijem
        continue_on_error: true
[% endif %]
      # Za ohlásené platí len to, čo sa naozaj začalo. Ostatné sa o minútu skúsi znova. Prosba platí, až keď ju modul Prosba prijal.
      - event: redimo_domov_dohlad_zapis
        event_data:
          veci: >-
            {%- set napisala = p.pisane if [[ odislo("napis") ]] else [] -%}
[% if modul("prosba") %]
            {%- set a = prijem | default({}, true) -%}
            {%- set prijate = (a.get('rad') or {}) | list + (a.get('bolo') or {}) | list -%}
            {%- set prosene = zip(p.prosene, p.prosby) | selectattr('1.vec', 'in', prijate) | map(attribute='0') | list -%}
[% else %]
            {%- set prosene = p.prosene -%}
[% endif %]
            {%- set povedala = ([% if ns.hovori %]p.hovorene if [[ odislo("povedz") ]] else [][% else %]napisala[% endif %]) + prosene -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for kluc, n in p.zapis.items() -%}
            {%- set ns.z = ns.z + [(kluc, none if n is none
                else dict(n, p=n.p or kluc in napisala, h=n.h or kluc in povedala))] -%}
            {%- endfor -%}
            {{ dict(ns.z) }}

  # Raz večer, keď sa dom ukladá spať: po „dobrú noc“, alebo keď v obývaných izbách zhasli a nič nehrá. Inak až potom, čo sa dom
  # upokojil, a to už môžu spať, preto bez zvuku. Hodina je len najskôr. V prázdnom dome písal modul Odchod.
  - id: redimo_domov_dohlad_noc
    alias: "Dohľad: čo ostalo na noc otvorené"
    description: "Raz večer napíše, čo ostalo otvorené alebo odomknuté, keď sa dom ukladá spať. Keď je všetko zatvorené, mlčí."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    variables:
      # Začiatok tejto noci v sekundách, cez deň nula.
      noc: >-
        {%- set cas = states('input_datetime.redimo_domov_dohlad_noc_cas') -%}
        {%- set dnes = today_at(cas[:5]) if cas[2:3] == ':' else now() + timedelta(days=1) -%}
        {%- set od = dnes if dnes <= now() else dnes - timedelta(days=1) -%}
        {{ od.timestamp() | int if (now() - od).total_seconds() < 28800 else 0 }}
    conditions:
      - "{{ [[ noc_pise() ]] and noc > 0 }}"
      # Bez pamäti by písal každú minútu, radšej teda mlčí.
      - "{{ state_attr('sensor.redimo_domov_dohlad', 'noc') | int(noc) < noc }}"
      - "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
    actions:
      - variables:
[[ zoznamy() | indent(10, true) ]]
          p: >-
            {%- from 'redimo_domov.jinja' import niekto_hore, svetla_domu, zoznam_slovom, pocet_slovom, vypnute_dnes -%}
            {%- set veci = state_attr('sensor.redimo_domov_dohlad', 'veci') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set bez_okien = vypnute_dnes('okna') == 'true' -%}
            {%- set ns = namespace(ide=false, koniec=0, otvorene=[], odomknute=[], mlci=[], veci=[]) -%}
            {%- for izba in [[ vecer.izby | y ]] -%}
            {%- for e in svetla_domu(izba).split(',') | select | reject('in', [[ profil.roly_zoznam("svetla.nocne") | list | y ]]) -%}
            {%- if is_state(e, 'on') -%}{%- set ns.ide = true -%}
            {%- elif is_state(e, 'off') -%}{%- set ns.koniec = [ns.koniec, states[e].last_changed.timestamp() | int] | max -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- for s in states.media_player if not is_hidden_entity(s.entity_id) -%}
            {%- set tv = s.attributes.get('device_class') == 'tv' -%}
            {%- if s.state in ['playing', 'buffering'] or tv and s.state not in ['off', 'standby', 'unavailable', 'unknown'] -%}
            {%- set ns.ide = true -%}
            {%- elif tv and s.state in ['off', 'standby'] -%}{%- set ns.koniec = [ns.koniec, s.last_changed.timestamp() | int] | max -%}
            {%- endif -%}
            {%- endfor -%}
            {%- set bdenie = states['sensor.redimo_domov_bdenie'].attributes if states['sensor.redimo_domov_bdenie'] is not none else {} -%}
            {%- set idu_spat = not ns.ide and 120 <= teraz - ns.koniec < 1800 and teraz >= bdenie.get('drzi') | int(0) -%}
            {%- set ako = 'hned' if idu_spat or teraz - bdenie.get('dobru_noc') | int(0) < 600
                else 'potichu' if niekto_hore() != 'true' else '' -%}
            {#- Čo „dobrú noc“ práve vymenovala nahlas, druhýkrát netreba. Kto ju spustil v aplikácii, odpoveď nepočul. -#}
[% if modul("rano_vecer") %]
            {%- set s = states['script.redimo_domov_rano_vecer_noc'] -%}
            {%- set povedane = as_timestamp(s.attributes.get('last_triggered'), 0) | int
                if s is not none and s.context.user_id is none else 0 -%}
[% else %]
            {%- set povedane = 0 -%}
[% endif %]
            {%- for s in states if ako and s.domain in ['binary_sensor', 'cover', 'lock'] and s.entity_id not in nestrazit
                and not is_hidden_entity(s.entity_id) and not (bez_okien and s.attributes.get('device_class') == 'window')
                and (s.domain == 'lock' or s.entity_id in vchody + garaze
                or s.attributes.get('device_class') in (['door', 'window', 'garage_door', 'opening'] if s.domain == 'binary_sensor'
                    else ['door', 'window', 'garage', 'gate'])) -%}
            {%- set kluc = ('garaz ' if 'garaz ' ~ s.entity_id in veci else 'vchod ') ~ s.entity_id -%}
            {%- set r = veci.get(kluc) -%}
            {%- if s.state in ['unavailable', 'unknown', 'jammed'] -%}{%- set ns.mlci = ns.mlci + [s.name] -%}
            {#- Ani to, čo dohľad napísal za poslednú hodinu. -#}
            {%- elif s.last_changed.timestamp() <= povedane or (r is not none and r.p and teraz - r.od < 4500) -%}
            {%- elif s.state in ['unlocked', 'unlocking'] -%}{%- set ns.odomknute = ns.odomknute + [s.name] -%}
            {%- elif s.state in ['on', 'open', 'opening'] -%}{%- set ns.otvorene = ns.otvorene + [s.name] -%}
            {%- if r is not none -%}{%- set ns.veci = ns.veci + [(kluc, dict(r, p=true))] -%}{%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {%- macro vymenuj(z) -%}
            {{- zoznam_slovom(z) if z | length <= 5 else z[:4] | join(', ') ~ ' a ešte '
                ~ pocet_slovom(z | length - 4, 'ďalšia vec', 'ďalšie veci', 'ďalších vecí', 'z') }}.
            {%- endmacro -%}
            {%- set vety = (['Na noc ostalo otvorené: ' ~ vymenuj(ns.otvorene)] if ns.otvorene else [])
                + (['Na noc ostalo odomknuté: ' ~ vymenuj(ns.odomknute)] if ns.odomknute else []) -%}
            {{ {'ako': ako, 'veta': (vety + (['Neviem overiť: ' ~ vymenuj(ns.mlci)] if ns.mlci else [])) | join(' '),
                'veci': dict(ns.veci)} }}
      - condition: template
        value_template: "{{ p.ako != '' }}"
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.veta != '' }}"
        then:
          [[ hlas("napis", "p.veta", vyrazy={"potichu": "p.ako == 'potichu'"}) | trim | indent(10) ]]
      # Správa, ktorá neodišla, sa o minútu skúsi znova.
      - condition: template
        value_template: "{{ p.veta == '' or [[ odislo("napis") ]] }}"
      - event: redimo_domov_dohlad_zapis
        event_data:
          noc: "{{ noc }}"
          veci: "{{ p.veci }}"            # garáž, o ktorej je táto správa, už dohľad o chvíľu nepíše znova

  # Údržba: priebežne si pamätá len to, čo nie je v poriadku, a raz denne pošle jednu správu o tom, čo je nové.
[% set obsluha = namespace(veci=[]) %]
[% for m, rola, druh, text in [("vzduch","vzduch.nadrz","nadrz","vyprázdniť nádrž"), ("vzduch","vzduch.filter","filter","vymeniť filter"),
    ("spotrebice","spotrebice.vysavac_kos","kos","vyprázdniť kôš vysávača"), ("pocasie","pocasie.bateria","stanica","vymeniť batériu meteostanice")] if modul(m) %]
[% for e in profil.roly_zoznam(rola) %]
[% set obsluha.veci = obsluha.veci + [ [e, druh, text] ] %]
[% endfor %]
[% endfor %]
  - id: redimo_domov_dohlad_udrzba
    alias: "Dohľad: batérie a spojenie"
    description: "Slabé batérie, zariadenia, ktoré sa dlho neozvali, a teplomery, ktorých údaj sa týždeň nezmenil."
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/15"
      - trigger: time
        at: input_datetime.redimo_domov_dohlad_udrzba
    actions:
[% if modul("prosba") %]
      - action: redimo_domov.prosby
        response_variable: udrzba_prosieb
        continue_on_error: true
[% endif %]
      - variables:
[[ zoznamy() | indent(10, true) ]]
          # Telefóny a vysávač sa nabíjajú samy. Hlavice kúrenia hlási ochrana pred zamrznutím, tu len ich batérie.
          strazene: >-
            {{ (snimace.keys() | list + mraznicky + chladnicky + vchody + garaze + okna + [[ ([uzaver] if uzaver else []) | y ]])
               | unique | list }}
          baterie: >-
            [[ baterie() | trim | indent(12) ]]
            {{ bat.z }}
          merace: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for s in states.sensor if s.attributes.get('device_class') in ['temperature', 'humidity']
                and s.entity_id not in nestrazit -%}
            {%- set z = device_id(s.entity_id) -%}
            {%- if not (z and device_entities(z) | select('match', '(device_tracker|vacuum|lawn_mower[% if profil.mraz %]|climate[% endif %])[.]') | list) -%}
            {%- set ns.z = ns.z + [s.entity_id] -%}
            {%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
          p: >-
            {%- set videne = state_attr('sensor.redimo_domov_dohlad', 'videne') or {} -%}
            {%- set hodnoty = state_attr('sensor.redimo_domov_dohlad', 'hodnoty') or {} -%}
            {%- set tiche = state_attr('sensor.redimo_domov_dohlad', 'tiche') or [] -%}
            {%- set bolo = state_attr('sensor.redimo_domov_dohlad', 'nahlasene') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set dnes = now().strftime('%Y-%m-%d') -%}
            {%- set cas = states('input_datetime.redimo_domov_dohlad_udrzba') -%}
            {%- set posli = state_attr('sensor.redimo_domov_dohlad', 'udrzba_den') != dnes
                and now() >= today_at(cas[:5] if cas[2:3] == ':' else '17:00') -%}
            {%- set ns = namespace(videne=[], dolezite=[], hodnoty=[], nalezy=[], zariadenia=[], t=0, hranica=0, zmena=0) -%}
            {#- Posledný údaj: podľa času, nie podľa stavu. Ozvať sa môže ktorákoľvek časť toho istého zariadenia. -#}
            {%- for e in (strazene + baterie) | unique -%}
            {%- set s = states[e] -%}
            {%- set z = device_id(e) -%}
            {%- set casti = device_entities(z) if z else [e] -%}
            {%- set dolezity = casti | select('in', snimace) | list | count > 0 -%}
[[ hranica() | trim | indent(12, true) ]]
            {%- if s is not none and s.state not in ['unavailable', 'unknown'] -%}
            {%- set ns.t = (s.last_reported | default(s.last_updated)).timestamp() | int -%}
            {%- for d in (device_entities(z) if z else []) if states(d) not in ['unavailable', 'unknown'] and states[d] is not none -%}
            {%- set ns.t = [ns.t, (states[d].last_reported | default(states[d].last_updated)).timestamp() | int] | max -%}
            {%- endfor -%}
            {#- Zariadenie zo siete hlási len zmenu, jeho výpadok ukáže Home Assistant. Mlčať vie len to na batériu. -#}
            {%- if not casti | select('in', baterie) | list -%}{%- set ns.t = teraz -%}{%- endif -%}
            {%- set n = [ns.t, true] -%}
            {%- else -%}
            {#- Výpadok, o ktorom vie sám Home Assistant, je podozrivý po dni pri každom zariadení. -#}
            {%- if s is none or s.state == 'unavailable' -%}{%- set ns.hranica = 86400 -%}{%- endif -%}
            {%- set n = videne.get(e) or ([teraz, false] if s is none else [s.last_changed.timestamp() | int, s.state == 'unavailable']) -%}
            {%- if dolezity -%}{%- set ns.dolezite = ns.dolezite + [(e, n)] -%}
            {%- else -%}{%- set ns.videne = ns.videne + [(e, n)] -%}{%- endif -%}
            {%- endif -%}
[% if profil.mraz %]
            {%- set hlavica = z and device_entities(z) | select('match', 'climate[.]') | list | count > 0 -%}
[% else %]
            {%- set hlavica = false -%}
[% endif %]
            {%- if teraz - n[0] >= ns.hranica and not hlavica -%}
            {%- if (z or e) not in ns.zariadenia -%}
            {%- set ns.zariadenia = ns.zariadenia + [z or e] -%}
            {%- set meno = s.name | regex_replace('(?i)[ _]*(batéria|bateria|battery)( level)?$', '') if s is not none else e -%}
            {%- set ns.nalezy = ns.nalezy + [('ticho ' ~ e, 'dolezite' if dolezity else 'nikdy' if not n[1]
                else 'tyzden' if ns.hranica == 604800 else 'ticho', meno)] -%}
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {#- Záznam batérie raz denne, len pod 60 %. Nová batéria (o vyše 20 bodov viac) začne záznam odznova, menší skok
                nahor sa ráta ako vyskočenie. -#}
            {%- set zaznamy = state_attr('sensor.redimo_domov_dohlad', 'baterie') or {} -%}
            {%- set den = (teraz / 86400) | int -%}
            {%- set zapisat = state_attr('sensor.redimo_domov_dohlad', 'baterie_den') | int(0) != den -%}
            {%- set bz = namespace(z=[]) -%}
            {%- for e in baterie if e not in [[ obsluha.veci | map(attribute=0) | list | y ]] -%}
            {%- set s = states[e] -%}
            {%- set v = s.state | float(none) -%}
            {%- set meno = [[ bez_baterie("s.name") ]] -%}
            {%- if e.startswith('binary_sensor.') and s.state == 'on' -%}
            {%- set ns.nalezy = ns.nalezy + [('bateria ' ~ e, 'bateria', meno)] -%}
            {#- Nulu a jednotku niektoré snímače nahlásia na chvíľu omylom, veríme im až po hodine. -#}
            {%- elif v is not none and v < 15 and (v > 1 or (now() - s.last_changed).total_seconds() >= 3600) -%}
            {%- set ns.nalezy = ns.nalezy + [('bateria ' ~ e, 'bateria', meno ~ ' (' ~ (v | round(0) | int) ~ ' %)')] -%}
            {%- elif not (s.state == 'off' or (v is not none and v >= 25)) and ('bateria ' ~ e) in bolo -%}
            {%- set ns.nalezy = ns.nalezy + [('bateria ' ~ e, 'drzi', meno)] -%}
            {%- endif -%}
            {%- set r = zaznamy.get(e) -%}
            {%- if zapisat and v is not none and e.startswith('sensor.') -%}
            {%- set vi = v | round(0) | int -%}
            {%- if r is none or vi > r[3] + 20 -%}{%- set r = [den, vi, den, vi, 0] if vi <= 60 else none -%}
            {%- elif vi < r[3] -%}{%- set r = [r[0], r[1], den, vi, r[4]] -%}
            {%- elif vi >= r[3] + 3 -%}{%- set r = [r[0], r[1], den, vi, r[4] + 1] -%}
            {%- endif -%}
            {%- endif -%}
            {%- if r is not none -%}{%- set bz.z = bz.z + [(e, r)] -%}{%- endif -%}
            {#- Raz ohlásený odhad drží do piatich týždňov, aby sa pri kolísaní neohlásil znova. -#}
            {%- if r is not none and v is not none and v >= 15 -%}
            [[ odhad() | trim | indent(12) ]]
            {%- if od.dni is not none and od.dni < (35 if ('dopredu ' ~ e) in bolo else 28) -%}
            [[ typ() | trim | indent(12) ]]
            {%- set ns.nalezy = ns.nalezy + [('dopredu ' ~ e, 'dopredu', meno ~ ' (asi o ' ~ od.dni
                ~ (' deň' if od.dni == 1 else ' dni' if od.dni < 5 else ' dní') ~ (', ' ~ bt.t if bt.t else '') ~ ')')] -%}
            {#- Keď údaj skáče alebo mesiace stojí, odhad nie je, a raz to treba priznať. -#}
            {%- elif od.preco in ['skace', 'stoji'] -%}
            {%- set ns.nalezy = ns.nalezy + [('odhad ' ~ e, 'odhad_' ~ od.preco, meno)] -%}
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {#- Záznam sa nekráti, zabudne sa až s batériou, ktorá z dohľadu zmizla. Batérií je toľko, koľko ich dom má. -#}
            {%- for e in zaznamy if e not in bz.z | map(attribute='0') | list -%}{%- set bz.z = bz.z + [(e, none)] -%}{%- endfor -%}
            {#- Výpadky raz týždenne, v správe o údržbe. Nezvyčajne často je aspoň trikrát za týždeň. -#}
            {%- set vypadky = state_attr('sensor.redimo_domov_dohlad', 'vypadky') or {} -%}
            {%- set tyzden = state_attr('sensor.redimo_domov_dohlad', 'tyzden') | int(0) -%}
            {%- set tyzdenne = posli and tyzden > 0 and teraz - tyzden >= 604800 -%}
            {%- set vz = namespace(z=[]) -%}
            {%- for k, r in vypadky.items() if tyzdenne -%}
            {%- set vz.z = vz.z + [(k, [teraz, 0, 0] if r[0] else none)] -%}
            {%- if r[1] >= 3 -%}
            {%- set m = namespace(bateria=false, signal=false, meno='') -%}
            {%- for d in (device_entities(k) if '.' not in k else [k]) | sort if states[d] is not none -%}
            {%- set x = states[d] -%}
            {%- set h = x.state | float(none) -%}
            {%- if x.attributes.get('device_class') == 'battery' and (x.state == 'on' or h is not none and h < 30) -%}
            {%- set m.bateria = true -%}
            {%- endif -%}
            {%- if h is not none and (x.attributes.get('device_class') == 'signal_strength' and h < -80
                or d is match('.*_(linkquality|lqi)$') and h < 60) -%}{%- set m.signal = true -%}{%- endif -%}
            {%- if not m.meno -%}{%- set m.meno = [[ bez_baterie("x.name") ]] -%}{%- endif -%}
            {%- endfor -%}
            {%- set spolu = r[2] + (teraz - r[0] if r[0] else 0) -%}
            {%- set ns.nalezy = ns.nalezy + [('vypadava ' ~ tyzden ~ ' ' ~ k, 'vypadava', (m.meno or k) ~ ' (' ~ r[1] ~ '-krát, spolu '
                ~ ((spolu / 60) | round(0) | int ~ ' min' if spolu < 7200 else (spolu / 3600) | round(0) | int ~ ' h') ~ ', '
                ~ [[ rady | y ]][('bateria' if m.bateria else 'signal' if m.signal else 'blizsie')] ~ ')')] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for e in merace -%}
            {%- set s = states[e] -%}
            {%- set h = hodnoty.get(e) -%}
            {%- if s.state not in ['unavailable', 'unknown'] -%}
            {%- if h is none or h[0] != s.state -%}{%- set h = [s.state, s.last_changed.timestamp() | int] -%}{%- endif -%}
            {%- if teraz - h[1] >= 86400 -%}{%- set ns.hodnoty = ns.hodnoty + [(e, h)] -%}{%- endif -%}
            {#- O zariadení, ktoré celé mlčí, sa už písalo. -#}
            {%- if teraz - h[1] >= 604800 and (device_id(e) or e) not in ns.zariadenia -%}{%- set ns.nalezy = ns.nalezy + [('stoji ' ~ e, 'stoji', s.name)] -%}{%- endif -%}
            {%- elif h is not none -%}
            {%- set ns.hodnoty = ns.hodnoty + [(e, h)] -%}
            {%- if ('stoji ' ~ e) in bolo -%}{%- set ns.nalezy = ns.nalezy + [('stoji ' ~ e, 'drzi', s.name)] -%}{%- endif -%}
            {%- endif -%}
            {%- endfor -%}
[% if modul("prosba") %]
            {#- Batériu a zariadenie, ktoré sa neozýva, rieši s ľuďmi modul Prosba. Kým ich má v rade, do správy o údržbe nepatria.
                Čo vzdal, vráti sa sem: batériu a ticho nájde táto kontrola sama, ostatné, aj z iných modulov, zapíše Prosba. -#}
            {%- set pr = udrzba_prosieb | default({}, true) -%}
            {%- set prosi = (pr.get('rad') or {}).keys() | select('match', 'dohlad ') | map('regex_replace', '^dohlad ', '') | list -%}
            {%- set vybavene = pr.get('bolo') or {} -%}
            {%- set pn = namespace(z=[]) -%}
            {%- for kluc, druh, meno in ns.nalezy if druh in ['bateria', 'ticho', 'tyzden', 'nikdy']
                and kluc not in tiche and kluc not in bolo and kluc not in prosi and ('dohlad ' ~ kluc) not in vybavene -%}
            {%- set e = kluc.split(' ', 1)[1] -%}
            {%- set pn.z = pn.z + [{'vec': 'dohlad ' ~ kluc, 'miesto': area_id(e) or '', 'deti': false,
                'co': ('vymeniť batériu v zariadení ' if druh == 'bateria' else 'pozrieť sa na zariadenie ')
                    ~ meno | regex_replace(' [(][0-9]+ %[)]$', ''),
                'preco': {'bateria': 'Batéria je slabá.', 'ticho': 'Vyše dňa sa neozvalo.', 'tyzden': 'Vyše týždňa sa neozvalo.',
                    'nikdy': 'Zatiaľ sa neozvalo ani raz.'}[druh],
                'hotovo': ({'entita': e, 'stav': ['off']} if e.startswith('binary_sensor.') else {'entita': e, 'nad': 25})
                    if druh == 'bateria' else {}}] -%}
            {%- endfor -%}
            {%- set prosi = prosi + pn.z | map(attribute='vec') | map('regex_replace', '^dohlad ', '') | list -%}
            {%- for vec, u in (pr.get('udrzba') or {}).items() -%}
            {%- set ns.nalezy = ns.nalezy + [('prosba ' ~ vec, 'prosba', u.co)] -%}
            {%- endfor -%}
[% else %]
            {%- set pn = namespace(z=[]) -%}{%- set prosi = [] -%}
[% endif %]
            {%- for e, druh, text in [ [% for vec in obsluha.veci %][[ vec | y ]], [% endfor %]] if e not in nestrazit -%}
            {%- set kluc = 'obsluha ' ~ e -%}
            {%- set v = states(e) | float(none) -%}
            {%- set binarne = e.startswith('binary_sensor.') -%}
            {%- set platne = states(e) in ['on','off'] if binarne else v is not none and 0 <= v <= 100 -%}
            {%- set prah = [[ profil.udaje("pocasie").get("bateria",20) | float(20) ]] -%}
[% if modul("vzduch") %]
            {%- if druh == 'filter' -%}{%- set prah = states('input_number.redimo_domov_vzduch_filter') | float(10) -%}{%- endif -%}
[% endif %]
            {%- set zle = is_state(e, 'on') if binarne else platne and v <= prah -%}
            {%- set hlasit = true -%}
[% if modul("spotrebice") and profil.rola("spotrebice.vysavac") %]
            {%- set hlasit = druh != 'kos' or not is_state('input_boolean.redimo_domov_spotrebice_vysavac_hlasit','off') -%}
[% endif %]
            {%- if hlasit and (zle or (not platne and kluc in bolo)) -%}
            {%- set ns.nalezy = ns.nalezy + [(kluc, 'obsluha' if zle else 'drzi', text ~ ' (' ~ (state_attr(e,'friendly_name') or e) ~ ')')] -%}
            {%- endif -%}
            {%- endfor -%}
[% if modul("pocasie") %]
            {%- set ticho = state_attr('sensor.redimo_domov_pocasie', 'ticho') -%}
            {%- if ticho and teraz - ticho | float(teraz) >= 21600 -%}
            {%- set ns.nalezy = ns.nalezy + [('stanica', 'obsluha', 'skontrolovať spojenie meteostanice')] -%}
            {%- elif ticho is none and 'stanica' in bolo -%}
            {%- set ns.nalezy = ns.nalezy + [('stanica', 'drzi', '')] -%}
            {%- endif -%}
[% endif %]
            {%- set druhy_nalezov = [('dolezite', ''), ('obsluha', 'Treba'), ('bateria', 'Slabá batéria'),
                ('dopredu', 'Do štyroch týždňov sa minie batéria'),
                ('odhad_skace', 'Neviem odhadnúť, kedy sa minie batéria, lebo údaj skáče'),
                ('odhad_stoji', 'Neviem odhadnúť, kedy sa minie batéria, lebo údaj stojí už mesiace'), ('ticho', 'Vyše dňa bez nového údaja'),
                ('vypadava', 'Tento týždeň často vypadávalo'),
                ('tyzden', 'Vyše týždňa bez nového údaja'), ('nikdy', 'Zatiaľ bez jediného údaja'),
                ('stoji', 'Týždeň bez zmeny, údaj môže byť starý'), ('prosba', 'Ešte treba')] -%}
            {#- Keď naraz vypadne celá sieť, je to jeden nález, nie sto. -#}
            {%- for druh, _ in druhy_nalezov -%}
            {%- set x = ns.nalezy | selectattr('1', 'eq', druh) | list -%}
            {%- if x | count > 12 -%}
            {%- set ns.nalezy = ns.nalezy | rejectattr('1', 'eq', druh) | list
                + [(druh ~ ' *', druh, x[:8] | map(attribute='2') | join(', ') ~ ' a ďalšie, spolu ' ~ x | count)] -%}
            {%- endif -%}
            {%- endfor -%}
            {#- Vyriešené nálezy zabudne, aby sa pri ďalšom výskyte ohlásili znova. -#}
            {%- set trvaju = ns.nalezy | map(attribute='0') | list -%}
            {%- set z = namespace(nahlasene=[], vety=[], pozor='', videne=[], hodnoty=[], sukromne='') -%}
            {%- for kluc in bolo if kluc not in trvaju -%}{%- set z.nahlasene = z.nahlasene + [(kluc, none)] -%}{%- endfor -%}
            {%- if posli -%}
            {%- for druh, uvod in druhy_nalezov -%}
            {%- set polozky = ns.nalezy | selectattr('1', 'eq', druh) | rejectattr('0', 'in', prosi) | list -%}
            {%- set nove = polozky | rejectattr('0', 'in', bolo) | list
                + (polozky | selectattr('0', 'in', bolo) | list if now().weekday() == 6 else []) -%}
            {%- if druh != 'dolezite' -%}
            {%- set nove = nove | rejectattr('0', 'in', tiche) | list -%}
            {%- endif -%}
            {%- if nove -%}
            {#- Čo sa do správy nezmestí, príde na druhý deň. -#}
            {%- set mena = nove[:8] | map(attribute='2') | join(', ') ~ (' a ďalšie' if nove | count > 8 else '') ~ '.' -%}
            {%- if druh == 'dolezite' -%}
            {%- set jeden = nove | count == 1 and nove[0][0] != 'dolezite *' -%}
            {%- set z.pozor = ('Pozor, dlho sa neozval snímač vody, dymu alebo plynu: ' if jeden
                else 'Pozor, dlho sa neozvali snímače vody, dymu alebo plynu: ') ~ mena
                ~ (' Nemusí ' if jeden else ' Nemusia ') ~ [[ ("ťa" if tyka else "vás") | y ]] ~ ' varovať. ' ~ [[ ("Skontroluj" if tyka else "Skontrolujte") | y ]]
                ~ (' ho' if jeden else ' ich') ~ ' čo najskôr.' -%}
            {%- elif druh == 'prosba' -%}
            {%- set z.sukromne = 'Údržba domu. ' ~ uvod ~ ': ' ~ mena -%}
            {%- else -%}
            {%- set z.vety = z.vety + [uvod ~ ': ' ~ mena] -%}
            {%- endif -%}
            {#- Týždenný súhrn sa vynuluje odoslaním. Ďalšia kontrola ho nemá z telefónu zmazať ako vyriešenú poruchu. -#}
            {%- for n in nove[:8] if druh != 'vypadava' -%}{%- set z.nahlasene = z.nahlasene + [(n[0], teraz)] -%}{%- endfor -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endif -%}
            {#- Pamäť má strop. Čo sa nezmestí, posúdi podľa času, ktorý drží Home Assistant; ten sa stratí len reštartom.
                Čo je zasa v poriadku, zabudne. -#}
            {%- set z.videne = (ns.dolezite + ns.videne)[:30] -%}
            {%- set z.hodnoty = (ns.hodnoty | sort(attribute='1.1'))[:30] -%}
            {%- for e in videne if e not in z.videne | map(attribute='0') | list -%}{%- set z.videne = z.videne + [(e, none)] -%}{%- endfor -%}
            {%- for e in hodnoty if e not in z.hodnoty | map(attribute='0') | list -%}{%- set z.hodnoty = z.hodnoty + [(e, none)] -%}{%- endfor -%}
            {{ {'zmaz': bolo | length > 0 and not trvaju, 'sprava': [z.pozor, 'Údržba domu. ' ~ z.vety | join(' ') if z.vety else ''] | select | join(' '),
                'prosby': pn.z, 'sukromne': z.sukromne,
                'udrzba': ns.nalezy[:200],
                'videne': dict(z.videne), 'hodnoty': dict(z.hodnoty), 'nahlasene': dict(z.nahlasene), 'den': dnes if posli else '',
                'baterie': dict(bz.z), 'baterie_den': den if zapisat else 0,
                'vypadky': dict(vz.z), 'tyzden': teraz if tyzden == 0 or tyzdenne else 0, 'novy_tyzden': tyzdenne} }}
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.sprava != '' }}"
        then:
          [[ hlas("napis", "p.sprava", {"stitok": "dohlad_udrzba"}) | trim | indent(10) ]]
      - if: "{{ p.zmaz }}"
        then:
          [[ hlas("napis", "'clear_notification'", {"stitok": "dohlad_udrzba"}) | trim | indent(10) ]]
      # Správa, ktorá neodišla, príde o štvrť hodiny.
      - variables:
          hotovo: "{{ (p.sprava == '' and not p.zmaz) or [[ odislo("napis") ]] }}"
[% if modul("prosba") %]
      - if: "{{ p.sukromne != '' }}"
        then:
          [[ hlas("napis", "p.sukromne", {"sukromne": true, "osoby": profil.osoby | selectattr("rola", "in", ["vlastnik", "dospely"]) | map(attribute="id") | list}) | trim | indent(10) ]]
[% endif %]
      - event: redimo_domov_dohlad_zapis
        event_data:
          udrzba: "{{ p.udrzba }}"
          videne: "{{ p.videne }}"
          hodnoty: "{{ p.hodnoty }}"
          nahlasene: "{{ p.nahlasene if hotovo else ({} if p.zmaz else dict(p.nahlasene.items() | selectattr('1', 'none') | list)) }}"
          udrzba_den: "{{ p.den if hotovo else '' }}"
          baterie: "{{ p.baterie }}"
          baterie_den: "{{ p.baterie_den }}"
          # Nový týždeň výpadkov začne, až keď správa o predošlom odišla.
          vypadky: "{{ p.vypadky if hotovo else {} }}"
          tyzden: "{{ p.tyzden if hotovo or not p.novy_tyzden else 0 }}"
[% if modul("prosba") %]
      - repeat:
          for_each: "{{ p.prosby }}"
          sequence:
            [[ prosba() | trim | indent(12) ]]
[% endif %]

  # Výpadky: zariadenie, ktoré celé zmizlo. Vynechá to, čo je v dom.nehlasit, telefóny, vysávače a kosačky, ktoré odchádzajú
  # z dosahu samy, a prehrávače bez údaja o signáli, lebo televízor po vypnutí zmizne bežne. Samostatná entita bez zariadenia
  # sa ráta, len keď má batériu alebo signál. Keď do minúty zmiznú aspoň tri, alebo desať minút po štarte Home Assistanta, je to
  # reštart routera či Home Assistanta a nepočíta sa. Zmiznutie a návrat zapíše hneď pri zmene stavu, minútová kontrola je
  # poistka. O tom, čo vypadáva často, píše údržba.
  - id: redimo_domov_dohlad_vypadky
    alias: "Dohľad: zariadenia, ktoré vypadávajú"
    description: "Počíta, koľkokrát a ako dlho zariadenie zmizlo. Hromadný výpadok po reštarte routera alebo Home Assistanta sa neráta."
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: event
        event_type: state_changed
        id: zmena
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
        id: start
    conditions:
      # Zmena stavu je zmiznutie alebo návrat celého zariadenia, len keď ostatné jeho časti už chýbajú.
      - >-
        {%- set d = trigger.event.data if trigger.id == 'zmena' else none -%}
        {%- set ns = namespace(ide=d is none) -%}
        {%- if d is not none -%}
        {%- set zo = d.old_state.state if d.old_state else '' -%}
        {%- set na = d.new_state.state if d.new_state else '' -%}
        {%- if zo != na and 'unavailable' in [zo, na] -%}
        {%- set z = device_id(d.entity_id) -%}
        {%- set ns.ide = true -%}
        {%- for e in (device_entities(z) if z else []) if e != d.entity_id and states[e] is not none
            and states(e) != 'unavailable' -%}
        {%- set ns.ide = false -%}
        {%- endfor -%}
        {%- endif -%}
        {%- endif -%}
        {{ ns.ide }}
    actions:
      - variables:
          nestrazit: [[ roly("dom.nehlasit") | y ]]
          p: >-
            {%- set pam = state_attr('sensor.redimo_domov_dohlad', 'vypadky') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set start = teraz if trigger.id == 'start' else state_attr('sensor.redimo_domov_dohlad', 'start') | int(0) -%}
            {#- Pri zmene stavu je nový výpadok len zariadenie, ktoré práve celé zmizlo; minútová kontrola vezme všetky. -#}
            {%- set u = trigger.event.data if trigger.id == 'zmena' else none -%}
            {%- set kto = (device_id(u.entity_id) or u.entity_id) if u is not none and u.new_state
                and u.new_state.state == 'unavailable' else '' -%}
            {%- set hromadne = state_attr('sensor.redimo_domov_dohlad', 'hromadne') | float(0) -%}
            {%- set ns = namespace(von=[], videne=[], nove=[], naraz=[], zapis=[]) -%}
            {%- for s in states if s.state == 'unavailable' and not s.attributes.get('restored') -%}
            {%- set z = device_id(s.entity_id) -%}
            {%- if (z or s.entity_id) not in ns.videne -%}
            {%- set ns.videne = ns.videne + [z or s.entity_id] -%}
            {%- set m = namespace(von=true, bateria=false, signal=false, ine=false, hra=false, od=0) -%}
            {%- for d in (device_entities(z) if z else [s.entity_id]) if states[d] is not none -%}
            {%- if states(d) != 'unavailable' -%}{%- set m.von = false -%}{%- endif -%}
            {%- set m.od = [m.od, states[d].last_changed.timestamp()] | max -%}
            {%- if state_attr(d, 'device_class') == 'battery' -%}{%- set m.bateria = true -%}{%- endif -%}
            {%- if state_attr(d, 'device_class') == 'signal_strength' or d is match('.*_(linkquality|lqi|rssi)$') -%}
            {%- set m.signal = true -%}
            {%- endif -%}
            {%- if d in nestrazit or d is match('(device_tracker|vacuum|lawn_mower)[.]') -%}{%- set m.ine = true -%}{%- endif -%}
            {%- if d is match('media_player[.]') -%}{%- set m.hra = true -%}{%- endif -%}
            {%- endfor -%}
            {%- if m.von and (m.od > hromadne or (pam.get(z or s.entity_id) or [0])[0] or kto == (z or s.entity_id))
                and not m.ine and (m.signal or not m.hra and (z or m.bateria)) -%}{%- set ns.von = ns.von + [z or s.entity_id] -%}{%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {#- Nedávne zmiznutia držia aj stav pred výpadkom. Po návrate sa tak dá vrátiť aj započítaná dĺžka.
                Po hromadnom výpadku stačí jeho čas a tri posledné zmiznutia. Staré výpadky minútová kontrola preskočí. -#}
            {%- set pred = state_attr('sensor.redimo_domov_dohlad', 'nedavne') or {} -%}
            {%- for k in ns.von if not (pam.get(k) or [0])[0] and (u is none or k == kto) -%}
            {%- set ns.nove = ns.nove + [k] -%}
            {%- endfor -%}
            {%- set ns.naraz = ns.nove -%}
            {%- for k, r in pred.items() if teraz - r[0] <= 60 and k not in ns.nove -%}
            {%- set ns.naraz = ns.naraz + [k] -%}
            {%- endfor -%}
            {%- set spolu = ns.naraz | count >= 3 or teraz - start < 600 -%}
            {%- set n = namespace(z=[]) -%}
            {%- for k in ns.naraz -%}
            {%- set od = teraz if k in ns.nove else pred[k][0] -%}
            {%- set povodne = pam.get(k) if k in ns.nove else pred[k][1] -%}
            {%- set n.z = n.z + [(k, [od, povodne])] -%}
            {%- if spolu and pam.get(k) != povodne -%}
            {%- set ns.zapis = ns.zapis + [(k, povodne)] -%}
            {%- elif not spolu and k in ns.nove -%}
            {%- set r = povodne or [0, 0, 0] -%}
            {%- set ns.zapis = ns.zapis + [(k, [teraz, r[1] + 1, r[2]])] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for k, r in pam.items() if r[0] and k not in ns.von and not (spolu and k in ns.naraz) -%}
            {%- set ns.zapis = ns.zapis + [(k, [0, r[1], r[2] + teraz - r[0]] if r[1] else none)] -%}
            {%- endfor -%}
            {%- set posledne = dict((n.z | sort(attribute='1.0', reverse=true))[:3]) -%}
            {{ {'zapis': dict(ns.zapis), 'nedavne': posledne, 'zmena': posledne != pred,
                'hromadne': now().timestamp() if spolu and ns.nove else 0, 'start': teraz if trigger.id == 'start' else 0} }}
      - condition: template
        value_template: "{{ p.zapis | count > 0 or p.zmena or p.hromadne or p.start > 0 }}"
      - event: redimo_domov_dohlad_zapis
        event_data:
          vypadky: "{{ p.zapis }}"
          nedavne: "{{ p.nedavne }}"
          hromadne: "{{ p.hromadne }}"
          start: "{{ p.start }}"

  # Voda tečie vyše dvadsať minút, nikto nie je doma a nepolieva sa ani neperie: napíše hneď, aj v noci, raz za jedno tečenie.
  # Vodomer tečie, keď mu pribudla hodnota, a ešte desať minút potom; prietokomer, kým ukazuje viac ako nulu.
  - id: redimo_domov_dohlad_voda
    alias: "Dohľad: voda tečie a nikto nie je doma"
    description: "Keď voda tečie vyše dvadsať minút a nikto nie je doma, napíše to hneď a ponúkne zatvoriť uzáver vody."
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    actions:
      - variables:
          nestrazit: [[ roly("dom.nehlasit") | y ]]
          merace: >-
            {{ ([[ vodomery | y ]] + states.sensor | selectattr('attributes.device_class', 'defined')
                | selectattr('attributes.device_class', 'eq', 'water') | map(attribute='entity_id') | list)
               | unique | reject('in', nestrazit) | list }}
      - condition: template
        value_template: "{{ merace | count > 0 }}"
      - variables:
          p: >-
            {%- from 'redimo_domov.jinja' import niekto_doma -%}
            {%- set pam = state_attr('sensor.redimo_domov_dohlad', 'voda') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set ns = namespace(zmena=[], hlas=[], od=0, z=[], polieva=false) -%}
            {%- for e in merace if states[e] is not none and states(e) | float(none) is not none -%}
            {%- set s = states[e] -%}
            {%- set x = s.state | float -%}
            {%- set r = pam.get(e) -%}
            {%- set prietok = s.attributes.get('device_class') == 'volume_flow_rate'
                or (s.attributes.get('unit_of_measurement') or '') is search('/(s|min|h)$') -%}
            {%- set tecie = x > 0 if prietok else r is not none and x > r.v -%}
            {%- set z = teraz if tecie else r.z if r is not none else 0 -%}
            {%- set od = (r.od if r is not none and r.od else teraz) if tecie
                else r.od if r is not none and r.od and teraz - z <= 600 else 0 -%}
            {%- set n = {'v': 0 if prietok else x, 'z': z, 'od': od, 'h': r.h if r is not none else 0} -%}
            {%- set ns.z = ns.z + [(e, n)] -%}
            {%- if n != r -%}{%- set ns.zmena = ns.zmena + [e] -%}{%- endif -%}
            {#- Záporné h: tlačidlo pod správou o tomto tečení už niekto použil. -#}
            {%- if od and teraz - od >= 1200 and n.h | abs != od -%}
            {%- set ns.hlas = ns.hlas + [e] -%}{%- set ns.od = [ns.od, od] | max -%}
            {%- endif -%}
            {%- endfor -%}
            {#- Polievanie a pranie vodu míňajú, aj keď nikto nie je doma, a ešte desať minút po nich. -#}
[% if modul("zavlaha") %]
            {%- for b in states.input_boolean | selectattr('object_id', 'match', 'redimo_domov_zavlaha_okruh_[0-9]+_bezi$')
                if b.state == 'on' or (now() - b.last_changed).total_seconds() < 600 -%}
            {%- set ns.polieva = true -%}
            {%- endfor -%}
[% endif %]
[% if modul("spotrebice") %]
            {%- set stroje = state_attr('sensor.redimo_domov_spotrebice', 'stroje') or {} -%}
            {%- for k in ['pracka', 'umyvacka'] if (stroje.get(k) or {}).get('od')
                or teraz - ((stroje.get(k) or {}).get('koniec') or 0) | int(0) < 600 -%}
            {%- set ns.polieva = true -%}
            {%- endfor -%}
[% endif %]
            {%- set hlasit = ns.hlas | count > 0 and niekto_doma() != 'true' and not ns.polieva -%}
[% if ponuka %]
            {%- set ponuknut = hlasit and states('[[ uzaver ]]') not in ['closed', 'closing'] -%}
[% else %]
            {%- set ponuknut = false -%}
[% endif %]
            {{ {'nove': dict(ns.z), 'zmena': ns.zmena, 'hlas': ns.hlas if hlasit else [], 'od': ns.od,
                'sprava': ('Voda tečie už vyše dvadsať minút a nikto nie je doma. Ak sa nepolieva ani nepracuje spotrebič, môže to byť '
                    ~ 'prasknutá hadica. ' ~ ([[ ("Mám zatvoriť hlavný uzáver vody? Potvrď to tlačidlom pod správou." if tyka
                    else "Mám zatvoriť hlavný uzáver vody? Potvrďte to tlačidlom pod správou.") | y ]] if ponuknut
                    else 'Hlavný uzáver vody je zatvorený.' if states([[ (uzaver or "") | y ]]) in ['closed', 'closing']
                    else 'Ak je to únik, ' ~ [[ zatvorte | y ]] ~ ' hlavný uzáver vody.')) if hlasit else '',
                'tlacidla': [{'action': 'REDIMO_DOMOV_DOHLAD_ZATVOR_' ~ ns.od, 'title': 'Zatvoriť vodu'}] if ponuknut else []} }}
      - condition: template
        value_template: "{{ p.zmena | count > 0 or p.sprava != '' }}"
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.sprava != '' }}"
        then:
          [[ hlas("napis", "p.sprava", vyrazy={"tlacidla": "p.tlacidla", "cislo": "p.od"}) | trim | indent(10) ]]
      # Za ohlásené platí, až keď správa naozaj odišla; inak sa o minútu skúsi znova.
      - event: redimo_domov_dohlad_zapis
        event_data:
          voda: >-
            {%- set ok = p.sprava != '' and [[ odislo("napis") ]] -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for e, n in p.nove.items() if e in p.zmena or ok and e in p.hlas -%}
            {%- set ns.z = ns.z + [(e, dict(n, h=n.od) if ok and e in p.hlas else n)] -%}
            {%- endfor -%}
            {{ dict(ns.z) }}
[% if ponuka %]

  # Človek potvrdil tlačidlom pod správou o tečúcej vode. Tlačidlo platí, kým ním uzáver nezatvorí, a len kým to isté tečenie trvá. Stlačiť ho smie len
  # vlastník alebo dospelý, ktorého dom spozná podľa účtu; dieťa, hosť a neznámy účet nie. Napíše, ako to dopadlo.
  - id: redimo_domov_dohlad_zatvor
    alias: "Dohľad: zatvoriť vodu tlačidlom"
    description: "Zatvorí hlavný uzáver vody, len keď to človek potvrdil tlačidlom pod správou o tečúcej vode, a napíše, ako to dopadlo."
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: event
        event_type: mobile_app_notification_action
    conditions:
      - "{{ (trigger.event.data.get('action') or '') is string and (trigger.event.data.get('action') or '').startswith('REDIMO_DOMOV_DOHLAD_ZATVOR_') }}"
    actions:
      - variables:
          p: >-
            {%- set teraz = now().timestamp() | int -%}
            {%- set znacka = trigger.event.data.action.split('_') | last | int(0) -%}
            {%- set pam = state_attr('sensor.redimo_domov_dohlad', 'voda') or {} -%}
            {%- set ucet = trigger.event.context.user_id if trigger.event.context is defined else none -%}
            {%- set ludia = [[ ludia.kto | y ]] -%}
            {%- set k = namespace(id='', smie=false, nesmie=false) -%}
            {%- for s in states.person if ucet and s.attributes.get('user_id') == ucet -%}
            {%- for e in [s.entity_id] + (s.attributes.get('device_trackers') or []) | list -%}
            {%- if e in [[ nesmu | y ]] -%}{%- set k.nesmie = true -%}{%- endif -%}
            {%- if e in [[ smu | y ]] -%}{%- set k.smie = true -%}{%- endif -%}
            {%- if e in ludia -%}{%- set k.id = ludia[e] -%}{%- endif -%}
            {%- endfor -%}
            {%- endfor -%}
            {#- Platí len tlačidlo k tečeniu, ktoré stále trvá a pri ktorom ešte nikto nestlačil. -#}
            {%- set platna = znacka > 0 and teraz - znacka < 86400
                and pam.values() | selectattr('od', 'eq', znacka) | selectattr('h', 'eq', znacka) | list | count > 0 -%}
            {{ {'smie': k.smie and not k.nesmie, 'platna': platna, 'komu': k.id, 'znacka': znacka,
                'zavri': k.smie and not k.nesmie and platna and states('[[ uzaver ]]') not in ['closed', 'closing']} }}
      - if: "{{ p.zavri }}"
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_dohlad_zatvor_vodu
          - wait_template: "{{ is_state('[[ uzaver ]]', 'closed') }}"
            timeout: 30
            continue_on_timeout: true
          # Až zatvorený uzáver tlačidlo minie. Potom ho druhé stlačenie nezatvorí, ani keď ho medzitým niekto otvoril. Keď sa
          # nezatvoril alebo sa beh prerušil, tlačidlo platí ďalej.
          - if: "{{ is_state('[[ uzaver ]]', 'closed') }}"
            then:
              - event: redimo_domov_dohlad_zapis
                event_data:
                  voda: >-
                    {%- set ns = namespace(z=[]) -%}
                    {%- for e, r in (state_attr('sensor.redimo_domov_dohlad', 'voda') or {}).items() if r.h == p.znacka -%}
                    {%- set ns.z = ns.z + [(e, dict(r, h=-r.h))] -%}
                    {%- endfor -%}
                    {{ dict(ns.z) }}
      - variables:
          veta: >-
            {%- set u = states('[[ uzaver ]]') -%}
            {%- if not p.smie -%}[[ ("Vodu zatvoriť nemôžeš, požiadaj dospelého." if tyka else "Vodu zatvoriť nemôžete, požiadajte dospelého.") | safe ]]
            {%- elif u == 'closed' -%}Hlavný uzáver vody je zatvorený.
            {%- elif u == 'closing' -%}Hlavný uzáver vody sa zatvára.
            {%- elif not p.platna -%}Táto ponuka už neplatí, uzáver vody som nechala tak.
            {%- else -%}[[ ("Hlavný uzáver vody sa nezatvoril, " ~ zatvorte ~ " ho ručne.") | safe ]]
            {%- endif -%}
      [[ hlas("napis", "veta", vyrazy={"osoby": "[p.komu] if p.komu else []", "sukromne": "p.komu != ''"}) | trim | indent(6) ]]
[% endif %]
[% if elektromer %]

  # Elektrina: spotreba od polnoci do piatej. Prvé dva týždne sa dom len učí, potom raz ráno napíše, keď bola noc aspoň o polovicu
  # a o pol kilowatthodiny nad bežnou. Bežná noc je stredná z posledných štrnástich.
  - id: redimo_domov_dohlad_elektrina
    alias: "Dohľad: nočná spotreba elektriny"
    description: "Zmeria spotrebu od polnoci do piatej a keď je výrazne nad bežnou nocou, ráno raz napíše. Prvé dva týždne sa len učí."
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    variables:
      nestrazit: [[ roly("dom.nehlasit") | y ]]
    conditions:
      - >-
        {{ not ([[ nehlasi(elektromer | y) ]]) }}
    actions:
      - variables:
          p: >-
            {%- from 'redimo_domov.jinja' import je_noc -%}
            {%- set m = state_attr('sensor.redimo_domov_dohlad', 'elektrina') or {} -%}
            {%- set s = states['[[ elektromer ]]'] -%}
            {%- set x = s.state | float(none) if s is not none else none -%}
            {%- set kwh = x * {'Wh': 0.001, 'MWh': 1000}.get(s.attributes.get('unit_of_measurement'), 1) if x is not none else none -%}
            {%- set dnes = now().strftime('%Y-%m-%d') -%}
            {%- set n = namespace(z={}) -%}
            {%- if now().hour == 0 and now().minute < 15 and m.get('den') != dnes and kwh is not none -%}
            {%- set n.z = {'den': dnes, 'od': kwh, 'noc': '', 'sprava': ''} -%}
            {%- elif now().hour >= 5 and m.get('den') == dnes and m.get('noc') == '' and m.get('od') is number and kwh is not none -%}
            {%- set noc = (kwh - m.od) | round(2) -%}
            {%- set noci = m.get('noci') or [] -%}
            {%- set bezna = (noci | sort)[noci | count // 2] if noci | count >= 14 else none -%}
            {#- Vymenený alebo vynulovaný elektromer nie je noc. -#}
            {%- if 0 <= noc < 1000 -%}
            {%- set n.z = {'noc': noc, 'noci': (noci + [noc])[-14:], 'sprava': ('V noci od polnoci do piatej sa minulo '
                ~ ('%.1f' | format(noc)) | replace('.', ',') ~ ' kWh elektriny, bežná noc má okolo '
                ~ ('%.1f' | format(bezna)) | replace('.', ',') ~ ' kWh. Možno niečo ostalo zapnuté.')
                if bezna is not none and noc >= 1.5 * bezna and noc - bezna >= 0.5 else ''} -%}
            {%- else -%}{%- set n.z = {'noc': 'x'} -%}
            {%- endif -%}
            {%- endif -%}
            {%- set sprava = n.z.get('sprava', m.get('sprava', '')) -%}
            {#- Správa patrí len k dnešnej noci. Tá, ktorá ostala z inej noci, napríklad kým bol elektromer v dom.nehlasit, sa zahodí. -#}
            {%- set dnesna = n.z.get('den', m.get('den')) == dnes -%}
            {{ {'z': n.z, 'posli': sprava if sprava and dnesna and je_noc() != 'true' and 5 <= now().hour < 12 else '',
                'zahod': sprava != '' and (now().hour >= 12 or not dnesna)} }}
      - condition: template
        value_template: "{{ p.z | count > 0 or p.posli != '' or p.zahod }}"
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.posli != '' }}"
        then:
          [[ hlas("napis", "p.posli") | trim | indent(10) ]]
      # Správa, ktorá neodišla, sa o minútu skúsi znova, najdlhšie do obeda.
      - event: redimo_domov_dohlad_zapis
        event_data:
          elektrina: >-
            {{ dict(p.z, **({'sprava': ''} if p.zahod or p.posli != '' and [[ odislo("napis") ]] else {})) }}
[% endif %]


script:
[% if zatvara %]
  redimo_domov_dohlad_zatvor_vodu:
    alias: "Dohľad: zatvor hlavný uzáver vody"
    icon: mdi:water-off
    mode: restart
    sequence:
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel(true) }}"
      - action: valve.close_valve
        target:
          entity_id: [[ uzaver ]]

[% endif %]
  redimo_domov_dohlad_stav:
    alias: "Zisti, či je doma všetko v poriadku"
    description: >-
      Vráti, čo práve hlásia snímače nebezpečenstva, dvere, okná a mrazničky, a povie aj to, na čo dom nevidí.
      Nič nemení a nič nestíši.
    icon: mdi:shield-check
    mode: parallel
    max: 5
    variables:
[[ zoznamy() | indent(6, true) ]]
    sequence:
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import kde, teplota_slovom, zoznam_slovom -%}
            {%- set hodnoty = state_attr('sensor.redimo_domov_dohlad', 'hodnoty') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set ns = namespace(zle=[], nevidim=[], nestrazim=[], baterie=[], t=0, hranica=0, zmena=0) -%}
            {%- for druh, co in [('plyn', 'uniká plyn'), ('co', 'oxid uhoľnatý'), ('dym', 'dym'), ('voda', 'voda na zemi')] -%}
            {%- for e, d in snimace.items() if d == druh and states(e) == 'on' -%}
            {%- set m = kde(area_id(e)) | string -%}
            {%- set ns.zle = ns.zle + ['Pozor, ' ~ co ~ (' ' ~ m if m else ', hlási snímač ' ~ states[e].name) ~ '.'] -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- set chladenie = [] -%}
[% if mraznicky %]
            {%- set chladenie = chladenie + [('Mraznička', mraznicky, states('input_number.redimo_domov_dohlad_mraznicka') | float(-10))] -%}
[% endif %]
[% if chladnicky %]
            {%- set chladenie = chladenie + [('Chladnička', chladnicky, states('input_number.redimo_domov_dohlad_chladnicka') | float(8))] -%}
[% endif %]
            {%- for co, zoznam, prah in chladenie -%}
            {%- for e in zoznam -%}
            {%- set t = states(e) | float(none) -%}
            {%- if t is not none and state_attr(e, 'unit_of_measurement') == '°C' and t > prah -%}
            {%- set ns.zle = ns.zle + [co ~ ' je príliš teplá, ukazuje ' ~ teplota_slovom(t) ~ '.'] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- for e in garaze if states(e) in ['on', 'open', 'opening'] -%}
            {%- if loop.first -%}{%- set ns.zle = ns.zle + ['Garáž je otvorená.'] -%}{%- endif -%}
            {%- endfor -%}
            {%- for e in vchody if states(e) == 'on' -%}
            {%- if loop.first -%}{%- set ns.zle = ns.zle + ['Vchodové dvere sú otvorené.'] -%}{%- endif -%}
            {%- endfor -%}
            {%- set otvorene = namespace(z=[]) -%}
            {%- for e in okna if states(e) == 'on' -%}
            {%- set m = kde(area_id(e)) | string -%}
            {%- set otvorene.z = otvorene.z + [m if m else states[e].name] -%}
            {%- endfor -%}
            {%- if otvorene.z -%}{%- set ns.zle = ns.zle + ['Otvorené okno: ' ~ zoznam_slovom(otvorene.z | unique) ~ '.'] -%}{%- endif -%}
            {%- set baterie = (states.sensor | list + states.binary_sensor | list) | selectattr('attributes.device_class', 'defined')
                | selectattr('attributes.device_class', 'eq', 'battery') | map(attribute='entity_id') | list -%}
            {%- for e in (snimace.keys() | list + mraznicky + chladnicky + vchody + garaze + okna
                + [[ ([uzaver] if uzaver else []) | y ]]) | unique -%}
            {%- set s = states[e] -%}
            {%- set slepy = s is none or s.state in ['unavailable', 'unknown'] -%}
            {%- if not slepy -%}
            {%- set z = device_id(e) -%}
            {%- set ns.t = (s.last_reported | default(s.last_updated)).timestamp() | int -%}
            {%- for d in (device_entities(z) if z else []) if states(d) not in ['unavailable', 'unknown'] and states[d] is not none -%}
            {%- set ns.t = [ns.t, (states[d].last_reported | default(states[d].last_updated)).timestamp() | int] | max -%}
            {%- endfor -%}
            {%- set casti = device_entities(z) if z else [e] -%}
[[ hranica() | trim | indent(12, true) ]]
            {%- set slepy = teraz - ns.t >= ns.hranica and casti | select('in', baterie) | list | count > 0 -%}
            {%- endif -%}
            {%- if slepy -%}{%- set ns.nevidim = ns.nevidim + [s.name if s is not none else e] -%}{%- endif -%}
            {%- endfor -%}
            {%- for e, h in hodnoty.items() if states(e) == h[0] and teraz - h[1] >= 604800 -%}
            {%- set ns.nevidim = ns.nevidim + [states[e].name ~ ' (údaj sa týždeň nezmenil)'] -%}
            {%- endfor -%}
            {%- for s in states.sensor | list + states.binary_sensor | list
                if s.attributes.get('device_class') == 'battery' and s.entity_id not in nestrazit -%}
            {%- set z = device_id(s.entity_id) -%}
            {%- if not (z and device_entities(z) | select('match', '(device_tracker|vacuum|lawn_mower)[.]') | list)
                and not ([[ nehlasi("s.entity_id") ]])
                and (s.state == 'on' if s.domain == 'binary_sensor' else (s.state | float(100)) < 15) -%}
            {%- set ns.baterie = ns.baterie + [s.name | regex_replace('(?i)[ _]*(batéria|bateria|battery)( level)?$', '')] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for d, co in [('voda', 'vodu'), ('dym', 'dym'), ('plyn', 'plyn'), ('co', 'oxid uhoľnatý')]
                if d not in snimace.values() | list -%}
            {%- set ns.nestrazim = ns.nestrazim + [co] -%}
            {%- endfor -%}
            {%- if not mraznicky -%}{%- set ns.nestrazim = ns.nestrazim + ['mrazničku'] -%}{%- endif -%}
            {%- set vety = ns.zle -%}
            {%- if ns.nevidim -%}
            {%- set vety = vety + [('' if ns.zle else 'Neviem to povedať o všetkom. ') ~ 'Nevidím na: ' ~ ns.nevidim[:5] | join(', ')
                ~ (' a ďalšie' if ns.nevidim | count > 5 else '') ~ '.'] -%}
            {%- elif not ns.zle -%}
            {%- set vety = ['V tom, čo strážim, je všetko v poriadku.' if snimace or mraznicky or chladnicky or vchody or garaze or okna
                else 'Neviem to povedať, nemám tu žiadny snímač, ktorý by som strážila.'] -%}
            {%- endif -%}
            {%- if ns.baterie -%}{%- set vety = vety + ['Slabú batériu má: ' ~ ns.baterie[:5] | join(', ') ~ '.'] -%}{%- endif -%}
            {%- if ns.nestrazim -%}{%- set vety = vety + ['Nemám snímač na ' ~ zoznam_slovom(ns.nestrazim) ~ ', to nestrážim.'] -%}{%- endif -%}
            {{ {'ok': not ns.zle and not ns.nevidim, 'veta': vety | join(' ')} }}
      - stop: "Hotovo."
        response_variable: vysledok

  # Ktoré batérie sa čoskoro minú: slabé teraz, odhad do štyroch týždňov a pri ktorých odhad nevie, lebo údaj skáče alebo stojí.
  redimo_domov_dohlad_baterie:
    alias: "Redimo Domov: ktoré batérie sa minú"
    mode: parallel
    max: 5
    variables:
      nestrazit: [[ roly("dom.nehlasit") | y ]]
    sequence:
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import pocet_slovom, zoznam_slovom -%}
            [[ baterie() | trim | indent(12) ]]
            {%- set zaznamy = state_attr('sensor.redimo_domov_dohlad', 'baterie') or {} -%}
            {%- set den = (now().timestamp() / 86400) | int -%}
            {%- set ns = namespace(slabe=[], skoro=[], skace=[], stoji=[], malo=false) -%}
            {%- for e in bat.z -%}
            {%- set s = states[e] -%}
            {%- set v = s.state | float(none) -%}
            {%- set r = zaznamy.get(e) -%}
            {%- set meno = [[ bez_baterie("s.name") ]] -%}
            {%- if s.state == 'on' and e.startswith('binary_sensor.') or v is not none and v < 15 -%}
            {%- set ns.slabe = ns.slabe + [meno] -%}
            {%- elif r is not none and v is not none -%}
            [[ odhad() | trim | indent(12) ]]
            {%- if od.dni is not none and od.dni < 28 -%}
            [[ typ() | trim | indent(12) ]]
            {%- set ns.skoro = ns.skoro + [(od.dni, meno ~ ' asi o ' ~ pocet_slovom(od.dni, 'deň', 'dni', 'dní', 'm')
                ~ (' (' ~ bt.t ~ ')' if bt.t else ''))] -%}
            {%- elif od.preco in ['skace', 'stoji'] -%}
            {%- set ns.skace = ns.skace + ([meno] if od.preco == 'skace' else []) -%}
            {%- set ns.stoji = ns.stoji + ([meno] if od.preco == 'stoji' else []) -%}
            {%- elif od.preco == 'malo' -%}{%- set ns.malo = true -%}
            {%- endif -%}
            {#- Batéria bez záznamu (nad 60 % sa nezapisuje) nemá tempo poklesu, odhad o nej nie je. -#}
            {%- elif v is not none -%}{%- set ns.malo = true -%}
            {%- endif -%}
            {%- endfor -%}
            {%- set vety = (['Už teraz je slabá batéria: ' ~ zoznam_slovom(ns.slabe[:5]) ~ '.'] if ns.slabe else [])
                + (['Do štyroch týždňov sa minie batéria: ' ~ zoznam_slovom((ns.skoro | sort(attribute='0'))[:5]
                    | map(attribute='1') | list) ~ '.'] if ns.skoro else [])
                + (['Neviem odhadnúť, lebo údaj skáče: ' ~ zoznam_slovom(ns.skace[:5]) ~ '.'] if ns.skace else [])
                + (['Neviem odhadnúť, lebo údaj stojí už mesiace: ' ~ zoznam_slovom(ns.stoji[:5]) ~ '.'] if ns.stoji else []) -%}
            {%- if not ns.slabe and not ns.skoro -%}
            {%- set vety = ['Podľa mojich záznamov sa do štyroch týždňov žiadna batéria nemá minúť.' if bat.z
                else 'Nevidím žiadne zariadenie, ktoré by hlásilo batériu.'] + vety -%}
            {%- endif -%}
            {%- if ns.malo -%}{%- set vety = vety + ['Pri niektorých ešte nemám dosť záznamov.'] -%}{%- endif -%}
            {{ {'veta': vety | join(' ')} }}
      - stop: "Hotovo."
        response_variable: vysledok

  # Stíši len to, čo práve znie. Zámerne ho nemá AI: poplach smie stíšiť iba človek.
  redimo_domov_dohlad_viem:
    alias: "Redimo Domov: viem o tom"
    mode: queued
    max: 5
    sequence:
      - variables:
          p: >-
            {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
            {%- set pam = state_attr('sensor.redimo_domov_dohlad', 'poplachy') or {} -%}
            {%- set viem = state_attr('sensor.redimo_domov_dohlad', 'viem') or {} -%}
            {%- set veci = state_attr('sensor.redimo_domov_dohlad', 'veci') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set mena = {'voda': 'vodu', 'dym': 'dym', 'plyn': 'plyn', 'co': 'oxid uhoľnatý'} -%}
            {%- set ns = namespace(viem=[], co=[], trva=[], veci=[]) -%}
            {%- for e, r in pam.items() if states(e) != 'off' -%}
            {%- set text = mena[r.druh] ~ ('' if r.kde[0] == ',' else ' ') ~ r.kde -%}
            {%- if viem.get(e) != r.od and teraz - r.od < 3600 -%}
            {%- set ns.viem = ns.viem + [(e, r.od)] -%}
            {%- set ns.co = ns.co + [text] -%}
            {%- else -%}{%- set ns.trva = ns.trva + [text] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for k, r in veci.items() if not r.h -%}{%- set ns.veci = ns.veci + [(k, dict(r, h=true))] -%}{%- endfor -%}
            {%- if ns.co -%}
            {%- set veta = 'Dobre, už to neopakujem: ' ~ zoznam_slovom(ns.co) ~ '. Nebezpečenstvo tým nepominulo.' -%}
            {%- elif ns.trva -%}
            {%- set veta = 'Teraz nič neopakujem, ale snímače stále hlásia ' ~ zoznam_slovom(ns.trva) ~ '.' -%}
            {%- else -%}
            {%- set veta = 'Dobre.' if ns.veci else 'Teraz nič nehlásim.' -%}
            {%- endif -%}
            {{ {'viem': dict(ns.viem), 'veci': dict(ns.veci), 'veta': veta} }}
      - event: redimo_domov_dohlad_zapis
        event_data:
          viem: "{{ p.viem }}"
          veci: "{{ p.veci }}"
      - variables:
          vysledok:
            veta: "{{ p.veta }}"
      - stop: "Hotovo."
        response_variable: vysledok

  # Skúška nanečisto (redimo_domov_nanecisto): čo dohľad sám urobí v noci (kedy noc) a pri odchode (kedy odchod). Nič nemení.
  redimo_domov_dohlad_nanecisto:
    alias: "Redimo Domov: dohľad nanečisto"
    mode: parallel
    max: 5
    variables:
[[ zoznamy() | indent(6, true) ]]
    sequence:
      - variables:
          vysledok:
            veta: >-
              {%- from 'redimo_domov.jinja' import vypnute_dnes -%}
              {%- set bez_okien = vypnute_dnes('okna') == 'true' -%}
              {%- set v = [] -%}
              {%- if kedy == 'noc' and [[ noc_pise() ]] -%}
              {%- set v = v + ['Keď sa dom uloží spať, napíšem, čo ostalo otvorené alebo odomknuté'
                  ~ (', okná vynechám, sú na dnes vypnuté.' if bez_okien and okna else '.')] -%}
              {%- endif -%}
[% if not modul("odchod") %]
              {%- if kedy == 'odchod' and okna and not bez_okien -%}
              {%- set v = v + ['Keď nikto nebude doma a ostane otvorené okno, napíšem do telefónu.'] -%}
              {%- endif -%}
[% endif %]
              {%- if kedy in ['noc', 'odchod'] and snimace -%}
              {%- set v = v + ['Vodu, dym a plyn strážim stále, to sa vypnúť nedá.'] -%}
              {%- endif -%}
              {{ v | join(' ') }}
      - stop: "Hotovo."
        response_variable: vysledok

intent_script:
  # So samokontrolou je odpoveď jedna: k snímačom pridá, či ide hlas a čo našla nočná kontrola.
  RedimoDomovDohladStav:
    action:
      - action: script.redimo_domov_[[ "samokontrola" if modul("samokontrola") else "dohlad" ]]_stav
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Neviem, stav domu sa mi nepodarilo zistiť.' }}"
  RedimoDomovDohladViem:
    action:
      - action: script.redimo_domov_dohlad_viem
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Upozornenie sa mi nepodarilo stíšiť.' }}"
  RedimoDomovDohladBaterie:
    action:
      - action: script.redimo_domov_dohlad_baterie
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Batérie sa mi teraz nepodarilo pozrieť.' }}"
  RedimoDomovDohladNocZapni:
    action:
      - action: input_boolean.turn_on
        target:
          entity_id: input_boolean.redimo_domov_dohlad_noc
    speech:
      text: [[ ("Dobre, keď na noc ostane niečo otvorené, večer " ~ ("ti" if tyka else "vám") ~ " to raz napíšem.") | y ]]
  RedimoDomovDohladNocVypni:
    action:
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.redimo_domov_dohlad_noc
    speech:
      text: "Dobre, čo ostalo na noc otvorené, už písať nebudem."
