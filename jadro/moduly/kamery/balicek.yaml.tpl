[# Kamery. Roly: kamery.zoznam, kamery.nehlasit. Upozornenia a snímky o ľuďoch sú v tejto verzii vypnuté, modul o nich nič
   nezapisuje, neoznamuje ani neodpovedá. Snímače osôb z rolí kamery.osoba_<izba> a kamery.osoby nepoužíva, podľa profilu ich
   pred hlasom aj AI skrýva strážca.

   Čo si modul pamätá v sensor.redimo_domov_kamery_vypadok (prežije reštart), časy sú v sekundách:
     vypadok    kamera → odkedy nedáva obraz a kedy sme o tom písali
     prepisane  súbor → kedy ho prepísal prázdny obrázok #]
[% set kamery = roly("kamery.zoznam") | list %]
[% set hlasit = kamery | reject("in", roly("kamery.nehlasit")) | list %]
[# Snímky, ktoré mohli na disku ostať z predošlej verzie. #]
[% set ns = namespace(subory=[]) %]
[% for k in kamery %]
[% set _ = ns.subory.extend([k.split(".")[1] ~ "_osoba.jpg", k.split(".")[1] ~ "_ziadost.jpg"]) %]
[% endfor %]
[% set pamat = "sensor.redimo_domov_kamery_vypadok" %]
[% set vypnute = "Upozornenia a snímky z kamier sú v tejto verzii vypnuté." %]
[# Začala sa správa naozaj posielať? Skript, ktorý niekto premenoval alebo má priveľa behov, sa potichu nespustí. Premenná pred je
   čas tesne pred ňou. #]
[% macro odislo() %]
as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) >= pred
[%- endmacro %]
# Modul kamery, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
# Odpovedá Home Assistant sám sebe? Prázdny obrázok si číta z vlastnej adresy a keď sa to nepodarí, nepovie to.
rest_command:
  redimo_domov_kamery_dostupnost:
    url: [[ profil.url("ha", cesta="manifest.json") | y ]]
    method: get
    timeout: 10

template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_kamery_zapis
    sensor:
      - name: "Redimo Domov kamery výpadok"
        unique_id: redimo_domov_kamery_vypadok
        icon: mdi:cctv-off
        state: "{{ now().isoformat() }}"
        attributes:
[% for cast in ["vypadok", "prepisane"] %]
          [[ cast ]]: "{{ dict(this.attributes.get('[[ cast ]]') or {}, **(trigger.event.data.get('[[ cast ]]') or {})) }}"
[% endfor %]
  # Home Assistant nevie súbor zmazať. Stará snímka sa preto prepíše týmto obrázkom, je na ňom len znak Home Assistanta.
  - image:
      - name: "Redimo Domov kamery prázdny obrázok"
        unique_id: redimo_domov_kamery_prazdny_obrazok
        url: [[ profil.url("ha", cesta="static/icons/favicon-192x192.png") | y ]]

script:
  # Jediné miesto, ktoré mení súbory so snímkami. Rad zaručí, že jeden súbor nemenia dva behy naraz. Chyba má beh zastaviť, preto
  # tu nie je continue_on_error a skript sa spúšťa na pozadí. Či sa súbor podarilo prepísať, povie zápis prepisane.
  redimo_domov_kamery_prepis:
    alias: "Kamery: prepíš starú snímku"
    icon: mdi:image-remove
    mode: queued
    max: 30
    fields:
      subor:
        name: "Súbor"
        description: "Meno súboru v priečinku so snímkami. Bez neho skript nič neurobí."
        required: true
        selector: {text: }
    sequence:
      - if: "{{ subor == '' }}"
        then:
          - stop: "Nie je čo prepísať."
      - action: rest_command.redimo_domov_kamery_dostupnost
        response_variable: adresa
      - if: "{{ adresa.status != 200 or not has_value('image.redimo_domov_kamery_prazdny_obrazok') }}"
        then:
          - stop: "Prázdny obrázok sa nedá prečítať, v súbore by mohla ostať stará snímka."
      - action: image.snapshot
        target:
          entity_id: image.redimo_domov_kamery_prazdny_obrazok
        data:
          filename: "/media/redimo_domov/kamery/{{ subor }}"
      - event: redimo_domov_kamery_zapis
        event_data:
          prepisane: "{{ {subor: now().timestamp() | int} }}"

automation:
  - id: redimo_domov_kamery_vypadok
    alias: "Kamery: výpadok"
    description: "Raz napíše, že kamera viac než hodinu nedáva obraz. Ktorá to je, nepovie, správu môže dostať aj hosť."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/10"
    actions:
      - variables:
          p: >-
            {%- set teraz = now().timestamp() | int -%}
            {%- set v = namespace(zmeny=[], pocet=0) -%}
            {%- for e in [[ hlasit | y ]] -%}
            {%- set z = (state_attr('[[ pamat ]]', 'vypadok') or {}).get(e) or {'od': 0, 'pisane': 0} -%}
            {%- set nejde = states(e) in ['unavailable', 'unknown'] -%}
            {%- if nejde and not z.od -%}{%- set v.zmeny = v.zmeny + [(e, {'od': teraz, 'pisane': z.pisane})] -%}
            {%- elif z.od and not nejde -%}{%- set v.zmeny = v.zmeny + [(e, {'od': 0, 'pisane': z.pisane})] -%}
            {#- O kamere, ktorá vypadáva stále dokola, stačí jedna správa denne. -#}
            {%- elif nejde and teraz - z.od >= 3600 and z.pisane < z.od and teraz - z.pisane >= 86400 -%}
            {%- set v.zmeny = v.zmeny + [(e, {'od': z.od, 'pisane': teraz})] -%}
            {%- set v.pocet = v.pocet + 1 -%}
            {%- endif -%}
            {%- endfor -%}
            {{ {'zmeny': dict(v.zmeny), 'pocet': v.pocet} }}
      - condition: template
        value_template: "{{ p.zmeny | length > 0 }}"
      - variables:
          pred: "{{ now().timestamp() }}"
      - if: "{{ p.pocet > 0 }}"
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_napis
            data:
              variables:
                text: >-
                  {{ 'Jedna z kamier vyše hodiny nedáva obraz. Ktorá to je, uvidí správca v Home Assistante.' if p.pocet == 1
                     else 'Niektoré kamery vyše hodiny nedávajú obraz. Ktoré to sú, uvidí správca v Home Assistante.' }}
      # Správa, ktorá neodišla, sa o desať minút skúsi znova.
      - condition: template
        value_template: "{{ not p.pocet or [[ odislo() ]] }}"
      - event: redimo_domov_kamery_zapis
        event_data:
          vypadok: "{{ p.zmeny }}"

  - id: redimo_domov_kamery_upratanie
    alias: "Kamery: mazanie snímok"
    description: "Snímky, ktoré ostali na disku z predošlej verzie, prepíše prázdnym obrázkom. Nové snímky modul nerobí."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/30"
      - trigger: homeassistant
        event: start
      # Hneď po nasadení, nie až o pol hodiny.
      - trigger: event
        event_type: automation_reloaded
    actions:
      - repeat:
          for_each: >-
            {{ [[ ns.subory | y ]] | reject('in', state_attr('[[ pamat ]]', 'prepisane') or {}) | list }}
          sequence:
            # Každý súbor má vlastný beh. Súbor, ktorý sa prepísať nedá, tak nenechá starú snímku v ostatných.
            - action: script.turn_on
              continue_on_error: true
              target:
                entity_id: script.redimo_domov_kamery_prepis
              data:
                variables:
                  subor: "{{ repeat.item }}"

# Vety o ľuďoch pri dome a o snímkach dostane každý s rovnakou odpoveďou, aj správca. Bez nich by otázku dostala AI.
intent_script:
  RedimoDomovKameryKto:
    speech:
      text: [[ vypnute | y ]]
  RedimoDomovKameryPosli:
    speech:
      text: [[ vypnute | y ]]
