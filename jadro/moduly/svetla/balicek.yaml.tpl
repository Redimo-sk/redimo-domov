[# Roly: svetla.<izba> svetlá a vypínače, svetla.pohyb_<izba> snímače pohybu, svetla.jas_<izba> snímač jasu,
   svetla.nezhasinat čo má svietiť, aj keď sa zhasína celý dom. #]
[% set ns = namespace(pohyb={}, izby={}, jas=false, osoby=[], vsetci=true) %]
[% for m in profil.miestnosti %]
[% set _ = ns.izby.update({m.id: m.oblast_ha or ""}) %]
[% endfor %]
[% for m in profil.miestnosti if roly("svetla.pohyb_" ~ m.id) %]
[% set _ = ns.pohyb.update({m.id: roly("svetla.pohyb_" ~ m.id)}) %]
[% set ns.jas = ns.jas or rola("svetla.jas_" ~ m.id) is not none %]
[% endfor %]
[% for o in profil.osoby if o.rola != "host" %]
[% set ns.vsetci = ns.vsetci and o.pritomnost is not none %]
[% endfor %]
[# Prázdny dom rieši modul odchod, keď je nasadený: pozerá aj na televízor a po omyle svetlá vráti. #]
[% set prazdny_dom = ns.vsetci and not modul("odchod") %]
[% set nechat = roly("svetla.nezhasinat") %]
[# Svetlá, ktoré sa podarí prečítať, a čo o nich povedať. Vstup je premenná svetla. #]
[% macro nedostupne() %]
{%- set n = svetla | select('is_state', ['unavailable', 'unknown']) | list -%}
{%- set mena = n | map('state_attr', 'friendly_name') | select | list -%}
{%- if n | length == 1 %} Jedno svetlo je nedostupné{{ ': ' ~ mena[0] if mena }}.
{%- elif n %} Nedostupné sú {{ pocet_slovom(n | length, 'svetlo', 'svetlá', 'svetiel') }}
{{- ': ' ~ zoznam_slovom(mena) if mena | length == n | length and n | length < 4 }}.
{%- endif -%}
[% endmacro %]
[# Každé svetlo zo zoznamu dostane povel zvlášť a na pozadí, aby pokazené nezastavilo ostatné. #]
[% macro prepni(zoznam, sluzba) %]
- repeat:
    for_each: "{{ [[ zoznam ]] }}"
    sequence:
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_svetla_prepni
        data:
          variables:
            svetlo: "{{ repeat.item }}"
            sluzba: [[ sluzba | safe ]]
[% endmacro %]
[# Svetlo môže zhasnúť až o niekoľko sekúnd. Počká na to, aby bolo vidno, či medzitým niekto neprišiel. #]
[% macro pocka_na_zhasnutie(zoznam) %]
- wait_template: "{{ [[ zoznam ]] | select('is_state', 'on') | list | length == 0 }}"
  timeout: 15
  continue_on_timeout: true
[% endmacro %]
# Modul svetla, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
[% if ns.pohyb %]
  redimo_domov_svetla_pohyb:
    name: "Rozsvecovať pri pohybe"
    icon: mdi:motion-sensor
[% endif %]
[% if prazdny_dom %]
  redimo_domov_svetla_prazdny_dom:
    name: "Zhasnúť, keď nikto nie je doma"
    icon: mdi:home-export-outline
[% endif %]
  redimo_domov_svetla_noc:
    name: "Zhasnúť zabudnuté svetlá v noci"
    icon: mdi:lightbulb-night

input_datetime:
  redimo_domov_svetla_noc_cas:
    name: "Zabudnuté svetlá zhasnúť najskôr o"
    icon: mdi:clock-outline
    has_date: false
    has_time: true

# Čo dom túto noc už zhasol a či sa na to pýtal. Prežije reštart, inak by sa pýtal dvakrát.
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_svetla_noc
    sensor:
      - name: "Redimo Domov svetlá v noci"
        unique_id: redimo_domov_svetla_v_noci
        icon: mdi:lightbulb-night
        # začiatok noci v sekundách
        state: "{{ trigger.event.data.noc }}"
        attributes:
          opytane: "{{ trigger.event.data.opytane }}"
          zhasnute: "{{ trigger.event.data.zhasnute }}"

[% if ns.pohyb %]
input_number:
  redimo_domov_svetla_pohyb_minuty:
    name: "Zhasnúť po minútach bez pohybu"
    icon: mdi:timer-outline
    min: 1
    max: 60
    step: 1
    unit_of_measurement: min
    mode: box
[% if ns.jas %]
  redimo_domov_svetla_jas:
    name: "Rozsvecovať, keď je jas pod"
    icon: mdi:brightness-6
    min: 0
    max: 1000
    step: 5
    unit_of_measurement: lx
    mode: box
[% endif %]

# Kto naposledy zmenil svetlo v izbe. Podľa toho vie automatika, kedy má človek prednosť.
input_select:
[% for id in ns.pohyb %]
  redimo_domov_svetla_stav_[[ id ]]:
    name: [[ ("Svetlo " ~ profil.miestnost(id).kde ~ ": kto ho zmenil") | y ]]
    icon: mdi:lightbulb-question
    options: ["zhasnuté", "rozsvietila automatika", "rozsvietil človek", "zhasol človek"]
[% endfor %]

[% endif %]
script:
  redimo_domov_svetla_zhasni:
    alias: "Zhasni svetlá"
    description: >-
      Zhasne všetky svetlá v celom dome, na poschodí alebo v miestnosti a vráti vetu, ako to dopadlo.
    icon: mdi:lightbulb-off
    mode: queued
    max: 5
    fields:
      kde:
        name: "Kde"
        description: "Celý dom je dom. Inak názov miestnosti alebo poschodia, napríklad prízemie."
        example: "dom"
        selector:
          text:
    variables:
      ziadane: "{{ kde | default('dom', true) | string }}"
      kam: "{% from 'redimo_domov.jinja' import miesto %}{{ miesto(ziadane) }}"
      svetla: "{% from 'redimo_domov.jinja' import svetla_domu %}{{ svetla_domu(kam).split(',') | select | list if kam else [] }}"
      # Čo má svietiť stále, zhasne len človek, ktorý povie práve tú miestnosť.
      nechat: >-
        {{ [[ nechat | y ]] | select('in', svetla) | list if kam == 'dom' or kam in (floors() | list) else [] }}
      zhasnut: "{{ svetla | reject('in', nechat) | select('is_state', 'on') | list }}"
    sequence:
      [[ prepni("zhasnut", "homeassistant.turn_off") | trim | indent(6) ]]
      - if: "{{ zhasnut | length > 0 }}"
        then:
          - wait_template: "{{ zhasnut | select('is_state', 'on') | list | length == 0 }}"
            timeout: 5
            continue_on_timeout: true
      - variables:
          vysledok:
            ok: "{{ svetla | length > 0 and zhasnut | select('is_state', 'on') | list | length == 0 }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import kde as kde_je, zoznam_slovom, pocet_slovom, poschodia_domu -%}
              {%- set tu = '' if kam == 'dom' else ' ' ~ kde_je(kam) -%}
              {%- set svietia = zhasnut | select('is_state', 'on') | list -%}
              {%- set ostali = nechat | select('is_state', 'on') | map('state_attr', 'friendly_name') | select | list -%}
              {%- if not kam -%}Neviem, kde to je. {{ poschodia_domu() }}
              {%- elif not svetla -%}Nevidím{{ tu }} žiadne svetlo.
              {%- else -%}
              {%- if svietia -%}Nepodarilo sa mi zhasnúť{{ tu }} {{ pocet_slovom(svietia | length, 'svetlo', 'svetlá', 'svetiel') }}.
              {%- elif zhasnut -%}Zhasla som {{ 'všetky svetlá' if kam == 'dom' else 'svetlá' ~ tu }}.
              {%- elif not ostali -%}{{ 'Nič nesvieti.' if kam == 'dom' else 'Svetlá' ~ tu ~ ' už sú zhasnuté.' }}
              {%- endif -%}
              {%- if ostali %} Svietiť ostáva {{ zoznam_slovom(ostali) }}.{% endif -%}
[[ nedostupne() | indent(14, true) ]]
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_svetla_zapni:
    alias: "Zapni svetlá"
    description: >-
      Zapne všetky svetlá na poschodí alebo v miestnosti a vráti vetu, ako to dopadlo.
    icon: mdi:lightbulb-group
    mode: queued
    max: 5
    fields:
      kde:
        name: "Kde"
        description: "Názov miestnosti alebo poschodia, napríklad prízemie. Celý dom je dom."
        required: true
        example: "prízemie"
        selector:
          text:
    variables:
      ziadane: "{{ kde | default('', true) | string }}"
      kam: "{% from 'redimo_domov.jinja' import miesto %}{{ miesto(ziadane) }}"
      svetla: "{% from 'redimo_domov.jinja' import svetla_domu %}{{ svetla_domu(kam).split(',') | select | list if kam else [] }}"
      zapnut: "{{ svetla | select('is_state', 'off') | list }}"
    sequence:
      [[ prepni("zapnut", "homeassistant.turn_on") | trim | indent(6) ]]
      - if: "{{ zapnut | length > 0 }}"
        then:
          - wait_template: "{{ zapnut | reject('is_state', 'on') | list | length == 0 }}"
            timeout: 5
            continue_on_timeout: true
      - variables:
          vysledok:
            ok: "{{ svetla | length > 0 and zapnut | reject('is_state', 'on') | list | length == 0 }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import kde as kde_je, zoznam_slovom, pocet_slovom, poschodia_domu -%}
              {%- set tu = '' if kam == 'dom' else ' ' ~ kde_je(kam) -%}
              {%- set tma = zapnut | reject('is_state', 'on') | list -%}
              {%- if not kam -%}Neviem, kde to je. {{ poschodia_domu() }}
              {%- elif not svetla -%}Nevidím{{ tu }} žiadne svetlo.
              {%- else -%}
              {%- if tma -%}Nepodarilo sa mi zapnúť{{ tu }} {{ pocet_slovom(tma | length, 'svetlo', 'svetlá', 'svetiel') }}.
              {%- elif zapnut -%}Zapla som {{ 'všetky svetlá' if kam == 'dom' else 'svetlá' ~ tu }}.
              {%- elif svetla | select('is_state', 'on') | list -%}Svetlá{{ tu }} už svietia.
              {%- endif -%}
[[ nedostupne() | indent(14, true) ]]
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  # Jedno svetlo. Beží na pozadí, aby pokazené svetlo nezastavilo ostatné.
  redimo_domov_svetla_prepni:
    alias: "Redimo Domov: prepni svetlo"
    mode: parallel
    max: 100
    sequence:
      - action: "{{ sluzba }}"
        target:
          entity_id: "{{ svetlo }}"

automation:
[% if prazdny_dom %]
  - id: redimo_domov_svetla_prazdny_dom
    alias: "Svetlá: zhasnúť prázdny dom"
    description: "Zhasne, čo svietilo pri odchode. Čo sa zapne neskôr, nechá svietiť."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: template
        id: odchod
        value_template: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ not niekto_doma() }}"
        for:
          minutes: 10
      - trigger: homeassistant
        id: start
        event: start
    variables:
      snimace: [[ ns.pohyb.values() | sum(start=[]) | y ]]
      nechat: [[ nechat | y ]]
      # Po štarte nevie, čo svietilo pri odchode, preto berie to, čo svietilo pri štarte.
      hranica: "{{ now().timestamp() + (60 if trigger.id == 'start' else -600) }}"
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_svetla_prazdny_dom', 'on') }}"
      - "{% from 'redimo_domov.jinja' import niekto_doma %}{{ not niekto_doma() }}"
    actions:
      - if: "{{ trigger.id == 'start' }}"
        then:
          - delay:
              minutes: 10
      # Pohyb znamená, že doma predsa niekto je. Počká, najviac dve hodiny.
      - wait_template: >-
          {% from 'redimo_domov.jinja' import niekto_doma -%}
          {%- set ns = namespace(ticho=true) -%}
          {%- for s in snimace if states[s] is not none and (is_state(s, 'on')
              or (now() - states[s].last_changed).total_seconds() < 540) -%}{%- set ns.ticho = false -%}{%- endfor -%}
          {{ ns.ticho or niekto_doma() == 'true' }}
        timeout:
          hours: 2
        continue_on_timeout: false
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ not niekto_doma() }}"
      - variables:
          zhasnut: >-
            {%- from 'redimo_domov.jinja' import svetla_domu -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for s in svetla_domu().split(',') | select | reject('in', nechat) | select('is_state', 'on')
                if states[s].last_changed.timestamp() <= hranica -%}{%- set ns.z = ns.z + [s] -%}{%- endfor -%}
            {{ ns.z }}
      [[ prepni("zhasnut", "homeassistant.turn_off") | trim | indent(6) ]]
      # Kto sa vrátil práve v tej chvíli, neostane potme.
      [[ pocka_na_zhasnutie("zhasnut") | trim | indent(6) ]]
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
      [[ prepni("(zhasnut | select('is_state', 'off') | list)" | safe, "homeassistant.turn_on") | trim | indent(6) ]]

[% endif %]
[# Zhasne a zapíše si, čo tú noc zhasol a či sa už pýtal. Svetlo, ktoré neposlúchlo, si nezapíše a neskôr to skúsi znova. #]
[% macro zhasni_v_noci(zoznam, predtym, opytane) %]
- variables:
    zhasnut: "{{ [[ zoznam | safe ]] }}"
- repeat:
    for_each: "{{ zhasnut }}"
    sequence:
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_svetla_prepni
        data:
          variables:
            svetlo: "{{ repeat.item }}"
            sluzba: homeassistant.turn_off
- wait_template: "{{ zhasnut | select('is_state', 'on') | list | length == 0 }}"
  timeout: 15
  continue_on_timeout: true
- event: redimo_domov_svetla_noc
  event_data:
    noc: "{{ noc }}"
    opytane: "{{ [[ opytane | safe ]] }}"
    zhasnute: "{{ [[ predtym | safe ]] + zhasnut | reject('is_state', 'on') | list }}"
[% endmacro %]
  - id: redimo_domov_svetla_noc
    alias: "Svetlá: zhasnúť zabudnuté v noci"
    description: >-
      Keď už všetci spia, zhasne, čo ostalo svietiť. Kým je niekto hore, čaká, a v izbe bez snímača pohybu sa raz za noc spýta.
    mode: single
    max_exceeded: silent
    triggers:
      # Najskôr od tohto času a potom, len čo sa dom upokojí.
      - trigger: time
        at: input_datetime.redimo_domov_svetla_noc_cas
      - trigger: state
        entity_id: sensor.redimo_domov_bdenie
        to: "pokoj"
      # Reštart uprostred noci, zmeškaný čas a svetlo zabudnuté až nad ránom.
      - trigger: time_pattern
        minutes: "/10"
    variables:
      # Začiatok tejto noci v sekundách, cez deň nula. Noc trvá do rána podľa nastavenia, najmenej štyri a najviac desať hodín.
      noc: >-
        {%- set od, po = states('input_datetime.redimo_domov_svetla_noc_cas'), states('input_datetime.redimo_domov_noc_do') -%}
        {%- if od[2:3] == ':' -%}
        {%- set dnes = today_at(od) -%}
        {%- set zaciatok = dnes if dnes <= now() else dnes - timedelta(days=1) -%}
        {%- set do_rana = (today_at(po) - dnes).total_seconds() % 86400 if po[2:3] == ':' else 0 -%}
        {{ zaciatok.timestamp() | int if (now() - zaciatok).total_seconds() < [14400, [do_rana, 36000] | min] | max else 0 }}
        {%- else -%}0{%- endif -%}
      stare: >-
        {%- set s = states['sensor.redimo_domov_svetla_v_noci'] -%}
        {%- set dnes = s is not none and s.state == noc | string -%}
        {{ {'opytane': dnes and s.attributes.get('opytane') | bool(false),
            'zhasnute': (s.attributes.get('zhasnute') or []) | list if dnes else []} }}
      snimace: [[ ns.pohyb | y ]]
      nechat: [[ (nechat + roly("svetla.nocne")) | unique | list | y ]]
      # Čo svieti aspoň pol hodiny. Čo dom túto noc už zhasol a svieti zas, to si zažal človek a nechá mu to. „Vidi“ sú svetlá
      # v izbe, kde by snímač človeka prezradil. Snímač, ktorý mlčí alebo celé hodiny hlási pohyb, nevidí nič.
      zabudnute: >-
        {%- from 'redimo_domov.jinja' import svetla_domu -%}
        {%- set ns = namespace(vidi=[], pohyb=[], z=[]) -%}
        {%- for izba, oblast in [[ ns.izby | y ]].items() -%}
        {%- for s in states.binary_sensor if s.state in ['on', 'off'] and (s.entity_id in snimace.get(izba, [])
            or s.attributes.get('device_class') in ['motion', 'occupancy', 'presence'] and area_id(s.entity_id) == oblast) -%}
        {%- set trva = (now() - s.last_changed).total_seconds() -%}
        {%- set tu = svetla_domu(izba).split(',') -%}
        {%- if s.state == 'off' or trva < 14400 -%}{%- set ns.vidi = ns.vidi + tu -%}{%- endif -%}
        {%- if trva < (1790 if s.state == 'off' else 14400) -%}{%- set ns.pohyb = ns.pohyb + tu -%}{%- endif -%}
        {%- endfor -%}
        {%- endfor -%}
        {%- for e in svetla_domu().split(',') | select | reject('in', nechat + ns.pohyb + stare.zhasnute)
            if is_state(e, 'on') and (now() - states[e].last_changed).total_seconds() >= 1790 -%}
        {%- set ns.z = ns.z + [e] -%}
        {%- endfor -%}
        {{ {'vidi': ns.z | select('in', ns.vidi) | list, 'nevidi': ns.z | reject('in', ns.vidi) | list} }}
      # Po dobrej noci alebo v prázdnom dome sa nie je koho pýtať. Ani vtedy, keď sa dom už spýtal sám a nikto sa neozval.
      opytaj: >-
        {%- from 'redimo_domov.jinja' import niekto_doma -%}
        {%- set bdenie = 'sensor.redimo_domov_bdenie' -%}
        {{ zabudnute.nevidi | length > 0 and not stare.opytane and niekto_doma() == 'true'
           and now().timestamp() - state_attr(bdenie, 'dobru_noc') | int(0) > 43200
           and state_attr(bdenie, 'opytane') | int(0) <= state_attr(bdenie, 'naposledy') | int(0) }}
      hned: "{{ zabudnute.vidi + ([] if opytaj else zabudnute.nevidi) }}"
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_svetla_noc', 'on') }}"
      - "{% from 'redimo_domov.jinja' import niekto_hore %}{{ noc > 0 and niekto_hore() != 'true' }}"
      - "{{ hned | length > 0 or opytaj }}"
    actions:
      [[ zhasni_v_noci("hned", "stare.zhasnute", "stare.opytane or opytaj") | trim | indent(6) ]]
      - condition: template
        value_template: "{{ opytaj }}"
      # Otázku aj s tlačidlom „Nechať svietiť“ skladá balík redimo_domov_bdenie. Modul mu povie len, ktoré svetlá myslí.
      - event: redimo_domov_svetla_otazka
        event_data:
          svetla: "{{ zabudnute.nevidi }}"
      - wait_template: "{% from 'redimo_domov.jinja' import niekto_hore %}{{ niekto_hore() == 'true' }}"
        timeout:
          minutes: 15
        continue_on_timeout: true
      # Ozval sa. Svetlá ostanú, kým sa dom znova neupokojí, a druhýkrát sa už nepýta.
      - condition: template
        value_template: "{{ not wait.completed }}"
      [[ zhasni_v_noci("zabudnute.nevidi | select('is_state', 'on') | list",
                       "stare.zhasnute + (hned | reject('is_state', 'on') | list)", "true") | trim | indent(6) ]]

[% for id, snimace in ns.pohyb.items() %]
[% set m = profil.miestnost(id) %]
[# Keď má izba svetlá v profile, rozsvecujú sa len tie. Inak všetky v jej oblasti. #]
[% macro svetla_izby() %]
{%- from 'redimo_domov.jinja' import svetla_domu -%}
{%- set svetla = [% if roly("svetla." ~ id) %][[ roly("svetla." ~ id) | y ]][% else %]svetla_domu('[[ id ]]').split(',') | select | list[% endif %] | reject('in', [[ nechat | y ]]) | list -%}
[% endmacro %]
  - id: redimo_domov_svetla_pohyb_[[ id ]]
    alias: [[ ("Svetlá: pohyb " ~ m.kde) | y ]]
    description: "Rozsvieti pri pohybe v tme a zhasne, keď sa nikto nehýbe. Čo zapne človek, svieti dvakrát tak dlho."
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
      - trigger: state
        id: pohyb
        entity_id: [[ snimace | y ]]
        to: "on"
      - trigger: template
        id: svieti
        value_template: >-
          [[ svetla_izby() | trim | indent(10) ]]
          {{ svetla | select('is_state', 'on') | list | length > 0 }}
      - trigger: template
        id: nesvieti
        value_template: >-
          [[ svetla_izby() | trim | indent(10) ]]
          {{ svetla | reject('is_state', 'off') | list | length == 0 }}
      - trigger: time_pattern
        id: minuta
        minutes: "/1"
    variables:
      kto: input_select.redimo_domov_svetla_stav_[[ id ]]
      stav: "{{ states(kto) }}"
      snimace: [[ snimace | y ]]
      svetla: >-
        [[ svetla_izby() | trim | indent(8) ]]
        {{ svetla }}
      svieti: "{{ svetla | select('is_state', 'on') | list | length > 0 }}"
      zhasnute: "{{ svetla | reject('is_state', 'off') | list | length == 0 }}"
      povolene: "{{ is_state('input_boolean.redimo_domov_svetla_pohyb', 'on') }}"
      minuty: "{{ states('input_number.redimo_domov_svetla_pohyb_minuty') | float(3) }}"
      # Minúty bez pohybu. Keď niektorý snímač mlčí, nevie to, a preto nezhasína.
      pokoj: >-
        {%- set ns = namespace(s=100000) -%}
        {%- for s in snimace -%}
        {%- set ns.s = [ns.s, (now() - states[s].last_changed).total_seconds() if is_state(s, 'off') else 0] | min -%}
        {%- endfor -%}
        {{ ns.s / 60 }}
      odkedy: "{{ (now() - states[kto].last_changed).total_seconds() / 60 if states[kto] is not none else 0 }}"
      # Pri televízore sa nikto nehýbe a potme byť nechce, keď si svetlo zapol sám.
      pozera: >-
        {%- set ns = namespace(ide=false) -%}
        {%- for s in states.media_player if s.attributes.get('device_class') == 'tv'
            and area_id(s.entity_id) == [[ (m.oblast_ha or "") | y ]]
            and s.state not in ['off', 'standby', 'unavailable', 'unknown'] -%}{%- set ns.ide = true -%}{%- endfor -%}
        {{ ns.ide }}
      tma: >-
        {%- set podla_slnka = state_attr('sun.sun', 'elevation') | float(-90) < 4 -%}
[% if rola("svetla.jas_" ~ id) %]
        {%- set jas = states('[[ rola("svetla.jas_" ~ id) ]]') | float(-1) -%}
        {{ jas < states('input_number.redimo_domov_svetla_jas') | float(50) if jas >= 0 else podla_slnka }}
[% else %]
        {{ podla_slnka }}
[% endif %]
      # Čo sa má stať: nový stav izby a prípadne povel pre svetlá.
      novy: >-
        {%- if trigger.id == 'pohyb' -%}
        {{ 'rozsvietila automatika' if povolene and tma and not svieti and stav == 'zhasnuté' }}
        {%- elif trigger.id == 'svieti' -%}
        {{ 'rozsvietil človek' if stav != 'rozsvietila automatika' }}
        {%- elif trigger.id == 'nesvieti' -%}
        {{ 'zhasol človek' if stav in ['rozsvietila automatika', 'rozsvietil človek'] }}
        {%- elif stav == 'rozsvietila automatika' and svieti -%}
        {{ 'zhasnuté' if povolene and pokoj >= minuty }}
        {%- elif stav == 'rozsvietil človek' and svieti -%}
        {{ 'zhasnuté' if povolene and pokoj >= 2 * minuty and odkedy >= 2 * minuty and not pozera }}
        {%- elif stav == 'zhasol človek' and not svieti -%}
        {{ 'zhasnuté' if pokoj >= 2 * minuty and odkedy >= 2 * minuty }}
        {%- elif stav != 'zhasnuté' and zhasnute and odkedy >= 1 -%}zhasnuté
        {%- elif svieti and stav in ['zhasnuté', 'zhasol človek'] and odkedy >= 1 -%}rozsvietil človek
        {%- endif -%}
    conditions:
      - "{{ novy != '' and novy != stav }}"
    actions:
      # Najprv kto, až potom svetlá, inak by vlastný povel vyzeral ako ruka človeka.
      - action: input_select.select_option
        continue_on_error: true
        target:
          entity_id: "{{ kto }}"
        data:
          option: "{{ novy }}"
      - variables:
          zmenit: >-
            {{ svetla | reject('is_state', 'on') | list if novy == 'rozsvietila automatika'
               else (svetla | select('is_state', 'on') | list if novy == 'zhasnuté' else []) }}
      [[ prepni("zmenit", "\"homeassistant.turn_{{ 'on' if novy == 'rozsvietila automatika' else 'off' }}\"")
         | trim | indent(6) ]]
      # Kto vošiel práve vtedy, keď svetlo zhasínalo, by ostal potme. Snímač sa pri tej istej osobe druhýkrát neozve.
      - condition: template
        value_template: "{{ novy == 'zhasnuté' and zmenit | length > 0 }}"
      [[ pocka_na_zhasnutie("zmenit") | trim | indent(6) ]]
      - condition: template
        value_template: "{{ is_state(kto, 'zhasnuté') and tma and snimace | select('is_state', 'on') | list | length > 0 }}"
      - action: input_select.select_option
        continue_on_error: true
        target:
          entity_id: "{{ kto }}"
        data:
          option: "rozsvietila automatika"
      [[ prepni("(zmenit | select('is_state', 'off') | list)" | safe, "homeassistant.turn_on") | trim | indent(6) ]]

[% endfor %]
intent_script:
  RedimoDomovSvetlaZhasniVsetky:
    action:
      - action: script.redimo_domov_svetla_zhasni
        data:
          kde: dom
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Svetlá sa mi nepodarilo zhasnúť.' }}"
  RedimoDomovSvetlaZhasniPoschodie:
    action:
      - action: script.redimo_domov_svetla_zhasni
        data:
          kde: "{{ poschodie }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Svetlá sa mi nepodarilo zhasnúť.' }}"
  RedimoDomovSvetlaZapniPoschodie:
    action:
      - action: script.redimo_domov_svetla_zapni
        data:
          kde: "{{ poschodie }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Svetlá sa mi nepodarilo zapnúť.' }}"
  RedimoDomovSvetlaStavIzby:
    speech:
      text: >-
        {%- from 'redimo_domov.jinja' import kde, svetla_domu, zoznam_slovom, pocet_slovom -%}
        {%- set svetla = svetla_domu(izba).split(',') | select | list -%}
        {%- set svietia = svetla | select('is_state', 'on') | list -%}
        {%- if not svetla -%}Nevidím {{ kde(izba) }} žiadne svetlo.
        {%- else -%}
        {%- if svietia -%}Áno, {{ kde(izba) }} {{ 'svietia' if 2 <= svietia | length <= 4 else 'svieti' }} {{ pocet_slovom(svietia | length, 'svetlo', 'svetlá', 'svetiel') }}.
        {%- elif svetla | select('is_state', 'off') | list -%}Nie, {{ kde(izba) }} nič nesvieti.
        {%- else -%}Neviem.
        {%- endif -%}
[[ nedostupne() | indent(8, true) ]]
        {%- endif -%}
  RedimoDomovSvetlaKtoreSvietia:
    speech:
      text: >-
        {%- from 'redimo_domov.jinja' import kde, svetla_domu, zoznam_slovom, pocet_slovom -%}
        {%- set svetla = svetla_domu().split(',') | select | list -%}
        {%- set ns = namespace(kde=[], v_izbach=[]) -%}
        {%- for id in [[ profil.miestnosti | map(attribute="id") | list | y ]] -%}
        {%- set tu = svetla_domu(id).split(',') | select | list -%}
        {%- if tu | select('is_state', 'on') | list -%}{%- set ns.kde = ns.kde + [kde(id)] -%}{%- endif -%}
        {%- set ns.v_izbach = ns.v_izbach + tu -%}
        {%- endfor -%}
        {%- set ine = svetla | reject('in', ns.v_izbach) | select('is_state', 'on') | map('state_attr', 'friendly_name') | select | list -%}
        {%- if not svetla -%}V dome nevidím žiadne svetlo.
        {%- else -%}
        {%- if ns.kde -%}Svieti sa {{ zoznam_slovom(ns.kde) }}.{%- endif -%}
        {%- if ine -%}{{ ' Mimo izieb svieti ' if ns.kde else 'Svieti ' }}{{ zoznam_slovom(ine) }}.{%- endif -%}
        {%- if not ns.kde and not ine -%}Nič nesvieti.{%- endif -%}
[[ nedostupne() | indent(8, true) ]]
        {%- endif -%}
