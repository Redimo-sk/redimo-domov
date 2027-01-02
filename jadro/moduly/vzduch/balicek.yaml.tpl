[# Vzduch a vlhkosť. Vlhkomery a snímače kvality vzduchu si modul nájde až v Home Assistante podľa miestnosti, nové berie hneď.
   Ventilátor a čistička sú len z rolí, zásuvky, o ktorej nevie, čo je v nej, sa nedotkne. Pamäť, ktorá prežije reštart, je
   v sensor.redimo_domov_vzduch:
     ventilatory  izba → ma (má bežať), od (začiatok behu), povel a clovek (kedy ho naposledy prepol dom a kedy človek),
                  ticho (odkedy mlčí vlhkomer), strop (vlhkosť, pri ktorej skončil na čas), koniec, noc, vypadok
     cisticky     čistička → ide, rezim a vykon (čo na nej bolo naposledy), povel, clovek, noc, bolo (čo mala pred nocou), stupen
     vlhko        izba → odkedy je v nej vlhko alebo vydýchané
     vetranie     deň, keď dom naposledy pripomenul vyvetranie #]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[% set vyvetrajte = ("Vyvetrajte, prosím, na desať minút." if vykanie else "Vyvetraj, prosím, na desať minút.") | safe %]
[% set povedzte = ("Povedzte" if vykanie else "Povedz") | safe %]
[% set nastavite = ("nastavíte" if vykanie else "nastavíš") | safe %]
[% set PAMAT = "sensor.redimo_domov_vzduch" %]
[% set P = "redimo_domov_vzduch" %]
[% set cisticky = roly("vzduch.cisticky") %]
[% set pocasie = rola("pocasie.domov") %]
[% set prach = rola("vzduch.prach_vonku") or "" %]
[% set internet = rola("vzduch.prach_internet") if suhlas("ovzdusie") else "" %]
[% set chladenie = roly("chladenie.mraznicka") + roly("chladenie.chladnicka") %]
[% set osoby = profil.osoby | rejectattr("rola", "eq", "host") | selectattr("pritomnost") | map(attribute="pritomnost") | list %]
[% set hovori = profil.miestnosti | selectattr("hlasenia") | selectattr("satelit") | list
     + profil.miestnosti | selectattr("hlasenia") | selectattr("reproduktor") | list %]
[# Vonku a v pivnici je vlhko takmer vždy a otvorené okno tam nepomôže. #]
[% set NEVETRAT = ["zahrad", "dvor", "teras", "balkon", "vonk", "garaz", "sklen", "pergol", "altan", "bazen", "pivnic"] %]
[% set ns = namespace(izby={}, oblasti={}, fukaju={}, vetraju=[]) %]
[% for m in profil.miestnosti if m.oblast_ha %]
[% set ventilator = rola("vzduch.ventilator_" ~ m.id) %]
[% set _ = ns.izby.update({m.id: {"oblast": m.oblast_ha, "vlhkost": roly("vzduch.vlhkost_" ~ m.id),
                                 "ventilator": ventilator or ""}}) %]
[% set _ = ns.oblasti.update({m.id: m.oblast_ha}) %]
[% set _ = ventilator and ns.fukaju.update({m.id: ventilator}) %]
[% set _ = NEVETRAT | select("in", m.id) | list or ns.vetraju.append(m.id) %]
[% endfor %]
[% set prepinace = {"vetranie": "input_boolean.redimo_domov_vzduch_vetranie"} %]
[% set _ = ns.fukaju and prepinace.update({"ventilator": "input_boolean.redimo_domov_vzduch_odsavat"}) %]
[% set _ = cisticky and prepinace.update({"cisticka": "input_boolean.redimo_domov_vzduch_cisticka"}) %]
[# Čo v miestnosti nameral snímač s najvyššou čerstvou hodnotou: zmer(izby[id], 'humidity'), -1 je „nemá čím“.
   suchsie_vonku(vlhkomer) povie, či vetranie vlhkosť naozaj zníži: rozhoduje voda vo vzduchu, nie percentá. #]
[% macro meranie() %]
{%- set izby = [[ ns.izby | y ]] -%}
{%- set mimo = namespace(e=[[ (roly("dom.nehlasit") + [prach, internet or ""]) | y ]]) -%}
{%- for e in [[ chladenie | y ]] -%}
{%- set mimo.e = mimo.e + [e] + ((device_entities(device_id(e)) if device_id(e) else []) | list) -%}
{%- endfor -%}
{%- macro najviac(i, druh) -%}
{%- set z = namespace(e='', h=0) -%}
{%- for e in (i.vlhkost if druh == 'humidity' and i.vlhkost else area_entities(i.oblast))
    if e.startswith('sensor.') and e not in mimo.e and (e in i.vlhkost or state_attr(e, 'device_class') == druh) -%}
{%- set x = states[e] -%}
{%- set h = states(e) | float(0) -%}
{%- if x is not none and h > z.h and now().timestamp() - (x.last_reported | default(x.last_updated)).timestamp() < 10800 -%}
{%- set z.e = e -%}{%- set z.h = h -%}
{%- endif -%}
{%- endfor -%}
{{- z.e -}}
{%- endmacro -%}
{%- macro zmer(i, druh) -%}
{%- set e = najviac(i, druh) -%}
{{- states(e) | float(-1) if e else -1 -}}
{%- endmacro -%}
[%- endmacro %]
[% macro vonku() %]
{%- macro voda(t, h) -%}
{{- 216.7 * h / 100 * 6.112 * 2.71828 ** (17.62 * t / (243.12 + t)) / (273.15 + t) -}}
{%- endmacro -%}
{%- from 'redimo_domov.jinja' import meranie, vonkajsia_teplota -%}
{%- set pred = '[[ pocasie or "" ]]' -%}
{%- set von = vonkajsia_teplota() | from_json -%}
{%- set h_von = meranie(pred, 0, 100, 7200, 'humidity') | float(none) -%}
{%- set naraz = meranie('[[ rola("pocasie.naraz") or "" ]]', 0, 400) | float(none) -%}
{%- set naraz = naraz if naraz is not none else meranie(pred, 0, 400, 7200, 'wind_gust_speed') | float(none) -%}
{%- set pm = meranie('[[ prach ]]', 0, 2000, 10800) | float(none) -%}
[% if internet %]
{%- if pm is none -%}{%- set pm = meranie('[[ internet ]]', 0, 2000, 10800) | float(none) -%}{%- endif -%}
[% endif %]
{%- set smog = pm is not none and pm > states('input_number.[[ P ]]_prach') | float(35) -%}
{%- set dazd = namespace(prsi=false, vie=false) -%}
{%- for e in [[ (roly("pocasie.dazd") + roly("pocasie.domov")) | unique | list | y ]] if states[e] is not none
    and states(e) not in ['unknown', 'unavailable'] and now().timestamp() - (states[e].last_reported | default(states[e].last_updated)).timestamp() <= 7200 -%}
{%- set dazd.vie = true -%}
{%- set dazd.prsi = dazd.prsi or states(e) in ['on','rainy','pouring','lightning-rainy','snowy-rainy','hail'] -%}
{%- endfor -%}
{%- set vietor = naraz is not none and naraz >= states('input_number.[[ P ]]_naraz') | float(40) -%}
{%- set prekazka = 'Vonku prší.' if dazd.prsi else 'Vonku silno fúka.' if vietor else
    'Vonku je veľa jemného prachu.' if smog else 'Množstvo prachu vonku nepoznám.' if pm is none else
    'Nemám aktuálne údaje o daždi a vetre.' if not dazd.vie or naraz is none else '' -%}
{%- set rada_von = ' [[ vyvetrajte ]]' if not prekazka else ' ' ~ prekazka ~
    (' Ak treba, vyvetrajte len krátko.' if smog and not dazd.prsi and not vietor else '') -%}
{%- macro suchsie_vonku(e) -%}
{%- if von.t is not none and h_von is not none -%}
{%- set z = namespace(t=21.0) -%}
{%- for d in (device_entities(device_id(e)) if device_id(e) else []) if state_attr(d, 'device_class') == 'temperature' -%}
{%- set z.t = meranie(d, -20, 60, 10800) | float(z.t) -%}
{%- endfor -%}
{{- 'true' if voda(z.t, states(e) | float(0)) | float - voda(von.t, h_von) | float >= states('input_number.[[ P ]]_rozdiel') | float(3) else '' -}}
{%- endif -%}
{%- endmacro -%}
[%- endmacro %]
[# Najtichší vlastný režim čističky do premennej rezim, prázdny, keď taký nemá. #]
[% macro tichy_rezim(e) %]
{%- set rezim = (state_attr([[ e | safe ]], 'preset_modes') or [])
    | select('search', '(?i)sleep|night|silent|quiet|mute|whisper') | first | default('') -%}
[%- endmacro %]
# Modul vzduch, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
  redimo_domov_vzduch_vetranie:
    name: "Pripomenúť vyvetranie"
    icon: mdi:window-open-variant
[% if ns.fukaju %]
  redimo_domov_vzduch_odsavat:
    name: "Ventilátor podľa vlhkosti"
    icon: mdi:fan-auto
[% endif %]
[% if cisticky %]
  redimo_domov_vzduch_cisticka:
    name: "Čistička v noci potichu, cez deň podľa vzduchu"
    icon: mdi:air-purifier
[% endif %]

input_number:
[% for id, nazov, dole, hore, krok, jednotka in [
    ("vetrat_od", "Vetranie od vlhkosti", 50, 95, 1, "%"), ("rozdiel", "Rozdiel obsahu vody", 1, 10, 0.5, "g/m³"),
    ("naraz", "Nevetrať pri nárazoch od", 10, 100, 1, "km/h"), ("prach", "Najviac prachu vonku", 5, 100, 1, "µg/m³"),
    ("filter", "Zostávajúca životnosť filtra", 0, 50, 1, "%")] %]
  redimo_domov_vzduch_[[ id ]]:
    name: [[ nazov | y ]]
    min: [[ dole ]]
    max: [[ hore ]]
    step: [[ krok ]]
    unit_of_measurement: [[ jednotka | y ]]
    mode: box
[% endfor %]
  redimo_domov_vzduch_zapnut:
    name: "Vlhko je od"
    icon: mdi:water-percent-alert
    min: 50
    max: 90
    step: 1
    unit_of_measurement: "%"
    mode: box
[% if ns.fukaju %]
  redimo_domov_vzduch_vypnut:
    name: "Ventilátor vypnúť pod"
    icon: mdi:water-percent
    min: 35
    max: 80
    step: 1
    unit_of_measurement: "%"
    mode: box
  redimo_domov_vzduch_najdlhsie:
    name: "Ventilátor beží najdlhšie"
    icon: mdi:fan-clock
    min: 10
    max: 180
    step: 5
    unit_of_measurement: min
    mode: box
[% endif %]

template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_vzduch
    sensor:
      - name: "Redimo Domov vzduch"
        unique_id: redimo_domov_vzduch
        icon: mdi:air-filter
        state: "{{ now().timestamp() | int }}"
        attributes:
          ventilatory: "{{ dict(this.attributes.get('ventilatory') or {}, **trigger.event.data.get('ventilatory', {})) }}"
          cisticky: "{{ dict(this.attributes.get('cisticky') or {}, **trigger.event.data.get('cisticky', {})) }}"
          vlhko: "{{ trigger.event.data.get('vlhko', this.attributes.get('vlhko') or {}) }}"
          obsluha: "{{ trigger.event.data.get('obsluha', this.attributes.get('obsluha') or {}) }}"
          vetranie: "{{ trigger.event.data.get('vetranie', this.attributes.get('vetranie') or '') }}"

script:
[% macro over_plyn() %]
- if: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ poplach_svetiel(true) == 'true' }}"
  then:
    - variables:
        vysledok: {ok: false, veta: "Pri úniku plynu nič nezapínam ani nevypínam."}
    - stop: "Únik plynu."
      response_variable: vysledok
[% endmacro %]
  redimo_domov_vzduch_stav:
    alias: "Aký je vzduch"
    description: >-
      Vráti vetu o vlhkosti a kvalite vzduchu z merania v dome aj s radou, či vyvetrať. Použi, len keď sa na to človek pýta, a
      vetu povedz.
    icon: mdi:air-filter
    mode: queued
    max: 5
    fields:
      miestnost:
        name: "Miestnosť"
        description: "O ktorej miestnosti hovorí. Bez hodnoty celý dom."
        example: "spalna"
        selector:
          text:
    sequence:
      - variables:
          izba: "{% from 'redimo_domov.jinja' import miesto %}{{ miesto(miestnost | default('', true)) }}"
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import kde, pocet_slovom, cislo_slovom, zoznam_slovom -%}
            [[ meranie() | trim | indent(12) ]]
            [[ vonku() | trim | indent(12) ]]
            {%- set vlhko = states('input_number.[[ P ]]_zapnut') | float(65) -%}
            {%- set ns = namespace(h=[], zle=[], veta='', vetrat=false, darmo=false, fuka=false, meria=false) -%}
            {%- for id_, i in izby.items() if izba == id_ or izba not in izby -%}
            {%- set h = zmer(i, 'humidity') | float -%}
            {%- set co2 = zmer(i, 'carbon_dioxide') | float -%}
            {%- set prach = zmer(i, 'pm25') | float -%}
            {%- set tu = kde(id_) -%}
            {%- if h > 0 or co2 > 0 or prach > 0 -%}
            {%- set ns.meria = true -%}
            {%- set ns.h = ns.h + ([h | round(0) | int] if h > 0 else []) -%}
            {%- set mokro = h >= vlhko -%}
            {#- Kde je ventilátor, tam okno často nie je. -#}
            {%- set ns.fuka = ns.fuka or mokro and i.ventilator != '' and is_state(i.ventilator, 'on') -%}
            {%- set pomoze = suchsie_vonku(najviac(i, 'humidity')) == 'true' if mokro and not i.ventilator else none -%}
            {%- set ns.darmo = ns.darmo or pomoze is false -%}
            {%- set ns.vetrat = ns.vetrat or co2 >= 1000 or pomoze is true -%}
            {%- if mokro -%}{%- set ns.zle = ns.zle + [tu ~ ' je vlhko'] -%}{%- endif -%}
            {%- if co2 >= 1000 -%}{%- set ns.zle = ns.zle + [tu ~ ' je vydýchaný vzduch'] -%}{%- endif -%}
            {%- if prach > 35 -%}{%- set ns.zle = ns.zle + [tu ~ ' je veľa jemného prachu'] -%}{%- endif -%}
            {%- set ako = 'veľa' if prach > 35 else ('viac, než je dobré' if prach > 15 else 'málo') -%}
            {%- set o_prachu = 'Jemného prachu je ' if h > 0 or co2 > 0 else tu ~ ' je jemného prachu ' -%}
            {%- set cerstvy = 'vydýchaný' if co2 >= 1500 else ('už trochu vydýchaný' if co2 >= 1000 else 'čerstvý') -%}
            {%- set ns.veta = ([tu ~ ' je vlhkosť ' ~ pocet_slovom(h | round(0) | int, 'percento', 'percentá', 'percent')
                  ~ ', to je ' ~ ('veľa' if mokro else ('málo' if h < 35 else 'v poriadku')) ~ '.'] if h > 0 else [])
                + ([('Vzduch je ' if h > 0 else tu ~ ' je vzduch ') ~ cerstvy ~ '.'] if co2 > 0 else [])
                + ([o_prachu ~ ako ~ '.'] if prach > 0 else []) -%}
            {%- endif -%}
            {%- endfor -%}
            {%- set rada = (' Ventilátor už odsáva.' if ns.fuka else '') ~ (rada_von if ns.vetrat
                else ((' Neviem, či je vonku suchšie.' if h_von is none or von.t is none else ' Vonku nie je dosť suchý vzduch na vyvetranie.') if ns.darmo else '')) -%}
            {%- if miestnost | default('') == 'vonku' -%}
            {%- set veta = 'Množstvo prachu vonku nepoznám.' if pm is none else
                'Vonku je ' ~ ('veľa' if smog else 'málo') ~ ' jemného prachu, ' ~ pm | round(1) ~ ' mikrogramov na meter kubický.' -%}
            {%- elif izba in izby and not ns.meria -%}{%- set veta = kde(izba) ~ ' nemám čím vzduch zmerať.' -%}
            {%- elif not ns.meria -%}
            {%- set veta = 'Vzduch nemám čím zmerať, v dome nie je vlhkomer ani snímač kvality vzduchu.' -%}
            {%- elif izba in izby -%}{%- set veta = ns.veta | join(' ') ~ rada -%}
            {%- elif ns.zle -%}{%- set veta = zoznam_slovom(ns.zle) ~ '.' ~ rada -%}
            {%- else -%}
            {%- set od, do = ns.h | min | default(0), ns.h | max | default(0) -%}
            {%- set veta = 'Vzduch v dome je v poriadku' ~ ('' if not ns.h else (', vlhkosť je '
                ~ ('' if od == do else 'od ' ~ cislo_slovom(od, 's') ~ ' do ')
                ~ pocet_slovom(do, 'percento', 'percentá', 'percent'))) ~ '.' -%}
            {%- endif -%}
            {{ {'veta': veta[0] | upper ~ veta[1:]} }}
      - stop: "Hotovo."
        response_variable: vysledok

[% if ns.fukaju %]
  redimo_domov_vzduch_odsavanie:
    alias: "Odsávanie"
    description: >-
      Zapne alebo vypne ventilátor, ktorý odsáva vlhkosť. Použi, len keď o to človek požiadal. Dom ho potom dve hodiny nechá tak.
      Vráti vetu, ako to dopadlo, tú povedz.
    icon: mdi:fan
    mode: parallel
    max: 4
    fields:
      zapnut:
        name: "Zapnúť"
        description: "ano alebo nie. Bez hodnoty je to ano."
        example: "ano"
        selector:
          select:
            options: ["ano", "nie"]
      miestnost:
        name: "Miestnosť"
        description: "V ktorej miestnosti. Bez hodnoty jediný ventilátor v dome."
        example: "kupelna"
        selector:
          text:
    variables:
      ventilatory: [[ ns.fukaju | y ]]
      ma: "{{ 'off' if zapnut | default('ano', true) | string | lower in ['nie', 'false', 'off'] else 'on' }}"
    sequence:
      - variables:
          izba: >-
            {%- from 'redimo_domov.jinja' import miesto -%}
            {%- set i = miesto(miestnost | default('', true)) -%}
            {{ i if i in ventilatory else (ventilatory | first if not i and ventilatory | length == 1 else '') }}
      [[ over_plyn() | trim | indent(6) ]]
      - if: "{{ izba != '' }}"
        then:
          - choose:
              - conditions: "{{ ma == 'on' }}"
                sequence:
                  - action: homeassistant.turn_on
                    continue_on_error: true
                    target:
                      entity_id: "{{ ventilatory[izba] }}"
            default:
              - action: homeassistant.turn_off
                continue_on_error: true
                target:
                  entity_id: "{{ ventilatory[izba] }}"
          - wait_template: "{{ is_state(ventilatory[izba], ma) }}"
            timeout: 10
            continue_on_timeout: true
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import kde, zoznam_slovom -%}
            {%- set ok = izba != '' and is_state(ventilatory[izba], ma) -%}
            {%- if not izba -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for i in ventilatory -%}{%- set ns.z = ns.z + [kde(i)] -%}{%- endfor -%}
            {%- set veta = 'Odsávať viem ' ~ zoznam_slovom(ns.z) ~ '. [[ povedzte ]] aj miestnosť.' -%}
            {%- elif ok -%}
            {%- set veta = ('Odsávam ' ~ kde(izba) if ma == 'on' else 'Ventilátor ' ~ kde(izba) ~ ' stojí') ~ '.' -%}
            {%- else -%}
            {%- set veta = 'Ventilátor ' ~ kde(izba) ~ (' sa nezapol.' if ma == 'on' else ' sa nevypol.') -%}
            {%- endif -%}
            {{ {'ok': ok, 'veta': veta} }}
      - stop: "Hotovo."
        response_variable: vysledok

[% endif %]
[% if cisticky %]
  redimo_domov_vzduch_cistenie:
    alias: "Čistička vzduchu"
    description: >-
      Zapne alebo vypne čističku vzduchu, pustí ju naplno alebo ju stíši. Použi, len keď o to človek požiadal. Dom ju potom dve
      hodiny nechá tak. Vráti vetu, ako to dopadlo, tú povedz.
    icon: mdi:air-purifier
    mode: queued
    max: 4
    fields:
      povel:
        name: "Čo má urobiť"
        description: "zapni, vypni, naplno alebo ticho."
        example: "ticho"
        required: true
        selector:
          select:
            options: ["zapni", "vypni", "naplno", "ticho"]
      miestnost:
        name: "Miestnosť"
        description: "V ktorej miestnosti. Bez hodnoty všetky čističky."
        example: "spalna"
        selector:
          text:
    variables:
      chcem: "{{ povel | default('zapni', true) | string | slugify }}"
    sequence:
      - variables:
          ktore: >-
            {%- from 'redimo_domov.jinja' import miesto -%}
            {%- set oblast = [[ ns.oblasti | y ]].get(miesto(miestnost | default('', true)), '-') -%}
            {%- set ns = namespace(tu=[]) -%}
            {%- for e in [[ cisticky | y ]] if area_id(e) == oblast -%}{%- set ns.tu = ns.tu + [e] -%}{%- endfor -%}
            {{ ns.tu or [[ cisticky | y ]] }}
      - repeat:
          for_each: "{{ ktore }}"
          sequence:
            [[ over_plyn() | trim | indent(12) ]]
            - variables:
                e: "{{ repeat.item }}"
                tichy: >-
                  [[ tichy_rezim("repeat.item") | trim | indent(18) ]]
                  {{ rezim }}
                stupen: "{{ [state_attr(repeat.item, 'percentage_step') | float(33), 20] | max | round(0) | int }}"
            - choose:
                - conditions: "{{ chcem == 'vypni' }}"
                  sequence:
                    - action: fan.turn_off
                      continue_on_error: true
                      target:
                        entity_id: "{{ e }}"
                - conditions: "{{ chcem == 'naplno' }}"
                  sequence:
                    - action: fan.turn_on
                      continue_on_error: true
                      target:
                        entity_id: "{{ e }}"
                      data:
                        percentage: 100
                - conditions: "{{ chcem == 'ticho' and tichy != '' }}"
                  sequence:
                    - action: fan.turn_on
                      continue_on_error: true
                      target:
                        entity_id: "{{ e }}"
                      data:
                        preset_mode: "{{ tichy }}"
                - conditions: "{{ chcem == 'ticho' }}"
                  sequence:
                    - action: fan.turn_on
                      continue_on_error: true
                      target:
                        entity_id: "{{ e }}"
                      data:
                        percentage: "{{ stupen }}"
              default:
                - action: fan.turn_on
                  continue_on_error: true
                  target:
                    entity_id: "{{ e }}"
      # Čo si človek vyžiadal, to dom dve hodiny nemení, ani keď sa v noci upokojí.
      - event: redimo_domov_vzduch
        event_data:
          cisticky: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e in ktore -%}
            {%- set ma = (state_attr('[[ PAMAT ]]', 'cisticky') or {}).get(e) or {} -%}
            {%- set ns.z = dict(ns.z, **{e: dict(ma, clovek=now().timestamp() | int)}) -%}
            {%- endfor -%}
            {{ ns.z }}
      - wait_template: "{{ ktore | reject('is_state', 'off' if chcem == 'vypni' else 'on') | list | length == 0 }}"
        timeout: 10
        continue_on_timeout: true
      - variables:
          vysledok: >-
            {%- set ok = ktore | reject('is_state', 'off' if chcem == 'vypni' else 'on') | list | length == 0 -%}
            {%- set n = ktore | length > 1 -%}
            {%- set robi = ' čistia' if n else ' čistí' -%}
            {%- set co = {'vypni': ' nečistia.' if n else ' nečistí.', 'naplno': robi ~ ' naplno.',
                'ticho': robi ~ ' potichu.'}.get(chcem, robi ~ ' vzduch.') -%}
            {%- set kto = 'Čističky' if n else 'Čistička' -%}
            {{ {'ok': ok, 'veta': kto ~ (co if ok else (' ma neposlúchli.' if n else ' ma neposlúchla.'))} }}
      - stop: "Hotovo."
        response_variable: vysledok

