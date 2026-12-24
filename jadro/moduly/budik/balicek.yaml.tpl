[# Budík má každý reproduktor z roly budik.reproduktor. Patrí miestnosti, ktorá ho má v profile, inak sa miestnosť zistí
   až v Home Assistante z oblasti reproduktora.

   Čo sa pamätá pre každú miestnosť:
     cas, opakovanie   čo si človek nastavil
     najblizsie        kedy naozaj zazvoní; posúva sa až po zvonení, preto budík prežije reštart aj výpadok prúdu
     vynechat          deň, v ktorý sa nebudí
     zvoni             práve zvoní; vypnutím sa zvonenie skončí

   Hlasitosť a stíšenie spred budíka drží sensor.redimo_domov_budik_predtym, prežije reštart. Dvojica je [hlasitosť, stíšený]:
     videne            čo reproduktor naposledy hlásil, keď na ňom budík nehral; vypnutý prehrávač totiž nehlási nič
     povodne           pre každú miestnosť reproduktory, na ktorých budík hral, a čo sa na nich má vrátiť #]
[% set svetla = roly("budik.svetlo") %]
[% set vas = ("ťa" if profil.asistentka.oslovovanie == "tykanie" else "vás") | safe %]
[% set skontroluj = "skontroluj" if profil.asistentka.oslovovanie == "tykanie" else "skontrolujte" %]
[% set ns = namespace(izby={}, mena={}, oblasti={}, satelity={}, hovoria={}, ine=[]) %]
[% for m in profil.miestnosti %]
[% set _ = ns.oblasti.update({m.id: m.oblast_ha or ""}) %]
[% set _ = m.satelit and ns.satelity.update({m.id: m.satelit}) %]
[% set _ = ns.hovoria.update({m.id: [m.satelit, m.reproduktor] | select | list}) %]
[% set _ = m.hlasenia and m.reproduktor and m.reproduktor not in roly("budik.reproduktor") and ns.ine.append({"p": m.reproduktor, "izba": "", "m": m.id}) %]
[% endfor %]
[% for e in roly("budik.reproduktor") %]
[% set m = (profil.miestnosti | selectattr("reproduktor", "equalto", e) | list + [none])[0] %]
[% set id = m.id if m else "r_" ~ e.split(".")[1] %]
[% set _ = ns.izby.update({id: {"reproduktor": e, "miestnost": m.id if m else "", "oblast": (m.oblast_ha or "") if m else "",
                                "kde": m.kde if m else ""}}) %]
[% set _ = ns.mena.update({id: "Budík " ~ (m.kde if m else e.split(".")[1].replace("_", " "))}) %]
[% endfor %]
[% set prva = (ns.izby | list)[0] %]
[# Budík, ktorého sa povel týka: miestnosť, kde povel zaznel alebo ktorú človek povedal. Inak prázdny text. #]
[% macro izba_povelu() %]
{%- from 'redimo_domov.jinja' import miesto -%}
{%- set text = miestnost | default('', true) | string | trim -%}
{%- set m = miesto(text) | trim if text else '' -%}
{%- set ns = namespace(id='') -%}
{%- for id_, i in izby.items() if text -%}
{%- set oblast = i.oblast or area_id(i.reproduktor) -%}
{%- if not ns.id and ((m and i.miestnost == m) or (oblast and oblast in [text, oblasti.get(m)])) -%}{%- set ns.id = id_ -%}{%- endif -%}
{%- endfor -%}
{{ ns.id }}
[% endmacro %]
[# Kto povie „vypni budík“ vedľa v kuchyni, myslí ten, ktorý práve počuje. #]
[% macro izba_zvoniaca() %]
{%- set ns = namespace(zvonia=[]) -%}
{%- for id_ in izby if is_state('input_boolean.redimo_domov_budik_zvoni_' ~ id_, 'on') -%}{%- set ns.zvonia = ns.zvonia + [id_] -%}{%- endfor -%}
{{ tu if tu in ns.zvonia or (tu and not ns.zvonia) else (ns.zvonia + ['[[ prva ]]'])[0] }}
[% endmacro %]
[# Spoločné premenné: čo je nastavené pre budík izba. #]
[% macro nastavene() %]
opak: "{{ states('input_select.redimo_domov_budik_opakovanie_' ~ izba) }}"
zapnuty: "{{ opak in ['raz', 'pracovné dni', 'každý deň'] }}"
cas_budika: "{{ states('input_datetime.redimo_domov_budik_cas_' ~ izba) }}"
bez_dna: "{{ states('input_datetime.redimo_domov_budik_vynechat_' ~ izba) }}"
zvoni: "{{ is_state('input_boolean.redimo_domov_budik_zvoni_' ~ izba, 'on') }}"
najblizsie: "{{ states('input_datetime.redimo_domov_budik_najblizsie_' ~ izba) }}"
# Rovnaký okamih v sekundách. Čas, ktorý pri posune hodín nie je, zazvoní o hodinu neskôr. Čas, ktorý je na jeseň dvakrát
# a pri nastavení budíka už raz bol, znamená ten druhý.
zazvoni: >-
  {%- if najblizsie[4:5] == '-' -%}
  {%- set k = strptime(najblizsie, '%Y-%m-%d %H:%M:%S').replace(tzinfo=now().tzinfo) -%}
  {%- set prvy, druhy = k.timestamp(), k.replace(fold=1).timestamp() -%}
  {{ druhy if prvy < druhy and prvy <= states['input_datetime.redimo_domov_budik_najblizsie_' ~ izba].last_changed.timestamp() else prvy }}
  {%- else -%}0{%- endif -%}
[% endmacro %]
[# Zvoní budík izba? A má ešte zvoniť? #]
[% macro zije() %]is_state('input_boolean.redimo_domov_budik_zvoni_' ~ izba, 'on')[% endmacro %]
[% macro dalej() %][[ zije() ]] and now().timestamp() < koniec[% endmacro %]
[% macro uroven() %](cielova * 0.2 ** (1 - [1, (now().timestamp() - zaciatok) / nabeh] | min)) | round(3)[% endmacro %]
[# Reproduktory, na ktorých hral budík izba, a čo sa na nich má vrátiť. #]
[% macro povodne() %]((state_attr('sensor.redimo_domov_budik_predtym', 'povodne') or {}).get(izba) or {})[% endmacro %]
[# Má miestnosť práve čím hovoriť? Vstup je meno premennej. #]
[% macro ma_hlas(kam) %]([[ ns.hovoria | y ]].get([[ kam ]], []) | reject('is_state', 'unavailable') | reject('is_state', 'unknown') | list | length > 0)[% endmacro %]
[# Reproduktor, ktorý má práve zvoniť vlastným budíkom, sa nechá tak. Prepínač zvoni nestačí, budíky v tej istej minúte
   začínajú naraz. Vstup je premenná s jeho budíkom, prázdny text je reproduktor bez budíka. #]
[% macro ma_vlastny(sused) %]
([[ sused ]] != '' and not is_state('input_select.redimo_domov_budik_opakovanie_' ~ [[ sused ]], 'vypnutý')
 and states('input_datetime.redimo_domov_budik_najblizsie_' ~ [[ sused ]]) <= now().strftime('%Y-%m-%d %H:%M:%S'))
[%- endmacro %]
[# Najbližší čas budíka po okamihu od, bez dňa bez. Vstupy sú mená premenných. #]
[% macro dalsie(cas, opak, od, bez) %]
{%- set ns = namespace(dalsie='') -%}
{%- if [[ cas ]][2:3] == ':' -%}
{%- for i in range(10) -%}
{%- set d = today_at([[ cas ]]) + timedelta(days=i) -%}
{%- if not ns.dalsie and d.timestamp() > [[ od ]] | float and ([[ opak ]] != 'pracovné dni' or d.weekday() < 5)
    and d.strftime('%Y-%m-%d') != [[ bez ]] -%}
{%- set ns.dalsie = d.strftime('%Y-%m-%d %H:%M:%S') -%}
{%- endif -%}
{%- endfor -%}
{%- endif -%}
[% endmacro %]
[# „zajtra“ a „o pol siedmej ráno“ z textu 2026-01-15 06:30:00. Medzery okolo makra patria do vety, preto ich neodstraňuje. #]
[% macro den(text) %]
{% set k = strptime([[ text ]], '%Y-%m-%d %H:%M:%S') -%}
{%- set dni = (k.date() - now().date()).days -%}
{{- 'dnes' if dni == 0 else ('zajtra' if dni == 1 else
    ['v pondelok', 'v utorok', 'v stredu', 'vo štvrtok', 'v piatok', 'v sobotu', 'v nedeľu'][k.weekday()]) }}
[% endmacro %]
[% macro kedy(text) %]
[[ den(text) ]]
{{- ' ' ~ cas_slovom(k, 'o', true) }}
[% endmacro %]
[% macro pole_miestnost() %]
miestnost:
  name: "Miestnosť"
  description: [[ ("Ktorý budík: " ~ (ns.izby | list | join(", ")) ~ ". Bez hodnoty je to " ~ prva ~ ".") | y ]]
  example: "[[ prva ]]"
  selector:
    text:
[% endmacro %]
# Modul budik, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_number:
  redimo_domov_budik_hlasitost:
    name: "Hlasitosť budíka"
    icon: mdi:volume-high
    min: 5
    max: 100
    step: 5
    unit_of_measurement: "%"
    mode: slider
  redimo_domov_budik_trvanie:
    name: "Budík zvoní najviac"
    icon: mdi:timer-outline
    min: 1
    max: 30
    step: 1
    unit_of_measurement: min
    mode: box
[% if svetla %]
  redimo_domov_budik_svitanie:
    name: "Rozsvecovať pred budíkom"
    icon: mdi:weather-sunset-up
    min: 0
    max: 60
    step: 1
    unit_of_measurement: min
    mode: box
[% endif %]

input_text:
  redimo_domov_budik_stanica:
    name: "Adresa rádia na budenie"
    icon: mdi:radio
    max: 255

input_boolean:
  redimo_domov_budik_radio:
    name: "Budiť rádiom"
    icon: mdi:radio
[% for id in ns.izby %]
  # Po reštarte sa začína s vypnutým, zmeškané zvonenie spustí automatizácia podľa najbližšieho času.
  redimo_domov_budik_zvoni_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": práve zvoní") | y ]]
    icon: mdi:alarm-light
    initial: false
[% endfor %]

input_datetime:
[% for id in ns.izby %]
  redimo_domov_budik_cas_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": čas") | y ]]
    icon: mdi:alarm
    has_date: false
    has_time: true
  redimo_domov_budik_najblizsie_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": najbližšie zazvoní") | y ]]
    icon: mdi:alarm-check
    has_date: true
    has_time: true
  redimo_domov_budik_vynechat_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": vynechať deň") | y ]]
    icon: mdi:alarm-snooze
    has_date: true
    has_time: false
