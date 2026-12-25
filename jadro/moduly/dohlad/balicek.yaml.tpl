[# Snímače nebezpečenstva, okná a garážové brány si modul nájde až v Home Assistante podľa druhu (device_class).
   Profil hovorí len to, čo sa z druhu nezistí.

   Čo si modul pamätá v sensor.redimo_domov_dohlad (prežije reštart):
     poplachy   snímač → druh, miesto, odkedy, kedy naposledy zaznelo a kedy sa písalo
     viem       snímač → začiatok poplachu, ktorý človek stíšil; zapisuje len „viem o tom“, preto ho beh nič neprepíše
     veci       dôležitá vec → odkedy trvá, či je napísaná (p) a povedaná (h)
     videne     snímač, ktorý je nedostupný → odkedy a či predtým niečo poslal
     hodnoty    teplomer a vlhkomer, ktorý sa vyše dňa nepohol → hodnota a odkedy
     nahlasene  nálezy údržby, o ktorých už správa išla, a udrzba_den
     noc        začiatok noci, na ktorú sa už skontrolovalo, čo ostalo otvorené
   Čo je v poriadku, si nepamätá. Pri stovkách zariadení by inak pamäť narástla nad to, čo Home Assistant uloží. #]
[% set uzaver = rola("voda.uzaver") %]
[% set zatvara = uzaver is not none and profil.citlive_povolene("ventily") %]
[% set mraznicky = roly("chladenie.mraznicka") %]
[% set chladnicky = roly("chladenie.chladnicka") %]
[% set vynechat = roly("dom.nehlasit") + roly("pocasie.dazd") %]
[# Poplach zaznie všade, kde je čím hovoriť. Ostatné správy len v izbách, ktoré majú hlásenia zapnuté. #]
[% set vie_hovorit = profil.miestnosti | selectattr("satelit") | list + profil.miestnosti | selectattr("reproduktor") | list %]
[% set ns = namespace(hovori=false) %]
[% for m in profil.miestnosti if m.hlasenia and (m.satelit or m.reproduktor) %]
[% set ns.hovori = true %]
[% endfor %]
[% set tyka = profil.asistentka.oslovovanie == "tykanie" %]
[% set oblasti = namespace(id={}) %]
[% for m in profil.miestnosti if m.oblast_ha %]
[% set _ = oblasti.id.update({m.oblast_ha: m.id}) %]
[% endfor %]
[% set izby_oblasti = oblasti.id %]
[# Kde sa večer býva. Kto zhasol tu, ide spať. V spálni, na chodbe a v kúpeľni sa vtedy ešte svieti. #]
[% set vecer = namespace(izby=[]) %]
[% for m in profil.miestnosti %]
[% set iny = namespace(ano="izba" in m.id and "obyv" not in m.id) %]
[% for cast in ["spal", "detsk", "host", "chodb", "predsien", "zadver", "schod", "kupel", "wc", "zachod", "toalet", "satnik"]
   if cast in m.id %]
[% set iny.ano = true %]
[% endfor %]
[% if not iny.ano %][% set vecer.izby = vecer.izby + [m.id] %][% endif %]
[% endfor %]
[% set chodte = "Choď von a vezmi všetkých" if tyka else "Choďte všetci von" %]
[% set zavolajte = "zavolaj" if tyka else "zavolajte" %]
[% set nezapinajte = "Nič nezapínaj ani nevypínaj" if tyka else "Nič nezapínajte ani nevypínajte" %]
[% set zatvorte = "zatvor" if tyka else "zatvorte" %]
[% set Zatvorte = "Zatvor" if tyka else "Zatvorte" %]
[% set viete = "Keď o tom vieš, povedz" if tyka else "Keď o tom viete, povedzte" %]
[# Čo modul stráži. Spoločné pre automatizácie aj skripty, aby hlas hovoril o tom istom, čo dom stráži. #]
[% macro zoznamy() %]
nestrazit: [[ roly("dom.nehlasit") | y ]]
vynechat: [[ vynechat | y ]]
snimace: >-
  {%- set ns = namespace(z=[]) -%}
  {%- for s in states.binary_sensor if s.entity_id not in vynechat -%}
  {%- set d = {'moisture': 'voda', 'smoke': 'dym', 'gas': 'plyn', 'carbon_monoxide': 'co'}.get(s.attributes.get('device_class')) -%}
  {%- if d -%}{%- set ns.z = ns.z + [(s.entity_id, d)] -%}{%- endif -%}
  {%- endfor -%}
  {{ dict(ns.z) }}
okna: >-
  {%- set ns = namespace(z=[]) -%}
  {%- for s in states.binary_sensor if s.attributes.get('device_class') == 'window' and s.entity_id not in nestrazit -%}
  {%- set ns.z = ns.z + [s.entity_id] -%}
  {%- endfor -%}
  {{ ns.z }}
garaze: >-
  {%- set ns = namespace(z=[[ roly("dvere.garaz") | y ]]) -%}
  {%- for s in states.binary_sensor if s.attributes.get('device_class') == 'garage_door' -%}
  {%- set ns.z = ns.z + [s.entity_id] -%}
  {%- endfor -%}
  {%- for s in states.cover if s.attributes.get('device_class') == 'garage' -%}
  {%- set ns.z = ns.z + [s.entity_id] -%}
  {%- endfor -%}
  {{ ns.z | unique | reject('in', nestrazit) | list }}
vchody: [[ roly("dvere.vchod") | y ]]
mraznicky: [[ mraznicky | y ]]
chladnicky: [[ chladnicky | y ]]
[% endmacro %]
[# Po koľkých sekundách ticha je snímač na batériu podozrivý. Vstup sú casti (entity zariadenia) a snimace, výsledok je
   ns.hranica. Okno, dvere a pohyb hlásia len zmenu, preto týždeň. Kto sám od seba posiela teplotu alebo stále tú istú
   batériu, ozýva sa pravidelne, preto deň. Voda, dym a plyn dva dni. #]
[% macro hranica() %]
{%- set kontakty = ['window', 'door', 'opening', 'garage_door', 'motion', 'occupancy', 'presence', 'vibration'] -%}
{%- set druhy = casti | map('state_attr', 'device_class') | list -%}
{%- set ns.hranica = 172800 if casti | select('in', snimace) | list
    else 604800 if druhy | select('in', kontakty) | list and not druhy | select('in', ['temperature', 'humidity']) | list else 86400 -%}
{%- if ns.hranica == 604800 -%}
{%- set ns.zmena = 0 -%}
{%- for d in casti if state_attr(d, 'device_class') in kontakty -%}
{%- set ns.zmena = [ns.zmena, states[d].last_changed.timestamp()] | max -%}
{%- endfor -%}
{%- for d in casti if state_attr(d, 'device_class') == 'battery' and states(d) not in ['unavailable', 'unknown'] -%}
{%- set ohlasene = (states[d].last_reported | default(states[d].last_updated)).timestamp() -%}
{%- if ohlasene > states[d].last_updated.timestamp() and ohlasene - ns.zmena > 3600 -%}{%- set ns.hranica = 86400 -%}{%- endif -%}
{%- endfor -%}
{%- endif -%}
[% endmacro %]
[# Hlásenie na pozadí. Za ohlásené platí, až keď sa naozaj začalo: skript, ktorý niekto premenoval alebo má priveľa behov, sa
   potichu nespustí. Premenná zaciatok je čas tesne pred hlásením a odislo() sa pýta až po ňom. #]
[% macro hlas(skript, text, ine={}, vyrazy={}) %]
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_[[ skript ]]
  data:
    variables:
      text: "{{ [[ text | safe ]] }}"
[% for meno, hodnota in ine.items() %]
      [[ meno ]]: [[ hodnota | y ]]
[% endfor %]
[% for meno, vyraz in vyrazy.items() %]
      [[ meno ]]: "{{ [[ vyraz | safe ]] }}"
[% endfor %]
[% endmacro %]
[% macro odislo(skript) %]
as_timestamp(state_attr('script.redimo_domov_[[ skript ]]', 'last_triggered'), 0) >= zaciatok
[%- endmacro %]
# Modul dohlad, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
  redimo_domov_dohlad_noc:
    name: "Večer napísať, čo ostalo otvorené"
    icon: mdi:door-open

input_datetime:
  redimo_domov_dohlad_noc_cas:
    name: "Čo ostalo otvorené, najskôr o"
    icon: mdi:clock-outline
    has_date: false
    has_time: true
  redimo_domov_dohlad_udrzba:
    name: "Správa o údržbe o"
    icon: mdi:wrench-clock
    has_date: false
    has_time: true

[% if mraznicky or chladnicky %]
input_number:
[% if mraznicky %]
  redimo_domov_dohlad_mraznicka:
    name: "Mraznička je príliš teplá nad"
    icon: mdi:snowflake-thermometer
    min: -30
    max: 0
    step: 1
    unit_of_measurement: "°C"
    mode: box
[% endif %]
[% if chladnicky %]
  redimo_domov_dohlad_chladnicka:
    name: "Chladnička je príliš teplá nad"
    icon: mdi:fridge
    min: 2
    max: 15
    step: 1
    unit_of_measurement: "°C"
    mode: box
[% endif %]

[% endif %]
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_dohlad_zapis
    sensor:
      - name: "Redimo Domov dohľad"
        unique_id: redimo_domov_dohlad
        icon: mdi:shield-home
        state: "{{ now().isoformat() }}"
        attributes:
[% for cast in ["poplachy", "viem", "veci", "videne", "hodnoty", "nahlasene"] %]
          [[ cast ]]: >-
            {{ dict(dict((this.attributes.get('[[ cast ]]') or {}).items() | list
               + (trigger.event.data.get('[[ cast ]]') or {}).items() | list).items() | rejectattr('1', 'none') | list) }}
[% endfor %]
          udrzba_den: "{{ trigger.event.data.get('udrzba_den') or this.attributes.get('udrzba_den') or '' }}"
          noc: "{{ trigger.event.data.get('noc') or this.attributes.get('noc') or 0 }}"

automation:
  # Nebezpečenstvo: hneď, všade a aj v noci. Opakuje po piatich minútach, najviac hodinu.
  - id: redimo_domov_dohlad_nebezpecenstvo
    alias: "Dohľad: nebezpečenstvo"
    description: "Voda na zemi, dym, plyn a oxid uhoľnatý. Povie nahlas, napíše do telefónov a opakuje, kým to niekto nevezme na vedomie."
    initial_state: true
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
[% for druh in ["moisture", "smoke", "gas", "carbon_monoxide"] %]
      - trigger: template
        value_template: >-
          {{ states.binary_sensor | selectattr('attributes.device_class', 'defined')
             | selectattr('attributes.device_class', 'eq', '[[ druh ]]') | selectattr('state', 'eq', 'on')
             | rejectattr('entity_id', 'in', [[ vynechat | y ]]) | list | count > 0 }}
[% endfor %]
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
    actions:
      # Výpočet je tu, nie v premenných automatizácie: beh z radu musí čítať pamäť, ktorú zapísal ten pred ním.
      - variables:
[[ zoznamy() | indent(10, true) ]]
          p: >-
            {%- from 'redimo_domov.jinja' import kde -%}
            {%- set pam = state_attr('sensor.redimo_domov_dohlad', 'poplachy') or {} -%}
            {%- set viem = state_attr('sensor.redimo_domov_dohlad', 'viem') or {} -%}
            {%- set pamata = states['sensor.redimo_domov_dohlad'] is not none and states('sensor.redimo_domov_dohlad') != 'unavailable' -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set ns = namespace(zapis=[], aktivne=[], hlasit=false, pisat=false, voda=none, viem=[]) -%}
            {%- for e in (snimace.keys() | list + pam.keys() | list) | unique -%}
            {%- set s = states[e] -%}
            {%- set stav = s.state if s is not none else 'unavailable' -%}
            {%- set r = pam.get(e) -%}
            {%- if r is none and stav == 'on' -%}
            {%- set miesto = kde(area_id(e)) | string -%}
            {%- set r = {'druh': snimace[e], 'od': teraz, 'naposledy': 0,
                         'kde': miesto if miesto else ', hlási snímač ' ~ s.name} -%}
            {#- Krátke preblesnutie nie je koniec. Snímač, ktorý počas poplachu stíchne, poplach neruší. -#}
            {%- elif r is not none and (e in vynechat or (stav == 'off' and (now() - s.last_changed).total_seconds() >= 60)
                or (stav not in ['on', 'off'] and teraz - r.od >= 3600
                    and (s is none or (now() - s.last_changed).total_seconds() >= 3600))) -%}
            {%- set ns.zapis = ns.zapis + [(e, none)] -%}
            {%- set r = none -%}
            {%- endif -%}
            {%- if r is none and e in viem -%}{%- set ns.viem = ns.viem + [(e, none)] -%}{%- endif -%}
            {%- if r is not none and r.druh == 'voda' and teraz - r.od < 3600 -%}
            {%- set ns.voda = r.od if ns.voda is none else [ns.voda, r.od] | min -%}
            {%- endif -%}
            {#- Hlas aj správa majú vlastný čas. Čo sa nepodarilo, skúsi sa o minútu, čo odišlo, zopakuje sa až po piatich. -#}
            {%- if r is not none and stav != 'off' and teraz - r.od < 3600 and viem.get(e) != r.od -%}
            {%- set ns.aktivne = ns.aktivne + [dict(r, e=e)] -%}
            {%- set ns.hlasit = ns.hlasit or teraz - r.naposledy >= 270 -%}
            {%- set ns.pisat = ns.pisat or teraz - r.get('pisane', r.naposledy) >= 270 -%}
            {%- endif -%}
            {%- endfor -%}
            {#- Bez pamäti (premenovaná entita) radšej opakuje po piatich minútach, než aby mlčal alebo kričal každú minútu. -#}
            {%- if not pamata and trigger.platform != 'template' and now().minute % 5 != 0 -%}
            {%- set ns.hlasit = false -%}{%- set ns.pisat = false -%}
            {%- endif -%}
            {{ {'hlasit': ns.hlasit, 'pisat': ns.pisat, 'aktivne': ns.aktivne, 'zapis': dict(ns.zapis), 'viem': dict(ns.viem),
                'teraz': teraz, 'voda': ns.voda,
                'len_voda': ns.aktivne | rejectattr('druh', 'eq', 'voda') | list | count == 0} }}
      - condition: template
        value_template: "{{ p.hlasit or p.pisat or p.zapis | count > 0 or p.viem | count > 0 }}"
[% if zatvara %]
      # Vlastník to povolil v profile (citlive.ventily). Len zatvára; uzáver, ktorý sa od začiatku úniku pohol, už nechá človeku.
      # Povel beží na pozadí, aby chyba ventilu nezastavila poplach. Keď sa nezatvorí, skúsi to pri každom opakovaní.
      - if: >-
          {{ (p.hlasit or p.pisat) and p.aktivne | selectattr('druh', 'eq', 'voda') | list | count > 0
             and states('[[ uzaver ]]') in ['open', 'opening'] and states['[[ uzaver ]]'].last_changed.timestamp() < p.voda }}
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_dohlad_zatvor_vodu
          # Pri dyme a plyne sa s hlásením nečaká.
          - if: "{{ p.len_voda }}"
            then:
              - wait_template: "{{ is_state('[[ uzaver ]]', 'closed') }}"
                timeout: 15
                continue_on_timeout: true
[% endif %]
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.hlasit or p.pisat }}"
        then:
          - variables:
              veta: >-
                {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
                {%- set ns = namespace(v=[], d=[]) -%}
                {%- for druh, co in [('plyn', 'uniká plyn'), ('co', 'oxid uhoľnatý'), ('dym', 'dym'), ('voda', 'voda na zemi')] -%}
                {%- set miesta = p.aktivne | selectattr('druh', 'eq', druh) | map(attribute='kde') | unique | list -%}
                {%- if miesta -%}
                {%- set ns.d = ns.d + [druh] -%}
                {%- set ns.v = ns.v + ['Pozor, ' ~ co ~ ('' if miesta[0][0] == ',' else ' ') ~ zoznam_slovom(miesta) ~ '.'] -%}
                {%- endif -%}
                {%- endfor -%}
                {%- if 'plyn' in ns.d -%}
                {%- set ns.v = ns.v + [ [[ nezapinajte | y ]] ~ '. ' ~ [[ chodte | y ]] ~ ' a zvonku ' ~ [[ zavolajte | y ]] ~ ' stodvanásť.'] -%}
                {%- elif 'co' in ns.d or 'dym' in ns.d -%}
                {%- set ns.v = ns.v + [ [[ chodte | y ]] ~ ' a ' ~ [[ zavolajte | y ]] ~ ' stodvanásť.'] -%}
                {%- elif 'voda' in ns.d -%}
[% if uzaver %]
                {%- set u = states('[[ uzaver ]]') -%}
                {%- set ns.v = ns.v + ['Uzáver vody je zatvorený.' if u == 'closed' else 'Uzáver vody sa zatvára.' if u == 'closing'
                    else 'Uzáver vody neodpovedá, ' ~ [[ zatvorte | y ]] ~ ' ho ručne.' if u in ['unavailable', 'unknown']
                    else 'Uzáver vody je otvorený, ' ~ [[ zatvorte | y ]] ~ ' ho ručne.'] -%}
[% else %]
                {%- set ns.v = ns.v + [ [[ Zatvorte | y ]] ~ ' hlavný uzáver vody ručne.'] -%}
[% endif %]
                {%- endif -%}
                {{ (ns.v + [ [[ viete | y ]] ~ ': viem o tom.']) | join(' ') }}
          - if: "{{ p.pisat }}"
            then:
              [[ hlas("napis", "veta | replace('stodvanásť', '112')") | trim | indent(14) ]]
[% if vie_hovorit %]
          - if: "{{ p.hlasit }}"
            then:
              # Aj v izbách s vypnutými hláseniami, v noci, v tichom režime a cez dovolenku.
              [[ hlas("povedz", "veta", {"miestnost": "dom", "naliehave": true, "vsade": true}) | trim | indent(14) ]]
[% endif %]
      - event: redimo_domov_dohlad_zapis
        event_data:
          viem: "{{ p.viem }}"
          poplachy: >-
            {%- set pisane = p.pisat and [[ odislo("napis") ]] -%}
            {%- set hovorene = [% if vie_hovorit %]p.hlasit and [[ odislo("povedz") ]][% else %]pisane[% endif %] -%}
            {%- set ns = namespace(z=p.zapis.items() | list) -%}
            {%- for a in p.aktivne -%}
            {%- set ns.z = ns.z + [(a.e, {'druh': a.druh, 'od': a.od, 'kde': a.kde,
                'naposledy': p.teraz if hovorene else a.naposledy,
                'pisane': p.teraz if pisane else a.get('pisane', a.naposledy)})] -%}
            {%- endfor -%}
            {{ dict(ns.z) }}

  # Dôležité veci: napíše hneď, ako trvajú dosť dlho, a raz povie, keď je deň a niekto doma.
  - id: redimo_domov_dohlad_dolezite
    alias: "Dohľad: mraznička, dvere a okná"
    description: "Teplá mraznička alebo chladnička, otvorená garáž alebo vchod a okno pri odchode, v daždi alebo v mraze."
    mode: queued
    max: 5
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
    actions:
      - variables:
[[ zoznamy() | indent(10, true) ]]
          # Bez roly počasia poslúži predpoveď, ktorú Home Assistant má.
          dazdove: >-
            {{ [[ roly("pocasie.dazd") | y ]] or states.weather | map(attribute='entity_id') | list }}
          teplomery: >-
            {{ [[ roly("pocasie.teplota") | y ]] or states.weather | map(attribute='entity_id') | list }}
          prsi: >-
            {%- set ns = namespace(ano=false) -%}
            {%- for e in dazdove -%}
            {%- if states(e) in (['rainy', 'pouring', 'lightning-rainy', 'snowy-rainy', 'hail'] if e.startswith('weather.') else ['on']) -%}
            {%- set ns.ano = true -%}
            {%- endif -%}
            {%- endfor -%}
            {{ ns.ano }}
          mrzne: >-
            {%- set ns = namespace(ano=false) -%}
            {%- for e in teplomery -%}
            {%- set t = (state_attr(e, 'temperature') if e.startswith('weather.') else states(e)) | float(none) -%}
            {%- if t is not none and t <= 0 -%}{%- set ns.ano = true -%}{%- endif -%}
            {%- endfor -%}
            {{ ns.ano }}
          p: >-
            {%- from 'redimo_domov.jinja' import kde, teplota_slovom, zoznam_slovom, niekto_doma, je_ticho -%}
            {%- set veci = state_attr('sensor.redimo_domov_dohlad', 'veci') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set doma = niekto_doma() == 'true' -%}
            {%- set smie = doma and je_ticho() != 'true' -%}
            {#- Kandidát: druh, entita, stav (áno, nie, neviem), odkedy pri novom, po koľkých sekundách, miesto, teplota. -#}
            {%- set ns = namespace(k=[], zapis=[], pis=[], povedz=[], pisane=[], hovorene=[], mam=[]) -%}
            {%- set chladenie = [] -%}
[% if mraznicky %]
            {%- set chladenie = chladenie + [('mraznicka', mraznicky, states('input_number.redimo_domov_dohlad_mraznicka') | float(-10))] -%}
[% endif %]
[% if chladnicky %]
            {%- set chladenie = chladenie + [('chladnicka', chladnicky, states('input_number.redimo_domov_dohlad_chladnicka') | float(8))] -%}
[% endif %]
            {%- for druh, zoznam, prah in chladenie -%}
            {%- for e in zoznam -%}
            {%- set s = states[e] -%}
            {%- set t = s.state | float(none) if s is not none and s.attributes.get('unit_of_measurement') == '°C' else none -%}
            {%- set ns.k = ns.k + [(druh, e, none if t is none else t > prah, teraz, 1800,
                kde(area_id(e)) | string, teplota_slovom(t) | string if t is not none else '')] -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- for druh, zoznam in [('garaz', garaze), ('vchod', vchody), ('okno', okna)] -%}
            {%- for e in zoznam -%}
            {%- set s = states[e] -%}
            {%- set otvorene = true if s is not none and s.state in ['on', 'open', 'opening', 'closing']
                else false if s is not none and s.state in ['off', 'closed'] else none -%}
            {%- set od = s.last_changed.timestamp() | int if otvorene else teraz -%}
            {%- if druh == 'okno' -%}
[% if modul("kurenie") %]
            {#- O okne v mraze píše Kúrenie, keď je v tej izbe termostat. Mimo zimy Kúrenie o okne mlčí. -#}
            {%- set kuri = mrzne and now().month in [11, 12, 1, 2, 3]
                and [[ izby_oblasti | y ]].get(area_id(e)) in (state_attr('sensor.redimo_domov_kurenie', 'okna') or {}) -%}
[% else %]
            {%- set kuri = false -%}
[% endif %]
            {%- set ns.k = ns.k + [('pocasie', e, otvorene, od, none if kuri else 300 if prsi else 900 if mrzne else none,
                kde(area_id(e)) | string, '')] -%}
[% if not modul("odchod") %]
            {%- set ns.k = ns.k + [('odchod', e, false if doma else otvorene, teraz, 300, kde(area_id(e)) | string, '')] -%}
[% endif %]
[% if modul("odchod") %]
            {%- elif druh == 'garaz' -%}
            {#- O garáži otvorenej pri odchode píše Odchod. Dohľad ju pripomenie až hodinu po ňom. Kým Odchod na prázdny dom
                ešte len čaká, dostane dve hodiny. Garáž, ktorú niekto otvoril až potom, sa hlási po štvrťhodine ako vždy. -#}
            {%- set od_kedy = (veci.get('garaz ' ~ e) or {'od': od}).od -%}
            {%- set odchod = state_attr('sensor.redimo_domov_odchod', 'kedy') | float(0) | int -%}
            {%- set ns.k = ns.k + [(druh, e, otvorene, od, odchod - od_kedy + 3600 if od_kedy <= odchod
                else 900 if doma or is_state('input_boolean.redimo_domov_odchod_prec', 'on') else 7200, '', '')] -%}
[% endif %]
            {%- else -%}
            {%- set ns.k = ns.k + [(druh, e, otvorene, od, 900, kde(area_id(e)) | string, '')] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- for druh, e, plati, od, po, miesto, teplota in ns.k -%}
            {%- set kluc = druh ~ ' ' ~ e -%}
            {%- set r = veci.get(kluc) -%}
            {%- set ns.mam = ns.mam + [kluc] -%}
            {%- if plati == false -%}
            {%- if r is not none -%}{%- set ns.zapis = ns.zapis + [(kluc, none)] -%}{%- endif -%}
            {%- elif plati == true -%}
            {%- set n = r if r is not none else {'od': od, 'p': false, 'h': false} -%}
            {%- set uz = po is not none and teraz - n.od >= po -%}
            {%- set polozka = (druh, miesto if miesto else states[e].name, miesto != '',
                teplota if druh != 'garaz' else 'hodiny' if teraz - n.od >= 3600 else 'štvrťhodiny') -%}
            {%- if uz and not n.p -%}
            {%- set ns.pis = ns.pis + [polozka] -%}{%- set ns.pisane = ns.pisane + [kluc] -%}
            {%- endif -%}
[% if ns.hovori %]
            {%- if uz and not n.h and smie -%}
            {%- set ns.povedz = ns.povedz + [polozka] -%}{%- set ns.hovorene = ns.hovorene + [kluc] -%}
            {%- endif -%}
[% endif %]
            {#- Otvorené okno, keď je vonku pekne, nie je nič, čo si treba pamätať. -#}
            {%- if r is none and (po is not none or druh != 'pocasie') or kluc in ns.pisane + ns.hovorene -%}
            {%- set ns.zapis = ns.zapis + [(kluc, n)] -%}
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for kluc in veci if kluc not in ns.mam -%}{%- set ns.zapis = ns.zapis + [(kluc, none)] -%}{%- endfor -%}
            {%- macro vety(polozky) -%}
            {%- set v = namespace(z=[]) -%}
            {%- for druh, miesto, je_miesto, teplota in polozky if druh in ['mraznicka', 'chladnicka'] -%}
            {%- set v.z = v.z + [('Mraznička' if druh == 'mraznicka' else 'Chladnička') ~ (' ' ~ miesto if je_miesto else ', snímač ' ~ miesto ~ ',')
                ~ ' je už vyše pol hodiny príliš teplá, ukazuje ' ~ teplota ~ '.'] -%}
            {%- endfor -%}
            {%- for druh, zaciatok, koniec in [('garaz', 'Garáž je otvorená vyše ', ''),
                ('vchod', 'Vchodové dvere sú otvorené vyše štvrťhodiny', ''),
                ('pocasie', 'Prší' if prsi else 'Vonku mrzne', ' a je otvorené okno'),
                ('odchod', 'Nikto nie je doma a ostalo otvorené okno', '')] -%}
            {%- set x = polozky | selectattr('0', 'eq', druh) | list -%}
            {%- if x -%}
            {%- set miesta = x | selectattr('2') | map(attribute='1') | unique | list -%}
            {%- set mena = x | rejectattr('2') | map(attribute='1') | unique | list -%}
            {%- set kde_vsade = ((' ' ~ zoznam_slovom(miesta)) if miesta else '') ~ ((', snímač ' ~ zoznam_slovom(mena)) if mena else '') -%}
            {%- set v.z = v.z + [zaciatok ~ koniec ~ (kde_vsade if druh != 'garaz' else x | map(attribute='3') | sort | first) ~ '.'] -%}
            {%- endif -%}
            {%- endfor -%}
            {{- v.z | join(' ') -}}
            {%- endmacro -%}
            {{ {'zapis': dict(ns.zapis), 'pis': vety(ns.pis) | string, 'povedz': vety(ns.povedz) | string,
                'pisane': ns.pisane, 'hovorene': ns.hovorene} }}
      - condition: template
        value_template: "{{ p.zapis | count > 0 }}"
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.pis != '' }}"
        then:
          [[ hlas("napis", "p.pis") | trim | indent(10) ]]
[% if ns.hovori %]
      - if: "{{ p.povedz != '' }}"
        then:
          [[ hlas("povedz", "p.povedz", {"miestnost": "dom"}) | trim | indent(10) ]]
[% endif %]
      # Za ohlásené platí len to, čo sa naozaj začalo. Ostatné sa o minútu skúsi znova.
      - event: redimo_domov_dohlad_zapis
        event_data:
          veci: >-
            {%- set napisala = p.pisane if [[ odislo("napis") ]] else [] -%}
            {%- set povedala = [% if ns.hovori %]p.hovorene if [[ odislo("povedz") ]] else [][% else %]napisala[% endif %] -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for kluc, n in p.zapis.items() -%}
            {%- set ns.z = ns.z + [(kluc, none if n is none
                else dict(n, p=n.p or kluc in napisala, h=n.h or kluc in povedala))] -%}
            {%- endfor -%}
            {{ dict(ns.z) }}

  # Raz večer, keď sa dom ukladá spať: po „dobrú noc“, alebo keď v obývaných izbách zhasli a nič nehrá. Inak až potom, čo sa dom
  # upokojil, a to už môžu spať, preto bez zvuku. Hodina je len najskôr. V prázdnom dome písal modul Odchod.
  - id: redimo_domov_dohlad_noc
    alias: "Dohľad: čo ostalo na noc otvorené"
    description: "Raz večer napíše, čo ostalo otvorené alebo odomknuté, keď sa dom ukladá spať. Keď je všetko zatvorené, mlčí."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    variables:
      # Začiatok tejto noci v sekundách, cez deň nula.
      noc: >-
        {%- set cas = states('input_datetime.redimo_domov_dohlad_noc_cas') -%}
        {%- set dnes = today_at(cas[:5]) if cas[2:3] == ':' else now() + timedelta(days=1) -%}
        {%- set od = dnes if dnes <= now() else dnes - timedelta(days=1) -%}
        {{ od.timestamp() | int if (now() - od).total_seconds() < 28800 else 0 }}
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_dohlad_noc', 'on') and noc > 0 }}"
      # Bez pamäti by písal každú minútu, radšej teda mlčí.
      - "{{ state_attr('sensor.redimo_domov_dohlad', 'noc') | int(noc) < noc }}"
      - "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
    actions:
      - variables:
[[ zoznamy() | indent(10, true) ]]
          p: >-
            {%- from 'redimo_domov.jinja' import niekto_hore, svetla_domu, zoznam_slovom, pocet_slovom -%}
            {%- set veci = state_attr('sensor.redimo_domov_dohlad', 'veci') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set ns = namespace(ide=false, koniec=0, otvorene=[], odomknute=[], mlci=[], veci=[]) -%}
            {%- for izba in [[ vecer.izby | y ]] -%}
            {%- for e in svetla_domu(izba).split(',') | select | reject('in', [[ profil.roly_zoznam("svetla.nocne") | list | y ]]) -%}
            {%- if is_state(e, 'on') -%}{%- set ns.ide = true -%}
            {%- elif is_state(e, 'off') -%}{%- set ns.koniec = [ns.koniec, states[e].last_changed.timestamp() | int] | max -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- for s in states.media_player if not is_hidden_entity(s.entity_id) -%}
            {%- set tv = s.attributes.get('device_class') == 'tv' -%}
            {%- if s.state in ['playing', 'buffering'] or tv and s.state not in ['off', 'standby', 'unavailable', 'unknown'] -%}
            {%- set ns.ide = true -%}
            {%- elif tv and s.state in ['off', 'standby'] -%}{%- set ns.koniec = [ns.koniec, s.last_changed.timestamp() | int] | max -%}
            {%- endif -%}
            {%- endfor -%}
            {%- set bdenie = states['sensor.redimo_domov_bdenie'].attributes if states['sensor.redimo_domov_bdenie'] is not none else {} -%}
            {%- set idu_spat = not ns.ide and 120 <= teraz - ns.koniec < 1800 and teraz >= bdenie.get('drzi') | int(0) -%}
            {%- set ako = 'hned' if idu_spat or teraz - bdenie.get('dobru_noc') | int(0) < 600
                else 'potichu' if niekto_hore() != 'true' else '' -%}
            {#- Čo „dobrú noc“ práve vymenovala nahlas, druhýkrát netreba. Kto ju spustil v aplikácii, odpoveď nepočul. -#}
[% if modul("rano_vecer") %]
            {%- set s = states['script.redimo_domov_rano_vecer_noc'] -%}
            {%- set povedane = as_timestamp(s.attributes.get('last_triggered'), 0) | int
                if s is not none and s.context.user_id is none else 0 -%}
[% else %]
            {%- set povedane = 0 -%}
[% endif %]
            {%- for s in states if ako and s.domain in ['binary_sensor', 'cover', 'lock'] and s.entity_id not in nestrazit
                and not is_hidden_entity(s.entity_id) and (s.domain == 'lock' or s.entity_id in vchody + garaze
                or s.attributes.get('device_class') in (['door', 'window', 'garage_door', 'opening'] if s.domain == 'binary_sensor'
                    else ['door', 'window', 'garage', 'gate'])) -%}
            {%- set kluc = ('garaz ' if 'garaz ' ~ s.entity_id in veci else 'vchod ') ~ s.entity_id -%}
            {%- set r = veci.get(kluc) -%}
            {%- if s.state in ['unavailable', 'unknown', 'jammed'] -%}{%- set ns.mlci = ns.mlci + [s.name] -%}
            {#- Ani to, čo dohľad napísal za poslednú hodinu. -#}
            {%- elif s.last_changed.timestamp() <= povedane or (r is not none and r.p and teraz - r.od < 4500) -%}
            {%- elif s.state in ['unlocked', 'unlocking'] -%}{%- set ns.odomknute = ns.odomknute + [s.name] -%}
            {%- elif s.state in ['on', 'open', 'opening'] -%}{%- set ns.otvorene = ns.otvorene + [s.name] -%}
            {%- if r is not none -%}{%- set ns.veci = ns.veci + [(kluc, dict(r, p=true))] -%}{%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {%- macro vymenuj(z) -%}
            {{- zoznam_slovom(z) if z | length <= 5 else z[:4] | join(', ') ~ ' a ešte '
                ~ pocet_slovom(z | length - 4, 'ďalšia vec', 'ďalšie veci', 'ďalších vecí', 'z') }}.
            {%- endmacro -%}
            {%- set vety = (['Na noc ostalo otvorené: ' ~ vymenuj(ns.otvorene)] if ns.otvorene else [])
                + (['Na noc ostalo odomknuté: ' ~ vymenuj(ns.odomknute)] if ns.odomknute else []) -%}
            {{ {'ako': ako, 'veta': (vety + (['Neviem overiť: ' ~ vymenuj(ns.mlci)] if vety and ns.mlci else [])) | join(' '),
                'veci': dict(ns.veci)} }}
      - condition: template
        value_template: "{{ p.ako != '' }}"
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.veta != '' }}"
        then:
          [[ hlas("napis", "p.veta", vyrazy={"potichu": "p.ako == 'potichu'"}) | trim | indent(10) ]]
      # Správa, ktorá neodišla, sa o minútu skúsi znova.
      - condition: template
        value_template: "{{ p.veta == '' or [[ odislo("napis") ]] }}"
      - event: redimo_domov_dohlad_zapis
        event_data:
          noc: "{{ noc }}"
          veci: "{{ p.veci }}"            # garáž, o ktorej je táto správa, už dohľad o chvíľu nepíše znova

  # Údržba: priebežne si pamätá len to, čo nie je v poriadku, a raz denne pošle jednu správu o tom, čo je nové.
  - id: redimo_domov_dohlad_udrzba
    alias: "Dohľad: batérie a spojenie"
    description: "Slabé batérie, zariadenia, ktoré sa dlho neozvali, a teplomery, ktorých údaj sa týždeň nezmenil."
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/15"
      - trigger: time
        at: input_datetime.redimo_domov_dohlad_udrzba
    actions:
      - variables:
[[ zoznamy() | indent(10, true) ]]
          # Telefóny a vysávač sa nabíjajú samy. Hlavice kúrenia hlási ochrana pred zamrznutím, tu len ich batérie.
          strazene: >-
            {{ (snimace.keys() | list + mraznicky + chladnicky + vchody + garaze + okna + [[ ([uzaver] if uzaver else []) | y ]])
               | unique | list }}
          baterie: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for s in (states.sensor | list + states.binary_sensor | list)
                if s.attributes.get('device_class') == 'battery' and s.entity_id not in nestrazit -%}
            {%- set z = device_id(s.entity_id) -%}
            {%- if not (z and device_entities(z) | select('match', '(device_tracker|vacuum|lawn_mower)[.]') | list) -%}
            {%- set ns.z = ns.z + [s.entity_id] -%}
            {%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
          merace: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for s in states.sensor if s.attributes.get('device_class') in ['temperature', 'humidity']
                and s.entity_id not in nestrazit -%}
            {%- set z = device_id(s.entity_id) -%}
            {%- if not (z and device_entities(z) | select('match', '(device_tracker|vacuum|lawn_mower[% if profil.mraz %]|climate[% endif %])[.]') | list) -%}
            {%- set ns.z = ns.z + [s.entity_id] -%}
            {%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
          p: >-
            {%- set videne = state_attr('sensor.redimo_domov_dohlad', 'videne') or {} -%}
            {%- set hodnoty = state_attr('sensor.redimo_domov_dohlad', 'hodnoty') or {} -%}
            {%- set bolo = state_attr('sensor.redimo_domov_dohlad', 'nahlasene') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set dnes = now().strftime('%Y-%m-%d') -%}
            {%- set cas = states('input_datetime.redimo_domov_dohlad_udrzba') -%}
            {%- set posli = state_attr('sensor.redimo_domov_dohlad', 'udrzba_den') != dnes
                and now() >= today_at(cas[:5] if cas[2:3] == ':' else '17:00') -%}
            {%- set ns = namespace(videne=[], dolezite=[], hodnoty=[], nalezy=[], zariadenia=[], t=0, hranica=0, zmena=0) -%}
            {#- Posledný údaj: podľa času, nie podľa stavu. Ozvať sa môže ktorákoľvek časť toho istého zariadenia. -#}
            {%- for e in (strazene + baterie) | unique -%}
            {%- set s = states[e] -%}
            {%- set z = device_id(e) -%}
            {%- set casti = device_entities(z) if z else [e] -%}
            {%- set dolezity = casti | select('in', snimace) | list | count > 0 -%}
[[ hranica() | trim | indent(12, true) ]]
            {%- if s is not none and s.state not in ['unavailable', 'unknown'] -%}
            {%- set ns.t = (s.last_reported | default(s.last_updated)).timestamp() | int -%}
            {%- for d in (device_entities(z) if z else []) if states(d) not in ['unavailable', 'unknown'] and states[d] is not none -%}
            {%- set ns.t = [ns.t, (states[d].last_reported | default(states[d].last_updated)).timestamp() | int] | max -%}
            {%- endfor -%}
            {#- Zariadenie zo siete hlási len zmenu, jeho výpadok ukáže Home Assistant. Mlčať vie len to na batériu. -#}
            {%- if not casti | select('in', baterie) | list -%}{%- set ns.t = teraz -%}{%- endif -%}
            {%- set n = [ns.t, true] -%}
            {%- else -%}
            {#- Výpadok, o ktorom vie sám Home Assistant, je podozrivý po dni pri každom zariadení. -#}
            {%- if s is none or s.state == 'unavailable' -%}{%- set ns.hranica = 86400 -%}{%- endif -%}
            {%- set n = videne.get(e) or ([teraz, false] if s is none else [s.last_changed.timestamp() | int, s.state == 'unavailable']) -%}
            {%- if dolezity -%}{%- set ns.dolezite = ns.dolezite + [(e, n)] -%}
            {%- else -%}{%- set ns.videne = ns.videne + [(e, n)] -%}{%- endif -%}
            {%- endif -%}
[% if profil.mraz %]
            {%- set hlavica = z and device_entities(z) | select('match', 'climate[.]') | list | count > 0 -%}
[% else %]
            {%- set hlavica = false -%}
[% endif %]
            {%- if teraz - n[0] >= ns.hranica and not hlavica -%}
            {%- if (z or e) not in ns.zariadenia -%}
            {%- set ns.zariadenia = ns.zariadenia + [z or e] -%}
            {%- set meno = s.name | regex_replace('(?i)[ _]*(batéria|bateria|battery)( level)?$', '') if s is not none else e -%}
            {%- set ns.nalezy = ns.nalezy + [('ticho ' ~ e, 'dolezite' if dolezity else 'nikdy' if not n[1]
                else 'tyzden' if ns.hranica == 604800 else 'ticho', meno)] -%}
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for e in baterie -%}
            {%- set s = states[e] -%}
            {%- set v = s.state | float(none) -%}
            {%- set meno = s.name | regex_replace('(?i)[ _]*(batéria|bateria|battery)( level)?$', '') -%}
            {%- if e.startswith('binary_sensor.') and s.state == 'on' -%}
            {%- set ns.nalezy = ns.nalezy + [('bateria ' ~ e, 'bateria', meno)] -%}
            {#- Nulu a jednotku niektoré snímače nahlásia na chvíľu omylom, veríme im až po hodine. -#}
            {%- elif v is not none and v < 15 and (v > 1 or (now() - s.last_changed).total_seconds() >= 3600) -%}
            {%- set ns.nalezy = ns.nalezy + [('bateria ' ~ e, 'bateria', meno ~ ' (' ~ (v | round(0) | int) ~ ' %)')] -%}
            {%- elif not (s.state == 'off' or (v is not none and v >= 25)) and ('bateria ' ~ e) in bolo -%}
            {%- set ns.nalezy = ns.nalezy + [('bateria ' ~ e, 'drzi', meno)] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for e in merace -%}
            {%- set s = states[e] -%}
            {%- set h = hodnoty.get(e) -%}
            {%- if s.state not in ['unavailable', 'unknown'] -%}
            {%- if h is none or h[0] != s.state -%}{%- set h = [s.state, s.last_changed.timestamp() | int] -%}{%- endif -%}
            {%- if teraz - h[1] >= 86400 -%}{%- set ns.hodnoty = ns.hodnoty + [(e, h)] -%}{%- endif -%}
            {#- O zariadení, ktoré celé mlčí, sa už písalo. -#}
            {%- if teraz - h[1] >= 604800 and (device_id(e) or e) not in ns.zariadenia -%}{%- set ns.nalezy = ns.nalezy + [('stoji ' ~ e, 'stoji', s.name)] -%}{%- endif -%}
            {%- elif h is not none -%}
            {%- set ns.hodnoty = ns.hodnoty + [(e, h)] -%}
            {%- if ('stoji ' ~ e) in bolo -%}{%- set ns.nalezy = ns.nalezy + [('stoji ' ~ e, 'drzi', s.name)] -%}{%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {%- set druhy_nalezov = [('dolezite', ''), ('bateria', 'Slabá batéria'), ('ticho', 'Vyše dňa bez nového údaja'),
                ('tyzden', 'Vyše týždňa bez nového údaja'), ('nikdy', 'Zatiaľ bez jediného údaja'),
                ('stoji', 'Týždeň bez zmeny, údaj môže byť starý')] -%}
            {#- Keď naraz vypadne celá sieť, je to jeden nález, nie sto. -#}
            {%- for druh, _ in druhy_nalezov -%}
            {%- set x = ns.nalezy | selectattr('1', 'eq', druh) | list -%}
            {%- if x | count > 12 -%}
            {%- set ns.nalezy = ns.nalezy | rejectattr('1', 'eq', druh) | list
                + [(druh ~ ' *', druh, x[:8] | map(attribute='2') | join(', ') ~ ' a ďalšie, spolu ' ~ x | count)] -%}
            {%- endif -%}
            {%- endfor -%}
            {#- Vyriešené nálezy zabudne, aby sa pri ďalšom výskyte ohlásili znova. -#}
            {%- set trvaju = ns.nalezy | map(attribute='0') | list -%}
            {%- set z = namespace(nahlasene=[], vety=[], pozor='', videne=[], hodnoty=[]) -%}
            {%- for kluc in bolo if kluc not in trvaju -%}{%- set z.nahlasene = z.nahlasene + [(kluc, none)] -%}{%- endfor -%}
            {%- if posli -%}
            {%- for druh, uvod in druhy_nalezov -%}
            {%- set nove = ns.nalezy | selectattr('1', 'eq', druh) | rejectattr('0', 'in', bolo) | list -%}
            {%- if nove -%}
            {#- Čo sa do správy nezmestí, príde na druhý deň. -#}
            {%- set mena = nove[:8] | map(attribute='2') | join(', ') ~ (' a ďalšie' if nove | count > 8 else '') ~ '.' -%}
            {%- if druh == 'dolezite' -%}
            {%- set jeden = nove | count == 1 and nove[0][0] != 'dolezite *' -%}
            {%- set z.pozor = ('Pozor, dlho sa neozval snímač vody, dymu alebo plynu: ' if jeden
                else 'Pozor, dlho sa neozvali snímače vody, dymu alebo plynu: ') ~ mena
                ~ (' Nemusí ' if jeden else ' Nemusia ') ~ [[ ("ťa" if tyka else "vás") | y ]] ~ ' varovať. ' ~ [[ ("Skontroluj" if tyka else "Skontrolujte") | y ]]
                ~ (' ho' if jeden else ' ich') ~ ' čo najskôr.' -%}
            {%- else -%}
            {%- set z.vety = z.vety + [uvod ~ ': ' ~ mena] -%}
            {%- endif -%}
            {%- for n in nove[:8] -%}{%- set z.nahlasene = z.nahlasene + [(n[0], teraz)] -%}{%- endfor -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endif -%}
            {#- Pamäť má strop. Čo sa nezmestí, posúdi podľa času, ktorý drží Home Assistant; ten sa stratí len reštartom.
                Čo je zasa v poriadku, zabudne. -#}
            {%- set z.videne = (ns.dolezite + ns.videne)[:30] -%}
            {%- set z.hodnoty = (ns.hodnoty | sort(attribute='1.1'))[:30] -%}
            {%- for e in videne if e not in z.videne | map(attribute='0') | list -%}{%- set z.videne = z.videne + [(e, none)] -%}{%- endfor -%}
            {%- for e in hodnoty if e not in z.hodnoty | map(attribute='0') | list -%}{%- set z.hodnoty = z.hodnoty + [(e, none)] -%}{%- endfor -%}
            {{ {'sprava': [z.pozor, 'Údržba domu. ' ~ z.vety | join(' ') if z.vety else ''] | select | join(' '),
                'videne': dict(z.videne), 'hodnoty': dict(z.hodnoty), 'nahlasene': dict(z.nahlasene), 'den': dnes if posli else ''} }}
      - variables:
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ p.sprava != '' }}"
        then:
          [[ hlas("napis", "p.sprava") | trim | indent(10) ]]
      # Správa, ktorá neodišla, príde o štvrť hodiny.
      - variables:
          hotovo: "{{ p.sprava == '' or [[ odislo("napis") ]] }}"
      - event: redimo_domov_dohlad_zapis
        event_data:
          videne: "{{ p.videne }}"
          hodnoty: "{{ p.hodnoty }}"
          nahlasene: "{{ p.nahlasene if hotovo else dict(p.nahlasene.items() | selectattr('1', 'none') | list) }}"
          udrzba_den: "{{ p.den if hotovo else '' }}"

script:
[% if zatvara %]
  redimo_domov_dohlad_zatvor_vodu:
    alias: "Dohľad: zatvor hlavný uzáver vody"
    icon: mdi:water-off
    mode: restart
    sequence:
      - action: valve.close_valve
        target:
          entity_id: [[ uzaver ]]

[% endif %]
  redimo_domov_dohlad_stav:
    alias: "Zisti, či je doma všetko v poriadku"
    description: >-
      Vráti, čo práve hlásia snímače nebezpečenstva, dvere, okná a mrazničky, a povie aj to, na čo dom nevidí.
      Nič nemení a nič nestíši.
    icon: mdi:shield-check
    mode: parallel
    max: 5
    variables:
[[ zoznamy() | indent(6, true) ]]
    sequence:
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import kde, teplota_slovom, zoznam_slovom -%}
            {%- set hodnoty = state_attr('sensor.redimo_domov_dohlad', 'hodnoty') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set ns = namespace(zle=[], nevidim=[], nestrazim=[], baterie=[], t=0, hranica=0, zmena=0) -%}
            {%- for druh, co in [('plyn', 'uniká plyn'), ('co', 'oxid uhoľnatý'), ('dym', 'dym'), ('voda', 'voda na zemi')] -%}
            {%- for e, d in snimace.items() if d == druh and states(e) == 'on' -%}
            {%- set m = kde(area_id(e)) | string -%}
            {%- set ns.zle = ns.zle + ['Pozor, ' ~ co ~ (' ' ~ m if m else ', hlási snímač ' ~ states[e].name) ~ '.'] -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- set chladenie = [] -%}
[% if mraznicky %]
            {%- set chladenie = chladenie + [('Mraznička', mraznicky, states('input_number.redimo_domov_dohlad_mraznicka') | float(-10))] -%}
[% endif %]
[% if chladnicky %]
            {%- set chladenie = chladenie + [('Chladnička', chladnicky, states('input_number.redimo_domov_dohlad_chladnicka') | float(8))] -%}
[% endif %]
            {%- for co, zoznam, prah in chladenie -%}
            {%- for e in zoznam -%}
            {%- set t = states(e) | float(none) -%}
            {%- if t is not none and state_attr(e, 'unit_of_measurement') == '°C' and t > prah -%}
            {%- set ns.zle = ns.zle + [co ~ ' je príliš teplá, ukazuje ' ~ teplota_slovom(t) ~ '.'] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- for e in garaze if states(e) in ['on', 'open', 'opening'] -%}
            {%- if loop.first -%}{%- set ns.zle = ns.zle + ['Garáž je otvorená.'] -%}{%- endif -%}
            {%- endfor -%}
            {%- for e in vchody if states(e) == 'on' -%}
            {%- if loop.first -%}{%- set ns.zle = ns.zle + ['Vchodové dvere sú otvorené.'] -%}{%- endif -%}
            {%- endfor -%}
            {%- set otvorene = namespace(z=[]) -%}
            {%- for e in okna if states(e) == 'on' -%}
            {%- set m = kde(area_id(e)) | string -%}
            {%- set otvorene.z = otvorene.z + [m if m else states[e].name] -%}
            {%- endfor -%}
            {%- if otvorene.z -%}{%- set ns.zle = ns.zle + ['Otvorené okno: ' ~ zoznam_slovom(otvorene.z | unique) ~ '.'] -%}{%- endif -%}
            {%- set baterie = (states.sensor | list + states.binary_sensor | list) | selectattr('attributes.device_class', 'defined')
                | selectattr('attributes.device_class', 'eq', 'battery') | map(attribute='entity_id') | list -%}
            {%- for e in (snimace.keys() | list + mraznicky + chladnicky + vchody + garaze + okna
                + [[ ([uzaver] if uzaver else []) | y ]]) | unique -%}
            {%- set s = states[e] -%}
            {%- set slepy = s is none or s.state in ['unavailable', 'unknown'] -%}
            {%- if not slepy -%}
            {%- set z = device_id(e) -%}
            {%- set ns.t = (s.last_reported | default(s.last_updated)).timestamp() | int -%}
            {%- for d in (device_entities(z) if z else []) if states(d) not in ['unavailable', 'unknown'] and states[d] is not none -%}
            {%- set ns.t = [ns.t, (states[d].last_reported | default(states[d].last_updated)).timestamp() | int] | max -%}
            {%- endfor -%}
            {%- set casti = device_entities(z) if z else [e] -%}
[[ hranica() | trim | indent(12, true) ]]
            {%- set slepy = teraz - ns.t >= ns.hranica and casti | select('in', baterie) | list | count > 0 -%}
            {%- endif -%}
            {%- if slepy -%}{%- set ns.nevidim = ns.nevidim + [s.name if s is not none else e] -%}{%- endif -%}
            {%- endfor -%}
            {%- for e, h in hodnoty.items() if states(e) == h[0] and teraz - h[1] >= 604800 -%}
            {%- set ns.nevidim = ns.nevidim + [states[e].name ~ ' (údaj sa týždeň nezmenil)'] -%}
            {%- endfor -%}
            {%- for s in states.sensor | list + states.binary_sensor | list
                if s.attributes.get('device_class') == 'battery' and s.entity_id not in nestrazit -%}
            {%- set z = device_id(s.entity_id) -%}
            {%- if not (z and device_entities(z) | select('match', '(device_tracker|vacuum|lawn_mower)[.]') | list)
                and (s.state == 'on' if s.domain == 'binary_sensor' else (s.state | float(100)) < 15) -%}
            {%- set ns.baterie = ns.baterie + [s.name | regex_replace('(?i)[ _]*(batéria|bateria|battery)( level)?$', '')] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for d, co in [('voda', 'vodu'), ('dym', 'dym'), ('plyn', 'plyn'), ('co', 'oxid uhoľnatý')]
                if d not in snimace.values() | list -%}
            {%- set ns.nestrazim = ns.nestrazim + [co] -%}
            {%- endfor -%}
            {%- if not mraznicky -%}{%- set ns.nestrazim = ns.nestrazim + ['mrazničku'] -%}{%- endif -%}
            {%- set vety = ns.zle -%}
            {%- if ns.nevidim -%}
            {%- set vety = vety + [('' if ns.zle else 'Neviem to povedať o všetkom. ') ~ 'Nevidím na: ' ~ ns.nevidim[:5] | join(', ')
                ~ (' a ďalšie' if ns.nevidim | count > 5 else '') ~ '.'] -%}
            {%- elif not ns.zle -%}
            {%- set vety = ['V tom, čo strážim, je všetko v poriadku.' if snimace or mraznicky or chladnicky or vchody or garaze or okna
                else 'Neviem to povedať, nemám tu žiadny snímač, ktorý by som strážila.'] -%}
            {%- endif -%}
            {%- if ns.baterie -%}{%- set vety = vety + ['Slabú batériu má: ' ~ ns.baterie[:5] | join(', ') ~ '.'] -%}{%- endif -%}
            {%- if ns.nestrazim -%}{%- set vety = vety + ['Nemám snímač na ' ~ zoznam_slovom(ns.nestrazim) ~ ', to nestrážim.'] -%}{%- endif -%}
            {{ {'ok': not ns.zle and not ns.nevidim, 'veta': vety | join(' ')} }}
      - stop: "Hotovo."
        response_variable: vysledok

  # Stíši len to, čo práve znie. Zámerne ho nemá AI: poplach smie stíšiť iba človek.
  redimo_domov_dohlad_viem:
    alias: "Redimo Domov: viem o tom"
    mode: queued
    max: 5
    sequence:
      - variables:
          p: >-
            {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
            {%- set pam = state_attr('sensor.redimo_domov_dohlad', 'poplachy') or {} -%}
            {%- set viem = state_attr('sensor.redimo_domov_dohlad', 'viem') or {} -%}
            {%- set veci = state_attr('sensor.redimo_domov_dohlad', 'veci') or {} -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set mena = {'voda': 'vodu', 'dym': 'dym', 'plyn': 'plyn', 'co': 'oxid uhoľnatý'} -%}
            {%- set ns = namespace(viem=[], co=[], trva=[], veci=[]) -%}
            {%- for e, r in pam.items() if states(e) != 'off' -%}
            {%- set text = mena[r.druh] ~ ('' if r.kde[0] == ',' else ' ') ~ r.kde -%}
            {%- if viem.get(e) != r.od and teraz - r.od < 3600 -%}
            {%- set ns.viem = ns.viem + [(e, r.od)] -%}
            {%- set ns.co = ns.co + [text] -%}
            {%- else -%}{%- set ns.trva = ns.trva + [text] -%}
            {%- endif -%}
            {%- endfor -%}
            {%- for k, r in veci.items() if not r.h -%}{%- set ns.veci = ns.veci + [(k, dict(r, h=true))] -%}{%- endfor -%}
            {%- if ns.co -%}
            {%- set veta = 'Dobre, už to neopakujem: ' ~ zoznam_slovom(ns.co) ~ '. Nebezpečenstvo tým nepominulo.' -%}
            {%- elif ns.trva -%}
            {%- set veta = 'Teraz nič neopakujem, ale snímače stále hlásia ' ~ zoznam_slovom(ns.trva) ~ '.' -%}
            {%- else -%}
            {%- set veta = 'Dobre.' if ns.veci else 'Teraz nič nehlásim.' -%}
            {%- endif -%}
            {{ {'viem': dict(ns.viem), 'veci': dict(ns.veci), 'veta': veta} }}
      - event: redimo_domov_dohlad_zapis
        event_data:
          viem: "{{ p.viem }}"
          veci: "{{ p.veci }}"
      - variables:
          vysledok:
            veta: "{{ p.veta }}"
      - stop: "Hotovo."
        response_variable: vysledok

intent_script:
  # So samokontrolou je odpoveď jedna: k snímačom pridá, či ide hlas a čo našla nočná kontrola.
  RedimoDomovDohladStav:
    action:
      - action: script.redimo_domov_[[ "samokontrola" if modul("samokontrola") else "dohlad" ]]_stav
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Neviem, stav domu sa mi nepodarilo zistiť.' }}"
  RedimoDomovDohladViem:
    action:
      - action: script.redimo_domov_dohlad_viem
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Upozornenie sa mi nepodarilo stíšiť.' }}"
  RedimoDomovDohladNocZapni:
    action:
      - action: input_boolean.turn_on
        target:
          entity_id: input_boolean.redimo_domov_dohlad_noc
    speech:
      text: [[ ("Dobre, keď na noc ostane niečo otvorené, večer " ~ ("ti" if tyka else "vám") ~ " to raz napíšem.") | y ]]
  RedimoDomovDohladNocVypni:
    action:
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.redimo_domov_dohlad_noc
    speech:
      text: "Dobre, čo ostalo na noc otvorené, už písať nebudem."
