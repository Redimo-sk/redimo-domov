[# Hlásenia celej domácnosti. Miestnosť bez satelitu aj reproduktora sa tu neobjaví, nahlas v nej nie je čím hovoriť. #]
[% set ns = namespace(izby={}, hlasenia=[], mena=[]) %]
[% for m in profil.miestnosti if m.satelit or m.reproduktor %]
[% set _ = ns.izby.update({m.id: {"satelit": m.satelit or "", "reproduktor": m.reproduktor or "", "oblast": m.oblast_ha, "nazov": m.nazov | lower}}) %]
[% set _ = ns.mena.append(m.id ~ " (" ~ m.nazov ~ ")") %]
[% set _ = m.hlasenia and ns.hlasenia.append(m.id) %]
[% endfor %]
[% set telefony = roly("oznamenia.telefony") %]
[# Predstavenie: zoznamy sa musia zmestiť do 255 znakov pomocníka, inak by sa zápis nepodaril a veta by sa opakovala.
   Veľká domácnosť má preto namiesto id krátke značky. Na miestnosť treba „?id “ a ešte čas, od kedy sa čaká. #]
[% set pred = namespace(osoby=[], ludia={}, jednotky={}, izby={}) %]
[% set vela_osob = profil.osoby | map(attribute="id") | join(" ") | length > 255 %]
[% for o in profil.osoby %]
[% set _ = pred.osoby.append(o.id | kod if vela_osob else o.id) %]
[% set _ = pred.ludia.update({pred.osoby | last: o.id}) %]
[% endfor %]
[% set s_jednotkou = profil.miestnosti | selectattr("satelit") | list %]
[% set tyka = profil.asistentka.oslovovanie == "tykanie" %]
[% set skuste = "skús" if tyka else "skúste" %]
[# Celé predstavenie zaznie v dome raz, v ďalších miestnostiach už len krátke. #]
[% set kratke = "Ešte sa predstavím. Som " ~ profil.asistentka.meno ~ ", hlasová asistentka s umelou inteligenciou. Môžem sa mýliť, dôležité veci si preto " ~ ("over" if tyka else "overte") ~ "." %]
[% set o_pamati = ("Pamätám si len to, o čo ma " ~ ("požiadaš" if tyka else "požiadate") ~ " slovami zapamätaj si. Na povel zabudni to zmažem. Celú pamäť vypne správca domácnosti, je to modul Pamäť a pripomienky.") if modul("pamat") else "Pamäť mám vypnutú." %]
[% set vyber_hlasu = ["miestny"] + hlas.ponuka | list if suhlas("prirodzeny_hlas") and hlas.ponuka else [] %]
[% set vela_izieb = s_jednotkou | map(attribute="id") | join("? ") | length > 241 %]
[% for m in s_jednotkou %]
[% set _ = pred.jednotky.update({m.satelit: m.id | kod if vela_izieb else m.id}) %]
[% set _ = pred.izby.update({m.satelit: m.id}) %]
[% endfor %]
[# Správa odišla. Chyba odoslania beh skončí skôr. #]
[% macro prijal() %]
- event: redimo_domov_prijate
  event_data:
    co: "{{ znacka }} {{ telefon }}"
[% endmacro %]
[% set prijate = "(state_attr('sensor.redimo_domov_prijate', 'posledne') or [])" | safe %]
[# Začala sa správa naozaj posielať? Skript, ktorý niekto premenoval alebo má priveľa behov, sa potichu nespustí. Premenná
   zaciatok je čas tesne pred ňou. #]
[% macro odislo() %]
as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) >= zaciatok
[%- endmacro %]
[# Platí hlásenie ešte? Budík, ktorý medzitým niekto vypol, už budiť nesmie. Kto hlásenie poslal, dal k nemu prepínač kym, ktorý
   musí byť zapnutý bez prerušenia aspoň od času kym_od. Zapnutý znova neskôr už patrí niečomu inému. #]
[% macro ziadane() %](kym == '' or is_state(kym, 'on') and states[kym].last_changed.timestamp() <= kym_od)[% endmacro %]
[# Bežné hlásenie preruší poplach, ktorý práve prišiel, a kým nezaznie všade, ďalšie počká. Poplach nepreruší nič, ani druhý. #]
[% macro volno() %]
(poplach or not (is_state('script.redimo_domov_povedz_poplach', 'on') or is_state('script.redimo_domov_povedz_neskor', 'on')))
[%- endmacro %]
[% macro plati() %]([[ ziadane() ]] and [[ volno() ]])[% endmacro %]
[# Znie hlásenie na zariadení izby ešte? Jednotka to hlási stavom. Reproduktor sa spozná podľa adresy hlasu Home Assistanta. Kto
   nehlási, čo hrá, hovorí, kým neprestane hrať. Len keď hudbu pri hlásení nepreruší a pred ním už hrala, nevie sa to. #]
[% macro znie(zariadenie) %]
[% if zariadenie == "satelit" %]
is_state(satelit, 'responding')
[%- else %]
(states(reproduktor) in ['playing', 'buffering']
   and ('/tts_proxy/' in state_attr(reproduktor, 'media_content_id') | default('', true) | string
        or state_attr(reproduktor, 'media_content_id') in [none, ''] and not (hralo and [[ vlozi() ]])))
[%- endif %]
[% endmacro %]
[# Reproduktor, ktorý vie hlásenie vložiť do hudby, pri ňom svoj stav nemení. #]
[% macro vlozi() %](state_attr(reproduktor, 'supported_features') | int(0)) | bitwise_and(1048576) > 0[% endmacro %]
# Modul hlas, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
  redimo_domov_ticho:
    name: "Tichý režim"
    icon: mdi:volume-off
  redimo_domov_dovolenka:
    name: "Dovolenka"
    icon: mdi:bag-suitcase
[% if suhlas("rozhovor_dnes") %]
  # Súhrn dňa skladá integrácia redimo_domov a len vtedy, keď je tento prepínač zapnutý.
  redimo_domov_dnes:
    name: "Rozhovor vie o dnešku"
    icon: mdi:calendar-text
[% endif %]

[% if s_jednotkou or vyber_hlasu %]
input_select:
[% endif %]
[% if vyber_hlasu %]
  # Hovorí integrácia redimo_domov (tts.py). Kým si človek nevyberie prirodzený hlas, z domu neodíde nič.
  redimo_domov_hlas:
    name: "Hlas asistentky"
    icon: mdi:account-voice
    options: [[ vyber_hlasu | y ]]
[% endif %]
[% if s_jednotkou %]
  # Počúvanie bez oslovenia riadi integrácia redimo_domov (pocuvanie.py), tu si ho človek len vyberie.
  redimo_domov_pocuva_dalej:
    name: "Po odpovedi počúvať ďalej"
    icon: mdi:ear-hearing
    options: ["nikdy", "po otázke", "vždy"]

[% endif %]
input_datetime:
  redimo_domov_noc_od:
    name: "Noc od"
    icon: mdi:weather-night
    has_date: false
    has_time: true
  redimo_domov_noc_do:
    name: "Noc do"
    icon: mdi:weather-sunset-up
    has_date: false
    has_time: true

# Čo už o predstavení asistentky vieme. Človek to nenastavuje.
input_text:
  redimo_domov_predstavenie_osoby:
    name: "Predstavenie: známe osoby"
    max: 255
  # „izba“ už počula, „?izba“ čaká na deň, „@čas“ od kedy sa čaká, „@pisane“ dom bez jednotky to už dostal.
  redimo_domov_predstavenie_izby:
    name: "Predstavenie: miestnosti"
    max: 255
  # Noví členovia, ktorým predstavenie ešte neprišlo do telefónu.
  redimo_domov_predstavenie_telefon:
    name: "Predstavenie: čaká na telefón"
    max: 255

automation:
  # Jednotka, ktorá ostala visieť v počúvaní alebo odpovedi, sa znovu načíta, najviac dvakrát za hodinu. Potom to
  # povie človeku, raz za deň. Sleduje všetky jednotky, aj tie, ktoré profil ešte nepozná. Počúvanie trvá sekundy,
  # odpoveď aj niekoľko minút (súhrn, rozprávka), preto má dlhší čas, inak by ju strážca prerušil.
  - id: redimo_domov_jednotka_strazca
    alias: "Redimo Domov: zaseknutá hlasová jednotka"
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    actions:
      - repeat:
          for_each: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for s in states.assist_satellite if (now() - s.last_changed).total_seconds()
                  >= {'listening': 120, 'responding': 600}.get(s.state, 1e9) -%}
            {%- set ns.z = ns.z + [s.entity_id] -%}
            {%- endfor -%}
            {{ ns.z }}
          sequence:
            - variables:
                jednotka: "{{ repeat.item }}"
                pokusy: >-
                  {{ (state_attr('sensor.redimo_domov_obnovy_jednotiek', 'obnovy') or {}).get(repeat.item, [])
                     | select('gt', now().timestamp() - 3600) | list }}
                povedane: >-
                  {{ (state_attr('sensor.redimo_domov_obnovy_jednotiek', 'hlasene') or {}).get(repeat.item, 0) }}
            # Po pokuse dostane jednotka dve minúty, aby sa spamätala.
            - if: "{{ pokusy | length < 2 and (not pokusy or now().timestamp() - pokusy | max >= 120) }}"
              then:
                # Pokus sa zapíše vopred. Chyba obnovy beh ukončí a bez zápisu by sa skúšala stále tá istá jednotka.
                - event: redimo_domov_jednotka_obnova
                  event_data:
                    jednotka: "{{ jednotka }}"
                    druh: obnovy
                - action: homeassistant.reload_config_entry
                  continue_on_error: true
                  target:
                    entity_id: "{{ jednotka }}"
              else:
                - if: >-
                    {{ pokusy | length >= 2 and now().timestamp() - pokusy | max >= 120
                       and now().timestamp() - povedane >= 86400 }}
                  then:
                    - variables:
                        zaciatok: "{{ now().timestamp() }}"
                    - action: script.turn_on
                      continue_on_error: true
                      target:
                        entity_id: script.redimo_domov_napis
                      data:
                        variables:
                          text: >-
                            {% from 'redimo_domov.jinja' import kde %}{% set k = kde(area_id(jednotka)) %}Hlasová jednotka
                            {{- ' ' ~ k if k else '' }} ostala visieť a ani po dvoch obnoveniach sa nespamätala. Odpojte ju na
                            chvíľu od napájania a znova zapojte.
                    # Správa, ktorá neodišla, sa o minútu skúsi znova.
                    - if: "{{ [[ odislo() ]] }}"
                      then:
                        - event: redimo_domov_jednotka_obnova
                          event_data:
                            jednotka: "{{ jednotka }}"
                            druh: hlasene

[% if s_jednotkou %]
  # Niekto hovoril a prepis je prázdny. Že sa to povie len raz za sebou, stráži integrácia, ona aj vie, či jednotka smie počúvať.
  - id: redimo_domov_nerozumela
    alias: "Redimo Domov: nerozumela som"
    mode: parallel
    max: 10
    triggers:
      - trigger: event
        event_type: redimo_domov_nerozumela
    variables:
      veta: [[ ("Nerozumela som, " ~ skuste ~ " to ešte raz.") | y ]]
    conditions:
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import je_ticho %}{{ je_ticho() != 'true' }}"
    actions:
      - if: "{{ trigger.event.data.pocuva | default(false) }}"
        then:
          - action: assist_satellite.start_conversation
            continue_on_error: true
            target:
              entity_id: "{{ trigger.event.data.jednotka }}"
            data:
              start_message: "{{ veta }}"
              preannounce: false
              # Na čo človek odpovedal, pridá AI až integrácia. Volanie služby vidia aj cudzie integrácie.
              extra_system_prompt: "Prepis reči bol prázdny, preto si povedala: {{ veta }}"
        else:
          - action: assist_satellite.announce
            continue_on_error: true
            target:
              entity_id: "{{ trigger.event.data.jednotka }}"
            data:
              message: "{{ veta }}"
              preannounce: false

[% endif %]
  # Akt o umelej inteligencii, čl. 50: človek sa dozvie, že hovorí s umelou inteligenciou. Vypnúť sa to nedá.
  - id: redimo_domov_predstavenie
    alias: "Redimo Domov: predstavenie asistentky"
    initial_state: true
    mode: parallel
    max: 20
    triggers:
[% if pred.jednotky %]
      # Z „processing“ do „responding“ ide len odpoveď človeku. Hlásenie domu začína z „idle“.
      - trigger: state
        id: rozhovor
        entity_id: [[ pred.jednotky.keys() | list | y ]]
        from: processing
        to: responding
[% endif %]
      - trigger: homeassistant
        event: start
      - trigger: event
        event_type: automation_reloaded
      - trigger: time_pattern
        minutes: "/5"
    variables:
      kratke: [[ kratke | y ]]
      cele: [[ (kratke ~ " " ~ o_pamati) | y ]]
      osoby: [[ pred.osoby | y ]]
      ludia: [[ pred.ludia | y ]]
      jednotky: [[ pred.jednotky | y ]]
      izby_jednotiek: [[ pred.izby | y ]]
    actions:
      # Kým pomocníci nie sú načítaní, nič sa nerozhoduje.
      - condition: template
        value_template: >-
          {{ states['input_text.redimo_domov_predstavenie_osoby'] is not none
             and states['input_text.redimo_domov_predstavenie_izby'] is not none
             and states['input_text.redimo_domov_predstavenie_telefon'] is not none
             and not is_state('input_text.redimo_domov_predstavenie_osoby', 'unavailable')
             and not is_state('input_text.redimo_domov_predstavenie_izby', 'unavailable')
             and not is_state('input_text.redimo_domov_predstavenie_telefon', 'unavailable') }}
      - variables:
          zname: "{{ states('input_text.redimo_domov_predstavenie_osoby').split() | reject('eq', 'unknown') | list }}"
      # Kto pribudol do domu, ktorý už niekoho pozná, dostane to raz aj do svojho telefónu.
      - if: "{{ zname | length > 0 and osoby | reject('in', zname) | list | length > 0 }}"
        then:
          - action: input_text.set_value
            target:
              entity_id: input_text.redimo_domov_predstavenie_telefon
            data:
              value: >-
                {{ (states('input_text.redimo_domov_predstavenie_telefon').split() + osoby | reject('in', zname) | list)
                   | select('in', osoby) | unique | join(' ') }}
      # Pribudla osoba (alebo je to prvý raz): predstaví sa znova všade. Po odobratí sa len upraví zoznam. Dom, ktorý len píše do
      # telefónov, to ostatným neopakuje, nový člen to dostane sám.
      - if: "{{ osoby | reject('in', zname) | list | length > 0[[ (" and zname | length == 0" if telefony and not pred.jednotky else "") | safe ]] }}"
        then:
          - action: input_text.set_value
            target:
              entity_id: input_text.redimo_domov_predstavenie_izby
            data:
              value: ""
      - if: "{{ zname != osoby }}"
        then:
          - action: input_text.set_value
            target:
              entity_id: input_text.redimo_domov_predstavenie_osoby
            data:
              value: "{{ osoby | join(' ') }}"
[% if telefony %]
      # Kým jeho telefón nejde alebo ho nemá, čaká. Číslo správy bráni, aby ju ten istý telefón dostal dvakrát.
      - repeat:
          for_each: "{{ states('input_text.redimo_domov_predstavenie_telefon').split() | select('in', osoby) | list }}"
          sequence:
            - if: "{{ [[ prijate ]] | select('match', 'predstavenie_' ~ ludia[repeat.item] ~ ' ') | list | length > 0 }}"
              then:
                - action: input_text.set_value
                  target:
                    entity_id: input_text.redimo_domov_predstavenie_telefon
                  data:
                    value: "{{ states('input_text.redimo_domov_predstavenie_telefon').split() | reject('eq', repeat.item) | join(' ') }}"
              else:
                - condition: template
                  value_template: >-
                    {%- from 'redimo_domov.jinja' import telefony_osob -%}
                    {{ telefony_osob([ludia[repeat.item]], [[ telefony | y ]] | reject('is_state', 'unavailable') | list) != '' }}
                - action: script.redimo_domov_napis
                  data:
                    text: "{{ cele }}"
                    osoby: "{{ [ludia[repeat.item]] }}"
                    sukromne: true
                    cislo: "{{ 'predstavenie_' ~ ludia[repeat.item] }}"
[% endif %]
      - variables:
          veta: >-
            {{ kratke if states('input_text.redimo_domov_predstavenie_izby').split() | reject('match', '[?@]') | list else cele }}
[% if pred.jednotky %]
      # Deň čakania uplynul: napíše to raz za všetky miestnosti, ktoré čakajú.
      - variables:
          cakanie: >-
            {{ states('input_text.redimo_domov_predstavenie_izby').split() | select('match', '@[0-9]')
               | map('replace', '@', '') | map('int', 0) | list }}
      - if: "{{ cakanie | length > 0 and now().timestamp() - cakanie[0] >= 86400 }}"
        then:
          - variables:
              zaciatok: "{{ now().timestamp() }}"
          - action: script.redimo_domov_napis
            data:
              text: "{{ veta }}"
          - condition: template
            value_template: "{{ [[ odislo() ]] }}"
          - action: input_text.set_value
            target:
              entity_id: input_text.redimo_domov_predstavenie_izby
            data:
              value: >-
                {{ states('input_text.redimo_domov_predstavenie_izby').split() | reject('match', '@[0-9]')
                   | map('replace', '?', '') | unique | join(' ') }}
      - condition: trigger
        id: rozhovor
      - variables:
          satelit: "{{ trigger.entity_id }}"
      # Počká na koniec rozhovoru. Keď jednotka hneď počúva ďalej, čaká znova.
      - repeat:
          sequence:
            - wait_template: "{{ is_state(satelit, 'idle') }}"
              timeout: 120
              continue_on_timeout: true
            - delay: 2
          until: "{{ is_state(satelit, 'idle') or repeat.index >= 5 }}"
      - condition: template
        value_template: >-
          {{ is_state(satelit, 'idle')
             and jednotky[satelit] not in states('input_text.redimo_domov_predstavenie_izby').split() }}
      # Najprv si poznačí, že miestnosť čaká. Vybavená je, až keď veta zaznela alebo prišla písomne. V noci sa čaká na deň.
      - action: input_text.set_value
        target:
          entity_id: input_text.redimo_domov_predstavenie_izby
        data:
          value: >-
            {#- Miestnosť, ktorá už v dome nie je alebo má novú značku, zo zoznamu vypadne. Inak by sa raz nezmestil. -#}
            {%- set znacky = jednotky.values() | list -%}
            {%- set zname = znacky + znacky | map('regex_replace', '^', '?') | list -%}
            {%- set stare = states('input_text.redimo_domov_predstavenie_izby').split() -%}
            {%- set t = stare | select('in', zname) | list + stare | select('match', '@[0-9]') | list -%}
            {%- set r = '?' ~ jednotky[satelit] -%}
            {%- if r not in t -%}{%- set t = t + [r] -%}{%- endif -%}
            {%- if not t | select('match', '@[0-9]') | list -%}{%- set t = t + ['@' ~ (now().timestamp() | int)] -%}{%- endif -%}
            {{ t | join(' ') }}
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import je_ticho %}{{ je_ticho() != 'true' }}"
      - action: script.redimo_domov_povedz
        data:
          text: "{{ veta }}"
          miestnost: "{{ izby_jednotiek[satelit] }}"
        response_variable: odpoved
      - condition: template
        value_template: "{{ odpoved is mapping and (odpoved.povedane or odpoved.napisane) }}"
      - action: input_text.set_value
        target:
          entity_id: input_text.redimo_domov_predstavenie_izby
        data:
          value: >-
            {%- set r = jednotky[satelit] | string -%}
            {%- set t = (states('input_text.redimo_domov_predstavenie_izby').split() | reject('in', [r, '?' ~ r]) | list) + [r] -%}
            {%- if not t | select('match', '[?]') | list -%}{%- set t = t | reject('match', '@[0-9]') | list -%}{%- endif -%}
            {{ t | join(' ') }}
[% else %]
      # Dom bez hlasovej jednotky to dostane raz písomne.
      - condition: template
        value_template: "{{ '@pisane' not in states('input_text.redimo_domov_predstavenie_izby').split() }}"
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - action: script.redimo_domov_napis
        data:
          text: "{{ veta }}"
      - condition: template
        value_template: "{{ [[ odislo() ]] }}"
      - action: input_text.set_value
        target:
          entity_id: input_text.redimo_domov_predstavenie_izby
        data:
          value: "@pisane"
[% endif %]

template:
[% if ns.izby %]
  # Kde sa posledné hlásenie naozaj ozvalo. Skript povedz podľa toho vie, či má text aj napísať.
  - triggers:
      - trigger: event
        event_type: redimo_domov_povedane
    sensor:
      - name: "Redimo Domov povedané"
        unique_id: redimo_domov_povedane
        icon: mdi:bullhorn
        state: "{{ trigger.event.data.hovor }}"
        attributes:
          hotove: >-
            {{ (this.attributes.get('hotove', []) if this.state == trigger.event.data.hovor else []) + [trigger.event.data.izba] }}
          pocute: >-
            {{ (this.attributes.get('pocute', []) if this.state == trigger.event.data.hovor else [])
               + ([trigger.event.data.izba] if trigger.event.data.ok else []) }}
[% endif %]
[% if telefony %]
  # Ktorému telefónu ktorá správa odišla. Odoslanie, ktoré skončí chybou, sa sem nezapíše. Či ju telefón aj ukázal, dom nevie.
  - triggers:
      - trigger: event
        event_type: redimo_domov_prijate
    sensor:
      - name: "Redimo Domov prijaté"
        unique_id: redimo_domov_prijate
        icon: mdi:message-check
        state: "{{ trigger.event.data.co }}"
        attributes:
          posledne: "{{ ((this.attributes.get('posledne') or []) + [trigger.event.data.co])[-60:] }}"
[% endif %]
  # Kedy sme ktorú jednotku obnovili a kedy o nej napísali. Prežije reštart.
  - triggers:
      - trigger: event
        event_type: redimo_domov_jednotka_obnova
    sensor:
      - name: "Redimo Domov obnovy jednotiek"
        unique_id: redimo_domov_obnovy_jednotiek
        icon: mdi:restart-alert
        state: "{{ now().timestamp() | int }}"
        attributes:
          obnovy: >-
            {%- set stare = this.attributes.get('obnovy', {}) -%}
            {%- set d = trigger.event.data -%}
            {%- if d.druh == 'obnovy' -%}
            {%- set cerstve = stare.get(d.jednotka, []) | select('gt', now().timestamp() - 3600) | list -%}
            {{ dict(stare, **{d.jednotka: cerstve + [now().timestamp() | int]}) }}
            {%- else -%}{{ stare }}{%- endif -%}
          hlasene: >-
            {%- set stare = this.attributes.get('hlasene', {}) -%}
            {%- set d = trigger.event.data -%}
            {{ dict(stare, **{d.jednotka: now().timestamp() | int}) if d.druh == 'hlasene' else stare }}

script:
  redimo_domov_povedz:
    alias: "Povedz"
    description: >-
      Povie správu nahlas v miestnosti alebo v celom dome. V noci a v tichom režime ju len napíše.
    icon: mdi:bullhorn
    # Poradie držia dva rady nižšie. V jednom by poplach čakal, kým sa dohovorí bežné hlásenie, a to môže trvať minúty.
    # Bežné hlásenia tu čakajú v rade. Strop je vysoko, aby sa cez ne poplach vždy dostal na začiatok.
    mode: parallel
    max: 200
    fields:
      text:
        name: "Text"
        description: "Celá veta po slovensky, bez skratiek, čísla a časy slovom."
        required: true
        example: "Práčka je hotová."
        selector:
          text:
      miestnost:
        name: "Miestnosť"
        description: [[ ("Kde to má zaznieť: dom" ~ (" alebo " if ns.mena else "") ~ (ns.mena | join(", ")) ~ ". Bez hodnoty je to dom.") | y ]]
        example: "dom"
        selector:
          text:
      naliehave:
        name: "Naliehavé"
        description: "Áno len pri nebezpečenstve, napríklad pri úniku vody. Povie sa aj v noci. Inak nie."
        default: false
        selector:
          boolean:
    variables:
      # Premenné sa vypočítajú, keď hlásenie príde, nie keď sa dostane na rad.
      prislo: "{{ now().timestamp() }}"
      sprava: "{{ text | default('', true) | string | trim }}"
      surne: "{{ naliehave | default(false) | bool(false) }}"
      izby: [[ ns.izby | y ]]
      hlasenia: [[ ns.hlasenia | y ]]
      miesto: >-
        {%- set m = miestnost | default('dom', true) | string | trim | lower -%}
        {%- set ns = namespace(id='dom' if m == 'dom' else '') -%}
        {%- for id_, i in izby.items() if m in [id_, i.oblast | lower, i.nazov] -%}{%- set ns.id = id_ -%}{%- endfor -%}
        {{ ns.id }}
      # Poplach dohľadu ide aj do izieb s vypnutými hláseniami. AI ani človek toto pole nemá.
      ciele: >-
        {{ izby | list if surne and vsade | default(false) | bool(false)
           else hlasenia if miesto == 'dom' else [miesto] if miesto else hlasenia if surne else [] }}
      # Tieto polia dáva len iný modul, AI ani človek ich nemá.
      kym: "{{ plati_kym | default('', true) }}"
      kym_od: "{{ plati_od | default(0, true) }}"
      # S len_nahlas sa hlásenie, ktoré nikde nezaznie, nenapíše do telefónov ani do aplikácie. Kamery ho tak nepošlú všetkým.
      napisat: "{{ not len_nahlas | default(false) | bool(false) }}"
      # Naliehavé hlásenie pre celý dom. Budík, minútka alebo otázka v jednej izbe zaznie aj v noci, na rad však počká.
      poplach: "{{ surne and kym == '' and miesto in ['dom', ''] }}"
    sequence:
[% if ns.izby %]
[% for rad, ktore in [("poplach", "poplach"), ("bezne", "not poplach")] %]
      - if: "{{ sprava != '' and [[ ktore | safe ]] }}"
        then:
          - action: script.redimo_domov_povedz_[[ rad ]]
            data:
[% for x in ["sprava", "prislo", "surne", "ciele", "kym", "kym_od", "poplach", "napisat"] %]
              [[ x ]]: "{{ [[ x ]] }}"
[% endfor %]
            response_variable: vysledok
          - stop: "Hotovo."
            response_variable: vysledok
[% endfor %]
[% else %]
      - if: "{{ sprava != '' and napisat and [[ ziadane() ]] }}"
        then:
          - action: script.redimo_domov_napis
            data:
              text: "{{ sprava }}"
          - variables:
              vysledok: {povedane: false, napisane: true}
          - stop: "Domácnosť nemá čím hovoriť, správa je napísaná."
            response_variable: vysledok
[% endif %]
      - variables:
          vysledok: {povedane: false, napisane: false}
      - stop: "Niet čo povedať."
        response_variable: vysledok

[% if ns.izby %]
[% for rad, nazov in [("poplach", "poplach v poradí"), ("bezne", "hlásenie v poradí")] %]
  redimo_domov_povedz_[[ rad ]]:
    alias: [[ ("Redimo Domov: " ~ nazov) | y ]]
    # Ďalšie počká, kým sa dohovorí predošlé.
    mode: queued
    max: 20
    sequence:
[% if rad == "poplach" %]
      # Bežné hlásenie sa medzitým preruší. Na izbu, ktorá to nevie, ostatné nečakajú.
      - wait_template: "{{ states('script.redimo_domov_povedz_izba') != 'on' and states('script.redimo_domov_vyslov') != 'on' }}"
        timeout: 5
        continue_on_timeout: true
[% else %]
      # Kým znie poplach, bežné hlásenie počká. Dlhšie než minútu nečaká, to sa už len napíše.
      - wait_template: "{{ [[ volno() ]] }}"
        timeout: 60
        continue_on_timeout: true
[% endif %]
      - if: "{{ not [[ ziadane() ]] }}"
        then:
          - variables:
              vysledok: {povedane: false, napisane: false}
          - stop: "Niet čo povedať."
            response_variable: vysledok
      - variables:
          ticho: >-
            {% from 'redimo_domov.jinja' import je_ticho %}{{ je_ticho() == 'true' }}
          neskoro: "{{ now().timestamp() - prislo | float > 60 }}"
          # Vzniká, až keď je hlásenie na rade. Dve, ktoré prišli naraz, by inak mali rovnaké označenie.
          hovor: "{{ 'h' ~ (now().timestamp() * 1000000) | int }}"
      # Nenaliehavá správa sa v tichu alebo po minúte čakania už len napíše.
      - if: "{{ not ciele or (not surne and (ticho or neskoro)) }}"
        then:
          - if: "{{ napisat }}"
            then:
              - action: script.redimo_domov_napis
                data:
                  text: "{{ sprava }}"
          - variables:
              vysledok: "{{ {'povedane': false, 'napisane': napisat} }}"
          - stop: "Správa je napísaná."
            response_variable: vysledok
      - repeat:
          for_each: "{{ ciele }}"
          sequence:
            - action: script.turn_on
              target:
                entity_id: script.redimo_domov_povedz_izba
              data:
                variables:
                  izba: "{{ repeat.item }}"
                  sprava: "{{ sprava }}"
                  hovor: "{{ hovor }}"
                  surne: "{{ surne }}"
                  kym: "{{ kym }}"
                  kym_od: "{{ kym_od }}"
                  poplach: "{{ poplach }}"
      # Skončí, až keď hlásenie nikde neznie, aj dlhé alebo zrušené. Podľa toho ostatné moduly vedia, že ho nesmú pretnúť, a
      # ďalšie hlásenie nezastaví povel, ktorý patril tomuto. Izba, ktorá skončila chybou, sa neozve, rozhoduje aj jej skript.
      # Keď ho prerušil poplach, nečaká: ten hovorí ďalej a ďalšie bežné hlásenie začne až po ňom.
      - wait_template: >-
          {{ not [[ volno() ]] or states('script.redimo_domov_povedz_izba') != 'on'
             or is_state('sensor.redimo_domov_povedane', hovor)
             and (state_attr('sensor.redimo_domov_povedane', 'hotove') or []) | length >= ciele | length }}
        timeout: 900
        continue_on_timeout: true
      - variables:
          prerusene: "{{ not [[ volno() ]] }}"
      # Hlas, ktorý prestal platiť počas prípravy, sa zastaví hneď, ako zaznie. Ďalšie hlásenie počká, aby nezastavil jeho.
      - wait_template: "{{ [[ ziadane() ]] or is_state('script.redimo_domov_vyslov', 'off') }}"
        timeout: 10
        continue_on_timeout: true
      - variables:
          pocute: >-
            {{ (state_attr('sensor.redimo_domov_povedane', 'pocute') or [])
               if is_state('sensor.redimo_domov_povedane', hovor) else [] }}
          # Prerušené hlásenie sa nezopakuje. Kto ho nepočul celé, nájde ho v telefóne.
          pisat: "{{ napisat and [[ ziadane() ]] and (pocute | length == 0 or prerusene and pocute | length < ciele | length) }}"
          vysledok: "{{ {'povedane': pocute | length > 0, 'napisane': pisat} }}"
      - if: "{{ pisat }}"
        then:
          - action: script.redimo_domov_napis
            data:
              text: "{{ sprava }}"
      - stop: "Hotovo."
        response_variable: vysledok

[% endfor %]
  # Jedna miestnosť. Skúša, čo má, kým sa niečo naozaj neozve. Pri nebezpečenstve skúsi najprv všetko miestnym hlasom, ten
  # nečaká na internet.
  redimo_domov_povedz_izba:
    alias: "Redimo Domov: hlásenie v miestnosti"
    mode: parallel
    max: 40
    variables:
      izby: [[ ns.izby | y ]]
      satelit: "{{ izby.get(izba, {}).get('satelit', '') }}"
      reproduktor: "{{ izby.get(izba, {}).get('reproduktor', '') }}"
      mrtve: ['unavailable', 'unknown']
      # Približne ako dlho sa text hovorí, v sekundách. Čaká sa, kým naozaj znie, najviac dvakrát toľko: taký pomalý hlas nie je
      # a zariadenie, ktoré ostalo visieť, nesmie dlho zdržať ďalšie hlásenie, môže to byť poplach.
      dlzka: "{{ [3 + (sprava | length / 13) | int, 300] | min }}"
      sluzby: [[ {"asistentka": hlas.entita or "", "miestny": hlas.miestny or ""} | y ]]
    sequence:
      # So satelitom sa práve niekto rozpráva, neskáče mu do reči. Poplach počká len chvíľu.
      - if: "{{ satelit != '' and states(satelit) in ['listening', 'processing', 'responding'] }}"
        then:
          - wait_template: "{{ is_state(satelit, 'idle') or not [[ plati() ]] }}"
            timeout: "{{ 2 if poplach else 15 }}"
            continue_on_timeout: true
[% for surne, pokusy in [
     ("true", [("satelit", "miestny"), ("reproduktor", "miestny"), ("satelit", "asistentka"), ("reproduktor", "asistentka")]),
     ("false", [("satelit", "asistentka"), ("satelit", "miestny"), ("reproduktor", "asistentka"), ("reproduktor", "miestny")])] %]
      - if: "{{ surne == [[ surne ]] }}"
        then:
[% for zariadenie, druh in pokusy %]
          - if: >-
              {{ [[ plati() ]] and [[ zariadenie ]] != '' and states([[ zariadenie ]]) not in mrtve
[% if zariadenie == "reproduktor" or druh == "miestny" %]
                 and sluzby.[[ druh ]] != '' and states(sluzby.[[ druh ]]) != 'unavailable'
[% endif %]
              }}
            then:
[% if zariadenie == "reproduktor" %]
              - variables:
                  hralo: "{{ states(reproduktor) in ['playing', 'buffering'] }}"
[% else %]
              - variables:
                  skusa: "{{ now().timestamp() }}"
[% endif %]
              - action: script.turn_on
                target:
                  entity_id: script.redimo_domov_vyslov
                data:
                  variables:
                    ciel: "{{ [[ zariadenie ]] }}"
                    sposob: "[[ zariadenie ]]_[[ druh ]]"
                    sprava: "{{ sprava }}"
                    kym: "{{ kym }}"
                    kym_od: "{{ kym_od }}"
                    poplach: "{{ poplach }}"
[% if zariadenie == "satelit" %]
              - wait_template: "{{ is_state(satelit, 'responding') or not [[ plati() ]] }}"
                timeout: 8
                continue_on_timeout: true
              # Hlas, ktorý sa nepodarilo vytvoriť, satelit hneď ukončí. Kto ešte dohovára niečo iné, naše hlásenie odmietol.
              - delay: 1
              - if: >-
                  {{ is_state(satelit, 'responding')
                     and (states[satelit].last_reported | default(states[satelit].last_updated)).timestamp() >= skusa }}
                then:
                  - wait_template: "{{ not is_state(satelit, 'responding') or not [[ plati() ]] }}"
                    timeout: "{{ [2 * dlzka, 45] | max }}"
                    continue_on_timeout: true
[% else %]
              - wait_template: "{{ states(reproduktor) in ['playing', 'buffering'] or not [[ plati() ]] }}"
                timeout: 8
                continue_on_timeout: true
              - if: >-
                  {{ states(reproduktor) in ['playing', 'buffering'] or (states(reproduktor) not in mrtve and [[ vlozi() ]]) }}
                then:
                  - wait_template: "{{ not [[ plati() ]] }}"
                    timeout: "{{ dlzka }}"
                    continue_on_timeout: true
                  - wait_template: >-
                      {{ not [[ znie("reproduktor") | trim | indent(22) ]] or not [[ plati() ]] }}
                    timeout: "{{ [dlzka, 10] | max }}"
                    continue_on_timeout: true
[% endif %]
                  - variables:
                      prerusene: "{{ not [[ volno() ]] }}"
                      dohovorilo: "{{ [[ plati() ]] }}"
                  # Zrušené hlásenie nedohovorí. Jednotka, ktorá ho prerušiť nevie, dostane čas dohovoriť.
                  - if: >-
                      {{ not dohovorilo
                         and ([[ znie(zariadenie) | trim | indent(25) ]]
                              [[- " or " ~ vlozi() if zariadenie == "reproduktor" ]]) }}
                    then:
                      - action: script.turn_on
                        target:
                          entity_id: script.redimo_domov_zmlkni
                        data:
                          variables:
                            ciel: "{{ [[ zariadenie ]] }}"
                      - wait_template: >-
                          {{ not [[ znie(zariadenie) | trim | indent(26) ]] }}
                        timeout: "{{ [dlzka, 10] | max }}"
                        continue_on_timeout: true
                  # Na výsledok prerušeného hlásenia už nikto nečaká a medzi izbami poplachu by prekážal.
                  - if: "{{ not prerusene }}"
                    then:
                      - event: redimo_domov_povedane
                        event_data:
                          hovor: "{{ hovor }}"
                          izba: "{{ izba }}"
                          ok: "{{ dohovorilo }}"
                  - stop: "Zaznelo to."
[% endfor %]
[% endfor %]
      - condition: template
        value_template: "{{ [[ volno() ]] }}"
      # Jednotka, ktorá bežné hlásenie prerušiť nevie, povie poplach, len čo dohovorí. Ostatné izby ani ďalší poplach nečakajú.
      - if: "{{ poplach and not znova | default(false) and satelit != '' and is_state(satelit, 'responding') }}"
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_povedz_neskor
            data:
              variables:
[% for x in ["satelit", "izba", "sprava", "hovor", "surne", "kym", "kym_od", "poplach"] %]
                [[ x ]]: "{{ [[ x ]] }}"
[% endfor %]
      - event: redimo_domov_povedane
        event_data:
          hovor: "{{ hovor }}"
          izba: "{{ izba }}"
          ok: false

  redimo_domov_povedz_neskor:
    alias: "Redimo Domov: poplach, keď jednotka dohovorí"
    mode: queued
    max: 20
    sequence:
      - wait_template: "{{ not is_state(satelit, 'responding') }}"
        timeout: 120
        continue_on_timeout: false
      - action: script.redimo_domov_povedz_izba
        data:
          znova: true
[% for x in ["izba", "sprava", "hovor", "surne", "kym", "kym_od", "poplach"] %]
          [[ x ]]: "{{ [[ x ]] }}"
[% endfor %]

  # Jeden pokus. Beží na pozadí, aby chyba hlasu alebo zariadenia nezastavila ďalší pokus.
  redimo_domov_vyslov:
    alias: "Redimo Domov: pokus o hlásenie"
    mode: parallel
    max: 80
    sequence:
      - condition: template
        value_template: "{{ [[ plati() ]] }}"
      - choose:
          - conditions: "{{ sposob == 'satelit_asistentka' }}"
            sequence:
              - action: assist_satellite.announce
                target:
                  entity_id: "{{ ciel }}"
                data:
                  message: "{{ sprava }}"
[% if hlas.miestny %]
          - conditions: "{{ sposob == 'satelit_miestny' }}"
            sequence:
              - action: assist_satellite.announce
                target:
                  entity_id: "{{ ciel }}"
                data:
                  media_id: "media-source://tts/[[ hlas.miestny ]]?message={{ sprava | urlencode }}&language=[[ hlas.miestny_jazyk or "sk_SK" ]]"
          - conditions: "{{ sposob == 'reproduktor_miestny' }}"
            sequence:
              - action: tts.speak
                target:
                  entity_id: [[ hlas.miestny ]]
                data:
                  media_player_entity_id: "{{ ciel }}"
                  message: "{{ sprava }}"
                  language: [[ (hlas.miestny_jazyk or "sk_SK") | y ]]
[% endif %]
[% if hlas.entita %]
          - conditions: "{{ sposob == 'reproduktor_asistentka' }}"
            sequence:
              - action: tts.speak
                target:
                  entity_id: [[ hlas.entita ]]
                data:
                  media_player_entity_id: "{{ ciel }}"
                  message: "{{ sprava }}"
[% if hlas.jazyk %]
                  language: [[ hlas.jazyk | y ]]
[% endif %]
[% if hlas.volby %]
                  options: [[ hlas.volby | y ]]
[% endif %]
[% endif %]
      # Hlas sa pripravoval aj niekoľko sekúnd. Keď medzitým prestal platiť, reproduktor ho začína hrať až teraz alebo o chvíľu.
      # Skorší povel by ho minul. Hlásenie, ktoré už znie, zruší izba.
      - condition: template
        value_template: "{{ not poplach and sposob.startswith('reproduktor') }}"
      - wait_template: "{{ states(ciel) in ['playing', 'buffering'] }}"
        timeout: 3
        continue_on_timeout: true
      - condition: template
        value_template: "{{ not [[ plati() ]] and states(ciel) in ['playing', 'buffering'] }}"
      - action: script.redimo_domov_zmlkni
        data:
          ciel: "{{ ciel }}"

  # Preruší hlásenie, ktoré znie na jednotke alebo na reproduktore. Jednotka ho hrá na vlastnom prehrávači.
  redimo_domov_zmlkni:
    alias: "Redimo Domov: zruš hlásenie"
    mode: parallel
    max: 40
    sequence:
      - repeat:
          for_each: >-
            {{ [ciel] if ciel.startswith('media_player.') else
               device_entities(device_id(ciel)) | select('match', 'media_player[.]') | list if device_id(ciel) else [] }}
          sequence:
            - variables:
                vie: "{{ state_attr(repeat.item, 'supported_features') | int(0) }}"
                zastav: >-
                  media_player.{{ 'media_stop' if vie | bitwise_and(4096) or not vie | bitwise_and(257)
                     else 'media_pause' if vie | bitwise_and(1) else 'turn_off' }}
            # Kto hlásenie vkladá do hudby, tomu by „stop“ zastavil hudbu a hlásenie by hovorilo ďalej. Nahradí ho nové hlásenie,
            # krátky tón, ktorý má Home Assistant v sebe.
            - if: "{{ vie | bitwise_and(1048576) > 0 }}"
              then:
                - action: media_player.play_media
                  continue_on_error: true
                  target:
                    entity_id: "{{ repeat.item }}"
                  data:
                    media_content_id: /api/assist_satellite/static/preannounce.mp3
                    media_content_type: music
                    announce: true
              else:
                - action: "{{ zastav }}"
                  continue_on_error: true
                  target:
                    entity_id: "{{ repeat.item }}"
[% endif %]

  redimo_domov_napis:
    alias: "Napíš správu"
    description: >-
      Pošle krátku správu do telefónov domácnosti. Bez telefónov ju ukáže ako upozornenie v aplikácii Home Assistant.
    icon: mdi:message-text
    mode: parallel
    max: 20
    fields:
      text:
        name: "Text"
        description: "Správa po slovensky, jedna alebo dve vety."
        required: true
        example: "Práčka je hotová."
        selector:
          text:
    variables:
      sprava: "{{ text | default('', true) | string | trim }}"
      telefony: [[ telefony | y ]]
      # Entita, ktorá je nedostupná, správu nedoručí. Služba notify vlastný stav nemá.
      dostupne: "{{ telefony | reject('is_state', 'unavailable') | list }}"
      # Obrázok posiela len modul kamery, osoby aj modul casovac, AI ani človek tieto polia nemá. Obrázok dostanú len telefóny
      # vymenovaných osôb. So „sukromne“ nedostane nikto iný ani text a správa nejde ani do aplikácie, kde ju vidí každý.
      snimka: "{{ obrazok | default('', true) }}"
      len_im: "{{ sukromne | default(false) | bool(false) }}"
      # Tlačidlá pod správou dáva tiež len modul: [{"action": "…", "title": "…"}].
      volby: "{{ tlacidla | default([], true) }}"
      # Správa, ktorá počká, kým sa človek na telefón pozrie: bez zvuku a bez rozsvietenia. Tiež ju dáva len modul.
      nebud: "{{ potichu | default(false) | bool(false) }}"
      ich: >-
        {%- from 'redimo_domov.jinja' import telefony_osob -%}
        {{ telefony_osob(osoby | default([], true), dostupne).split(',') | select | list }}
      # Číslo dáva modul, ktorý sa o tej istej veci môže ozvať znova. Telefón, ktorý ju už má, ju druhý raz nedostane.
      znacka: "{{ cislo | default('', true) or (now().timestamp() * 1000000) | int }}"
      maju: "{{ [[ prijate ]] | select('match', znacka ~ ' ') | map('replace', znacka ~ ' ', '') | list }}"
    sequence:
      - condition: template
        value_template: "{{ sprava != '' }}"
      - repeat:
          for_each: "{{ (ich if len_im else dostupne) | reject('in', maju) | list }}"
          sequence:
            - action: script.turn_on
              target:
                entity_id: script.redimo_domov_posli
              data:
                variables:
                  telefon: "{{ repeat.item }}"
                  sprava: "{{ sprava }}"
                  snimka: "{{ snimka if repeat.item in ich else '' }}"
                  volby: "{{ volby }}"
                  nebud: "{{ nebud }}"
                  znacka: "{{ znacka }}"
[% if telefony %]
      # Súkromná správa má tú istú náhradnú cestu, len pre vymenované osoby a nikdy nie do spoločnej aplikácie.
      - if: "{{ (ich if len_im else dostupne) | length > 0 }}"
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_doslo
            data:
              variables:
                komu: "{{ ich if len_im else dostupne }}"
                sukromna: "{{ len_im }}"
                s_obrazkom: "{{ [] if not (snimka != '' or volby or nebud) else ich if len_im or snimka != '' else dostupne }}"
                sprava: "{{ sprava }}"
                znacka: "{{ znacka }}"
[% endif %]
      - if: "{{ dostupne | length == 0 and not len_im }}"
        then:
          - action: persistent_notification.create
            data:
              title: [[ profil.asistentka.meno | y ]]
              message: "{{ sprava }}"

  # Kam idú slová človeka. Skladá sa z toho, čo dom naozaj používa, a internet na to netreba. Meno poskytovateľa pozná len doklad.
  redimo_domov_sukromie:
    alias: "Redimo Domov: kam idú slová"
    mode: parallel
    sequence:
      - variables:
          vysledok:
            veta: >-
              {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
              {%- set von = (['zvuk na prepis'] if states.stt | rejectattr('entity_id', 'eq', 'stt.faster_whisper') | list else [])
[% if vyber_hlasu %]
                  + (['text svojich odpovedí'] if not is_state('input_select.redimo_domov_hlas', 'miestny') else [])
[% endif %]
                  + (['vety, ktorým sama nerozumiem']
                     if states.conversation | rejectattr('entity_id', 'eq', 'conversation.home_assistant') | list else []) -%}
              Nahrávky si neukladám. Počúvam, až keď ma [[ ("oslovíš" if tyka else "oslovíte") | safe ]], a niekedy ešte chvíľu po odpovedi.
              {% if von -%}
              Cez internet posielam poskytovateľovi umelej inteligencie {{ zoznam_slovom(von) }}. Kto to je, [[ ("nájdeš" if tyka else "nájdete") | safe ]] na stránke Domov v časti Pomoc.
              {%- else -%}
              Všetko, čo [[ ("povieš" if tyka else "poviete") | safe ]], spracuje dom sám a nikam to neposiela.
              {%- endif %} Text povelov ostáva doma v histórii Home Assistanta, zvyčajne desať dní.
      - stop: "Hotovo."
        response_variable: vysledok

[% if telefony %]
  # Správa nezmizne ani s telefónom, ktorému sa nedala poslať. Namiesto obrázka či tlačidiel mu príde aspoň text, a keď neodišla
  # nikomu, ukáže ju aplikácia.
  redimo_domov_doslo:
    alias: "Redimo Domov: došla správa?"
    mode: parallel
    max: 20
    sequence:
      - wait_template: "{{ komu | map('regex_replace', '^', znacka ~ ' ') | reject('in', [[ prijate ]]) | list | length == 0 }}"
        timeout: 30
        continue_on_timeout: true
      - repeat:
          for_each: "{{ s_obrazkom }}"
          sequence:
            - if: "{{ znacka ~ ' ' ~ repeat.item not in [[ prijate ]] }}"
              then:
                - action: script.turn_on
                  target:
                    entity_id: script.redimo_domov_posli
                  data:
                    variables:
                      telefon: "{{ repeat.item }}"
                      sprava: "{{ sprava }}"
                      snimka: ""
                      znacka: "{{ znacka }}"
      - if: >-
          {{ not sukromna | default(false) | bool(false)
             and komu | map('regex_replace', '^', znacka ~ ' ') | select('in', [[ prijate ]]) | list | length == 0 }}
        then:
          - action: persistent_notification.create
            data:
              title: [[ profil.asistentka.meno | y ]]
              message: "{{ sprava }}"

[% endif %]
  # Jeden telefón. Beží na pozadí, aby chybný telefón nezastavil ostatné.
  redimo_domov_posli:
    alias: "Redimo Domov: správa do telefónu"
    mode: parallel
    max: 40
    sequence:
      # Entita notify vie poslať len text. Obrázok, tlačidlá aj tichú správu prijme služba aplikácie v tom istom telefóne.
      - if: "{{ snimka | default('', true) != '' or volby | default([], true) | length > 0 or nebud | default(false) }}"
        then:
          - variables:
              sluzba: >-
                {{ telefon if states[telefon] is none else 'notify.mobile_app_' ~ device_attr(telefon, 'name') | slugify }}
          - action: "{{ sluzba }}"
            data:
              title: [[ profil.asistentka.meno | y ]]
              message: "{{ sprava }}"
              data: >-
                {{ dict(([('image', snimka)] if snimka else [])
                        + ([('actions', volby)] if volby | default([], true) else [])
                        + ([('push', {'interruption-level': 'passive'}), ('importance', 'low'), ('channel', 'Potichu')]
                           if nebud | default(false) else [])) }}
          [[ prijal() | trim | indent(10) ]]
          - stop: "Správa s obrázkom odišla."
      - if: "{{ states[telefon] is not none }}"
        then:
          - action: notify.send_message
            target:
              entity_id: "{{ telefon }}"
            data:
              title: [[ profil.asistentka.meno | y ]]
              message: "{{ sprava }}"
        else:
          - action: "{{ telefon }}"
            data:
              title: [[ profil.asistentka.meno | y ]]
              message: "{{ sprava }}"
      [[ prijal() | trim | indent(6) ]]

intent_script:
  RedimoDomovHlasKtoSom:
    speech:
      text: [[ ("Som " ~ profil.asistentka.meno ~ ", hlasová asistentka s umelou inteligenciou.") | y ]]
  RedimoDomovHlasSukromie:
    action:
      - action: script.redimo_domov_sukromie
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta }}"
  # Kým je niekto hore, dom nič nezhasne, nestíši ani neuberie z tepla len podľa hodín (docs/MODULY.md).
  RedimoDomovHlasSomHore:
    action:
      - event: redimo_domov_bdenie_povel
        event_data:
          co: hore
    speech:
      text: "Dobre, nič sama nezhasnem ani nestíšim, kým dom neutíchne."
[% if not modul("rano_vecer") %]
  RedimoDomovHlasDobruNoc:
    action:
      - event: redimo_domov_bdenie_povel
        event_data:
          co: noc
    speech:
      text: "Dobrú noc."
[% endif %]
  RedimoDomovHlasTichoZapni:
    action:
      - action: input_boolean.turn_on
        target:
          entity_id: input_boolean.redimo_domov_ticho
    speech:
      text: "Dobre, budem ticho. Správy budem len písať. Nahlas sa ozvem iba pri nebezpečenstve."
  RedimoDomovHlasTichoVypni:
    action:
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.redimo_domov_ticho
    speech:
      text: >-
        {% from 'redimo_domov.jinja' import je_noc, cas_slovom %}Tichý režim je vypnutý.
        {%- if je_noc() %} Teraz je noc, nahlas začnem hovoriť {{ cas_slovom(states('input_datetime.redimo_domov_noc_do'), 'o') }}.{% endif %}
  # Kedy počúva mikrofón a čo ide k AI, smie zmeniť len človek vlastnou vetou. Zámer pre druh zariadení, ktorý v ponuke hlasu
  # nikdy nie je, Home Assistant medzi nástroje AI nedá. Text z kalendára by ju inak vedel nahovoriť.
  # Koniec je bez slov: jednotka stíchne a ďalej nepočúva. Kým zvoní budík, človek myslí jeho.
  RedimoDomovHlasKoniec:
    platforms: [redimo_domov]
[% if modul("budik") %]
    action:
      - if: >-
          {%- set ns = namespace(zvoni=false) -%}
          {%- for b in states.input_boolean if b.entity_id.startswith('input_boolean.redimo_domov_budik_zvoni_') and b.state == 'on' -%}
          {%- set ns.zvoni = true -%}
          {%- endfor -%}
          {{ ns.zvoni }}
        then:
          - action: script.redimo_domov_budik_zastav
            data:
              hore: false
              miestnost: "{{ preferred_area_id | default('') }}"
            response_variable: vysledok
          - stop: "Hotovo."
            response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response | default(none) else '' }}"
[% else %]
    speech:
      text: ""
[% endif %]
  RedimoDomovHlasPocuvanie:
    platforms: [redimo_domov]
[% if s_jednotkou %]
    action:
      - action: input_select.select_option
        target:
          entity_id: input_select.redimo_domov_pocuva_dalej
        data:
          option: "{{ rezim if rezim in ['nikdy', 'vždy'] else 'po otázke' }}"
    speech:
      text: >-
        {{ {'nikdy': 'Dobre, počúvať budem len po oslovení.',
            'vždy': 'Dobre, po každej odpovedi budem ešte chvíľu počúvať. V noci, v tichom režime a keď v izbe niečo hrá, nie.'}
           .get(rezim, 'Dobre, ďalej budem počúvať, len keď sa opýtam.') }}
[% else %]
    speech:
      text: "Hlasovú jednotku dom zatiaľ nemá."
[% endif %]
[% macro bez_vyberu() %]
[% if hlas.entita and hlas.entita not in [hlas.miestny, "tts.redimo_domov_hlas"] %]
Môj hlas je vybraný v Home Assistante, zmeniť sa dá len tam.
[%- elif suhlas("prirodzeny_hlas") %]
Zatiaľ hovorím len miestnym hlasom. Na prirodzený potrebujem účet Google alebo Mistral.
[%- else %]
Zatiaľ hovorím len miestnym hlasom. Prirodzený hlas z internetu musí najprv povoliť správca domácnosti.
[%- endif %]
[% endmacro %]
  # Veta, ktorá sa začína „Druhý hlas: “, zaznie druhým hlasom. Keď ten nejde, integrácia to namiesto nej povie.
  RedimoDomovHlasUkazky:
    platforms: [redimo_domov]
    speech:
      text: >-
[% if vyber_hlasu %]
        Prvý hlas: dobré ráno, vonku je päť stupňov a bude pršať.
        Druhý hlas: dobré ráno, vonku je päť stupňov a bude pršať.
        Tretí hlas: dobré ráno, vonku je päť stupňov a bude pršať.
[% if hlas.prizvuk %]
        Po slovensky hovoria všetky tri s prízvukom.
[% endif %]
        Stačí povedať napríklad druhý hlas. Ktorý ostane?
[% else %]
        [[ bez_vyberu() | trim ]]
[% endif %]
  RedimoDomovHlasVyber:
    platforms: [redimo_domov]
[% if vyber_hlasu %]
    action:
      - action: input_select.select_option
        target:
          entity_id: input_select.redimo_domov_hlas
        data:
          option: >-
            {{ [[ vyber_hlasu | y ]][ktory | int(0)] }}
    speech:
      text: "{{ ['Miestny', 'Prvý', 'Druhý', 'Tretí'][ktory | int(0)] }} hlas: odteraz hovorím takto."
[% else %]
    speech:
      text: >-
        [[ bez_vyberu() | trim ]]
[% endif %]
[% for co, sluzba, veta in [("Zapni", "turn_on", "Dobre, o dnešku budem v rozhovore vedieť."),
                             ("Vypni", "turn_off", "Dobre, súhrn dňa už do rozhovoru nepôjde.")] %]
  RedimoDomovHlasDnes[[ co ]]:
    platforms: [redimo_domov]
[% if suhlas("rozhovor_dnes") %]
    action:
      - action: input_boolean.[[ sluzba ]]
        target:
          entity_id: input_boolean.redimo_domov_dnes
    speech:
      text: [[ veta | y ]]
[% else %]
    speech:
      text: "Súhrn dňa do rozhovoru nejde. Povoliť ho musí správca domácnosti v profile."
[% endif %]
[% endfor %]
  RedimoDomovHlasDovolenkaZapni:
    action:
      - action: input_boolean.turn_on
        target:
          entity_id: input_boolean.redimo_domov_dovolenka
    speech:
      text: "Dovolenka je zapnutá. Prajem pekné dni."
  RedimoDomovHlasDovolenkaVypni:
    action:
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.redimo_domov_dovolenka
    speech:
      text: [[ ("Dovolenka je vypnutá. " ~ ("Vitaj" if profil.asistentka.oslovovanie == "tykanie" else "Vitajte") ~ " doma.") | y ]]