[% endfor %]

input_select:
[% for id in ns.izby %]
  redimo_domov_budik_opakovanie_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": opakovanie") | y ]]
    icon: mdi:calendar-refresh
    options: ["vypnutý", "raz", "pracovné dni", "každý deň"]
[% endfor %]

template:
  # videne aj povodne sa dopĺňajú po reproduktoroch. Prázdne povodne miestnosť vymaže.
  - triggers:
      - trigger: event
        event_type: redimo_domov_budik_predtym
    sensor:
      - name: "Redimo Domov budik predtym"
        unique_id: redimo_domov_budik_predtym
        icon: mdi:volume-medium
        state: "{{ now().isoformat() }}"
        attributes:
          videne: >-
            {{ dict((this.attributes.get('videne') or {}).items() | list + (trigger.event.data.get('videne') or {}).items() | list) }}
          povodne: >-
            {%- set doteraz = this.attributes.get('povodne') or {} -%}
            {%- set izba, nove = trigger.event.data.get('izba', ''), trigger.event.data.get('povodne') or {} -%}
            {%- set spolu = dict((doteraz.get(izba) or {}).items() | list + nove.items() | list) if nove else {} -%}
            {{ dict(doteraz.items() | list + [(izba, spolu)]) if izba else doteraz }}

script:
  redimo_domov_budik_nastav:
    alias: "Nastav budík"
    description: >-
      Nastaví budík na čas alebo o koľko minút má zazvoniť a vráti vetu, kedy zazvoní. Doterajší budík tej istej
      miestnosti nahradí.
    icon: mdi:alarm-plus
    mode: queued
    max: 5
    fields:
      cas:
        name: "Čas"
        description: "Čas v tvare HH:MM, 24 hodín, napríklad 06:30. Prázdne, keď je vyplnené Za koľko minút."
        example: "06:30"
        selector:
          text:
      minut:
        name: "Za koľko minút"
        description: "O koľko minút od teraz má zazvoniť, najviac 1440. Inak nevypĺňať."
        example: "20"
        selector:
          number:
            min: 1
            max: 1440
      opakovanie:
        name: "Opakovanie"
        description: "raz, pracovné dni alebo každý deň. Bez hodnoty je to raz."
        example: "raz"
        selector:
          text:
      den:
        name: "Deň"
        description: "dnes alebo zajtra. Bez hodnoty je to najbližší možný deň."
        example: "zajtra"
        selector:
          text:
[[ pole_miestnost() | indent(6, true) ]]
    # Z hlasu prídu ešte minuta (minúty za hodinou), cast_dna a nejasny: hodina ako „o šiestej“ môže byť ranná aj večerná.
    variables:
      izby: [[ ns.izby | y ]]
      oblasti: [[ ns.oblasti | y ]]
      tu: >-
        [[ izba_povelu() | trim | indent(8) ]]
      izba: "{{ tu or '[[ prva ]]' }}"
      kde_slovom: >-
        {%- from 'redimo_domov.jinja' import kde -%}
        {{ (izby[izba].kde or kde(area_id(izby[izba].reproduktor)))
           if izba != tu and (miestnost | default('', true) or izby | length > 1) else '' }}
      za: "{{ minut | default(0, true) | int(0) }}"
      novy_opak: >-
        {%- set o = opakovanie | default('raz', true) | string | trim | lower -%}
        {{ o if o in ['pracovné dni', 'každý deň'] and za == 0 else 'raz' }}
      # Po polnoci je „zajtra“ ešte ráno, ktoré príde po tejto noci.
      cielovy_den: >-
        {%- set d = den | default('', true) | string | trim | lower -%}
        {{ (now() + timedelta(days=1 if d == 'zajtra' and now().hour >= 5 else 0)).strftime('%Y-%m-%d') if d in ['dnes', 'zajtra'] else '' }}
      nove: >-
        {%- set text = cas | default('', true) | string | trim -%}
        {%- set c = text.split(':') -%}
        {%- set h = c[0] | int(-1) -%}
        {%- set m = (c[1] | int(-1) if c | length > 1 else 0) + minuta | default(0, true) | int(0) -%}
        {%- set pol = h % 12 -%}
        {%- set cast = cast_dna | default('', true) -%}
        {%- if not (nejasny | default(false) | bool(false)) or h < 1 or h > 12 -%}{%- set hodiny = [h] -%}
        {%- elif cast == 'rano' -%}{%- set hodiny = [pol] -%}
        {%- elif cast == 'vecer' -%}{%- set hodiny = [pol + 12] -%}
        {%- elif cast == 'noc' -%}{%- set hodiny = [pol if pol < 6 else pol + 12] -%}
        {%- elif novy_opak == 'raz' -%}{%- set hodiny = [pol, pol + 12] -%}
        {#- Opakovaný budík bez časti dňa je ranný, inak by „pracovné dni o šiestej“ povedané doobeda budili podvečer. -#}
        {%- else -%}{%- set hodiny = [h] -%}
        {%- endif -%}
        {%- set ns = namespace(d=none) -%}
        {%- if 0 < za <= 1440 -%}
        {{ (utcnow() + timedelta(minutes=za, seconds=30)).astimezone(now().tzinfo).strftime('%Y-%m-%d %H:%M:00') }}
        {%- elif text | regex_match('^[0-9]{1,2}(:[0-9]{2}){0,2}$') and 0 <= h < 24 and 0 <= m < 60 and za == 0 -%}
        {%- for i in range(10) -%}
        {%- for x in hodiny -%}
        {%- set d = today_at('%02d:%02d' % (x, m)) + timedelta(days=i) -%}
        {%- if d.timestamp() <= now().timestamp() < d.replace(fold=1).timestamp() -%}{%- set d = d.replace(fold=1) -%}{%- endif -%}
        {%- if d.timestamp() > now().timestamp() and (not cielovy_den or d.strftime('%Y-%m-%d') == cielovy_den)
            and (novy_opak != 'pracovné dni' or d.weekday() < 5) and (ns.d is none or d < ns.d) -%}
        {%- set ns.d = d -%}
        {%- endif -%}
        {%- endfor -%}
        {%- endfor -%}
        {{ ns.d.strftime('%Y-%m-%d %H:%M:%S') if ns.d is not none else '' }}
        {%- endif -%}
    sequence:
      - if: "{{ nove == '' }}"
        then:
          - variables:
              vysledok:
                ok: false
                veta: >-
                  {{ 'Ten čas už bol, budík som nemenila.' if cielovy_den else
                     'Nerozumela som, na kedy budík nastaviť. Nič som nemenila.' }}
          - stop: "Nie je jasné, na kedy."
            response_variable: vysledok
      # Keď v miestnosti práve zvoní, nový čas zvonenie ukončí.
      - if: "{{ is_state('input_boolean.redimo_domov_budik_zvoni_' ~ izba, 'on') }}"
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_budik_ukonci
            data:
              variables:
                izba: "{{ izba }}"
                ako: odklad
                nove: "{{ nove }}"
      - action: input_datetime.set_datetime
        target:
          entity_id: "input_datetime.redimo_domov_budik_vynechat_{{ izba }}"
        data:
          date: "2000-01-01"
      - action: input_datetime.set_datetime
        target:
          entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ izba }}"
        data:
          datetime: "{{ nove }}"
      - action: input_datetime.set_datetime
        target:
          entity_id: "input_datetime.redimo_domov_budik_cas_{{ izba }}"
        data:
          time: "{{ nove[11:] }}"
      - action: input_select.select_option
        target:
          entity_id: "input_select.redimo_domov_budik_opakovanie_{{ izba }}"
        data:
          option: "{{ novy_opak }}"
      # Potvrdí len to, čo je naozaj zapísané.
      - wait_template: >-
          {{ is_state('input_datetime.redimo_domov_budik_najblizsie_' ~ izba, nove)
             and is_state('input_select.redimo_domov_budik_opakovanie_' ~ izba, novy_opak) }}
        timeout: 3
        continue_on_timeout: true
      - variables:
          vysledok:
            ok: "{{ wait.completed }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import cas_slovom -%}
              {%- if not wait.completed -%}Budík sa mi nepodarilo nastaviť.
              {%- else -%}
              {%- if novy_opak == 'raz' -%}Dobre, zobudím [[ vas ]]{{ ' ' ~ kde_slovom if kde_slovom }} [[ kedy("nove") | trim | indent(14) ]].
              {%- else -%}Dobre, budík{{ ' ' ~ kde_slovom if kde_slovom }} je na {{ novy_opak }} {{ cas_slovom(nove[11:], 'o', true) }}. Prvý raz zazvoní [[ den("nove") | trim | indent(14) ]].
              {%- if is_state('input_boolean.redimo_domov_dovolenka', 'on') %} Kým je zapnutá dovolenka, nezvoní.{%- endif -%}
              {%- endif -%}
              {%- if states(izby[izba].reproduktor) in ['unavailable', 'unknown'] %} Reproduktor však teraz neodpovedá, [[ skontroluj ]] ho.{%- endif -%}
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_budik_zrus:
    alias: "Zruš budík"
    description: >-
      Zruší budík alebo vynechá jeden deň a vráti vetu, ako to dopadlo. Keď budík práve zvoní, len ho vypne.
    icon: mdi:alarm-off
    mode: queued
    max: 5
    fields:
      den:
        name: "Vynechať deň"
        description: "dnes alebo zajtra, keď sa má vynechať len jeden deň. Bez hodnoty sa budík zruší celý."
        example: "zajtra"
        selector:
          text:
