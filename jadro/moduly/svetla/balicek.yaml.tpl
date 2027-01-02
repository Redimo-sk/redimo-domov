[# Roly: svetla.<izba> svetlá a vypínače, svetla.pohyb_<izba> snímače pohybu, svetla.jas_<izba> snímač jasu,
   svetla.nezhasinat čo má svietiť, aj keď sa zhasína celý dom. #]
[% set ns = namespace(pohyb={}, izby={}, jas=false, osoby=[], vsetci=true) %]
[% for m in profil.miestnosti %]
[% set _ = ns.izby.update({m.id: m.oblast_ha or ""}) %]
[% endfor %]
[% for m in profil.miestnosti if roly("svetla.pohyb_" ~ m.id) %]
[% set _ = ns.pohyb.update({m.id: roly("svetla.pohyb_" ~ m.id)}) %]
[% set ns.jas = ns.jas or rola("svetla.jas_" ~ m.id) is not none %]
[% endfor %]
[% for o in profil.osoby if o.rola != "host" %]
[% set ns.vsetci = ns.vsetci and o.pritomnost is not none %]
[% endfor %]
[# Prázdny dom rieši modul odchod, keď je nasadený: pozerá aj na televízor a po omyle svetlá vráti. #]
[% set prazdny_dom = ns.vsetci and not modul("odchod") %]
[% set nechat = roly("svetla.nezhasinat") %]
[# Smie dom sám zhasínať? Jediné miesto tých podmienok: používajú ich automatizácie aj skúška nanečisto. Vstup cas je chvíľa vo
   tvare 2026-01-15T01:00, prázdny text je teraz. „Dnes nezhasínaj“ (redimo_domov.jinja, vypnute_dnes) platí do štvrtej ráno. #]
[% macro smie_zhasinat(cas="''") %]{% from 'redimo_domov.jinja' import vypnute_dnes %}{{ vypnute_dnes('zhasinanie', [[ cas | safe ]]) != 'true' }}[% endmacro %]
[% macro noc_zhasina(cas="''") %]{% from 'redimo_domov.jinja' import vypnute_dnes %}{{ is_state('input_boolean.redimo_domov_svetla_noc', 'on') and vypnute_dnes('zhasinanie', [[ cas | safe ]]) != 'true' }}[% endmacro %]
[% macro prazdny_zhasina(cas="''") %]{% from 'redimo_domov.jinja' import vypnute_dnes %}{{ is_state('input_boolean.redimo_domov_svetla_prazdny_dom', 'on') and vypnute_dnes('zhasinanie', [[ cas | safe ]]) != 'true' }}[% endmacro %]
[# Citlivé zariadenie z profilu (ohrev, zámok, ventil) nepatrí do scény ani medzi ozdobné svetlá, ani keď je v roli. Ozdobné
   svetlá sú len tie, ktoré človek výslovne určil; inú zásuvku dom nezapne. #]
[% set citlive = namespace(z=[]) %]
[% for e, druh in profil.urcene_zariadenia().items() if druh != "bezne" %]
[% set citlive.z = citlive.z + [e] %]
[% endfor %]
[% set ozdobne = roly("svetla.ozdobne") | reject("in", citlive.z) | list %]
[% set denne = roly("svetla.podla_dna") | reject("in", citlive.z) | list %]
[% set televizory = roly("tv.televizory") | list %]
[# Mená scén, ktoré patria iným povelom: celé meno, alebo meno, ktoré začína slovesom povelu („vypni všetko“). #]
[% set rezervovane = ["film", "kino", "filmovy_rezim", "rezim_film", "vsetko", "vsetky", "svetla", "svetlo", "nic", "koniec",
                      "ticho", "tichy_rezim", "dovolenka", "dobru_noc", "dobra_noc", "dobre_rano", "odchod", "odchadzame", "prichod",
                      "noc", "rano", "vecer", "budik", "hudba", "televizor", "telka", "stromcek", "vianocne_svetla",
                      "ozdobne_svetla", "modra", "cervena", "zelena", "zlta", "oranzova", "fialova", "ruzova", "tyrkysova",
                      "biela", "tepla", "studena", "naplno", "minimum", "polovicu"] %]
[% set prikazy = ["zapni", "zapnite", "vypni", "vypnite", "zhasni", "zhasnite", "rozsviet", "rozsviette", "zasviet", "zasviette",
                  "zazni", "zaznite", "nastav", "nastavte", "daj", "dajte", "zmen", "zmente", "prepni", "prepnite", "stlm", "stlmte",
                  "pridaj", "pridajte", "uber", "uberte", "spusti", "spustite", "pusti", "pustite", "zastav", "zastavte", "povedz",
                  "povedzte", "uloz", "ulozte", "zabudni", "zabudnite", "vymaz", "vymazte", "zmaz", "zmazte", "zrus", "zruste",
                  "otvor", "otvorte", "zatvor", "zatvorte", "zamkni", "zamknite", "odomkni", "odomknite", "pozhasinaj",
                  "povypinaj", "zobud", "zapamataj", "ideme", "idem", "podme", "koniec", "dobru", "dobre", "vsetko", "vsetky"] %]
[# Prišiel povel z účtu dieťaťa alebo hosťa? Hlasová jednotka účet nemá, za ňu ručí domácnosť tak ako pri ostatných povedoch. #]
[% set bez_prava_kde = profil.osoby | selectattr("rola", "in", ["dieta", "host"]) | map(attribute="pritomnost") | select | list %]
[% macro bez_prava() %]
{%- set ucet = context.user_id if context is defined and context is not none else none -%}
{%- set ns = namespace(nie=false) -%}
{%- for s in states.person if ucet and s.attributes.get('user_id') == ucet
    and ([s.entity_id] + (s.attributes.get('device_trackers') or []) | list) | select('in', [[ bez_prava_kde | y ]]) | list -%}
{%- set ns.nie = true -%}
{%- endfor -%}
{{ ns.nie }}
[%- endmacro %]
[# Čo svetlo e práve hlási: d dostane jas v percentách a odtieň so sýtosťou (hs) alebo teplotu bielej (k). Pred makrom je d slovník. #]
[% macro stav_svetla() %]
{%- set jas = state_attr(e, 'brightness') -%}
{%- set rezim = state_attr(e, 'color_mode') -%}
{%- set d = dict(d, jas=[1, (jas / 2.55) | round(0) | int] | max) if jas is number else d -%}
{%- set d = dict(d, hs=state_attr(e, 'hs_color') | list) if rezim in ['hs', 'xy', 'rgb', 'rgbw', 'rgbww'] and state_attr(e, 'hs_color')
    else (dict(d, k=state_attr(e, 'color_temp_kelvin') | int(0)) if rezim == 'color_temp' and state_attr(e, 'color_temp_kelvin')
    else d) -%}
[% endmacro %]
[# Obdobie a chvíľa ozdobných svetiel. Večer sa ráta od poludnia do rána, ráno od nastaveného času do poludnia. Okno je čas, keď
   majú svietiť: večer od súmraku do nastaveného času, ráno od nastaveného času do svitania. Kľúč pomenuje večer alebo ráno, aby
   dom vedel, čo už v ňom urobil. Chybne zapísaný deň obdobia platí ako predvolený. #]
[% macro faza() %]
{%- set od_r = states('input_datetime.redimo_domov_svetla_ozdobne_rano_od') -%}
{%- set do_v = states('input_datetime.redimo_domov_svetla_ozdobne_vecer_do') -%}
{%- set od_r = od_r[:5] if od_r[2:3] == ':' else '06:00' -%}
{%- set do_v = do_v[:5] if do_v[2:3] == ':' else '22:30' -%}
{%- set t = now().strftime('%H:%M') -%}
{%- set tma = is_state('sun.sun', 'below_horizon') -%}
{%- set vecer = t >= '12:00' or t < od_r -%}
{%- set den = now() - timedelta(days=1 if vecer and t < '12:00' else 0) -%}
{%- set okno = tma and (((do_v < '12:00' or t < do_v) if t >= '12:00' else (do_v < '12:00' and t < do_v)) if vecer
    else t >= od_r) -%}
{%- set ns = namespace(z=[]) -%}
{%- for text, nahrada in [(states('input_text.redimo_domov_svetla_ozdobne_od'), 1201),
                          (states('input_text.redimo_domov_svetla_ozdobne_do'), 106)] -%}
{%- set c = text | regex_findall('[0-9]+') -%}
{%- set d = c[0] | int(0) if c | length >= 2 else 0 -%}
{%- set m = c[1] | int(0) if c | length >= 2 else 0 -%}
{%- set ns.z = ns.z + [m * 100 + d if 1 <= m <= 12 and 1 <= d <= 31 else nahrada] -%}
{%- endfor -%}
{%- set dnes, zac, kon = den.month * 100 + den.day, ns.z[0], ns.z[1] -%}
{%- set sezona = (zac <= dnes <= kon) if zac <= kon else (dnes >= zac or dnes <= kon) -%}
{{ {'kluc': den.strftime('%Y-%m-%d') ~ '_' ~ ('vecer' if vecer else 'rano'), 'okno': okno, 'sezona': sezona} }}
[% endmacro %]
[# Svetlá, ktoré sa podarí prečítať, a čo o nich povedať. Vstup je premenná svetla. #]
[% macro nedostupne() %]
{%- set n = svetla | select('is_state', ['unavailable', 'unknown']) | list -%}
{%- set mena = n | map('state_attr', 'friendly_name') | select | list -%}
{%- if n | length == 1 %} Jedno svetlo je nedostupné{{ ': ' ~ mena[0] if mena }}.
{%- elif n %} Nedostupné sú {{ pocet_slovom(n | length, 'svetlo', 'svetlá', 'svetiel') }}
{{- ': ' ~ zoznam_slovom(mena) if mena | length == n | length and n | length < 4 }}.
{%- endif -%}
[% endmacro %]
[# Každé svetlo zo zoznamu dostane povel zvlášť a na pozadí, aby pokazené nezastavilo ostatné. `rucne` je šablóna, ktorá hovorí,
   či povel dal človek: ten smie svetlá ovládať aj počas poplachu dymu, vody alebo oxidu uhoľnatého, pri plyne nie. #]
[% macro prepni(zoznam, sluzba, rucne="") %]
- repeat:
    for_each: "{{ [[ zoznam ]] }}"
    sequence:
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_svetla_prepni
        data:
          variables:
            svetlo: "{{ repeat.item }}"
            sluzba: [[ sluzba | safe ]]
[% if rucne %]
            rucne: "{{ [[ rucne ]] }}"
[% endif %]
[% endmacro %]
[# Kto zhasína, nechce, aby sa neskoro ohlásené svetlo z premennej svetla potom rozsvietilo podľa staršieho povelu. #]
[% macro zrus_stmievanie(zoznam) %]
- if: "{{ (state_attr('sensor.redimo_domov_svetla_stmievanie', 'plan') or {}) | select('in', [[ zoznam ]]) | list | length > 0 }}"
  then:
    - event: redimo_domov_svetla_stmievanie
      event_data:
        zrus: "{{ [[ zoznam ]] }}"
[% endmacro %]
[% macro zrus_zelania() %]
[[ zrus_stmievanie("svetla") ]]
- if: "{{ (state_attr('sensor.redimo_domov_svetla_zelania', 'zelania') or {}) | select('in', svetla) | list | length > 0 }}"
  then:
    - event: redimo_domov_svetla_zelanie
      event_data:
        zrus: "{{ svetla }}"
[% endmacro %]
[# Jas z premennej plan a s farbou aj farbu z premennej farby, obe {svetlo: údaje}. Svetlá, ktoré majú dostať to isté, dostanú
   jeden spoločný povel, aby sa zmenili naraz. Povel ide na pozadí: pokazené svetlo nezastaví ostatné ani odpoveď. #]
[% macro nastav_svetla(s_farbou=false, rucne="") %]
[% for zoznam in (["farby"] if s_farbou else []) + ["plan"] %]
- repeat:
    for_each: >-
      {%- set ns = namespace(udaje=[], z=[]) -%}
      {%- for u in [[ zoznam ]].values() -%}
      {%- if u not in ns.udaje -%}{%- set ns.udaje = ns.udaje + [u] -%}{%- endif -%}
      {%- endfor -%}
      {%- for u in ns.udaje -%}
      {%- set s = namespace(z=[]) -%}
      {%- for e, x in [[ zoznam ]].items() if x == u -%}{%- set s.z = s.z + [e] -%}{%- endfor -%}
      {%- set ns.z = ns.z + [{'svetla': s.z, 'udaje': u}] -%}
      {%- endfor -%}
      {{ ns.z }}
    sequence:
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_svetla_prepni
        data:
          variables:
            svetlo: "{{ repeat.item.svetla }}"
            sluzba: light.turn_on
            udaje: "{{ repeat.item.udaje }}"
[% if rucne %]
            rucne: "{{ [[ rucne ]] }}"
[% endif %]
[% endfor %]
[% endmacro %]
[# Svetlá z plánu (alebo zo zoznamu farieb), ktoré ešte nehlásia, čo mali dostať. Bielu si farebné svetlo skladá samo, vtedy sa
   pozerá na odtieň. Pri bledej farbe zo scény rozhoduje sýtosť, odtieň bledej farby svetlá hlásia nepresne. #]
[% macro nesplnene(zoznam="plan") %]
{%- set ns = namespace(z=[], jas=[], farba=[]) -%}
{%- for e, chcem in [[ zoznam ]].items() -%}
{%- set hs = state_attr(e, 'hs_color') or [0, 101] -%}
{%- set k = state_attr(e, 'color_temp_kelvin') | float(0) -%}
{%- set chs = chcem.get('hs_color', [0, 100]) -%}
{%- set rozdiel = (hs[0] - chs[0]) | abs -%}
{%- set jas_ok = 'brightness_pct' not in chcem or (state_attr(e, 'brightness') | float(-9) / 2.55 - chcem.brightness_pct) | abs <= 3 -%}
{%- set farba_ok = ('hs_color' not in chcem and 'color_temp_kelvin' not in chcem) or (([rozdiel, 360 - rozdiel] | min <= 15 or chs[1] < 15)
          and (40 <= hs[1] <= 100 if chs[1] >= 40 else (hs[1] - chs[1]) | abs <= 20) if 'hs_color' in chcem
    else ((k - chcem.color_temp_kelvin) | abs <= 0.15 * k if k else hs[1] <= 10 or 15 <= hs[0] <= 50 and hs[1] <= 75
          or 190 <= hs[0] <= 270 and hs[1] <= 30)) -%}
{%- if not is_state(e, 'on') or not ((jas_ok and farba_ok) or state_attr(e, 'assumed_state')) -%}
{%- set ns.z = ns.z + [e] -%}
{%- if 'brightness_pct' in chcem and (not jas_ok or not is_state(e, 'on')) -%}{%- set ns.jas = ns.jas + [e] -%}{%- endif -%}
{%- if ('hs_color' in chcem or 'color_temp_kelvin' in chcem) and (not farba_ok or not is_state(e, 'on')) -%}
{%- set ns.farba = ns.farba + [e] -%}
{%- endif -%}
{%- endif -%}
{%- endfor -%}
[% endmacro %]
[# Stavy, v ktorých televízor nebeží, a prehrávače, ktoré vypína ich vlastný modul. #]
[% set nebezi = ["off", "standby", "unavailable", "unknown"] %]
[% set maju_modul = ((roly("tv.televizory") if modul("tv") else []) | list)
                    + ((profil.miestnosti | map(attribute="reproduktor") | select | list) if modul("hudba") else []) %]
[# Svetlo môže zhasnúť až o niekoľko sekúnd. Počká na to, aby bolo vidno, či medzitým niekto neprišiel. #]
[% macro pocka_na_zhasnutie(zoznam) %]
- wait_template: "{{ [[ zoznam ]] | select('is_state', 'on') | list | length == 0 }}"
  timeout: 15
  continue_on_timeout: true
[% endmacro %]
[# Tvary mien jednotlivých svetiel z moduly/svetla.json. Chybný riadok zastaví nasadenie a jeho text sa vypíše. #]
[% set moje = namespace(chyby=[]) %]
[% for s in profil.udaje("svetla").get("svetla", []) %]
[% set s = s if s is mapping else {} %]
[% if not (s.get("entita") is string and s.entita.startswith(("light.", "switch.")) and s.get("tvary") is iterable
           and s.tvary is not string and s.tvary | select("string") | list) %]
[% set _ = moje.chyby.append("V súbore moduly/svetla.json opravte svetlo „" ~ s.get("entita", "bez mena") ~ "“: potrebuje " ~
                             "entita, napríklad light.lampa, a tvary, zoznam mien, ktorými ho voláte.") %]
[% endif %]
[% endfor %]
[% set tyka = profil.asistentka.oslovovanie == "tykanie" %]
[% set bez_izby = ("Povedz" if tyka else "Povedzte") ~ " aj miestnosť, napríklad " ~
                  (profil.miestnosti | map(attribute="kde") | list + ["v kuchyni"])[0] ~ "." %]
# Modul svetla, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
[% for chyba in moje.chyby %]
# [[ {}[chyba] ]]
[% endfor %]
input_boolean:
[% if denne %]
  redimo_domov_svetla_podla_dna:
    name: "Biela podľa slnka"
    icon: mdi:theme-light-dark
[% endif %]

[% if ns.pohyb %]
  redimo_domov_svetla_pohyb:
    name: "Rozsvecovať pri pohybe"
    icon: mdi:motion-sensor
[% endif %]
[% if prazdny_dom %]
  redimo_domov_svetla_prazdny_dom:
    name: "Zhasnúť, keď nikto nie je doma"
    icon: mdi:home-export-outline
[% endif %]
  redimo_domov_svetla_noc:
    name: "Zhasnúť zabudnuté svetlá v noci"
    icon: mdi:lightbulb-night
[% if ozdobne and ns.vsetci %]
  redimo_domov_svetla_ozdobne_prazdny:
    name: "Ozdobné svetlá vypnúť, keď nikto nie je doma"
    icon: mdi:home-export-outline
[% endif %]

input_datetime:
  redimo_domov_svetla_noc_cas:
    name: "Zabudnuté svetlá zhasnúť najskôr o"
    icon: mdi:clock-outline
    has_date: false
    has_time: true
[% if ozdobne %]
  redimo_domov_svetla_ozdobne_vecer_do:
    name: "Ozdobné svetlá večer zhasnúť najskôr o"
    icon: mdi:pine-tree
    has_date: false
    has_time: true
  redimo_domov_svetla_ozdobne_rano_od:
    name: "Ozdobné svetlá ráno rozsvietiť o"
    icon: mdi:weather-sunset-up
    has_date: false
    has_time: true

# Obdobie ozdobných svetiel bez roku: deň a mesiac.
input_text:
  redimo_domov_svetla_ozdobne_od:
    name: "Ozdobné svetlá od dňa"
    icon: mdi:calendar-start
    max: 10
  redimo_domov_svetla_ozdobne_do:
    name: "Ozdobné svetlá do dňa"
    icon: mdi:calendar-end
    max: 10
[% endif %]

# Čo dom túto noc už zhasol a či sa na to pýtal. Prežije reštart, inak by sa pýtal dvakrát.
template:
[% if denne %]
  - triggers:
      - trigger: event
        event_type: redimo_domov_svetla_rucne
    sensor:
      - name: "Redimo Domov svetlá ručne"
        unique_id: redimo_domov_svetla_rucne
        state: "{{ now().timestamp() }}"
        attributes:
          svetla: >-
            {{ ((this.attributes.get('svetla') or []) + trigger.event.data.get('pridaj', []))
               | unique | select('in', [[ denne | y ]]) | reject('in', trigger.event.data.get('zrus', [])) | list }}
[% endif %]

  - triggers:
      - trigger: event
        event_type: redimo_domov_svetla_pred
    sensor:
      - name: "Redimo Domov svetlá pred"
        unique_id: redimo_domov_svetla_pred
        state: "{{ trigger.event.data.cas }}"
        attributes:
          izba: "{{ trigger.event.data.izba }}"
          svetlo: "{{ trigger.event.data.svetlo }}"
          odkial: "{{ trigger.event.data.odkial }}"
          pred: "{{ trigger.event.data.pred }}"

  - triggers:
      - trigger: event
        event_type: redimo_domov_svetla_noc
    sensor:
      - name: "Redimo Domov svetlá v noci"
        unique_id: redimo_domov_svetla_v_noci
        icon: mdi:lightbulb-night
        # začiatok noci v sekundách
        state: "{{ trigger.event.data.noc }}"
        attributes:
          opytane: "{{ trigger.event.data.opytane }}"
          zhasnute: "{{ trigger.event.data.zhasnute }}"
  # Režim film: izba, kde beží, inak nie. Čo mali svetlá predtým a čo im dom nastavil aj s farbou, aby po filme vrátil len to,
  # čoho sa človek medzitým nedotkol.
  - triggers:
      - trigger: event
        event_type: redimo_domov_svetla_film
    sensor:
      - name: "Redimo Domov svetlá film"
        unique_id: redimo_domov_svetla_film
        icon: mdi:movie-open-outline
        state: "{{ trigger.event.data.izba }}"
        attributes:
          tv: "{{ trigger.event.data.tv }}"
          od: "{{ trigger.event.data.od }}"
          bezal: "{{ trigger.event.data.bezal }}"
          ticho: "{{ trigger.event.data.ticho }}"
          predtym: "{{ trigger.event.data.predtym }}"
          nastavene: "{{ trigger.event.data.nastavene }}"
  # Vlastné scény, najviac dvadsať: meno -> izba a jas a farba jej svetiel. Prežijú reštart aj aktualizáciu.
  - triggers:
      - trigger: event
        event_type: redimo_domov_svetla_sceny
    sensor:
      - name: "Redimo Domov svetlá scény"
        unique_id: redimo_domov_svetla_sceny
        icon: mdi:palette-outline
        state: "{{ trigger.event.data.sceny | length }}"
        attributes:
          sceny: "{{ trigger.event.data.sceny }}"
  - triggers:
      - trigger: event
        event_type: redimo_domov_svetla_stmievanie
    sensor:
      - name: "Redimo Domov svetlá stmievanie"
        unique_id: redimo_domov_svetla_stmievanie
        state: "{{ now().timestamp() }}"
        attributes:
          plan: >-
            {%- set d = trigger.event.data -%}
            {%- set ns = namespace(z=d.get('plan', {})) -%}
            {%- for e, p in (this.attributes.get('plan') or {}).items() if 'zrus' in d and e not in d.zrus -%}
            {%- set ns.z = dict(ns.z, **{e: p}) -%}
            {%- endfor -%}
            {{ ns.z }}
  # Posledné želanie pre svetlo, ktoré pri povele neodpovedalo: svetlo -> povel, hodnota a koniec, do kedy platí. Prežije reštart.
  # Povel zrus ho svetlám zruší, svetla dostanú nové.
  - triggers:
      - trigger: event
        event_type: redimo_domov_svetla_zelanie
    sensor:
      - name: "Redimo Domov svetlá želania"
        unique_id: redimo_domov_svetla_zelania
        icon: mdi:lightbulb-auto-outline
        state: "{{ now().timestamp() | int }}"
        attributes:
          zelania: >-
            {%- set d = trigger.event.data -%}
            {%- set ns = namespace(z={}) -%}
            {%- for e, z in (this.attributes.get('zelania') or {}).items()
                if e not in (d.get('zrus') or []) and z.get('koniec', 0) > now().timestamp() -%}
            {%- set ns.z = dict(ns.z, **{e: z}) -%}
            {%- endfor -%}
            {%- for e in (d.get('svetla') or []) if d.get('zelanie') -%}
            {%- set ns.z = dict(ns.z, **{e: dict(d.zelanie, koniec=d.get('koniec', 0))}) -%}
            {%- endfor -%}
            {{ ns.z }}
[% if ozdobne %]
  # Čo dom s ozdobnými svetlami naposledy urobil, napríklad 2026-12-24_vecer|zapnute, do kedy ich človek vypol na dnes a ktoré
  # pri zapínaní neodpovedali. Tie dom zapne, keď sa v tom istom večeri či ráne ozvú.
  - triggers:
      - trigger: event
        event_type: redimo_domov_svetla_ozdobne
    sensor:
      - name: "Redimo Domov svetlá ozdobné"
        unique_id: redimo_domov_svetla_ozdobne
        icon: mdi:pine-tree
        state: "{{ trigger.event.data.stav }}"
        attributes:
          vypnute_do: "{{ trigger.event.data.vypnute_do }}"
          cakaju: "{{ trigger.event.data.get('cakaju') or [] }}"
[% endif %]

[% if ns.pohyb or denne %]
input_number:
[% endif %]
[% if denne %]
[% for k, nazov in [("den", "Biela cez deň"), ("vecer", "Biela po západe slnka")] %]
  redimo_domov_svetla_[[ k ]]:
    name: [[ nazov | y ]]
    min: 2700
    max: 6500
    step: 100
    unit_of_measurement: K
    mode: box
[% endfor %]
[% endif %]
[% if ns.pohyb %]
  redimo_domov_svetla_pohyb_minuty:
    name: "Zhasnúť po minútach bez pohybu"
    icon: mdi:timer-outline
    min: 1
    max: 60
    step: 1
    unit_of_measurement: min
    mode: box
[% if ns.jas %]
  redimo_domov_svetla_jas:
    name: "Rozsvecovať, keď je jas pod"
    icon: mdi:brightness-6
    min: 0
    max: 1000
    step: 5
    unit_of_measurement: lx
    mode: box
[% endif %]

# Kto naposledy zmenil svetlo v izbe. Podľa toho vie automatika, kedy má človek prednosť.
input_select:
[% for id in ns.pohyb %]
  redimo_domov_svetla_stav_[[ id ]]:
    name: [[ ("Svetlo " ~ profil.miestnost(id).kde ~ ": kto ho zmenil") | y ]]
    icon: mdi:lightbulb-question
    options: ["zhasnuté", "rozsvietila automatika", "rozsvietil človek", "zhasol človek"]
[% endfor %]

[% endif %]
script:
  redimo_domov_svetla_pomaly:
    alias: "Svetlá: pomalé zhasínanie"
    mode: queued
    max: 5
    sequence:
      - variables:
          trvanie: "{{ minuty | default(20) | int(0) }}"
          zrusit: "{{ zrus | default(false) }}"
          kam: "{% from 'redimo_domov.jinja' import miesto %}{{ miesto(kde | default('')) }}"
          svetla: >-
            {%- from 'redimo_domov.jinja' import svetla_domu -%}
            {{ svetla_domu(kam).split(',') | select | reject('in', [[ citlive.z | y ]]) | list if kam else [] }}
          plan: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e in svetla if e.startswith('light.') and is_state(e, 'on') and state_attr(e, 'brightness') is number -%}
            {%- set j = [1, (state_attr(e, 'brightness') / 2.55) | round | int] | max -%}
            {%- set ns.z = dict(ns.z, **{e: {'jas': j, 'ocakava': j, 'od': now().timestamp(), 'trvanie': trvanie * 60,
                'k': state_attr(e, 'color_temp_kelvin'), 'hs': state_attr(e, 'hs_color')}}) -%}
            {%- endfor -%}
            {{ ns.z }}
          stopka: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ poplach_svetiel() == 'true' }}"
          spusti: "{{ not stopka and 1 <= trvanie <= 120 and plan | length > 0 }}"
          vysledok:
            ok: "{{ zrusit or spusti }}"
            veta: >-
              {%- if zrusit -%}Pomalé zhasínanie som zrušila.
              {%- elif stopka -%}Počas poplachu svetlá nemením.
              {%- elif not 1 <= trvanie <= 120 -%}Zhasínať môžem od jednej do 120 minút.
              {%- elif not kam -%}{{ [[ bez_izby | y ]] }}
              {%- elif not plan -%}Nevidím rozsvietené svetlo s nastaviteľným jasom.
              {%- else -%}Svetlo bude pomaly zhasínať.
              {%- endif -%}
      - if: "{{ zrusit or spusti }}"
        then:
          - if: "{{ not zrusit }}"
            then:
              [[ zrus_zelania() | trim | indent(14) ]]
          - event: redimo_domov_svetla_stmievanie
            event_data:
              plan: "{{ {} if zrusit else plan }}"
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_svetla_zhasni:
    alias: "Zhasni svetlá"
    description: >-
      Zhasne všetky svetlá v celom dome, na poschodí alebo v miestnosti a vráti vetu, ako to dopadlo.
    icon: mdi:lightbulb-off
    mode: queued
    max: 5
    fields:
      kde:
        name: "Kde"
        description: "Celý dom je dom. Inak názov miestnosti alebo poschodia, napríklad prízemie."
        example: "dom"
        selector:
          text:
    variables:
      ziadane: "{{ kde | default('dom', true) | string }}"
      kam: "{% from 'redimo_domov.jinja' import miesto %}{{ miesto(ziadane) }}"
      svetla: "{% from 'redimo_domov.jinja' import svetla_domu %}{{ svetla_domu(kam).split(',') | select | list if kam else [] }}"
      # Čo má svietiť stále, zhasne len človek, ktorý povie práve tú miestnosť.
      nechat: >-
        {{ [[ nechat | y ]] | select('in', svetla) | list if kam == 'dom' or kam in (floors() | list) else [] }}
      zhasnut: "{{ svetla | reject('in', nechat) | select('is_state', 'on') | list }}"
    sequence:
      [[ prepni("zhasnut", "homeassistant.turn_off", "true") | trim | indent(6) ]]
      [[ zrus_zelania() | trim | indent(6) ]]
      - if: "{{ zhasnut | length > 0 }}"
        then:
          - wait_template: "{{ zhasnut | select('is_state', 'on') | list | length == 0 }}"
            timeout: 5
            continue_on_timeout: true
      - variables:
          vysledok:
            ok: "{{ svetla | length > 0 and zhasnut | select('is_state', 'on') | list | length == 0 }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import kde as kde_je, zoznam_slovom, pocet_slovom, poschodia_domu -%}
              {%- set tu = '' if kam == 'dom' else ' ' ~ kde_je(kam) -%}
              {%- set svietia = zhasnut | select('is_state', 'on') | list -%}
              {%- set ostali = nechat | select('is_state', 'on') | map('state_attr', 'friendly_name') | select | list -%}
              {%- if not kam -%}Neviem, kde to je. {{ poschodia_domu() }}
              {%- elif not svetla -%}Nevidím{{ tu }} žiadne svetlo.
              {%- else -%}
              {%- if svietia -%}Nepodarilo sa mi zhasnúť{{ tu }} {{ pocet_slovom(svietia | length, 'svetlo', 'svetlá', 'svetiel') }}.
              {%- elif zhasnut -%}Zhasla som {{ 'všetky svetlá' if kam == 'dom' else 'svetlá' ~ tu }}.
              {%- elif not ostali -%}{{ 'Nič nesvieti.' if kam == 'dom' else 'Svetlá' ~ tu ~ ' už sú zhasnuté.' }}
              {%- endif -%}
              {%- if ostali %} Svietiť ostáva {{ zoznam_slovom(ostali) }}.{% endif -%}
[[ nedostupne() | indent(14, true) ]]
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_svetla_zapni:
    alias: "Zapni svetlá"
    description: >-
      Zapne všetky svetlá na poschodí alebo v miestnosti a vráti vetu, ako to dopadlo.
    icon: mdi:lightbulb-group
    mode: queued
    max: 5
    fields:
      kde:
        name: "Kde"
        description: "Názov miestnosti alebo poschodia, napríklad prízemie. Celý dom je dom."
        required: true
        example: "prízemie"
        selector:
          text:
    variables:
      ziadane: "{{ kde | default('', true) | string }}"
      kam: "{% from 'redimo_domov.jinja' import miesto %}{{ miesto(ziadane) }}"
      svetla: "{% from 'redimo_domov.jinja' import svetla_domu %}{{ svetla_domu(kam).split(',') | select | list if kam else [] }}"
      zapnut: "{{ svetla | select('is_state', 'off') | list }}"
    sequence:
      [[ zrus_zelania() | trim | indent(6) ]]
      [[ prepni("zapnut", "homeassistant.turn_on", "true") | trim | indent(6) ]]
      - if: "{{ zapnut | length > 0 }}"
        then:
          - wait_template: "{{ zapnut | reject('is_state', 'on') | list | length == 0 }}"
            timeout: 5
            continue_on_timeout: true
      - variables:
          vysledok:
            ok: "{{ svetla | length > 0 and zapnut | reject('is_state', 'on') | list | length == 0 }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import kde as kde_je, zoznam_slovom, pocet_slovom, poschodia_domu -%}
              {%- set tu = '' if kam == 'dom' else ' ' ~ kde_je(kam) -%}
              {%- set tma = zapnut | reject('is_state', 'on') | list -%}
              {%- if not kam -%}Neviem, kde to je. {{ poschodia_domu() }}
              {%- elif not svetla -%}Nevidím{{ tu }} žiadne svetlo.
              {%- else -%}
              {%- if tma -%}Nepodarilo sa mi zapnúť{{ tu }} {{ pocet_slovom(tma | length, 'svetlo', 'svetlá', 'svetiel') }}.
              {%- elif zapnut -%}Zapla som {{ 'všetky svetlá' if kam == 'dom' else 'svetlá' ~ tu }}.
              {%- elif svetla | select('is_state', 'on') | list -%}Svetlá{{ tu }} už svietia.
              {%- endif -%}
[[ nedostupne() | indent(14, true) ]]
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  # Jedno svetlo. Beží na pozadí, aby pokazené svetlo nezastavilo ostatné.
  redimo_domov_svetla_prepni:
    alias: "Redimo Domov: prepni svetlo"
    mode: parallel
    max: 100
    # Každá vlastnosť má vlastné pole, nie jednu šablónu: takto vie povel pred spustením prečítať aj strážca.
    # Povel človeka zastaví len plyn, automatiku každý poplach.
    sequence:
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel(rucne | default(false) | bool(false)) }}"
      - choose:
[% for pole in ["color_temp_kelvin", "hs_color"] %]
          - conditions: "{{ '[[ pole ]]' in (udaje | default({}, true)) and 'brightness_pct' in udaje }}"
            sequence:
              - action: light.turn_on
                target:
                  entity_id: "{{ svetlo }}"
                data:
                  brightness_pct: "{{ udaje.brightness_pct }}"
                  [[ pole ]]: "{{ udaje.[[ pole ]] }}"
[% endfor %]
[% for pole in ["brightness_pct", "color_temp_kelvin", "hs_color"] %]
          - conditions: "{{ '[[ pole ]]' in (udaje | default({}, true)) }}"
            sequence:
              - action: light.turn_on
                target:
                  entity_id: "{{ svetlo }}"
                data:
                  [[ pole ]]: "{{ udaje.[[ pole ]] }}"
[% endfor %]
        default:
          - action: "{{ sluzba }}"
            target:
              entity_id: "{{ svetlo }}"

  # Jas a farba izby alebo jedného svetla. Povel je jas (hodnota v percentách), viac, menej alebo farba (hodnota je jej meno).
  # S rozsviet sa zapne aj svetlo, ktoré jas alebo farbu nevie. Vráti vetu o tom, čo svetlá naozaj hlásia.
  redimo_domov_svetla_nastav:
    alias: "Redimo Domov: jas a farba svetiel"
    mode: queued
    max: 5
    sequence:
      - variables:
          farby: {modra: [240, 100], cervena: [0, 100], zelena: [120, 100], zlta: [60, 100], oranzova: [30, 100],
                  fialova: [280, 100], ruzova: [330, 60], tyrkysova: [174, 72]}
          biele: {tepla: 2700, biela: 4000, studena: 6000}
          pam: sensor.redimo_domov_svetla_pred
          # Povel človeka. Odložené želanie doručuje automatika, tú zastaví každý poplach.
          rucne: "{{ not (doruc | default({})) }}"
          zdroj: "{{ odkial | default('', true) }}"
          vek: "{{ now().timestamp() - states(pam) | float(0) }}"
          nadviaz: "{{ 0 <= vek < 90 and zdroj == state_attr(pam, 'odkial') and not (izba | default('') or svetlo | default('')) }}"
          spat: "{{ povel == 'spat' }}"
          pred: "{{ state_attr(pam, 'pred') or {} if spat and 0 <= vek < 900 and zdroj == state_attr(pam, 'odkial') else {} }}"
          kam: >-
            {%- from 'redimo_domov.jinja' import miesto -%}
            {{ (state_attr(pam, 'izba') or '') if spat or (nadviaz and povel == 'farba') else miesto(izba | default('', true) or zdroj) }}
          jedno: "{{ (state_attr(pam, 'svetlo') or '') if spat or (nadviaz and povel == 'farba') else svetlo | default('', true) }}"
          posun: "{{ povel == 'farba' and hodnota in ['teplejsie', 'studensie'] }}"
          percent: "{{ jas_spolu | default(0) | int(0) }}"
          chce_zapnut: "{{ rozsviet | default(false) | bool(false) }}"
          svetla: >-
            {%- from 'redimo_domov.jinja' import svetla_domu -%}
            {%- set v = ([jedno] if states[jedno] is not none else []) if jedno else (svetla_domu(kam).split(',') | select | list if kam else []) -%}
            {{ v | reject('in', [[ citlive.z | y ]]) | list if not jedno or jedno.startswith(('light.', 'switch.')) else [] }}
          zive: "{{ svetla | reject('is_state', ['unavailable', 'unknown']) | list }}"
          # Kto má rozsvietenú jednu lampu, chce zmeniť tú. Povel „rozsvieť“ platí pre celú izbu.
          ciele: "{{ zive | select('in', pred) | list if spat else zive if chce_zapnut else (zive | select('is_state', 'on') | list or zive) }}"
          tma: "{{ povel == 'menej' and zive | select('is_state', 'on') | list | length == 0 }}"
          # Svetlo -> čo má dostať. Čo povel nevie, v pláne nie je. Ráta sa vopred, aby sa skupina a jej svetlá nezmenili dvakrát.
          plan: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e in ciele if not tma -%}
            {%- set rezimy = state_attr(e, 'supported_color_modes') or [] -%}
            {%- set farebne = rezimy | select('in', ['hs', 'xy', 'rgb', 'rgbw', 'rgbww']) | list | length > 0 -%}
            {%- set bol = (state_attr(e, 'brightness') | float(0) / 2.55) if is_state(e, 'on') else 0 -%}
            {%- set udaje = none -%}
            {%- if spat -%}
            {%- set udaje = pred[e] or none -%}
            {%- elif posun -%}
            {%- set k = state_attr(e, 'color_temp_kelvin') | int(0) -%}
            {%- set dolna = [2700, state_attr(e, 'min_color_temp_kelvin') | int(0)] | max -%}
            {%- set horna = [6500, state_attr(e, 'max_color_temp_kelvin') | int(6500)] | min -%}
            {%- set ciel = [horna, [dolna, k + (-900 if hodnota == 'teplejsie' else 900)] | max] | min -%}
            {%- if 'color_temp' in rezimy and k and dolna <= ciel <= horna and (ciel < k if hodnota == 'teplejsie' else ciel > k) -%}
            {%- set udaje = {'color_temp_kelvin': ciel} -%}
            {%- endif -%}
            {%- elif povel == 'farba' -%}
            {%- if hodnota in farby and farebne -%}{%- set udaje = {'hs_color': farby[hodnota]} -%}
            {%- elif hodnota in biele and (farebne or 'color_temp' in rezimy) -%}
            {%- set k = [biele[hodnota], state_attr(e, 'min_color_temp_kelvin') | int(0)] | max -%}
            {%- set udaje = {'color_temp_kelvin': [k, state_attr(e, 'max_color_temp_kelvin') | int(0) or k] | min} -%}
            {%- endif -%}
            {%- elif rezimy | reject('in', ['onoff', 'unknown']) | list -%}
            {%- set chcem = bol + 20 if povel == 'viac' else ((bol - 20 if bol > 25 else bol / 2) if povel == 'menej'
                else hodnota | float(0)) -%}
            {%- set udaje = {'brightness_pct': [100, [1, chcem | round(0) | int] | max] | min} -%}
            {%- endif -%}
            {%- if udaje and povel == 'farba' and 1 <= percent <= 100 -%}
            {%- set udaje = dict(udaje, brightness_pct=percent) -%}
            {%- elif udaje and not spat and 'hs_color' in udaje and state_attr(e, 'brightness') is number and state_attr(e, 'brightness') < 25.5 -%}
            {%- set udaje = dict(udaje, brightness_pct=40) -%}
            {%- endif -%}
            {%- if udaje is not none -%}{%- set ns.z = dict(ns.z, **{e: udaje}) -%}{%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
          vypnut: "{{ ciele | reject('in', plan) | list if spat else [] }}"
          nevedia: "{{ [] if tma else ciele | reject('in', plan) | list }}"
          zapnut: "{{ nevedia | reject('is_state', 'on') | list if chce_zapnut else [] }}"
          # Svetlo, ktoré teraz neodpovedá, dostane to isté, keď sa do desiatich minút ozve rozsvietené. Jas povelov viac a menej
          # sa zapamätá ako číslo, len keď ho ostatné svetlá dostali rovnaký.
          neskore: "{{ svetla | reject('in', zive) | select('in', states.light | map(attribute='entity_id') | list) | list }}"
          zelanie: >-
            {%- set h = hodnota | default('', true) -%}
            {%- set ns = namespace(j=[]) -%}
            {%- for u in plan.values() if 'brightness_pct' in u -%}
            {%- if u.brightness_pct not in ns.j -%}{%- set ns.j = ns.j + [u.brightness_pct] -%}{%- endif -%}
            {%- endfor -%}
            {%- if povel == 'farba' and (h in farby or h in biele or posun) -%}{{ {'povel': 'farba', 'hodnota': h, 'jas_spolu': percent} }}
            {%- elif povel == 'jas' and h | float(0) > 0 -%}{{ {'povel': 'jas', 'hodnota': [100, [1, h | float(0) | round(0) | int] | max] | min} }}
            {%- elif povel in ['viac', 'menej'] and ns.j | length == 1 -%}{{ {'povel': 'jas', 'hodnota': ns.j[0]} }}
            {%- else -%}{{ {} }}
            {%- endif -%}
      - if: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ poplach_svetiel(rucne) == 'true' }}"
        then:
          - variables:
              vysledok: {ok: false, veta: "Počas poplachu svetlá nemením."}
          - stop: "Poplach."
            response_variable: vysledok
      - if: "{{ kratko | default(false) and not nadviaz }}"
        then:
[% if modul("kurenie") %]
          - action: script.redimo_domov_kurenie_nastav
            data:
              kde: "{{ zdroj }}"
              zmena: "{{ 1 if hodnota == 'teplejsie' else -1 }}"
            response_variable: vysledok
[% else %]
          - variables:
              vysledok: {ok: false, veta: "Kúrenie tu neovládam. Ak ide o svetlo, povedzte aj miestnosť."}
[% endif %]
          - stop: "Bez predošlého povelu svetlu."
            response_variable: vysledok
      - if: "{{ doruc | default({}) | length > 0 }}"
        then:
          - if: >-
              {{ not jedno.startswith('light.') or not is_state(jedno, 'on') or (state_attr('sensor.redimo_domov_svetla_zelania', 'zelania') or {}).get(jedno) != doruc
                 or now().timestamp() > doruc.koniec or doruc.get('vypinace', []) | reject('is_state', 'on') | list | length > 0 }}
            then:
              - stop: "Medzitým sa želanie zmenilo."
      - if: "{{ not (doruc | default(false)) and (plan | length > 0 or zapnut | length > 0 or (spat and pred | length > 0)) }}"
        then:
          - event: redimo_domov_svetla_pred
            event_data:
              cas: "{{ 0 if spat else now().timestamp() }}"
              izba: "{{ kam }}"
              svetlo: "{{ jedno }}"
              odkial: "{{ zdroj }}"
              pred: >-
                {%- set ns = namespace(z={}) -%}
                {%- for e in plan | list + zapnut if not spat -%}
                {%- set d = {} -%}
                [[ stav_svetla() | trim | indent(16) ]]
                {%- if is_state(e, 'off') -%}{%- set ns.z = dict(ns.z, **{e: {}}) -%}
                {%- elif d.get('jas') and (d.get('hs') or d.get('k')) -%}
                {%- set u = {'hs_color': d.hs} if d.get('hs') else {'color_temp_kelvin': d.k} -%}
                {%- set ns.z = dict(ns.z, **{e: dict(u, brightness_pct=d.jas)}) -%}
                {%- endif -%}
                {%- endfor -%}
                {{ ns.z }}
      [[ zrus_stmievanie("svetla") | trim | indent(6) ]]
[% if denne %]
      - if: "{{ povel in ['farba', 'spat'] and plan | length > 0 }}"
        then:
          - event: redimo_domov_svetla_rucne
            event_data:
              pridaj: "{{ plan | list }}"
[% endif %]
      [[ prepni("vypnut", "homeassistant.turn_off", "rucne") | trim | indent(6) ]]
      [[ nastav_svetla(rucne="rucne") | trim | indent(6) ]]
      [[ prepni("zapnut", "homeassistant.turn_on", "rucne") | trim | indent(6) ]]
      # Nový povel platí aj pre svetlá, ktoré čakali na staré želanie.
      - if: >-
          {{ (neskore | length > 0 and zelanie | length > 0)
             or (state_attr('sensor.redimo_domov_svetla_zelania', 'zelania') or {}) | select('in', svetla) | list | length > 0 }}
        then:
          - event: redimo_domov_svetla_zelanie
            event_data:
              zrus: "{{ svetla }}"
              svetla: "{{ neskore if zelanie | length > 0 else [] }}"
              zelanie: >-
                {{ dict(zelanie, vypinace=svetla | select('is_state', 'on') | select('in', states.switch | map(attribute='entity_id') | list) | list) }}
              koniec: "{{ now().timestamp() | int + 600 }}"
      - wait_template: >-
          [[ nesplnene() | trim | indent(10) ]]
          {{ not ns.z and not (zapnut | reject('is_state', 'on') | list) and not (vypnut | reject('is_state', 'off') | list) }}
        timeout: 5
        continue_on_timeout: true
      - variables:
          chyby: >-
            [[ nesplnene() | trim | indent(12) ]]
            {{ {'vsetky': ns.z + (vypnut | reject('is_state', 'off') | list), 'jas': ns.jas, 'farba': ns.farba} }}
          nejde: "{{ chyby.vsetky }}"
          vysledok:
            ok: "{{ (plan or vypnut) | length > 0 and not nejde and (not spat or ciele | length == pred | length) }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import kde as kde_je, zoznam_slovom, pocet_slovom -%}
              {%- macro ktore(zoznam) -%}
              {%- set mena = zoznam | map('state_attr', 'friendly_name') | select | list -%}
              {{- zoznam_slovom(mena) if mena | length == zoznam | length and zoznam | length < 4
                  else pocet_slovom(zoznam | length, 'svetlo', 'svetlá', 'svetiel') -}}
              {%- endmacro -%}
              {%- set mena = {'modra': 'na modro', 'cervena': 'na červeno', 'zelena': 'na zeleno', 'zlta': 'na žlto',
                  'oranzova': 'na oranžovo', 'fialova': 'na fialovo', 'ruzova': 'na ružovo', 'tyrkysova': 'na tyrkysovo',
                  'biela': 'na bielo', 'tepla': 'teplou bielou', 'studena': 'studenou bielou', 'teplejsie': 'teplejšie', 'studensie': 'studenšie'} -%}
              {%- set tu = '' if jedno else ' ' ~ kde_je(kam) -%}
              {%- set hotove = plan | reject('in', nejde) | list -%}
              {%- set ns = namespace(vety=[], jasy=[]) -%}
              {%- for e in hotove if povel != 'farba' and not spat -%}{%- set ns.jasy = ns.jasy + [plan[e].brightness_pct] -%}{%- endfor -%}
              {%- set jasy = ns.jasy | unique | list -%}
              {%- if spat -%}
              {{ 'Neviem bezpečne vrátiť pôvodné svetlo.' if not ciele else ('Návrat všetkých svetiel sa nepodarilo overiť.' if nejde or ciele | length < pred | length else 'Svetlo som vrátila, ako bolo.') }}
              {%- elif not kam and not jedno -%}
              Neviem, v ktorej miestnosti. {{ [[ bez_izby | y ]] }}
              {%- elif not svetla -%}Nevidím{{ tu }} žiadne svetlo.
              {%- elif not zive -%}{{ 'Svetlo' if svetla | length == 1 else 'Svetlá' }}{{ tu }} {{ 'neodpovedá' if svetla | length == 1 else 'neodpovedajú' }}.
              {%- elif tma -%}{{ ('Svetlo' ~ tu ~ ' nesvieti.') if zive | length == 1 else 'Svetlá' ~ tu ~ ' nesvietia.' }}
              {%- else -%}
              {%- if hotove -%}
              {%- set jedine = hotove | length == 1 -%}
              {%- set podmet = state_attr(jedno, 'friendly_name') or 'Svetlo' if jedno else ('Svetlo' if jedine else 'Svetlá') ~ tu -%}
              {%- set ako = mena.get(hodnota | default('')) if povel == 'farba' else ('naplno' if jasy == [100]
                  else 'na ' ~ pocet_slovom(jasy[0], 'percento', 'percentá', 'percent') if jasy | length == 1
                  else ('silnejšie' if povel == 'viac' else 'slabšie')) -%}
              {%- if povel == 'farba' and percent > 0 -%}
              {%- set ako = ako ~ ' na ' ~ pocet_slovom(percent, 'percento', 'percentá', 'percent') -%}
              {%- endif -%}
              {%- set ns.vety = ns.vety + [podmet ~ (' svieti ' if jedine else ' svietia ') ~ ako ~ '.'] -%}
              {%- endif -%}
              {%- for co, zoznam in [('Farbu', chyby.farba), ('Nový jas', chyby.jas)] if zoznam -%}
              {%- set ns.vety = ns.vety + [co ~ ' nepotvrdilo: ' ~ ktore(zoznam) ~ '.'] -%}
              {%- endfor -%}
              {%- if nevedia and posun -%}
              {%- set ns.vety = ns.vety + ['Ďalej už bielu neviem posunúť: ' ~ ktore(nevedia) ~ '.'] -%}
              {%- elif nevedia -%}
              {%- set tmave = zapnut | reject('is_state', 'on') | list -%}
              {%- set veta = ktore(nevedia) ~ (' nevedia meniť ' if 1 < nevedia | length < 5 else ' nevie meniť ')
                  ~ ('jas' if povel != 'farba' else ('teplotu svetla' if hodnota in biele else 'farbu')) -%}
              {%- set ns.vety = ns.vety + [veta[:1] | upper ~ veta[1:] ~ (', a ani sa nezaplo.' if tmave
                  else (', preto len ' ~ ('svietia.' if 1 < nevedia | length < 5 else 'svieti.') if chce_zapnut else '.'))] -%}
              {%- endif -%}
              {{ ns.vety | join(' ') }}
              {%- if zive | length < svetla | length -%}
[[ nedostupne() | indent(14, true) ]]
              {%- endif -%}
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  # Svetlá, televízor a všetko, čo hrá. Zásuvky, kúrenie, spotrebiče, sieť ani alarm tu nikdy nie sú.
  redimo_domov_svetla_vypni_vsetko:
    alias: "Redimo Domov: vypni všetko"
    mode: queued
    max: 3
    sequence:
      - variables:
          svetla: "{% from 'redimo_domov.jinja' import svetla_domu %}{{ svetla_domu().split(',') | select | list }}"
          nechat: >-
            {{ [[ nechat | y ]] | select('in', svetla) | list }}
          zhasnut: "{{ svetla | reject('in', nechat) | select('is_state', 'on') | list }}"
          televizory: >-
            {{ [[ (roly("tv.televizory") if modul("tv") else []) | y ]] | reject('is_state', [[ nebezi | y ]]) | list }}
          budi: >-
            {{ states.input_boolean | selectattr('entity_id', 'search', '^input_boolean[.]redimo_domov_budik_zvoni_')
               | selectattr('state', 'eq', 'on') | list | length > 0 }}
          # Prehrávače v izbách domu, ktoré nemá na starosti modul tv ani hudba. Čo v žiadnej izbe nie je, môže hrať inde. Hlasová
          # jednotka práve odpovedá a budík má svoju vetu.
          ine: >-
            {%- set ns = namespace(z=[], jednotky=[]) -%}
            {%- for s in states.assist_satellite if device_id(s.entity_id) -%}
            {%- set ns.jednotky = ns.jednotky + [device_id(s.entity_id)] -%}
            {%- endfor -%}
            {%- for s in states.media_player if s.entity_id not in [[ maju_modul | y ]] and not budi
                and device_id(s.entity_id) not in ns.jednotky and not is_hidden_entity(s.entity_id)
                and area_id(s.entity_id) in [[ profil.miestnosti | map(attribute="oblast_ha") | select | list | y ]]
                and (s.state in ['playing', 'buffering', 'paused']
                     or s.attributes.get('device_class') == 'tv' and s.state not in [[ nebezi | y ]]) -%}
            {%- set ns.z = ns.z + [s.entity_id] -%}
            {%- endfor -%}
            {{ ns.z }}
          vysledok_hudby: {}
      [[ prepni("zhasnut", "homeassistant.turn_off", "true") | trim | indent(6) ]]
      [[ zrus_zelania() | trim | indent(6) ]]
      - repeat:
          for_each: "{{ ine }}"
          sequence:
            - variables:
                vie: "{{ state_attr(repeat.item, 'supported_features') | int(0) }}"
            - action: script.turn_on
              target:
                entity_id: script.redimo_domov_svetla_prepni
              data:
                variables:
                  svetlo: "{{ repeat.item }}"
                  sluzba: >-
                    {{ 'media_player.turn_off' if vie | bitwise_and(256) else ('media_player.media_stop'
                       if vie | bitwise_and(4096) else 'media_player.media_pause') }}
[% if modul("tv") %]
[% for tv in roly("tv.televizory") %]
      - if: "{{ '[[ tv ]]' in televizory }}"
        then:
          - action: script.redimo_domov_tv_urob_[[ tv.split(".")[1] ]]
            continue_on_error: true
            data:
              povel: vypni
[% endfor %]
[% endif %]
[% if modul("hudba") %]
      - action: script.redimo_domov_hudba_kde
        continue_on_error: true
        data:
          miestnost: dom
          hrajuce: true
        response_variable: hra
      - variables:
          repy: "{{ (hra.repy if hra is mapping else []) | reject('in', televizory) | list }}"
      # Volá sa aj s prázdnym zoznamom. Čo by vrátila v podmienke, to by sa za ňu nedostalo.
      - action: script.redimo_domov_hudba_skonci
        continue_on_error: true
        data:
          repy: "{{ repy }}"
          aj_cudzie: true
        response_variable: vysledok_hudby
[% else %]
      - variables:
          repy: []
[% endif %]
      - wait_template: >-
          {{ zhasnut | select('is_state', 'on') | list | length == 0
             and ine | select('is_state', ['playing', 'buffering', 'on']) | list | length == 0 }}
        timeout: 5
        continue_on_timeout: true
      - variables:
          vysledok:
            veta: >-
              {%- from 'redimo_domov.jinja' import zoznam_slovom, pocet_slovom -%}
              {%- set svietia = zhasnut | select('is_state', 'on') | list -%}
              {%- set ostali = nechat | select('is_state', 'on') | map('state_attr', 'friendly_name') | select | list -%}
              {%- set tv = televizory + ine | select('is_state_attr', 'device_class', 'tv') | reject('in', televizory) | list -%}
              {%- set tv_ide = tv | reject('is_state', [[ nebezi | y ]]) | list -%}
              {%- set prehravace = ine | reject('in', tv) | list -%}
              {%- set hraju = prehravace | select('is_state', ['playing', 'buffering', 'on']) | list -%}
              {%- set h = vysledok_hudby if vysledok_hudby is mapping else {} -%}
              {%- set hudba_ide = hraju or h.get('nezastavene') or (repy | length > 0 and h | length == 0) -%}
              {%- set ns = namespace(vypla=[], nejde=[], vety=[]) -%}
              {%- if zhasnut and not svietia -%}{%- set ns.vypla = ns.vypla + ['svetlá'] -%}{%- endif -%}
              {%- if svietia -%}
              {%- set ns.nejde = ns.nejde + [pocet_slovom(svietia | length, 'svetlo', 'svetlá', 'svetiel')] -%}
              {%- endif -%}
              {%- if tv_ide -%}{%- set ns.nejde = ns.nejde + ['televízor'] -%}
              {%- elif tv -%}{%- set ns.vypla = ns.vypla + ['televízor' if tv | length == 1 else 'televízory'] -%}{%- endif -%}
              {%- if hudba_ide -%}{%- set ns.nejde = ns.nejde + ['hudbu'] -%}
              {%- elif (prehravace or repy) and not h.get('po_hlaseni') and not (budi and not prehravace) -%}
              {%- set ns.vypla = ns.vypla + ['hudbu'] -%}
              {%- endif -%}
              {%- if ns.vypla -%}{%- set ns.vety = ns.vety + ['Vypla som ' ~ zoznam_slovom(ns.vypla) ~ '.'] -%}{%- endif -%}
              {%- if ns.nejde -%}
              {%- set ns.vety = ns.vety + ['Nepodarilo sa mi vypnúť ' ~ zoznam_slovom(ns.nejde) ~ '.'] -%}
              {%- endif -%}
              {%- if h.get('po_hlaseni') -%}{%- set ns.vety = ns.vety + ['Hudba skončí hneď po hlásení.'] -%}{%- endif -%}
              {%- if budi -%}
              {%- set ns.vety = ns.vety + ['Zvoní budík. [[ ("Vypneš" if tyka else "Vypnete") | safe ]] ho vetou: vypni budík.'] -%}
              {%- endif -%}
              {%- if ostali -%}{%- set ns.vety = ns.vety + ['Svietiť ostáva ' ~ zoznam_slovom(ostali) ~ '.'] -%}{%- endif -%}
              {{ ns.vety | join(' ') or 'Nič nesvieti ani nehrá.' }}
[[ nedostupne() | indent(14, true) ]]
      - stop: "Hotovo."
        response_variable: vysledok

  # Režim film v izbe s televízorom. Povel zacni svetlá zapamätá a stlmí, čo stmievať nevie, zhasne, nočné a ozdobné nechá a
  # zapne tichý režim, ak už nebol. Povel skonci vráti len to, čo ostalo tak, ako to dom nechal, aj s farbou; čo človek prepol,
  # nechá tak. Tichý režim vypne, len keď je to ešte ten, ktorý zapol film: nikto ho odvtedy neprepol a neprevzala ho noc.
  redimo_domov_svetla_film:
    alias: "Redimo Domov: režim film"
    mode: queued
    max: 5
    sequence:
      - variables:
          nizky: 10
          film: "{{ states('sensor.redimo_domov_svetla_film') }}"
          bezi: "{{ film not in ['nie', 'unknown', 'unavailable', ''] }}"
          stare: >-
            {%- set f = 'sensor.redimo_domov_svetla_film' -%}
            {%- set n, p = state_attr(f, 'nastavene'), state_attr(f, 'predtym') -%}
            {{ {'tv': state_attr(f, 'tv') or '', 'od': state_attr(f, 'od') | float(0), 'ticho': state_attr(f, 'ticho') == true,
                'nastavene': n if n is mapping else {}, 'predtym': p if p is mapping else {}} }}
      # Koniec filmu po vypnutí televízora volá automatika až po poplachu. Tu rozhoduje človek, zastaví ho len plyn.
      - if: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ poplach_svetiel(true) == 'true' }}"
        then:
          - variables:
              vysledok: {ok: false, veta: "Počas poplachu svetlá nemením."}
          - stop: "Poplach."
            response_variable: vysledok
      - if: "{{ povel | default('') == 'skonci' }}"
        then:
          - if: "{{ not bezi }}"
            then:
              - variables:
                  vysledok: {ok: true, veta: "Režim film nebeží."}
              - stop: "Hotovo."
                response_variable: vysledok
          - variables:
              # Vráti sa len svetlo, ktoré má jas aj farbu, ako mu ich nastavil film, alebo je stále zhasnuté.
              vratit: >-
                {%- set ns = namespace(z=[]) -%}
                {%- for e, n in stare.nastavene.items() if states(e) in ['on', 'off'] -%}
                {%- set m = n if n is mapping else {'jas': n | float(0)} -%}
                {%- set jas = m.get('jas', 0) | float(0) -%}
                {%- set teraz = state_attr(e, 'brightness') | float(-99) / 2.55 -%}
                {%- set hs = state_attr(e, 'hs_color') or [0, 101] -%}
                {%- set k = state_attr(e, 'color_temp_kelvin') | float(0) -%}
                {%- set rozdiel = (hs[0] - (m.hs[0] if m.get('hs') else 0)) | abs -%}
                {%- set farba = ([rozdiel, 360 - rozdiel] | min <= 15 and (hs[1] - m.hs[1]) | abs <= 15) if m.get('hs')
                    else ((k - m.k | float(0)) | abs <= 0.05 * m.k | float(0) if m.get('k') else true) -%}
                {%- if (jas == 0 and is_state(e, 'off')) or (jas > 0 and is_state(e, 'on') and (teraz - jas) | abs <= 3 and farba) -%}
                {%- set ns.z = ns.z + [e] -%}
                {%- endif -%}
                {%- endfor -%}
                {{ ns.z }}
              plan: >-
                {%- set ns = namespace(z={}) -%}
                {%- for e in vratit if stare.predtym.get(e, {}).get('jas') -%}
                {%- set ns.z = dict(ns.z, **{e: {'brightness_pct': stare.predtym[e].jas}}) -%}
                {%- endfor -%}
                {{ ns.z }}
              farby: >-
                {%- set ns = namespace(z={}) -%}
                {%- for e in vratit -%}
                {%- set p = stare.predtym.get(e, {}) -%}
                {%- if p.get('hs') -%}{%- set ns.z = dict(ns.z, **{e: {'hs_color': p.hs}}) -%}
                {%- elif p.get('k') -%}{%- set ns.z = dict(ns.z, **{e: {'color_temp_kelvin': p.k}}) -%}
                {%- endif -%}
                {%- endfor -%}
                {{ ns.z }}
              zapnut: "{{ vratit | reject('in', plan) | reject('in', farby) | select('is_state', 'off') | list }}"
          [[ nastav_svetla(true, "true") | trim | indent(10) ]]
          [[ prepni("zapnut", "homeassistant.turn_on", "true") | trim | indent(10) ]]
          - if: >-
              {{ stare.ticho and is_state('input_boolean.redimo_domov_ticho', 'on')
                 and (states['input_boolean.redimo_domov_ticho'].last_changed.timestamp() - stare.od) | abs <= 30[% if modul("rano_vecer") %] and not is_state('input_boolean.redimo_domov_rano_vecer_ticho', 'on')[% endif %] }}
            then:
              - action: input_boolean.turn_off
                continue_on_error: true
                target:
                  entity_id: input_boolean.redimo_domov_ticho
          - wait_template: >-
              [[ nesplnene() | trim | indent(14) ]]
              {%- set jas_nejde = ns.z -%}
              [[ nesplnene("farby") | trim | indent(14) ]]
              {{ (jas_nejde + ns.z) | length == 0 and zapnut | reject('is_state', 'on') | list | length == 0 }}
            timeout: 5
            continue_on_timeout: true
          - variables:
              nejde: >-
                [[ nesplnene() | trim | indent(16) ]]
                {%- set jas_nejde = ns.z -%}
                [[ nesplnene("farby") | trim | indent(16) ]]
                {{ (jas_nejde + ns.z + zapnut | reject('is_state', 'on') | list) | unique | list }}
          - event: redimo_domov_svetla_film
            event_data:
              izba: nie
              tv: ""
              od: 0
              bezal: false
              ticho: false
              predtym: "{{ {} }}"
              nastavene: "{{ {} }}"
          - variables:
              vysledok:
                ok: "{{ nejde | length == 0 }}"
                veta: >-
                  {%- from 'redimo_domov.jinja' import kde, pocet_slovom -%}
                  {%- set tu = kde(film) -%}
                  {%- set prepol = stare.nastavene | reject('in', vratit) | list -%}
                  {%- set ns = namespace(v=['Film skončil.']) -%}
                  {%- if vratit | reject('in', nejde) | list -%}
                  {%- set ns.v = ns.v + ['Svetlá ' ~ tu ~ ' som vrátila, ako boli.'] -%}
                  {%- endif -%}
                  {%- if nejde -%}
                  {%- set ns.v = ns.v + ['Nepodarilo sa mi vrátiť ' ~ pocet_slovom(nejde | length, 'svetlo', 'svetlá', 'svetiel') ~ '.'] -%}
                  {%- endif -%}
                  {%- if prepol -%}
                  {%- set ns.v = ns.v + [('Svetlo' if prepol | length == 1 else 'Svetlá') ~ ', ktoré niekto medzitým prepol, som nechala tak.'] -%}
                  {%- endif -%}
                  {{ ns.v | join(' ') }}
          - stop: "Hotovo."
            response_variable: vysledok
      - variables:
          izby: [[ ns.izby | y ]]
          chcem: >-
            {%- from 'redimo_domov.jinja' import miesto -%}
            {%- set m = miesto(izba | default('', true)) -%}
            {{ m if m in izby else '' }}
          odtial: >-
            {%- from 'redimo_domov.jinja' import miesto -%}
            {%- set m = miesto(odkial | default('', true)) -%}
            {{ m if m in izby else '' }}
          # Televízor s izbou: z roly alebo každý prehrávač druhu tv. Izba z vety, potom tá, kde sa to povedalo, potom bežiaci.
          vyber: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for s in states.media_player if s.entity_id in [[ televizory | y ]] or s.attributes.get('device_class') == 'tv' -%}
            {%- for id_, oblast in izby.items() if oblast and area_id(s.entity_id) == oblast -%}
            {%- set ns.z = ns.z + [{'izba': id_, 'tv': s.entity_id,
                                    'ide': s.state not in ['off', 'standby', 'unavailable', 'unknown']}] -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- set v = (ns.z | selectattr('izba', 'eq', chcem) | list) if chcem
                else ((ns.z | selectattr('izba', 'eq', odtial) | list) or ns.z) -%}
            {{ (v | sort(attribute='ide', reverse=true) | first) if v else {} }}
      - if: "{{ bezi or not vyber }}"
        then:
          - variables:
              vysledok:
                ok: "{{ bezi }}"
                veta: >-
                  {%- from 'redimo_domov.jinja' import kde -%}
                  {%- if bezi -%}Režim film už beží {{ kde(film) }}.
                  {%- elif chcem -%}Nevidím {{ kde(chcem) }} televízor.
                  {%- else -%}Nevidím televízor v žiadnej izbe.
                  {%- endif -%}
          - stop: "Hotovo."
            response_variable: vysledok
      - variables:
          svetla: >-
            {%- from 'redimo_domov.jinja' import svetla_domu -%}
            {{ svetla_domu(vyber.izba).split(',') | select | reject('in', [[ (nechat + roly("svetla.nocne") + ozdobne) | y ]]) | list }}
          svietia: "{{ svetla | select('is_state', 'on') | list }}"
          predtym: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e in svietia -%}
            {%- set d = {} -%}
            [[ stav_svetla() | trim | indent(12) ]]
            {%- set ns.z = dict(ns.z, **{e: d}) -%}
            {%- endfor -%}
            {{ ns.z }}
          # Čo vie jas, stlmí sa; čo už svieti slabo, ostane. Čo jas nevie, zhasne.
          stmievatelne: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for e in svietia if e.startswith('light.')
                and (state_attr(e, 'supported_color_modes') or []) | reject('in', ['onoff', 'unknown']) | list -%}
            {%- set ns.z = ns.z + [e] -%}
            {%- endfor -%}
            {{ ns.z }}
          plan: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e in stmievatelne if predtym[e].get('jas', 100) > nizky -%}
            {%- set ns.z = dict(ns.z, **{e: {'brightness_pct': nizky}}) -%}
            {%- endfor -%}
            {{ ns.z }}
          zhasnut: "{{ svietia | reject('in', stmievatelne) | list }}"
          ticho: "{{ is_state('input_boolean.redimo_domov_ticho', 'off') }}"
      [[ zrus_stmievanie("svietia") | trim | indent(6) ]]
      [[ nastav_svetla(rucne="true") | trim | indent(6) ]]
      [[ prepni("zhasnut", "homeassistant.turn_off", "true") | trim | indent(6) ]]
      - if: "{{ ticho }}"
        then:
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_ticho
      - wait_template: >-
          [[ nesplnene() | trim | indent(10) ]]
          {{ ns.z | length == 0 and zhasnut | select('is_state', 'on') | list | length == 0 }}
        timeout: 5
        continue_on_timeout: true
      - variables:
          nejde: >-
            [[ nesplnene() | trim | indent(12) ]]
            {{ ns.z + zhasnut | select('is_state', 'on') | list }}
      # Najprv urobiť, potom zapísať. Zapíše aj svetlo, ktoré zmenu nepotvrdilo; po filme ho spozná podľa stavu. K jasu si
      # zapíše aj farbu, ktorú svetlo malo: kto ju medzitým zmení, prepol svetlo, aj keď jas nechal.
      - event: redimo_domov_svetla_film
        event_data:
          izba: "{{ vyber.izba }}"
          tv: "{{ vyber.tv }}"
          od: "{{ now().timestamp() | int }}"
          bezal: "{{ vyber.ide }}"
          ticho: "{{ ticho and is_state('input_boolean.redimo_domov_ticho', 'on') }}"
          predtym: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e in plan | list + zhasnut -%}{%- set ns.z = dict(ns.z, **{e: predtym[e]}) -%}{%- endfor -%}
            {{ ns.z }}
          nastavene: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e in plan -%}
            {%- set p = predtym[e] -%}
            {%- set farba = {'hs': p.hs} if p.get('hs') else ({'k': p.k} if p.get('k') else {}) -%}
            {%- set ns.z = dict(ns.z, **{e: dict(farba, jas=nizky)}) -%}
            {%- endfor -%}
            {%- for e in zhasnut -%}{%- set ns.z = dict(ns.z, **{e: {'jas': 0}}) -%}{%- endfor -%}
            {{ ns.z }}
      - variables:
          vysledok:
            ok: "{{ nejde | length == 0 }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import kde, pocet_slovom -%}
              {%- set tu = kde(vyber.izba) -%}
              {%- set stlmene = plan | reject('in', nejde) | list -%}
              {%- set zhasnute = zhasnut | reject('in', nejde) | list -%}
              {%- set ns = namespace(v=['Dobrý film.']) -%}
              {%- if stlmene and zhasnute -%}
              {%- set ns.v = ns.v + ['Svetlá ' ~ tu ~ ' som stlmila a čo stmievať nevie, zhasla.'] -%}
              {%- elif stlmene -%}{%- set ns.v = ns.v + ['Svetlá ' ~ tu ~ ' som stlmila.'] -%}
              {%- elif zhasnute -%}{%- set ns.v = ns.v + ['Svetlá ' ~ tu ~ ' som zhasla.'] -%}
              {%- elif not svietia -%}{%- set ns.v = ns.v + [tu[:1] | upper ~ tu[1:] ~ ' nič nesvieti.'] -%}
              {%- endif -%}
              {%- if nejde -%}
              {%- set ns.v = ns.v + ['Nepodarilo sa mi stlmiť ' ~ pocet_slovom(nejde | length, 'svetlo', 'svetlá', 'svetiel') ~ '.'] -%}
              {%- endif -%}
              {%- if is_state('input_boolean.redimo_domov_ticho', 'on') -%}
              {%- set ns.v = ns.v + ['Čo neponáhľa, kým film beží, len napíšem.'] -%}
              {%- endif -%}
              {{ ns.v | join(' ') }}
      - stop: "Hotovo."
        response_variable: vysledok

  # Vlastné scény: jas a farba svetiel jednej izby pod menom. Povel je uloz, zapni, zabudni alebo zoznam. Ukladať a zabúdať
  # smie len dospelý. Do scény patria len svetlá izby; zásuvka, zámok, brána, ventil ani kúrenie nie, ani keby ich niekto zapísal.
  redimo_domov_svetla_scena:
    alias: "Redimo Domov: scény svetiel"
    mode: queued
    max: 5
    sequence:
      - variables:
          bez_prava: >-
            [[ bez_prava() | trim | indent(12) ]]
          co: "{{ povel | default('', true) | string }}"
          meno_: >-
            {%- set m = meno | default('', true) | string | lower | regex_replace('[^\\w ]+', ' ') | regex_replace(' +', ' ') | trim -%}
            {{ (m | regex_replace('^(scénu|scéna|scény) ', ''))[:40] | trim }}
          kluc: "{{ meno_ | slugify }}"
          sceny: >-
            {%- set s = state_attr('sensor.redimo_domov_svetla_sceny', 'sceny') -%}
            {{ s if s is mapping else {} }}
          mena: "{{ sceny.values() | map(attribute='meno') | sort | list }}"
          kam: >-
            {%- from 'redimo_domov.jinja' import miesto -%}
            {%- set m = miesto(izba | default('', true) or odkial | default('', true)) -%}
            {{ m if m in [[ ns.izby | list | y ]] else '' }}
          od: "{{ now().timestamp() | round(3) }}"
          nepoznam: >-
            {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
            {%- if kluc -%}Scénu {{ meno_ }} nepoznám.{%- else -%}Nepočula som meno scény.{%- endif -%}
            {{ ' Poznám ' ~ zoznam_slovom(mena) ~ '.' if mena else ' Zatiaľ nemám žiadnu.' }}
      - if: "{{ co == 'zoznam' }}"
        then:
          - variables:
              vysledok:
                ok: true
                veta: >-
                  {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
                  {%- if mena -%}{{ 'Mám scénu ' if mena | length == 1 else 'Mám scény ' }}{{ zoznam_slovom(mena) }}.
                  {%- else -%}Zatiaľ nemám žiadnu scénu. [[ ("Ulož" if tyka else "Uložte") | safe ]] ju napríklad vetou ulož svetlá ako večera.
                  {%- endif -%}
          - stop: "Hotovo."
            response_variable: vysledok
      - if: "{{ co == 'uloz' }}"
        then:
          - variables:
              # Meno sa nesmie biť s izbou, zariadením ani iným povelom. Povelom je aj meno, ktoré sa začína slovesom povelu.
              bije_sa: >-
                {%- from 'redimo_domov.jinja' import miesto -%}
                {%- set slova = kluc.split('_') -%}
                {%- set ns = namespace(s='') -%}
                {%- if miesto(meno_) or kluc in (areas() | map('area_name') | map('slugify') | list) -%}{%- set ns.s = 's miestnosťou' -%}
                {%- elif kluc in [[ rezervovane | y ]] or slova[0] in [[ prikazy | y ]]
                    or slova | select('in', ['vsetko', 'vsetky']) | list -%}{%- set ns.s = 's iným povelom' -%}
                {%- else -%}
                {%- for s in states if (s.name | slugify) == kluc -%}{%- set ns.s = 'so zariadením' -%}{%- endfor -%}
                {%- endif -%}
                {{ ns.s }}
              ulozit: >-
                {%- from 'redimo_domov.jinja' import svetla_domu -%}
                {%- set ns = namespace(z={}) -%}
                {%- for e in (svetla_domu(kam).split(',') | select | reject('in', [[ (ozdobne + citlive.z) | y ]]) | list if kam else [])
                    if states(e) in ['on', 'off'] -%}
                {%- set d = {'stav': states(e)} -%}
                {%- if is_state(e, 'on') -%}
                [[ stav_svetla() | trim | indent(16) ]]
                {%- endif -%}
                {%- set ns.z = dict(ns.z, **{e: d}) -%}
                {%- endfor -%}
                {{ ns.z }}
          - if: "{{ bez_prava or not kluc or bije_sa != '' or (kluc not in sceny and sceny | length >= 20) or not kam or not ulozit }}"
            then:
              - variables:
                  vysledok:
                    ok: false
                    veta: >-
                      {%- from 'redimo_domov.jinja' import kde -%}
                      {%- if bez_prava -%}Scény smie ukladať len dospelý z domácnosti.
                      {%- elif not kluc -%}Nepočula som meno scény.
                      {%- elif bije_sa -%}Meno {{ meno_ }} sa bije {{ bije_sa }}. [[ ("Vyber" if tyka else "Vyberte") | safe ]] iné.
                      {%- elif kluc not in sceny and sceny | length >= 20 -%}Mám už dvadsať scén. Najprv niektorú [[ ("vymaž" if tyka else "vymažte") | safe ]], napríklad vetou vymaž scénu a jej meno.
                      {%- elif not kam -%}Neviem, v ktorej miestnosti. {{ [[ bez_izby | y ]] }}
                      {%- else -%}Nevidím {{ kde(kam) }} žiadne svetlo.
                      {%- endif -%}
              - stop: "Hotovo."
                response_variable: vysledok
          - event: redimo_domov_svetla_sceny
            event_data:
              sceny: "{{ dict(sceny, **{kluc: {'meno': meno_, 'izba': kam, 'od': od, 'svetla': ulozit}}) }}"
          - wait_template: "{{ ((state_attr('sensor.redimo_domov_svetla_sceny', 'sceny') or {}).get(kluc) or {}).get('od') == od }}"
            timeout: 5
            continue_on_timeout: true
          - variables:
              vysledok:
                ok: "{{ wait.completed }}"
                veta: >-
                  {%- from 'redimo_domov.jinja' import kde -%}
                  {%- if not wait.completed -%}Scénu sa mi nepodarilo uložiť.
                  {%- elif kluc in sceny -%}Scénu {{ meno_ }} som prepísala podľa svetiel {{ kde(kam) }}.
                  {%- else -%}Zapamätala som si svetlá {{ kde(kam) }} ako {{ meno_ }}.
                  {%- endif -%}
          - stop: "Hotovo."
            response_variable: vysledok
      - if: "{{ co == 'zabudni' }}"
        then:
          - if: "{{ bez_prava or kluc not in sceny }}"
            then:
              - variables:
                  vysledok:
                    ok: false
                    veta: "{{ 'Scény smie mazať len dospelý z domácnosti.' if bez_prava else nepoznam }}"
              - stop: "Hotovo."
                response_variable: vysledok
          - event: redimo_domov_svetla_sceny
            event_data:
              sceny: >-
                {%- set ns = namespace(z={}) -%}
                {%- for k, v in sceny.items() if k != kluc -%}{%- set ns.z = dict(ns.z, **{k: v}) -%}{%- endfor -%}
                {{ ns.z }}
          - wait_template: "{{ kluc not in (state_attr('sensor.redimo_domov_svetla_sceny', 'sceny') or {}) }}"
            timeout: 5
            continue_on_timeout: true
          - variables:
              vysledok:
                ok: "{{ wait.completed }}"
                veta: "{{ 'Zabudla som scénu ' ~ sceny[kluc].meno ~ '.' if wait.completed else 'Scénu sa mi nepodarilo zabudnúť.' }}"
          - stop: "Hotovo."
            response_variable: vysledok
      - if: "{{ co != 'zapni' or kluc not in sceny }}"
        then:
          - variables:
              vysledok:
                ok: false
                veta: "{{ nepoznam if co == 'zapni' else 'Tomu som nerozumela.' }}"
          - stop: "Hotovo."
            response_variable: vysledok
      - variables:
          scena: "{{ sceny[kluc] }}"
          # Len svetlá, ktoré do izby scény patria aj teraz a odpovedajú.
          ciele: >-
            {%- from 'redimo_domov.jinja' import svetla_domu -%}
            {%- set tu = svetla_domu(scena.izba).split(',') | select | reject('in', [[ (ozdobne + citlive.z) | y ]]) | list -%}
            {%- set svetla = scena.svetla if scena.svetla is mapping else {} -%}
            {{ svetla | select('in', tu) | reject('is_state', ['unavailable', 'unknown']) | list }}
          plan: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e in ciele if scena.svetla[e].stav == 'on' and scena.svetla[e].get('jas') -%}
            {%- set ns.z = dict(ns.z, **{e: {'brightness_pct': scena.svetla[e].jas}}) -%}
            {%- endfor -%}
            {{ ns.z }}
          farby: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e in ciele if scena.svetla[e].stav == 'on' -%}
            {%- set p = scena.svetla[e] -%}
            {%- if p.get('hs') -%}{%- set ns.z = dict(ns.z, **{e: {'hs_color': p.hs}}) -%}
            {%- elif p.get('k') -%}{%- set ns.z = dict(ns.z, **{e: {'color_temp_kelvin': p.k}}) -%}
            {%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
          zapnut: >-
            {{ ciele | reject('in', plan) | reject('in', farby) | select('is_state', 'off')
               | select('in', scena.svetla | dictsort | selectattr('1.stav', 'eq', 'on') | map(attribute='0') | list) | list }}
          zhasnut: >-
            {{ ciele | select('is_state', 'on')
               | select('in', scena.svetla | dictsort | selectattr('1.stav', 'eq', 'off') | map(attribute='0') | list) | list }}
[% if denne %]
      - event: redimo_domov_svetla_rucne
        event_data:
          pridaj: "{{ ciele }}"
[% endif %]
      [[ zrus_stmievanie("ciele") | trim | indent(6) ]]
      [[ nastav_svetla(true, "true") | trim | indent(6) ]]
      [[ prepni("zapnut", "homeassistant.turn_on", "true") | trim | indent(6) ]]
      [[ prepni("zhasnut", "homeassistant.turn_off", "true") | trim | indent(6) ]]
      # Scéna platí, až keď ju svetlá hlásia celú: jas aj farbu.
      - wait_template: >-
          [[ nesplnene() | trim | indent(10) ]]
          {%- set jas_nejde = ns.z -%}
          [[ nesplnene("farby") | trim | indent(10) ]]
          {{ (jas_nejde + ns.z) | length == 0 and zapnut | reject('is_state', 'on') | list | length == 0
             and zhasnut | select('is_state', 'on') | list | length == 0 }}
        timeout: 5
        continue_on_timeout: true
      - variables:
          nejde: >-
            [[ nesplnene() | trim | indent(12) ]]
            {%- set jas_nejde = ns.z -%}
            [[ nesplnene("farby") | trim | indent(12) ]]
            {{ (jas_nejde + ns.z + zapnut | reject('is_state', 'on') | list + zhasnut | select('is_state', 'on') | list) | unique | list }}
          vysledok:
            ok: "{{ ciele | length > 0 and nejde | length == 0 }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import pocet_slovom -%}
              {%- set chyba = scena.svetla | reject('in', ciele) | list -%}
              {%- if not ciele -%}Svetlá zo scény {{ scena.meno }} teraz nevidím.
              {%- elif nejde -%}Scénu {{ scena.meno }} som zapla, ale celú ju nepotvrdilo {{ pocet_slovom(nejde | length, 'svetlo', 'svetlá', 'svetiel') }}.
              {%- else -%}Scéna {{ scena.meno }} je zapnutá.
              {%- endif -%}
              {%- if ciele and chyba %} {{ pocet_slovom(chyba | length, 'zariadenie', 'zariadenia', 'zariadení') | capitalize }} zo scény
              {{- ' som vynechala, teraz do izby nepatria alebo neodpovedajú.' if chyba | length > 1
                  else ' som vynechala, teraz do izby nepatrí alebo neodpovedá.' }}{% endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  # Ozdobné svetlá na povel: zapni alebo vypni, s dnes až do štvrtej ráno. Na dnes ich smie vypnúť len dospelý.
  redimo_domov_svetla_ozdobne:
    alias: "Redimo Domov: ozdobné svetlá"
    mode: queued
    max: 5
    sequence:
[% if ozdobne %]
      - variables:
          bez_prava: >-
            [[ bez_prava() | trim | indent(12) ]]
          zapni: "{{ povel | default('', true) == 'zapni' }}"
          na_dnes: "{{ not zapni and dnes | default(false) | bool(false) }}"
          zive: >-
            {{ [[ ozdobne | y ]] | reject('is_state', ['unavailable', 'unknown']) | list }}
          zmenit: "{{ zive | select('is_state', 'off' if zapni else 'on') | list }}"
          faza: >-
            [[ faza() | trim | indent(12) ]]
          vypnute_do: "{{ state_attr('sensor.redimo_domov_svetla_ozdobne', 'vypnute_do') | float(0) }}"
      [[ prepni("zmenit", "\"homeassistant.turn_{{ 'on' if zapni else 'off' }}\"", "true") | trim | indent(6) ]]
      - wait_template: "{{ zmenit | select('is_state', 'off' if zapni else 'on') | list | length == 0 }}"
        timeout: 5
        continue_on_timeout: true
      - variables:
          nejde: "{{ zmenit | select('is_state', 'off' if zapni else 'on') | list }}"
          # Zapnuté potme zhasne dom sám, keď skončí večer alebo ráno. Vypnuté dospelým v tomto večeri či ráne už sám nezapne.
          tma: "{{ is_state('sun.sun', 'below_horizon') }}"
          stav: >-
            {%- set stary = states('sensor.redimo_domov_svetla_ozdobne') -%}
            {{ (stary if bez_prava else faza.kluc ~ '|vypnute') if not zapni
               else (faza.kluc ~ '|zapnute' if tma else stary) }}
          # Čo pri zapínaní potme neodpovedalo, zapne automatizácia, keď sa ozve.
          cakaju: >-
            {{ [[ ozdobne | y ]] | reject('is_state', 'on') | list if zapni and tma
               else ([] if not bez_prava else state_attr('sensor.redimo_domov_svetla_ozdobne', 'cakaju') or []) }}
          kedy: >-
            {%- set styri = today_at('04:00') + timedelta(days=1 if now().hour >= 4 else 0) -%}
            {{ 0 if zapni and not bez_prava else (styri.timestamp() if na_dnes and not bez_prava else vypnute_do) }}
      - event: redimo_domov_svetla_ozdobne
        event_data:
          stav: "{{ stav }}"
          vypnute_do: "{{ kedy }}"
          cakaju: "{{ cakaju }}"
      - variables:
          vysledok:
            ok: "{{ zive | length > 0 and nejde | length == 0 }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import pocet_slovom -%}
              {%- if not zive -%}Ozdobné svetlá neodpovedajú.
              {%- elif nejde -%}Nepodarilo sa mi {{ 'zapnúť' if zapni else 'vypnúť' }} {{ pocet_slovom(nejde | length, 'ozdobné svetlo', 'ozdobné svetlá', 'ozdobných svetiel') }}.
              {%- elif zapni -%}{{ 'Zapla som ozdobné svetlá.' if zmenit else 'Ozdobné svetlá už svietia.' }}
              {%- else -%}{{ 'Vypla som ozdobné svetlá.' if zmenit else 'Ozdobné svetlá nesvietia.' }}
              {%- endif -%}
              {%- if na_dnes and bez_prava %} Na celý deň ich smie vypnúť len dospelý z domácnosti.
              {%- elif na_dnes %} Dnes ich už sama nezapnem.
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok
[% else %]
      - variables:
          vysledok: {ok: false, veta: "Ozdobné svetlá nemám určené. [[ ("Povedz" if tyka else "Povedzte") | safe ]] agentovi, ktoré to sú."}
      - stop: "Hotovo."
        response_variable: vysledok
[% endif %]

  # Skúška nanečisto (redimo_domov_nanecisto): čo modul sám zhasne v noci (kedy noc) a v prázdnom dome (kedy odchod). Nič nemení,
  # podmienky sú tie isté makrá ako v automatizáciách.
  redimo_domov_svetla_nanecisto:
    alias: "Redimo Domov: svetlá nanečisto"
    mode: parallel
    max: 5
    variables:
      # Najbližšia noc. Keď sa už začala, teraz.
      noc_cas: >-
        {%- set od = states('input_datetime.redimo_domov_svetla_noc_cas') -%}
        {%- set t = today_at(od[:5]) if od[2:3] == ':' else now() -%}
        {%- set t = t if t > now() else (now() if (now() - t).total_seconds() < 21600 else t + timedelta(days=1)) -%}
        {{ t.strftime('%Y-%m-%dT%H:%M') }}
      noc_zhasina: "[[ noc_zhasina("noc_cas") ]]"
      noc_vypnute: "{{ is_state('input_boolean.redimo_domov_svetla_noc', 'on') and not noc_zhasina }}"
[% if prazdny_dom %]
      prazdny_zhasina: "[[ prazdny_zhasina() ]]"
[% endif %]
    sequence:
      - variables:
          vysledok:
            veta: >-
              {%- from 'redimo_domov.jinja' import cas_slovom -%}
              {%- set v = '' -%}
              {%- if kedy == 'noc' and noc_zhasina -%}
              {%- set v = 'Keď už všetci spia, najskôr ' ~ cas_slovom(noc_cas, 'o') ~ ' zhasnem zabudnuté svetlá.' -%}
              {%- elif kedy == 'noc' and noc_vypnute -%}
              {%- set v = 'Zabudnuté svetlá dnes v noci nezhasnem, zhasínanie je na dnes vypnuté.' -%}
[% if prazdny_dom %]
              {%- elif kedy == 'odchod' and prazdny_zhasina -%}
              {%- set v = 'Keď bude dom desať minút prázdny, zhasnem, čo svieti.' -%}
[% endif %]
              {%- endif -%}
              {{ v }}
      - stop: "Hotovo."
        response_variable: vysledok

automation:
[% if denne %]
  - id: redimo_domov_svetla_uvolni
    alias: "Svetlá: ručná farba platí do zhasnutia"
    mode: queued
    triggers:
      - trigger: state
        entity_id: [[ denne | y ]]
        to: "off"
    actions:
      - event: redimo_domov_svetla_rucne
        event_data:
          zrus: "{{ [trigger.entity_id] }}"

  - id: redimo_domov_svetla_rucna_farba
    alias: "Svetlá: pamätať si odtieň zvolený v aplikácii"
    mode: queued
    triggers:
      - trigger: state
        entity_id: [[ denne | y ]]
    conditions:
      - >-
        {%- set s, p = trigger.to_state, trigger.from_state -%}
        {{ s is not none and s.state == 'on' and s.context.user_id is not none and p is not none and p.state == 'on'
           and (s.attributes.get('color_temp_kelvin') != p.attributes.get('color_temp_kelvin')
                or s.attributes.get('hs_color') != p.attributes.get('hs_color')) }}
    actions:
      - event: redimo_domov_svetla_rucne
        event_data:
          pridaj: "{{ [trigger.entity_id] }}"

  - id: redimo_domov_svetla_biela
    alias: "Svetlá: biela podľa slnka"
    triggers:
      - trigger: time_pattern
        minutes: "/5"
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_svetla_podla_dna', 'on') and states('sun.sun') in ['above_horizon', 'below_horizon'] }}"
      - "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel() }}"
    actions:
      - variables:
          ciel: "{{ states('input_number.redimo_domov_svetla_' ~ ('den' if is_state('sun.sun', 'above_horizon') else 'vecer')) | int(0) }}"
      - repeat:
          for_each: [[ denne | y ]]
          sequence:
            - variables:
                e: "{{ repeat.item }}"
                k: "{{ [state_attr(e, 'max_color_temp_kelvin') | int(6500), [ciel, state_attr(e, 'min_color_temp_kelvin') | int(2700)] | max] | min }}"
            - condition: template
              value_template: >-
                {{ 2700 <= ciel <= 6500 and is_state(e, 'on') and 'color_temp' in (state_attr(e, 'supported_color_modes') or [])
                   and e not in (state_attr('sensor.redimo_domov_svetla_rucne', 'svetla') or [])
                   and e not in (state_attr('sensor.redimo_domov_svetla_stmievanie', 'plan') or {})
                   and e not in (state_attr('sensor.redimo_domov_svetla_film', 'nastavene') or {})
                   and not is_state('script.redimo_domov_svetla_scena', 'on')
                   and state_attr(e, 'color_temp_kelvin') != k }}
            - action: script.turn_on
              target: {entity_id: script.redimo_domov_svetla_prepni}
              data:
                variables:
                  svetlo: "{{ e }}"
                  sluzba: light.turn_on
                  udaje: "{{ {'color_temp_kelvin': k} }}"
[% endif %]

  # Pri reštarte dostanú aj nezmenené svetlá nový čas zmeny. Jas aj odtieň musí naďalej sedieť.
  - id: redimo_domov_svetla_obnov_stmievanie
    alias: "Svetlá: obnoviť rozbehnuté zhasínanie"
    triggers:
      - trigger: homeassistant
        event: start
    conditions:
      - "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel() }}"
      - "{{ (state_attr('sensor.redimo_domov_svetla_stmievanie', 'plan') or {}) | length > 0 }}"
    actions:
      - event: redimo_domov_svetla_stmievanie
        event_data:
          plan: >-
            {%- set ns = namespace(z={}) -%}
            {%- for e, p in (state_attr('sensor.redimo_domov_svetla_stmievanie', 'plan') or {}).items()
                if is_state(e, 'on') and p.od <= now().timestamp() < p.od + p.trvanie -%}
            {%- set ns.z = dict(ns.z, **{e: dict(p, obnovene=now().timestamp())}) -%}
            {%- endfor -%}
            {{ ns.z }}

  - id: redimo_domov_svetla_stmievaj
    alias: "Svetlá: ďalší krok pomalého zhasínania"
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        seconds: "/10"
    conditions:
      - "{{ (state_attr('sensor.redimo_domov_svetla_stmievanie', 'plan') or {}) | length > 0 }}"
    actions:
      - variables:
          stare: "{{ state_attr('sensor.redimo_domov_svetla_stmievanie', 'plan') or {} }}"
          kroky: >-
            {%- from 'redimo_domov.jinja' import poplach_svetiel, svetla_domu -%}
            {%- set povolene = [] if poplach_svetiel() else svetla_domu().split(',') | reject('in', [[ citlive.z | y ]]) | list -%}
            {%- set ns = namespace(plan={}, posli=[]) -%}
            {%- for e, p in stare.items() if e in povolene and is_state(e, 'on') and states[e].last_changed.timestamp() <= p.get('obnovene', p.od)
                and (state_attr(e, 'brightness') | float(-10) / 2.55 - p.ocakava) | abs <= 1
                and state_attr(e, 'color_temp_kelvin') == p.k and (state_attr(e, 'hs_color') or []) | list == (p.hs or []) | list -%}
            {%- set ostava = p.trvanie - (now().timestamp() - p.od) -%}
            {%- set jas = [1, (p.jas * ostava / p.trvanie) | round | int] | max if ostava > 0 else 0 -%}
            {%- if jas > 0 -%}{%- set ns.plan = dict(ns.plan, **{e: dict(p, ocakava=jas)}) -%}{%- endif -%}
            {%- if jas < p.ocakava -%}{%- set ns.posli = ns.posli + [e] -%}{%- endif -%}
            {%- endfor -%}
            {{ {'plan': ns.plan, 'posli': ns.posli} }}
      - event: redimo_domov_svetla_stmievanie
        event_data:
          plan: "{{ kroky.plan }}"
      - repeat:
          for_each: "{{ kroky.posli }}"
          sequence:
            - condition: template
              value_template: "{{ is_state(repeat.item, 'on') }}"
            - action: script.turn_on
              target: {entity_id: script.redimo_domov_svetla_prepni}
              data:
                variables:
                  svetlo: "{{ repeat.item }}"
                  sluzba: light.turn_off
                  udaje: "{{ {'brightness_pct': kroky.plan[repeat.item].ocakava} if repeat.item in kroky.plan else {} }}"

  - id: redimo_domov_svetla_prerus
    alias: "Svetlá: pri poplachu zrušiť čakanie aj zhasínanie"
    triggers:
      - trigger: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ poplach_svetiel() == 'true' }}"
      - trigger: homeassistant
        event: start
    conditions:
      - "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ poplach_svetiel() == 'true' }}"
    actions:
      - event: redimo_domov_svetla_zelanie
        event_data:
          zrus: "{{ (state_attr('sensor.redimo_domov_svetla_zelania', 'zelania') or {}) | list }}"
      - event: redimo_domov_svetla_stmievanie
        event_data: {plan: "{{ {} }}"}

  - id: redimo_domov_svetla_vypinac
    alias: "Svetlá: vypnutie zruší čakajúci povel"
    triggers:
      - trigger: template
        value_template: >-
          {%- set z = state_attr('sensor.redimo_domov_svetla_zelania', 'zelania') or {} -%}
          {{ z.values() | selectattr('vypinace', 'defined') | map(attribute='vypinace') | sum(start=[])
             | reject('is_state', 'on') | list | length > 0 }}
    actions:
      - event: redimo_domov_svetla_zelanie
        event_data:
          zrus: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for e, v in (state_attr('sensor.redimo_domov_svetla_zelania', 'zelania') or {}).items()
                if v.get('vypinace', []) | reject('is_state', 'on') | list -%}
            {%- set ns.z = ns.z + [e] -%}
            {%- endfor -%}
            {{ ns.z }}

  # Návrat svetla spustí doručenie hneď. Minútová kontrola zachytí súbeh a odstráni staré želania.
  - id: redimo_domov_svetla_neskore
    alias: "Svetlá: neskoro ohlásené svetlo dostane posledné želanie"
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: template
        value_template: >-
          {{ (state_attr('sensor.redimo_domov_svetla_zelania', 'zelania') or {}) | select('is_state', ['on', 'off']) | list | length > 0 }}
      - trigger: time_pattern
        minutes: "/1"
    conditions:
      - "{{ (state_attr('sensor.redimo_domov_svetla_zelania', 'zelania') or {}) | length > 0 }}"
    actions:
      - variables:
          zelania: "{{ state_attr('sensor.redimo_domov_svetla_zelania', 'zelania') or {} }}"
          teraz: "{{ now().timestamp() }}"
          vratene: "{{ zelania | list | reject('is_state', ['unavailable', 'unknown']) | list }}"
          stare: "{{ zelania | list | reject('in', vratene) | list }}"
          splnit: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for e in vratene if is_state(e, 'on') and states[e] is not none
                and teraz <= zelania[e].get('koniec', 0) | float(0)
                and not (zelania[e].get('vypinace', []) | reject('is_state', 'on') | list) -%}
            {%- set ns.z = ns.z + [e] -%}
            {%- endfor -%}
            {{ ns.z }}
          prec: >-
            {%- set ns = namespace(z=vratene | reject('in', splnit) | list) -%}
            {%- for e in stare if zelania[e].get('koniec', 0) | float(0) <= teraz -%}{%- set ns.z = ns.z + [e] -%}{%- endfor -%}
            {{ ns.z }}
      # Platnosť želania skontroluje znova až skript na rade.
      - if: "{{ prec | length > 0 }}"
        then:
          - event: redimo_domov_svetla_zelanie
            event_data:
              zrus: "{{ prec }}"
      - repeat:
          for_each: "{{ splnit }}"
          sequence:
            - action: script.redimo_domov_svetla_nastav
              continue_on_error: true
              data:
                svetlo: "{{ repeat.item }}"
                povel: "{{ zelania[repeat.item].povel }}"
                hodnota: "{{ zelania[repeat.item].hodnota }}"
                jas_spolu: "{{ zelania[repeat.item].get('jas_spolu', 0) }}"
                doruc: "{{ zelania[repeat.item] }}"

