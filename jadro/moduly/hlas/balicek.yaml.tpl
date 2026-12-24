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
[% set pred = namespace(osoby=[], jednotky={}, izby={}) %]
[% set vela_osob = profil.osoby | map(attribute="id") | join(" ") | length > 255 %]
[% for o in profil.osoby %]
[% set _ = pred.osoby.append(o.id | kod if vela_osob else o.id) %]
[% endfor %]
[% set s_jednotkou = profil.miestnosti | selectattr("satelit") | list %]
[% set vela_izieb = s_jednotkou | map(attribute="id") | join("? ") | length > 241 %]
[% for m in s_jednotkou %]
[% set _ = pred.jednotky.update({m.satelit: m.id | kod if vela_izieb else m.id}) %]
[% set _ = pred.izby.update({m.satelit: m.id}) %]
[% endfor %]
# Modul hlas, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
  redimo_domov_ticho:
    name: "Tichý režim"
    icon: mdi:volume-off
  redimo_domov_dovolenka:
    name: "Dovolenka"
    icon: mdi:bag-suitcase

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
                - action: homeassistant.reload_config_entry
                  continue_on_error: true
                  target:
                    entity_id: "{{ jednotka }}"
                - event: redimo_domov_jednotka_obnova
                  event_data:
                    jednotka: "{{ jednotka }}"
                    druh: obnovy
              else:
                - if: >-
                    {{ pokusy | length >= 2 and now().timestamp() - pokusy | max >= 120
                       and now().timestamp() - povedane >= 86400 }}
                  then:
                    - action: script.redimo_domov_napis
                      data:
                        text: >-
                          {% from 'redimo_domov.jinja' import kde %}{% set k = kde(area_id(jednotka)) %}Hlasová jednotka
                          {{- ' ' ~ k if k else '' }} ostala visieť a ani po dvoch obnoveniach sa nespamätala. Odpojte ju na
                          chvíľu od napájania a znova zapojte.
                    - event: redimo_domov_jednotka_obnova
                      event_data:
                        jednotka: "{{ jednotka }}"
                        druh: hlasene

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
      veta: [[ ("Ešte sa predstavím. Som " ~ profil.asistentka.meno ~ ", hlasová asistentka s umelou inteligenciou. Môžem sa mýliť, dôležité veci si preto " ~ ("over" if profil.asistentka.oslovovanie == "tykanie" else "overte") ~ ".") | y ]]
      osoby: [[ pred.osoby | y ]]
      jednotky: [[ pred.jednotky | y ]]
      izby_jednotiek: [[ pred.izby | y ]]
    actions:
      # Kým pomocníci nie sú načítaní, nič sa nerozhoduje.
      - condition: template
        value_template: >-
          {{ states['input_text.redimo_domov_predstavenie_osoby'] is not none
             and states['input_text.redimo_domov_predstavenie_izby'] is not none
             and not is_state('input_text.redimo_domov_predstavenie_osoby', 'unavailable')
             and not is_state('input_text.redimo_domov_predstavenie_izby', 'unavailable') }}
      - variables:
          zname: "{{ states('input_text.redimo_domov_predstavenie_osoby').split() }}"
      # Pribudla osoba (alebo je to prvý raz): predstaví sa znova všade. Po odobratí sa len upraví zoznam.
      - if: "{{ osoby | reject('in', zname) | list | length > 0 }}"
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
[% if pred.jednotky %]
      # Deň čakania uplynul: napíše to raz za všetky miestnosti, ktoré čakajú.
      - variables:
          cakanie: >-
            {{ states('input_text.redimo_domov_predstavenie_izby').split() | select('match', '@[0-9]')
               | map('replace', '@', '') | map('int', 0) | list }}
      - if: "{{ cakanie | length > 0 and now().timestamp() - cakanie[0] >= 86400 }}"
        then:
          - action: script.redimo_domov_napis
            data:
              text: "{{ veta }}"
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
      - action: script.redimo_domov_napis
        data:
          text: "{{ veta }}"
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
    # Ďalšie hlásenie počká, kým sa dohovorí predošlé.
    mode: queued
    max: 10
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
    sequence:
      - if: "{{ sprava == '' }}"
        then:
          - variables:
              vysledok: {povedane: false, napisane: false}
          - stop: "Prázdna správa."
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
          - action: script.redimo_domov_napis
            data:
              text: "{{ sprava }}"
          - variables:
              vysledok: {povedane: false, napisane: true}
          - stop: "Správa je napísaná."
            response_variable: vysledok