[[ pole_miestnost() | indent(6, true) ]]
    variables:
      izby: [[ ns.izby | y ]]
      oblasti: [[ ns.oblasti | y ]]
      tu: >-
        [[ izba_povelu() | trim | indent(8) ]]
      slovo_dna: "{{ den | default('', true) | string | trim | lower }}"
      # „Dnes ma nebuď“ z izby bez budíka patrí tomu, ktorý práve počuť.
      izba: >-
        {%- if slovo_dna and (tu or slovo_dna != 'dnes') -%}{{ tu or '[[ prva ]]' }}
        {%- else -%}
        [[ izba_zvoniaca() | trim | indent(8) ]]
        {%- endif -%}
[[ nastavene() | indent(6, true) ]]
      vynechat: >-
        {{ (now() + timedelta(days=1 if slovo_dna == 'zajtra' and now().hour >= 5 else 0)).strftime('%Y-%m-%d')
           if slovo_dna in ['dnes', 'zajtra'] else '' }}
      teraz: "{{ now().timestamp() }}"
      dnesny: "{{ vynechat == now().strftime('%Y-%m-%d') }}"
      # Kedy zazvoní, keď sa ten deň vynechá. Jednorazový budík na iný deň ostáva, ako bol.
      po_vynechani: >-
        {%- if najblizsie[:10] != vynechat and not (zvoni and dnesny) -%}{{ najblizsie }}
        {%- else -%}
        [[ dalsie("cas_budika", "opak", "teraz", "vynechat") | trim | indent(8) ]]{{ ns.dalsie }}
        {%- endif -%}
    sequence:
      - choose:
          - conditions: "{{ zvoni and (vynechat == '' or (dnesny and opak == 'raz')) }}"
            sequence:
              - action: script.redimo_domov_budik_zastav
                data:
                  miestnost: "{{ izby[izba].oblast or area_id(izby[izba].reproduktor) or '' }}"
                response_variable: vysledok
              - stop: "Zvonenie je vypnuté."
                response_variable: vysledok
          - conditions: "{{ not zapnuty }}"
            sequence:
              - variables:
                  vysledok: {ok: true, veta: "Budík nie je nastavený."}
              - stop: "Niet čo rušiť."
                response_variable: vysledok
          - conditions: "{{ vynechat != '' and not (opak == 'raz' and najblizsie[:10] == vynechat) }}"
            sequence:
              - if: "{{ opak != 'raz' }}"
                then:
                  - action: input_datetime.set_datetime
                    target:
                      entity_id: "input_datetime.redimo_domov_budik_vynechat_{{ izba }}"
                    data:
                      date: "{{ vynechat }}"
                  - action: input_datetime.set_datetime
                    target:
                      entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ izba }}"
                    data:
                      datetime: "{{ po_vynechani }}"
              - if: "{{ zvoni and dnesny }}"
                then:
                  - action: script.turn_on
                    target:
                      entity_id: script.redimo_domov_budik_ukonci
                    data:
                      variables:
                        izba: "{{ izba }}"
                        ako: clovek
                        nove: "{{ po_vynechani }}"
              - wait_template: >-
                  {{ is_state('input_datetime.redimo_domov_budik_najblizsie_' ~ izba, po_vynechani)
                     and not (dnesny and [[ zije() ]]) }}
                timeout: 3
                continue_on_timeout: true
              - variables:
                  vysledok:
                    ok: "{{ wait.completed }}"
                    veta: >-
                      {%- from 'redimo_domov.jinja' import cas_slovom -%}
                      {%- if not wait.completed -%}Budík sa mi nepodarilo zmeniť.
                      {#- Po polnoci je „zajtra“ ešte dnešné ráno, hovorí sa deň podľa kalendára. -#}
                      {%- else -%}Dobre, {{ slovo_dna if slovo_dna == 'dnes' or not dnesny else ('dnes ráno' if cas_budika < '12' else 'dnes') }} [[ vas ]] budiť nebudem. Najbližšie zazvoní [[ kedy("po_vynechani") | trim | indent(22) ]].
                      {%- endif -%}
              - stop: "Hotovo."
                response_variable: vysledok
        default:
          - action: input_select.select_option
            target:
              entity_id: "input_select.redimo_domov_budik_opakovanie_{{ izba }}"
            data:
              option: "vypnutý"
          - wait_template: "{{ is_state('input_select.redimo_domov_budik_opakovanie_' ~ izba, 'vypnutý') }}"
            timeout: 3
            continue_on_timeout: true
          - variables:
              vysledok:
                ok: "{{ wait.completed }}"
                veta: >-
                  {%- from 'redimo_domov.jinja' import cas_slovom -%}
                  {%- if not wait.completed -%}Budík sa mi nepodarilo zrušiť.
                  {%- elif opak == 'raz' -%}Dobre, budík [[ kedy("najblizsie") | trim | indent(18) ]] je zrušený.
                  {%- else -%}Dobre, budík na {{ opak }} {{ cas_slovom(cas_budika, 'o', true) }} je zrušený.
                  {%- endif -%}
          - stop: "Hotovo."
            response_variable: vysledok

  redimo_domov_budik_zastav:
    alias: "Zastav budík"
    description: >-
      Vypne budík, ktorý práve zvoní, alebo ho odloží, a vráti vetu, ako to dopadlo. Keď nezvoní a má zazvoniť do troch
      hodín, dnešné budenie vynechá. Inak budík zruší.
    icon: mdi:alarm-snooze
    mode: queued
    max: 5
    fields:
      odloz_minut:
        name: "Odložiť o minúty"
        description: "O koľko minút sa má zvoniaci budík odložiť, zvyčajne 10. Bez hodnoty sa vypne."
        example: "10"
        selector:
          number:
            min: 1
            max: 60
[[ pole_miestnost() | indent(6, true) ]]
    # Z vety „už som hore“ príde ešte hore: budík, ktorý má zvoniť až neskôr, vtedy ostáva.
    variables:
      izby: [[ ns.izby | y ]]
      oblasti: [[ ns.oblasti | y ]]
      tu: >-
        [[ izba_povelu() | trim | indent(8) ]]
      izba: >-
        [[ izba_zvoniaca() | trim | indent(8) ]]
[[ nastavene() | indent(6, true) ]]
      minut: "{{ [odloz_minut | default(0, true) | int(0), 60] | min }}"
      po_budiku: >-
        [[ dalsie("cas_budika", "opak", "zazvoni", "bez_dna") | trim | indent(8) ]]{{ ns.dalsie }}
      onedlho: "{{ zapnuty and 0 < zazvoni - now().timestamp() < 10800 }}"
    sequence:
      # Premenná z vetvy sa von nemusí dostať, preto odpoveď vracia každá vetva sama.
      - choose:
          - conditions: "{{ zvoni }}"
            sequence:
              - action: script.turn_on
                target:
                  entity_id: script.redimo_domov_budik_ukonci
                data:
                  variables:
                    izba: "{{ izba }}"
                    ako: "{{ 'odklad' if minut > 0 else 'clovek' }}"
                    nove: "{{ (utcnow() + timedelta(minutes=minut, seconds=30)).astimezone(now().tzinfo).strftime('%Y-%m-%d %H:%M:00') if minut > 0 else '' }}"
              - wait_template: "{{ is_state('input_boolean.redimo_domov_budik_zvoni_' ~ izba, 'off') }}"
                timeout: 3
                continue_on_timeout: true
              - variables:
                  vysledok:
                    ok: "{{ wait.completed }}"
                    veta: >-
                      {%- from 'redimo_domov.jinja' import pocet_slovom -%}
                      {%- if not wait.completed -%}Budík sa mi nepodarilo vypnúť.
                      {%- elif minut > 0 -%}Dobre, zazvoním znova o {{ 'minútu' if minut == 1 else pocet_slovom(minut, 'minútu', 'minúty', 'minút', 'z') }}.
                      {%- else -%}Budík je vypnutý.{{ ' Dobré ráno.' if 4 <= now().hour < 11 }}
                      {%- endif -%}
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ minut > 0 }}"
            sequence:
              - variables:
                  vysledok: {ok: false, veta: "Budík teraz nezvoní, nie je čo odložiť."}
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ not zapnuty }}"
            sequence:
              - variables:
                  vysledok:
                    ok: true
                    veta: "{{ 'Dobre.' if hore | default(false) | bool(false) else 'Budík nie je nastavený.' }}"
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ onedlho }}"
            sequence:
              - action: script.redimo_domov_budik_ukonci
                data:
                  izba: "{{ izba }}"
                  ako: vynechat
                  nove: "{{ po_budiku }}"
              - variables:
                  vysledok:
                    ok: true
                    veta: >-
                      {%- from 'redimo_domov.jinja' import cas_slovom -%}
                      Dobre, [[ kedy("najblizsie") | trim | indent(22) ]] už budiť nebudem.
                      {%- if opak != 'raz' and po_budiku %} Ďalší budík je [[ kedy("po_budiku") | trim | indent(22) ]].{%- endif -%}
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ hore | default(false) | bool(false) }}"
            sequence:
              - variables:
                  vysledok:
                    ok: true
                    veta: >-
                      {%- from 'redimo_domov.jinja' import cas_slovom -%}
                      Dobre. Budík ostáva, zazvoní [[ kedy("najblizsie") | trim | indent(22) ]].
              - stop: "Hotovo."
                response_variable: vysledok
        default:
          - action: script.redimo_domov_budik_zrus
            data:
              miestnost: "{{ izby[izba].oblast or area_id(izby[izba].reproduktor) or '' }}"
            response_variable: vysledok
          - stop: "Budík je zrušený."
            response_variable: vysledok

  redimo_domov_budik_kedy:
    alias: "Kedy zvoní budík"
    description: >-
      Vráti vetu, kedy najbližšie zazvoní budík. Nič nemení.
    icon: mdi:alarm-check
    mode: parallel
    max: 5
    fields:
