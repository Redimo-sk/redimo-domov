[# Odchod a príchod. Roly: svetla.prichod, svetla.nezhasinat, svetla.pohyb_<izba>, tv.televizory, dvere.vchod,
   dvere.garaz, odchod.kontrola, dom.nehlasit, pocasie.dazd. Prítomnosť je z osôb v profile. #]
[% set osoby = profil.osoby | rejectattr("rola", "equalto", "host") | selectattr("pritomnost") | map(attribute="pritomnost") | list %]
[% set hostia = profil.osoby | selectattr("rola", "equalto", "host") | selectattr("pritomnost") | map(attribute="pritomnost") | list %]
[# Keď prítomnosť nemá nikto z domácnosti, odchod je len na povel. #]
[% set sleduje = osoby | length > 0 %]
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
[# Prázdny dom podľa telefónov aspoň toľko sekúnd. Neznámy telefón člena znamená, že doma je. #]
[% macro prazdny(sekundy) %]
{%- set p = namespace(dom=true) -%}
{%- for o in [[ osoby | y ]] if states(o) in ['home', 'on', 'unknown', 'unavailable']
    or (now() - states[o].last_changed).total_seconds() < [[ sekundy ]] -%}
{%- set p.dom = false -%}
{%- endfor -%}
{%- for o in [[ hostia | y ]] if states(o) not in ['unknown', 'unavailable'] and (states(o) in ['home', 'on']
    or (now() - states[o].last_changed).total_seconds() < [[ sekundy ]]) -%}
{%- set p.dom = false -%}
{%- endfor -%}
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
[# Čo ostalo otvorené, odomknuté alebo tečie a čo sa nedá overiť. #]
[% macro kontrola() %]
{%- from 'redimo_domov.jinja' import zoznam_slovom, pocet_slovom -%}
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
{%- from 'redimo_domov.jinja' import zoznam_slovom -%}
{%- set ns = namespace(voda=[], tecie=[], okna=[]) -%}
{%- for s in states if s.entity_id not in [[ nehlasit | y ]] and not is_hidden_entity(s.entity_id) -%}
{%- set c = s.attributes.get('device_class') -%}
{%- if s.domain == 'binary_sensor' and s.state == 'on' and c == 'moisture' -%}{%- set ns.voda = ns.voda + [s.name] -%}
{%- elif s.domain == 'binary_sensor' and s.state == 'on' and c in ['window', 'opening'] -%}{%- set ns.okna = ns.okna + [s.name] -%}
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
input_boolean:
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
          nezhasnute: "{{ trigger.event.data.get('nezhasnute', this.attributes.get('nezhasnute', [])) }}"
          hudba: "{{ trigger.event.data.get('hudba', this.attributes.get('hudba', [])) }}"
          caka: "{{ trigger.event.data.get('caka', this.attributes.get('caka', false)) }}"
          odisli: "{{ trigger.event.data.get('odisli', this.attributes.get('odisli', false)) }}"
          navrat: "{{ trigger.event.data.get('navrat', this.attributes.get('navrat', 0)) }}"
          mlci: "{{ trigger.event.data.get('mlci', this.attributes.get('mlci', '')) }}"
          ozval: "{{ trigger.event.data.get('ozval', this.attributes.get('ozval', 0)) }}"
          neposlane: "{{ trigger.event.data.get('neposlane', this.attributes.get('neposlane', '')) }}"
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
      znacka: "{{ now().timestamp() }}"
      svetla: >-
        [[ svetla_odchodu() | trim | indent(8) ]]
        {{ svetla }}
      zhasnut: "{{ svetla | select('is_state', 'on') | list }}"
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
      # Najprv si dom zapíše, že je prázdny, až potom zhasína. Kto sa vráti, tým povely, ktoré ešte bežia, zruší.
      - event: redimo_domov_odchod
        event_data:
          stav: "{{ 'prec_sam' if sam else 'prec_povel' }}"
          kedy: "{{ znacka }}"
          nezhasnute: "{{ zhasnut }}"
          hudba: "{{ media.pauza }}"
          caka: false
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
          {{ not ([[ trva("znacka") ]]) or (zhasnut | select('is_state', 'on') | list | length == 0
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
          nalezy: "{{ [stav_domu.nalez, stav_domu.mlci if mlci_novy else ''] | select | join(' ') }}"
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
              {{ zhasnut | select('is_state', 'on') | list | length == 0
                 and (media.pauza + media.stop + media.vypnut + media.nejde) | select('is_state', ['playing', 'buffering']) | list | length == 0 }}
            veta: >-
              {%- from 'redimo_domov.jinja' import pocet_slovom -%}
              {%- set svieti = zhasnut | select('is_state', 'on') | list | length -%}
              {%- set ciele = media.pauza + media.stop + media.vypnut + media.nejde -%}
              {%- set hra = ciele | select('is_state', ['playing', 'buffering']) | list | length -%}
              {%- set zhasla = zhasnut | length > 0 and not svieti -%}
              {%- set stichla = ciele | length > 0 and not hra -%}
              {%- set mrtve = svetla | select('is_state', 'unavailable') | list | length -%}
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
        value_template: "{{ odchod == 0 or ([[ trva("odchod") ]]) }}"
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

automation:
[% if sleduje %]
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
        [[ prazdny(600) | trim | indent(8) ]]
      - >-
        {%- set doma -%}
        [[ dokaz(3600) | trim | indent(8) ]]
        {%- endset -%}
        {{ doma | trim != 'True' }}
      # Kto sa ozval po ohlásení, je doma. Hodinu sa ho dom už nepýta.
      - "{{ now().timestamp() - state_attr('sensor.redimo_domov_odchod', 'ozval') | float(0) >= 3600 }}"
    actions:
      - variables:
          zaciatok: "{{ now().timestamp() }}"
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