[% if prazdny_dom %]
  - id: redimo_domov_svetla_prazdny_dom
    alias: "Svetlá: zhasnúť prázdny dom"
    description: "Zhasne, čo svietilo pri odchode. Čo sa zapne neskôr, nechá svietiť."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: template
        id: odchod
        value_template: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ not niekto_doma() }}"
        for:
          minutes: 10
      - trigger: homeassistant
        id: start
        event: start
    variables:
      snimace: [[ ns.pohyb.values() | sum(start=[]) | y ]]
      # Ozdobné svetlá v prázdnom dome vypína ich vlastná automatizácia, len keď to človek chce.
      nechat: [[ (nechat + ozdobne) | y ]]
      # Po štarte nevie, čo svietilo pri odchode, preto berie to, čo svietilo pri štarte.
      hranica: "{{ now().timestamp() + (60 if trigger.id == 'start' else -600) }}"
    conditions:
      - "[[ prazdny_zhasina() ]]"
      - "{% from 'redimo_domov.jinja' import niekto_doma %}{{ not niekto_doma() }}"
    actions:
      - if: "{{ trigger.id == 'start' }}"
        then:
          - delay:
              minutes: 10
      # Pohyb znamená, že doma predsa niekto je. Počká, najviac dve hodiny.
      - wait_template: >-
          {% from 'redimo_domov.jinja' import niekto_doma -%}
          {%- set ns = namespace(ticho=true) -%}
          {%- for s in snimace if states[s] is not none and (is_state(s, 'on')
              or (now() - states[s].last_changed).total_seconds() < 540) -%}{%- set ns.ticho = false -%}{%- endfor -%}
          {{ ns.ticho or niekto_doma() == 'true' }}
        timeout:
          hours: 2
        continue_on_timeout: false
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ not niekto_doma() }}"
      # „Dnes nezhasínaj“ mohol niekto povedať, kým sa čakalo.
      - condition: template
        value_template: "[[ smie_zhasinat() ]]"
      - variables:
          zhasnut: >-
            {%- from 'redimo_domov.jinja' import svetla_domu -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for s in svetla_domu().split(',') | select | reject('in', nechat) | select('is_state', 'on')
                if states[s].last_changed.timestamp() <= hranica -%}{%- set ns.z = ns.z + [s] -%}{%- endfor -%}
            {{ ns.z }}
      [[ prepni("zhasnut", "homeassistant.turn_off") | trim | indent(6) ]]
      # Kto sa vrátil práve v tej chvíli, neostane potme.
      [[ pocka_na_zhasnutie("zhasnut") | trim | indent(6) ]]
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
      [[ prepni("(zhasnut | select('is_state', 'off') | list)" | safe, "homeassistant.turn_on") | trim | indent(6) ]]