[[ pole_miestnost() | indent(6, true) ]]
    variables:
      izby: [[ ns.izby | y ]]
      oblasti: [[ ns.oblasti | y ]]
      tu: >-
        [[ izba_povelu() | trim | indent(8) ]]
      izba: "{{ tu or '[[ prva ]]' }}"
    sequence:
      - variables:
          vysledok:
            ok: true
            veta: >-
              {%- from 'redimo_domov.jinja' import cas_slovom, kde -%}
              {%- set ns = namespace(vety=[]) -%}
              {%- for id_, i in izby.items() -%}
              {%- set najblizsie = states('input_datetime.redimo_domov_budik_najblizsie_' ~ id_) -%}
              {%- set opak = states('input_select.redimo_domov_budik_opakovanie_' ~ id_) -%}
              {%- set miesto_budika = i.kde or kde(area_id(i.reproduktor)) -%}
              {%- if opak in ['raz', 'pracovné dni', 'každý deň'] and najblizsie[4:5] == '-' -%}
              {%- set veta -%}
              Budík{{ ' ' ~ miesto_budika if miesto_budika and izby | length > 1 }}{{ ' ' -}}
              {%- if is_state('input_boolean.redimo_domov_budik_zvoni_' ~ id_, 'on') -%}práve zvoní.
              {%- elif opak != 'raz' and is_state('input_boolean.redimo_domov_dovolenka', 'on') -%}
              je na {{ opak }} {{ cas_slovom(najblizsie, 'o', true) }}, ale kým je zapnutá dovolenka, nezvoní.
              {%- else -%}zazvoní [[ kedy("najblizsie") | trim | indent(14) ]].{{ ' Je na ' ~ opak ~ '.' if opak != 'raz' }}
              {%- endif -%}
              {%- endset -%}
              {%- set ns.vety = [veta] + ns.vety if id_ == izba else ns.vety + [veta] -%}
              {%- elif id_ == tu and izby | length > 1 -%}{%- set ns.vety = ['Budík ' ~ miesto_budika ~ ' nie je nastavený.'] + ns.vety -%}
              {%- endif -%}
              {%- endfor -%}
              {{ ns.vety | join(' ') if ns.vety else 'Budík nie je nastavený.' }}
      - stop: "Hotovo."
        response_variable: vysledok

  # Jediné miesto, kde sa zvonenie končí: posunie čas, stíši reproduktory, vráti hlasitosť a pošle udalosť.
  # ako: clovek, sam (vypršal čas), odklad (zazvoní v čase nove), vynechat, zmeskany (nezvonilo).
  redimo_domov_budik_ukonci:
    alias: "Redimo Domov: koniec budíka"
    mode: parallel
    max: 10
    variables:
      izby: [[ ns.izby | y ]]