[% endif %]
automation:
[% if not modul("dohlad") and (roly("vzduch.nadrz") or roly("vzduch.filter")) %]
  - id: redimo_domov_vzduch_obsluha
    alias: "Vzduch: nádrž a filter"
    mode: single
    triggers:
      - trigger: time_pattern
        minutes: "/5"
    actions:
      - variables:
          bolo: "{{ state_attr('[[ PAMAT ]]', 'obsluha') or {} }}"
          zmeny: >-
            {%- set ns = namespace(z=[]) -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- for e in [[ (roly("vzduch.nadrz") + roly("vzduch.filter")) | y ]] -%}
            {%- set x = states(e) | float(none) -%}
            {%- set nadrz = e in [[ roly("vzduch.nadrz") | y ]] -%}
            {%- set platne = states(e) in ['on', 'off'] if e.startswith('binary_sensor.') else x is not none and 0 <= x <= 100 -%}
            {%- set zle = is_state(e, 'on') if e.startswith('binary_sensor.') else platne and x <= states('input_number.[[ P ]]_filter') | float(10) -%}
            {%- if platne and ((zle and 8 <= now().hour < 20 and teraz - bolo.get(e, 0) >= 86400) or (not zle and e in bolo)) -%}
            {%- set text = 'Treba vyprázdniť nádrž odvlhčovača.' if nadrz else 'Treba vymeniť filter.' -%}
            {%- set ns.z = ns.z + [{'e': e, 'cas': teraz if zle else none, 'text': text if zle else 'clear_notification'}] -%}
            {%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
      - repeat:
          for_each: "{{ zmeny }}"
          sequence:
            - action: script.redimo_domov_napis
              data:
                text: "{{ repeat.item.text }}"
                stitok: "{{ 'vzduch_' ~ repeat.item.e | replace('.', '_') }}"
      - condition: template
        value_template: "{{ zmeny | length > 0 }}"
      - event: redimo_domov_vzduch
        event_data:
          obsluha: >-
            {{ dict(dict(bolo, **dict(zip(zmeny | map(attribute='e'), zmeny | map(attribute='cas')))).items() | rejectattr('1','none') | list) }}
[% endif %]
[% if ns.fukaju %]
  - id: redimo_domov_vzduch_odsavanie
    alias: "Vzduch: ventilátor podľa vlhkosti"
    description: >-
      Pri vysokej vlhkosti zapne ventilátor, pri nižšej ho vypne. Beží najviac nastavený čas, keď dom spí, najviac dvadsať minút,
      a keď vlhkomer stíchne, skončí. Keď ho prepne človek, dve hodiny do neho nezasiahne.
    mode: queued
    max: 10
    max_exceeded: silent
    trace: {stored_traces: 1}
    triggers:
      - trigger: homeassistant
        id: start
        event: start
      - trigger: time_pattern
        minutes: "/1"
      - trigger: state
        entity_id: [[ ns.fukaju.values() | list | y ]]
        to: null
    conditions:
      - "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel() }}"
    actions:
      - variables:
          r: >-
            {%- from 'redimo_domov.jinja' import dom_spi -%}
            [[ meranie() | trim | indent(12) ]]
            {%- set t = now().timestamp() | int -%}
            {%- set pamat = state_attr('[[ PAMAT ]]', 'ventilatory') or {} -%}
            {%- set sam = is_state('input_boolean.[[ P ]]_odsavat', 'on') -%}
            {%- set hore = states('input_number.[[ P ]]_zapnut') | float(65) -%}
            {%- set dole = [states('input_number.[[ P ]]_vypnut') | float(55), hore - 3] | min -%}
            {%- set najdlhsie = states('input_number.[[ P ]]_najdlhsie') | float(60) * 60 -%}
            {%- set spi = dom_spi() == 'true' -%}
            {%- set von = namespace(pamat={}, povely=[]) -%}
            {%- for id_, e in [[ ns.fukaju | y ]].items() -%}
            {%- set b = pamat.get(id_) or {} -%}
            {%- set m = namespace(ma=b.ma | default(false), od=b.od | default(0), povel=b.povel | default(0),
                clovek=b.clovek | default(0), ticho=b.ticho | default(0), strop=b.strop | default(0),
                koniec=b.koniec | default(0), noc=b.noc | default(false), vypadok=b.vypadok | default(false), chce='') -%}
            {%- if states(e) not in ['on', 'off'] -%}{%- set m.vypadok = true -%}
            {%- else -%}
            {%- set ide = is_state(e, 'on') -%}
            {%- set zmena = states[e].last_changed.timestamp() | int -%}
            {#- Kto ho prepol? Po výpadku ani po štarte to človek nebol. Povel domu, ktorý ešte nezabral, tiež nie. -#}
            {%- if ide != m.ma and (m.vypadok or trigger.id == 'start') -%}{%- set m.ma = ide -%}{%- set m.od = 0 -%}
            {%- elif ide != m.ma and zmena >= m.povel -%}
            {%- set m.ma = ide -%}{%- set m.od = 0 -%}{%- set m.clovek = zmena -%}
            {%- endif -%}
            {%- set m.vypadok = false -%}
            {%- set h = zmer(izby[id_], 'humidity') | float -%}
            {%- set m.ticho = (m.ticho or t) if h < 0 and ide else 0 -%}
            {%- if h >= 0 and h < hore or m.noc and not spi or m.koniec and t - m.koniec > 21600 -%}
            {%- set m.strop = 0 -%}{%- set m.noc = false -%}
            {%- endif -%}
            {%- if t - m.clovek < 7200 -%}
            {%- elif ide -%}
            {%- set od = m.od or [zmena, m.clovek + 7200] | max -%}
            {%- if not sam -%}{%- set m.chce = 'off' if m.od else '' -%}
            {%- elif 0 <= h < dole or m.ticho and t - m.ticho >= 300 -%}{%- set m.chce = 'off' -%}
            {%- elif t - od >= ([najdlhsie, 1200] | min if spi else najdlhsie) -%}
            {%- set m.chce = 'off' -%}{%- set m.strop = h -%}{%- set m.noc = spi -%}
            {%- endif -%}
            {%- elif sam and h >= hore and (not m.strop or h >= m.strop + 8) -%}{%- set m.chce = 'on' -%}
            {%- endif -%}
            {%- if m.chce and not (m.ma == (m.chce == 'on') and t - m.povel < 300) -%}
            {%- set von.povely = von.povely + [{'entita': e, 'stav': m.chce, 'prvy': not m.ma, 'izba': id_}] -%}
            {%- set m.ma = m.chce == 'on' -%}{%- set m.povel = t -%}
            {%- set m.od = t if m.ma else 0 -%}{%- set m.koniec = m.koniec if m.ma else t -%}{%- set m.ticho = 0 -%}
            {%- endif -%}
            {%- endif -%}
            {%- set n = {'ma': m.ma, 'od': m.od, 'povel': m.povel, 'clovek': m.clovek, 'ticho': m.ticho, 'strop': m.strop,
                'koniec': m.koniec, 'noc': m.noc, 'vypadok': m.vypadok} -%}
            {%- if n != b -%}{%- set von.pamat = dict(von.pamat, **{id_: n}) -%}{%- endif -%}
            {%- endfor -%}
            {{ {'pamat': von.pamat, 'povely': von.povely} }}
      - condition: template
        value_template: "{{ r.pamat | length > 0 }}"
      - repeat:
          for_each: "{{ r.povely }}"
          sequence:
            - action: "homeassistant.turn_{{ repeat.item.stav }}"
              continue_on_error: true
              target:
                entity_id: "{{ repeat.item.entita }}"
      - event: redimo_domov_vzduch
        event_data:
          ventilatory: "{{ r.pamat }}"
      - repeat:
          for_each: "{{ r.povely | selectattr('prvy') | selectattr('stav', 'eq', 'on') | list }}"
          sequence:
            - wait_template: "{{ is_state(repeat.item.entita, 'on') }}"
              timeout: 15
              continue_on_timeout: true
            - if: "{{ not wait.completed }}"
              then:
                - action: script.redimo_domov_napis
                  data:
                    text: >-
                      {%- from 'redimo_domov.jinja' import kde -%}
                      Ventilátor {{ kde(repeat.item.izba) }} sa nezapol. Treba skontrolovať napájanie a spojenie.

[% endif %]
[% if cisticky %]
  - id: redimo_domov_vzduch_cisticka
    alias: "Vzduch: čistička v noci potichu"
    description: >-
      Keď dom spí, stíši čističku na najtichší režim alebo najnižší stupeň. Cez deň jej dá vlastný automatický režim, alebo výkon
      podľa jemného prachu, inak to, čo mala pred nocou. Sama ju nezapne ani nevypne. Čo na nej nastaví človek, platí dve hodiny.
    mode: queued
    max: 10
    max_exceeded: silent
    trace: {stored_traces: 1}
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      - trigger: state
        entity_id: [[ cisticky | y ]]
    conditions:
      - "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel() }}"
    actions:
      - variables:
          r: >-
            {%- from 'redimo_domov.jinja' import dom_spi -%}
            [[ meranie() | trim | indent(12) ]]
            {%- set t = now().timestamp() | int -%}
            {%- set pamat = state_attr('[[ PAMAT ]]', 'cisticky') or {} -%}
            {%- set sam = is_state('input_boolean.[[ P ]]_cisticka', 'on') -%}
            {%- set spi = dom_spi() == 'true' -%}
            {%- set von = namespace(pamat={}, povely=[]) -%}
            {%- for e in [[ cisticky | y ]] if states(e) in ['on', 'off'] -%}
            {%- set b = pamat.get(e) or {} -%}
            {%- set ide = is_state(e, 'on') -%}
            {%- set rezimy = state_attr(e, 'preset_modes') or [] -%}
            [[ tichy_rezim("e") | trim | indent(12) ]]
            {%- set samo = rezimy | select('search', '(?i)auto|smart') | first | default('') -%}
            {%- set ma_rezim = state_attr(e, 'preset_mode') or '' -%}
            {%- set ma_vykon = state_attr(e, 'percentage') | int(-1) -%}
            {%- set m = namespace(ide=b.ide | default(false), rezim=b.rezim | default(''), vykon=b.vykon | default(-1),
                povel=b.povel | default(0), clovek=b.clovek | default(0), noc=b.noc | default(false), bolo=b.bolo | default([]),
                stupen=b.stupen | default(0), chce=[]) -%}
            {%- if not ide -%}{%- set m.ide = false -%}{%- set m.noc = false -%}{%- set m.stupen = 0 -%}
            {%- else -%}
            {#- Zmenil to človek? Vo vlastnom režime si výkon mení čistička sama a povelu domu sa dá pol minúty. -#}
            {%- if m.ide and t - m.povel > 30 and (ma_rezim != m.rezim or not ma_rezim and (ma_vykon - m.vykon) | abs > 5) -%}
            {%- set m.clovek = t -%}{%- set m.noc = false -%}{%- set m.stupen = 0 -%}
            {%- endif -%}
            {%- set m.ide = true -%}{%- set m.rezim = ma_rezim -%}{%- set m.vykon = ma_vykon -%}
            {%- set krok = [state_attr(e, 'percentage_step') | float(33), 1] | max -%}
            {%- if not sam or t - m.clovek < 7200 or t - m.povel < 300 -%}
            {%- elif spi -%}
            {%- set strop = [krok, 20] | max | round(0) | int -%}
            {%- if rezim and ma_rezim != rezim -%}{%- set m.chce = [rezim, -1] -%}
            {%- elif not rezim and ma_vykon > strop + 1 -%}{%- set m.chce = ['', strop] -%}
            {%- endif -%}
            {%- if m.chce and not m.noc -%}{%- set m.bolo = [ma_rezim, ma_vykon] -%}{%- set m.noc = true -%}{%- endif -%}
            {%- else -%}
            {%- set prach = zmer({'oblast': area_id(e), 'vlhkost': []}, 'pm25') | float -%}
            {%- if samo -%}{%- set m.chce = [samo, -1] if ma_rezim != samo else [] -%}
            {%- elif prach >= 0 and ma_vykon >= 0 -%}
            {#- Nadol až pri zreteľne čistejšom vzduchu, inak by výkon na hranici skákal. -#}
            {%- set m.stupen = 100 if prach > 35 or m.stupen == 100 and prach > 28
                else (66 if prach > 15 or m.stupen >= 66 and prach > 11 else 33) -%}
            {%- set krokov = [(m.stupen / krok) | round(0) | int, 1] | max -%}
            {%- set ciel = [krokov * krok, 100] | min | round(0) | int -%}
            {%- set m.chce = ['', ciel] if (ciel - ma_vykon) | abs >= krok - 1 and (ciel - ma_vykon) | abs > 1 else [] -%}
            {%- elif m.noc and m.bolo -%}{%- set m.chce = m.bolo if m.bolo[0] or m.bolo[1] >= 0 else [] -%}
            {%- endif -%}
            {%- set m.noc = false -%}
            {%- endif -%}
            {%- endif -%}
            {%- if m.chce -%}
            {%- set von.povely = von.povely + [{'entita': e, 'rezim': m.chce[0], 'vykon': m.chce[1]}] -%}
            {%- set m.povel = t -%}{%- set m.rezim = m.chce[0] -%}{%- set m.vykon = m.chce[1] -%}
            {%- endif -%}
            {%- set n = {'ide': m.ide, 'rezim': m.rezim, 'vykon': m.vykon, 'povel': m.povel, 'clovek': m.clovek, 'noc': m.noc,
                'bolo': m.bolo, 'stupen': m.stupen} -%}
            {%- if n != b -%}{%- set von.pamat = dict(von.pamat, **{e: n}) -%}{%- endif -%}
            {%- endfor -%}
            {{ {'pamat': von.pamat, 'povely': von.povely} }}
      - condition: template
        value_template: "{{ r.pamat | length > 0 }}"
      - repeat:
          for_each: "{{ r.povely }}"
          sequence:
            - if: "{{ repeat.item.rezim != '' }}"
              then:
                - action: fan.set_preset_mode
                  continue_on_error: true
                  target:
                    entity_id: "{{ repeat.item.entita }}"
                  data:
                    preset_mode: "{{ repeat.item.rezim }}"
              else:
                - action: fan.set_percentage
                  continue_on_error: true
                  target:
                    entity_id: "{{ repeat.item.entita }}"
                  data:
                    percentage: "{{ repeat.item.vykon }}"
      - event: redimo_domov_vzduch
        event_data:
          cisticky: "{{ r.pamat }}"

[% endif %]
  - id: redimo_domov_vzduch_vetranie
    alias: "Vzduch: pripomenúť vyvetranie"
    description: >-
      Keď je v miestnosti bez ventilátora aspoň pol hodiny vlhko alebo je kdekoľvek vydýchaný vzduch a vetranie pomôže, povie to.
      Najviac raz za deň, nikdy v noci, v tichom režime, do prázdneho domu ani tam, kde je okno otvorené.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/5"
    conditions:
      - "{{ is_state('input_boolean.[[ P ]]_vetranie', 'on') }}"
    actions:
      - variables:
          r: >-
            {%- from 'redimo_domov.jinja' import kde, pocet_slovom, zoznam_slovom -%}
            [[ meranie() | trim | indent(12) ]]
            [[ vonku() | trim | indent(12) ]]
            {%- set t = now().timestamp() | int -%}
            {%- set bolo = state_attr('[[ PAMAT ]]', 'vlhko') or {} -%}
            {%- set hranica = states('input_number.[[ P ]]_vetrat_od') | float(70) -%}
            {%- set ns = namespace(od={}, vety=[]) -%}
            {%- for id_ in [[ ns.vetraju | y ]] -%}
            {%- set i = izby[id_] -%}
            {%- set h = zmer(i, 'humidity') | float -%}
            {%- set vlhko = not prekazka and not i.ventilator and h >= hranica and suchsie_vonku(najviac(i, 'humidity')) == 'true' -%}
            {%- set dusno = zmer(i, 'carbon_dioxide') | float >= 1500 -%}
            {%- set okno = namespace(je=false) -%}
            {%- for e in area_entities(i.oblast) if is_state(e, 'on') and state_attr(e, 'device_class') in ['window', 'opening'] -%}
            {%- set okno.je = true -%}
            {%- endfor -%}
            {%- if (vlhko or dusno) and not okno.je -%}
            {%- set od = bolo.get(id_) or t -%}
            {%- set ns.od = dict(ns.od, **{id_: od}) -%}
            {%- if t - od >= 1800 -%}
            {%- set percent = pocet_slovom(h | round(0) | int, 'percento', 'percentá', 'percent') -%}
            {%- set ns.vety = ns.vety + [kde(id_) ~ (' je vlhkosť ' ~ percent if vlhko else ' je vydýchaný vzduch')] -%}
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {%- set veta = zoznam_slovom(ns.vety) if ns.vety else '' -%}
            {{ {'vlhko': ns.od, 'text': veta[0] | upper ~ veta[1:] ~ '.' ~ rada_von if veta else ''} }}
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ r.vlhko != (state_attr('[[ PAMAT ]]', 'vlhko') or {}) }}"
        then:
          - event: redimo_domov_vzduch
            event_data:
              vlhko: "{{ r.vlhko }}"
          # Vlhko a dusno skončilo. Keď sa vráti až o hodinu a neskôr, stíšenie pripomienky už neplatí.
          - if: "{{ r.vlhko | length == 0 }}"
            then:
              - event: redimo_domov_porucha
                event_data:
                  porucha: vzduch_vetranie
                  trva: false
      - condition: template
        value_template: >-
          {%- from 'redimo_domov.jinja' import je_ticho, niekto_doma, niekto_hore -%}
          {{ r.text != '' and state_attr('[[ PAMAT ]]', 'vetranie') != now().strftime('%Y-%m-%d') and je_ticho() != 'true'
             and niekto_doma() == 'true' and 9 <= now().hour < 20 }}
      # Kto práve vchádza do dverí, by v dome ešte nič nepočul.
      - condition: template
        value_template: >-
          {%- set ns = namespace(doma=0, prave=0) -%}
          {%- for o in [[ osoby | y ]] if states(o) in ['home', 'on'] -%}
          {%- set ns.doma = ns.doma + 1 -%}
          {%- if (now() - states[o].last_changed).total_seconds() < 120 -%}{%- set ns.prave = ns.prave + 1 -%}{%- endif -%}
          {%- endfor -%}
          {{ ns.doma == 0 or ns.doma != ns.prave }}
      # Pripomienku, ktorú dospelý stíšil, dom do konca stíšenia nehovorí ani nepíše. Deň ju ráta za vybavenú.
      - if: "{% from 'redimo_domov.jinja' import porucha_stisena %}{{ porucha_stisena('vzduch_vetranie') == 'true' }}"
        then:
          - event: redimo_domov_vzduch
            event_data:
              vetranie: "{{ now().strftime('%Y-%m-%d') }}"
          - stop: "Pripomienka je stíšená."
[% if hovori %]
      - action: script.turn_on
        continue_on_error: true
        target:
          entity_id: script.redimo_domov_povedz
        data:
          variables:
            text: "{{ r.text }}"
            porucha: vzduch_vetranie
            stisitelne: true
      - wait_template: "{{ not is_state('script.redimo_domov_povedz', 'on') }}"
        timeout: 90
        continue_on_timeout: true
[% endif %]
      # Vetu, ktorú nebolo počuť, napíše povedz samo. Tu sa píše, keď dom nemá čím hovoriť alebo hlásenie skončilo chybou.
      - if: >-
          {%- set s = states['sensor.redimo_domov_povedane'] -%}
          {{ not (s is not none and s.last_changed.timestamp() >= zaciatok)
             and as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) < zaciatok }}
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_napis
            data:
              variables:
                text: "{{ r.text }}"
      - condition: template
        value_template: >-
          {%- set s = states['sensor.redimo_domov_povedane'] -%}
          {{ s is not none and s.last_changed.timestamp() >= zaciatok
             or as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) >= zaciatok }}
      - event: redimo_domov_vzduch
        event_data:
          vetranie: "{{ now().strftime('%Y-%m-%d') }}"