[% endif %]
  - id: redimo_domov_svetla_film_koniec
    alias: "Svetlá: koniec filmu"
    description: >-
      Po filme vráti svetlá v izbe, keď televízor, ktorý počas filmu bežal, je minútu vypnutý, alebo keď pol hodiny nič nehrá.
      Televízor, ktorý neodpovedá, nie je vypnutý: vtedy čaká. Čo človek medzitým prepol, nechá tak. Nič nehovorí.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    variables:
      film: sensor.redimo_domov_svetla_film
      tv: "{{ state_attr(film, 'tv') or '' }}"
      bezal: "{{ state_attr(film, 'bezal') == true }}"
      ide: "{{ states(tv) not in ['off', 'standby', 'unavailable', 'unknown'] if tv else false }}"
      vypnuty: "{{ states(tv) in ['off', 'standby'] if tv else false }}"
      hra: "{{ states(tv) in ['playing', 'buffering', 'on'] if tv else false }}"
      # Po štarte sú časy zmien čerstvé, koniec sa preto len posunie, nikdy nepríde skôr.
      ticho: >-
        {%- set zmena = states[tv].last_changed.timestamp() if tv and states[tv] is not none else 0 -%}
        {{ now().timestamp() - [state_attr(film, 'od') | float(0), zmena] | max }}
    conditions:
      - "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel() }}"
      - "{{ states(film) not in ['nie', 'unknown', 'unavailable', ''] }}"
    actions:
      # Televízor, ktorý bežal už počas filmu, si zapíše. Vypnutý pred filmom ešte neznamená koniec.
      - if: "{{ ide and not bezal }}"
        then:
          - event: redimo_domov_svetla_film
            event_data:
              izba: "{{ states(film) }}"
              tv: "{{ tv }}"
              od: "{{ state_attr(film, 'od') | float(0) }}"
              bezal: true
              ticho: "{{ state_attr(film, 'ticho') == true }}"
              predtym: "{{ state_attr(film, 'predtym') or {} }}"
              nastavene: "{{ state_attr(film, 'nastavene') or {} }}"
      - condition: template
        value_template: "{{ (bezal and vypnuty and ticho >= 60) or (vypnuty and not bezal and ticho >= 1800) or (ide and not hra and ticho >= 1800) }}"
      - action: script.redimo_domov_svetla_film
        continue_on_error: true
        data:
          povel: skonci

