[# Minútky. Home Assistant vlastné časovače má, držia sa však len v pamäti a po reštarte zmiznú. Tieto sú v atribúte snímača,
   ktorý reštart prežije. Jeho stav je čas najbližšej minútky a na ten čas zvoní automatizácia. Skončená minútka prejde do
   atribútu cakaju, kým sa to nedozvie ten, komu patrí. #]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[% set povedzte = ("Povedzte" if vykanie else "Povedz") | safe %]
[% set telefony = roly("oznamenia.telefony") %]
[% set SNIMAC = "sensor.redimo_domov_casovac" %]
[% set NAJVIAC = 12 %]
[% set DEN = 86400 %]
[# Miestnosti, v ktorých je čím hovoriť, a ľudia, ktorých telefón sa dá spoznať. #]
[% set ns = namespace(izby={}, ludia={}, hlasi=false) %]
[% for m in profil.miestnosti if m.satelit or m.reproduktor %]
[% set _ = ns.izby.update({m.id: [m.satelit, m.reproduktor] | select | list}) %]
[% set ns.hlasi = ns.hlasi or m.hlasenia %]
[% endfor %]
[% for o in profil.osoby if o.pritomnost %]
[% set _ = ns.ludia.update({o.id: o.pritomnost}) %]
[% endfor %]
[% set BEZIA = "(state_attr('" ~ SNIMAC ~ "', 'bezia') or [])" %]
[% macro bezia() %][[ BEZIA | safe ]][% endmacro %]
[% set CAKAJU = ("(state_attr('" ~ SNIMAC ~ "', 'cakaju') or [])") | safe %]
[% set KONCI = ("(" ~ BEZIA ~ " | map(attribute='kedy') | first | default(1e12)) <= now().timestamp() + 1") | safe %]
[# Zoznam po zmene z udalosti. Stav aj atribút snímača ho rátajú rovnako, stav na nový atribút nevidí. #]
[% macro po_zmene() %]
{%- set d = trigger.event.data -%}
{%- set nova = d.get('nova') or {} -%}
{%- set z = (this.attributes.get('bezia') or []) | rejectattr('id', 'in', d.get('prec', []) + [nova.get('id')]) | list -%}
{%- if d.get('zrus') and d.zrus.kedy > now().timestamp() -%}
{%- set z = z | reject('equalto', d.zrus) | list -%}
{%- endif -%}
{%- set z = (z + ([nova] if nova else [])) | sort(attribute='kedy') -%}
[%- endmacro %]
[# Kto hovorí, vie Home Assistant len z telefónu, v ktorom je človek prihlásený. Hlasová jednotka účet nemá. Patrí medzi kroky
   skriptu, v jeho bloku variables Home Assistant účet ešte nepozná. #]
[% macro hovori() %]
- variables:
    kto: >-
      {%- from 'redimo_domov.jinja' import telefony_osob -%}
      {%- set ucet = context.user_id if context is defined else none -%}
      {%- set n = namespace(kto='') -%}
      {%- for o in states.person if ucet and o.attributes.get('user_id') == ucet -%}
      {%- set jeho = [o.entity_id] + (o.attributes.get('device_trackers') or []) | list -%}
      {%- for id_, e in [[ ns.ludia | y ]].items() if e in jeho and telefony_osob([id_], [[ telefony | y ]]) -%}
      {%- set n.kto = id_ -%}
      {%- endfor -%}
      {%- endfor -%}
      {{ n.kto }}
[%- endmacro %]
[# Čo povedať za „minútka“: „na cestoviny“, bez názvu „na osem minút“. Názov minútky z telefónu sa dozvie len ten, kto ju
   spustil, ostatní počujú jej dĺžku. #]
[% macro nazov(c) %]
('na ' ~ (([[ c ]].nazov | string if [[ c ]].osoba in ['', kto | default('')] else '') or dlzka_slovom([[ c ]].sekund, 'na')))
[%- endmacro %]
[# Veta o skončenej minútke c. Premenná zaciatok je teraz. #]
[% macro skoncila() %]
{%- from 'redimo_domov.jinja' import dlzka_slovom, cas_slovom -%}
Minútka {{ [[ nazov("c") ]] }} skončila
{%- if zaciatok - c.kedy > 90 %} už {{ cas_slovom(as_local(as_datetime(c.kedy)), 'o', true) }}{% endif %}.
[%- endmacro %]
[# Začala sa správa posielať? Prijal ju už podľa čísla minútky aspoň jeden telefón? #]
[% set PISE_SA = "as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) >= zaciatok" | safe %]
[% set PRIJATA = ("(state_attr('sensor.redimo_domov_prijate', 'posledne') or []) | select('match', 'm' ~ c.id ~ ' ')"
     ~ " | list | length > 0") | safe %]
[# Minútky, ktoré môže človek myslieť: podľa názvu bez pádovej koncovky, bez názvu jediná z jeho miestnosti, inak všetky. #]
[% macro vyber() %]
{%- from 'redimo_domov.jinja' import dlzka_slovom -%}
{%- set slova = (meno | string | slugify).split('_') | select | list -%}
{%- set ns = namespace(z=[]) -%}
{%- for c in [[ bezia() ]] -%}
{%- set zhoda = namespace(n=0) -%}
{%- for s in slova -%}
{%- set je = namespace(ano=false) -%}
{%- for w in ([[ nazov("c") ]] | slugify).split('_') if -4 < w | length - s | length < 4 -%}
{%- set d = [3, ([w | length, s | length] | min) - 2] | max -%}
{%- if w[:d] == s[:d] -%}{%- set je.ano = true -%}{%- endif -%}
{%- endfor -%}
{%- set zhoda.n = zhoda.n + (1 if je.ano else 0) -%}
{%- endfor -%}
{%- if zhoda.n == slova | length -%}{%- set ns.z = ns.z + [c] -%}{%- endif -%}
{%- endfor -%}
{%- set tu = ns.z | selectattr('izba', 'eq', izba) | list if izba and not slova else [] -%}
{{ tu if tu | length == 1 else ns.z }}
[%- endmacro %]
[# Názov z vety. „Pridaj na minútku“ názvom nie je. #]
[% macro meno() %]
{{ nazov | default('', true) | string | trim | regex_replace('^(min[uú]tk.|[čc]asova[čc].?)$', '') }}
[%- endmacro %]
[# Miestnosť, z ktorej človek hovorí. #]
[% macro odkial() %]
{%- from 'redimo_domov.jinja' import miesto -%}
{%- set m = miesto(miestnost | default('', true)) -%}
{{ m if m in [[ ns.izby | list | y ]] else '' }}
[%- endmacro %]
[# Mená bežiacich minútok do vety. #]
[% macro mena() %]
{%- set ns = namespace(z=[]) -%}
{%- for x in najdene or [[ bezia() ]] -%}{%- set ns.z = ns.z + [ [[ nazov("x") ]] ] -%}{%- endfor -%}
[%- endmacro %]
[# „ostávajú tri minúty“ alebo „ostáva osem minút“ zo sekúnd v premennej s. #]
[% macro ostava() %](('ostávajú ' if 2 <= (s // 3600 or s // 60 or s) <= 4 else 'ostáva ') ~ dlzka_slovom(s))[% endmacro %]
[% macro pockaj(hotovo) %]
- wait_template: "{{ [[ hotovo | safe ]] }}"
  timeout: 5
  continue_on_timeout: true
[%- endmacro %]
# Modul casovac, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_casovac
    sensor:
      - name: "Redimo Domov casovac"
        unique_id: redimo_domov_casovac
        icon: mdi:timer-outline
        device_class: timestamp
        state: >-
          [[ po_zmene() | trim | indent(10) ]]
          {{ as_datetime(z[0].kedy).isoformat() if z else none }}
        attributes:
          bezia: >-
            [[ po_zmene() | trim | indent(12) ]]
            {{ z }}
          cakaju: >-
            {%- set d = trigger.event.data -%}
            {%- set caka = d.get('caka') or {} -%}
            {%- set z = this.attributes.get('cakaju') or [] -%}
            {%- set z = z | rejectattr('id', 'in', d.get('vie', []) + [caka.get('id')]) | list -%}
            {{ (z + ([caka] if caka else []))[-[[ NAJVIAC ]]:] }}

script:
  redimo_domov_casovac_nastav:
    alias: "Nastav minútku"
    description: >-
      Odpočíta čas a potom sa ozve tam, kde ju človek spustil: v miestnosti nahlas, z telefónu správou. Použi ho na každú
      minútku a časovač, len keď o to človek požiadal. Na určitý deň alebo hodinu je pripomienka. Vráti vetu, tú povedz.
    icon: mdi:timer-plus-outline
    mode: queued
    max: 10
    fields:
      minut:
        name: "Minút"
        description: "Koľko minút odpočítať, napríklad 90 na hodinu a pol."
        example: "8"
        selector:
          number:
            min: 0
            max: 1440
      sekund:
        name: "Sekúnd"
        description: "Koľko sekúnd k tomu pridať, keď ich človek povedal."
        example: "30"
        selector:
          number:
            min: 0
            max: 59
      nazov:
        name: "Načo"
        description: "Na čo minútka je, v tvare po slove na, napríklad cestoviny. Bez názvu nevyplňuj."
        example: "cestoviny"
        selector:
          text:
      miestnost:
        name: "Miestnosť"
        description: "Miestnosť, v ktorej človek práve hovorí, ak ju poznáš."
        example: "kuchyna"
        selector:
          text:
    variables:
      spolu: "{{ (minut | default(0, true) | float(0) * 60 + sekund | default(0, true) | float(0)) | round(0) | int }}"
      meno: "{{ (nazov | default('', true) | string | regex_replace('[^\\w\\s-]', '') | trim)[:40] | trim }}"
      izba: >-
        [[ odkial() | trim | indent(8) ]]
    sequence:
      [[ hovori() | trim | indent(6) ]]
      - variables:
          bolo: "{{ [[ bezia() ]] | length }}"
          id: "{{ [(now().timestamp() * 1000) | int, [[ bezia() ]] | map(attribute='id') | max | default(0) + 1] | max }}"
      - if: "{{ 0 < spolu <= [[ DEN ]] and bolo < [[ NAJVIAC ]] }}"
        then:
          - event: redimo_domov_casovac
            event_data:
              nova:
                id: "{{ id }}"
                nazov: "{{ meno }}"
                sekund: "{{ spolu }}"
                kedy: "{{ (now().timestamp() + spolu) | round(0, 'ceil') | int }}"
                izba: "{{ '' if kto else izba }}"
                osoba: "{{ kto }}"
          # Kto ju nemá v snímači, tomu nikdy nezazvoní. Preto sa overí, že v ňom je, a až potom sa sľúbi.
          [[ pockaj("id in " ~ BEZIA ~ " | map(attribute='id') | list") | trim | indent(10) ]]
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import dlzka_slovom -%}
            {%- set ide = id in [[ bezia() ]] | map(attribute='id') | list -%}
            {%- set kedy = 'o ' ~ dlzka_slovom(spolu, 'na')
                ~ (' [[ ("vám" if vykanie else "ti") | safe ]] napíšem do telefónu.' if kto else ' sa ozvem.') -%}
            {%- if ide -%}{%- set veta = 'Dobre, ' ~ ('minútka na ' ~ meno ~ ' beží, ' if meno else '') ~ kedy -%}
            {%- elif spolu <= 0 -%}{%- set veta = 'Na ako dlho? [[ povedzte ]] napríklad: nastav minútku na osem minút.' -%}
            {%- elif spolu > [[ DEN ]] -%}{%- set veta = 'Minútka vie najviac jeden deň. Na neskôr je pripomienka.' -%}
            {%- elif bolo >= [[ NAJVIAC ]] -%}{%- set veta = 'Beží priveľa minútok naraz, najprv niektorú [[ ("zrušte" if vykanie else "zruš") | safe ]].' -%}
            {%- else -%}{%- set veta = 'Minútku sa mi nepodarilo spustiť.' -%}
            {%- endif -%}
            {{ {'ok': ide, 'veta': veta} }}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_casovac_stav:
    alias: "Koľko ostáva"
    description: "Vráti vetu, koľko času ostáva minútkam, ktoré práve bežia. Použi, len keď sa na to človek pýta."
    icon: mdi:timer-sand
    mode: queued
    max: 5
    fields:
      nazov:
        name: "Načo"
        description: "Na čo minútka je, napríklad cestoviny. Bez hodnoty vráti všetky."
        example: "cestoviny"
        selector:
          text:
    variables:
      meno: "[[ meno() ]]"
      izba: ""
    sequence:
      [[ hovori() | trim | indent(6) ]]
      - variables:
          najdene: >-
            [[ vyber() | trim | indent(12) ]]
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import dlzka_slovom -%}
            {%- set b = [[ bezia() ]] -%}
            {%- set ns = namespace(vety=[]) -%}
            {%- for c in najdene or b -%}
            {%- set s = [c.kedy - now().timestamp(), 1] | max | round(0) | int -%}
            {%- set ns.vety = ns.vety + [('Minútke ' ~ [[ nazov("c") ]] ~ ' ' ~ [[ ostava() ]] if b | length > 1
                else [[ ostava() ]][:1] | upper ~ [[ ostava() ]][1:]) ~ '.'] -%}
            {%- endfor -%}
            {%- set nema = ['Minútku na ' ~ meno ~ ' nemám.'] if meno and not najdene else [] -%}
            {{ {'pocet': b | length, 'veta': (nema + ns.vety) | join(' ') if b else 'Žiadna minútka nebeží.'} }}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_casovac_zrus:
    alias: "Zruš minútku"
    description: >-
      Zruší jednu minútku podľa toho, na čo je, alebo jedinú, ktorá beží. Použi ho, len keď o to človek požiadal. Keď ich beží
      viac a nevie sa, ktorú myslí, nezruší nič a vráti otázku, tú polož človeku.
    icon: mdi:timer-off-outline
    mode: queued
    max: 5
    fields:
      nazov:
        name: "Načo"
        description: "Na čo minútka je, napríklad cestoviny."
        example: "cestoviny"
        selector:
          text:
      vsetky:
        name: "Všetky"
        description: "Áno, len keď človek povedal, že chce zrušiť všetky minútky. Inak nie."
        default: false
        selector:
          boolean:
      miestnost:
        name: "Miestnosť"
        description: "Miestnosť, v ktorej človek práve hovorí, ak ju poznáš."
        example: "kuchyna"
        selector:
          text:
    variables:
      meno: "[[ meno() ]]"
      izba: >-
        [[ odkial() | trim | indent(8) ]]
    sequence:
      [[ hovori() | trim | indent(6) ]]
      - variables:
          najdene: >-
            [[ vyber() | trim | indent(12) ]]
      # Všetky sú z celého domu, nie z miestnosti. Hovorí to pole, nie názov: tak sa môže volať aj minútka.
      - variables:
          ktore: >-
            {{ ([[ bezia() ]] if vsetky | default(false) | bool(false) else najdene if najdene | length == 1 else [])
               | map(attribute='id') | list }}
      - if: "{{ ktore | length > 0 }}"
        then:
          - event: redimo_domov_casovac
            event_data:
              prec: "{{ ktore }}"
          [[ pockaj(BEZIA ~ " | selectattr('id', 'in', ktore) | list | length == 0") | trim | indent(10) ]]
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import dlzka_slovom, zoznam_slovom -%}
            {%- set ostali = [[ bezia() ]] | selectattr('id', 'in', ktore) | list -%}
            [[ mena() | trim | indent(12) ]]
            {%- if ostali -%}{%- set veta = 'Minútku sa mi nepodarilo zrušiť.' -%}
            {%- elif ktore | length > 1 -%}{%- set veta = 'Všetky minútky sú zrušené.' -%}
            {%- elif ktore -%}{%- set veta = 'Minútka ' ~ ns.z[0] ~ ' je zrušená.' -%}
            {%- elif not ns.z -%}{%- set veta = 'Žiadna minútka nebeží.' -%}
            {%- elif najdene -%}{%- set veta = 'Bežia minútky ' ~ zoznam_slovom(ns.z) ~ '. [[ povedzte ]] aj to, ktorú mám zrušiť.' -%}
            {%- else -%}{%- set veta = 'Takú minútku nemám. Beží minútka ' ~ zoznam_slovom(ns.z) ~ '.' -%}
            {%- endif -%}
            {{ {'ok': ktore | length > 0 and not ostali, 'veta': veta} }}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_casovac_posun:
    alias: "Predĺž minútku"
    mode: queued
    max: 5
    variables:
      meno: "[[ meno() ]]"
      izba: >-
        [[ odkial() | trim | indent(8) ]]
    sequence:
      [[ hovori() | trim | indent(6) ]]
      - variables:
          najdene: >-
            [[ vyber() | trim | indent(12) ]]
      - variables:
          kedy: "{{ najdene[0].kedy + o_kolko | int(0) if najdene | length == 1 else 0 }}"
      - if: "{{ now().timestamp() < kedy <= now().timestamp() + [[ DEN ]] }}"
        then:
          - event: redimo_domov_casovac
            event_data:
              nova: "{{ dict(najdene[0], kedy=kedy) }}"
          [[ pockaj("kedy in " ~ BEZIA ~ " | map(attribute='kedy') | list") | trim | indent(10) ]]
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import dlzka_slovom, zoznam_slovom -%}
            [[ mena() | trim | indent(12) ]]
            {%- set s = [kedy - now().timestamp(), 1] | max | round(0) | int -%}
            {%- if kedy and kedy in [[ bezia() ]] | map(attribute='kedy') | list -%}
            {%- set veta = 'Dobre, minútke ' ~ ns.z[0] ~ ' ' ~ [[ ostava() ]] ~ '.' -%}
            {%- elif not ns.z -%}{%- set veta = 'Žiadna minútka nebeží.' -%}
            {%- elif kedy -%}{%- set veta = 'Toľko minútke zmeniť neviem.' -%}
            {%- elif najdene -%}{%- set veta = 'Bežia minútky ' ~ zoznam_slovom(ns.z) ~ '. [[ povedzte ]], ktorá to má byť.' -%}
            {%- else -%}{%- set veta = 'Takú minútku nemám. Beží minútka ' ~ zoznam_slovom(ns.z) ~ '.' -%}
            {%- endif -%}
            {{ {'veta': veta} }}
      - stop: "Hotovo."
        response_variable: vysledok

automation:
  - id: redimo_domov_casovac_zvoni
    alias: "Minútky: ozvať sa načas"
    description: >-
      Povie, že minútka skončila, v miestnosti, kde vznikla, aj v noci a v tichom režime: človek si ju práve vypýtal. Čo
      uplynulo počas reštartu, dobehne; staršie než pol hodiny už len napíše.
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: time
        at: [[ SNIMAC ]]
      # Čas, ktorý prešiel, kým Home Assistant nebežal, spúšťač vyššie už nezachytí.
      - trigger: homeassistant
        id: start
        event: start
      - trigger: time_pattern
        minutes: "/1"
    conditions:
      - "{{ [[ KONCI ]] }}"
    actions:
      # Po štarte sa hlasové jednotky ešte len pripájajú.
      - wait_template: >-
          {{ trigger.id != 'start' or [[ bezia() ]][0].osoba != ''
             or [[ ns.izby | y ]].get([[ bezia() ]][0].izba, []) | select('has_value') | list | length > 0 }}
        timeout: 60
        continue_on_timeout: true
      # Kým sa hovorí o jednej, môže skončiť ďalšia, preto sa zoznam pozrie po každej znova.
      - repeat:
          while: "{{ repeat.index <= [[ NAJVIAC ]] and [[ KONCI ]] }}"
          sequence:
            - variables:
                c: "{{ [[ bezia() ]][0] }}"
                zaciatok: "{{ now().timestamp() }}"
            - variables:
                neskoro: "{{ zaciatok - c.kedy }}"
                nahlas: "{{ c.osoba == '' and zaciatok - c.kedy <= 1800 }}"
                text: >-
                  [[ skoncila() | trim | indent(18) ]]
            - if: "{{ nahlas }}"
              then:
                - action: script.turn_on
                  continue_on_error: true
                  target:
                    entity_id: script.redimo_domov_povedz
                  data:
                    variables:
                      text: "{{ text }}"
                      miestnost: "{{ c.izba or 'dom' }}"
                      bez_odkladu: true
                      naliehave: "{{ c.izba != '' and neskoro <= 300 }}"
                - wait_template: "{{ not is_state('script.redimo_domov_povedz', 'on') }}"
                  timeout: 90
                  continue_on_timeout: true
            # Vetu, ktorú nebolo počuť, napíše povedz samo. Tu sa píše, keď hlásenie skončilo chybou alebo je neskoro.
            - if: >-
                {%- set s = states['sensor.redimo_domov_povedane'] -%}
                {{ c.osoba == '' and (not nahlas or not (s is not none and s.last_changed.timestamp() >= zaciatok)
                   and not [[ PISE_SA ]]) }}
              then:
                - action: script.turn_on
                  continue_on_error: true
                  target:
                    entity_id: script.redimo_domov_napis
                  data:
                    variables:
                      text: "{{ text }}"
                      cislo: "m{{ c.id }}"
            # Vybavená je, až keď zaznela alebo sa správa začala posielať. Inak čaká aj s tými z telefónu na automatizáciu nižšie,
            # aby sa na ňu nečakalo tu.
            - variables:
                caka: >-
                  {%- set s = states['sensor.redimo_domov_povedane'] -%}
                  {{ c.osoba != '' or not ([[ PISE_SA ]] or s is not none and s.last_changed.timestamp() >= zaciatok
                     and s.attributes.get('pocute') | default([], true) | length > 0) }}
            - event: redimo_domov_casovac
              event_data:
                prec: ["{{ c.id }}"]
                caka: "{{ c if caka else {} }}"
            [[ pockaj(BEZIA ~ " | selectattr('id', 'eq', c.id) | list | length == 0") | trim | indent(12) ]]
            - if: "{{ caka }}"
              then:
                - event: redimo_domov_casovac_caka

  - id: redimo_domov_casovac_dorucit
    alias: "Minútky: doručiť správu"
    description: >-
      Minútku z telefónu napíše len tomu, kto ju spustil. Kým ju jeho telefón neprijme, pamätá si ju, najviac deň, a dom sa
      zatiaľ raz ozve bez jej názvu. Znova skúša aj to, čo sa nepodarilo povedať ani napísať.
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: event
        event_type: redimo_domov_casovac_caka
      - trigger: time_pattern
        minutes: "/1"
    conditions:
      - "{{ [[ CAKAJU ]] | length > 0 }}"
    actions:
      - repeat:
          for_each: "{{ [[ CAKAJU ]] }}"
          sequence:
            - variables:
                c: "{{ repeat.item }}"
                kto: "{{ repeat.item.osoba }}"
                zaciatok: "{{ now().timestamp() }}"
            - variables:
                stara: "{{ zaciatok - c.kedy }}"
                text: >-
                  [[ skoncila() | trim | indent(18) ]]
                je_komu: >-
                  {%- from 'redimo_domov.jinja' import telefony_osob -%}
                  {%- set vidno = [[ telefony | y ]] | reject('is_state', 'unavailable') | list -%}
                  {{ c.osoba == '' or telefony_osob([c.osoba], vidno) != '' }}
            # Po reštarte sa môže skúšať znova, čo už telefón má. Podľa čísla to druhý raz nedostane. Po polhodine stačí každých
            # desať minút.
            - if: "{{ je_komu and not [[ PRIJATA ]] and (stara <= 1800 or now().minute % 10 == 0) }}"
              then:
                - action: script.turn_on
                  continue_on_error: true
                  target:
                    entity_id: script.redimo_domov_napis
                  data:
                    variables:
                      text: "{{ text }}"
                      osoby: "{{ [c.osoba] if c.osoba else [] }}"
                      sukromne: "{{ c.osoba != '' }}"
                      cislo: "m{{ c.id }}"
                - wait_template: "{{ c.osoba == '' or [[ PRIJATA ]] }}"
                  timeout: 15
                  continue_on_timeout: true
            - if: "{{ [[ PRIJATA ]] or c.osoba == '' and [[ PISE_SA ]] or stara > [[ DEN ]] }}"
              then:
                - event: redimo_domov_casovac
                  event_data:
                    vie: ["{{ c.id }}"]
[% if ns.hlasi %]
              else:
                - if: >-
                    {% from 'redimo_domov.jinja' import je_ticho %}{{ c.osoba != '' and not c.zvonila | default(false)
                    and stara <= 1800 and je_ticho() != 'true' }}
                  then:
                    - action: script.turn_on
                      continue_on_error: true
                      target:
                        entity_id: script.redimo_domov_povedz
                      data:
                        variables:
                          bez_odkladu: true
                          text: "Minútka skončila."
                    - event: redimo_domov_casovac
                      event_data:
                        caka: "{{ dict(c, zvonila=true) }}"
[% endif %]

intent_script:
  RedimoDomovCasovacNastav:
    action:
      - action: script.redimo_domov_casovac_nastav
        data:
          sekund: "{{ hodiny | default(0) | float(0) + minuty | default(0) | float(0) + sekundy | default(0) | float(0) }}"
          nazov: "{{ nazov | default('') }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Minútku sa mi nepodarilo spustiť.' }}"
  RedimoDomovCasovacStav:
    action:
      - action: script.redimo_domov_casovac_stav
        data:
          nazov: "{{ nazov | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Teraz to neviem zistiť.' }}"
  RedimoDomovCasovacZrus:
    action:
      - action: script.redimo_domov_casovac_zrus
        data:
          nazov: "{{ nazov | default('') }}"
          vsetky: "{{ vsetky is defined }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Minútku sa mi nepodarilo zrušiť.' }}"
  RedimoDomovCasovacPosun:
    action:
      - action: script.redimo_domov_casovac_posun
        data:
          o_kolko: >-
            {{ ((hodiny | default(0) | float(0) + minuty | default(0) | float(0) + sekundy | default(0) | float(0))
                * (-1 if smer | default('') == 'menej' else 1)) | int }}
          nazov: "{{ nazov | default('') }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Minútku sa mi nepodarilo zmeniť.' }}"
  RedimoDomovCasovacPozastav:
    speech:
      text: "Pozastaviť minútku neviem. Môžem ju predĺžiť alebo zrušiť."