[[ nastavene() | indent(6, true) ]]
      teraz: "{{ now().timestamp() }}"
      # Aj po jednorazovom budíku ostane čas v budúcnosti. Keby ho človek hneď znova zapol, nesmie sa rozozvučať.
      druh: "{{ opak if opak == 'pracovné dni' else 'každý deň' }}"
      potom: >-
        {%- if nove | default('', true) -%}{{ nove }}
        {%- else -%}
        [[ dalsie("cas_budika", "druh", "teraz", "bez_dna") | trim | indent(8) ]]{{ ns.dalsie }}
        {%- endif -%}
    sequence:
      # Najprv nový čas, až potom zvoni. Opačne by zvonenie skončilo skôr, než by bolo jasné prečo.
      - if: "{{ potom != '' }}"
        then:
          - action: input_datetime.set_datetime
            continue_on_error: true
            target:
              entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ izba }}"
            data:
              datetime: "{{ potom }}"
      - if: "{{ ako != 'odklad' and (opak == 'raz' or potom == '') }}"
        then:
          - action: input_select.select_option
            continue_on_error: true
            target:
              entity_id: "input_select.redimo_domov_budik_opakovanie_{{ izba }}"
            data:
              option: "vypnutý"
      - action: input_boolean.turn_off
        continue_on_error: true
        target:
          entity_id: "input_boolean.redimo_domov_budik_zvoni_{{ izba }}"
      - repeat:
          # Zisťuje sa až teraz: kým budík zvonil, mohol pribudnúť ďalší reproduktor.
          for_each: "{{ [[ povodne() ]] | list }}"
          sequence:
            - variables:
                prehravac: "{{ repeat.item }}"
                predtym: "{{ [[ povodne() ]][prehravac] }}"
            # Prvý povel ide vždy, aj keď ešte nehrá: pokyn na hranie mohol odísť pred chvíľou. Zmeškaný budík nestíši nič.
            - if: "{{ ako != 'zmeskany' }}"
              then:
                - repeat:
                    for_each: ["media_player.media_stop", "media_player.media_pause", "media_player.turn_off"]
                    sequence:
                      - if: "{{ repeat.index == 1 or states(prehravac) in ['playing', 'buffering'] }}"
                        then:
                          - action: script.turn_on
                            target:
                              entity_id: script.redimo_domov_budik_povel
                            data:
                              variables:
                                sluzba: "{{ repeat.item }}"
                                prehravac: "{{ prehravac }}"
                          - wait_template: "{{ states(prehravac) not in ['playing', 'buffering'] }}"
                            timeout: 3
                            continue_on_timeout: true
            - if: "{{ predtym[0] is not none }}"
              then:
                - action: media_player.volume_set
                  continue_on_error: true
                  target:
                    entity_id: "{{ prehravac }}"
                  data:
                    volume_level: "{{ predtym[0] }}"
            - if: "{{ predtym[1] }}"
              then:
                - action: media_player.volume_mute
                  continue_on_error: true
                  target:
                    entity_id: "{{ prehravac }}"
                  data:
                    is_volume_muted: true
      - event: redimo_domov_budik_predtym
        event_data:
          izba: "{{ izba }}"
          povodne: {}
      - if: "{{ ako in ['clovek', 'sam'] }}"
        then:
          - event: redimo_domov_budik_zastaveny
            event_data:
              miestnost: "{{ izby[izba].miestnost }}"
              kto: "{{ ako }}"
      - if: "{{ ako == 'sam' }}"
        then:
          - action: script.redimo_domov_povedz
            continue_on_error: true
            data:
              text: >-
                {%- from 'redimo_domov.jinja' import kde, pocet_slovom -%}
                {%- set miesto_budika = izby[izba].kde or kde(area_id(izby[izba].reproduktor)) -%}
                Budík{{ ' ' ~ miesto_budika if miesto_budika }} zvonil {{ pocet_slovom(states('input_number.redimo_domov_budik_trvanie') | int(15), 'minútu', 'minúty', 'minút', 'z') }}, preto som ho vypla.
              miestnost: "{{ izby[izba].miestnost or izba }}"

  # Hrá na jednom reproduktore, kým budík niekto nevypne alebo kým reproduktor hrať neprestane.
  redimo_domov_budik_hraj:
    alias: "Redimo Domov: budík na reproduktore"
    mode: parallel
    max: 20
    sequence:
      # Doterajšiu hlasitosť a stíšenie si zapamätá raz. Vypnutý reproduktor ich neukáže, vtedy platí, čo hlásil naposledy.
      - if: "{{ prehravac not in [[ povodne() ]] }}"
        then:
          - variables:
              predtym: >-
                {%- set ns = namespace(z=[state_attr(prehravac, 'volume_level'), state_attr(prehravac, 'is_volume_muted')]) -%}
                {#- Keď na ňom už hrá budík inej miestnosti, hlasitosť je jeho, nie domácnosti. -#}
                {%- for ine in (state_attr('sensor.redimo_domov_budik_predtym', 'povodne') or {}).values() if prehravac in ine -%}
                {%- set ns.z = ine[prehravac] -%}
                {%- endfor -%}
                {%- set v = (state_attr('sensor.redimo_domov_budik_predtym', 'videne') or {}).get(prehravac) or [none, none] -%}
                {{ [ns.z[0] if ns.z[0] is not none else v[0], ns.z[1] if ns.z[1] is not none else v[1]] }}
          - if: "{{ states(prehravac) in ['off', 'standby'] }}"
            then:
              - action: script.turn_on
                target:
                  entity_id: script.redimo_domov_budik_povel
                data:
                  variables:
                    sluzba: media_player.turn_on
                    prehravac: "{{ prehravac }}"
              - wait_template: "{{ state_attr(prehravac, 'volume_level') is not none }}"
                timeout: 3
                continue_on_timeout: true
          - if: "{{ [[ zije() ]] }}"
            then:
              - event: redimo_domov_budik_predtym
                event_data:
                  izba: "{{ izba }}"
                  povodne: >-
                    {{ {prehravac: [predtym[0] if predtym[0] is not none else state_attr(prehravac, 'volume_level'),
                                    (predtym[1] if predtym[1] is not none else state_attr(prehravac, 'is_volume_muted')) == true]} }}
              - wait_template: "{{ prehravac in [[ povodne() ]] }}"
                timeout: 3
                continue_on_timeout: true
          # Čo hralo predtým, stíchne, inak by vyzeralo, že budík už hrá.
          - if: "{{ states(prehravac) in ['playing', 'buffering'] }}"
            then:
              - action: script.turn_on
                target:
                  entity_id: script.redimo_domov_budik_povel
                data:
                  variables:
                    sluzba: media_player.media_stop
                    prehravac: "{{ prehravac }}"
              - wait_template: "{{ states(prehravac) not in ['playing', 'buffering'] }}"
                timeout: 3
                continue_on_timeout: true
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_budik_zahraj
        data:
          variables:
            izba: "{{ izba }}"
            prehravac: "{{ prehravac }}"
            hlasitost: "{{ [[ uroven() ]] }}"
            url: "{{ url }}"
      - wait_template: "{{ is_state(prehravac, 'playing') or not [[ zije() ]] }}"
        timeout: 10
        continue_on_timeout: true
      # Melódia sa po dohraní pustí znova a trochu hlasnejšie, rádio len zosilnie.
      - repeat:
          while: "{{ is_state(prehravac, 'playing') and [[ dalej() ]] }}"
          sequence:
            - wait_template: "{{ not is_state(prehravac, 'playing') or not [[ zije() ]] }}"
              timeout: 15
              continue_on_timeout: true
            - if: "{{ [[ dalej() ]] }}"
              then:
                - action: script.turn_on
                  target:
                    entity_id: script.redimo_domov_budik_zahraj
                  data:
                    variables:
                      izba: "{{ izba }}"
                      prehravac: "{{ prehravac }}"
                      hlasitost: "{{ [[ uroven() ]] }}"
                      url: "{{ '' if is_state(prehravac, 'playing') else url }}"
                - wait_template: "{{ is_state(prehravac, 'playing') or not [[ zije() ]] }}"
                  timeout: 10
                  continue_on_timeout: true
      # Reproduktor, ktorý pribudol neskôr a melódiu nehrá, skúsi vo svojej miestnosti ešte hlas.
      - if: >-
          {{ potom_hlas | default('', true) != '' and [[ dalej() ]] and [[ ma_hlas("potom_hlas") ]] }}
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_povedz
            data:
              variables:
                text: "{{ vstavaj }}"
                miestnost: "{{ potom_hlas }}"
                naliehave: true

  # Reproduktor môže hlásiť, že hrá, a nepočuť ho. Keď budík nikto nevypne, hlavný hrá ďalej a pridáva sa k nemu hlas
  # a po jednom ďalšie reproduktory.
  redimo_domov_budik_pridaj:
    alias: "Redimo Domov: budík nikto nevypol"
    mode: parallel
    max: 10
    sequence:
      - wait_template: "{{ not [[ zije() ]] }}"
        timeout: "{{ [180, (koniec - zaciatok) / 2] | min | int }}"
        continue_on_timeout: true
      - condition: template
        value_template: "{{ not wait.completed and [[ dalej() ]] }}"
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_napis
        data:
          variables:
            text: "{{ nazov }} ešte nikto nevypol. Možno ho nepočuť, skúšam zobudiť aj inak."
      - repeat:
          while: "{{ [[ dalej() ]] }}"
          sequence:
            - variables:
                dalsi: "{{ zalohy[repeat.index - 1] if repeat.index <= zalohy | length else {} }}"
                # Nevypočutú vetu modul hlas napíše do telefónu, preto sa skúša čoraz redšie.
                hlasom: >-
                  {{ repeat.index in [1, 2, 4, 8, 16, 32, 64]
                     or (state_attr('sensor.redimo_domov_povedane', 'pocute') or []) | length > 0 }}
            # Keď hlavný nehrá, hlas v miestnosti už skúša samo zvonenie.
            - wait_template: "{{ is_state(reproduktor, 'playing') or not [[ zije() ]] }}"
              timeout: 5
              continue_on_timeout: true
            - if: >-
                {{ wait.completed and hlasom and [[ dalej() ]] and [[ ma_hlas("miestnost") ]] }}
              then:
                - action: script.turn_on
                  target:
                    entity_id: script.redimo_domov_povedz
                  data:
                    variables:
                      text: "{{ vstavaj }}"
                      miestnost: "{{ miestnost }}"
                      naliehave: true
            - if: >-
                {{ dalsi | length > 0 and [[ dalej() ]] and states(dalsi.p) not in ['unavailable', 'unknown']
                   and dalsi.p not in [[ povodne() ]] and not [[ ma_vlastny("dalsi.izba") | indent(19) ]] }}
              then:
                - action: script.turn_on
                  target:
                    entity_id: script.redimo_domov_budik_hraj
                  data:
                    variables:
                      izba: "{{ izba }}"
                      prehravac: "{{ dalsi.p }}"
                      url: "{{ melodia }}"
                      zaciatok: "{{ zaciatok }}"
                      koniec: "{{ koniec }}"
                      nabeh: "{{ nabeh }}"
                      cielova: "{{ cielova }}"
                      vstavaj: "{{ vstavaj }}"
                      potom_hlas: "{{ dalsi.m }}"
            - wait_template: "{{ not [[ zije() ]] }}"
              timeout: 20
              continue_on_timeout: true

  # Povel pre jeden reproduktor. Beží na pozadí, aby pokazený reproduktor nezdržal zvonenie.
  redimo_domov_budik_povel:
    alias: "Redimo Domov: povel pre reproduktor"
    mode: parallel
    max: 20
    sequence:
      - action: "{{ sluzba }}"
        target:
          entity_id: "{{ prehravac }}"

  # Nastaví hlasitosť a keď dostane url, začne hrať. Tesne pred hraním overí, že budík medzitým nikto nevypol.
  redimo_domov_budik_zahraj:
    alias: "Redimo Domov: zvuk budíka"
    mode: parallel
    max: 20
    sequence:
      - condition: template
        value_template: "{{ is_state('input_boolean.redimo_domov_budik_zvoni_' ~ izba, 'on') }}"
      - if: "{{ state_attr(prehravac, 'is_volume_muted') == true }}"
        then:
          - action: media_player.volume_mute
            continue_on_error: true
            target:
              entity_id: "{{ prehravac }}"
            data:
              is_volume_muted: false
      - action: media_player.volume_set
        continue_on_error: true
        target:
          entity_id: "{{ prehravac }}"
        data:
          volume_level: "{{ hlasitost }}"
      - if: "{{ url != '' and is_state('input_boolean.redimo_domov_budik_zvoni_' ~ izba, 'on') }}"
        then:
          - action: media_player.play_media
            continue_on_error: true
            target:
              entity_id: "{{ prehravac }}"
            data:
              media_content_id: "{{ url }}"
              media_content_type: music
[% if svetla %]

  redimo_domov_budik_rozsviet:
    alias: "Redimo Domov: svitanie"
    mode: parallel
    max: 20
    sequence:
      - if: "{{ jas > 0 }}"
        then:
          - action: light.turn_on
            target:
              entity_id: "{{ svetlo }}"
            data:
              brightness_pct: "{{ jas }}"
        else:
          - action: light.turn_on
            target:
              entity_id: "{{ svetlo }}"
[% endif %]

automation:
[# Budík sa dá meniť aj v aplikácii. Vtedy treba prepočítať, kedy zazvoní. Povel hlasom to už urobil sám. #]
  - id: redimo_domov_budik_plan
    alias: "Budík: prepočítať po zmene"
    description: "Keď človek zmení čas alebo opakovanie, zistí, kedy má budík zazvoniť najbližšie."
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id:
[% for id in ns.izby %]
          - input_datetime.redimo_domov_budik_cas_[[ id ]]
          - input_select.redimo_domov_budik_opakovanie_[[ id ]]
[% endfor %]
        # Čas a opakovanie sa menia po sebe, počká na oboje.
        for:
          seconds: 2
    variables:
      izba: "{{ trigger.entity_id | regex_replace('^.*redimo_domov_budik_(cas|opakovanie)_', '') }}"
[[ nastavene() | indent(6, true) ]]
      teraz: "{{ now().timestamp() }}"
      sedi: >-
        {{ zazvoni > teraz and najblizsie[11:] == cas_budika and najblizsie[:10] != bez_dna
           and not (opak == 'pracovné dni' and strptime(najblizsie[:10], '%Y-%m-%d').weekday() > 4) }}
      nove: >-
        [[ dalsie("cas_budika", "opak", "teraz", "bez_dna") | trim | indent(8) ]]{{ ns.dalsie }}
    conditions:
      # Po reštarte sa hodnoty len načítajú, to nie je zmena. Zmeškané zvonenie by sa inak stratilo.
      - "{{ trigger.from_state is not none and trigger.from_state.state not in ['unavailable', 'unknown'] }}"
    actions:
      - choose:
          - conditions: "{{ zvoni and not zapnuty }}"
            sequence:
              - action: script.redimo_domov_budik_ukonci
                data:
                  izba: "{{ izba }}"
                  ako: clovek
          - conditions: "{{ zapnuty and not zvoni and not sedi and nove != '' }}"
            sequence:
              - action: input_datetime.set_datetime
                target:
                  entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ izba }}"
                data:
                  datetime: "{{ nove }}"