[% if ozdobne %]
  - id: redimo_domov_svetla_ozdobne
    alias: "Svetlá: ozdobné svetlá"
    description: >-
      V nastavenom období rozsvieti ozdobné svetlá za súmraku a ráno pred svitaním. Večer zhasnú najskôr v nastavený čas a až keď
      všetci spia, ráno so svitaním. Čo človek v tom večeri alebo ráne vypne či zapne sám, nechá tak. Svetlo, ktoré pri zapínaní
      neodpovedalo, zapne, keď sa v tom istom večeri či ráne ozve.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    variables:
      faza: >-
        [[ faza() | trim | indent(8) ]]
      stav: "{{ states('sensor.redimo_domov_svetla_ozdobne') }}"
      zaznam: "{{ stav.split('|')[0] if '|' in stav else '' }}"
      krok: "{{ stav.split('|')[1] if '|' in stav else '' }}"
      vypnute_do: "{{ state_attr('sensor.redimo_domov_svetla_ozdobne', 'vypnute_do') | float(0) }}"
      cakaju: "{{ state_attr('sensor.redimo_domov_svetla_ozdobne', 'cakaju') or [] }}"
      svieti: >-
        {{ [[ ozdobne | y ]] | select('is_state', 'on') | list }}
      doma: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
[% if ns.vsetci %]
      prazdny: "{{ not doma and is_state('input_boolean.redimo_domov_svetla_ozdobne_prazdny', 'on') }}"
