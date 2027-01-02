[# Želania pre agenta domácnosti a počet jeho návrhov. Želanie sa len zapíše, agenta spúšťa človek. Zoznam úloh založí krok
   10-agenti, počet návrhov zapisuje stroj mozog (kardea_navrhy.py). #]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[% set povedzte = ("Povedzte" if vykanie else "Povedz") | safe %]
[% set spustite = ("spustíte" if vykanie else "spustíš") | safe %]
[% set pozrite = ("Pozrite" if vykanie else "Pozri") | safe %]
[% set ZOZNAM = "todo.redimo_domov_agenti_zelania" %]
[% set PRIKLAD = (povedzte ~ " napríklad: povedz agentovi, nech sa svetlo na chodbe zhasína skôr.") | safe %]
[% set NEOZYVA = ((povedzte ~ " to tomu, kto dom spravuje, nech skontroluje krok 10-agenti.")) | safe %]
[% macro nacitaj() %]
- action: todo.get_items
  continue_on_error: true
  target:
    entity_id: [[ ZOZNAM ]]
  data:
    status: [needs_action]
  response_variable: uloha
- variables:
    zapisane: >-
      {{ ((uloha.get('[[ ZOZNAM ]]') or {}).get('items') or []) | map(attribute='summary') | list
         if uloha is defined and uloha is mapping else [] }}
[%- endmacro %]
# Modul agenti, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_number:
  redimo_domov_agenti_navrhy:
    name: "Návrhy agenta, ktoré čakajú"
    icon: mdi:robot-outline
    min: 0
    max: 99
    step: 1
    mode: box

script:
  redimo_domov_agenti_zapis:
    alias: "Zapíš želanie pre agenta"
    description: >-
      Zapíše, čo chce človek v domácnosti zlepšiť alebo zmeniť, do zoznamu pre agenta domácnosti. Použi ho, len keď o to človek
      výslovne požiadal, napríklad „povedz agentovi“. Nič sa hneď nezmení, agenta spúšťa človek. Vráti vetu, tú povedz.
    icon: mdi:robot-happy-outline
    mode: queued
    max: 5
    fields:
      text:
        name: "Želanie"
        description: "Celé želanie po slovensky, presne to, čo človek povedal, bez oslovenia agenta."
        required: true
        example: "nech sa svetlo na chodbe zhasína skôr"
        selector:
          text:
    variables:
      zelanie: "{{ text | default('', true) | string | trim }}"
    sequence:
      - if: >-
          {{ zelanie | string | length > 800
             or zelanie | string | slugify | replace('_', ' ') | regex_search([[ ochrana ]])
             or zelanie | string | slugify | replace('_', ' ') | regex_search('(^| )(kod|trezor|kombinaci)')
             or zelanie | string | regex_search([[ nahodne ]])
             or ('alarm' in zelanie | string | lower and zelanie | string | regex_replace('[^0-9]', '') | length >= 3)
             or zelanie | string | regex_replace('[^0-9]', '') | length >= 9 }}
        then:
          - variables:
              vysledok:
                ok: false
                veta: "Nič som nezapísala. Skúste želanie do 800 znakov bez hesla, kódu či osobného čísla."
          - stop: "Želanie sa nedá uložiť."
            response_variable: vysledok
      - if: "{{ zelanie | string == '' }}"
        then:
          - variables:
              vysledok:
                ok: false
                veta: >-
                  Nerozumela som, čo mám agentovi zapísať. [[ PRIKLAD ]]
          - stop: "Nedá sa."
            response_variable: vysledok
      [[ nacitaj() | trim | indent(6) ]]
      - variables:
          uz_je: "{{ zelanie | string | lower in zapisane | map('lower') | list }}"
      - if: "{{ not uz_je }}"
        then:
          - action: todo.add_item
            continue_on_error: true
            target:
              entity_id: [[ ZOZNAM ]]
            data:
              item: "{{ zelanie }}"
              description: >-
                {{ now().day }}. {{ now().month }}. {{ now().year }}{{ ' Z-' ~ znacka if znacka | default('') | regex_match('^[a-f0-9]{20}$') else '' }}
      [[ nacitaj() | trim | indent(6) ]]
      - variables:
          vysledok:
            nove: "{{ not uz_je and zelanie | string | lower in zapisane | map('lower') | list }}"
            ok: "{{ zelanie | string | lower in zapisane | map('lower') | list }}"
            veta: >-
              {%- if zelanie | string | lower not in zapisane | map('lower') | list -%}
              Zoznam pre agenta sa mi neozýva, nič som nezapísala. [[ NEOZYVA ]]
              {%- elif uz_je -%}To už mám pre agenta zapísané.
              {%- else -%}Zapísala som pre agenta: {{ zelanie }}. Keď ho [[ spustite ]], nájde to.
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_agenti_zelania:
    alias: "Čo má urobiť agent"
    description: "Vráti vetu o tom, čo si ľudia od agenta domácnosti želajú. Použi, len keď sa na to človek pýta."
    icon: mdi:clipboard-text-outline
    mode: queued
    max: 5
    sequence:
      [[ nacitaj() | trim | indent(6) ]]
      - variables:
          vysledok:
            pocet: "{{ zapisane | length }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import pocet_slovom -%}
              {%- if uloha is not defined -%}Zoznam pre agenta sa mi neozýva. [[ NEOZYVA ]]
              {%- elif not zapisane -%}Agent nemá zapísané nič. [[ PRIKLAD ]]
              {%- else -%}Agent má zapísané {{ pocet_slovom(zapisane | length, 'želanie', 'želania', 'želaní', 's') }}
              {{- ': ' if zapisane | length <= 5 else '. Posledné sú: ' }}{{ zapisane[-5:] | join('; ') }}.
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

intent_script:
  RedimoDomovAgentiZelanie:
    action:
      - action: script.redimo_domov_agenti_zapis
        data:
          text: "{{ co }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Nič som nezapísala.' }}"
  RedimoDomovAgentiZoznam:
    action:
      - action: script.redimo_domov_agenti_zelania
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Zoznam pre agenta sa mi neozýva.' }}"
  RedimoDomovAgentiNavrhy:
    speech:
      text: >-
        {%- from 'redimo_domov.jinja' import pocet_slovom -%}
        {%- set n = states('input_number.redimo_domov_agenti_navrhy') | int(0) -%}
        {%- if n == 0 -%}Žiadny návrh na rozhodnutie nečaká.
        {%- else -%}
        {{ 'Čakajú' if 2 <= n <= 4 else 'Čaká' }} {{ pocet_slovom(n, 'návrh', 'návrhy', 'návrhov', 'm') }} od agenta.
        {{- ' ' }}[[ pozrite ]] si {{ 'ho' if n == 1 else 'ich' }} na počítači, kde beží domácnosť, príkazom bin domov navrhy.
        {%- endif -%}
