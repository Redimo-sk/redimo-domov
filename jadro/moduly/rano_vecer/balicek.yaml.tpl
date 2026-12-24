[# Ráno a večer celej domácnosti. Kto hovorí, modul nevie, preto oslovuje všetkých.

   Čo sa pamätá (všetko prežije reštart):
     povedane      kedy naposledy ranný prehľad zaznel; „dobré ráno“ ho podľa toho v ten deň nezopakuje
     poslane       kedy ho dom poslal sám po budíku; druhý budík ho neposiela znova
     pripomenute   kedy naposledy odišlo večerné pripomenutie
     ticho         tichý režim na noc zapol modul; zapnutý človekom modul nevypína
     ticho_do      dokedy
   Nový pomocník s dátumom má v Home Assistante dnešný deň o polnoci, preto „dnes“ platí len s časom po polnoci. #]
[% from "meniny.tpl" import MENINY %]
[% set rodinne = roly("kalendar.rodina") %]
[% set osobne = roly("kalendar.osobne") %]
[% set pocasie = rola("pocasie.domov") %]
[% set media = roly("media.vypnut_v_noci") %]
[% set nechat = roly("svetla.nocne") + roly("svetla.nezhasinat") %]
[% set nevsimat = roly("dom.nehlasit") %]
[% set budik = modul("budik") %]
[% set izby_s_hlasom = profil.miestnosti | selectattr("hlasenia") | selectattr("satelit") | map(attribute="id") | list
     + profil.miestnosti | selectattr("hlasenia") | selectattr("reproduktor") | map(attribute="id") | list %]
[% set kalendare = [] + rodinne + osobne %]
[# Čo je v dome otvorené. Vráti mená, počet snímačov a koľko z nich neodpovedá. #]
[% macro otvorene() %]
{%- set ns = namespace(mena=[], vsetky=0, mlci=0) -%}
{%- for s in states.binary_sensor if s.attributes.get('device_class') in ['door', 'window', 'garage_door', 'opening']
    and s.entity_id not in [[ nevsimat | y ]] and not is_hidden_entity(s.entity_id) -%}
{%- set ns.vsetky = ns.vsetky + 1 -%}
{%- if s.state == 'on' -%}{%- set ns.mena = ns.mena + [s.name] -%}
{%- elif s.state in ['unavailable', 'unknown'] -%}{%- set ns.mlci = ns.mlci + 1 -%}{%- endif -%}
{%- endfor -%}
{%- for s in states.cover if s.attributes.get('device_class') in ['door', 'garage', 'gate', 'window']
    and s.entity_id not in [[ nevsimat | y ]] and not is_hidden_entity(s.entity_id) -%}
{%- set ns.vsetky = ns.vsetky + 1 -%}
{%- if s.state in ['open', 'opening'] -%}{%- set ns.mena = ns.mena + [s.name] -%}
{%- elif s.state in ['unavailable', 'unknown'] -%}{%- set ns.mlci = ns.mlci + 1 -%}{%- endif -%}
{%- endfor -%}
{{ {'mena': ns.mena | unique | list, 'vsetky': ns.vsetky, 'mlci': ns.mlci} }}
[%- endmacro %]
[# Zoznam otvoreného z premennej stav, najviac tri mená. #]
[% macro zoznam_otvoreneho() %]
{%- from 'redimo_domov.jinja' import zoznam_slovom, pocet_slovom -%}
{%- set m = stav.mena -%}
{%- if m | length > 3 -%}{{ m[:3] | join(', ') }} a ešte {{ pocet_slovom(m | length - 3, 'ďalšie', 'ďalšie', 'ďalších') }}
{%- else -%}{{ zoznam_slovom(m) if m else '' }}{%- endif -%}
[% endmacro %]
[# Čo z prehrávačov ešte beží. Reproduktor v stave on nič nehrá, televízor beží, kým nie je vypnutý. #]
[% macro bezi(zoznam) %]
{%- set ns = namespace(z=[]) -%}
{%- for e in [[ zoznam ]] -%}
{%- set druh = state_attr(e, 'device_class') -%}
{%- if states(e) not in ['off', 'standby', 'unavailable', 'unknown']
    and (druh == 'tv' or states(e) in ['playing', 'buffering'] or (states(e) == 'on' and druh != 'speaker')) -%}
{%- set ns.z = ns.z + [e] -%}
{%- endif -%}
{%- endfor -%}
{{ ns.z }}
[%- endmacro %]
[# Veta o najbližšom budíku. Modul budik pre každú miestnosť drží opakovanie a čas, kedy naozaj zazvoní. #]
[% macro budik_veta() %]
[% if budik %]
{%- from 'redimo_domov.jinja' import cas_slovom -%}
{%- set ns = namespace(casy=[], zapnute=0, zle=0, dovolenka=false) -%}
{%- for s in states.input_select if s.entity_id.startswith('input_select.redimo_domov_budik_opakovanie_') -%}
{%- set cas = states('input_datetime.redimo_domov_budik_najblizsie_' ~ s.entity_id.split('_opakovanie_')[1]) -%}
{%- if s.state in ['raz', 'pracovné dni', 'každý deň'] -%}
{%- if cas[4:5] != '-' -%}{%- set ns.zle = ns.zle + 1 -%}
{%- elif s.state != 'raz' and is_state('input_boolean.redimo_domov_dovolenka', 'on') -%}{%- set ns.dovolenka = true -%}
{%- elif cas > now().strftime('%Y-%m-%d %H:%M:%S') -%}{%- set ns.casy = ns.casy + [cas] -%}
{%- endif -%}
{%- elif s.state != 'vypnutý' -%}{%- set ns.zle = ns.zle + 1 -%}
{%- endif -%}
{%- endfor -%}
{%- if ns.casy -%}
{%- set k = strptime(ns.casy | sort | first, '%Y-%m-%d %H:%M:%S') -%}
{%- set dni = (k.date() - now().date()).days -%}
{%- set den = 'dnes' if dni == 0 else ('zajtra' if dni == 1 else
    ['v pondelok', 'v utorok', 'v stredu', 'vo štvrtok', 'v piatok', 'v sobotu', 'v nedeľu'][k.weekday()]) -%}
{{ 'Najbližší budík' if ns.casy | length > 1 else 'Budík' }} zazvoní {{ den }} {{ cas_slovom(k, 'o', true) }}.
{%- elif ns.zle -%}Neviem zistiť, kedy je budík.
{%- elif ns.dovolenka -%}Počas dovolenky budík nezvoní.
{%- else -%}Budík nie je nastavený.
{%- endif -%}
[% endif %]
[%- endmacro %]
# Modul rano_vecer, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
  redimo_domov_rano_vecer_pripomienka:
    name: "Večer pripomenúť zajtrajšok"
    icon: mdi:calendar-clock
[% if osobne %]
  redimo_domov_rano_vecer_osobne:
    name: "Čítať aj osobné kalendáre"
    icon: mdi:calendar-account
[% endif %]
  redimo_domov_rano_vecer_ticho:
    name: "Ráno a večer: nočné ticho zapol dom"
    icon: mdi:weather-night

input_datetime:
  redimo_domov_rano_vecer_pripomienka_cas:
    name: "Zajtrajšok pripomenúť o"
    icon: mdi:clock-outline
    has_date: false
    has_time: true
  redimo_domov_rano_vecer_ticho_do:
    name: "Ráno a večer: nočné ticho do"
    icon: mdi:weather-sunset-up
    has_date: true
    has_time: true
  redimo_domov_rano_vecer_povedane:
    name: "Ráno a večer: ranný prehľad zaznel"
    icon: mdi:weather-sunny
    has_date: true
    has_time: true
  redimo_domov_rano_vecer_poslane:
    name: "Ráno a večer: ranný prehľad po budíku"
    icon: mdi:alarm-check
    has_date: true
    has_time: true
  redimo_domov_rano_vecer_pripomenute:
    name: "Ráno a večer: večerné pripomenutie"
    icon: mdi:calendar-check
    has_date: true
    has_time: true

script:
  redimo_domov_rano_vecer_rano:
    alias: "Ranný prehľad"
    description: >-
      Vráti ranný prehľad pre celú domácnosť: pozdrav, meniny, počasie, dnešné udalosti a čo ostalo otvorené. Raz za
      deň, znova len so zopakovaním.
    icon: mdi:weather-sunset-up
    mode: parallel
    max: 5
    fields:
      zopakovat:
        name: "Zopakovať"
        description: "Áno, keď človek chce prehľad počuť znova. Inak nevypĺňať."
        selector:
          boolean:
    # Po budíku príde ešte od_budika a miestnost, kde zvonil.
    variables:
      sam: "{{ od_budika | default(false) | bool(false) }}"
      znova: "{{ zopakovat | default(false) | bool(false) }}"
      dnes: "{{ now().strftime('%Y-%m-%d') }}"
      je_rano: "{{ 3 <= now().hour < 12 }}"
      povedane: "{{ states('input_datetime.redimo_domov_rano_vecer_povedane') }}"
      poslane: "{{ states('input_datetime.redimo_domov_rano_vecer_poslane') }}"
      uz_povedane: "{{ povedane[:10] == dnes and povedane[11:] > '00:00:00' }}"
      uz_poslane: "{{ poslane[:10] == dnes and poslane[11:] > '00:00:00' }}"
      # Po budíku práve hovorí sám; „dobré ráno“ v tej minúte ho nezopakuje. V tichu len píše, vtedy odpovie celý.
      prave_hovori: >-
        {% from 'redimo_domov.jinja' import je_ticho -%}
        {{ uz_poslane and je_ticho() != 'true' and (now().strftime('%Y-%m-%d %H:%M:%S') <=
           (strptime(poslane, '%Y-%m-%d %H:%M:%S') + timedelta(seconds=60)).strftime('%Y-%m-%d %H:%M:%S')) }}
    sequence:
      # Ráno sa skončí nočné ticho, ktoré zapla dobrá noc.
      - if: "{{ je_rano and is_state('input_boolean.redimo_domov_rano_vecer_ticho', 'on') }}"
        then:
          - action: script.redimo_domov_rano_vecer_koniec_noci
      - if: "{{ sam and (not je_rano or uz_povedane or uz_poslane) }}"
        then:
          - stop: "Dnes už netreba."
      - if: "{{ not sam and not znova and (uz_povedane or prave_hovori) }}"
        then:
          - variables:
              vysledok:
                ok: true
                veta: >-
                  {{ 'Dobré ráno.' if prave_hovori and not uz_povedane else
                     'Dobré ráno. Ranný prehľad už dnes zaznel. Znova ho poviem na vetu zopakuj ráno.' }}
          - stop: "Už zaznel."
            response_variable: vysledok
      - action: script.redimo_domov_rano_vecer_udaje
        data:
          posun: 0
        response_variable: udaje
      - variables:
          meniny_mesiace: [[ MENINY | y ]]
          mena: "{{ meniny_mesiace[now().month - 1].split('|')[now().day - 1] }}"
          stav: >-
            [[ otvorene() | indent(12) ]]
          otvorene_mena: >-
            [[ zoznam_otvoreneho() | trim | indent(12) ]]
          veta: >-
            {%- set d = now().toordinal() -%}
            {%- set m = mena.split(',') | select | list -%}
            {%- set ludia = m[:-1] | join(', ') ~ ' a ' ~ m[-1] if m | length > 1 else m | join -%}
            {%- set pozdrav = ['Dobré ráno.', 'Dobré ráno všetkým.', 'Prajem vám dobré ráno.', 'Krásne ráno.'][d % 4] -%}
            {%- set meniny = '' if not m else
                (['Meniny majú dnes ', 'Dnes majú meniny ', 'Dnes oslavujú meniny '] if m | length > 1
                 else ['Meniny má dnes ', 'Dnes má meniny ', 'Dnes oslavuje meniny '])[d % 3] ~ ludia ~ '.' -%}
            {%- set vonku = ['Počasie na dnes: ', 'Predpoveď na dnes: ', 'Vonku nás dnes čaká: '][(d + 1) % 3] ~ udaje.pocasie ~ '.'
                if udaje.pocasie else '' -%}
            {%- set program = ['V kalendári na dnes: ', 'Dnešný program: ', 'Dnes máte v pláne: '][(d + 2) % 3] ~ udaje.udalosti ~ '.'
                if udaje.udalosti else '' -%}
            {%- set dvere = ['Otvorené ostalo: ', 'Ešte je otvorené: ', 'Stále otvorené: '][d % 3] ~ otvorene_mena ~ '.'
                if otvorene_mena else '' -%}
            {#- Každé ráno iné poradie: z čísla dňa sa vyberá jedna z možných postupností. -#}
            {%- set ns = namespace(zost=[meniny, vonku, program, dvere] | select | list, von=[pozdrav], k=d) -%}
            {%- for i in range(ns.zost | length) -%}
            {%- set n = ns.zost | length -%}
            {%- set j = ns.k % n -%}
            {%- set ns.von = ns.von + [ns.zost[j]] -%}
            {%- set ns.zost = ns.zost[:j] + ns.zost[j + 1:] -%}
            {%- set ns.k = ns.k // n -%}
            {%- endfor -%}
            {{ ns.von | join(' ') }}
      - if: "{{ sam }}"
        then:
          - action: input_datetime.set_datetime
            continue_on_error: true
            target:
              entity_id: input_datetime.redimo_domov_rano_vecer_poslane
            data:
              datetime: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"
          - action: script.redimo_domov_povedz
            continue_on_error: true
            data:
              text: "{{ veta }}"
              miestnost: >-
                {{ miestnost if miestnost | default('') in [[ izby_s_hlasom | y ]] else 'dom' }}
            response_variable: odpoved
          # Len napísaný prehľad ešte nezaznel, „dobré ráno“ ho povie nahlas.
          - if: "{{ odpoved is defined and odpoved is mapping and odpoved.povedane }}"
            then:
              - action: input_datetime.set_datetime
                target:
                  entity_id: input_datetime.redimo_domov_rano_vecer_povedane
                data:
                  datetime: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"
        else:
          # Pozdrav uprostred noci dnešné ráno neminie.
          - if: "{{ now().hour >= 3 }}"
            then:
              - action: input_datetime.set_datetime
                continue_on_error: true
                target:
                  entity_id: input_datetime.redimo_domov_rano_vecer_povedane
                data:
                  datetime: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"
      - variables:
          vysledok:
            ok: true
            veta: "{{ veta }}"
      - stop: "Hotovo."
        response_variable: vysledok

  # Počasie a udalosti na dnes (posun 0) alebo zajtra (posun 1). Čo nevie, ostane prázdne.
  redimo_domov_rano_vecer_udaje:
    alias: "Redimo Domov: počasie a udalosti"
    mode: parallel
    max: 5
    variables:
      den: "{{ (now() + timedelta(days=posun | int(0))).strftime('%Y-%m-%d') }}"
      od: "{{ den ~ ' 00:00:00' if posun | int(0) else now().strftime('%Y-%m-%d %H:%M:%S') }}"
      koniec: "{{ (now() + timedelta(days=posun | int(0) + 1)).strftime('%Y-%m-%d 00:00:00') }}"
    sequence:
[% for e in kalendare %]
      # Jeden kalendár po druhom, aby pokazený nezobral ostatné. Osobný sa bez zapnutia ani neprečíta.
      - action: script.redimo_domov_rano_vecer_kalendar
        continue_on_error: true
        data:
[% if e in rodinne %]
          kalendar: [[ e ]]
[% else %]
          kalendar: "{{ '[[ e ]]' if is_state('input_boolean.redimo_domov_rano_vecer_osobne', 'on') else '' }}"
[% endif %]
          od: "{{ od }}"
          koniec: "{{ koniec }}"
        response_variable: kal[[ loop.index ]]
[% endfor %]
[% if pocasie %]
      - action: weather.get_forecasts
        continue_on_error: true
        target:
          entity_id: [[ pocasie ]]
        data:
          type: daily
        response_variable: predpoved
[% endif %]
      - variables:
          vysledok:
            udalosti: >-
              {%- from 'redimo_domov.jinja' import cas_slovom, zoznam_slovom, pocet_slovom -%}
              {%- set ns = namespace(u=[], texty=[]) -%}
[% for e in kalendare %]
              {%- if kal[[ loop.index ]] is defined and kal[[ loop.index ]] is mapping -%}
              {%- for u in kal[[ loop.index ]].get('udalosti', []) -%}
              {%- set nazov = u.get('summary', '') | string | regex_replace('\\s+', ' ') | trim | regex_replace('[.!?;:, ]+$', '') -%}
              {%- set nazov = nazov[:60] | trim or 'udalosť bez názvu' -%}
              {%- set zac = u.get('start', '') | string -%}
              {%- set t = none if zac | length <= 10 else as_local(as_datetime(zac)) -%}
              {%- if t is none -%}{%- set ns.u = ns.u + [(0, 'celý deň ' ~ nazov)] -%}
              {%- elif t.strftime('%Y-%m-%d %H:%M:%S') < od -%}{%- set ns.u = ns.u + [(1, ('ešte ' if posun | int(0) else 'teraz ') ~ nazov)] -%}
              {%- else -%}{%- set ns.u = ns.u + [(t.timestamp(), cas_slovom(t, 'o') ~ ' ' ~ nazov)] -%}
              {%- endif -%}
              {%- endfor -%}
              {%- endif -%}
[% endfor %]
              {%- for x in ns.u | sort if x[1] not in ns.texty -%}{%- set ns.texty = ns.texty + [x[1]] -%}{%- endfor -%}
              {%- if ns.texty | length > 3 -%}
              {{ ns.texty[:3] | join(', ') }} a ešte {{ pocet_slovom(ns.texty | length - 3, 'ďalšia', 'ďalšie', 'ďalších', 'z') }}
              {%- else -%}{{ zoznam_slovom(ns.texty) if ns.texty else '' }}{%- endif -%}
            pocasie: >-
[% if pocasie %]
              {%- from 'redimo_domov.jinja' import teplota_slovom -%}
              {%- set slovom = {'clear-night': 'jasno', 'sunny': 'slnečno', 'partlycloudy': 'polooblačno', 'cloudy': 'oblačno',
                  'fog': 'hmla', 'rainy': 'dážď', 'pouring': 'silný dážď', 'lightning': 'búrky', 'lightning-rainy': 'búrky s dažďom',
                  'snowy': 'sneženie', 'snowy-rainy': 'dážď so snehom', 'hail': 'krupobitie', 'windy': 'veterno',
                  'windy-variant': 'veterno a oblačno', 'exceptional': 'výnimočné počasie'} -%}
              {%- set zoznam = predpoved['[[ pocasie ]]'].forecast if predpoved is defined and predpoved is mapping
                  and '[[ pocasie ]]' in predpoved else [] -%}
              {%- set ns = namespace(d=none) -%}
              {#- Len predpoveď na ten istý deň, stará sa nepoužije. -#}
              {%- for f in zoznam if as_local(as_datetime(f.datetime)).strftime('%Y-%m-%d') == den -%}
              {%- set ns.d = ns.d or f -%}
              {%- endfor -%}
              {%- if ns.d -%}
              {%- set hore, dole = ns.d.get('temperature') | float(none), ns.d.get('templow') | float(none) -%}
              {{ [slovom.get(ns.d.get('condition'), ''),
                  'najviac ' ~ teplota_slovom(hore | round(0)) if hore is not none else '',
                  'najmenej ' ~ teplota_slovom(dole | round(0)) if dole is not none else ''] | select | join(', ') }}
              {%- endif -%}
[% endif %]
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_rano_vecer_kalendar:
    alias: "Redimo Domov: udalosti z kalendára"
    mode: parallel
    max: 20
    sequence:
      - if: "{{ kalendar == '' }}"
        then:
          - variables:
              vysledok: {udalosti: []}
          - stop: "Kalendár sa nečíta."
            response_variable: vysledok
      - action: calendar.get_events
        continue_on_error: true
        target:
          entity_id: "{{ kalendar }}"
        data:
          start_date_time: "{{ od }}"
          end_date_time: "{{ koniec }}"
        response_variable: odpoved
      - variables:
          vysledok:
            udalosti: >-
              {{ odpoved[kalendar].events if odpoved is defined and odpoved is mapping and kalendar in odpoved else [] }}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_rano_vecer_noc:
    alias: "Dobrú noc"
    description: >-
      Zhasne svetlá okrem nočných, zastaví hudbu a televízor, stíši hlásenia na noc a vráti vetu, čo ostalo otvorené a
      kedy je budík. Nič nezamyká a alarm nezapína.
    icon: mdi:weather-night
    mode: queued
    max: 3
    variables:
      svetla: >-
        {% from 'redimo_domov.jinja' import svetla_domu -%}
        {{ svetla_domu().split(',') | select | reject('in', [[ nechat | y ]]) | list }}
      zhasnut: "{{ svetla | select('is_state', 'on') | list }}"
      # Televízor sa vypne, hudba zastaví aj pozastavená. Reproduktor, ktorý nič nehrá, ostane tak.
      bezia: >-
        [[ bezi(media | y) | trim | indent(8) ]]
      hraju: >-
        {{ bezia + [[ media | y ]] | reject('in', bezia) | select('is_state', 'paused') | list }}
    sequence:
      - repeat:
          for_each: "{{ zhasnut }}"
          sequence:
            - action: script.turn_on
              target:
                entity_id: script.redimo_domov_rano_vecer_zhasni
              data:
                variables:
                  svetlo: "{{ repeat.item }}"
      - repeat:
          for_each: "{{ hraju }}"
          sequence:
            - action: script.turn_on
              target:
                entity_id: script.redimo_domov_rano_vecer_stop
              data:
                variables:
                  prehravac: "{{ repeat.item }}"
      - if: "{{ zhasnut | length + hraju | length > 0 }}"
        then:
          - wait_template: >-
              {%- set ostava -%}
              [[ bezi("hraju") | trim | indent(14) ]]
              {%- endset -%}
              {{ zhasnut | select('is_state', 'on') | list | length == 0 and ostava | trim == '[]' }}
            timeout: 8
            continue_on_timeout: true
      # Ticho, ktoré zapol človek, ostáva jeho; ráno ho dom nevypne.
      - if: >-
          {{ is_state('input_boolean.redimo_domov_ticho', 'off')
             or is_state('input_boolean.redimo_domov_rano_vecer_ticho', 'on') }}
        then:
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_ticho
          # Do konca noci, najdlhšie desať hodín, aby dom po dobrej noci ráno nebol ticho celý deň.
          - action: input_datetime.set_datetime
            continue_on_error: true
            target:
              entity_id: input_datetime.redimo_domov_rano_vecer_ticho_do
            data:
              datetime: >-
                {%- set po = states('input_datetime.redimo_domov_noc_do') -%}
                {%- set strop = now() + timedelta(hours=10) -%}
                {%- set k = today_at(po) if po[2:3] == ':' else strop -%}
                {%- set k = k if k > now() else k + timedelta(days=1) -%}
                {{ (k if k < strop else strop).strftime('%Y-%m-%d %H:%M:%S') }}
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_rano_vecer_ticho
      - variables:
          stav: >-
            [[ otvorene() | indent(12) ]]
          otvorene_mena: >-
            [[ zoznam_otvoreneho() | trim | indent(12) ]]
          idu: >-
            [[ bezi("hraju") | trim | indent(12) ]]
          budik: >-
            [[ budik_veta() | trim | indent(12) ]]
          vysledok:
            ok: true
            veta: >-
              {%- from 'redimo_domov.jinja' import pocet_slovom, zoznam_slovom -%}
              {%- set svietia = zhasnut | select('is_state', 'on') | list -%}
              {%- set mrtve = svetla | select('is_state', ['unavailable', 'unknown']) | list -%}
              {%- set v = ['Dobrú noc.'] -%}
              {%- if svietia -%}{%- set v = v + ['Nepodarilo sa mi zhasnúť ' ~ pocet_slovom(svietia | length, 'svetlo', 'svetlá', 'svetiel') ~ '.'] -%}
              {%- elif zhasnut -%}{%- set v = v + ['Zhasla som svetlá.'] -%}{%- endif -%}
              {%- if mrtve -%}{%- set v = v + ['Jedno svetlo neodpovedá.' if mrtve | length == 1 else
                  'Niektoré svetlá neodpovedajú.'] -%}{%- endif -%}
              {%- if idu -%}{%- set v = v + ['Nepodarilo sa mi vypnúť: '
                  ~ zoznam_slovom(idu | map('state_attr', 'friendly_name') | map('default', 'prehrávač', true) | list) ~ '.'] -%}
              {%- elif hraju -%}{%- set v = v + ['Vypla som, čo ešte hralo.'] -%}{%- endif -%}
              {%- set ticho = stav.mlci -%}
              {%- set bez = ('jeden snímač na dverách a oknách neodpovedá' if ticho == 1 else
                  'niektoré snímače na dverách a oknách neodpovedajú') -%}
              {%- if otvorene_mena -%}{%- set v = v + ['Otvorené ostalo: ' ~ otvorene_mena ~ (', ' ~ bez if ticho else '') ~ '.'] -%}
              {%- elif ticho -%}{%- set v = v + [(bez[:1] | upper) ~ bez[1:] ~ '.'] -%}
              {%- elif stav.vsetky -%}{%- set v = v + ['Snímače nehlásia nič otvorené.'] -%}{%- endif -%}
              {%- set poplach = states.alarm_control_panel | map(attribute='state') | list -%}
              {%- if 'disarmed' in poplach -%}{%- set v = v + ['Alarm nie je zapnutý.'] -%}
              {%- elif poplach and poplach | reject('in', ['unavailable', 'unknown']) | list | length == 0 -%}
              {%- set v = v + ['Neviem zistiť, či je alarm zapnutý.'] -%}{%- endif -%}
              {{ (v + [budik]) | select | join(' ') }}
      - stop: "Hotovo."
        response_variable: vysledok

  # Jedno svetlo. Beží na pozadí, aby pokazené svetlo nezastavilo ostatné.
  redimo_domov_rano_vecer_zhasni:
    alias: "Redimo Domov: zhasni na noc"
    mode: parallel
    max: 100
    sequence:
      - action: homeassistant.turn_off
        target:
          entity_id: "{{ svetlo }}"

  # Jeden prehrávač. Kto sa nedá zastaviť, pozastaví sa alebo vypne.
  redimo_domov_rano_vecer_stop:
    alias: "Redimo Domov: zastav prehrávač na noc"
    mode: parallel
    max: 30
    sequence:
      - if: "{{ state_attr(prehravac, 'device_class') != 'tv' and states(prehravac) in ['playing', 'buffering', 'paused'] }}"
        then:
          - action: media_player.media_stop
            continue_on_error: true
            target:
              entity_id: "{{ prehravac }}"
          - wait_template: "{{ states(prehravac) not in ['playing', 'buffering'] }}"
            timeout: 3
            continue_on_timeout: true
          - if: "{{ states(prehravac) in ['playing', 'buffering'] }}"
            then:
              - action: media_player.media_pause
                continue_on_error: true
                target:
                  entity_id: "{{ prehravac }}"
              - wait_template: "{{ states(prehravac) not in ['playing', 'buffering'] }}"
                timeout: 2
                continue_on_timeout: true
      - if: >-
          {%- set ostava -%}
          [[ bezi("[prehravac]" | safe) | trim | indent(10) ]]
          {%- endset -%}
          {{ ostava | trim != '[]' }}
        then:
          - action: media_player.turn_off
            continue_on_error: true
            target:
              entity_id: "{{ prehravac }}"

  redimo_domov_rano_vecer_koniec_noci:
    alias: "Redimo Domov: koniec nočného ticha"
    mode: single
    max_exceeded: silent
    sequence:
      - action: input_boolean.turn_off
        continue_on_error: true
        target:
          entity_id: input_boolean.redimo_domov_ticho
      - action: input_boolean.turn_off
        continue_on_error: true
        target:
          entity_id: input_boolean.redimo_domov_rano_vecer_ticho

automation:
[% if budik %]
  - id: redimo_domov_rano_vecer_po_budiku
    alias: "Ráno: prehľad po budíku"
    description: "Po vypnutí budíka povie ranný prehľad, raz za deň."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: event
        event_type: redimo_domov_budik_zastaveny
    actions:
      - action: script.redimo_domov_rano_vecer_rano
        data:
          od_budika: true
          miestnost: "{{ trigger.event.data.get('miestnost', '') }}"

[% endif %]
  # Ručne vypnuté ticho už domu nepatrí; keď ho človek znova zapne, ráno ho nevypne.
  - id: redimo_domov_rano_vecer_ticho_rucne
    alias: "Večer: nočné ticho vypol človek"
    description: "Keď niekto vypne tichý režim, dom si ho už neprivlastňuje."
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: input_boolean.redimo_domov_ticho
        to: "off"
    actions:
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.redimo_domov_rano_vecer_ticho

  - id: redimo_domov_rano_vecer_noc_uplynula
    alias: "Ráno: skončiť nočné ticho"
    description: "Po skončení noci vypne tichý režim, ktorý zapla dobrá noc. Dobehne aj po reštarte."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
    conditions:
      - >-
        {%- set k = states('input_datetime.redimo_domov_rano_vecer_ticho_do') -%}
        {{ is_state('input_boolean.redimo_domov_rano_vecer_ticho', 'on') and k[4:5] == '-'
           and now().strftime('%Y-%m-%d %H:%M:%S') >= k }}
    actions:
      - action: script.redimo_domov_rano_vecer_koniec_noci

  - id: redimo_domov_rano_vecer_pripomienka
    alias: "Večer: pripomenúť zajtrajšok"
    description: "V nastavenom čase povie zajtrajší program, počasie a budík. Po reštarte dobehne do dvoch hodín."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time
        at: input_datetime.redimo_domov_rano_vecer_pripomienka_cas
      - trigger: homeassistant
        event: start
    conditions:
      - >-
        {%- set cas = states('input_datetime.redimo_domov_rano_vecer_pripomienka_cas') -%}
        {%- if is_state('input_boolean.redimo_domov_rano_vecer_pripomienka', 'on') and cas[2:3] == ':' -%}
        {%- set t = today_at(cas) -%}
        {%- set t = t if t <= now() else t - timedelta(days=1) -%}
        {%- set bolo = states('input_datetime.redimo_domov_rano_vecer_pripomenute') -%}
        {{ now().timestamp() - t.timestamp() < 7200
           and (bolo[4:5] != '-' or bolo < t.strftime('%Y-%m-%d %H:%M:%S')) }}
        {%- else -%}false{%- endif -%}
    variables:
      # Po polnoci je „zajtra“ ešte ráno, ktoré príde po tejto noci.
      posun: "{{ 1 if now().hour >= 4 else 0 }}"
    actions:
      - action: script.redimo_domov_rano_vecer_udaje
        data:
          posun: "{{ posun }}"
        response_variable: udaje
      - variables:
          budik: >-
            [[ budik_veta() | trim | indent(12) ]]
          text: >-
            {%- set v = ['V kalendári: ' ~ udaje.udalosti ~ '.' if udaje.udalosti else '',
                         'Počasie: ' ~ udaje.pocasie ~ '.' if udaje.pocasie else '', budik] | select | list -%}
            {{ (['Pripomienka na zajtra.' if posun else 'Pripomienka na dnes.'] + v) | join(' ') if v else '' }}
      - if: "{{ text != '' }}"
        then:
          # Do prázdneho domu sa nehovorí, príde to do telefónu.
          - if: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
            then:
              - action: script.redimo_domov_povedz
                continue_on_error: true
                data:
                  text: "{{ text }}"
            else:
              - action: script.redimo_domov_napis
                continue_on_error: true
                data:
                  text: "{{ text }}"
      - action: input_datetime.set_datetime
        target:
          entity_id: input_datetime.redimo_domov_rano_vecer_pripomenute
        data:
          datetime: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"

intent_script:
  RedimoDomovRanoVecerRano:
    action:
      - action: script.redimo_domov_rano_vecer_rano
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Dobré ráno. Prehľad sa mi nepodarilo pripraviť.' }}"
  RedimoDomovRanoVecerZopakuj:
    action:
      - action: script.redimo_domov_rano_vecer_rano
        data:
          zopakovat: true
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Prehľad sa mi nepodarilo pripraviť.' }}"
  RedimoDomovRanoVecerNoc:
    action:
      - action: script.redimo_domov_rano_vecer_noc
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Dobrú noc. Dom sa mi nepodarilo pripraviť na noc.' }}"