[% else %]
      prazdny: false
[% endif %]
      # zapni na začiatku večera či rána, doplnit keď sa ozve svetlo, ktoré pri zapínaní neodpovedalo, vypni po konci večera či
      # rána (večer až keď všetci spia), prazdny keď všetci odišli. Prázdny dom sa rozhoduje podľa toho, čo naozaj svieti, aj
      # keď si dom ešte nič nezapísal; čo po vypnutí zapol človek na diaľku, nechá tak.
      urob: >-
        {%- from 'redimo_domov.jinja' import niekto_hore -%}
        {%- set moze = faza.okno and faza.sezona and not prazdny -%}
        {%- if prazdny and svieti and krok != 'prazdny' -%}prazdny
        {%- elif moze and now().timestamp() >= vypnute_do and not (zaznam == faza.kluc and krok in ['zapnute', 'vypnute']) -%}zapni
        {%- elif moze and zaznam == faza.kluc and krok == 'zapnute'
            and cakaju | reject('is_state', ['unavailable', 'unknown']) | list -%}doplnit
        {%- elif krok == 'zapnute' and not (faza.okno and zaznam == faza.kluc)
            and not (zaznam.endswith('_vecer') and doma and niekto_hore() == 'true') -%}vypni
        {%- endif -%}
    conditions:
      - "{{ urob != '' }}"
    actions:
      - variables:
          zapnut: "{{ urob in ['zapni', 'doplnit'] }}"
          zmenit: >-
            {{ (cakaju if urob == 'doplnit' else [[ ozdobne | y ]]) | select('is_state', 'off' if zapnut else 'on') | list }}
      [[ prepni("zmenit", "\"homeassistant.turn_{{ 'on' if zapnut else 'off' }}\"") | trim | indent(6) ]]
      - wait_template: "{{ zmenit | select('is_state', 'off' if zapnut else 'on') | list | length == 0 }}"
        timeout: 15
        continue_on_timeout: true
      # Najprv urobiť, potom zapísať. Zapnuté je to, čo svetlá potvrdili; čo nie, čaká, kým sa ozve.
      - event: redimo_domov_svetla_ozdobne
        event_data:
          stav: >-
            {{ (zaznam if urob in ['vypni', 'doplnit'] else faza.kluc) ~ '|'
               ~ {'zapni': 'zapnute', 'doplnit': 'zapnute', 'vypni': 'vypnute', 'prazdny': 'prazdny'}[urob] }}
          vypnute_do: "{{ vypnute_do }}"
          cakaju: >-
            {{ [[ ozdobne | y ]] | reject('is_state', 'on') | list if urob == 'zapni'
               else (cakaju | reject('is_state', 'on') | list if urob == 'doplnit' else []) }}