[% set vsetky = (roly("budik.reproduktor") + ns.ine | map(attribute="p") | list) | unique | list %]
  # Vypnutý prehrávač hlasitosť nehlási, preto si ju treba pamätať skôr. Kým na ňom hrá budík, neplatí.
  - id: redimo_domov_budik_pamataj
    alias: "Budík: zapamätať hlasitosť"
    description: "Pamätá si, ako hlasno mal reproduktor pred budíkom, aby sa to po budíku dalo vrátiť."
    mode: queued
    max: 20
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ vsetky | y ]]
      - trigger: homeassistant
        event: start
      - trigger: event
        event_type: automation_reloaded
    variables:
      nove: >-
        {%- set videne = state_attr('sensor.redimo_domov_budik_predtym', 'videne') or {} -%}
        {%- set hra = (state_attr('sensor.redimo_domov_budik_predtym', 'povodne') or {}).values() | map('list') | sum(start=[]) -%}
        {%- set ns = namespace(z=[]) -%}
        {%- for e in [[ vsetky | y ]] if e not in hra and state_attr(e, 'volume_level') is not none -%}
        {%- set v = [state_attr(e, 'volume_level'), state_attr(e, 'is_volume_muted') == true] -%}
        {%- if videne.get(e) != v -%}{%- set ns.z = ns.z + [(e, v)] -%}{%- endif -%}
        {%- endfor -%}
        {{ dict(ns.z) }}
    conditions:
      - "{{ nove | length > 0 }}"
    actions:
      - event: redimo_domov_budik_predtym
        event_data:
          videne: "{{ nove }}"

[% for id, i in ns.izby.items() %]
[% set z = namespace(zalohy=[]) %]
[% for id2, j in ns.izby.items() if id2 != id %]
[% set _ = z.zalohy.append({"p": j.reproduktor, "izba": id2, "m": j.miestnost}) %]
[% endfor %]
  # Každú minútu sa pozrie, či je čas. Kým zvoní, ďalšia minúta sa preskočí. Po reštarte zvoní, ak neprešlo 30 minút.
  - id: redimo_domov_budik_zvon_[[ id ]]
    alias: [[ (ns.mena[id] ~ ": zvonenie") | y ]]
    description: "Zvoní od tichého po nastavenú hlasitosť. Keď reproduktor nehrá, skúša ďalšie a napíše do telefónu."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        id: start
        event: start
    variables:
      izba: "[[ id ]]"
