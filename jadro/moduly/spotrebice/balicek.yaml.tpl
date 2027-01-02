[# Spotrebiče a vysávač. Modul len číta odber alebo stav, zásuvku spotrebiča nikdy nevypne. Koniec prania je dlhší pokoj po práci,
   nie prvá prestávka, a výpadok zásuvky pokoj nie je. Čo sa má povedať v noci alebo do prázdneho domu, počká. #]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[% set pozrite = ("pozrite" if vykanie else "pozri") | safe %]
[% set skontrolujte = ("skontrolujte" if vykanie else "skontroluj") | safe %]
[% set prisli_ste = ("prišli ste" if vykanie else "niekto prišiel") | safe %]
[% set zapnete = ("zapnete" if vykanie else "zapneš") | safe %]
[% set PAMAT = "sensor.redimo_domov_spotrebice" %]
[% set P = "redimo_domov_spotrebice" %]
[% set vysavac = rola("spotrebice.vysavac") %]
[% set kos = rola("spotrebice.vysavac_kos") %]
[% set ns = namespace(stroje={}, dvere=[]) %]
[% for id_, nazov, koho, pokoj in [("pracka", "Práčka", "práčku", 8), ("susicka", "Sušička", "sušičku", 5),
    ("umyvacka", "Umývačka", "umývačku", 30)] if rola("spotrebice." ~ id_) %]
[% set dvere = rola("spotrebice." ~ id_ ~ "_dvere") %]
[% set _ = ns.stroje.update({id_: {"nazov": nazov, "koho": koho, "snimac": rola("spotrebice." ~ id_), "dvere": dvere or "",
                                  "pokoj": pokoj}}) %]
[% set _ = dvere and ns.dvere.append(dvere) %]
[% endfor %]
[% set hovori = profil.miestnosti | selectattr("hlasenia") | selectattr("satelit") | list
     + profil.miestnosti | selectattr("hlasenia") | selectattr("reproduktor") | list %]
[% set osoby = profil.osoby | rejectattr("rola", "eq", "host") | selectattr("pritomnost") | map(attribute="pritomnost") | list %]
[% set vsetkych = profil.osoby | rejectattr("rola", "eq", "host") | rejectattr("pritomnost") | list | length == 0 %]
[# Slová, ktorými spotrebiče pripojené k sieti hlásia koniec, pokoj a prestávku. Ostatné slová sú časti programu, teda práca. #]
[% set HOTOVO = "finish(ed)?|end(ed)?|end_of_cycle|cycle_complete|complete(d)?|done|program_ended" | safe %]
[% set STOJI = "off|idle|ready|standby|inactive|power_?off|initial|stop(ped)?|not_running|not_connected|disconnected|none|0"
    ~ "|programmed|waiting_to_start|delayed_?start|reserved|sleep" %]
[% set PAUZA = "pause(d)?|error|failure|fault|action_?required|service|rinse_hold|aborting" | safe %]
[# Čo spotrebič robí podľa snímača s.snimac: bezi, stoji, hotovo, pauza alebo nevidno. #]
[% macro co_robi() %]
{%- set x = states[s.snimac] -%}
{%- set st = (x.state if x is not none else 'unavailable') | string | lower -%}
{%- set jednotka = x.attributes.get('unit_of_measurement') if x is not none else none -%}
{%- set odber = jednotka in ['W', 'kW'] -%}
{%- if st in ['unavailable', 'unknown'] -%}{%- set co = 'nevidno' -%}
{%- elif odber -%}
{%- set co = 'bezi' if st | float(0) * (1000 if jednotka == 'kW' else 1)
    >= states('input_number.[[ P ]]_watty') | float(10) else 'stoji' -%}
{%- elif st | slugify | regex_match('^([[ PAUZA ]])$') -%}{%- set co = 'pauza' -%}
{%- elif st | slugify | regex_match('^([[ HOTOVO ]])$') -%}{%- set co = 'hotovo' -%}
{%- elif st | slugify | regex_match('^([[ STOJI | safe ]])$') -%}{%- set co = 'stoji' -%}
{%- else -%}{%- set co = 'bezi' -%}
{%- endif -%}
[%- endmacro %]
[# Batéria vysávača z jeho vlastného atribútu alebo zo snímača na tom istom prístroji; none, keď ju nehlási. #]
[% macro bateria() %]
{%- set b = namespace(n=state_attr('[[ vysavac ]]', 'battery_level')) -%}
{%- for e in (device_entities(device_id('[[ vysavac ]]')) if device_id('[[ vysavac ]]') else [])
    if state_attr(e, 'device_class') == 'battery' and e.startswith('sensor.') -%}
{%- set b.n = states(e) | float(none) if b.n is none else b.n -%}
{%- endfor -%}
[%- endmacro %]
[% macro v() %](state_attr('[[ PAMAT ]]', 'vysavac') or {})[% endmacro %]
[# Čas vysávača do vety: „o desiatej“, včerajší aj s dňom. #]
[% macro kedy(cas) %]
{%- set k = as_local(as_datetime([[ cas | safe ]])) -%}
{%- set dni = (now().date() - k.date()).days -%}
{%- set kedy = {0: '', 1: 'včera '}.get(dni, (k.day ~ '. ' ~ k.month ~ '. ')) ~ cas_slovom(k, 'o', true) -%}
[%- endmacro %]
# Modul spotrebice, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
[% if ns.stroje or vysavac %]
input_boolean:
[% if ns.stroje %]
  redimo_domov_spotrebice_hlasit:
    name: "Povedať, keď spotrebič skončí"
    icon: mdi:washing-machine
[% endif %]
[% if vysavac %]
  redimo_domov_spotrebice_vysavac_hlasit:
    name: "Povedať, keď vysávač stojí alebo má plný kôš"
    icon: mdi:robot-vacuum-alert
  redimo_domov_spotrebice_vysavac_sam:
    name: "Vysávať, keď nikto nie je doma"
    icon: mdi:robot-vacuum
[% endif %]

[% endif %]
[% if ns.stroje %]
input_number:
[% for id_, s in ns.stroje.items() %]
  redimo_domov_spotrebice_pokoj_[[ id_ ]]:
    name: [[ (s.nazov ~ ": skončila po toľkých minútach pokoja") | y ]]
    icon: mdi:timer-sand
    min: 2
    max: 90
    step: 1
    unit_of_measurement: min
    mode: box
[% endfor %]
  redimo_domov_spotrebice_watty:
    name: "Spotrebič pracuje od"
    icon: mdi:flash
    min: 3
    max: 100
    step: 1
    unit_of_measurement: W
    mode: box

[% endif %]
[% if vysavac %]
input_datetime:
  redimo_domov_spotrebice_vysavac_od:
    name: "Vysávať najskôr o"
    icon: mdi:clock-start
    has_date: false
    has_time: true
  redimo_domov_spotrebice_vysavac_do:
    name: "Vysávanie začať najneskôr o"
    icon: mdi:clock-end
    has_date: false
    has_time: true

[% endif %]
[% if ns.stroje or vysavac %]
# Čo beží od kedy, kedy čo skončilo, čo už zaznelo a čo robil vysávač. Prežije reštart.
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_spotrebice
    sensor:
      - name: "Redimo Domov spotrebice"
        unique_id: redimo_domov_spotrebice
        icon: mdi:washing-machine
        state: "{{ now().timestamp() | int }}"
        attributes:
          stroje: "{{ dict(this.attributes.get('stroje') or {}, **trigger.event.data.get('stroje', {})) }}"
          vysavac: "{{ dict(this.attributes.get('vysavac') or {}, **trigger.event.data.get('vysavac', {})) }}"
          povedane: >-
            {%- set stare = this.attributes.get('povedane') or {} -%}
            {%- set nove = trigger.event.data.get('povedane', {}) -%}
            {{ dict(dict(stare.items() | selectattr(1, 'gt', now().timestamp() - 604800)), **nove) }}

[% endif %]
script:
  redimo_domov_spotrebice_stav:
    alias: "Čo robí spotrebič"
    description: >-
      Vráti vetu, či práčka, sušička alebo umývačka ešte pracuje, kedy skončila, a čo robí vysávač alebo prečo dnes neupratal.
      Použi, len keď sa na to človek pýta.
    icon: mdi:washing-machine
    mode: queued
    max: 5
    fields:
      ktory:
        name: "Ktorý"
        description: "pracka, susicka, umyvacka alebo vysavac. Bez hodnoty všetky spotrebiče."
        example: "pracka"
        selector:
          text:
    variables:
      chcem: "{{ ktory | default('', true) | string | slugify }}"
    sequence:
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import cas_slovom, dlzka_slovom -%}
            {%- set ns = namespace(vety=[]) -%}
[% if ns.stroje %]
            {%- set pamat = state_attr('[[ PAMAT ]]', 'stroje') or {} -%}
            {%- set t = now().timestamp() -%}
            {%- for id_, s in [[ ns.stroje | y ]].items() if chcem in ['', id_] -%}
            {%- set m = pamat.get(id_) or {} -%}
            [[ co_robi() | trim | indent(12) ]]
            {%- if co == 'nevidno' -%}{%- set ns.vety = ns.vety + [s.koho | capitalize ~ ' teraz nevidím.'] -%}
            {%- elif m.od | default(0) and (co in ['bezi', 'pauza'] or m.ticho | default(0) - m.od >= 600) -%}
            {%- set ako_dlho = ', zatiaľ ' ~ dlzka_slovom((t - m.od) // 60 * 60, 'na') if t - m.od >= 120 else '' -%}
            {%- set ns.vety = ns.vety + [s.nazov ~ ' ešte pracuje' ~ ako_dlho ~ '.'] -%}
            {%- elif m.koniec | default(0) -%}
            [[ kedy("m.koniec") | trim | indent(12) ]]
            {%- set ns.vety = ns.vety + [s.nazov ~ ' skončila ' ~ kedy ~ '.'] -%}
            {%- else -%}{%- set ns.vety = ns.vety + [s.nazov ~ ' nepracuje.'] -%}
            {%- endif -%}
            {%- endfor -%}
[% endif %]
[% if vysavac %]
            {%- if chcem == 'vysavac' -%}
            {%- set st = states('[[ vysavac ]]') -%}
            {%- set v = [[ v() ]] -%}
            {%- set dnes = now().strftime('%Y-%m-%d') -%}
            {%- set upratal = v.trvalo | default(0) >= 300 and as_local(as_datetime(v.naposledy)).strftime('%Y-%m-%d') == dnes -%}
            {%- set preco = v.preco | default('') if v.den | default('') == dnes else '' -%}
            {%- set sam = is_state('input_boolean.[[ P ]]_vysavac_sam', 'on') -%}
            {%- set od = states('input_datetime.[[ P ]]_vysavac_od')[:5] -%}
            {%- if st in ['unavailable', 'unknown'] -%}{%- set veta = 'Vysávač neodpovedá, možno je vypnutý alebo mimo siete.' -%}
            {%- elif st == 'error' -%}{%- set veta = 'Vysávač hlási poruchu, [[ pozrite ]] sa naň.' -%}
            {%- elif st == 'cleaning' -%}{%- set veta = 'Vysávač práve upratuje.' -%}
            {%- elif preco == 'prisli' -%}
            {%- set veta = 'Vysávač dnes začal, ale [[ prisli_ste ]] domov, preto som ho poslala na nabíjačku.' -%}
            {%- elif upratal -%}
            [[ kedy("v.naposledy") | trim | indent(12) ]]
            {%- set veta = 'Vysávač dnes upratoval, začal ' ~ kedy ~ '.' -%}
            {%- elif preco == 'clovek' -%}{%- set veta = 'Vysávač dnes neupratal, lebo ho niekto zastavil.' -%}
[% if kos %]
            {%- elif is_state('[[ kos ]]', 'on') -%}{%- set veta = 'Vysávač neupratal, má plný kôš.' -%}
[% endif %]
            {%- elif preco == 'bateria' -%}{%- set veta = 'Vysávač dnes neupratal, mal slabú batériu.' -%}
            {%- elif preco == 'nerozbehol' -%}{%- set veta = 'Vysávač som dnes poslala upratovať, ale nerozbehol sa.' -%}
            {%- elif not sam -%}
            {%- set veta = 'Vysávač dnes neupratoval. Sama ho pošlem, len keď to [[ zapnete ]] na stránke Domov.' -%}
[% if vsetkych %]
            {%- elif now().strftime('%H:%M') < od -%}
            {%- set veta = 'Vysávač dnes ešte neupratoval. Pošlem ho najskôr ' ~ cas_slovom(od, 'o')
                ~ ', keď nikto nebude doma.' -%}
            {%- else -%}{%- set veta = 'Vysávač dnes neupratoval, lebo v čase na vysávanie bol stále niekto doma.' -%}
[% else %]
            {%- else -%}{%- set veta = 'Vysávač dnes neupratoval. Neviem o každom, či je doma, preto ho sama neposielam.' -%}
[% endif %]
            {%- endif -%}
            {%- set ns.vety = [veta] -%}
            {%- endif -%}
[% endif %]
            {{ {'veta': ns.vety | join(' ') or {'pracka': 'O práčke nič neviem, nemá určenú zásuvku s meraním ani vlastný stav.',
                'susicka': 'O sušičke nič neviem, nemá určenú zásuvku s meraním ani vlastný stav.',
                'umyvacka': 'O umývačke nič neviem, nemá určenú zásuvku s meraním ani vlastný stav.',
                'vysavac': 'O vysávači nič neviem.'}.get(chcem, 'O žiadnom spotrebiči zatiaľ neviem.')} }}
      - stop: "Hotovo."
        response_variable: vysledok

[% if vysavac %]
  redimo_domov_spotrebice_vysavac:
    alias: "Povysávaj"
    description: >-
      Pošle robotický vysávač upratovať, zastaví ho, alebo ho vráti na nabíjačku. Použi, len keď o to človek požiadal. Vráti vetu,
      ako to dopadlo, tú povedz.
    icon: mdi:robot-vacuum
    mode: parallel
    max: 4
    fields:
      povel:
        name: "Čo má urobiť"
        description: "vysavaj, zastav alebo domov. Bez hodnoty je to vysavaj."
        example: "vysavaj"
        selector:
          select:
            options: ["vysavaj", "zastav", "domov"]
    variables:
      chcem: "{{ povel | default('vysavaj', true) | string | slugify }}"
      predtym: "{{ states('[[ vysavac ]]') }}"
      # Kto nevie zastaviť, ten sa aspoň pozastaví. Číslo je bit VacuumEntityFeature.STOP.
      zastav: >-
        {{ 'vacuum.stop' if state_attr('[[ vysavac ]]', 'supported_features') | int(0) | bitwise_and(8) else 'vacuum.pause' }}
    sequence:
      - if: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ poplach_svetiel(true) == 'true' }}"
        then:
          - variables:
              vysledok: {ok: false, veta: "Pri úniku plynu vysávač neovládam."}
          - stop: "Únik plynu."
            response_variable: vysledok
      - choose:
          - conditions: "{{ chcem == 'vysavaj' and predtym not in ['cleaning', 'unavailable', 'unknown'] }}"
            sequence:
              - action: vacuum.start
                continue_on_error: true
                target:
                  entity_id: [[ vysavac ]]
              - wait_template: "{{ is_state('[[ vysavac ]]', 'cleaning') }}"
                timeout: 45
                continue_on_timeout: true
          - conditions: "{{ chcem == 'domov' and predtym not in ['docked', 'returning', 'unavailable', 'unknown'] }}"
            sequence:
              - action: vacuum.return_to_base
                continue_on_error: true
                target:
                  entity_id: [[ vysavac ]]
              - wait_template: "{{ is_state('[[ vysavac ]]', ['docked', 'returning']) }}"
                timeout: 20
                continue_on_timeout: true
          - conditions: "{{ chcem == 'zastav' and predtym in ['cleaning', 'returning'] }}"
            sequence:
              - action: "{{ zastav }}"
                continue_on_error: true
                target:
                  entity_id: [[ vysavac ]]
              - wait_template: "{{ not is_state('[[ vysavac ]]', ['cleaning', 'returning']) }}"
                timeout: 20
                continue_on_timeout: true
      # Keď ho dnes človek zastavil, dom ho v ten deň sám znova nepošle.
      - if: "{{ chcem in ['zastav', 'domov'] }}"
        then:
          - event: redimo_domov_spotrebice
            event_data:
              vysavac:
                den: "{{ now().strftime('%Y-%m-%d') }}"
                preco: clovek
      - variables:
          vysledok: >-
            [[ bateria() | trim | indent(12) ]]
            {%- set st = states('[[ vysavac ]]') -%}
            {%- if st in ['unavailable', 'unknown'] -%}
            {%- set z = [false, 'Vysávač neodpovedá, možno je vypnutý alebo mimo siete.'] -%}
            {%- elif chcem == 'domov' -%}
            {%- set z = [true, 'Vysávač je na nabíjačke.'] if st == 'docked' else ([true, 'Vysávač ide na nabíjačku.']
                if st == 'returning' else [false, 'Vysávač sa na nabíjačku nevracia, [[ pozrite ]] sa naň.']) -%}
            {%- elif chcem == 'zastav' -%}
            {%- set z = [false, 'Vysávač sa nezastavil.'] if st in ['cleaning', 'returning'] else [true, 'Vysávač stojí.'] -%}
            {%- elif st == 'cleaning' -%}
            {%- set z = [true, 'Vysávač už upratuje.' if predtym == 'cleaning' else 'Vysávač ide upratovať.'] -%}
            {%- elif st == 'error' -%}{%- set z = [false, 'Vysávač hlási poruchu, [[ pozrite ]] sa naň.'] -%}
[% if kos %]
            {%- elif is_state('[[ kos ]]', 'on') -%}{%- set z = [false, 'Vysávač sa nerozbehol, má plný kôš.'] -%}
[% endif %]
            {%- elif b.n is not none and b.n < 20 -%}{%- set z = [false, 'Vysávač sa nerozbehol, má slabú batériu.'] -%}
            {%- else -%}{%- set z = [false, 'Vysávač sa nerozbehol.'] -%}
            {%- endif -%}
            {{ {'ok': z[0], 'veta': z[1]} }}
      - stop: "Hotovo."
        response_variable: vysledok

[% endif %]
[% if ns.stroje or vysavac %]
automation:
[% if ns.stroje %]
  - id: redimo_domov_spotrebice_sleduj
    alias: "Spotrebiče: kedy čo skončilo"
    description: >-
      Pozná, že spotrebič pracuje, a koniec, až keď je dosť dlho v pokoji. Prestávka v praní ani výpadok zásuvky koniec nie je.
      Zásuvku nikdy nevypína.
    mode: queued
    max: 10
    max_exceeded: silent
    trace: {stored_traces: 1}
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      # Kým Home Assistant nebežal, bubon sa mohol točiť. Čas odstávky pokoj nie je, po štarte sa meria odznova.
      - trigger: homeassistant
        id: start
        event: start
      # Krátke pootočenie bubna medzi dvomi minútami. Bez neho by dlhé namáčanie vyzeralo ako koniec.
[% for id_, s in ns.stroje.items() %]
      - trigger: template
        value_template: >-
          {%- set s = {'snimac': '[[ s.snimac ]]'} -%}
          [[ co_robi() | trim | indent(10) ]]
          {{ co == 'bezi' }}
[% endfor %]
[% if ns.dvere %]
      - trigger: state
        entity_id: [[ ns.dvere | y ]]
        to: "on"
[% endif %]
    actions:
      - variables:
          nove: >-
            {%- set t = now().timestamp() | int -%}
            {%- set pamat = state_attr('[[ PAMAT ]]', 'stroje') or {} -%}
            {%- set von = namespace(z={}) -%}
            {%- for id_, s in [[ ns.stroje | y ]].items() -%}
            [[ co_robi() | trim | indent(12) ]]
            {%- set b = pamat.get(id_) or {} -%}
            {%- set m = namespace(od=b.od | default(0), slepa=b.slepa | default(0),
                ticho=0 if trigger.id == 'start' else b.ticho | default(0),
                vypadok=b.vypadok | default(false), koniec=b.koniec | default(0), po_vypadku=b.po_vypadku | default(false),
                otvorena=b.otvorena | default(false)) -%}
            {%- if s.dvere and is_state(s.dvere, 'on') -%}{%- set m.otvorena = true -%}{%- endif -%}
            {%- if co == 'nevidno' -%}
            {#- Zásuvka mimo siete nič nehovorí o práčke. Po šiestich hodinách sa na ňu prestane čakať. -#}
            {%- if m.od -%}{%- set m.ticho = 0 -%}{%- set m.slepa = m.slepa or t -%}{%- endif -%}
            {%- if m.slepa and t - m.slepa > 21600 -%}{%- set m.od = 0 -%}{%- set m.slepa = 0 -%}{%- endif -%}
            {%- else -%}
            {%- if m.slepa -%}{%- set m.vypadok = m.vypadok or t - m.slepa > 120 -%}{%- set m.slepa = 0 -%}{%- endif -%}
            {%- if co == 'bezi' -%}{%- set m.od = m.od or t -%}{%- set m.ticho = 0 -%}
            {%- elif co == 'pauza' -%}{%- set m.ticho = 0 -%}
            {%- elif m.od -%}
            {%- set m.ticho = m.ticho or [x.last_changed.timestamp() | int, m.od] | max -%}
            {%- set pokoj = states('input_number.[[ P ]]_pokoj_' ~ id_) | float(s.pokoj) * 60 if odber
                else (0 if co == 'hotovo' else 60) -%}
            {%- if t - m.ticho >= pokoj -%}
            {#- Čo trvalo menej než desať minút, bola len lampička alebo skúška zásuvky. -#}
            {%- if m.ticho - m.od >= 600 -%}
            {%- set m.koniec = m.ticho -%}{%- set m.po_vypadku = m.vypadok -%}{%- set m.otvorena = false -%}
            {%- endif -%}
            {%- set m.od = 0 -%}{%- set m.ticho = 0 -%}{%- set m.vypadok = false -%}
            {%- endif -%}
            {%- endif -%}
            {%- endif -%}
            {%- set n = {'od': m.od, 'ticho': m.ticho, 'slepa': m.slepa, 'vypadok': m.vypadok, 'koniec': m.koniec,
                'po_vypadku': m.po_vypadku, 'otvorena': m.otvorena} -%}
            {%- if n != b -%}{%- set von.z = dict(von.z, **{id_: n}) -%}{%- endif -%}
            {%- endfor -%}
            {{ von.z }}
      - condition: template
        value_template: "{{ nove | length > 0 }}"
      - event: redimo_domov_spotrebice
        event_data:
          stroje: "{{ nove }}"

[% endif %]
[% if vysavac %]
  - id: redimo_domov_spotrebice_vysavac
    alias: "Vysávač: kedy upratoval a čo mu je"
    mode: queued
    max: 5
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ ([vysavac, kos] if kos else [vysavac]) | y ]]
      - trigger: time_pattern
        minutes: "/1"
    actions:
      - variables:
          nove: >-
            {%- set t = now().timestamp() | int -%}
            {%- set st = states('[[ vysavac ]]') -%}
            {%- set v = [[ v() ]] -%}
            {%- set b = {'ide': v.ide | default(0), 'naposledy': v.naposledy | default(0), 'trvalo': v.trvalo | default(0),
                'chyba': v.chyba | default(0), 'kos': v.kos | default(0)} -%}
            {%- set plny = [% if kos %]states('[[ kos ]]')[% else %]'off'[% endif %] -%}
            {%- set m = namespace(ide=b.ide, naposledy=b.naposledy, trvalo=b.trvalo) -%}
            {%- set zacal = {'preco': '', 'nerozbehol': 0} if st == 'cleaning' and not b.ide else {} -%}
            {%- if st == 'cleaning' -%}{%- set m.ide = m.ide or t -%}
            {%- elif st in ['docked', 'idle', 'returning'] and m.ide -%}
            {%- set m.naposledy = m.ide -%}{%- set m.trvalo = t - m.ide -%}{%- set m.ide = 0 -%}
            {%- endif -%}
            {%- set nevidno = st in ['unavailable', 'unknown'] -%}
            {%- set n = {'ide': m.ide, 'naposledy': m.naposledy, 'trvalo': m.trvalo,
                'chyba': b.chyba if nevidno else ((b.chyba or t) if st == 'error' else 0),
                'kos': b.kos if plny in ['unavailable', 'unknown'] else ((b.kos or t) if plny == 'on' else 0)} -%}
            {{ dict(n, **zacal) if n != b else {} }}
      - condition: template
        value_template: "{{ nove | length > 0 }}"
      - event: redimo_domov_spotrebice
        event_data:
          vysavac: "{{ nove }}"

  - id: redimo_domov_spotrebice_vysavac_sam
    alias: "Vysávač: upratať, keď nikto nie je doma"
    description: >-
      Raz za deň, najskôr od nastaveného času a štvrť hodiny po odchode posledného. Len keď to človek zapol a dom o každom vie, či
      je doma. Kto sa vráti skôr, než je hotovo, toho hluk nečaká: vysávač ide na nabíjačku.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/5"
[% if osoby %]
      - trigger: state
        id: prichod
        entity_id: [[ osoby | y ]]
        to: ["home", "on"]
[% endif %]
    conditions:
      - "{{ is_state('input_boolean.[[ P ]]_vysavac_sam', 'on') }}"
      - "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel(true) }}"
    actions:
      - variables:
          v: "{{ [[ v() ]] }}"
          st: "{{ states('[[ vysavac ]]') }}"
          dnes: "{{ now().strftime('%Y-%m-%d') }}"
          doma: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
      - if: >-
          {{ doma and st == 'cleaning' and v.sam | default('') == dnes and v.ide | default(0) and v.preco | default('') == '' }}
        then:
          - action: vacuum.return_to_base
            continue_on_error: true
            target:
              entity_id: [[ vysavac ]]
          - event: redimo_domov_spotrebice
            event_data:
              vysavac: {preco: prisli}
          - stop: "Niekto prišiel domov."
      - condition: template
        value_template: >-
          {%- set odisli = namespace(kedy=0) -%}
          {%- for o in [[ osoby | y ]] if states[o] is not none -%}
          {%- set odisli.kedy = [odisli.kedy, states[o].last_changed.timestamp()] | max -%}
          {%- endfor -%}
          {%- set od, do = states('input_datetime.[[ P ]]_vysavac_od')[:5], states('input_datetime.[[ P ]]_vysavac_do')[:5] -%}
          {%- set upratal = v.trvalo | default(0) >= 300 and as_local(as_datetime(v.naposledy)).strftime('%Y-%m-%d') == dnes -%}
          {{ trigger.id != 'prichod' and not doma and now().timestamp() - odisli.kedy >= 900
             and od <= now().strftime('%H:%M') < do and st != 'cleaning' and not upratal and v.sam | default('') != dnes
             and not (v.den | default('') == dnes and v.preco | default('') in ['clovek', 'nerozbehol']) }}
      - variables:
          nejde: >-
            [[ bateria() | trim | indent(12) ]]
            {%- set plny = [% if kos %]is_state('[[ kos ]]', 'on')[% else %]false[% endif %] -%}
            {{ 'nejde' if plny or st not in ['docked', 'idle', 'paused', 'returning']
               else ('bateria' if b.n is not none and b.n < 40 else '') }}
      - if: "{{ nejde == '' }}"
        then:
          - action: vacuum.start
            continue_on_error: true
            target:
              entity_id: [[ vysavac ]]
          - wait_template: "{{ is_state('[[ vysavac ]]', 'cleaning') }}"
            timeout: 60
            continue_on_timeout: true
      # Nerozbehnutý sa ten deň už neskúša, batéria sa ešte môže nabiť. Prečo dnes neupratal, povie na otázku.
      - event: redimo_domov_spotrebice
        event_data:
          vysavac: >-
            {%- set ide = is_state('[[ vysavac ]]', 'cleaning') -%}
            {{ {'den': dnes, 'sam': dnes if nejde == '' and ide else '', 'preco': nejde or ('' if ide else 'nerozbehol'),
                'nerozbehol': 0 if nejde != '' or ide else now().timestamp() | int} }}

[% endif %]
  - id: redimo_domov_spotrebice_povedz
    alias: "Spotrebiče: povedať, čo skončilo"
    description: >-
      Povie raz, že spotrebič skončil, že ho po hodine ešte nikto neotvoril, že vysávač stojí alebo má plný kôš. V noci, v tichom
      režime a kým nikto nie je doma, počká. Ráno počká, kým je niekto hore, najviac do deviatej.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    conditions:
      - >-
        {%- from 'redimo_domov.jinja' import je_ticho, niekto_doma, niekto_hore -%}
        {{ je_ticho() != 'true' and niekto_doma() == 'true' and (now().hour >= 9 or niekto_hore() == 'true') }}
      # Kto práve vchádza do dverí, by v dome ešte nič nepočul.
      - >-
        {%- set ns = namespace(doma=0, prave=0) -%}
        {%- for o in [[ osoby | y ]] if states(o) in ['home', 'on'] -%}
        {%- set ns.doma = ns.doma + 1 -%}
        {%- if (now() - states[o].last_changed).total_seconds() < 120 -%}{%- set ns.prave = ns.prave + 1 -%}{%- endif -%}
        {%- endfor -%}
        {{ ns.doma == 0 or ns.doma != ns.prave }}
    actions:
      - variables:
          sprava: >-
            {%- from 'redimo_domov.jinja' import cas_slovom, zoznam_slovom -%}
            {%- set t = now().timestamp() | int -%}
            {%- set bolo = state_attr('[[ PAMAT ]]', 'povedane') or {} -%}
            {%- set stroje = state_attr('[[ PAMAT ]]', 'stroje') or {} -%}
            {%- set v = [[ v() ]] -%}
            {%- set ns = namespace(k={}, mlcky={}, spolu=[], vety=[], prosby=[], prosene={}) -%}
[% if ns.stroje %]
            {#- Kto hlásenia vypol, toho starý koniec neprekvapí ani po ich zapnutí. -#}
            {%- set hlasit = is_state('input_boolean.[[ P ]]_hlasit', 'on') -%}
            {%- for id_, s in [[ ns.stroje | y ]].items() -%}
            {%- set m = stroje.get(id_) or {} -%}
            {%- set koniec = m.koniec | default(0) -%}
            {%- set kluc = id_ ~ ' ' ~ koniec -%}
            {%- if koniec and not hlasit and kluc ~ ' dvere' not in bolo -%}
            {%- set ns.mlcky = dict(ns.mlcky, **{kluc: t, kluc ~ ' dvere': t}) -%}
            {%- elif koniec and hlasit and t - koniec < 172800 -%}
            {%- if kluc not in bolo -%}
            {%- set ns.k = dict(ns.k, **{kluc: t}) -%}
            {%- if m.po_vypadku -%}
            {%- set ns.vety = ns.vety + [s.nazov ~ ' už nepracuje, ale kus času som ju nevidela.'
                ~ ' Radšej ju [[ skontrolujte ]].'] -%}
            {%- elif t - koniec < 1800 -%}{%- set ns.spolu = ns.spolu + [s.nazov] -%}
            {%- else -%}
            [[ kedy("koniec") | trim | indent(12) ]]
            {%- set ns.vety = ns.vety + [s.nazov ~ ' skončila ' ~ kedy ~ '.'] -%}
            {%- endif -%}
            {%- elif s.dvere and kluc ~ ' dvere' not in bolo and not m.otvorena and t - koniec >= 3600 and t - bolo[kluc] >= 3000
                and is_state(s.dvere, 'off') and states[s.dvere].last_changed.timestamp() <= koniec + 60 -%}
[% if modul("prosba") %]
            {#- Bielizeň z práčky vyberie človek, o ktorého požiada modul Prosba. Celému domu sa to preto nehovorí. -#}
            {%- set ns.prosene = dict(ns.prosene, **{kluc ~ ' dvere': t}) -%}
            {%- set ns.prosby = ns.prosby + [{'vec': 'spotrebice ' ~ kluc ~ ' dvere', 'deti': true,
                'miesto': area_id(s.dvere) or area_id(s.snimac) or '', 'hotovo': {'entita': s.dvere, 'stav': ['on']},
                'co': {'pracka': 'vybrať bielizeň z práčky', 'susicka': 'vybrať bielizeň zo sušičky',
                    'umyvacka': 'vyložiť umývačku'}[id_], 'preco': s.nazov ~ ' je hotová a ešte ju nikto neotvoril.'}] -%}
[% else %]
            {%- set ns.k = dict(ns.k, **{kluc ~ ' dvere': t}) -%}
            {%- set ns.vety = ns.vety + [s.nazov ~ ' je hotová a ešte ju nikto neotvoril.'] -%}
[% endif %]
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
[% endif %]
[% if vysavac %]
            {%- for druh, veta in [('chyba', 'Vysávač sa zastavil a hlási poruchu, [[ pozrite ]] sa naň.'),
                ('kos', 'Vysávač má plný kôš.'), ('nerozbehol', 'Vysávač som poslala upratovať, ale nerozbehol sa.')]
                if v.get(druh) and t - v[druh] >= 60[% if modul("dohlad") %] and druh != 'kos'[% endif %] -%}
            {%- set kluc = 'vysavac ' ~ druh ~ ' ' ~ v[druh] -%}
            {%- if kluc in bolo -%}
            {%- elif is_state('input_boolean.[[ P ]]_vysavac_hlasit', 'on') -%}
[% if modul("prosba") %]
            {#- Plný kôš a poruchu rieši človek, o ktorého požiada modul Prosba. -#}
            {%- if druh in ['chyba', 'kos'] -%}
            {%- set ns.prosene = dict(ns.prosene, **{kluc: t}) -%}
            {%- set ns.prosby = ns.prosby + [{'vec': 'spotrebice ' ~ kluc, 'deti': druh == 'kos', 'miesto': area_id('[[ vysavac ]]') or '',
                'co': 'vyprázdniť kôš vysávača' if druh == 'kos' else 'pozrieť sa na vysávač',
                'preco': 'Vysávač má plný kôš.' if druh == 'kos' else 'Zastavil sa a hlási poruchu.',
                'hotovo': {'entita': [[ (kos or "") | y ]], 'stav': ['off']} if druh == 'kos'
                    else {'entita': '[[ vysavac ]]', 'stav': ['docked', 'cleaning', 'returning', 'idle']}}] -%}
            {%- else -%}
            {%- set ns.k = dict(ns.k, **{kluc: t}) -%}{%- set ns.vety = ns.vety + [veta] -%}
            {%- endif -%}
[% else %]
            {%- set ns.k = dict(ns.k, **{kluc: t}) -%}{%- set ns.vety = ns.vety + [veta] -%}
[% endif %]
            {%- else -%}{%- set ns.mlcky = dict(ns.mlcky, **{kluc: t}) -%}
            {%- endif -%}
            {%- endfor -%}
[% endif %]
            {%- set prva = [zoznam_slovom([ns.spolu[0]] + ns.spolu[1:] | map('lower') | list)
                ~ (' skončili.' if ns.spolu | length > 1 else ' skončila.')] if ns.spolu else [] -%}
            {{ {'k': ns.k, 'mlcky': ns.mlcky, 'text': (prva + ns.vety) | join(' '), 'prosby': ns.prosby,
                'prosene': ns.prosene} }}
          zaciatok: "{{ now().timestamp() }}"
      - if: "{{ sprava.mlcky | length > 0 }}"
        then:
          - event: redimo_domov_spotrebice
            event_data:
              povedane: "{{ sprava.mlcky }}"
[% if modul("prosba") %]
      # Vec pre modul Prosba v pevnom tvare (docs/MODULY.md, Prosba o pomoc). Za ohlásenú platí, až keď ju Prosba prijala. Pri
      # plnom rade ju neprijme a o minútu sa skúsi znova.
      - if: "{{ sprava.prosby | length > 0 }}"
        then:
          - repeat:
              for_each: "{{ sprava.prosby }}"
              sequence:
                - event: redimo_domov_prosba
                  event_data:
[% for pole in ["vec", "co", "miesto", "preco", "hotovo", "deti"] %]
                    [[ pole ]]: "{{ repeat.item.[[ pole ]] }}"
[% endfor %]
          - delay: 1
          - action: redimo_domov.prosby
            response_variable: prijem
            continue_on_error: true
          - event: redimo_domov_spotrebice
            event_data:
              povedane: >-
                {%- set a = prijem | default({}, true) -%}
                {%- set prijate = (a.get('rad') or {}) | list + (a.get('bolo') or {}) | list -%}
                {{ dict(sprava.prosene.items() | selectattr('0', 'in', prijate | map('regex_replace', '^spotrebice ', '') | list)) }}
[% endif %]
      - condition: template
        value_template: "{{ sprava.k | length > 0 }}"
[% if hovori %]
      - action: script.turn_on
        continue_on_error: true
        target:
          entity_id: script.redimo_domov_povedz
        data:
          variables:
            text: "{{ sprava.text }}"
      - wait_template: "{{ not is_state('script.redimo_domov_povedz', 'on') }}"
        timeout: 90
        continue_on_timeout: true
[% endif %]
      # Vetu, ktorú nebolo počuť, napíše povedz samo. Tu sa píše, keď dom nemá čím hovoriť alebo hlásenie skončilo chybou.
      - if: >-
          {%- set s = states['sensor.redimo_domov_povedane'] -%}
          {{ not (s is not none and s.last_changed.timestamp() >= zaciatok)
             and as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) < zaciatok }}
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_napis
            data:
              variables:
                text: "{{ sprava.text }}"
      # Vybavené je, až keď zaznelo alebo sa správa začala posielať. Inak sa o minútu skúsi znova.
      - condition: template
        value_template: >-
          {%- set s = states['sensor.redimo_domov_povedane'] -%}
          {{ s is not none and s.last_changed.timestamp() >= zaciatok
             or as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) >= zaciatok }}
      - event: redimo_domov_spotrebice
        event_data:
          povedane: "{{ sprava.k }}"

[% endif %]
intent_script:
  RedimoDomovSpotrebiceStav:
    action:
      - action: script.redimo_domov_spotrebice_stav
        data:
          ktory: "{{ ktory | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Teraz to neviem zistiť.' }}"
[% if vysavac %]
  RedimoDomovSpotrebiceVysavac:
    action:
      - action: script.redimo_domov_spotrebice_vysavac
        data:
          povel: "{{ povel }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Vysávač ma teraz neposlúcha.' }}"
  RedimoDomovSpotrebiceVysavacSam:
    action:
      - action: "input_boolean.turn_{{ 'on' if zapnut == 'ano' else 'off' }}"
        target:
          entity_id: input_boolean.redimo_domov_spotrebice_vysavac_sam
    speech:
      text: >-
        {%- from 'redimo_domov.jinja' import cas_slovom -%}
        {%- if zapnut != 'ano' -%}Dobre, sama vysávač posielať nebudem.
[% if vsetkych %]
        {%- else -%}Dobre, keď nikto nebude doma, pošlem vysávač raz za deň, najskôr
        {{- ' ' ~ cas_slovom(states('input_datetime.redimo_domov_spotrebice_vysavac_od'), 'o') }}.
[% else %]
        {%- else -%}Zapla som to, ale neviem o každom, či je doma. Kým to v profile nebude, vysávač sama nepošlem.
[% endif %]
        {%- endif -%}
  RedimoDomovSpotrebiceVysavacHlasit:
    action:
      - action: "input_boolean.turn_{{ 'on' if zapnut == 'ano' else 'off' }}"
        target:
          entity_id: input_boolean.redimo_domov_spotrebice_vysavac_hlasit
    speech:
      text: >-
        {{ 'Dobre, poviem, keď vysávač stojí alebo má plný kôš.' if zapnut == 'ano'
           else 'Dobre, na vysávač už upozorňovať nebudem. Prečo neupratal, poviem na otázku.' }}
[% endif %]
[% if ns.stroje %]
  RedimoDomovSpotrebiceHlasit:
    action:
      - action: "input_boolean.turn_{{ 'on' if zapnut == 'ano' else 'off' }}"
        target:
          entity_id: input_boolean.redimo_domov_spotrebice_hlasit
    speech:
      text: "{{ 'Dobre, poviem, keď spotrebič skončí.' if zapnut == 'ano' else 'Dobre, o konci prania už hovoriť nebudem.' }}"
[% endif %]