[% endif %]
[# Zhasne a zapíše si, čo tú noc zhasol a či sa už pýtal. Svetlo, ktoré neposlúchlo, si nezapíše a neskôr to skúsi znova. #]
[% macro zhasni_v_noci(zoznam, predtym, opytane) %]
- variables:
    zhasnut: "{{ [[ zoznam | safe ]] }}"
- repeat:
    for_each: "{{ zhasnut }}"
    sequence:
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_svetla_prepni
        data:
          variables:
            svetlo: "{{ repeat.item }}"
            sluzba: homeassistant.turn_off
- wait_template: "{{ zhasnut | select('is_state', 'on') | list | length == 0 }}"
  timeout: 15
  continue_on_timeout: true
- event: redimo_domov_svetla_noc
  event_data:
    noc: "{{ noc }}"
    opytane: "{{ [[ opytane | safe ]] }}"
    zhasnute: "{{ [[ predtym | safe ]] + zhasnut | reject('is_state', 'on') | list }}"
[% endmacro %]
  - id: redimo_domov_svetla_noc
    alias: "Svetlá: zhasnúť zabudnuté v noci"
    description: >-
      Keď už všetci spia, zhasne, čo ostalo svietiť. Kým je niekto hore, čaká, a v izbe bez snímača pohybu sa raz za noc spýta.
    mode: single
    max_exceeded: silent
    triggers:
      # Najskôr od tohto času a potom, len čo sa dom upokojí.
      - trigger: time
        at: input_datetime.redimo_domov_svetla_noc_cas
      - trigger: state
        entity_id: sensor.redimo_domov_bdenie
        to: "pokoj"
      # Reštart uprostred noci, zmeškaný čas a svetlo zabudnuté až nad ránom.
      - trigger: time_pattern
        minutes: "/10"
    variables:
      # Začiatok tejto noci v sekundách, cez deň nula. Noc trvá do rána podľa nastavenia, najmenej štyri a najviac desať hodín.
      noc: >-
        {%- set od, po = states('input_datetime.redimo_domov_svetla_noc_cas'), states('input_datetime.redimo_domov_noc_do') -%}
        {%- if od[2:3] == ':' -%}
        {%- set dnes = today_at(od) -%}
        {%- set zaciatok = dnes if dnes <= now() else dnes - timedelta(days=1) -%}
        {%- set do_rana = (today_at(po) - dnes).total_seconds() % 86400 if po[2:3] == ':' else 0 -%}
        {{ zaciatok.timestamp() | int if (now() - zaciatok).total_seconds() < [14400, [do_rana, 36000] | min] | max else 0 }}
        {%- else -%}0{%- endif -%}
      stare: >-
        {%- set s = states['sensor.redimo_domov_svetla_v_noci'] -%}
        {%- set dnes = s is not none and s.state == noc | string -%}
        {{ {'opytane': dnes and s.attributes.get('opytane') | bool(false),
            'zhasnute': (s.attributes.get('zhasnute') or []) | list if dnes else []} }}
      snimace: [[ ns.pohyb | y ]]
      # Ozdobné svetlá zhasína ich vlastná automatizácia, keď všetci spia.
      nechat: [[ (nechat + roly("svetla.nocne") + ozdobne) | unique | list | y ]]
      # Čo svieti aspoň pol hodiny. Čo dom túto noc už zhasol a svieti zas, to si zažal človek a nechá mu to. „Vidi“ sú svetlá
      # v izbe, kde by snímač človeka prezradil. Snímač, ktorý mlčí alebo celé hodiny hlási pohyb, nevidí nič.
      zabudnute: >-
        {%- from 'redimo_domov.jinja' import svetla_domu -%}
        {%- set ns = namespace(vidi=[], pohyb=[], z=[]) -%}
        {%- for izba, oblast in [[ ns.izby | y ]].items() -%}
        {%- for s in states.binary_sensor if s.state in ['on', 'off'] and (s.entity_id in snimace.get(izba, [])
            or s.attributes.get('device_class') in ['motion', 'occupancy', 'presence'] and area_id(s.entity_id) == oblast) -%}
        {%- set trva = (now() - s.last_changed).total_seconds() -%}
        {%- set tu = svetla_domu(izba).split(',') -%}
        {%- if s.state == 'off' or trva < 14400 -%}{%- set ns.vidi = ns.vidi + tu -%}{%- endif -%}
        {%- if trva < (1790 if s.state == 'off' else 14400) -%}{%- set ns.pohyb = ns.pohyb + tu -%}{%- endif -%}
        {%- endfor -%}
        {%- endfor -%}
        {%- for e in svetla_domu().split(',') | select | reject('in', nechat + ns.pohyb + stare.zhasnute)
            if is_state(e, 'on') and (now() - states[e].last_changed).total_seconds() >= 1790 -%}
        {%- set ns.z = ns.z + [e] -%}
        {%- endfor -%}
        {{ {'vidi': ns.z | select('in', ns.vidi) | list, 'nevidi': ns.z | reject('in', ns.vidi) | list} }}
      # Po dobrej noci alebo v prázdnom dome sa nie je koho pýtať. Ani vtedy, keď sa dom už spýtal sám a nikto sa neozval.
      opytaj: >-
        {%- from 'redimo_domov.jinja' import niekto_doma -%}
        {%- set bdenie = 'sensor.redimo_domov_bdenie' -%}
        {{ zabudnute.nevidi | length > 0 and not stare.opytane and niekto_doma() == 'true'
           and now().timestamp() - state_attr(bdenie, 'dobru_noc') | int(0) > 43200
           and state_attr(bdenie, 'opytane') | int(0) <= state_attr(bdenie, 'naposledy') | int(0) }}
      hned: "{{ zabudnute.vidi + ([] if opytaj else zabudnute.nevidi) }}"
    conditions:
      - "[[ noc_zhasina() ]]"
      - "{% from 'redimo_domov.jinja' import niekto_hore %}{{ noc > 0 and niekto_hore() != 'true' }}"
      - "{{ hned | length > 0 or opytaj }}"
    actions:
      [[ zhasni_v_noci("hned", "stare.zhasnute", "stare.opytane or opytaj") | trim | indent(6) ]]
      - condition: template
        value_template: "{{ opytaj }}"
      # Otázku aj s tlačidlom „Nechať svietiť“ skladá balík redimo_domov_bdenie. Modul mu povie len, ktoré svetlá myslí.
      - event: redimo_domov_svetla_otazka
        event_data:
          svetla: "{{ zabudnute.nevidi }}"
      - wait_template: "{% from 'redimo_domov.jinja' import niekto_hore %}{{ niekto_hore() == 'true' }}"
        timeout:
          minutes: 15
        continue_on_timeout: true
      # Ozval sa. Svetlá ostanú, kým sa dom znova neupokojí, a druhýkrát sa už nepýta.
      - condition: template
        value_template: "{{ not wait.completed }}"
      - condition: template
        value_template: "[[ noc_zhasina() ]]"
      [[ zhasni_v_noci("zabudnute.nevidi | select('is_state', 'on') | list",
                       "stare.zhasnute + (hned | reject('is_state', 'on') | list)", "true") | trim | indent(6) ]]

[% for id, snimace in ns.pohyb.items() %]
[% set m = profil.miestnost(id) %]
[# Keď má izba svetlá v profile, rozsvecujú sa len tie. Inak všetky v jej oblasti. Ozdobné svetlá pohyb neovláda. #]
[% macro svetla_izby() %]
{%- from 'redimo_domov.jinja' import svetla_domu -%}
{%- set svetla = [% if roly("svetla." ~ id) %][[ roly("svetla." ~ id) | y ]][% else %]svetla_domu('[[ id ]]').split(',') | select | list[% endif %] | reject('in', [[ (nechat + ozdobne) | y ]]) | list -%}
[% endmacro %]
  - id: redimo_domov_svetla_pohyb_[[ id ]]
    alias: [[ ("Svetlá: pohyb " ~ m.kde) | y ]]
    description: "Rozsvieti pri pohybe v tme a zhasne, keď sa nikto nehýbe. Čo zapne človek, svieti dvakrát tak dlho."
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
      - trigger: state
        id: pohyb
        entity_id: [[ snimace | y ]]
        to: "on"
      - trigger: template
        id: svieti
        value_template: >-
          [[ svetla_izby() | trim | indent(10) ]]
          {{ svetla | select('is_state', 'on') | list | length > 0 }}
      - trigger: template
        id: nesvieti
        value_template: >-
          [[ svetla_izby() | trim | indent(10) ]]
          {{ svetla | reject('is_state', 'off') | list | length == 0 }}
      - trigger: time_pattern
        id: minuta
        minutes: "/1"
    variables:
      kto: input_select.redimo_domov_svetla_stav_[[ id ]]
      stav: "{{ states(kto) }}"
      snimace: [[ snimace | y ]]
      svetla: >-
        [[ svetla_izby() | trim | indent(8) ]]
        {{ svetla }}
      svieti: "{{ svetla | select('is_state', 'on') | list | length > 0 }}"
      zhasnute: "{{ svetla | reject('is_state', 'off') | list | length == 0 }}"
      povolene: >-
        {%- set do = states('sensor.redimo_domov_svetla_pauza') | int(0) -%}
        {{ is_state('input_boolean.redimo_domov_svetla_pohyb', 'on') and 0 <= do <= now().timestamp() }}
      minuty: "{{ states('input_number.redimo_domov_svetla_pohyb_minuty') | float(3) }}"
      # Minúty bez pohybu. Keď niektorý snímač mlčí, nevie to, a preto nezhasína.
      pokoj: >-
        {%- set ns = namespace(s=100000) -%}
        {%- for s in snimace -%}
        {%- set ns.s = [ns.s, (now() - states[s].last_changed).total_seconds() if is_state(s, 'off') else 0] | min -%}
        {%- endfor -%}
        {{ ns.s / 60 }}
      odkedy: "{{ (now() - states[kto].last_changed).total_seconds() / 60 if states[kto] is not none else 0 }}"
      # Svetlo, ktoré rozsvietil človek, po „dnes nezhasínaj“ ostane. Čo rozsvietil pohyb, zhasne ako vždy.
      smie: "[[ smie_zhasinat() ]]"
      # Pri televízore sa nikto nehýbe a potme byť nechce, keď si svetlo zapol sám.
      pozera: >-
        {%- set ns = namespace(ide=false) -%}
        {%- for s in states.media_player if s.attributes.get('device_class') == 'tv'
            and area_id(s.entity_id) == [[ (m.oblast_ha or "") | y ]]
            and s.state not in ['off', 'standby', 'unavailable', 'unknown'] -%}{%- set ns.ide = true -%}{%- endfor -%}
        {{ ns.ide }}
      tma: >-
        {%- set podla_slnka = state_attr('sun.sun', 'elevation') | float(-90) < 4 -%}
[% if rola("svetla.jas_" ~ id) %]
        {%- set jas = states('[[ rola("svetla.jas_" ~ id) ]]') | float(-1) -%}
        {{ jas < states('input_number.redimo_domov_svetla_jas') | float(50) if jas >= 0 else podla_slnka }}
[% else %]
        {{ podla_slnka }}
[% endif %]
      # Čo sa má stať: nový stav izby a prípadne povel pre svetlá.
      novy: >-
        {%- if trigger.id == 'pohyb' -%}
        {{ 'rozsvietila automatika' if povolene and tma and not svieti and stav == 'zhasnuté' }}
        {%- elif trigger.id == 'svieti' -%}
        {{ 'rozsvietil človek' if stav != 'rozsvietila automatika' }}
        {%- elif trigger.id == 'nesvieti' -%}
        {{ 'zhasol človek' if stav in ['rozsvietila automatika', 'rozsvietil človek'] }}
        {%- elif stav == 'rozsvietila automatika' and svieti -%}
        {{ 'zhasnuté' if povolene and pokoj >= minuty }}
        {%- elif stav == 'rozsvietil človek' and svieti -%}
        {{ 'zhasnuté' if povolene and smie and pokoj >= 2 * minuty and odkedy >= 2 * minuty and not pozera }}
        {%- elif stav == 'zhasol človek' and not svieti -%}
        {{ 'zhasnuté' if pokoj >= 2 * minuty and odkedy >= 2 * minuty }}
        {%- elif stav != 'zhasnuté' and zhasnute and odkedy >= 1 -%}zhasnuté
        {%- elif svieti and stav in ['zhasnuté', 'zhasol človek'] and odkedy >= 1 -%}rozsvietil človek
        {%- endif -%}
    conditions:
      - "{{ novy != '' and novy != stav }}"
    actions:
      # Najprv kto, až potom svetlá, inak by vlastný povel vyzeral ako ruka človeka.
      # Aj pôvod zmeny patrí k automatickému povelu. Ochrana v skripte ostáva.
      - condition: template
        value_template: >-
          {%- from 'redimo_domov.jinja' import poplach_svetiel -%}
          {{ (novy != 'rozsvietila automatika' and (novy != 'zhasnuté' or not svieti)) or not poplach_svetiel() }}
      - action: input_select.select_option
        continue_on_error: true
        target:
          entity_id: "{{ kto }}"
        data:
          option: "{{ novy }}"
      - variables:
          zmenit: >-
            {{ svetla | reject('is_state', 'on') | list if novy == 'rozsvietila automatika'
               else (svetla | select('is_state', 'on') | list if novy == 'zhasnuté' else []) }}
      [[ prepni("zmenit", "\"homeassistant.turn_{{ 'on' if novy == 'rozsvietila automatika' else 'off' }}\"")
         | trim | indent(6) ]]
      # Kto vošiel práve vtedy, keď svetlo zhasínalo, by ostal potme. Snímač sa pri tej istej osobe druhýkrát neozve.
      - condition: template
        value_template: "{{ novy == 'zhasnuté' and zmenit | length > 0 }}"
      [[ pocka_na_zhasnutie("zmenit") | trim | indent(6) ]]
      - condition: template
        value_template: "{{ is_state(kto, 'zhasnuté') and tma and snimace | select('is_state', 'on') | list | length > 0 }}"
      # Aj pôvod zmeny patrí k automatickému povelu. Ochrana v skripte ostáva.
      - condition: template
        value_template: >-
          {%- from 'redimo_domov.jinja' import poplach_svetiel -%}
          {{ not poplach_svetiel() }}
      - action: input_select.select_option
        continue_on_error: true
        target:
          entity_id: "{{ kto }}"
        data:
          option: "rozsvietila automatika"
      [[ prepni("(zmenit | select('is_state', 'off') | list)" | safe, "homeassistant.turn_on") | trim | indent(6) ]]

[% endfor %]
intent_script:
[% if pozastavit %]
  RedimoDomovSvetlaPauza:
    action:
      - action: redimo_domov.pozastav
        data:
          co: svetla_pohyb
          dokedy: "{{ dokedy }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Pozastavenie sa nepodarilo.' }}"
[% endif %]
  RedimoDomovSvetlaPomaly:
    action:
      - action: script.redimo_domov_svetla_pomaly
        data:
          kde: "{{ izba | default('') or preferred_area_id | default('') }}"
          minuty: "{{ minuty | default(20) }}"
          zrus: "{{ zrus is defined }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Zhasínanie sa nepodarilo nastaviť.' }}"
[% for zamer in ["Jas", "Farba"] %]
  RedimoDomovSvetla[[ zamer ]]:
    action:
      - action: script.redimo_domov_svetla_nastav
        data:
          povel: "{{ povel | default('farba') }}"
          hodnota: "{{ farba | default(hodnota | default(0)) }}"
          jas_spolu: "{{ hodnota | default(0) if farba is defined else 0 }}"
          kratko: "{{ kratko is defined }}"
          rozsviet: "{{ rozsviet is defined }}"
          svetlo: "{{ svetlo | default('') }}"
          izba: "{{ izba | default('') }}"
          odkial: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Svetlo sa mi nepodarilo nastaviť.' }}"
[% endfor %]
[% for zamer, povel in [("Film", "zacni"), ("FilmKoniec", "skonci")] %]
  RedimoDomovSvetla[[ zamer ]]:
    action:
      - action: script.redimo_domov_svetla_film
        data:
          povel: [[ povel ]]
          izba: "{{ izba | default('') }}"
          odkial: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Režim film sa mi nepodarilo zmeniť.' }}"
[% endfor %]
[% for zamer, povel in [("ScenaUloz", "uloz"), ("ScenaZapni", "zapni"), ("ScenaZabudni", "zabudni"), ("ScenaZoznam", "zoznam")] %]
  RedimoDomovSvetla[[ zamer ]]:
    action:
      - action: script.redimo_domov_svetla_scena
        data:
          povel: [[ povel ]]
          meno: "{{ meno | default('') }}"
          izba: "{{ izba | default('') }}"
          odkial: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'So scénou sa mi to nepodarilo.' }}"
