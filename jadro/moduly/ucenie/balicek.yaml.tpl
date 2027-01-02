# Do stavov patrí iba počet viet.
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_ucenie_zapis
    sensor:
      - name: "Redimo Domov učenie"
        unique_id: redimo_domov_ucenie
        icon: mdi:school-outline
        state: "{{ trigger.event.data.get('cakaju', 0) | int(0) }}"

intent_script:
  RedimoDomovUcenieKolko:
    speech:
      text: >-
        {%- from 'redimo_domov.jinja' import pocet_slovom -%}
        {%- set stav = states('sensor.redimo_domov_ucenie') -%}
        {%- set n = stav | int(0) -%}
        {%- if stav in ['unknown', 'unavailable'] -%}Zoznam viet, ktorým som nerozumela, sa mi neozýva.
        {%- elif n == 0 -%}Zatiaľ nemám zapísanú žiadnu vetu, ktorej by som nerozumela.
        {%- else -%}Vety, ktorým som nerozumela, mám zapísané: {{ pocet_slovom(n, 'veta', 'vety', 'viet', 'z') }}.
        {{- ' ' }}Naučiť ma ich môže správca na stránke Domov, v Nastaveniach, v časti Učenie z viet.
        {%- endif -%}
