[# Je v dome niekto hore? Jediné miesto, ktoré o tom rozhoduje (docs/MODULY.md, Kým je niekto hore). Moduly stav len čítajú
   makrami niekto_hore(), upokojil_sa() a dom_spi(). Zariadenia sú z rolí profilu, svetlá, snímače pohybu, dvere a tlačidlá si
   nájde aj podľa miestností, preto pozná aj tie, ktoré pribudli dnes. Snímač na dvore ani zvonček sem nepatria, tie hovoria
   o tom, kto je vonku. #]
[% set ns = namespace(pohyb=[], spi=[]) %]
[% for m in profil.miestnosti %]
[% set jej = profil.roly_zoznam("svetla.pohyb_" ~ m.id) | list %]
[% set ns.pohyb = ns.pohyb + jej %]
[# Snímač prítomnosti v spálni hlási aj toho, kto tam spí. Hore je len ten, kto do nej práve vošiel. #]
[% if "spal" in m.id or "detsk" in m.id or "host" in m.id or "izba" in m.id and "obyv" not in m.id %]
[% set ns.spi = ns.spi + jej + [m.oblast_ha or ""] %]
[% endif %]
[% endfor %]
[% set pohyb = ns.pohyb | unique | list %]
[% set televizory = profil.roly_zoznam("tv.televizory") | list %]
[% set jednotky = profil.miestnosti | map(attribute="satelit") | select | list %]
[% set reproduktory = profil.miestnosti | map(attribute="reproduktor") | select | reject("in", televizory) | unique | list %]
[% set ludia = profil.osoby | map(attribute="pritomnost") | select | unique | list %]
# Je niekto hore? Vzniklo z profilu domácnosti, ručné zmeny sa prepíšu.
template:
  # Prežije reštart. Píše sa len pri zmene, nie každú minútu.
  - triggers:
      - trigger: event
        event_type: redimo_domov_bdenie
    sensor:
      - name: "Redimo Domov bdenie"
        unique_id: redimo_domov_bdenie
        icon: mdi:sleep-off
        # hore alebo pokoj
        state: "{{ trigger.event.data.stav }}"
        attributes:
          # v sekundách: posledné znamenie, posledné, ktoré nebolo len pohybom, naposledy v pokoji, dokedy platí „som hore“,
          # posledná „dobrú noc“ a kedy sa dom naposledy spýtal, či je ešte niekto hore
          naposledy: "{{ trigger.event.data.naposledy }}"
          isto: "{{ trigger.event.data.isto }}"
          pokoj: "{{ trigger.event.data.pokoj }}"
          drzi: "{{ trigger.event.data.drzi }}"
          dobru_noc: "{{ trigger.event.data.dobru_noc }}"
          opytane: "{{ trigger.event.data.opytane }}"
          # Čo svietilo naposledy. Bez toho sa nedá rozoznať vypínač od žiarovky, ktorá sa len vrátila na sieť.
          svietia: "{{ trigger.event.data.svietia }}"

automation:
  - id: redimo_domov_bdenie
    alias: "Redimo Domov: je niekto hore?"
    description: >-
      Podľa pohybu, vypínačov, televízora, hlasu a ďalších znamení vie, či je niekto hore. Kým je, moduly nič nezhasnú, nestíšia
      ani neuberú z tepla len podľa hodín.
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        id: minuta
        minutes: "/1"
      # Vety modulu hlas: co je „noc“ alebo „hore“.
      - trigger: event
        id: povel
        event_type: redimo_domov_bdenie_povel
      # Modul ráno a večer smie poslať len vlastnú udalosť.
      - trigger: event
        id: dobru_noc
        event_type: redimo_domov_rano_vecer_dobru_noc
      # Tlačidlo pod správou v telefóne, napríklad „Nechať svietiť“.
      - trigger: event
        id: tlacidlo
        event_type: mobile_app_notification_action
        event_data:
          action: REDIMO_BDENIE_HORE
[% if pohyb %]
      - trigger: state
        id: pohyb
        entity_id: [[ pohyb | y ]]
        from: "off"
        to: "on"
[% endif %]
      # Hneď, nie až o minútu, inak by sa už nedalo zistiť, kto svetlo prepol.
      - trigger: template
        id: svetlo
        value_template: >-
          {{ states.light | map(attribute='last_changed') | select('gt', now() - timedelta(seconds=5)) | list | length > 0 }}
[% if televizory %]
      - trigger: state
        id: televizor
        entity_id: [[ televizory | y ]]
        to: ["on", "playing", "paused", "idle", "off", "standby"]
      - trigger: state
        id: hlasitost
        entity_id: [[ televizory | y ]]
        attribute: volume_level
[% endif %]
[% if reproduktory %]
      - trigger: state
        id: hudba
        entity_id: [[ reproduktory | y ]]
        to: "playing"
[% endif %]
[% if jednotky %]
      - trigger: state
        id: hlas
        entity_id: [[ jednotky | y ]]
        to: ["listening", "processing"]
[% endif %]
[% if ludia %]
      - trigger: state
        id: prichod
        entity_id: [[ ludia | y ]]
        to: ["home", "on"]
[% endif %]
    variables:
      oblasti: [[ profil.miestnosti | map(attribute="oblast_ha") | select | list | y ]]
      spalne: [[ ns.spi | select | list | y ]]
      televizory: [[ televizory | y ]]
      ludia: [[ ludia | y ]]
      teraz: "{{ now().timestamp() | int }}"
      povel: >-
        {{ 'hore' if trigger.id == 'tlacidlo' else 'noc' if trigger.id == 'dobru_noc'
           else trigger.event.data.get('co', '') if trigger.id == 'povel' else '' }}
      stare: >-
        {%- set s = states['sensor.redimo_domov_bdenie'] -%}
        {%- set a = s.attributes if s is not none else {} -%}
        {{ {'stav': states('sensor.redimo_domov_bdenie'), 'naposledy': a.get('naposledy') | int(0),
            'isto': a.get('isto') | int(0), 'pokoj': a.get('pokoj') | int(0), 'drzi': a.get('drzi') | int(0),
            'dobru_noc': a.get('dobru_noc') | int(0), 'opytane': a.get('opytane') | int(0), 'svietia': a.get('svietia')} }}
      snimace: >-
        {%- set ns = namespace(z=[[ pohyb | y ]]) -%}
        {%- for s in states.binary_sensor if s.attributes.get('device_class') in ['motion', 'occupancy', 'presence']
            and s.entity_id not in ns.z and area_id(s.entity_id) in oblasti -%}
        {%- set ns.z = ns.z + [s.entity_id] -%}
        {%- endfor -%}
        {{ ns.z }}
      # Snímač, ktorý mlčí, človeka nevidí.
      mlcia: "{{ snimace | reject('has_value') | list }}"
      # Nedostupné svetlo si drží posledný stav, zmenou je až to, keď je potom iné.
      svietia: >-
        {%- from 'redimo_domov.jinja' import svetla_domu -%}
        {%- set ns = namespace(z=[]) -%}
        {%- for e in (svetla_domu().split(',') + (stare.svietia or [])) | select | unique
            if is_state(e, 'on') or (e in (stare.svietia or []) and states(e) in ['unavailable', 'unknown']) -%}
        {%- set ns.z = ns.z + [e] -%}
        {%- endfor -%}
        {{ ns.z }}
      # Prvých pár minút po štarte Home Assistanta je čerstvé všetko, zmena stavu vtedy o človeku nič nehovorí.
      bezi: "{{ states[this.entity_id] is none or (now() - states[this.entity_id].last_changed).total_seconds() > 150 }}"
      # Behy domu. Čo zmenil dom, to nesie ich číslo alebo pôvodcu. Vypínač na stene nemá nikoho a hlas či aplikácia nesú účet
      # alebo vlastné číslo.
      behy: "{{ (states.automation | list + states.script | list) | map(attribute='context.id') | list }}"
      prepol: >-
        {%- set ns = namespace(sam=false) -%}
        {%- if bezi and stare.svietia is not none -%}
        {%- for e in svietia | reject('in', stare.svietia) | list + stare.svietia | reject('in', svietia) | list
            if states[e] is not none -%}
        {%- set c = states[e].context -%}
        {%- set ns.sam = ns.sam or c.user_id is not none or (c.parent_id is none and c.id not in behy) -%}
        {%- endfor -%}
        {%- endif -%}
        {{ ns.sam }}
      # Spúšťač, za ktorým je človek. Zariadenie, ktoré sa len vrátilo na sieť, znamením nie je.
      clovek: >-
        {%- if trigger.id in ['pohyb', 'hlas'] -%}{{ true }}
        {#- Zariadenie, ktoré Home Assistant po štarte ešte len vytvára, predošlý stav nemá. -#}
        {%- elif trigger.id in ['televizor', 'hlasitost', 'hudba', 'prichod'] and trigger.from_state is not none
            and trigger.to_state is not none -%}
        {%- set zo, na, c = trigger.from_state, trigger.to_state, trigger.to_state.context -%}
        {%- set trvalo = (na.last_changed - zo.last_changed).total_seconds() -%}
        {%- set mrtve = zo.state in ['unavailable', 'unknown'] -%}
        {%- set sam = c.user_id is not none or (c.parent_id is none and c.id not in behy) -%}
        {%- if trigger.id == 'prichod' -%}{{ not mrtve }}
        {%- elif trigger.id == 'hlasitost' -%}
        {{ sam and not mrtve and na.state not in ['unavailable', 'unknown', 'off', 'standby'] }}
        {#- Ďalšia pesnička ani hlásenie domu nie je znamenie, na to je ticho pred nimi prikrátke. -#}
        {%- elif trigger.id == 'hudba' -%}
        {{ sam and not mrtve and zo.state != 'buffering' and trvalo >= 60 and not is_state('script.redimo_domov_povedz', 'on')
           and states.input_boolean | selectattr('state', 'eq', 'on') | map(attribute='entity_id')
               | select('match', 'input_boolean.redimo_domov_budik_zvoni_') | list | length == 0 }}
        {#- Niektorý televízor sa po vypnutí odpojí od siete. Krátky výpadok ešte nie je zapnutie. -#}
        {%- elif mrtve -%}{{ na.state not in ['off', 'standby'] and trvalo >= 300 }}
        {%- elif zo.state in ['off', 'standby'] or na.state in ['off', 'standby'] -%}{{ sam }}
        {%- else -%}{{ [zo.state, na.state] | sort == ['paused', 'playing'] }}
        {%- endif -%}
        {%- else -%}{{ false }}
        {%- endif -%}
      # Čo spúšťač nemá alebo trvá: raz za minútu.
      minuta: >-
        {%- set ns = namespace(kedy=0, pohyb=0) -%}
        {%- if trigger.id == 'minuta' -%}
        {#- Snímač, ktorý hlási pohyb celé hodiny, je zaseknutý. -#}
        {%- for e in snimace if is_state(e, 'on') and (now() - states[e].last_changed).total_seconds()
            < (75 if not is_state_attr(e, 'device_class', 'motion') and (e in spalne or area_id(e) in spalne) else 14400) -%}
        {%- set ns.pohyb = teraz -%}
        {%- endfor -%}
        {%- for s in states.binary_sensor if bezi and s.state == 'on' and (now() - s.last_changed).total_seconds() < 75
            and s.attributes.get('device_class') in ['door', 'garage_door', 'opening'] -%}
        {%- set ns.kedy = teraz -%}
        {%- endfor -%}
        {#- Tlačidlo má v stave čas stlačenia, ten sa reštartom nemení. -#}
        {%- for s in states.event if s.attributes.get('device_class') == 'button' and area_id(s.entity_id) in oblasti
            and 0 <= teraz - as_timestamp(s.state, 0) < 75 -%}
        {%- set ns.kedy = teraz -%}
        {%- endfor -%}
        {#- Kto drží telefón, je hore, aj keď leží. Telefón na nabíjačke obrazovku rozsvieti aj sám. -#}
        {%- for o in ludia if states(o) in ['home', 'on'] -%}
        {%- for t in [o] + (state_attr(o, 'device_trackers') or []) | list if device_id(t) -%}
        {%- set jeho = device_entities(device_id(t)) | select('match', 'binary_sensor[.]') | select('is_state', 'on') | list -%}
        {%- if jeho | select('search', '_(is_)?interactive$') | list and not jeho | select('search', '_is_charging$') | list -%}
        {%- set ns.kedy = teraz -%}
        {%- endif -%}
        {%- endfor -%}
        {%- endfor -%}
        {%- for z in (state_attr('sensor.redimo_domov_hudba_stav', 'prehravace') or {}).values() -%}
        {%- set ns.kedy = [ns.kedy, z.get('naposledy', 0) | int(0)] | max -%}
        {%- endfor -%}
        {%- endif -%}
        {{ {'isto': ns.kedy, 'pohyb': ns.pohyb} }}
      # Ako dlho po poslednom znamení ešte môže byť niekto hore, v minútach. Film trvá dlho a pri ňom sa nikto nehýbe. Keď
      # niektorý snímač mlčí, čaká sa ako v dome bez snímačov.
      vydrz: >-
        {%- set ns = namespace(m=45 if snimace and not mlcia else 120) -%}
        {%- for s in states.media_player if s.state not in ['off', 'standby', 'unavailable', 'unknown']
            and not is_hidden_entity(s.entity_id) -%}
        {%- if s.entity_id in televizory or s.attributes.get('device_class') == 'tv' -%}{%- set ns.m = 240 -%}
        {%- elif s.state in ['playing', 'buffering'] -%}{%- set ns.m = [ns.m, 90] | max -%}
        {%- endif -%}
        {%- endfor -%}
        {{ ns.m }}
      # Po dobrej noci sa ešte zhasína a ide do postele, tri minúty preto nič z toho neznamená, že je niekto hore.
      do_postele: "{{ povel != 'hore' and teraz - stare.dobru_noc < 180 }}"
      naposledy: >-
        {{ 0 if povel == 'noc' else stare.naposledy if do_postele else
           [stare.naposledy, minuta.isto, minuta.pohyb, teraz if clovek or prepol or povel == 'hore' else 0] | max }}
      isto: >-
        {{ 0 if povel == 'noc' else stare.isto if do_postele else
           [stare.isto, minuta.isto, teraz if prepol or povel == 'hore' or clovek and trigger.id != 'pohyb' else 0] | max }}
      drzi: "{{ 0 if povel == 'noc' else teraz + 10800 if povel == 'hore' else stare.drzi }}"
      # Kedy odišiel posledný, nula znamená, že doma niekto je alebo môže byť. Znamenia spred odchodu v prázdnom dome neplatia,
      # neskoršie áno: ostať tam mohol niekto, koho telefón dom nepozná.
      odisli: >-
        {%- from 'redimo_domov.jinja' import niekto_doma -%}
        {%- set ns = namespace(t=0) -%}
        {%- for o in ludia if niekto_doma() != 'true' and states[o] is not none -%}
        {%- set ns.t = [ns.t, states[o].last_changed.timestamp() | int] | max -%}
        {%- endfor -%}
        {{ ns.t }}
      # Pred snímačmi chodí aj mačka. Tri hodiny po začiatku noci preto samotný pohyb nestačí, treba k nemu aj iné znamenie.
      znamenia: >-
        {%- from 'redimo_domov.jinja' import zaciatok_noci -%}
        {%- set od = zaciatok_noci() -%}
        {%- set pohyb_staci = od == '' or teraz - [od | int(0), isto] | max < 10800 -%}
        {%- set znamenie = naposledy if pohyb_staci else isto -%}
        {{ (teraz < drzi and odisli == 0) or (znamenie > (odisli + 180 if odisli else 0) and teraz - znamenie < vydrz * 60) }}
      # Kde snímač mlčí, tam ani dlhý čas bez znamenia neznamená, že všetci spia. Cez deň dom počká. V noci sa raz spýta a
      # utíchne, až keď sa štvrť hodiny nikto neozve. Keď už v tú noc pokoj bol, nepýta sa, aby nikoho nezobudil.
      nevidi: >-
        {%- from 'redimo_domov.jinja' import zaciatok_noci -%}
        {{ mlcia | length > 0 and not znamenia and povel != 'noc' and odisli == 0 and stare.stav == 'hore'
           and stare.pokoj < zaciatok_noci() | int(teraz) }}
      # Kto má začiatok aj koniec noci rovnaký, noc nastavenú nemá a otázka mu môže prísť hocikedy.
      v_noci: >-
        {%- from 'redimo_domov.jinja' import je_noc -%}
        {{ je_noc() == 'true' or is_state('input_datetime.redimo_domov_noc_od', states('input_datetime.redimo_domov_noc_do')) }}
      pyta_sa: "{{ nevidi and v_noci and bezi and trigger.id == 'minuta' and teraz - stare.opytane >= 43200 }}"
      hore: "{{ znamenia or nevidi and not (v_noci and 900 <= teraz - stare.opytane < 43200) }}"
    conditions:
      # Znamenie, ktoré prišlo hneď po inom, sa nezapisuje, stačí na päť minút presne.
      - >-
        {{ povel != '' or stare.stav != ('hore' if hore else 'pokoj') or naposledy - stare.naposledy >= 300
           or isto - stare.isto >= 300 or svietia | sort != (stare.svietia or []) | sort or pyta_sa }}
    actions:
      - event: redimo_domov_bdenie
        event_data:
          stav: "{{ 'hore' if hore else 'pokoj' }}"
          naposledy: "{{ naposledy }}"
          isto: "{{ isto }}"
          # Kým bol pokoj, trval až doteraz. „Dobrú noc“ je pokoj, aj keď sa niekto ešte prejde do postele.
          pokoj: "{{ stare.pokoj if hore and stare.stav == 'hore' else teraz }}"
          drzi: "{{ drzi }}"
          dobru_noc: "{{ teraz if povel == 'noc' else stare.dobru_noc }}"
          opytane: "{{ teraz if pyta_sa else stare.opytane }}"
          svietia: "{{ svietia }}"
      - condition: template
        value_template: "{{ pyta_sa }}"
      - action: script.redimo_domov_napis
        data:
          text: >-
            {%- from 'redimo_domov.jinja' import kde, zoznam_slovom -%}
            {%- set ns = namespace(kde=[]) -%}
            {%- for izba in mlcia | map('area_id') | select | unique -%}{%- set ns.kde = ns.kde + [kde(izba)] -%}{%- endfor -%}
            Snímač pohybu{{ ' ' ~ zoznam_slovom(ns.kde) if ns.kde }} neodpovedá, preto neviem, či už všetci spia. Ak sa nikto
            neozve, o štvrť hodiny to budem brať tak, že áno. Keď ešte nespíte, povedzte „som hore“ alebo prepnite vypínač.
          tlacidla: [{action: REDIMO_BDENIE_HORE, title: "Som hore"}]

  # Modul svetlá povie len, ktoré svetlá myslí. Vetu aj tlačidlo skladá tento balík, aby ich nemohol podsunúť modul z iného domu.
  - id: redimo_domov_bdenie_otazka
    alias: "Redimo Domov: má ešte svietiť?"
    description: "Raz za noc sa spýta na svetlo v izbe, kde dom nevidí, či v nej niekto je. Odpovie sa tlačidlom pod správou."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: event
        event_type: redimo_domov_svetla_otazka
    variables:
      otazka: >-
        {%- from 'redimo_domov.jinja' import svetla_domu, kde, zoznam_slovom -%}
        {%- set svieti = (trigger.event.data.get('svetla') or []) | select('in', svetla_domu().split(',')) | list -%}
        {%- set ns = namespace(kde=[], vie=[]) -%}
        {%- for izba in [[ profil.miestnosti | map(attribute="id") | list | y ]] -%}
        {%- set tu = svetla_domu(izba).split(',') | select('in', svieti) | list -%}
        {%- if tu -%}{%- set ns.kde = ns.kde + [kde(izba)] -%}{%- set ns.vie = ns.vie + tu -%}{%- endif -%}
        {%- endfor -%}
        {%- set ine = svieti | reject('in', ns.vie) | map('state_attr', 'friendly_name') | select | list -%}
        {%- if svieti -%}
        Ešte svieti svetlo
        {{- ' ' ~ zoznam_slovom(ns.kde) if ns.kde }}{{ (' a ' if ns.kde else ': ') ~ zoznam_slovom(ine) if ine }}.
        Ak sa nikto neozve, o štvrť hodiny ho zhasnem. Keď ho chcete nechať, povedzte „nechaj svietiť“ alebo prepnite vypínač.
        {%- endif -%}
    conditions:
      - "{{ otazka != '' }}"
    actions:
      - action: script.redimo_domov_napis
        data:
          text: "{{ otazka }}"
          tlacidla: [{action: REDIMO_BDENIE_HORE, title: "Nechať svietiť"}]
