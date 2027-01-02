[# Izbové termostaty si modul nájde až v Home Assistante: každé climate v oblasti miestnosti okrem kotla. Profil ich nepozná,
   preto má pomocníkov každá miestnosť s oblasťou.

   Čo si modul pamätá:
     input_text …_rucne_<izba>     ručná zmena „22.0;rano 2026-01-14“: teplota a časť plánu, v ktorej platí
     sensor.redimo_domov_kurenie   povely (čo ktorý termostat dostal), okna, spravy, zavedene, rano, kotol; prežije reštart #]
[% set ns = namespace(oblasti={}) %]
[% for m in profil.miestnosti if m.oblast_ha %]
[% set _ = ns.oblasti.update({m.id: m.oblast_ha}) %]
[% endfor %]
[% set najmenej = [7, profil.teplota_hranice()[0]] | max %]
[% set najviac = [najmenej + 1, profil.teplota_hranice()[1]] | max %]
[% set volby = profil.udaje("kurenie") %]
[% set hlavny = rola("kurenie.hlavny_teplomer") or "" %]
[% set kotol = rola("kurenie.kotol") %]
[% set kotol_termostat = kotol is not none and kotol.startswith("climate.") %]
[% set tyka = profil.asistentka.oslovovanie == "tykanie" %]
[% set skontroluj = "Skontroluj" if tyka else "Skontrolujte" %]
[% set povedz = "Povedz" if tyka else "Povedzte" %]
[# Rovnaký vzor ako OHREV v triedenie.py: termostat s menom kotla, bojlera alebo sauny izbové kúrenie nie je. Zhodu stráži test. #]
[% set ohrev = "\\b(?:bojler|boiler|kotol(?!n)|kotl(?:a|u|e|y|om|ov\\w*)\\b|saun|ohr(?:ev|ievac)\\w* vody)" %]
[# Čo má teraz platiť. Spoločné premenné pre automatizácie aj skripty, aby hlas hovoril to isté, čo dom robí. #]
[% macro plan() %]
oblasti: [[ ns.oblasti | y ]]
kotly: [[ (roly("kurenie.kotol") | list + [hlavny]) | y ]]
ohrev: [[ ohrev | y ]]
# Časť plánu, ktorá práve platí, a kedy príde ďalšia. Čas skorší než ráno patrí ďalšiemu dňu, napríklad noc od 00:30.
# Pri rovnakých časoch platí neskoršia časť. Kým časy nie sú nastavené (samé 00:00), plán neplatí a nič sa neposiela.
# Deň a noc uberajú z tepla, ich čas preto znamená najskôr od. Kým je niekto hore, platí, čo platilo predtým, a „do“ je nula.
cas: >-
  {%- from 'redimo_domov.jinja' import upokojil_sa -%}
  {%- set bolo = state_attr('sensor.redimo_domov_kurenie', 'rano') or {} -%}
  {%- set ns = namespace(z=[], ok=true, t=0) -%}
  {%- for i in range(-1, 3) -%}
  {%- set d = today_at('12:00') + timedelta(days=i) -%}
  {%- set den = d.strftime('%Y-%m-%d') -%}
  {%- set p = 'input_datetime.redimo_domov_kurenie_' ~ ('vikend_' if d.isoweekday() > 5 else '') -%}
  {%- set c = [states(p ~ 'rano'), states(p ~ 'den'), states(p ~ 'vecer'), states(p ~ 'noc')] -%}
  {%- if c | reject('match', '^[0-2][0-9]:[0-5][0-9]') | list or c | unique | list == ['00:00:00'] -%}
  {%- set ns.ok = false -%}
  {%- else -%}
  {%- for f in ['rano', 'den', 'vecer', 'noc'] -%}
  {%- set cas = c[loop.index0] -%}
  {%- set presne = (today_at(cas[:5]) + timedelta(days=i + (1 if cas < c[0] else 0))).timestamp() -%}
  {%- set ns.t = presne -%}
  {%- if f == 'rano' -%}
[% if modul("budik") %]
  {%- set predstih = [90, states('input_number.redimo_domov_kurenie_predstih') | float(0)] | min -%}
  {%- for b in states.input_datetime if b.object_id.startswith('redimo_domov_budik_najblizsie_') and b.state[:10] == den
      and states('input_select.redimo_domov_budik_opakovanie_' ~ b.object_id[30:]) in ['raz', 'pracovné dni', 'každý deň'] -%}
  {%- set ns.t = [ns.t, (today_at(b.state[11:16]) + timedelta(days=i)).timestamp() - predstih * 60] | min -%}
  {%- endfor -%}
[% endif %]
  {#- Budík sa po zvonení posunie na ďalší deň. Ráno, ktoré už začalo, preto platí ďalej z pamäti. -#}
  {%- if bolo.get('den') == den -%}{%- set ns.t = [ns.t, bolo.od] | min -%}{%- endif -%}
  {%- endif -%}
  {%- set ns.z = ns.z + [{'f': f, 'd': den, 't': ns.t, 'p': loop.index0, 'skor': ns.t < presne}] -%}
  {%- endfor -%}
  {%- endif -%}
  {%- endfor -%}
  {%- set z = ns.z | sort(attribute='t,p') -%}
  {%- set stare = z | selectattr('t', 'le', now().timestamp()) | list -%}
  {%- set nove = z | selectattr('t', 'gt', now().timestamp()) | list -%}
  {%- if ns.ok and stare and nove -%}
  {%- set predtym = stare | selectattr('t', 'lt', stare[-1].t) | list -%}
  {%- set caka = predtym | length > 0 and stare[-1].f in ['den', 'noc'] and upokojil_sa(stare[-1].t) != 'true' -%}
  {%- set f = predtym[-1] if caka else stare[-1] -%}
  {{ {'ok': true, 'faza': f.f, 'den': f.d, 'od': f.t, 'skor': f.skor, 'do': 0 if caka else nove[0].t} }}
  {%- else -%}{{ {'ok': false, 'faza': '', 'den': '', 'od': 0, 'skor': false, 'do': 0} }}
  {%- endif -%}
# Podľa tohto sa pozná „do ďalšej zmeny plánu“. Zmena, ktorú človek urobil pred odchodom, po návrate neplatí.
kluc: >-
  {{ 'dovolenka' if is_state('input_boolean.redimo_domov_dovolenka', 'on')
[% if modul("odchod") %]
     else 'prec' if is_state('input_boolean.redimo_domov_odchod_prec', 'on')
[% endif %]
     else cas.faza ~ ' ' ~ cas.den }}
# Miestnosti: čo má platiť a prečo, čo ukazuje každý termostat a čo sme mu naposledy poslali.
izby: >-
  {%- set povely = state_attr('sensor.redimo_domov_kurenie', 'povely') or {} -%}
  {%- set okna = state_attr('sensor.redimo_domov_kurenie', 'okna') or {} -%}
  {%- set zavedene = state_attr('sensor.redimo_domov_kurenie', 'zavedene') or {} -%}
  {%- set teraz = now().timestamp() -%}
  {%- set ns = namespace(z=[], t=[], von=[], okno=none, clovek=none, snimace=[]) -%}
  {%- for id_, oblast in oblasti.items() -%}
  {%- set ns.t = [] -%}{%- set ns.von = [] -%}{%- set ns.snimace = [] -%}{%- set ns.okno = none -%}{%- set ns.clovek = none -%}
  {%- for e in area_entities(oblast) | sort if e not in kotly and states[e] is not none -%}
  {%- set s = states[e] -%}
  {%- set a = s.attributes -%}
  {%- set domena = e.split('.')[0] -%}
  {%- set zije = s.state not in ['unavailable', 'unknown'] -%}
  {%- set od = s.last_changed.timestamp() | int -%}
  {%- if domena == 'binary_sensor' and a.get('device_class') == 'window' -%}
  {#- Po reštarte sa čas zmeny stratí, preto otvorené okno drží pamäť. Snímač, ktorý hodinu mlčí, už o okne nerozhoduje. -#}
  {%- set bolo = okna.get(id_) -%}
  {%- if (s.state == 'on' and (bolo is not none or teraz - od >= 120)) or (bolo is not none and not zije and teraz - od < 3600) -%}
  {%- set ns.okno = [od, od if bolo is none else bolo, od if ns.okno is none else ns.okno] | min -%}
  {%- endif -%}
  {%- elif domena == 'sensor' and a.get('device_class') == 'temperature' and a.get('unit_of_measurement') == '°C'
      and not is_hidden_entity(e) and s.state | float(none) is not none -%}
  {%- set ns.snimace = ns.snimace + [s.state | float] -%}
  {%- elif domena == 'climate' and not ((s.name | slugify) ~ ' ' ~ s.object_id) | replace('_', ' ') | regex_search(ohrev)
      and (a.get('temperature_unit') == '°C' or not zije)
      and (25 <= a.max_temp <= 35 if a.get('max_temp') is number else not zije) -%}
  {%- set m = povely.get(e) or {} -%}
  {%- set ma = a.get('temperature') if a.get('temperature') is number else none -%}
  {%- set sedi = ma is not none and m.get('c') is number and (ma - m.c) | abs < 0.3 -%}
  {#- Klimatizácie v chladení sa modul nedotkne. Vypnutý termostat nechá človeku, okrem hlavice, ktorá pri najnižšej
      teplote sama ukazuje „off“: tú vypol náš vlastný povel. -#}
  {%- set riadi = ma is not none and (s.state == 'heat'
      or (s.state in ['auto', 'heat_cool'] and 'cool' not in (a.get('hvac_modes') or []))
      or (s.state == 'off' and sedi and m.c <= [[ najmenej ]] + 0.5)) -%}
  {#- Iná hodnota, než akú sme poslali a než akú mal predtým, je ruka človeka. -#}
  {%- set clovek = riadi and m.get('c') is number and not sedi and (m.ok or (ma - m.p) | abs >= 0.3) -%}
  {%- if clovek and ns.clovek is none -%}{%- set ns.clovek = ma -%}{%- endif -%}
  {%- set t = a.get('current_temperature') -%}
  {%- set ns.t = ns.t + [{'e': e, 'meno': s.name, 'zije': zije, 'riadi': riadi, 'vypnuty': s.state == 'off' and not riadi,
      'ma': ma, 'teplota': t if zije and t is number and -30 <= t <= 60 else none, 'hreje': a.get('hvac_action') == 'heating',
      'od': od, 'ozval': (s.last_reported | default(s.last_updated)).timestamp() | int, 'clovek': clovek, 'm': m,
      'krok': a.target_temp_step if a.get('target_temp_step') is number and a.target_temp_step > 0 else 0.5,
      'dole': a.min_temp if a.get('min_temp') is number else [[ najmenej ]],
      'hore': a.max_temp if a.get('max_temp') is number else [[ najviac ]]}] -%}
  {%- endif -%}
  {%- endfor -%}
  {%- set r = states('input_text.redimo_domov_kurenie_rucne_' ~ id_).split(';') -%}
  {%- set rucne = ns.clovek if ns.clovek is not none else (r[0] | float(none) if r | length == 2 and r[1] == kluc else none) -%}
  {%- set p = 'input_number.redimo_domov_kurenie_' -%}
  {%- set pohoda = states(p ~ 'pohoda_' ~ id_) | float(none) -%}
  {%- set usporna = states(p ~ 'usporna_' ~ id_) | float(none) -%}
  {%- set noc = states(p ~ 'noc_' ~ id_) | float(none) -%}
  {%- set ok = cas.ok and zavedene.get(id_) == '[[ najmenej ]] [[ najviac ]]' and none not in [pohoda, usporna, noc] -%}
  {%- set dovod = 'rucne' if rucne is not none else (kluc if kluc in ['dovolenka', 'prec'] else cas.faza) -%}
  {%- set podla = [[ najmenej ]] if not ok else rucne if dovod == 'rucne' else [usporna, noc] | min if dovod == 'dovolenka'
      else usporna if dovod in ['prec', 'den'] else noc if dovod == 'noc' else pohoda -%}
  {%- set zaklad = [ [[ najmenej ]], [ [[ najviac ]], podla] | min] | max -%}
  {%- set ciel = zaklad if ns.okno is none else [[ najmenej ]] -%}
  {%- for t in ns.t -%}
  {%- set ns.von = ns.von + [dict(t, chce=[t.dole, [t.hore, ((ciel / t.krok) | round(0) * t.krok) | round(2)] | min] | max)] -%}
  {%- endfor -%}
  {%- set teploty = ns.t | map(attribute='teplota') | reject('none') | list -%}
  {%- set teploty = teploty or (ns.snimace if ns.snimace | length == 1 and not ns.t else []) -%}
  {%- set ns.z = ns.z + [{'id': id_, 'ok': ok, 'okno': ns.okno, 'dovod': dovod, 'zaklad': zaklad, 'ciel': ciel,
      'clovek': ns.clovek, 'teplota': (teploty | sum / teploty | length) | round(1) if teploty else none, 't': ns.von}] -%}
  {%- endfor -%}
  {{ ns.z }}
[% endmacro %]
[# Kotol: vypínač, alebo termostat, ktorý ho spúšťa vysokou teplotou. Pri „stoj“ si termostat sám drží 15 °C, takže dom
   nevymrzne, ani keby Home Assistant prestal bežať. #]
[% macro stav_kotla() %]
kotol: >-
  {%- set s = states['[[ kotol ]]'] -%}
  {%- set a = s.attributes if s is not none else {} -%}
  {%- set zije = s is not none and s.state not in ['unavailable', 'unknown'] -%}
  {%- set od = s.last_changed.timestamp() | int if s is not none else 0 -%}
[% if kotol_termostat %]
  {%- set ma = a.get('temperature') if a.get('temperature') is number else none -%}
  {%- set hore = [30, a.max_temp if a.get('max_temp') is number else 30] | min | float -%}
  {%- set dole = [15, a.min_temp if a.get('min_temp') is number else 15] | max | float -%}
  {%- set riadi = zije and s.state != 'off' and ma is not none -%}
  {{ {'zije': zije, 'riadi': riadi, 'ma': ma, 'hore': hore, 'dole': dole, 'ide': riadi and ma >= hore - 0.3, 'od': od} }}
[% else %]
  {{ {'zije': zije, 'riadi': zije, 'ma': s.state if zije else none, 'hore': 'on', 'dole': 'off', 'ide': zije and s.state == 'on', 'od': od} }}
[% endif %]
[% endmacro %]
# Modul kurenie, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_datetime:
[% for id, nazov in [("rano", "ráno od"), ("den", "deň od"), ("vecer", "večer od"), ("noc", "noc od")] %]
  redimo_domov_kurenie_[[ id ]]:
    name: [[ ("Kúrenie v pracovný deň: " ~ nazov) | y ]]
    icon: mdi:clock-outline
    has_date: false
    has_time: true
  redimo_domov_kurenie_vikend_[[ id ]]:
    name: [[ ("Kúrenie cez víkend: " ~ nazov) | y ]]
    icon: mdi:clock-outline
    has_date: false
    has_time: true
[% endfor %]

[% if ns.oblasti or kotol or modul("budik") %]
input_number:
[% if kotol %]
  redimo_domov_kurenie_strop:
    name: "Prípustné prekročenie izbovej teploty"
    min: 0
    max: 5
    step: 0.1
    unit_of_measurement: "°C"
    mode: box
[% endif %]
[% if modul("budik") %]
  redimo_domov_kurenie_predstih:
    name: "Začať kúriť pred budíkom"
    icon: mdi:alarm
    min: 0
    max: 90
    step: 5
    unit_of_measurement: min
    mode: box
[% endif %]
[% for m in profil.miestnosti if m.oblast_ha %]
[% for id, nazov, ikona in [("pohoda", "keď si doma" if tyka else "keď ste doma", "mdi:sofa"), ("usporna", "úsporná", "mdi:leaf"),
                            ("noc", "v noci", "mdi:weather-night")] %]
  redimo_domov_kurenie_[[ id ]]_[[ m.id ]]:
    name: [[ ("Teplota " ~ m.kde ~ ": " ~ nazov) | y ]]
    icon: [[ ikona | y ]]
    min: [[ najmenej ]]
    max: [[ najviac ]]
    step: 0.5
    unit_of_measurement: "°C"
    mode: box
[% endfor %]
[% endfor %]

[% endif %]
[% if ns.oblasti %]
input_text:
[% for m in profil.miestnosti if m.oblast_ha %]
  redimo_domov_kurenie_rucne_[[ m.id ]]:
    name: [[ ("Ručná zmena teploty " ~ m.kde) | y ]]
    icon: mdi:hand-back-right
    max: 60
[% endfor %]

[% endif %]
# Čo modul poslal, o čom už povedal a čo robí kotol. Prežije reštart. Údaj None sa z pamäti vymaže.
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_kurenie_zapis
    sensor:
      - name: "Redimo Domov kúrenie"
        unique_id: redimo_domov_kurenie
        icon: mdi:radiator
        state: "{{ now().isoformat() }}"
        attributes:
[% for cast in ["povely", "okna", "spravy", "zavedene"] %]
          [[ cast ]]: >-
            {{ dict(dict((this.attributes.get('[[ cast ]]') or {}).items() | list
               + (trigger.event.data.get('[[ cast ]]') or {}).items() | list).items() | rejectattr('1', 'none') | list) }}
[% endfor %]
[% for cast in ["rano", "kotol"] %]
          [[ cast ]]: "{{ trigger.event.data.get('[[ cast ]]') or this.attributes.get('[[ cast ]]') or {} }}"
[% endfor %]

script:
  redimo_domov_kurenie_nastav:
    alias: "Nastav teplotu v miestnosti"
    description: >-
      Zmení cieľovú teplotu v jednej miestnosti do ďalšej zmeny plánu a vráti vetu, ako to dopadlo a dokedy to platí.
    icon: mdi:thermostat
    mode: queued
    max: 5
    fields:
      kde:
        name: "Kde"
        description: "Názov miestnosti, napríklad obývačka."
        required: true
        example: "obývačka"
        selector:
          text:
      teplota:
        name: "Teplota"
        description: "Teplota v stupňoch Celzia, [[ najmenej ]] až [[ najviac ]]. Prázdne, keď je vyplnená Zmena."
        example: "21"
        selector:
          number:
            min: [[ najmenej ]]
            max: [[ najviac ]]
            step: 0.5
      zmena:
        name: "Zmena"
        description: "O koľko stupňov pridať, alebo so znamienkom mínus ubrať. Keď je človeku zima, je to 1, keď teplo, -1."
        example: "1"
        selector:
          number:
            min: -5
            max: 5
            step: 0.5
    # Z hlasu príde ešte pocit: zima alebo teplo.
    variables:
[[ plan() | indent(6, true) ]]
      ziadane: "{{ kde | default('', true) | string | trim }}"
      izba: >-
        {%- from 'redimo_domov.jinja' import miesto -%}
        {%- set vhodne = izby | selectattr('t') | map(attribute='id') | list -%}
        {{ miesto(ziadane) if ziadane else (vhodne[0] if vhodne | length == 1 else '') }}
      i: "{{ (izby | selectattr('id', 'eq', izba) | list + [{'id': '', 'ok': false, 't': [], 'okno': none, 'zaklad': 0, 'teplota': none}])[0] }}"
      riadene: "{{ i.t | selectattr('riadi') | list }}"
      # „Je mi zima“ pri 22 stupňoch a nastavených 18 znamená 23, nie 19. Inak by sa nič nestalo.
      chcene: >-
        {%- set ako = pocit | default('', true) -%}
        {%- set je = ((i.teplota * 2) | round(0)) / 2 if i.teplota is not none else i.zaklad -%}
        {%- if teplota | default(none) | float(none) is not none -%}{{ teplota | float }}
        {%- elif ako == 'zima' -%}{{ [i.zaklad, je] | max + 1 }}
        {%- elif ako == 'teplo' -%}{{ [i.zaklad, je] | min - 1 }}
        {%- elif zmena | default(none) | float(0) != 0 -%}{{ i.zaklad + zmena | float }}
        {%- else -%}-100
        {%- endif -%}
      nova: "{{ ([ [[ najmenej ]], [ [[ najviac ]], ((chcene * 2) | round(0)) / 2] | min] | max) | float }}"
      prekazka: >-
        {%- from 'redimo_domov.jinja' import kde -%}
        {%- set tu = kde(izba) -%}
        {%- if izba == 'dom' or (not ziadane and not izba) -%}Neviem, v ktorej miestnosti. [[ povedz ]] napríklad: v obývačke o stupeň viac.
        {%- elif not tu -%}Takú miestnosť nepoznám.
        {%- elif not i.t -%}Nevidím {{ tu }} žiadny izbový termostat.
        {%- elif not i.t | selectattr('zije') | list -%}Termostat {{ tu }} neodpovedá, teplotu som nezmenila. [[ skontroluj ]] jeho batériu a spojenie.
        {%- elif not riadene and i.t | selectattr('vypnuty') | list -%}Kúrenie {{ tu }} je vypnuté na termostate. Kým ho tam niekto nezapne, teplotu nezmením.
        {%- elif not riadene -%}Termostat {{ tu }} mi teraz nedovolí nastaviť teplotu kúrenia.
        {%- elif not i.ok -%}Kúrenie ešte nemá nastavené časy alebo teploty, preto som nič nezmenila.
        {%- elif chcene == -100 -%}Nerozumela som, koľko stupňov nastaviť. Nič som nezmenila.
        {%- endif -%}
    sequence:
      - if: "{{ prekazka != '' }}"
        then:
          - variables:
              vysledok:
                ok: false
                veta: "{{ prekazka }}"
          - stop: "Teplota sa nedá zmeniť."
            response_variable: vysledok
      # Zapíše len želanie. Termostatom ho pošle automatizácia, ktorá stráži aj okno a opakovanie.
      - action: input_text.set_value
        target:
          entity_id: "input_text.redimo_domov_kurenie_rucne_{{ izba }}"
        data:
          value: "{{ nova }};{{ kluc }}"
      # Potvrdí len to, čo termostat naozaj ukazuje.
      - wait_template: >-
          {%- set ns = namespace(ok=true) -%}
          {%- for t in riadene if (state_attr(t.e, 'temperature') | float(-99) - nova) | abs > t.krok / 2 + 0.01 -%}
          {%- set ns.ok = false -%}
          {%- endfor -%}
          {{ ns.ok or i.okno is not none }}
        timeout: 8
        continue_on_timeout: true
      - variables:
          vysledok:
            ok: "{{ wait.completed }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import kde, teplota_slovom, cas_slovom -%}
              {%- set tu = kde(izba) -%}
              {%- set slovom = teplota_slovom(nova) -%}
              {%- if chcene > [[ najviac ]] -%}Viac než {{ slovom }} sa nastaviť nedá.{{ ' ' }}
              {%- elif chcene < [[ najmenej ]] -%}Menej než {{ slovom }} sa nastaviť nedá.{{ ' ' }}
              {%- endif -%}
              {%- if i.okno is not none -%}Teraz je {{ tu }} otvorené okno. Keď sa zatvorí, nastavím {{ slovom }}.
              {%- elif wait.completed -%}Nastavila som {{ tu }} {{ slovom }}.
              {%- else -%}Poslala som povel nastaviť {{ tu }} {{ slovom }}, termostat ho zatiaľ nepotvrdil. Skúsim to znova.
              {%- endif %} Platí{{ ', kým je zapnutá dovolenka' if kluc == 'dovolenka' else (', kým sa niekto nevráti domov' if kluc == 'prec'
                  else ', kým sa dom neupokojí' if not cas.do
                  else ' d' ~ cas_slovom(cas.do | timestamp_custom('%H:%M'), 'o', true)) }}.
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_kurenie_stav:
    alias: "Zisti teplotu a prečo sa kúri alebo nekúri"
    description: >-
      Vráti, koľko stupňov je v miestnosti, čo je nastavené a skutočný dôvod, prečo sa kúri alebo nekúri. Nič nemení.
    icon: mdi:home-thermometer
    mode: parallel
    max: 5
    fields:
      kde:
        name: "Kde"
        description: "Názov miestnosti, napríklad spálňa. Bez hodnoty je to celý dom."
        example: "spálňa"
        selector:
          text:
    variables:
[[ plan() | indent(6, true) ]]
      pamat: "{{ state_attr('sensor.redimo_domov_kurenie', 'kotol') or {} }}"
[% if kotol %]
[[ stav_kotla() | indent(6, true) ]]
      # Prečo kotol nebeží, hoci niekde treba kúriť. Prázdny text znamená, že beží.
      kotol_preco: >-
        {%- if not kotol.zije -%}kotol neodpovedá
        {%- elif not kotol.riadi -%}kotol je vypnutý na svojom termostate
        {%- elif kotol.ide -%}
        {%- elif pamat.get('rucne') == kluc -%}kotol niekto prepol ručne, znova ho začnem riadiť pri ďalšej zmene plánu
        {%- elif pamat.get('dovod') -%}{{ pamat.dovod }}
        {%- elif pamat.get('ochrana') -%}izbové teplomery mlčia a platí obmedzená ochrana pred mrazom
        {%- elif pamat.get('naslepo') -%}dlho neviem, koľko je v miestnostiach, a naslepo kotol nezapnem
        {%- elif pamat.get('c') and pamat.get('n', 0) >= 3 -%}kotol neprijal povel
        {%- elif now().timestamp() - pamat.get('od', 0) < 600 -%}kotol má krátku prestávku, o chvíľu ho zapnem
        {%- else -%}kotol sa ešte len zapína
        {%- endif -%}
      ide: "{{ kotol.ide }}"
[% else %]
      kotol_preco: ""
      ide: false
[% endif %]
      ziadane: "{{ kde | default('', true) | string | trim }}"
      izba: "{% from 'redimo_domov.jinja' import miesto %}{{ miesto(ziadane) if ziadane else 'dom' }}"
      i: "{{ (izby | selectattr('id', 'eq', izba) | list + [{'id': '', 'ok': false, 't': [], 'okno': none, 'teplota': none, 'dovod': ''}])[0] }}"
      # Kde je chladnejšie, než má byť. Rozdiel do pol stupňa je bežný, kotol sa pre neho nezapína.
      chladne: >-
        {%- set ns = namespace(z=[], mam=[]) -%}
        {%- for x in izby if x.okno is none -%}
        {%- for t in x.t if x.id not in ns.mam and t.riadi and t.teplota is not none and t.e not in (pamat.get('slepe') or {})
            and (t.ma - t.teplota >= 0.5 or (t.ma > t.teplota and (ide or t.hreje))) -%}
        {%- set ns.z = ns.z + [{'id': x.id, 'je': t.teplota, 'ma': t.ma, 'hreje': ide or t.hreje}] -%}
        {%- set ns.mam = ns.mam + [x.id] -%}
        {%- endfor -%}
        {%- endfor -%}
        {{ ns.z }}
      lebo: >-
        {{ {'rucne': 'niekto to tak nastavil', 'dovolenka': 'je zapnutá dovolenka', 'prec': 'nikto nie je doma', 'noc': 'je noc',
            'den': 'cez deň sa podľa plánu šetrí'}.get(i.dovod if i.id else (kluc if kluc in ['dovolenka', 'prec'] else cas.faza), '') }}
    sequence:
      - variables:
          vysledok:
            ok: "{{ izby | selectattr('t') | list | length > 0 if izba == 'dom' else i.teplota is not none }}"
            stupne: >-
              {%- from 'redimo_domov.jinja' import kde, teplota_slovom -%}
              {%- set tu = kde(izba) -%}
              {%- set riadi = i.t | selectattr('riadi') | list -%}
              {%- if izba == 'dom' -%}Neviem, v ktorej miestnosti. [[ povedz ]] napríklad: koľko je v spálni stupňov.
              {%- elif not tu -%}Takú miestnosť nepoznám.
              {%- elif i.teplota is not none -%}
              {%- set pol = (i.teplota * 2) | round(0) | int -%}
              {{ tu[:1] | upper ~ tu[1:] }} {{ 'sú' if pol in [4, 6, 8] else 'je' }} {{ teplota_slovom(i.teplota) }}{{ ', nastavené je ' ~ teplota_slovom(riadi[0].ma) if riadi }}.
              {%- elif not i.t -%}Neviem, {{ tu }} nemám čím merať teplotu.
              {%- elif not i.t | selectattr('zije') | list -%}Neviem, termostat {{ tu }} neodpovedá.
              {%- else -%}Neviem, termostat {{ tu }} teplotu nehlási.
              {%- endif -%}
            veta: >-
              {%- from 'redimo_domov.jinja' import kde, teplota_slovom, zoznam_slovom -%}
              {%- set slepe = pamat.get('slepe') or {} -%}
              {%- if izba == 'dom' -%}
              {%- set ns = namespace(vety=[], okna=[], mlci=[], slepe=[], teple=false, je=false) -%}
              {%- for x in izby if x.t -%}
              {%- set ns.je = true -%}
              {%- set zive = x.t | selectattr('zije') | list -%}
              {%- if not zive -%}{%- set ns.mlci = ns.mlci + [kde(x.id)] -%}
              {%- elif x.okno is not none -%}{%- set ns.okna = ns.okna + [kde(x.id)] -%}
              {%- elif zive | selectattr('e', 'in', slepe) | list -%}{%- set ns.slepe = ns.slepe + [kde(x.id)] -%}
              {%- else -%}{%- set ns.teple = true -%}
              {%- endif -%}
              {%- endfor -%}
              {%- if not ns.je -%}{%- set ns.vety = ['Nevidím žiadny izbový termostat.'] -%}
              {%- elif not cas.ok -%}{%- set ns.vety = ['Kúrenie ešte nemá nastavené časy, preto ho neriadim.'] -%}
              {%- else -%}
              {%- if chladne -%}
              {%- set x = chladne[0] -%}
              {%- set tam = kde(x.id) -%}
              {%- set ns.vety = ['Nekúri sa, lebo ' ~ kotol_preco ~ '.' if kotol_preco else ('Kúri sa.' if x.hreje else 'Termostaty majú kúriť.'),
                  tam[:1] | upper ~ tam[1:] ~ ' je ' ~ teplota_slovom(x.je) ~ ' a nastavené je ' ~ teplota_slovom(x.ma) ~ '.'] -%}
              {%- elif pamat.get('ochrana') -%}
              {%- set ns.vety = ['Izbové teplomery mlčia a platí obmedzená ochrana pred mrazom.'] -%}
              {%- elif ns.teple -%}
              {%- set ns.vety = ['Nekúri sa, lebo v izbách je dosť teplo.'] + (['Držím nižšiu teplotu, lebo ' ~ lebo ~ '.'] if lebo else []) -%}
              {#- Kotol stojí pre prehriatu izbu alebo strop hlavného teplomera: aj to povie. -#}
              {%- if kotol_preco and kotol_preco == pamat.get('dovod') -%}{%- set ns.vety = ns.vety + ['Kotol stojí, lebo ' ~ kotol_preco ~ '.'] -%}{%- endif -%}
              {%- endif -%}
              {%- if ns.okna -%}{%- set ns.vety = ns.vety + ['Pre otvorené okno sa nekúri ' ~ zoznam_slovom(ns.okna) ~ '.'] -%}{%- endif -%}
              {%- if ns.mlci -%}{%- set ns.vety = ns.vety + ['Termostat neodpovedá ' ~ zoznam_slovom(ns.mlci) ~ '.'] -%}{%- endif -%}
              {%- if ns.slepe -%}{%- set ns.vety = ns.vety + ['Termostat sa dlho neozval ' ~ zoznam_slovom(ns.slepe) ~ ', preto preň kotol nezapínam.'] -%}{%- endif -%}
              {%- endif -%}
              {{ ns.vety | join(' ') }}
              {%- else -%}
              {%- set tu = kde(izba) -%}
              {%- set Tu = tu[:1] | upper ~ tu[1:] -%}
              {%- set riadi = i.t | selectattr('riadi') | list -%}
              {%- set x = (chladne | selectattr('id', 'eq', izba) | list + [none])[0] -%}
              {%- set caka = namespace(ano=false) -%}
              {%- for t in riadi if i.ok and (t.ma - t.chce) | abs >= 0.3 -%}{%- set caka.ano = true -%}{%- endfor -%}
              {%- if not tu -%}Takú miestnosť nepoznám.
              {%- elif not i.t -%}Nevidím {{ tu }} žiadny izbový termostat.
              {%- elif not i.t | selectattr('zije') | list -%}Termostat {{ tu }} neodpovedá, preto neviem, či sa tam kúri. [[ skontroluj ]] jeho batériu a spojenie.
              {%- elif i.okno is not none -%}{{ Tu }} je otvorené okno, preto sa tam nekúri. Začnem, keď sa zatvorí.
              {%- elif not riadi and i.t | selectattr('vypnuty') | list -%}Kúrenie {{ tu }} je vypnuté na termostate.
              {%- elif not riadi -%}Termostat {{ tu }} teraz nekúri a teplotu kúrenia mi nedovolí nastaviť.
              {%- elif not cas.ok -%}Kúrenie ešte nemá nastavené časy, preto ho neriadim.
              {%- elif caka.ano -%}Termostat {{ tu }} ešte neprijal nové nastavenie, skúšam to znova.
              {%- elif i.teplota is none -%}Neviem, termostat {{ tu }} teplotu nehlási.
              {%- elif riadi | selectattr('e', 'in', slepe) | list -%}Termostat {{ tu }} sa dlho neozval, hoci kotol bežal, preto preň kotol nezapínam. [[ skontroluj ]] jeho batériu a spojenie.
              {%- else -%}
              {{ Tu }} je {{ teplota_slovom(x.je if x else i.teplota) }} a nastavené je {{ teplota_slovom(x.ma if x else riadi[0].ma) }}
              {{- ', ale ' ~ kotol_preco ~ '.' if x and kotol_preco else '. Kúri sa.' if x and x.hreje else '. Termostat má kúriť.' if x
                  else (', lebo ' ~ lebo if lebo else '') ~ '. Preto sa nekúri.' }}
              {%- endif -%}
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  # Jeden povel pre jeden termostat. Beží na pozadí, aby pokazený nezastavil ostatné.
  redimo_domov_kurenie_povel:
    alias: "Redimo Domov: pošli termostatu teplotu"
    mode: parallel
    max: 50
    sequence:
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel(true) }}"
      - action: climate.set_temperature
        continue_on_error: true
        target:
          entity_id: "{{ termostat }}"
        data:
          temperature: "{{ stupne }}"

  # V prázdnom dome by hlásenie nikto nepočul, preto ho len napíše. Napíše ho aj vtedy, keď sa hovoriť nedá. Premenná spravy
  # hovorí, o čom oznam je. Zapíše sa, až keď sa hlásenie naozaj začalo, inak sa o minútu skúsi znova. Skript, ktorý niekto
  # premenoval alebo má priveľa behov, sa totiž potichu nespustí.
  redimo_domov_kurenie_oznam:
    alias: "Redimo Domov: oznam o kúrení"
    mode: queued
    max: 10
    sequence:
      - variables:
          zaciatok: "{{ now().timestamp() }}"
          doma: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
      - if: "{{ doma }}"
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_povedz
            data:
              variables:
                text: "{{ text }}"
                miestnost: dom
                bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
                naliehave: "{{ naliehave | default(false) }}"
      - variables:
          hovori: "{{ doma and as_timestamp(state_attr('script.redimo_domov_povedz', 'last_triggered'), 0) >= zaciatok }}"
      - if: "{{ not hovori }}"
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_napis
            data:
              variables:
                text: "{{ text }}"
      - if: "{{ hovori or as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) >= zaciatok }}"
        then:
          - event: redimo_domov_kurenie_zapis
            event_data:
              spravy: "{{ spravy }}"

automation:
  # Spúšťače sú len čas a vlastní pomocníci. Prepínač dovolenky alebo odchodu v spúšťači by strážca hlasu zobral.
  - id: redimo_domov_kurenie_izby
    alias: "Kúrenie: teplota v miestnostiach"
    description: "Drží teplotu podľa plánu, rešpektuje ručnú zmenu a otvorené okno. Rovnakú hodnotu znova neposiela."
    mode: queued
    max: 5
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
[% if ns.oblasti %]
      - trigger: state
        entity_id:
[% for id in ns.oblasti %]
          - input_text.redimo_domov_kurenie_rucne_[[ id ]]
[% endfor %]
[% endif %]
    variables:
[[ plan() | indent(6, true) ]]
      praca: >-
        {%- from 'redimo_domov.jinja' import kde -%}
        {%- set okna = state_attr('sensor.redimo_domov_kurenie', 'okna') or {} -%}
        {%- set spravy = state_attr('sensor.redimo_domov_kurenie', 'spravy') or {} -%}
        {%- set zavedene = state_attr('sensor.redimo_domov_kurenie', 'zavedene') or {} -%}
        {%- set bolo = state_attr('sensor.redimo_domov_kurenie', 'rano') or {} -%}
        {%- set teraz = now().timestamp() | int -%}
        {%- set hranice = '[[ najmenej ]] [[ najviac ]]' -%}
        {%- set ns = namespace(povely=[], pamat=[], rucne=[], okna=[], zavedene=[], spravy=[], vety=[], teploty=[]) -%}
        {%- for i in izby if i.t -%}
        {%- set tu = kde(i.id) | string -%}
        {#- Nový pomocník má najnižšiu hodnotu. Rovnako ten, komu zmena hraníc v profile zneplatnila doterajšiu. -#}
        {%- if zavedene.get(i.id) != hranice -%}
        {%- set ns.zavedene = ns.zavedene + [(i.id, hranice)] -%}
        {%- for co, kolko in [('pohoda', 21), ('usporna', 18), ('noc', 18)] -%}
        {%- set e = 'input_number.redimo_domov_kurenie_' ~ co ~ '_' ~ i.id -%}
        {%- if states(e) | float([[ najmenej ]]) == [[ najmenej ]] -%}
        {%- set ns.teploty = ns.teploty + [{'e': e, 'c': [ [[ najmenej ]], [ [[ najviac ]], kolko] | min] | max}] -%}
        {%- endif -%}
        {%- endfor -%}
        {%- endif -%}
        {%- if i.okno is not none and i.id not in okna -%}{%- set ns.okna = ns.okna + [(i.id, i.okno)] -%}
        {%- elif i.okno is none and i.id in okna -%}
        {%- set ns.okna = ns.okna + [(i.id, none)] -%}
        {%- if ('okno ' ~ i.id) in spravy -%}{%- set ns.spravy = ns.spravy + [('okno ' ~ i.id, none)] -%}{%- endif -%}
        {%- endif -%}
        {%- if i.okno is not none and teraz - i.okno >= 1800 and now().month in [11, 12, 1, 2, 3] and ('okno ' ~ i.id) not in spravy
            and area_entities(oblasti[i.id]) | select('is_state_attr', 'device_class', 'window') | reject('is_state', 'off')
                | reject('in', [[ roly("dom.nehlasit") | y ]]) | list -%}
        {%- set ns.spravy = ns.spravy + [('okno ' ~ i.id, teraz)] -%}
        {%- set ns.vety = ns.vety + [tu[:1] | upper ~ tu[1:] ~ ' je vyše pol hodiny otvorené okno. Kúrenie tam počká, kým sa zatvorí.'] -%}
        {%- endif -%}
        {%- set text = states('input_text.redimo_domov_kurenie_rucne_' ~ i.id) -%}
        {%- if cas.ok and i.clovek is not none -%}
        {%- set ns.rucne = ns.rucne + [{'id': i.id, 'text': i.clovek ~ ';' ~ kluc}] -%}
        {%- elif cas.ok and ';' in text and text.split(';')[1] != kluc -%}
        {%- set ns.rucne = ns.rucne + [{'id': i.id, 'text': ''}] -%}
        {%- endif -%}
        {%- for t in i.t -%}
        {%- set termostat = 'Termostat ' ~ (t.meno ~ ' ' if i.t | length > 1 else '') ~ tu -%}
        {%- set sedi = t.riadi and (t.ma - t.chce) | abs < 0.3 -%}
        {%- set nove = t.m.get('c') is not number or (t.m.c - t.chce) | abs >= 0.05 -%}
        {%- if cas.ok and t.clovek -%}
        {%- set ns.pamat = ns.pamat + [(t.e, {'c': t.ma, 'p': t.ma, 'ok': true, 't': teraz, 'n': 0})] -%}
        {%- elif i.ok and t.riadi and i.clovek is none -%}
        {%- if sedi and (nove or not t.m.ok) -%}
        {%- set ns.pamat = ns.pamat + [(t.e, {'c': t.chce, 'p': t.ma, 'ok': true, 't': teraz, 'n': 0})] -%}
        {#- Tri pokusy po piatich minútach, potom už len raz za hodinu, aby hlavica nevybila batériu. -#}
        {%- elif not sedi and (nove or teraz - t.m.t >= (300 if t.m.n < 3 else 3600)) -%}
        {%- set ns.povely = ns.povely + [{'e': t.e, 'c': t.chce}] -%}
        {%- set ns.pamat = ns.pamat + [(t.e, {'c': t.chce, 'p': t.ma, 'ok': false, 't': teraz, 'n': 1 if nove else t.m.n + 1})] -%}
        {%- endif -%}
        {%- endif -%}
        {%- for druh, zle, dobre, veta in [
            ('povel ', i.ok and t.riadi and not sedi and not nove and not t.m.ok and t.m.n >= 3 and teraz - t.m.t >= 300, sedi,
             ' trikrát neprijal novú teplotu. [[ skontroluj ]] jeho batériu a spojenie, ja to budem skúšať ďalej.'),
            ('ticho ', not t.zije and teraz - t.od >= 3600, t.zije,
             ' už hodinu neodpovedá, preto teplotu neviem riadiť. [[ skontroluj ]] jeho batériu a spojenie.')] -%}
        {%- set kluc_spravy = druh ~ t.e -%}
        {%- if zle and kluc_spravy not in spravy -%}
        {%- set ns.spravy = ns.spravy + [(kluc_spravy, teraz)] -%}
        {%- set ns.vety = ns.vety + [termostat ~ veta] -%}
        {#- O tej istej poruche povie najskôr o deň znova, aj keď sa medzitým na chvíľu spamätá. -#}
        {%- elif dobre and kluc_spravy in spravy and teraz - spravy[kluc_spravy] >= 86400 -%}
        {%- set ns.spravy = ns.spravy + [(kluc_spravy, none)] -%}
        {%- endif -%}
        {%- endfor -%}
        {%- endfor -%}
        {%- endfor -%}
        {%- set rano = {'den': cas.den, 'od': cas.od} if cas.ok and cas.faza == 'rano' and cas.skor and bolo.get('den') != cas.den else {} -%}
        {%- set zapis = {'povely': dict(ns.pamat), 'okna': dict(ns.okna), 'zavedene': dict(ns.zavedene), 'rano': rano,
            'spravy': dict(ns.spravy | selectattr('1', 'none') | list)} -%}
        {{ {'povely': ns.povely, 'rucne': ns.rucne, 'teploty': ns.teploty, 'zapis': zapis, 'veta': ns.vety | join(' '),
            'spravy': dict(ns.spravy | rejectattr('1', 'none') | list),
            'treba': (ns.povely + ns.rucne + ns.pamat + ns.okna + ns.zavedene + ns.spravy) | length > 0 or rano | length > 0} }}
    conditions:
      - "{{ praca.treba }}"
      - "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel(true) }}"
    actions:
      - repeat:
          for_each: "{{ praca.teploty }}"
          sequence:
            - action: input_number.set_value
              continue_on_error: true
              target:
                entity_id: "{{ repeat.item.e }}"
              data:
                value: "{{ repeat.item.c }}"
      # Najprv si zapamätá, čo urobí, aby sa to o minútu neopakovalo.
      - event: redimo_domov_kurenie_zapis
        event_data:
          povely: "{{ praca.zapis.povely }}"
          okna: "{{ praca.zapis.okna }}"
          zavedene: "{{ praca.zapis.zavedene }}"
          spravy: "{{ praca.zapis.spravy }}"
          rano: "{{ praca.zapis.rano }}"
      - if: "{{ praca.veta != '' }}"
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_kurenie_oznam
            data:
              variables:
                text: "{{ praca.veta }}"
                spravy: "{{ praca.spravy }}"
      # Vymazanie ručnej zmeny spustí túto automatizáciu znova. Dovtedy musí byť pamäť zapísaná, inak by povel aj oznam odišli
      # dvakrát.
      - wait_template: >-
          {{ praca.zapis.povely.items() | reject('in', (state_attr('sensor.redimo_domov_kurenie', 'povely') or {}).items() | list)
             | list | length == 0
             and praca.spravy | reject('in', state_attr('sensor.redimo_domov_kurenie', 'spravy') or {}) | list | length == 0 }}
        timeout: 2
        continue_on_timeout: true
      - repeat:
          for_each: "{{ praca.rucne }}"
          sequence:
            - action: input_text.set_value
              continue_on_error: true
              target:
                entity_id: "input_text.redimo_domov_kurenie_rucne_{{ repeat.item.id }}"
              data:
                value: "{{ repeat.item.text }}"
      # Termostat, ktorý na povel nikdy neodpovie, by po čase obsadil miesto všetkým ostatným.
      - if: >-
          {{ praca.povely | length > 0 and is_state('script.redimo_domov_kurenie_povel', 'on')
             and (now() - states['script.redimo_domov_kurenie_povel'].last_changed).total_seconds() > 240 }}
        then:
          - action: script.turn_off
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_kurenie_povel
      - repeat:
          for_each: "{{ praca.povely }}"
          sequence:
            - action: script.turn_on
              target:
                entity_id: script.redimo_domov_kurenie_povel
              data:
                variables:
                  termostat: "{{ repeat.item.e }}"
                  stupne: "{{ repeat.item.c }}"

[% if kotol %]
  # Kotol zapína len skutočná potreba miestností. Hlas ani AI ho cez tento modul zapnúť nevedia, preto naň nie je skript.
  # Kontrola beží nezávisle aj vtedy, keď sa služba kotla nevráti.
  - id: redimo_domov_kurenie_over_kotol
    alias: "Kúrenie: overiť prijatie povelu"
    mode: restart
    triggers:
      - trigger: event
        event_type: redimo_domov_kurenie_over
    actions:
      - delay: 20
      - event: redimo_domov_kurenie_kontrola

  - id: redimo_domov_kurenie_kotol
    alias: "Kúrenie: spoločný kotol"
    description: "Zapne kotol, keď je v niektorej miestnosti chladnejšie, než má byť. Beží aj stojí aspoň desať minút."
    # Kotol, ktorý na povel nikdy neodpovie, by v režime single zastavil celé riadenie. Ďalší pokus visiaci povel zruší.
    mode: restart
    triggers:
      - trigger: event
        event_type: redimo_domov_kurenie_kontrola
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
    variables:
[[ plan() | indent(6, true) ]]
[[ stav_kotla() | indent(6, true) ]]
      # Pamäť kotla: c má bežať, ok potvrdil to, t posledný povel, n pokusy, od posledné prepnutie, bez odkedy chýbajú
      # údaje, naslepo dlho chýbajú, vypla kotol som preto vypla, rucne časť plánu s ručnou zmenou, slepe mlčiace termostaty.
      praca: >-
        {%- from 'redimo_domov.jinja' import kde -%}
        {%- set k = state_attr('sensor.redimo_domov_kurenie', 'kotol') or {} -%}
        {%- set spravy = state_attr('sensor.redimo_domov_kurenie', 'spravy') or {} -%}
        {%- set teraz = now().timestamp() | int -%}
        {%- set od = k.get('od', 0) -%}
        {%- from 'redimo_domov.jinja' import meranie, vonkajsia_teplota -%}
        {%- set von = (vonkajsia_teplota(7200) | from_json).t -%}
        {%- set mraz = von is not none and von < [[ volby.get("mraz_od", -5) | float(-5) ]] + (1 if k.get('mraz') else 0) -%}
        {%- set strop = states('input_number.redimo_domov_kurenie_strop') | float(0.5) -%}
        {%- set tolerancia = [[ (volby.get("tolerancia") if volby.get("tolerancia") is mapping else {}) | y ]] -%}
        {%- set ns = namespace(vie=false, ziada=false, slepe=[], spravy=[], vety=[], n=k, merania=[], ciele=[],
            chlad=false, horuco='') -%}
        {%- for i in izby if i.t -%}
        {%- if i.ok -%}{%- set ns.ciele = ns.ciele + [i.ciel] -%}{%- endif -%}
        {%- for t in i.t -%}
        {%- set stare = (k.get('merania') or {}).get(t.e) or {} -%}
        {%- set zmena = stare.od if stare and (t.teplota is none or stare.t == t.teplota) else [teraz, t.ozval] | min -%}
        {%- set ns.merania = ns.merania + [(t.e, {'od': zmena, 't': t.teplota if t.teplota is not none else stare.get('t')})] -%}
        {%- if not i.ok and t.riadi -%}{%- set ns.ciele = ns.ciele + [t.ma] -%}{%- endif -%}
        {%- if t.zije and t.teplota is not none -%}
        {%- set chyba = [t.ma, t.chce if i.ok else t.ma] | min - t.teplota if t.riadi else 0 -%}
        {%- set slepy = (k.get('slepe') or {}).get(t.e) -%}
        {%- if teraz - zmena >= (7200 if chyba > 0 else 18000) or (slepy is not none and t.ozval <= slepy)
            or (chyba > 0 and kotol.ide and teraz - ([t.ozval, od] | max) >= 3480) -%}
        {%- set ns.slepe = ns.slepe + [(t.e, t.ozval)] -%}
        {%- if ('slepy ' ~ t.e) not in spravy -%}
        {%- set ns.spravy = ns.spravy + [('slepy ' ~ t.e, teraz)] -%}
        {%- set problem = ' dlho hlási rovnakú teplotu.' if teraz - zmena >= 7200 else ' sa hodinu neozval, hoci kotol bežal.' -%}
        {%- set ns.vety = ns.vety + ['Termostat ' ~ kde(i.id) ~ problem ~ ' Kvôli nemu ho už nezapínam. [[ skontroluj ]] jeho batériu a spojenie.'] -%}
        {%- endif -%}
        {%- else -%}
        {%- set ns.vie = true -%}
        {%- set ns.chlad = ns.chlad or t.teplota < [7, [[ volby.get("chlad_od", 16) | float(16) ]]] | max -%}
        {%- set medza = tolerancia.get(i.id, strop) | float(strop) -%}
        {%- if t.riadi and i.okno is none and t.teplota > (i.ciel if i.ok else t.ma) + (medza if 0 <= medza <= 10 else strop) -%}
        {%- set ns.horuco = 'je prehriata izba, ' ~ kde(i.id) ~ ' je priveľmi teplo' -%}
        {%- endif -%}
        {%- set ns.ziada = ns.ziada or chyba >= 0.5 or (chyba > 0 and kotol.ide) -%}
        {%- endif -%}
        {%- endif -%}
        {%- endfor -%}
        {%- endfor -%}
        {%- set hlavny = meranie('[[ hlavny ]]', -30, 60, 7200, '[[ "current_temperature" if hlavny.startswith("climate.") else "" ]]') | float(none) -%}
        {%- set medza = [[ volby.get("strop_beh", 1.5) | float(1.5) ]] if kotol.ide else [[ volby.get("strop_pokoj", 0.5) | float(0.5) ]] -%}
        {%- set nad = hlavny is not none and ns.ciele and hlavny > ns.ciele | max + medza -%}
        {#- Prehriatu izbu zavrú jej hlavice. Kotol kvôli nej stojí, len keď teplo nepýta žiadna iná izba. -#}
        {%- set dovod = '' if ns.chlad else (ns.horuco if not ns.ziada else '') or ('hlavný teplomer prekročil strop kúrenia' if nad else '') -%}
        {%- set bez = none if ns.vie else (k.get('bez') or teraz) -%}
        {%- set naslepo = bez is not none and teraz - bez >= 3480 -%}
        {%- set chce = false if naslepo or dovod else (ns.ziada if ns.vie else kotol.ide and not ns.slepe) -%}
        {%- set ochrana = naslepo and mraz and ns.ciele | length > 0 and not dovod and ns.ciele | min > 15 -%}
[% if kotol_termostat %]
        {%- set rezerva = [0, [5, [[ volby.get("mraz_rezerva", 1) | float(1) ]]] | min] | max -%}
        {%- set ochrana = ochrana and ns.ciele | min > kotol.dole and rezerva > 0 -%}
        {%- set ma_byt = [kotol.dole + rezerva, ns.ciele | min, kotol.hore] | min if ochrana
            else (kotol.hore if chce else kotol.dole) -%}
[% else %]
[% if suhlas("mraz_cykly") %]
        {#- Najprv prestávka. Začiatok cyklu sa nemení reštartom ani kolísaním vonkajšej teploty. -#}
        {%- if ochrana -%}
        {%- set chce = (teraz - bez - 3480) % 3600 >= 2700 -%}
        {%- endif -%}
[% else %]
        {%- set ochrana = false -%}
[% endif %]
        {%- set ma_byt = kotol.hore if chce else kotol.dole -%}
[% endif %]
        {%- set mal_byt = k.get('ciel', kotol.hore if k.get('c') else kotol.dole) -%}
[% if kotol_termostat %]
        {%- set sedi = kotol.riadi and (kotol.ma - ma_byt) | abs < 0.3 -%}
        {%- set drzi = kotol.riadi and (kotol.ma - mal_byt) | abs < 0.3 -%}
[% else %]
        {%- set sedi = kotol.ma == ma_byt -%}
        {%- set drzi = kotol.ma == mal_byt -%}
[% endif %]
        {#- Kotol, ktorý po výpadku nabehol inak, neprepol človek. Ručná zmena je len taká, pri ktorej bol stále dostupný. -#}
        {%- set clovek = kotol.riadi and k.get('ok', false) and not drzi -%}
        {%- set rucne = kluc if clovek else (k.get('rucne') if k.get('rucne') == kluc and not drzi else none) -%}
        {%- set ruka = teraz if clovek else k.get('ruka', 0) -%}
        {%- if naslepo and mraz -%}{%- set rucne = kluc if teraz - ruka < 10800 else none -%}{%- endif -%}
        {%- set nove = 'c' not in k or mal_byt != ma_byt -%}
        {%- set smie = kotol.riadi and (rucne is none or (naslepo and kotol.ide and not chce and not ochrana)) -%}
        {%- set posli = smie and not sedi and (naslepo or teraz - od >= 600 or (not nove and k.n > 0))
            and (nove or teraz - k.t >= (20 if k.n == 1 else 600 if k.n == 2 else 3600 if k.n >= 3 else 300)) -%}
        {%- if posli -%}
        {%- set ns.n = dict(k, ciel=ma_byt, c=chce, ok=false, t=teraz, n=1 if nove else k.n + 1, od=teraz if nove or k.n == 0 else od) -%}
        {%- elif clovek -%}{%- set ns.n = dict(k, ok=false, t=0, n=0, od=teraz) -%}
        {%- elif smie and sedi and (nove or not k.ok) -%}{%- set ns.n = dict(k, ciel=ma_byt, c=chce, ok=true, t=k.get('t', 0), n=0, od=od) -%}
        {%- elif not kotol.riadi and k.get('ok', false) -%}{%- set ns.n = dict(k, ok=false, t=0, n=0) -%}
        {%- endif -%}
        {%- set vypla = naslepo and not ochrana and (posli and nove or k.get('vypla', false)) -%}
        {%- set n = dict(ns.n, bez=bez, naslepo=naslepo, vypla=vypla, rucne=rucne, slepe=dict(ns.slepe),
            merania=dict(ns.merania), dovod=dovod, mraz=mraz, ochrana=ochrana, ruka=ruka,
            ticho=0 if kotol.zije else (k.get('ticho') or kotol.od or teraz)) -%}
        {#- O tom, že kotol vypla, povie, až keď je naozaj vypnutý. Povel môže visieť alebo skončiť chybou. -#}
        {%- for kluc_spravy, zle, dobre, veta in [
            ('kotol povel', kotol.riadi and not sedi and not nove and rucne is none and k.n >= 3 and teraz - k.t >= 300, sedi,
             'Kotol trikrát neprijal povel ' ~ ('zapnúť' if chce else 'vypnúť') ~ ' sa. [[ skontroluj ]] ho, ja to budem skúšať ďalej.'),
            ('kotol ticho', not kotol.zije and teraz - n.ticho >= (1800 if ns.vie else 600), kotol.zije,
             'Kotol neodpovedá, neviem ho zapnúť ani vypnúť. [[ skontroluj ]] ho.'),
            ('kotol rucne', rucne is not none and chce and not kotol.ide, rucne is none,
             'Kotol niekto prepol ručne, hoci v izbách treba kúriť. Znova ho začnem riadiť pri ďalšej zmene plánu.'),
            ('kotol mraz', ochrana and sedi and rucne is none, not naslepo,
             'Izbové teplomery mlčia a vonku mrzne. Platí obmedzená ochrana pred mrazom. [[ skontroluj ]] termostaty.'),
            ('kotol naslepo', (vypla or naslepo and von is none and not ns.slepe) and sedi, not naslepo,
             'Hodinu neviem, koľko je v miestnostiach, preto kotol vypínam. [[ skontroluj ]] termostaty.')] -%}
        {%- if zle and kluc_spravy not in spravy -%}
        {%- set ns.spravy = ns.spravy + [(kluc_spravy, teraz)] -%}
        {%- set ns.vety = ns.vety + [veta] -%}
        {%- elif dobre and kluc_spravy in spravy and (kluc_spravy in ['kotol ticho', 'kotol povel'] or teraz - spravy[kluc_spravy] >= 86400) -%}
        {%- set ns.spravy = ns.spravy + [(kluc_spravy, none)] -%}
        {%- endif -%}
        {%- endfor -%}
        {%- for s, kedy in spravy.items() if s.startswith('slepy ') and s[6:] not in dict(ns.slepe) and teraz - kedy >= 86400 -%}
        {%- set ns.spravy = ns.spravy + [(s, none)] -%}
        {%- endfor -%}
        {{ {'naliehave': ns.chlad or (von is not none and von < 0) or (naslepo and von is none), 'posli': posli, 'chce': chce, 'ma_byt': ma_byt, 'kotol': n, 'veta': ns.vety | join(' '),
            'zabudni': dict(ns.spravy | selectattr('1', 'none') | list),
            'spravy': dict(ns.spravy | rejectattr('1', 'none') | list),
            'treba': posli or n != k or ns.spravy | length > 0} }}
    conditions:
      - "{{ praca.treba }}"
      - "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel(true) }}"
    actions:
      - event: redimo_domov_kurenie_zapis
        event_data:
          kotol: "{{ praca.kotol }}"
          spravy: "{{ praca.zabudni }}"
      - if: "{{ praca.veta != '' }}"
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_kurenie_oznam
            data:
              variables:
                text: "{{ praca.veta }}"
                spravy: "{{ praca.spravy }}"
                naliehave: "{{ praca.naliehave }}"
      - if: "{{ praca.posli }}"
        then:
          - if: "{{ praca.kotol.n == 1 }}"
            then:
              - event: redimo_domov_kurenie_over
[% if kotol_termostat %]
          - action: climate.set_temperature
            continue_on_error: true
            target:
              entity_id: [[ kotol ]]
            data:
              temperature: "{{ praca.ma_byt }}"
[% else %]
          - action: "switch.turn_{{ 'on' if praca.chce else 'off' }}"
            continue_on_error: true
            target:
              entity_id: [[ kotol ]]
[% endif %]

[% endif %]
intent_script:
  RedimoDomovKurenieNastav:
    action:
      - action: script.redimo_domov_kurenie_nastav
        data:
          kde: "{{ izba | default('') or preferred_area_id | default('') }}"
          teplota: "{{ stupne }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Teplotu sa mi nepodarilo zmeniť.' }}"
  RedimoDomovKurenieZmen:
    action:
      - action: script.redimo_domov_kurenie_nastav
        data:
          kde: "{{ izba | default('') or preferred_area_id | default('') }}"
          zmena: "{{ (o_kolko | default(1) | float(1)) * (-1 if smer | default('') == 'menej' else 1) }}"
          pocit: "{{ pocit | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Teplotu sa mi nepodarilo zmeniť.' }}"
  RedimoDomovKurenieStupne:
    action:
      - action: script.redimo_domov_kurenie_stav
        data:
          kde: "{{ izba | default('') or preferred_area_id | default('') }}"
        response_variable: vysledok
[% if modul("otazky") %]
      # Kde termostat teplotu nehlási, môže ju vedieť obyčajný teplomer.
      - if: "{{ not vysledok.ok }}"
        then:
          - action: script.redimo_domov_otazky_meranie
            data:
              kde: "{{ izba | default('') }}"
              odkial: "{{ preferred_area_id | default('') }}"
            response_variable: teplomer
          - if: "{{ teplomer.vie }}"
            then:
              - variables:
                  vysledok:
                    stupne: "{{ teplomer.veta }}"
              - stop: "Hotovo."
                response_variable: vysledok
[% endif %]
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.stupne if action_response else 'Teplotu sa mi nepodarilo zistiť.' }}"
  # „Prečo sa nekúri“ je otázka na celý dom, aj keď zaznela v kuchyni. „Prečo je tu zima“ na izbu, kde zaznela.
  RedimoDomovKureniePreco:
    action:
      - action: script.redimo_domov_kurenie_stav
        data:
          kde: "{{ izba | default('') or (preferred_area_id | default('') if tu | default('') else '') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Stav kúrenia sa mi nepodarilo zistiť.' }}"
