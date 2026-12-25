# Poistky kúrenia Redimo Domov. Súbor vzniká z profilu domácnosti (citlive.teplota), ručné zmeny sa prepíšu.
# Prvá drží cieľovú teplotu v hraniciach, druhá chráni pred zamrznutím (vypne ju len citlive.teplota.mraz v profile).
# Platí pre každú zmenu: hlas, AI, aplikáciu aj koliesko na termostate.
# Strážia len izbové kúrenie: zariadenie, ktorému sa dá nastaviť najviac [[ strop_od ]] až [[ strop_do ]] °C. Kotla, bojlera,
# sauny ani chladničky sa nikdy nedotknú. Rovnakú podmienku má izbove_kurenie() v kardea_domacnost.py.
# Termostat, ktorý zapína kotol, izbové kúrenie nie je, hoci má rovnaký strop: vynechá sa podľa roly kurenie.kotol
# a podľa mena kotla, bojlera alebo sauny (rovnaký vzor ako OHREV v triedenie.py, kotolňa je miestnosť).
[# Povel termostatu z premennej zariadenie. Beží na pozadí a vo vlastnom behu, preto jeho chyba ani mlčanie nezoberú povel
   ostatným. Keď skript niekto premenoval alebo vypol, ide povel priamo. Poistka je teploty alebo mrazu. #]
[% macro skript(poistka) %]script.redimo_domov_poistka_[[ poistka ]]_povel[% endmacro %]
[% macro povel(poistka, sluzba, udaje, kluc="") %]
- if: "{{ states('[[ skript(poistka) ]]') in ['on', 'off'] }}"
  then:
    - action: script.turn_on
      continue_on_error: true
      target:
        entity_id: [[ skript(poistka) ]]
      data:
        variables:
          sluzba: [[ sluzba ]]
          zariadenie: "{{ zariadenie }}"
          udaje: "{{ [[ udaje | safe ]] }}"
[% if kluc %]
          prijate: "{{ {[[ kluc | safe ]]: cas} }}"
[% endif %]
  else:
    - action: [[ sluzba ]]
      continue_on_error: true
      target:
        entity_id: "{{ zariadenie }}"
      data: "{{ [[ udaje | safe ]] }}"
[% endmacro %]
[# Povel, ktorý visí od predošlej kontroly, sa zruší. Termostat, ktorý mlčí, by inak časom zabral miesto všetkým ostatným. #]
[% macro zrus_visiace(poistka, kedy="") %]
- if: "{{ [[ kedy | safe ]]is_state('[[ skript(poistka) ]]', 'on') }}"
  then:
    - action: script.turn_off
      continue_on_error: true
      target:
        entity_id: [[ skript(poistka) ]]
[% endmacro %]
[# Ochrana pred zamrznutím posudzuje zariadenie s len tu. Rovnako ho posúdi pravidelná kontrola aj povel z udalosti, ktorú vie
   poslať aj aplikácia v telefóne. Najprv pamäť, potom či je to izbové kúrenie, nakoniec či mu mrzne. #]
[% macro mraz_pamat() %]
{% set pamat = state_attr('sensor.redimo_domov_mraz', 'povely') or {} %}
{% set teraz = now().timestamp() | int %}
{# Bez pamäte sa odstupy držia podľa hodín: povel dvakrát za hodinu, správa trikrát za deň. #}
{% set pamata = states['sensor.redimo_domov_mraz'] is not none and states('sensor.redimo_domov_mraz') != 'unavailable' %}
{% set smie_povel = pamata or now().minute % 30 < 5 %}
[%- endmacro %]
[% macro mraz_izbove() %]
s.entity_id not in kotly
and not ((s.name | slugify) ~ ' ' ~ s.object_id) | replace('_', ' ') | regex_search(ohrev)
and s.attributes.temperature_unit == '°C' and s.attributes.max_temp is number
and [[ strop_od ]] <= s.attributes.max_temp <= [[ strop_do ]]
[%- endmacro %]
[% macro mraz_posudok() %]
{% set a = s.attributes %}
{% set vie = ['heat', 'auto', 'heat_cool'] | select('in', a.hvac_modes | default([], true)) | list %}
{% set mlci = (now() - s.last_reported).total_seconds() > 86400 %}
{% set t = a.current_temperature %}
{% set nekuri = s.state in ['off', 'cool', 'dry', 'fan_only'] %}
{# V režime „auto“ nevieme, ktorá teplota platí, preto rozhoduje nižšia. #}
{% set rozsah = a.target_temp_low is number and (s.state == 'heat_cool' or a.temperature is not number
   or (s.state == 'auto' and a.target_temp_low < a.temperature)) %}
{% set cielova = a.target_temp_low if rozsah else a.temperature %}
{% set nizky = cielova is number and cielova < mraz %}
{% set mrzne = not mlci and s.state not in ['unavailable', 'unknown'] and t is number and -30 <= t <= 60 and t < mraz
   and (nekuri or nizky) %}
{% set zapni = mrzne and (vie | length > 0 or not nekuri) %}
{# Pamätá si len prijaté povely, režim a teplotu zvlášť. Rozhoduje ten, ktorý chýba alebo je starší. #}
{% set naposledy = [pamat.get(s.entity_id ~ ' rezim', 0) if nekuri else teraz,
    pamat.get(s.entity_id, 0) if 'temperature' in a or 'target_temp_low' in a else teraz] | min %}
{% set posli = zapni and smie_povel and teraz - naposledy >= 1800 %}
{% set rezim = vie[0] if nekuri and vie else '' %}
[%- endmacro %]
script:
  # Jeden povel jednému termostatu. Každý má vlastný beh a poistka naň nečaká.
[% for poistka, nazov in [("teploty", "poistky teploty"), ("mrazu", "ochrany pred zamrznutím")] if poistka == "teploty" or mraz %]
  redimo_domov_poistka_[[ poistka ]]_povel:
    alias: "Redimo Domov: povel [[ nazov | safe ]]"
    mode: parallel
    max: 200
    sequence:
      - action: "{{ sluzba }}"
        target:
          entity_id: "{{ zariadenie }}"
        data: "{{ udaje }}"
[% if poistka == "mrazu" %]
      # Sem sa beh dostane, len keď termostat povel prijal. Kto skončil chybou, dostane ho o päť minút znova.
      - event: redimo_domov_mraz_zapis
        event_data:
          povely: "{{ prijate }}"
[% endif %]
[% endfor %]

automation:
  - id: redimo_domov_poistka_teploty
    alias: "Redimo Domov: poistka teploty"
    description: "Cieľovú teplotu izbového kúrenia mimo hraníc [[ najmenej ]] až [[ najviac ]] °C vráti na najbližšiu hranicu."
    mode: parallel
    max: 4
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        seconds: "/5"
    variables:
      najmenej: [[ najmenej ]]
      najviac: [[ najviac ]]
      kotly: [[ kotly | y ]]
      ohrev: [[ ohrev | y ]]
      # Čerstvú zmenu opraví hneď. Termostat, ktorý neposlúcha, skúša už len raz za 5 minút, aby mu nevybil batériu.
      # Vypnutý termostat nechá tak, lebo nastavenie teploty by ho mohlo zapnúť. Opraví ho hneď po zapnutí.
      # Zariadenie, ktoré hranicu nedokáže nastaviť (napríklad klimatizácia od 28 °C), vynechá.
      mimo: >-
        {% set ns = namespace(nizko=[], vysoko=[], rozsah=[], mena=[]) %}
        {% set opakuj = now().minute % 5 == 0 and now().second < 5 %}
        {% for s in states.climate if s.state not in ['off', 'unavailable', 'unknown'] and s.entity_id not in kotly
           and not ((s.name | slugify) ~ ' ' ~ s.object_id) | replace('_', ' ') | regex_search(ohrev) %}
        {% set a = s.attributes %}
        {% if a.temperature_unit == '°C' and a.max_temp is number and [[ strop_od ]] <= a.max_temp <= [[ strop_do ]] %}
        {% set jedna = a.temperature is number %}
        {% set teploty = ([a.temperature] if jedna else [a.target_temp_low, a.target_temp_high]) | select('number') | list %}
        {% set nizko = teploty | select('lt', najmenej) | list | count > 0 and a.max_temp >= najmenej %}
        {% set vysoko = teploty | select('gt', najviac) | list | count > 0 and a.min_temp | default(najviac, true) <= najviac %}
        {% if (nizko or vysoko) and (opakuj or (now() - s.last_updated).total_seconds() < 15) %}
        {% set ns.mena = ns.mena + [s.name] %}
        {% if not jedna %}{% set ns.rozsah = ns.rozsah + [s.entity_id] %}
        {% elif nizko %}{% set ns.nizko = ns.nizko + [s.entity_id] %}
        {% else %}{% set ns.vysoko = ns.vysoko + [s.entity_id] %}{% endif %}
        {% endif %}
        {% endif %}
        {% endfor %}
        {{ {'nizko': ns.nizko, 'vysoko': ns.vysoko, 'rozsah': ns.rozsah, 'mena': ns.mena} }}
    conditions:
      - condition: template
        value_template: "{{ mimo.mena | count > 0 }}"
    actions:
      # Raz za päť minút dostane povel znova každý, komu ešte nepomohol, preto sa tu nič nestratí.
      [[ zrus_visiace("teploty", "now().minute % 5 == 0 and now().second < 5 and ") | trim | indent(6) ]]
      # Každé zariadenie zvlášť. Pokazené, pomalé ani mlčiace nezoberie strop ostatným, ani keď ich je veľa.
      - repeat:
          for_each: "{{ mimo.nizko + mimo.vysoko + mimo.rozsah }}"
          sequence:
            - variables:
                zariadenie: "{{ repeat.item }}"
                udaje: >-
                  {% set dole = state_attr(repeat.item, 'target_temp_low') | float(najmenej) %}
                  {% set hore = state_attr(repeat.item, 'target_temp_high') | float(najviac) %}
                  {{ {'temperature': najmenej} if repeat.item in mimo.nizko
                     else {'temperature': najviac} if repeat.item in mimo.vysoko
                     else {'target_temp_low': [najmenej, [najviac, dole] | min] | max,
                           'target_temp_high': [najmenej, [najviac, hore] | min] | max} }}
            [[ povel("teploty", "climate.set_temperature", "udaje") | trim | indent(12) ]]
      # Upozornenie až po poveloch, aby ich jeho chyba nezastavila.
      - action: persistent_notification.create
        continue_on_error: true
        data:
          notification_id: redimo_domov_poistka_teploty
          title: "Poistka teploty"
          message: >-
            Cieľová teplota ({{ mimo.mena | join(', ') }}) bola mimo hraníc {{ najmenej }} až {{ najviac }} °C,
            preto ju vraciam na najbližšiu z nich.
[% if mraz %]
  # Ochrana pred zamrznutím. Prepínač zámerne nemá: hlas ani AI ju vypnúť nesmú a po reštarte je vždy zapnutá.
  - id: redimo_domov_poistka_mrazu
    alias: "Redimo Domov: ochrana pred zamrznutím"
    description: "Keď je v miestnosti menej než [[ teplota_mrazu ]] °C a kúrenie nekúri, zapne ho na [[ ciel_mrazu ]] °C."
    initial_state: true
    mode: parallel
    max: 200
    triggers:
      - trigger: time_pattern
        id: kontrola
        minutes: "/5"
      # Každý termostat má vlastný beh, aby pomalý alebo mlčiaci nezdržal ostatné.
      - trigger: event
        id: povel
        event_type: redimo_domov_mraz_povel
    variables:
      mraz: [[ teplota_mrazu ]]
      ciel: [[ ciel_mrazu ]]
      najviac: [[ najviac ]]
      kotly: [[ kotly | y ]]
      ohrev: [[ ohrev | y ]]
    actions:
      - choose:
          - conditions: "{{ trigger.id == 'povel' }}"
            sequence:
              - variables:
                  zariadenie: "{{ trigger.event.data.entity_id }}"
                  cas: "{{ trigger.event.data.cas }}"
                  # Udalosť vie poslať aj aplikácia v telefóne. Preto z nej platí len to, ktoré zariadenie posúdiť znova.
                  posudok: >-
                    [[ mraz_pamat() | trim | indent(20) ]]
                    {% set s = states[zariadenie] %}
                    {% set ns = namespace(posli=false, rezim='') %}
                    {% if s is not none and s.domain == 'climate' and [[ mraz_izbove() | trim | indent(23) ]] %}
                    [[ mraz_posudok() | trim | indent(20) ]]
                    {% set ns.posli = posli %}
                    {% set ns.rezim = rezim %}
                    {% endif %}
                    {{ {'posli': ns.posli, 'rezim': ns.rezim} }}
                  rezim: "{{ posudok.rezim }}"
              - condition: template
                value_template: "{{ posudok.posli }}"
              - if: "{{ rezim != '' }}"
                then:
                  [[ povel("mrazu", "climate.set_hvac_mode", "{'hvac_mode': rezim}", "zariadenie ~ ' rezim'")
                     | trim | indent(18) ]]
                  # Teplota má prísť k zapnutému termostatu. Keď sa nezapne, dostane ju aj tak.
                  - wait_template: "{{ is_state(zariadenie, rezim) }}"
                    timeout: 10
                    continue_on_timeout: true
              # Režim beží na pozadí, jeho chyba sem nesiahne. Teplota sa ráta až teraz, niektorý termostat ju ukáže, až keď kúri.
              # Zariadenie, ktorému sa nedá nastaviť tak nízko, dostane svoje najnižšie nastavenie.
              - variables:
                  udaje: >-
                    {% set a = states[zariadenie].attributes %}
                    {% set hore = a.max_temp if a.max_temp is number else najviac %}
                    {% set teplota = [hore, [ciel, a.min_temp if a.min_temp is number else ciel] | max] | min %}
                    {% set stav = rezim or states(zariadenie) %}
                    {% if 'target_temp_low' in a and ('temperature' not in a or stav == 'heat_cool'
                       or (a.target_temp_low is number and (a.temperature is not number
                           or (stav == 'auto' and a.target_temp_low < a.temperature)))) %}
                    {% set strop = a.target_temp_high if a.target_temp_high is number else najviac %}
                    {{ {'target_temp_low': teplota, 'target_temp_high': [hore, [strop, teplota] | max] | min} }}
                    {% else %}{{ {'temperature': teplota} if 'temperature' in a else {} }}
                    {% endif %}
              - if: "{{ udaje | length > 0 }}"
                then:
                  [[ povel("mrazu", "climate.set_temperature", "udaje", "zariadenie") | trim | indent(18) ]]
        default:
          [[ zrus_visiace("mrazu") | trim | indent(10) ]]
          - variables:
              # Teplota staršia než deň je neznáma. Niektorá hlavica ukazuje „off“, hoci len drží najnižšiu teplotu,
              # preto sa zasiahne aj vtedy, keď je pod hranicou cieľ.
              plan: >-
                [[ mraz_pamat() | trim | indent(16) ]]
                {% set videne = state_attr('sensor.redimo_domov_mraz', 'spravy') or {} %}
                {% set smie_spravu = pamata or (now().hour in [8, 14, 20] and now().minute < 5) %}
                {% set ns = namespace(povely=[], kuri=[], zapnut=[], marne=[], nevie=[], ticho=[], stoji=[], vety=[], kluce=[],
                    spravy=[]) %}
                {% for s in states.climate if [[ mraz_izbove() | trim | indent(19) ]] %}
                [[ mraz_posudok() | trim | indent(16) ]]
                {% set kde = area_id(s.entity_id) or s.entity_id %}
                {% set meno = area_name(s.entity_id) or s.name %}
                {% if mlci %}
                {% if vie %}{% set ns.ticho = ns.ticho + [(kde, meno, s.name)] %}{% endif %}
                {% elif s.state not in ['unavailable', 'unknown'] %}
                {% if vie and (now() - s.last_updated).total_seconds() > 604800 %}
                {% set ns.stoji = ns.stoji + [(kde, meno, s.name)] %}
                {% endif %}
                {% if not nekuri and not nizky %}
                {% set ns.kuri = ns.kuri + [kde] %}
                {% if t is number and -30 <= t < mraz %}{% set ns.marne = ns.marne + [(kde, meno, t)] %}{% endif %}
                {% endif %}
                {% if zapni %}{% set ns.zapnut = ns.zapnut + [(kde, meno, t)] %}
                {% elif mrzne %}{% set ns.nevie = ns.nevie + [(kde, meno, t)] %}{% endif %}
                {% if posli %}{% set ns.povely = ns.povely + [s.entity_id] %}{% endif %}
                {% endif %}
                {% endfor %}
                {% for kde, meno, t in ns.zapnut %}
                {% set kluc = 'mraz ' ~ kde %}
                {% if kluc not in ns.kluce and teraz - videne.get(kluc, 0) >= 86400 %}
                {% set ns.kluce = ns.kluce + [kluc] %}
                {% set stupne = (t | round(1) | string).replace('.0', '').replace('.', ',') %}
                {% set ns.vety = ns.vety + [meno ~ ': nameraných ' ~ stupne ~ ' °C. Posielam kúreniu povel kúriť na ' ~ ciel ~ ' °C.'] %}
                {% endif %}
                {% endfor %}
                {% for kde, meno, t in ns.marne %}
                {% set kluc = 'mraz ' ~ kde %}
                {% if kluc not in ns.kluce and teraz - videne.get(kluc, 0) >= 86400 %}
                {% set ns.kluce = ns.kluce + [kluc] %}
                {% set stupne = (t | round(1) | string).replace('.0', '').replace('.', ',') %}
                {% set ns.vety = ns.vety + [meno ~ ': nameraných ' ~ stupne ~ ' °C, hoci kúrenie je zapnuté. Treba skontrolovať kotol a hlavicu.'] %}
                {% endif %}
                {% endfor %}
                {% for kde, meno, t in ns.nevie if kde not in ns.kuri %}
                {% set kluc = 'mraz ' ~ kde %}
                {% if kluc not in ns.kluce and teraz - videne.get(kluc, 0) >= 86400 %}
                {% set ns.kluce = ns.kluce + [kluc] %}
                {% set stupne = (t | round(1) | string).replace('.0', '').replace('.', ',') %}
                {% set ns.vety = ns.vety + [meno ~ ': nameraných ' ~ stupne ~ ' °C a nemám tu kúrenie, ktoré by sa dalo zapnúť. Treba to skontrolovať.'] %}
                {% endif %}
                {% endfor %}
                {% for kde, meno, hlavica in ns.ticho %}
                {% set kluc = 'ticho ' ~ kde %}
                {% if kluc not in ns.kluce and teraz - videne.get(kluc, 0) >= 604800 %}
                {% set ns.kluce = ns.kluce + [kluc] %}
                {% set ns.vety = ns.vety + [meno ~ ': hlavica „' ~ hlavica ~ '“ sa vyše dňa neozvala, preto cez ňu ochrana pred zamrznutím nefunguje. Treba skontrolovať batériu a spojenie.'] %}
                {% endif %}
                {% endfor %}
                {% for kde, meno, hlavica in ns.stoji %}
                {% set kluc = 'ticho ' ~ kde %}
                {% if kluc not in ns.kluce and teraz - videne.get(kluc, 0) >= 604800 %}
                {% set ns.kluce = ns.kluce + [kluc] %}
                {% set ns.vety = ns.vety + [meno ~ ': hlavica „' ~ hlavica ~ '“ už týždeň hlási tú istú teplotu, údaj môže byť starý. Treba skontrolovať batériu a spojenie.'] %}
                {% endif %}
                {% endfor %}
                {% for kluc in ns.kluce %}{% set ns.spravy = ns.spravy + [(kluc, teraz)] %}{% endfor %}
                {% set koniec = ['Ochrana sa vypína v profile domácnosti (citlive.teplota.mraz).'] %}
                {{ {'povely': ns.povely, 'cas': teraz, 'spravy': dict(ns.spravy),
                    'sprava': (ns.vety + koniec) | join(' ') if ns.vety and smie_spravu else '',
                    'chyba': (['sensor.redimo_domov_mraz'] if not pamata else [])
                        + (['[[ skript("mrazu") ]]'] if states('[[ skript("mrazu") ]]') not in ['on', 'off'] else [])} }}
          - repeat:
              for_each: "{{ plan.povely }}"
              sequence:
                - event: redimo_domov_mraz_povel
                  event_data:
                    entity_id: "{{ repeat.item }}"
                    cas: "{{ plan.cas }}"
          # Upozornenia až po poveloch, aby ich chyba nezastavila kúrenie.
          - if: "{{ plan.chyba | count > 0 }}"
            then:
              - action: persistent_notification.create
                continue_on_error: true
                data:
                  notification_id: redimo_domov_mraz_pamat
                  title: "Ochrana pred zamrznutím"
                  message: >-
                    Chýba entita {{ plan.chyba | join(' a ') }}, niekto ju asi premenoval. Ochrana zatiaľ funguje núdzovo.
                    Vráťte jej v nastavení entity pôvodné meno.
          - if: "{{ plan.sprava != '' }}"
            then:
              - variables:
                  mam_napis: "{{ states('script.redimo_domov_napis') in ['on', 'off'] }}"
                  zaciatok: "{{ now().timestamp() }}"
              - if: "{{ mam_napis }}"
                then:
                  - action: script.turn_on
                    continue_on_error: true
                    target:
                      entity_id: script.redimo_domov_napis
                    data:
                      variables:
                        text: "{{ plan.sprava }}"
              - variables:
                  odislo: "{{ as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) >= zaciatok }}"
              - if: "{{ not odislo }}"
                then:
                  - action: persistent_notification.create
                    continue_on_error: true
                    data:
                      notification_id: "redimo_domov_{{ plan.spravy | list | join(' ') | slugify }}"
                      title: "Ochrana pred zamrznutím"
                      message: "{{ plan.sprava }}"
              # Za ohlásené platí, až keď správa naozaj odišla. Inak sa o päť minút skúsi znova.
              - if: "{{ odislo or not mam_napis }}"
                then:
                  - event: redimo_domov_mraz_zapis
                    event_data:
                      spravy: "{{ plan.spravy }}"

# Kedy prijal ktorý termostat režim a teplotu a o ktorej miestnosti už bola správa. Prežije reštart.
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_mraz_zapis
    sensor:
      - name: "Redimo Domov mraz"
        unique_id: redimo_domov_mraz
        icon: mdi:snowflake-alert
        state: "{{ now().isoformat() }}"
        attributes:
          povely: >-
            {{ dict((this.attributes.get('povely') or {}).items() | list
               + (trigger.event.data.get('povely') or {}).items() | list) }}
          spravy: >-
            {{ dict((this.attributes.get('spravy') or {}).items() | list
               + (trigger.event.data.get('spravy') or {}).items() | list) }}
[% endif %]