[% if ns.izby %]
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
      - wait_template: >-
          {{ is_state('sensor.redimo_domov_povedane', hovor)
             and (state_attr('sensor.redimo_domov_povedane', 'hotove') or []) | length >= ciele | length }}
        timeout: 60
        continue_on_timeout: true
      - variables:
          pocute: >-
            {{ (state_attr('sensor.redimo_domov_povedane', 'pocute') or [])
               if is_state('sensor.redimo_domov_povedane', hovor) else [] }}
          vysledok: "{{ {'povedane': pocute | length > 0, 'napisane': pocute | length == 0} }}"
      - if: "{{ pocute | length == 0 }}"
        then:
          - action: script.redimo_domov_napis
            data:
              text: "{{ sprava }}"
      - stop: "Hotovo."
        response_variable: vysledok

  # Jedna miestnosť. Skúša, čo má, kým sa niečo naozaj neozve. Pri nebezpečenstve ide miestny hlas prvý.
  redimo_domov_povedz_izba:
    alias: "Redimo Domov: hlásenie v miestnosti"
    mode: parallel
    max: 20
    variables:
      izby: [[ ns.izby | y ]]
      satelit: "{{ izby.get(izba, {}).get('satelit', '') }}"
      reproduktor: "{{ izby.get(izba, {}).get('reproduktor', '') }}"
      mrtve: ['unavailable', 'unknown']
      # Približne ako dlho sa text hovorí, v sekundách.
      dlzka: "{{ [3 + (sprava | length / 13) | int, 45] | min }}"
      sluzby: [[ {"asistentka": hlas.entita or "", "miestny": hlas.miestny or ""} | y ]]
    sequence:
      # So satelitom sa práve niekto rozpráva, neskáče mu do reči.
      - if: "{{ satelit != '' and states(satelit) in ['listening', 'processing', 'responding'] }}"
        then:
          - wait_template: "{{ is_state(satelit, 'idle') }}"
            timeout: 15
            continue_on_timeout: true
[% for surne, hlasy in [("true", ["miestny", "asistentka"]), ("false", ["asistentka", "miestny"])] %]
      - if: "{{ surne == [[ surne ]] }}"
        then:
[% for zariadenie in ["satelit", "reproduktor"] %]
[% for druh in hlasy %]
          - if: >-
              {{ [[ zariadenie ]] != '' and states([[ zariadenie ]]) not in mrtve
[% if zariadenie == "reproduktor" or druh == "miestny" %]
                 and sluzby.[[ druh ]] != '' and states(sluzby.[[ druh ]]) != 'unavailable'
[% endif %]
              }}
            then:
              - action: script.turn_on
                target:
                  entity_id: script.redimo_domov_vyslov
                data:
                  variables:
                    ciel: "{{ [[ zariadenie ]] }}"
                    sposob: "[[ zariadenie ]]_[[ druh ]]"
                    sprava: "{{ sprava }}"
[% if zariadenie == "satelit" %]
              - wait_template: "{{ is_state(satelit, 'responding') }}"
                timeout: 8
                continue_on_timeout: true
              # Hlas, ktorý sa nepodarilo vytvoriť, satelit hneď ukončí.
              - delay: 1
              - if: "{{ is_state(satelit, 'responding') }}"
                then:
                  - wait_template: "{{ not is_state(satelit, 'responding') }}"
                    timeout: 45
                    continue_on_timeout: true
[% else %]
              - wait_template: "{{ states(reproduktor) in ['playing', 'buffering'] }}"
                timeout: 8
                continue_on_timeout: true
              # Reproduktor, ktorý vie hlásenie vložiť do hudby, pri ňom svoj stav nemení.
              - if: >-
                  {{ states(reproduktor) in ['playing', 'buffering']
                     or (states(reproduktor) not in mrtve
                         and (state_attr(reproduktor, 'supported_features') | int(0)) | bitwise_and(1048576) > 0) }}
                then:
                  - delay: "{{ dlzka }}"
[% endif %]
                  - event: redimo_domov_povedane
                    event_data:
                      hovor: "{{ hovor }}"
                      izba: "{{ izba }}"
                      ok: true
                  - stop: "Zaznelo to."
[% endfor %]
[% endfor %]
[% endfor %]
      - event: redimo_domov_povedane
        event_data:
          hovor: "{{ hovor }}"
          izba: "{{ izba }}"
          ok: false

  # Jeden pokus. Beží na pozadí, aby chyba hlasu alebo zariadenia nezastavila ďalší pokus.
  redimo_domov_vyslov:
    alias: "Redimo Domov: pokus o hlásenie"
    mode: parallel
    max: 40
    sequence:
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
[% else %]
      - variables:
          vysledok: {povedane: false, napisane: true}
      - action: script.redimo_domov_napis
        data:
          text: "{{ sprava }}"
      - stop: "Domácnosť nemá čím hovoriť, správa je napísaná."
        response_variable: vysledok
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
    sequence:
      - condition: template
        value_template: "{{ sprava != '' }}"
      - repeat:
          for_each: "{{ dostupne }}"
          sequence:
            - action: script.turn_on
              target:
                entity_id: script.redimo_domov_posli
              data:
                variables:
                  telefon: "{{ repeat.item }}"
                  sprava: "{{ sprava }}"
      - if: "{{ dostupne | length == 0 }}"
        then:
          - action: persistent_notification.create
            data:
              title: [[ profil.asistentka.meno | y ]]
              message: "{{ sprava }}"

  # Jeden telefón. Beží na pozadí, aby chybný telefón nezastavil ostatné.
  redimo_domov_posli:
    alias: "Redimo Domov: správa do telefónu"
    mode: parallel
    max: 40
    sequence:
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

intent_script:
  RedimoDomovHlasKtoSom:
    speech:
      text: [[ ("Som " ~ profil.asistentka.meno ~ ", hlasová asistentka s umelou inteligenciou.") | y ]]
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
