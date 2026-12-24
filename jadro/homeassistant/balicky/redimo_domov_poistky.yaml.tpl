# Poistky kúrenia Redimo Domov. Súbor vzniká z profilu domácnosti (citlive.teplota), ručné zmeny sa prepíšu.
# Prvá drží cieľovú teplotu v hraniciach, druhá chráni pred zamrznutím (vypne ju len citlive.teplota.mraz v profile).
# Platí pre každú zmenu: hlas, AI, aplikáciu aj koliesko na termostate.
# Strážia len izbové kúrenie: zariadenie, ktorému sa dá nastaviť najviac [[ strop_od ]] až [[ strop_do ]] °C. Kotla, bojlera,
# sauny ani chladničky sa nikdy nedotknú. Rovnakú podmienku má izbove_kurenie() v kardea_domacnost.py.
# Termostat, ktorý zapína kotol, izbové kúrenie nie je, hoci má rovnaký strop: vynechá sa podľa roly kurenie.kotol
# a podľa mena kotla, bojlera alebo sauny (rovnaký vzor ako OHREV v triedenie.py, kotolňa je miestnosť).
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
      - action: persistent_notification.create
        continue_on_error: true
        data:
          notification_id: redimo_domov_poistka_teploty
          title: "Poistka teploty"
          message: >-
            Cieľová teplota ({{ mimo.mena | join(', ') }}) bola mimo hraníc {{ najmenej }} až {{ najviac }} °C,
            preto ju vraciam na najbližšiu z nich.
      # Naraz, aby pomalý termostat nezdržal ostatné.
      - parallel:
          - if: "{{ mimo.vysoko | count > 0 }}"
            then:
              - action: climate.set_temperature
                continue_on_error: true
                target:
                  entity_id: "{{ mimo.vysoko }}"
                data:
                  temperature: [[ najviac ]]
          - if: "{{ mimo.nizko | count > 0 }}"
            then:
              - action: climate.set_temperature
                continue_on_error: true
                target:
                  entity_id: "{{ mimo.nizko }}"
                data:
                  temperature: [[ najmenej ]]
          - repeat:
              for_each: "{{ mimo.rozsah }}"
              sequence:
                - action: climate.set_temperature
                  continue_on_error: true
                  target:
                    entity_id: "{{ repeat.item }}"
                  data:
                    target_temp_low: "{{ [najmenej, [najviac, state_attr(repeat.item, 'target_temp_low')] | min] | max }}"
                    target_temp_high: "{{ [najmenej, [najviac, state_attr(repeat.item, 'target_temp_high')] | min] | max }}"