[[ nastavene() | indent(6, true) ]]
      nazov: [[ ns.mena[id] | y ]]
      reproduktor: [[ i.reproduktor ]]
      # Pri štarte rozhoduje, aký starý bol termín, keď Home Assistant načítal pomocníkov. Samotný štart chvíľu trvá.
      meska: >-
        {{ (states['input_datetime.redimo_domov_budik_najblizsie_[[ id ]]'].last_changed if trigger.id == 'start' else now()).timestamp() - zazvoni }}
      # Cez media source, rovnako ako hlas. Adresu /local niektoré prehrávače neprijmú.
      melodia: media-source://media_source/local/redimo_domov/budik.wav
      satelity: [[ ns.satelity | y ]]
      oblasti: [[ ns.oblasti | y ]]
[% if i.miestnost %]
      miestnost: "[[ i.miestnost ]]"
[% else %]
      miestnost: >-
        {%- set ns = namespace(id='') -%}
        {%- for id_, oblast in oblasti.items() if oblast and oblast == area_id('[[ i.reproduktor ]]') -%}{%- set ns.id = id_ -%}{%- endfor -%}
        {{ ns.id }}
[% endif %]
    conditions:
      - "{{ zapnuty and 0 < zazvoni <= now().timestamp() }}"
      # Budík práve zapnutý v aplikácii môže mať ešte starý čas, o chvíľu ho prepočíta automatizácia plan.
      - "{{ trigger.id == 'start' or (now() - states.input_select.redimo_domov_budik_opakovanie_[[ id ]].last_changed).total_seconds() > 5 }}"
    actions:
      - choose:
          # Priveľmi oneskorený budík alebo opakovaný budík počas dovolenky: len sa posunie na ďalší deň.
          - conditions: >-
              {{ meska > 1800
                 or (opak != 'raz' and is_state('input_boolean.redimo_domov_dovolenka', 'on')) }}
            sequence:
              - action: script.redimo_domov_budik_ukonci
                data:
                  izba: "{{ izba }}"
                  ako: zmeskany
        default:
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_budik_zvoni_[[ id ]]
          - variables:
              zaciatok: "{{ now().timestamp() }}"
              trvanie: "{{ [30, [1, states('input_number.redimo_domov_budik_trvanie') | int(15)] | max] | min }}"
              koniec: "{{ zaciatok + trvanie * 60 }}"
              # Na plnú hlasitosť sa dostane za dve minúty, pri krátkom zvonení za polovicu času.
              nabeh: "{{ [120, trvanie * 30] | min }}"
              cielova: "{{ states('input_number.redimo_domov_budik_hlasitost') | float(40) / 100 }}"
              stanica: >-
                {%- set s = states('input_text.redimo_domov_budik_stanica') | trim -%}
                {{ s if is_state('input_boolean.redimo_domov_budik_radio', 'on') and s | regex_match('^(https?|media-source)://') else '' }}
              vstavaj: "{% from 'redimo_domov.jinja' import cas_slovom %}{{ (cas_slovom() | trim | capitalize) ~ ', čas vstávať.' }}"
              # Záložné reproduktory: izba je ich vlastný budík, m je miestnosť, v ktorej stoja.
              zalohy: >-
                {%- set ns = namespace(z=[]) -%}
                {%- for x in [[ (z.zalohy + ns.ine) | y ]] -%}
                {%- set m = x.m or (oblasti.items() | selectattr(1, 'equalto', area_id(x.p)) | map(attribute=0) | list + [''])[0] -%}
                {%- set ns.z = ns.z + [{'p': x.p, 'izba': x.izba, 'm': m}] -%}
                {%- endfor -%}
                {{ ns.z }}
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_budik_pridaj
            data:
              variables:
                izba: "{{ izba }}"
                nazov: "{{ nazov }}"
                reproduktor: "{{ reproduktor }}"
                miestnost: "{{ miestnost }}"
                zalohy: "{{ zalohy }}"
                melodia: "{{ melodia }}"
                vstavaj: "{{ vstavaj }}"
                zaciatok: "{{ zaciatok }}"
                koniec: "{{ koniec }}"
                nabeh: "{{ nabeh }}"
                cielova: "{{ cielova }}"
          # Jedno kolo skúša postupne všetko, čím sa dá zobudiť. Kto hrá, hrá ďalej, kým budík niekto nevypne.
          - repeat:
              while: "{{ [[ dalej() ]] }}"
              sequence:
                - repeat:
                    for_each: >-
                      {%- set mrtve = ['unavailable', 'unknown'] -%}
                      {%- set ns = namespace(z=[]) -%}
                      {%- if states(reproduktor) not in mrtve -%}
                      {%- set ns.z = ([{'co': 'zvuk', 'p': reproduktor, 'url': stanica}] if stanica and repeat.index == 1 else [])
                          + [{'co': 'zvuk', 'p': reproduktor, 'url': melodia}] -%}
                      {%- endif -%}
                      {%- if repeat.index == 1 -%}{%- set ns.z = ns.z + [{'co': 'sprava', 'p': '', 'url': ''}] -%}{%- endif -%}
                      {%- set satelit = satelity.get(miestnost, '') -%}
                      {%- if satelit and states(satelit) not in mrtve and device_id(satelit) -%}
                      {%- for e in device_entities(device_id(satelit)) if e.startswith('media_player.') and e != reproduktor and states(e) not in mrtve -%}
                      {%- set ns.z = ns.z + [{'co': 'zvuk', 'p': e, 'url': melodia}] -%}
                      {%- endfor -%}
                      {%- endif -%}
                      {#- Nevypočutú vetu modul hlas napíše do telefónu. Aby neprichádzala každú minútu, hlas sa skúša čoraz redšie. -#}
                      {%- set hlasom = repeat.index in [1, 2, 4, 8, 16, 32, 64] -%}
                      {%- if hlasom -%}
                      {%- set ns.z = ns.z + [{'co': 'hlas', 'p': reproduktor, 'url': '', 'm': miestnost}] -%}
                      {%- endif -%}
                      {%- for x in zalohy if states(x.p) not in mrtve -%}
                      {%- set ns.z = ns.z + [{'co': 'zvuk', 'p': x.p, 'url': melodia, 'izba': x.izba}] -%}
                      {%- if hlasom and x.m not in ['', miestnost] -%}
                      {%- set ns.z = ns.z + [{'co': 'hlas', 'p': x.p, 'url': '', 'izba': x.izba, 'm': x.m}] -%}
                      {%- endif -%}
                      {%- endfor -%}
                      {{ ns.z }}
                    sequence:
                      - variables:
                          co: "{{ repeat.item.co }}"
                          prehravac: "{{ repeat.item.p }}"
                          url: "{{ repeat.item.url }}"
                          sused: "{{ repeat.item.get('izba', '') }}"
                          kam: "{{ repeat.item.get('m', '') }}"
                          zaloha: "{{ 'izba' in repeat.item }}"
                      - choose:
                          - conditions: "{{ not ([[ dalej() ]]) }}"
                            sequence: []
                          - conditions: >-
                              {{ [[ ma_vlastny("sused") | indent(30) ]] }}
                            sequence: []
                          # Na tomto už hrá skript pridaj.
                          - conditions: "{{ zaloha and prehravac in [[ povodne() ]] and is_state(prehravac, 'playing') }}"
                            sequence: []
                          - conditions: >-
                              {{ co == 'hlas' and not [[ ma_hlas("kam") ]] }}
                            sequence: []
                          - conditions: "{{ co == 'sprava' }}"
                            sequence:
                              - action: script.turn_on
                                target:
                                  entity_id: script.redimo_domov_napis
                                data:
                                  variables:
                                    text: >-
                                      {{ vstavaj }} {{ nazov }} na svojom reproduktore nehrá, skúšam zobudiť inak.
                          - conditions: "{{ co == 'hlas' }}"
                            sequence:
                              # Budík je dôvod hovoriť aj v noci a v tichom režime, preto naliehavo.
                              - action: script.redimo_domov_povedz
                                continue_on_error: true
                                data:
                                  text: "{{ vstavaj }}"
                                  miestnost: "{{ kam }}"
                                  naliehave: true
                                response_variable: odpoved
                              - if: "{{ odpoved is defined and odpoved is mapping and odpoved.povedane }}"
                                then:
                                  # Opakuje, len kým vetu naozaj počuť. Potom sa skúsi všetko odznova.
                                  - repeat:
                                      while: >-
                                        {{ [[ dalej() ]]
                                           and (state_attr('sensor.redimo_domov_povedane', 'pocute') or []) | length > 0 }}
                                      sequence:
                                        - wait_template: "{{ not [[ zije() ]] }}"
                                          timeout: 20
                                          continue_on_timeout: true
                                        - if: "{{ [[ dalej() ]] }}"
                                          then:
                                            # Keď hovorí reproduktor, pridáva hlasitosť rovnako ako melódia.
                                            - if: "{{ prehravac in [[ povodne() ]] }}"
                                              then:
                                                - action: script.turn_on
                                                  target:
                                                    entity_id: script.redimo_domov_budik_zahraj
                                                  data:
                                                    variables:
                                                      izba: "{{ izba }}"
                                                      prehravac: "{{ prehravac }}"
                                                      hlasitost: "{{ [[ uroven() ]] }}"
                                                      url: ""
                                            - action: script.redimo_domov_povedz
                                              continue_on_error: true
                                              data:
                                                text: "{{ vstavaj }}"
                                                miestnost: "{{ kam }}"
                                                naliehave: true
                        default:
                          - action: script.redimo_domov_budik_hraj
                            continue_on_error: true
                            data:
                              izba: "{{ izba }}"
                              prehravac: "{{ prehravac }}"
                              url: "{{ url }}"
                              zaciatok: "{{ zaciatok }}"
                              koniec: "{{ koniec }}"
                              nabeh: "{{ nabeh }}"
                              cielova: "{{ cielova }}"
                - wait_template: "{{ not [[ zije() ]] }}"
                  timeout: 20
                  continue_on_timeout: true
          # Povel hlasom už všetko upratal. Tu sa rieši vypršaný čas a vypnutie prepínačom v aplikácii.
          - variables:
              este_zvoni: "{{ [[ zije() ]] }}"
          - if: "{{ este_zvoni or is_state('input_datetime.redimo_domov_budik_najblizsie_[[ id ]]', najblizsie) }}"
            then:
              - action: script.redimo_domov_budik_ukonci
                data:
                  izba: "{{ izba }}"
                  ako: "{{ 'sam' if este_zvoni else 'clovek' }}"

[% if svetla %]
[% macro nase() %]
is_state(svetlo, 'on') and (jas < 10 or (now() - states[svetlo].last_updated).total_seconds() < 150)
   and predtym * 2.55 - 13 <= state_attr(svetlo, 'brightness') | float(-99) <= jas * 2.55 + 13
[%- endmacro %]
[# Svetlá tejto miestnosti. Keď je budík len jeden, patria mu všetky. #]
[% set pevne = svetla if ns.izby | length == 1 else (svetla | select("in", profil.roly_zoznam("svetla." ~ i.miestnost)) | list if i.miestnost else []) %]
  # Svetlo začne v pravej chvíli a pridáva každú minútu. Čo človek zmení, to už nemení.
  - id: redimo_domov_budik_svitanie_[[ id ]]
    alias: [[ (ns.mena[id] ~ ": svitanie") | y ]]
    description: "Pred budíkom pomaly rozsvieti. Svetlo, ktoré už svieti, nechá tak."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        id: minuta
        minutes: "/1"
      - trigger: homeassistant
        id: start
        event: start
    variables:
      izba: "[[ id ]]"
[[ nastavene() | indent(6, true) ]]
      minuty: "{{ states('input_number.redimo_domov_budik_svitanie') | int(0) }}"
      ostava: "{{ (zazvoni - now().timestamp()) / 60 }}"
    conditions:
      # Odložený budík má iný čas, než je nastavený, a vtedy sa znova nerozsvecuje.
      - >-
        {{ minuty > 0 and zapnuty and najblizsie[11:] == cas_budika
           and (0 if trigger.id == 'start' else minuty - 1) < ostava <= minuty
           and (opak == 'raz' or not is_state('input_boolean.redimo_domov_dovolenka', 'on')) }}
    actions:
      - variables:
          start_jas: "{{ [100 * (1 - ostava / minuty) ** 2, 1] | max }}"
          svetla: >-
            {%- set oblast = [% if i.oblast %]'[[ i.oblast ]]'[% else %]area_id('[[ i.reproduktor ]]')[% endif %] -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for s in [[ svetla | y ]] if (s in [[ pevne | y ]] or (oblast and area_id(s) == oblast))
                and (is_state(s, 'off') or (trigger.id == 'start' and is_state(s, 'on')
                     and state_attr(s, 'brightness') | float(255) <= start_jas * 2.55 + 13)) -%}
            {%- set ns.z = ns.z + [s] -%}
            {%- endfor -%}
            {{ ns.z }}
      - condition: template
        value_template: "{{ svetla | length > 0 }}"
      - repeat:
          while: >-
            {{ is_state('input_datetime.redimo_domov_budik_najblizsie_[[ id ]]', najblizsie)
               and not is_state('input_select.redimo_domov_budik_opakovanie_[[ id ]]', 'vypnutý')
               and now().timestamp() < zazvoni + 30 }}
          sequence:
            - variables:
                prvy: "{{ repeat.index == 1 }}"
                podiel: "{{ [1, 1 - (zazvoni - now().timestamp()) / 60 / minuty] | min }}"
                jas: "{{ [100 * podiel ** 2, 1] | max | round(0) | int }}"
                predtym: "{{ [100 * ([0, podiel - 1 / minuty] | max) ** 2, 1] | max }}"
            - repeat:
                for_each: "{{ svetla }}"
                sequence:
                  - variables:
                      svetlo: "{{ repeat.item }}"
                      # Svetlo, ktoré sa nedá stmievať, sa zapne až s budíkom.
                      stmieva: "{{ (state_attr(svetlo, 'supported_color_modes') or ['brightness']) | list != ['onoff'] }}"
                      # Naše je, keď má jas z predošlej minúty a zmenilo sa pred chvíľou. Na začiatku sa jas mení len málo, tam sa čas neberie.
                      nase: >-
                        {{ [[ nase() | indent(24) ]] }}
                  - if: "{{ (prvy or nase) if stmieva else (podiel == 1 and is_state(svetlo, 'off')) }}"
                    then:
                      - action: script.turn_on
                        target:
                          entity_id: script.redimo_domov_budik_rozsviet
                        data:
                          variables:
                            svetlo: "{{ svetlo }}"
                            jas: "{{ jas if stmieva else 0 }}"
            - wait_template: >-
                {{ not is_state('input_datetime.redimo_domov_budik_najblizsie_[[ id ]]', najblizsie)
                   or is_state('input_select.redimo_domov_budik_opakovanie_[[ id ]]', 'vypnutý') }}
              timeout: "{{ 60 - now().second }}"
              continue_on_timeout: true
      # Budík niekto zrušil alebo presunul skôr, než zazvonil. Zhasne len to, čo rozsvietil a človek odvtedy nezmenil.
      - condition: template
        value_template: "{{ now().timestamp() < zazvoni }}"
      - variables:
          podiel: "{{ 1 - (zazvoni - now().timestamp()) / 60 / minuty }}"
          jas: "{{ [100 * podiel ** 2, 1] | max }}"
          predtym: "{{ [100 * ([0, podiel - 1 / minuty] | max) ** 2, 1] | max }}"
          zhasnut: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for svetlo in svetla if [[ nase() | indent(12) ]] -%}{%- set ns.z = ns.z + [svetlo] -%}{%- endfor -%}
            {{ ns.z }}
      - if: "{{ zhasnut | length > 0 }}"
        then:
          - action: light.turn_off
            continue_on_error: true
            target:
              entity_id: "{{ zhasnut }}"

[% endif %]
[% endfor %]
intent_script:
  RedimoDomovBudikNastav:
    action:
      - action: script.redimo_domov_budik_nastav
        data:
          cas: "{{ cas | default('') }}"
          minuta: "{{ minuta | default(0) }}"
          minut: "{{ minuty | default(0) }}"
          cast_dna: "{{ cast | default('') }}"
          nejasny: true
          den: "{{ den | default('') }}"
          opakovanie: "{{ opakovanie | default('raz') }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo nastaviť.' }}"
  RedimoDomovBudikVynechaj:
    action:
      - action: script.redimo_domov_budik_zrus
        data:
          den: "{{ den }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo zmeniť.' }}"
  RedimoDomovBudikZrus:
    action:
      - action: script.redimo_domov_budik_zrus
        data:
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo zrušiť.' }}"
  RedimoDomovBudikVypni:
    action:
      - action: script.redimo_domov_budik_zastav
        data:
          hore: "{{ co == 'hore' }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo vypnúť.' }}"
  RedimoDomovBudikOdloz:
    action:
      - action: script.redimo_domov_budik_zastav
        data:
          odloz_minut: "{{ minuty | default(10) }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo odložiť.' }}"
  RedimoDomovBudikKedy:
    action:
      - action: script.redimo_domov_budik_kedy
        data:
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Neviem zistiť, kedy je budík.' }}"