[% endfor %]
[% for zamer, povel in [("OzdobneZapni", "zapni"), ("OzdobneVypni", "vypni")] %]
  RedimoDomovSvetla[[ zamer ]]:
    action:
      - action: script.redimo_domov_svetla_ozdobne
        data:
          povel: [[ povel ]]
          dnes: "{{ dnes is defined }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Ozdobné svetlá sa mi nepodarilo prepnúť.' }}"
[% endfor %]
  RedimoDomovSvetlaVypniVsetko:
    action:
      - action: script.redimo_domov_svetla_vypni_vsetko
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Neviem, či sa všetko vyplo.' }}"
  RedimoDomovSvetlaZhasniVsetky:
    action:
      - action: script.redimo_domov_svetla_zhasni
        data:
          kde: dom
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Svetlá sa mi nepodarilo zhasnúť.' }}"
  RedimoDomovSvetlaZhasniPoschodie:
    action:
      - action: script.redimo_domov_svetla_zhasni
        data:
          kde: "{{ poschodie }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Svetlá sa mi nepodarilo zhasnúť.' }}"
  RedimoDomovSvetlaZapniPoschodie:
    action:
      - action: script.redimo_domov_svetla_zapni
        data:
          kde: "{{ poschodie }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Svetlá sa mi nepodarilo zapnúť.' }}"
  RedimoDomovSvetlaStavIzby:
    speech:
      text: >-
        {%- from 'redimo_domov.jinja' import kde, svetla_domu, zoznam_slovom, pocet_slovom -%}
        {%- set svetla = svetla_domu(izba).split(',') | select | list -%}
        {%- set svietia = svetla | select('is_state', 'on') | list -%}
        {%- if not svetla -%}Nevidím {{ kde(izba) }} žiadne svetlo.
        {%- else -%}
        {%- if svietia -%}Áno, {{ kde(izba) }} {{ 'svietia' if 2 <= svietia | length <= 4 else 'svieti' }} {{ pocet_slovom(svietia | length, 'svetlo', 'svetlá', 'svetiel') }}.
        {%- elif svetla | select('is_state', 'off') | list -%}Nie, {{ kde(izba) }} nič nesvieti.
        {%- else -%}Neviem.
        {%- endif -%}
