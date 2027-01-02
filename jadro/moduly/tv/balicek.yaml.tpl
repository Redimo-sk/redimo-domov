[# Televízor. Roly: tv.televizory televízory, tv.zapnutie čím sa zapne odpojený televízor, svetla.pohyb_<izba> snímače pohybu. #]
[% set televizory = roly("tv.televizory") %]
[% set zapnutie = roly("tv.zapnutie") %]
[% set siet = roly("tv.dostupnost") %]
[# Rozpor s rolou tv.dostupnost: čerstvý snímač hlási zapnutý televízor, alebo pri prepínacom ovládači nepotvrdí, že je vypnutý.
   Odpojený televízor (unavailable) je vypnutý, keď to čerstvý snímač potvrdí. Bez roly ostáva správanie spred nej. #]
[% macro rozpor(tv, snimac, sposob) %]
[% if snimac %]
{%- set z = [[ sposob ]] -%}
{%- set prepina = z.startswith(('remote.', 'script.')) -%}
{%- set s = states['[[ snimac ]]'] -%}
{%- set cerstvy = s is not none and 0 <= now().timestamp() - s.last_reported.timestamp() <= 60 -%}
{{ (cerstvy and s.state == 'on') or (prepina and
    (states('[[ tv ]]') not in ['off', 'unavailable'] or not cerstvy or s.state != 'off')) }}
[% else %]
{{ false }}
[% endif %]
[% endmacro %]
[% set nebezi = ["off", "standby", "unavailable", "unknown"] %]
[% set pohnite = "Ak ho pozeráš, pohni sa." if profil.asistentka.oslovovanie == "tykanie" else "Ak ho pozeráte, pohnite sa." %]
[% set ns = namespace(kde={}, pohyb={}) %]
[% for m in profil.miestnosti if m.oblast_ha %]
[% set _ = ns.kde.update({m.oblast_ha: m.kde}) %]
[% if roly("svetla.pohyb_" ~ m.id) %]
[% set _ = ns.pohyb.update({m.oblast_ha: roly("svetla.pohyb_" ~ m.id)}) %]
[% endif %]
[% endfor %]
[# Ako televízor volať vo vete. Izba sa hovorí, len keď je televízorov viac. #]
[% macro meno(tv) %]
[% if televizory | length > 1 %]
{%- set kde = [[ ns.kde | y ]].get(area_id('[[ tv ]]'), '') -%}
televízor{{ ' ' ~ kde if kde else '' }}
[% else %]
televízor
[% endif %]
[% endmacro %]
[# Je hlasitosť ešte tá, na ktorú televízor stíšil rozhovor, alebo už pôvodná? Vstupom sú zvuk, povodna a stisena.
   Televízor si ju zaokrúhľuje a niektorý ju mení postupne, preto platí všetko od cieľa po poslednú zapísanú. #]
[% macro nasa() %]
(povodna * 0.3 - 0.02) | round(3) <= zvuk <= (stisena + 0.02) | round(3) or (zvuk - povodna) | abs | round(3) <= 0.02
[%- endmacro %]
[# Splnil televízor povel? Vstupom sú premenné skriptu urob. #]
[% macro splnene(tv, k) %]
{%- set s = states('[[ tv ]]') -%}
{%- set h = state_attr('[[ tv ]]', 'volume_level') | float(-1) -%}
{%- if not overit -%}{{ false }}
{%- elif povel == 'zapni' -%}{{ s not in [[ nebezi | y ]] }}
{%- elif povel == 'vypni' -%}{{ s in [[ nebezi | y ]] }}
{%- elif povel == 'vypni_o' -%}
{{ is_state('input_boolean.redimo_domov_tv_vypnut_[[ k ]]', 'on')
   and states('input_datetime.redimo_domov_tv_vypnut_[[ k ]]') == kedy }}
{%- elif ako == 'hlasitost' -%}{{ h >= 0 and (h - ciel) | abs | round(3) <= 0.02 }}
{%- elif ako == 'krok' -%}{{ 0 <= h < zvuk }}
{%- elif ako == 'krok_hore' -%}{{ h > zvuk }}
{%- elif ako == 'odtlm' -%}{{ state_attr('[[ tv ]]', 'is_volume_muted') == false }}
{%- elif ako == 'stlm' -%}{{ state_attr('[[ tv ]]', 'is_volume_muted') == true }}
{%- elif povel == 'zastav' -%}{{ s not in ['playing', 'buffering'] }}
{%- elif povel == 'pokracuj' -%}{{ s == 'playing' }}
{%- elif povel == 'zdroj' -%}{{ state_attr('[[ tv ]]', 'source') == zdroje[0] }}
{%- else -%}{{ false }}
{%- endif -%}
[% endmacro %]
[# Televízor, ktorým dom v izbe hovorí, sa sám nevypne uprostred hlásenia, ani dlhého. Môže to byť poplach. #]
[% set hovoria = profil.miestnosti | map(attribute="reproduktor") | list %]
[% macro pocka_na_hlasenie() %]
- wait_template: "{{ not is_state('script.redimo_domov_povedz', 'on') }}"
  timeout: 900
  continue_on_timeout: true
[% endmacro %]
# Modul tv, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
[% if ns.pohyb %]
  redimo_domov_tv_vypni_prazdnu:
    name: "Vypnúť televízor v prázdnej izbe"
    icon: mdi:television-off
[% endif %]
[% for tv in televizory %]
[% set k = tv.split(".")[1] %]
[% set poradie = " " ~ loop.index if televizory | length > 1 else "" %]
  redimo_domov_tv_vypnut_[[ k ]]:
    name: [[ ("Televízor" ~ poradie ~ ": čaká odložené vypnutie") | y ]]
    icon: mdi:timer-outline
  redimo_domov_tv_stisene_[[ k ]]:
    name: [[ ("Televízor" ~ poradie ~ ": stíšený pri rozhovore") | y ]]
    icon: mdi:volume-low
[% endfor %]

input_datetime:
[% for tv in televizory %]
[% set k = tv.split(".")[1] %]
[% set poradie = " " ~ loop.index if televizory | length > 1 else "" %]
  redimo_domov_tv_vypnut_[[ k ]]:
    name: [[ ("Televízor" ~ poradie ~ ": kedy sa vypne") | y ]]
    icon: mdi:clock-outline
    has_date: true
    has_time: true
[% if ns.pohyb %]
  redimo_domov_tv_pripomenute_[[ k ]]:
    name: [[ ("Televízor" ~ poradie ~ ": posledné pripomenutie") | y ]]
    icon: mdi:calendar-check
    has_date: true
    has_time: false
[% endif %]
[% endfor %]

# Televízor po vypnutí hlasitosť nehlási, preto si ju dom pamätá sám. Človek to nenastavuje.
input_number:
  redimo_domov_tv_cakanie:
    name: "Ako dlho počkať na zapnutie televízora"
    min: 15
    max: 90
    step: 1
    unit_of_measurement: s
[% for tv in televizory %]
[% set k = tv.split(".")[1] %]
[% set poradie = " " ~ loop.index if televizory | length > 1 else "" %]
[% for druh, nazov in [("povodna", "pôvodná hlasitosť"), ("stisena", "stíšená hlasitosť")] %]
  redimo_domov_tv_[[ druh ]]_[[ k ]]:
    name: [[ ("Televízor" ~ poradie ~ ": " ~ nazov) | y ]]
    icon: mdi:volume-medium
    min: 0
    max: 1
    step: 0.01
    mode: box
[% endfor %]
[% endfor %]

[% set sleduje = suhlas("tv_pozeranie") %]
[% if sleduje %]
recorder:
  exclude:
    entities: [sensor.redimo_domov_tv_pozeranie]

[# Rovnaký výpočet pre stav domu aj jednotlivé izby. Bez názvu relácie a bez zoznamu minulých stavov. #]
[% macro pozeranie() %]
{%- set z = this.attributes.get('televizory') or {} -%}
{%- set ns = namespace(tv={}) -%}
{%- set t = now().timestamp() -%}
{%- for e in [[ televizory | y ]] -%}
{%- set s, p = states[e], z.get(e, {}) -%}
{%- set stav = states(e) -%}
{%- set pred = p.get('stav', 'neviem') -%}
{%- set app = state_attr(e, 'app_id') or state_attr(e, 'source') or '' -%}
{%- set ina = app and p.get('app') and app != p.app -%}
{%- set od = p.get('zmena') or t if ina else 0 -%}
{%- set chyba = (p.get('vypadok') or t) if stav in ['unknown', 'unavailable'] else 0 -%}
{%- set dlzka = state_attr(e, 'media_duration') | float(0) -%}
{%- set koniec = dlzka > 0 and state_attr(e, 'media_position') | float(0) >= 0.9 * dlzka -%}
{%- if chyba -%}
{%- set teraz = pred if 0 <= t - chyba < 120 else 'neviem' -%}
{%- elif stav in ['off', 'standby'] -%}
{%- set teraz = 'vypnuty' -%}
{%- elif t - s.last_reported.timestamp() > 900 -%}
{%- set teraz = 'pozera' -%}
{%- elif ina and t - od < 180 -%}
{%- set teraz = pred -%}
{%- elif stav in ['playing', 'buffering', 'on'] -%}
{%- set teraz = 'pozera' -%}
{%- elif stav in ['idle', 'paused'] -%}
{%- set drzat = stav == 'paused' or (pred == 'pozera' and not ina) -%}
{%- set teraz = 'pozera' if drzat and t - s.last_changed.timestamp() < (120 if koniec or stav == 'idle' else 1200) else 'volny' -%}
{%- else -%}
{%- set teraz = 'neviem' -%}
{%- endif -%}
{%- set caka = ina and t - od < 180 and teraz != 'vypnuty' -%}
{%- set ns.tv = dict(ns.tv, **{e: {'stav': teraz, 'vypadok': chyba, 'zmena': od if caka else 0,
    'app': p.get('app', '') if caka or chyba else ('' if teraz == 'vypnuty' else app)}}) -%}
{%- endfor -%}
[% endmacro %]
[% endif %]
[% if ns.pohyb or sleduje %]
template:
[% endif %]
[% if sleduje %]
  - triggers:
      - trigger: state
        entity_id: [[ televizory | y ]]
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
    sensor:
      - name: "Redimo Domov tv pozeranie"
        unique_id: redimo_domov_tv_pozeranie
        default_entity_id: sensor.redimo_domov_tv_pozeranie
        state: >-
          [[ pozeranie() | trim | indent(10) ]]
          {%- set stavy = ns.tv.values() | map(attribute='stav') | list -%}
          {{ 'pozera' if 'pozera' in stavy else 'neviem' if 'neviem' in stavy else 'volny' if 'volny' in stavy else 'vypnuty' }}
        attributes:
          televizory: >-
            [[ pozeranie() | trim | indent(12) ]]
            {{ ns.tv }}
[% endif %]
[% if ns.pohyb %]
  - binary_sensor:
[% for tv in televizory %]
[% set k = tv.split(".")[1] %]
[% set poradie = " " ~ loop.index if televizory | length > 1 else "" %]
      - name: [[ ("Televízor" ~ poradie ~ " beží v prázdnej izbe") | y ]]
        unique_id: redimo_domov_tv_prazdna_[[ k ]]
        default_entity_id: binary_sensor.redimo_domov_tv_prazdna_[[ k ]]
        icon: mdi:television-shimmer
        delay_on:
          hours: 1
        # Snímač, ktorý neodpovedá, neznamená prázdnu izbu.
        state: >-
          {%- set snimace = [[ ns.pohyb | y ]].get(area_id('[[ tv ]]'), []) -%}
          {{ states('[[ tv ]]') not in [[ nebezi | y ]] and snimace | length > 0
             and snimace | reject('is_state', 'off') | list | length == 0 }}
[% endfor %]

[% endif %]
script:
  redimo_domov_tv_povel:
    alias: "Ovládanie televízora"
    description: >-
      Zapne, vypne, stíši alebo zosilní televízor, nastaví hlasitosť a zdroj, zastaví prehrávanie alebo zistí, čo beží.
      Vráti vetu, ako to dopadlo.
    icon: mdi:television
    mode: queued
    max: 5
    fields:
      povel:
        name: "Povel"
        description: >-
          Čo urobiť: zapni, vypni, vypni_o (vypne po zadaných minútach), stis, zosilni, hlasitost, zastav, pokracuj, zdroj
          (prepne vstup alebo aplikáciu), stav (čo v televízore beží).
        required: true
        example: "vypni"
        selector:
          select:
            options: ["zapni", "vypni", "vypni_o", "stis", "zosilni", "hlasitost", "zastav", "pokracuj", "zdroj", "stav"]
      cislo:
        name: "Číslo"
        description: "Pri povele hlasitost hlasitosť 0 až 100, pri povele vypni_o počet minút 1 až 720. Inak sa vynechá."
        example: 20
        selector:
          number:
            min: 0
            max: 720
            mode: box
      zdroj:
        name: "Zdroj"
        description: "Len pri povele zdroj: názov vstupu alebo aplikácie, napríklad HDMI 2."
        example: "HDMI 2"
        selector:
          text:
      miestnost:
        name: "Miestnosť"
        description: >-
          Izba televízora, o ktorom človek hovorí, inak izba, v ktorej práve je. Bez hodnoty, alebo keď v nej televízor nie je,
          platí povel pre prvý televízor.
        example: "Obývačka"
        selector:
          text:
    variables:
      co: "{{ povel | default('', true) | string | trim | lower }}"
      kolko: "{{ cislo | default(-1) | int(-1) }}"
      ktory: "{{ zdroj | default('', true) | string | trim }}"
      oblast: >-
        {%- set m = miestnost | default('', true) | string | trim -%}
        {{ (area_id(m) if m else '') or m }}
      televizor: >-
        {%- set ns = namespace(tv='') -%}
        {%- for t in [[ televizory | y ]] if oblast and area_id(t) == oblast -%}{%- set ns.tv = ns.tv or t -%}{%- endfor -%}
        {{ ns.tv or '[[ televizory[0] ]]' }}
      rozumiem: >-
        {{ co in ['zapni', 'vypni', 'vypni_o', 'stis', 'zosilni', 'hlasitost', 'zastav', 'pokracuj', 'zdroj', 'stav']
           and (co != 'hlasitost' or 0 <= kolko <= 100) and (co != 'vypni_o' or 1 <= kolko <= 720)
           and (co != 'zdroj' or ktory != '') }}
    sequence:
      - if: "{{ not rozumiem }}"
        then:
          - variables:
              vysledok: {ok: false, veta: "Tomu som nerozumela."}
          - stop: "Neznámy povel."
            response_variable: vysledok
      # Každý televízor má vlastnú vetvu. Skript, ktorý vyberá cieľ šablónou, by strážca hlasu z ponuky stiahol.
      - choose:
[% for tv in televizory %]
          - conditions: "{{ televizor == '[[ tv ]]' }}"
            sequence:
              - action: script.redimo_domov_tv_urob_[[ tv.split(".")[1] ]]
                data:
                  povel: "{{ co }}"
                  cislo: "{{ kolko }}"
                  zdroj: "{{ ktory }}"
                response_variable: vysledok
              - stop: "Hotovo."
                response_variable: vysledok
[% endfor %]

[% for tv in televizory %]
[% set k = tv.split(".")[1] %]
[% set poradie = " " ~ loop.index if televizory | length > 1 else "" %]
[% set snimac = siet[loop.index0] if loop.index0 < siet | length else "" %]
  redimo_domov_tv_dobeh_[[ k ]]:
    alias: [[ ("Redimo Domov: over zapnutie televízora" ~ poradie) | y ]]
    mode: single
    sequence:
      - wait_template: >-
          {{ states('[[ tv ]]') not in [[ nebezi | y ]] }}
        timeout: "{{ [sekundy | int(75), 75] | min }}"
        continue_on_timeout: true
      - action: script.redimo_domov_napis
        data:
          text: >-
            {{ 'Televízor sa už zapol.' if states('[[ tv ]]') not in [[ nebezi | y ]]
               else 'Televízor sa neozval. Skontrolujte napájanie a pripojenie ovládača.' }}

  redimo_domov_tv_urob_[[ k ]]:
    alias: [[ ("Redimo Domov: povel pre televízor" ~ poradie) | y ]]
    mode: queued
    max: 5
    sequence:
      # Stav sa číta až tu, keď je povel na rade, nie keď príde.
      - variables:
          stav: "{{ states('[[ tv ]]') }}"
          vypnuty: "{{ stav in ['off', 'standby'] }}"
          mrtvy: "{{ stav in ['unavailable', 'unknown'] }}"
          bezi: "{{ not vypnuty and not mrtvy }}"
          vie: "{{ state_attr('[[ tv ]]', 'supported_features') | int(0) }}"
          pocet: "{{ cislo | default(-1) | int(-1) }}"
          kedy: "{{ (now() + timedelta(minutes=pocet)).strftime('%Y-%m-%d %H:%M:%S') }}"
          cakalo: "{{ is_state('input_boolean.redimo_domov_tv_vypnut_[[ k ]]', 'on') }}"
          stlmeny: "{{ state_attr('[[ tv ]]', 'is_volume_muted') == true }}"
          zvuk: "{{ state_attr('[[ tv ]]', 'volume_level') | float(-1) }}"
          povodna: "{{ states('input_number.redimo_domov_tv_povodna_[[ k ]]') | float(-1) }}"
          stisena: "{{ states('input_number.redimo_domov_tv_stisena_[[ k ]]') | float(-1) }}"
          # Počas rozhovoru je televízor stíšený, polovica sa ráta z hlasitosti pred ním.
          zaklad: >-
            {{ povodna if is_state('input_boolean.redimo_domov_tv_stisene_[[ k ]]', 'on') and zvuk >= 0
               and ([[ nasa() | trim ]]) else zvuk }}
          ciel: >-
            {{ (pocet / 100 if povel == 'hlasitost' else ([zaklad + 0.1, 1] | min if povel == 'zosilni' else zaklad / 2)) | round(3) }}
          meno: >-
            [[ meno(tv) | trim | indent(12) ]]
          velke: "T{{ meno[1:] }}"
[% if zapnutie %]
          zapina: >-
            {%- set moja = area_id('[[ tv ]]') -%}
            {%- set ns = namespace(z='', izby=[]) -%}
            {%- for t in [[ televizory | y ]] -%}{%- set ns.izby = ns.izby + [area_id(t)] -%}{%- endfor -%}
            {%- for z in [[ zapnutie | y ]] -%}
            {%- set izba = area_id(z) -%}
            {%- if (izba and izba == moja)[% if loop.first %] or not izba or izba not in ns.izby[% endif %] -%}
            {%- set ns.z = ns.z or z -%}
            {%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
[% else %]
          zapina: ""
[% endif %]
          zdroje: >-
            {%- macro norma(text) -%}
            {%- set n = namespace(t=text | string | replace('+', 'plus') | slugify | replace('_', '')) -%}
            {%- for slova, c in [('jeden|jedna|jednotka', '1'), ('dva|dvojka', '2'), ('tri|trojka', '3'),
                                 ('styri|stvorka', '4')] -%}
            {%- set n.t = n.t | regex_replace('hdmi(' ~ slova ~ ')', 'hdmi' ~ c) -%}
            {%- endfor -%}
            {{- n.t -}}
            {%- endmacro -%}
            {%- set ns = namespace(presne=[], cast=[]) -%}
            {%- if povel == 'zdroj' -%}
            {%- set hladam = norma(zdroj | default('', true)) -%}
            {%- for z in state_attr('[[ tv ]]', 'source_list') or [] -%}
            {%- if norma(z) == hladam -%}{%- set ns.presne = ns.presne + [z] -%}
            {%- elif hladam in norma(z) -%}{%- set ns.cast = ns.cast + [z] -%}{%- endif -%}
            {%- endfor -%}
            {%- endif -%}
            {{ ns.presne or ns.cast }}
          # Čím sa povel vykoná. Prázdne znamená, že to televízor nevie.
          ako: >-
            {%- if povel == 'zapni' -%}
            {{ zapina if zapina and not is_state(zapina, 'unavailable')
               else ('zapni' if vie | bitwise_and(128) and stav != 'unavailable' else '') }}
            {%- elif povel in ['vypni', 'vypni_o'] -%}{{ povel if vie | bitwise_and(256) else '' }}
            {%- elif vie | bitwise_and(4) and (povel == 'hlasitost' or (povel in ['stis', 'zosilni'] and zaklad >= 0)) -%}hlasitost
            {%- elif povel == 'zosilni' -%}{{ 'krok_hore' if vie | bitwise_and(1024) else ('odtlm' if vie | bitwise_and(8) and stlmeny else '') }}
            {%- elif povel == 'stis' -%}{{ 'krok' if vie | bitwise_and(1024) else ('stlm' if vie | bitwise_and(8) else '') }}
            {%- elif povel == 'zastav' -%}{{ 'pauza' if vie | bitwise_and(1) else ('stop' if vie | bitwise_and(4096) else '') }}
            {%- elif povel == 'pokracuj' -%}{{ 'prehraj' if vie | bitwise_and(16384) else '' }}
            {%- elif povel == 'zdroj' and vie | bitwise_and(2048) and state_attr('[[ tv ]]', 'source_list') -%}zdroj
            {%- endif -%}
          rozpor: >-
            [[ rozpor(tv, snimac, "ako") | trim | indent(12) ]]
          cakanie: "{{ ([states('input_number.redimo_domov_tv_cakanie') | int(90), 90] | min) - 15 }}"
          # Zo stavu „on“ sa zastavenie overiť nedá a bez hlásenej hlasitosti ani stíšenie, preto sa zbytočne nečaká.
          overit: >-
            {{ not (povel == 'zastav' and stav not in ['playing', 'buffering']) and not (ako in ['krok', 'krok_hore'] and zvuk < 0) }}
          uz_plati: >-
            {{ (povel == 'zapni' and bezi) or (povel == 'vypni' and vypnuty) or povel == 'stav'
               or (povel == 'zosilni' and bezi and not stlmeny and zaklad >= 1)
               or (povel == 'zastav' and stav in ['paused', 'idle']) or (povel == 'pokracuj' and stav == 'playing') }}
          # Odpoveď, pri ktorej sa televízoru nič neposiela.
          hned: >-
            {%- if povel == 'zapni' and bezi -%}{{ velke }} už je zapnutý.{{ ' Sám sa už nevypne.' if cakalo else '' }}
            {%- elif povel == 'zapni' and is_state('script.redimo_domov_tv_dobeh_[[ k ]]', 'on') -%}Ešte čakám na zapnutie televízora.
            {%- elif povel == 'zapni' and ako and rozpor -%}Neviem potvrdiť, že je televízor vypnutý. Skontrolujte jeho pripojenie.
            {%- elif povel == 'zapni' and ako -%}
            {%- elif povel == 'zapni' and zapina -%}{{ velke }} teraz zapnúť neviem, to, čím sa zapína, sa neozýva.
            {%- elif povel == 'zapni' -%}{{ velke }} {{ 'sa neozýva a na diaľku ho' if mrtvy else 'na diaľku' }} zapnúť neviem.
            {%- elif vypnuty -%}{{ velke }} je vypnutý.
            {%- elif mrtvy -%}{{ velke }} sa neozýva. Možno je vypnutý alebo odpojený od siete.
            {%- elif povel == 'stav' -%}
            {%- set diel = [state_attr('[[ tv ]]', 'media_series_title'), state_attr('[[ tv ]]', 'media_title')] -%}
            {%- set co = diel | select | join(', ') or state_attr('[[ tv ]]', 'app_name') or state_attr('[[ tv ]]', 'source') -%}
            {%- if co -%}
            V {{ meno | replace('televízor', 'televízore') }} {{ 'je pozastavené' if stav == 'paused' else 'beží' }} {{ co }}.
            {%- else -%}{{ velke }} je zapnutý, ale čo v ňom beží, nehlási.
            {%- endif -%}
            {%- elif povel == 'zastav' and uz_plati -%}V televízore teraz nič nehrá.
            {%- elif povel == 'pokracuj' and uz_plati -%}{{ velke }} už hrá.
            {%- elif povel == 'zosilni' and uz_plati -%}{{ velke }} už hrá naplno.
            {%- elif not ako -%}Toto televízor na diaľku nevie.
            {%- elif povel == 'zdroj' and not zdroje -%}Taký zdroj televízor nemá.
            {%- elif povel == 'zdroj' and zdroje | length > 1 -%}Takých zdrojov je viac, treba povedať celý názov.
            {%- endif -%}
      - if: "{{ povel == 'zapni' }}"
        then:
          - action: input_boolean.turn_off
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_tv_vypnut_[[ k ]]
      - if: "{{ hned != '' }}"
        then:
          - variables:
              vysledok: {ok: "{{ uz_plati }}", veta: "{{ hned }}"}
          - stop: "Hotovo."
            response_variable: vysledok
      - if: "{{ ako == 'vypni_o' }}"
        then:
          - action: input_datetime.set_datetime
            continue_on_error: true
            target:
              entity_id: input_datetime.redimo_domov_tv_vypnut_[[ k ]]
            data:
              datetime: "{{ kedy }}"
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_tv_vypnut_[[ k ]]
        else:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_tv_posli_[[ k ]]
            data:
              variables:
                sposob: "{{ ako }}"
                hlasitost: "{{ ciel }}"
                vstup: "{{ zdroje | first | default('') }}"
      # Hlasitosť určil človek, po rozhovore sa už nevracia. Číslo má byť aj počuť, polovica stlmeného nie.
      - if: "{{ ako == 'hlasitost' }}"
        then:
          - action: input_boolean.turn_off
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_tv_stisene_[[ k ]]
          - if: "{{ povel in ['hlasitost', 'zosilni'] and stlmeny and vie | bitwise_and(8) > 0 }}"
            then:
              - action: script.turn_on
                continue_on_error: true
                target:
                  entity_id: script.redimo_domov_tv_posli_[[ k ]]
                data:
                  variables:
                    sposob: odtlm
      - if: "{{ overit }}"
        then:
          - wait_template: >-
              [[ splnene(tv, k) | trim | indent(14) ]]
            timeout: 7
            continue_on_timeout: true
          - variables:
              potvrdene: >-
                [[ splnene(tv, k) | trim | indent(16) ]]
          # Niektorý televízor hlási zmenu, až keď sa ho dom opýta.
          - if: "{{ not potvrdene }}"
            then:
              - action: script.turn_on
                continue_on_error: true
                target:
                  entity_id: script.redimo_domov_tv_posli_[[ k ]]
                data:
                  variables:
                    sposob: obnov
              - wait_template: >-
                  [[ splnene(tv, k) | trim | indent(18) ]]
                timeout: 8
                continue_on_timeout: true
      - variables:
          splnil: >-
            [[ splnene(tv, k) | trim | indent(12) ]]
      - if: "{{ not splnil and povel == 'zapni' and cakanie > 0 }}"
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_tv_dobeh_[[ k ]]
            data:
              variables:
                sekundy: "{{ cakanie }}"
      - if: "{{ splnil and povel == 'vypni' }}"
        then:
          - action: input_boolean.turn_off
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_tv_vypnut_[[ k ]]
      - variables:
          vysledok:
            ok: "{{ splnil }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import cas_slovom, cislo_slovom -%}
              {%- if not splnil -%}
              {{ 'Vypnutie sa mi nepodarilo naplánovať.' if povel == 'vypni_o'
                 else 'Povel na zapnutie som poslala, ale televízor sa zatiaľ neozval.' if povel == 'zapni'
                 else 'Povel som poslala, ale televízor ho nepotvrdil.' }}
              {%- elif povel == 'zapni' -%}Zapla som {{ meno }}.
              {%- elif povel == 'vypni' -%}Vypla som {{ meno }}.
              {%- elif povel == 'vypni_o' -%}{{ velke }} vypnem {{ cas_slovom(kedy, 'o') }}.
              {%- elif povel == 'stis' -%}Stíšila som {{ meno }}.
              {%- elif povel == 'zosilni' -%}Zosilnila som {{ meno }}.
              {%- elif povel == 'hlasitost' -%}Hlasitosť televízora je {{ cislo_slovom(pocet) }}.
              {%- elif povel == 'zastav' -%}Zastavila som to.
              {%- elif povel == 'pokracuj' -%}Pokračujem.
              {%- elif povel == 'zdroj' -%}Prepla som na {{ zdroje[0] }}.
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  # Jeden povel. Beží na pozadí: televízor, ktorý neodpovedá alebo hlási vlastnú chybu, by inak odpoveď zdržal alebo zhodil.
  redimo_domov_tv_posli_[[ k ]]:
    alias: [[ ("Redimo Domov: odošli povel televízoru" ~ poradie) | y ]]
    mode: parallel
    max: 10
    sequence:
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_prehravaca %}{{ not poplach_prehravaca() }}"
      - choose:
[# Dva povely naraz by prepínací ovládač znova vypli, preto sa použije len jeden spôsob. #]
[% for z in zapnutie %]
          - conditions: "{{ sposob == '[[ z ]]' }}"
            sequence:
              - condition: template
                value_template: >-
                  {%- set dokaz -%}
                  [[ rozpor(tv, snimac, "sposob") | trim | indent(18) ]]
                  {%- endset -%}
                  {{ dokaz | trim == 'False' and states('[[ tv ]]') in [[ nebezi | y ]] }}
              - action: [[ z.split(".")[0] ]].turn_on
                target:
                  entity_id: [[ z ]]
[% endfor %]
[% for sposob, sluzba in [("zapni", "turn_on"), ("vypni", "turn_off"), ("pauza", "media_pause"), ("stop", "media_stop"),
                          ("prehraj", "media_play")] %]
          - conditions: "{{ sposob == '[[ sposob ]]' }}"
            sequence:
              - action: media_player.[[ sluzba ]]
                target:
                  entity_id: [[ tv ]]
[% endfor %]
          - conditions: "{{ sposob == 'hlasitost' }}"
            sequence:
              - action: media_player.volume_set
                target:
                  entity_id: [[ tv ]]
                data:
                  volume_level: "{{ hlasitost }}"
[% for sposob, sluzba in [("krok", "volume_down"), ("krok_hore", "volume_up")] %]
          - conditions: "{{ sposob == '[[ sposob ]]' }}"
            sequence:
              - repeat:
                  count: 3
                  sequence:
                    - action: media_player.[[ sluzba ]]
                      target:
                        entity_id: [[ tv ]]
[% endfor %]
          - conditions: "{{ sposob in ['stlm', 'odtlm'] }}"
            sequence:
              - action: media_player.volume_mute
                target:
                  entity_id: [[ tv ]]
                data:
                  is_volume_muted: "{{ sposob == 'stlm' }}"
          - conditions: "{{ sposob == 'zdroj' }}"
            sequence:
              - action: media_player.select_source
                target:
                  entity_id: [[ tv ]]
                data:
                  source: "{{ vstup }}"
          - conditions: "{{ sposob == 'obnov' }}"
            sequence:
              - action: homeassistant.update_entity
                target:
                  entity_id: [[ tv ]]

[% endfor %]

[% set miesta = namespace(satelity={}, izby={}) %]
[% for m in profil.miestnosti if m.oblast_ha %]
[% set _ = miesta.izby.update({m.oblast_ha: m.id}) %]
[% if m.satelit %]
[% set _ = miesta.satelity.update({m.satelit: m.oblast_ha}) %]
[% endif %]
[% endfor %]
automation:
[% for z in zapnutie %]
  - id: redimo_domov_tv_ovladac_[[ loop.index ]]
    alias: "Televízor: výpadok ovládača [[ loop.index ]]"
    triggers:
      - trigger: state
        entity_id: [[ z ]]
        to: unavailable
        for: "00:02:00"
    actions:
      - action: script.redimo_domov_napis
        data:
          text: "Ovládač televízora sa neozýva. Skontrolujte jeho napájanie a pripojenie k sieti."
[% endfor %]
[% for tv in televizory %]
[% set k = tv.split(".")[1] %]
[% set poradie = " " ~ loop.index if televizory | length > 1 else "" %]
[% if miesta.satelity %]
  - id: redimo_domov_tv_stis_[[ k ]]
    alias: [[ ("Televízor" ~ poradie ~ ": stíšiť pri rozhovore") | y ]]
    description: "Keď asistentka v izbe počúva alebo hovorí, stíši televízor."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ miesta.satelity.keys() | list | y ]]
        to: ["listening", "processing", "responding"]
    variables:
      zvuk: "{{ state_attr('[[ tv ]]', 'volume_level') | float(-1) }}"
      ciel: "{{ (zvuk * 0.3) | round(3) }}"
    conditions:
      - >-
        {{ [[ miesta.satelity | y ]].get(trigger.entity_id) == area_id('[[ tv ]]') }}
      - >-
        {{ states('[[ tv ]]') not in [[ (nebezi + ["paused"]) | y ]] }}
      - "{{ state_attr('[[ tv ]]', 'supported_features') | int(0) | bitwise_and(4) > 0 }}"
      - "{{ state_attr('[[ tv ]]', 'is_volume_muted') != true and zvuk >= 0.06 }}"
      - "{{ is_state('input_boolean.redimo_domov_tv_stisene_[[ k ]]', 'off') }}"
    actions:
      # Najprv sa zapíše pôvodná hlasitosť, po výpadku by ju už nebolo odkiaľ vrátiť. Keď sa zápis nepodarí, nestíši sa.
      - action: input_number.set_value
        target:
          entity_id: input_number.redimo_domov_tv_povodna_[[ k ]]
        data:
          value: "{{ zvuk }}"
      - action: input_number.set_value
        target:
          entity_id: input_number.redimo_domov_tv_stisena_[[ k ]]
        data:
          value: "{{ ciel }}"
      - action: input_boolean.turn_on
        target:
          entity_id: input_boolean.redimo_domov_tv_stisene_[[ k ]]
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_tv_posli_[[ k ]]
        data:
          variables:
            sposob: hlasitost
            hlasitost: "{{ ciel }}"
      - wait_template: "{{ (state_attr('[[ tv ]]', 'volume_level') | float(-1) - ciel) | abs | round(3) <= 0.01 }}"
        timeout: 3
        continue_on_timeout: true
      # Televízor si hlasitosť zaokrúhľuje po svojom. Kým hlási starú alebo vyššiu, ostáva zapísaný cieľ.
      - variables:
          teraz: "{{ state_attr('[[ tv ]]', 'volume_level') | float(-1) }}"
      - if: "{{ 0 <= teraz < zvuk - 0.005 }}"
        then:
          - action: input_number.set_value
            continue_on_error: true
            target:
              entity_id: input_number.redimo_domov_tv_stisena_[[ k ]]
            data:
              value: "{{ teraz }}"

  - id: redimo_domov_tv_vrat_[[ k ]]
    alias: [[ ("Televízor" ~ poradie ~ ": vrátiť hlasitosť") | y ]]
    description: >-
      Po rozhovore vráti hlasitosť. Keď ju medzitým zmenil človek, nechá jeho hodnotu. Keď televízor neposlúchne, skúša to
      ešte tri minúty.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ miesta.satelity.keys() | list | y ]]
        to: ["idle", "unavailable", "unknown"]
        # Predstavenie asistentky prichádza dve sekundy po rozhovore. Hlasitosť by sa pred ním zbytočne vrátila.
        for:
          seconds: 3
      - trigger: state
        entity_id: [[ tv ]]
        from: [[ nebezi | y ]]
        for:
          seconds: 5
      - trigger: homeassistant
        event: start
      - trigger: time_pattern
        minutes: "/1"
    variables:
      zvuk: "{{ state_attr('[[ tv ]]', 'volume_level') | float(-1) }}"
      povodna: "{{ states('input_number.redimo_domov_tv_povodna_[[ k ]]') | float(-1) }}"
      stisena: "{{ states('input_number.redimo_domov_tv_stisena_[[ k ]]') | float(-1) }}"
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_tv_stisene_[[ k ]]', 'on') }}"
      - >-
        {{ states('[[ tv ]]') not in [[ nebezi | y ]] }}
      # Nulu hlási aj televízor, ktorý sa práve zapína a svoju hlasitosť ešte nepozná.
      - "{{ zvuk > 0 and state_attr('[[ tv ]]', 'is_volume_muted') != true }}"
      - >-
        {%- set ns = namespace(rozhovor=false) -%}
        {%- for s, oblast in [[ miesta.satelity | y ]].items() if oblast == area_id('[[ tv ]]')
            and states(s) in ['listening', 'processing', 'responding'] -%}
        {%- set ns.rozhovor = true -%}
        {%- endfor -%}
        {{ not ns.rozhovor }}
    actions:
      - if: "{{ povodna > 0 and ([[ nasa() | trim ]]) }}"
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_tv_posli_[[ k ]]
            data:
              variables:
                sposob: hlasitost
                hlasitost: "{{ povodna }}"
          - wait_template: >-
              {{ (state_attr('[[ tv ]]', 'volume_level') | float(-1) - povodna) | abs | round(3) <= 0.02 }}
            timeout: 5
            continue_on_timeout: true
      # Kým sa hlasitosť nevrátila, stíšenie platí ďalej. Inak by dom pri ďalšom rozhovore bral za pôvodnú už stíšenú
      # a televízor by zakaždým stíchol o kus viac. Po troch minútach to vzdá, aby sa nepretláčal s ovládačom.
      - variables:
          zvuk: "{{ state_attr('[[ tv ]]', 'volume_level') | float(-1) }}"
      - if: >-
          {{ (zvuk - povodna) | abs | round(3) <= 0.02 or (zvuk > 0 and not ([[ nasa() | trim ]]))
             or (now() - [states['input_boolean.redimo_domov_tv_stisene_[[ k ]]'].last_changed,
                          states['[[ tv ]]'].last_changed] | max).total_seconds() > 180 }}
        then:
          - action: input_boolean.turn_off
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_tv_stisene_[[ k ]]

[% endif %]
  - id: redimo_domov_tv_casovac_[[ k ]]
    alias: [[ ("Televízor" ~ poradie ~ ": odložené vypnutie") | y ]]
    description: "Vypne televízor v dohodnutom čase. Po výpadku to dobehne najviac do pol hodiny."
    mode: restart
    triggers:
      - trigger: time
        at: input_datetime.redimo_domov_tv_vypnut_[[ k ]]
      - trigger: homeassistant
        event: start
    variables:
      cas: "{{ states('input_datetime.redimo_domov_tv_vypnut_[[ k ]]') }}"
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_tv_vypnut_[[ k ]]', 'on') }}"
      # Zmeškať sa dá len výpadkom. Spúšťač času príde načas, aj keď sa v tú noc posunuli hodiny.
      - "{{ trigger.platform == 'time' or cas <= now().strftime('%Y-%m-%d %H:%M:%S') }}"
    actions:
      - if: "{{ trigger.platform == 'time' or cas >= (now() - timedelta(minutes=30)).strftime('%Y-%m-%d %H:%M:%S') }}"
        then:
          # Po štarte sa televízor hlási neskôr. Človek môže vypnutie medzitým zrušiť alebo posunúť.
          - wait_template: >-
              {{ states('[[ tv ]]') not in ['unavailable', 'unknown']
                 or not is_state('input_boolean.redimo_domov_tv_vypnut_[[ k ]]', 'on')
                 or states('input_datetime.redimo_domov_tv_vypnut_[[ k ]]') != cas }}
            timeout:
              minutes: 2
            continue_on_timeout: true
[% if tv in hovoria %]
          [[ pocka_na_hlasenie() | trim | indent(10) ]]
[% endif %]
          - if: >-
              {{ states('[[ tv ]]') not in [[ nebezi | y ]]
                 and is_state('input_boolean.redimo_domov_tv_vypnut_[[ k ]]', 'on')
                 and states('input_datetime.redimo_domov_tv_vypnut_[[ k ]]') == cas }}
            then:
              - variables:
                  vysledok: {ok: false}
              - action: script.redimo_domov_tv_urob_[[ k ]]
                continue_on_error: true
                data:
                  povel: vypni
                response_variable: vysledok
              - if: "{{ not (vysledok is mapping and vysledok.ok) }}"
                then:
                  # Na pozadí, aby po chybe hlásenia neostalo vypnutie naveky odložené.
                  - action: script.turn_on
                    continue_on_error: true
                    target:
                      entity_id: script.redimo_domov_povedz
                    data:
                      variables:
                        bez_odkladu: true
                        text: "Televízor sa mal vypnúť, ale nepotvrdil to."
                        miestnost: >-
                          {{ [[ miesta.izby | y ]].get(area_id('[[ tv ]]'), 'dom') }}
      # Nový čas, ktorý človek zadal počas vypínania, ostáva v platnosti.
      - if: "{{ states('input_datetime.redimo_domov_tv_vypnut_[[ k ]]') == cas }}"
        then:
          - action: input_boolean.turn_off
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_tv_vypnut_[[ k ]]

  - id: redimo_domov_tv_casovac_zrus_[[ k ]]
    alias: [[ ("Televízor" ~ poradie ~ ": zrušiť odložené vypnutie") | y ]]
    description: "Keď je televízor minútu vypnutý, odložené vypnutie neplatí. Krátky výpadok siete ho nezruší."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ tv ]]
        to: ["off", "standby"]
        for:
          minutes: 1
      - trigger: state
        entity_id: [[ tv ]]
        to: "unavailable"
        for:
          minutes: 10
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_tv_vypnut_[[ k ]]', 'on') }}"
    actions:
      - action: input_boolean.turn_off
        continue_on_error: true
        target:
          entity_id: input_boolean.redimo_domov_tv_vypnut_[[ k ]]

[% if ns.pohyb %]
  - id: redimo_domov_tv_prazdna_[[ k ]]
    alias: [[ ("Televízor" ~ poradie ~ ": beží v prázdnej izbe") | y ]]
    description: "Večer raz pripomenie televízor v prázdnej izbe. Vypne ho, len keď si to človek zapol, a vopred to povie."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: binary_sensor.redimo_domov_tv_prazdna_[[ k ]]
        to: "on"
      - trigger: time_pattern
        minutes: "/15"
    variables:
      meno: >-
        [[ meno(tv) | trim | indent(8) ]]
      vypnut: "{{ is_state('input_boolean.redimo_domov_tv_vypni_prazdnu', 'on') }}"
    conditions:
      - "{{ now().hour >= 18 }}"
      - "{{ is_state('binary_sensor.redimo_domov_tv_prazdna_[[ k ]]', 'on') }}"
      - "{{ states('input_datetime.redimo_domov_tv_pripomenute_[[ k ]]') != now().strftime('%Y-%m-%d') }}"
    actions:
      # Kto pri filme sedí bez pohnutia, toho snímač nevidí. Preto sa netvrdí, že v izbe nikto nie je, a pred vypnutím sa čaká.
      - variables:
          odpoved: {povedane: false, napisane: false}
          veta: >-
            T{{ meno[1:] }} beží už aspoň hodinu a v izbe sa nikto nehýbe.{{ ' O dve minúty ho vypnem. ' ~ [[ pohnite | y ]]
            if vypnut else '' }}
      - action: script.redimo_domov_povedz
        continue_on_error: true
        data:
          bez_odkladu: true
          text: "{{ veta }}"
          miestnost: dom
        response_variable: odpoved
      # V prázdnom dome hlas nikto nepočuje.
      - if: >-
          {% from 'redimo_domov.jinja' import niekto_doma %}{{ odpoved is mapping and odpoved.povedane
             and niekto_doma() != 'true' }}
        then:
          - action: script.redimo_domov_napis
            continue_on_error: true
            data:
              text: "{{ veta }}"
      # Správa, ktorá neodišla, sa o štvrť hodiny skúsi znova. Bez nej sa ani nič nevypína.
      - condition: template
        value_template: "{{ odpoved is mapping and (odpoved.povedane or odpoved.napisane) }}"
      - action: input_datetime.set_datetime
        continue_on_error: true
        target:
          entity_id: input_datetime.redimo_domov_tv_pripomenute_[[ k ]]
        data:
          date: "{{ now().strftime('%Y-%m-%d') }}"
      - condition: template
        value_template: "{{ vypnut }}"
      - wait_template: "{{ not is_state('binary_sensor.redimo_domov_tv_prazdna_[[ k ]]', 'on') }}"
        timeout:
          minutes: 2
        continue_on_timeout: true
[% if tv in hovoria %]
      [[ pocka_na_hlasenie() | trim | indent(6) ]]
[% endif %]
      - condition: template
        value_template: >-
          {{ is_state('binary_sensor.redimo_domov_tv_prazdna_[[ k ]]', 'on')
             and is_state('input_boolean.redimo_domov_tv_vypni_prazdnu', 'on') }}
      - variables:
          vysledok: {ok: false}
      - action: script.redimo_domov_tv_urob_[[ k ]]
        continue_on_error: true
        data:
          povel: vypni
        response_variable: vysledok
      - condition: template
        value_template: "{{ not (vysledok is mapping and vysledok.ok) }}"
      - action: script.redimo_domov_povedz
        data:
          bez_odkladu: true
          text: "T{{ meno[1:] }} sa mi nepodarilo vypnúť."
          miestnost: dom

[% endif %]
[% endfor %]
intent_script:
[% for zamer, povel, pole, slot in [("Zapni", "zapni", "", ""), ("Vypni", "vypni", "", ""),
                                    ("VypniO", "vypni_o", "cislo", "minuty"), ("Stis", "stis", "", ""),
                                    ("Zosilni", "zosilni", "", ""),
                                    ("Hlasitost", "hlasitost", "cislo", "hlasitost"), ("Zastav", "zastav", "", ""),
                                    ("Pokracuj", "pokracuj", "", ""), ("Zdroj", "zdroj", "zdroj", "zdroj"),
                                    ("Stav", "stav", "", "")] %]
  [[ ("RedimoDomovTv" ~ zamer) | y ]]:
    action:
      - action: script.redimo_domov_tv_povel
        data:
          povel: [[ povel ]]
[% if pole %]
          [[ pole ]]: "{{ [[ slot ]] }}"
[% endif %]
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Povel pre televízor sa mi nepodaril.' }}"
[% endfor %]