[% if mraz %]
  # Ochrana pred zamrznutím. Prepínač zámerne nemá: hlas ani AI ju vypnúť nesmú a po reštarte je vždy zapnutá.
  - id: redimo_domov_poistka_mrazu
    alias: "Redimo Domov: ochrana pred zamrznutím"
    description: "Keď je v miestnosti menej než [[ teplota_mrazu ]] °C a kúrenie nekúri, zapne ho na [[ ciel_mrazu ]] °C."
    initial_state: true
    mode: parallel
    max: 50
    triggers:
      - trigger: time_pattern
        id: kontrola
        minutes: "/5"
      # Každý termostat dostane povel vo vlastnom behu, aby pomalý alebo mlčiaci nezdržal ostatné.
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
                  rezim: "{{ trigger.event.data.rezim }}"
              - if: "{{ rezim != '' }}"
                then:
                  - action: climate.set_hvac_mode
                    continue_on_error: true
                    target:
                      entity_id: "{{ zariadenie }}"
                    data:
                      hvac_mode: "{{ rezim }}"
              # Zariadenie, ktorému sa nedá nastaviť tak nízko, dostane svoje najnižšie nastavenie.
              - variables:
                  teplota: >-
                    {% set a = states[zariadenie].attributes %}
                    {{ [a.max_temp, [ciel, a.min_temp | default(ciel, true)] | max] | min }}
                  rozsah: >-
                    {% set a = states[zariadenie].attributes %}
                    {{ 'target_temp_low' in a and ('temperature' not in a
                       or (rezim or states(zariadenie)) == 'heat_cool'
                       or (a.target_temp_low is number and (a.temperature is not number
                           or ((rezim or states(zariadenie)) == 'auto' and a.target_temp_low < a.temperature)))) }}
              - if: "{{ rozsah }}"
                then:
                  - action: climate.set_temperature
                    continue_on_error: true
                    target:
                      entity_id: "{{ zariadenie }}"
                    data:
                      target_temp_low: "{{ teplota }}"
                      target_temp_high: >-
                        {% set a = states[zariadenie].attributes %}
                        {% set hore = a.target_temp_high if a.target_temp_high is number else najviac %}
                        {{ [a.max_temp, [hore, teplota] | max] | min }}
                else:
                  - if: "{{ 'temperature' in states[zariadenie].attributes }}"
                    then:
                      - action: climate.set_temperature
                        continue_on_error: true
                        target:
                          entity_id: "{{ zariadenie }}"
                        data:
                          temperature: "{{ teplota }}"
        default:
          - variables:
              # Teplota staršia než deň je neznáma. Niektorá hlavica ukazuje „off“, hoci len drží najnižšiu teplotu,
              # preto sa zasiahne aj vtedy, keď je pod hranicou cieľ.
              plan: >-
                {% set pamat = state_attr('sensor.redimo_domov_mraz', 'povely') or {} %}
                {% set videne = state_attr('sensor.redimo_domov_mraz', 'spravy') or {} %}
                {% set teraz = now().timestamp() | int %}
                {# Bez pamäte sa odstupy držia podľa hodín: povel dvakrát za hodinu, správa trikrát za deň. #}
                {% set pamata = states['sensor.redimo_domov_mraz'] is not none and states('sensor.redimo_domov_mraz') != 'unavailable' %}
                {% set smie_povel = pamata or now().minute % 30 < 5 %}
                {% set smie_spravu = pamata or (now().hour in [8, 14, 20] and now().minute < 5) %}
                {% set ns = namespace(povely=[], casy=[], kuri=[], zapnut=[], marne=[], nevie=[], ticho=[], stoji=[], vety=[], kluce=[], spravy=[]) %}
                {% for s in states.climate if s.entity_id not in kotly
                   and not ((s.name | slugify) ~ ' ' ~ s.object_id) | replace('_', ' ') | regex_search(ohrev) %}
                {% set a = s.attributes %}
                {% if a.temperature_unit == '°C' and a.max_temp is number and [[ strop_od ]] <= a.max_temp <= [[ strop_do ]] %}
                {% set vie = ['heat', 'auto', 'heat_cool'] | select('in', a.hvac_modes | default([], true)) | list %}
                {% set kde = area_id(s.entity_id) or s.entity_id %}
                {% set meno = area_name(s.entity_id) or s.name %}
                {% if (now() - s.last_reported).total_seconds() > 86400 %}
                {% if vie %}{% set ns.ticho = ns.ticho + [(kde, meno, s.name)] %}{% endif %}
                {% elif s.state not in ['unavailable', 'unknown'] %}
                {% if vie and (now() - s.last_updated).total_seconds() > 604800 %}
                {% set ns.stoji = ns.stoji + [(kde, meno, s.name)] %}
                {% endif %}
                {% set t = a.current_temperature %}
                {% set nekuri = s.state in ['off', 'cool', 'dry', 'fan_only'] %}
                {# V režime „auto“ nevieme, ktorá teplota platí, preto rozhoduje nižšia. #}
                {% set rozsah = a.target_temp_low is number and (s.state == 'heat_cool' or a.temperature is not number
                   or (s.state == 'auto' and a.target_temp_low < a.temperature)) %}
                {% set cielova = a.target_temp_low if rozsah else a.temperature %}
                {% set nizky = cielova is number and cielova < mraz %}
                {% if not nekuri and not nizky %}
                {% set ns.kuri = ns.kuri + [kde] %}
                {% if t is number and -30 <= t < mraz %}{% set ns.marne = ns.marne + [(kde, meno, t)] %}{% endif %}
                {% endif %}
                {% if t is number and -30 <= t <= 60 and t < mraz and (nekuri or nizky) %}
                {% if nekuri and not vie %}
                {% set ns.nevie = ns.nevie + [(kde, meno, t)] %}
                {% else %}
                {% set ns.zapnut = ns.zapnut + [(kde, meno, t)] %}
                {% if smie_povel and teraz - pamat.get(s.entity_id, 0) >= 1800 %}
                {% set ns.povely = ns.povely + [{'entity_id': s.entity_id, 'rezim': vie[0] if nekuri else ''}] %}
                {% set ns.casy = ns.casy + [(s.entity_id, teraz)] %}
                {% endif %}
                {% endif %}
                {% endif %}
                {% endif %}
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
                {{ {'povely': ns.povely, 'casy': dict(ns.casy), 'spravy': dict(ns.spravy),
                    'sprava': (ns.vety + koniec) | join(' ') if ns.vety and smie_spravu else '',
                    'pamata': pamata} }}
          - if: "{{ not plan.pamata }}"
            then:
              - action: persistent_notification.create
                continue_on_error: true
                data:
                  notification_id: redimo_domov_mraz_pamat
                  title: "Ochrana pred zamrznutím"
                  message: >-
                    Chýba entita sensor.redimo_domov_mraz, niekto ju asi premenoval. Ochrana zatiaľ funguje núdzovo.
                    Vráťte jej v nastavení entity pôvodné meno.
          # Najprv si zapamätá, čo urobí, aby sa to o päť minút neopakovalo.
          - if: "{{ plan.povely | count > 0 or plan.sprava != '' }}"
            then:
              - event: redimo_domov_mraz_zapis
                event_data:
                  povely: "{{ plan.casy }}"
                  spravy: "{{ plan.spravy }}"
          - repeat:
              for_each: "{{ plan.povely }}"
              sequence:
                - event: redimo_domov_mraz_povel
                  event_data:
                    entity_id: "{{ repeat.item.entity_id }}"
                    rezim: "{{ repeat.item.rezim }}"
          - if: "{{ plan.sprava != '' }}"
            then:
              - if: "{{ states('script.redimo_domov_napis') in ['on', 'off'] }}"
                then:
                  - action: script.redimo_domov_napis
                    continue_on_error: true
                    data:
                      text: "{{ plan.sprava }}"
                else:
                  - action: persistent_notification.create
                    continue_on_error: true
                    data:
                      notification_id: "redimo_domov_{{ plan.spravy | list | join(' ') | slugify }}"
                      title: "Ochrana pred zamrznutím"
                      message: "{{ plan.sprava }}"

# Kedy dostal ktorý termostat povel a o ktorej miestnosti už bola správa. Prežije reštart.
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
            {{ dict((this.attributes.get('povely') or {}).items() | list + trigger.event.data.povely.items() | list) }}
          spravy: >-
            {{ dict((this.attributes.get('spravy') or {}).items() | list + trigger.event.data.spravy.items() | list) }}
[% endif %]