intent_script:
  RedimoDomovVzduchStav:
    action:
      - action: script.redimo_domov_vzduch_stav
        data:
          miestnost: "{{ izba | default('') or (preferred_area_id | default('') if tu | default('') else '') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Teraz to neviem zistiť.' }}"
[% if ns.fukaju %]
  RedimoDomovVzduchOdsavanie:
    action:
      - action: script.redimo_domov_vzduch_odsavanie
        data:
          zapnut: "{{ zapnut }}"
          miestnost: >-
            {%- from 'redimo_domov.jinja' import miesto -%}
            {%- set tu = miesto(preferred_area_id | default('', true)) -%}
            {{ izba | default('') or (tu if tu in [[ ns.fukaju | list | y ]] else '') }}
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Ventilátor ma teraz neposlúcha.' }}"
[% endif %]
[% if cisticky %]
  RedimoDomovVzduchCisticka:
    action:
      - action: script.redimo_domov_vzduch_cistenie
        data:
          povel: "{{ povel }}"
          miestnost: "{{ izba | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Čistička ma teraz neposlúcha.' }}"
[% endif %]
  RedimoDomovVzduchSam:
    action:
      - action: "input_boolean.turn_{{ 'on' if zapnut == 'ano' else 'off' }}"
        target:
          entity_id: >-
            {{ [[ prepinace | y ]][co] }}
    speech:
      text: >-
        {{ {'vetranie ano': 'Dobre, vyvetranie pripomeniem, najviac raz za deň.',
            'vetranie nie': 'Dobre, vetranie už pripomínať nebudem.',
            'ventilator ano': 'Dobre, ventilátor zapnem, keď bude vlhko.',
            'ventilator nie': 'Dobre, ventilátor sama zapínať nebudem.',
            'cisticka ano': 'Dobre, čističku v noci stíšim a cez deň jej nastavím výkon podľa vzduchu.',
            'cisticka nie': 'Dobre, čističku nechám tak, ako ju [[ nastavite ]].'}[co ~ ' ' ~ zapnut] }}