[[ nedostupne() | indent(8, true) ]]
        {%- endif -%}
  RedimoDomovSvetlaKtoreSvietia:
    speech:
      text: >-
        {%- from 'redimo_domov.jinja' import kde, svetla_domu, zoznam_slovom, pocet_slovom -%}
        {%- set svetla = svetla_domu().split(',') | select | list -%}
        {%- set ns = namespace(kde=[], v_izbach=[]) -%}
        {%- for id in [[ profil.miestnosti | map(attribute="id") | list | y ]] -%}
        {%- set tu = svetla_domu(id).split(',') | select | list -%}
        {%- if tu | select('is_state', 'on') | list -%}{%- set ns.kde = ns.kde + [kde(id)] -%}{%- endif -%}
        {%- set ns.v_izbach = ns.v_izbach + tu -%}
        {%- endfor -%}
        {%- set ine = svetla | reject('in', ns.v_izbach) | select('is_state', 'on') | map('state_attr', 'friendly_name') | select | list -%}
        {%- if not svetla -%}V dome nevidím žiadne svetlo.
        {%- else -%}
        {%- if ns.kde -%}Svieti sa {{ zoznam_slovom(ns.kde) }}.{%- endif -%}
        {%- if ine -%}{{ ' Mimo izieb svieti ' if ns.kde else 'Svieti ' }}{{ zoznam_slovom(ine) }}.{%- endif -%}
        {%- if not ns.kde and not ine -%}Nič nesvieti.{%- endif -%}
[[ nedostupne() | indent(8, true) ]]
        {%- endif -%}
