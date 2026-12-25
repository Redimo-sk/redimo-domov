[# Kamery. Roly: kamery.zoznam, kamery.osoba_<izba>, kamery.osoby, kamery.nehlasit, dvere.vchod, oznamenia.telefony.

   Čo si modul pamätá v sensor.redimo_domov_kamery (prežije reštart), časy sú v sekundách:
     sleduje    odkedy Home Assistant bez prestávky sleduje snímače osôb
     navstevy   snímač → posledné návštevy (príchod, odchod); odchod 0 znamená, že osoba tam ešte je
     dvere      kedy sa naposledy otvorili vchodové dvere
     hlasene    miesto → kedy sme naposledy písali o osobe
     vypadok    kamera → odkedy nedáva obraz a kedy sme o tom písali
     snimky     súbor → kedy snímka vznikla; 0 znamená, že je už prepísaná prázdnym obrázkom
     hotove     súbor → kedy sa snímka naozaj podarila #]
[% set kamery = roly("kamery.zoznam") | list %]
[% set vchod = roly("dvere.vchod") | list %]
[% set telefony = roly("oznamenia.telefony") | list %]
[% set ns = namespace(izby={}, oblasti={}, izba={}, dospeli={}, subory=[], hovori=false) %]
[% for m in profil.miestnosti %]
[% set _ = ns.izby.update({m.id: {"kde": m.kde, "oblast": m.oblast_ha or ""}}) %]
[% set _ = m.oblast_ha and ns.oblasti.update({m.oblast_ha: m.id}) %]
[% for s in roly("kamery.osoba_" ~ m.id) %]
[% set _ = ns.izba.update({s: m.id}) %]
[% endfor %]
[% set ns.hovori = ns.hovori or (m.hlasenia and (m.satelit or m.reproduktor)) | default(false, true) %]
[% endfor %]
[% set snimace = (ns.izba | list + roly("kamery.osoby") | list) | unique | list %]
[# Obraz z kamier smie podľa docs/CLENOVIA.md vidieť len vlastník a dospelý člen. Dieťa a hosť nie, ani keď oň sami požiadajú. #]
[% for o in profil.osoby if o.rola in ("vlastnik", "dospely") %]
[% set _ = ns.dospeli.update({o.id: o.pritomnost or ""}) %]
[% endfor %]
[% set vlastnici = profil.vlastnici() | map(attribute="id") | list %]
[% for k in kamery %]
[% set _ = ns.subory.extend([k.split(".")[1] ~ "_osoba.jpg", k.split(".")[1] ~ "_ziadost.jpg"]) %]
[% endfor %]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[% set pamat = "sensor.redimo_domov_kamery" %]
[# dom.kamery a dom.miesta: kamery a snímače osôb s miestom, menom a textom, v ktorom sa hľadá. Miesto snímača je izba z roly
   alebo z oblasti, inak kamera na tom istom prístroji či v tej istej oblasti. #]
[% macro mapa(aj_miesta=true) %]
{%- set dom = namespace(kamery=[], miesta=[], vyber=[]) -%}
{%- set izby = [[ ns.izby | y ]] -%}
{%- set oblasti = [[ ns.oblasti | y ]] -%}
{%- for e in [[ kamery | y ]] -%}
{%- set izba = oblasti.get(area_id(e), '') -%}
{%- set meno = state_attr(e, 'friendly_name') or e.split('.')[1] | replace('_', ' ') -%}
{%- set meno = meno | regex_replace('^kamera ', '', ignorecase=true) -%}
{%- set text = [izba, izby.get(izba, {}).get('kde', ''), area_name(e) or '', meno, e] | join(' ') | slugify -%}
{%- set dom.kamery = dom.kamery + [{'e': e, 'id': izba or e, 'meno': meno, 'text': text,
    'stroj': device_id(e) or '', 'oblast': area_id(e) or ''}] -%}
{%- endfor -%}
[% if snimace and aj_miesta %]
{%- for s in [[ snimace | y ]] -%}
{%- set izba = [[ ns.izba | y ]].get(s) or oblasti.get(area_id(s), '') -%}
{%- set oblast = izby.get(izba, {}).get('oblast') or area_id(s) or '-' -%}
{%- set k = (dom.kamery | selectattr('stroj', 'eq', device_id(s) or '-') | list
    + dom.kamery | selectattr('oblast', 'eq', oblast) | list
    + (dom.kamery if dom.kamery | length == 1 else [])) | first | default({}) -%}
{%- set meno = state_attr(s, 'friendly_name') or s.split('.')[1] | replace('_', ' ') -%}
{%- set kde = izby.get(izba, {}).get('kde') or ('na kamere ' ~ k.meno if k else 'pri snímači ' ~ meno) -%}
{%- set dom.miesta = dom.miesta + [{'s': s, 'id': izba or k.e | default(s), 'kde': kde, 'kamera': k.e | default(''),
    'text': [izba, kde, area_name(s) or '', meno, s, k.text | default('')] | join(' ') | slugify}] -%}
{%- endfor -%}
[% endif %]
[% endmacro %]
[# dom.vyber: čo zo zoznamu patrí miestu, ktoré povedal človek alebo AI. Bez miesta všetko. #]
[% macro vyber(zoznam) %]
{%- set z = miesto | default('', true) | string | slugify -%}
{%- set z = '' if z in ['vonku', 'von', 'dom', 'pri_dome', 'okolo_domu', 'vsade'] else z -%}
{%- set dom.vyber = [[ zoznam ]] | selectattr('id', 'eq', z) | list if z else [[ zoznam ]] -%}
{%- for x in ([[ zoznam ]] if not dom.vyber else []) -%}
{%- set je = namespace(ano=z in x.text) -%}
{%- for slova in (('bran', 'gate'), ('dver', 'vchod', 'vstup', 'door', 'entrance'), ('dvor', 'yard'), ('zahrad', 'garden'),
    ('garaz', 'garage')) if slova | select('in', z) | list and slova | select('in', x.text) | list -%}
{%- set je.ano = true -%}
{%- endfor -%}
{%- if je.ano -%}{%- set dom.vyber = dom.vyber + [x] -%}{%- endif -%}
{%- endfor -%}
[% endmacro %]
[# Skript snimka na pozadí a počká naň. Chyba kamery by inak zastavila aj správu, že je niekto vonku. V premennej cesta je potom
   hotová snímka alebo prázdny text. Vstupy sú výrazy pre Home Assistant. #]
[% macro odfot(kamera, subor) %]
- variables:
    subor: "{{ [[ subor | safe ]] }}"
    zaciatok: "{{ now().timestamp() | int }}"
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_kamery_snimka
  data:
    variables:
      kamera: "{{ [[ kamera | safe ]] }}"
      subor: "{{ subor }}"
- wait_template: >-
    {{ (state_attr('[[ pamat ]]', 'hotove') or {}).get(subor, 0) >= zaciatok
       or is_state('script.redimo_domov_kamery_snimka', 'off') }}
  timeout: 40
  continue_on_timeout: true
- variables:
    cesta: >-
      {{ '/media/local/redimo_domov/kamery/' ~ subor
         if (state_attr('[[ pamat ]]', 'hotove') or {}).get(subor, 0) >= zaciatok else '' }}
[% endmacro %]
[# Začala sa správa naozaj posielať? Skript, ktorý niekto premenoval alebo má priveľa behov, sa potichu nespustí. Premenná pred je
   čas tesne pred ňou. #]
[% macro odislo() %]
as_timestamp(state_attr('script.redimo_domov_napis', 'last_triggered'), 0) >= pred
[%- endmacro %]
[# O osobe na mieste p.id sa od začiatku tohto behu ešte nenapísalo. #]
[% macro nevybavene() %]
(state_attr('[[ pamat ]]', 'hlasene') or {}).get(p.id, 0) < zaciatok
[%- endmacro %]
# Modul kamery, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
[% if snimace and ns.hovori %]
input_boolean:
  redimo_domov_kamery_nahlas_noc:
    name: "Povedať o osobe vonku nahlas aj v noci"
    icon: mdi:account-voice

[% endif %]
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
      - name: "Redimo Domov kamery"
        unique_id: redimo_domov_kamery
        icon: mdi:cctv
        state: "{{ now().isoformat() }}"
        attributes:
          sleduje: "{{ trigger.event.data.get('sleduje') or this.attributes.get('sleduje') or now().timestamp() | int }}"
          dvere: "{{ trigger.event.data.get('dvere') or this.attributes.get('dvere') or 0 }}"
[% for cast in ["navstevy", "hlasene", "vypadok", "snimky", "hotove"] %]
          [[ cast ]]: "{{ dict(this.attributes.get('[[ cast ]]') or {}, **(trigger.event.data.get('[[ cast ]]') or {})) }}"
[% endfor %]
  # Home Assistant nevie súbor zmazať. Stará snímka sa preto prepíše týmto obrázkom, je na ňom len znak Home Assistanta.
  - image:
      - name: "Redimo Domov kamery prázdny obrázok"
        unique_id: redimo_domov_kamery_prazdny_obrazok
        url: [[ profil.url("ha", cesta="static/icons/favicon-192x192.png") | y ]]

script:
  # Jediné miesto, ktoré mení súbory so snímkami. Rad zaručí, že jeden súbor nemenia dva behy naraz. Chyba má beh zastaviť, preto
  # tu nie je continue_on_error a skript sa spúšťa na pozadí. Či sa snímka podarila, povie zápis hotove.
  redimo_domov_kamery_snimka:
    alias: "Kamery: urob alebo vymaž snímku"
    icon: mdi:camera
    mode: queued
    max: 30
    fields:
      subor:
        name: "Súbor"
        description: "Meno súboru v priečinku so snímkami. Bez neho skript nič neurobí."
        required: true
        selector: {text: }
      kamera:
        name: "Kamera"
        description: "Kamera, z ktorej má byť snímka. Bez nej sa súbor len prepíše prázdnym obrázkom."
        selector: {entity: {domain: camera}}
    sequence:
      - variables:
          odkial: "{{ kamera | default('', true) }}"
      # Nedostupnú kameru by Home Assistant potichu preskočil.
      - if: "{{ subor == '' or (odkial != '' and states(odkial) in ['unavailable', 'unknown']) }}"
        then:
          - stop: "Kamera nedáva obraz."
      - action: rest_command.redimo_domov_kamery_dostupnost
        response_variable: adresa
      - if: "{{ adresa.status != 200 or not has_value('image.redimo_domov_kamery_prazdny_obrazok') }}"
        then:
          - stop: "Prázdny obrázok sa nedá prečítať, v súbore by mohla ostať stará snímka."
      # Zapíše sa vopred, aby po výpadku neostala snímka, o ktorej dom nevie.
      - if: "{{ odkial != '' }}"
        then:
          - event: redimo_domov_kamery_zapis
            event_data:
              snimky: "{{ {subor: now().timestamp() | int} }}"
      # Kamera, ktorá obraz nedá, súbor nezmení a nič nepovie. Bez tohto kroku by sa poslala stará snímka ako nová.
      - action: image.snapshot
        target:
          entity_id: image.redimo_domov_kamery_prazdny_obrazok
        data:
          filename: "/media/redimo_domov/kamery/{{ subor }}"
      - if: "{{ odkial == '' }}"
        then:
          - event: redimo_domov_kamery_zapis
            event_data:
              snimky: "{{ {subor: 0} }}"
          - stop: "Snímka je prepísaná."
      - action: camera.snapshot
        target:
          entity_id: "{{ odkial }}"
        data:
          filename: "/media/redimo_domov/kamery/{{ subor }}"
      - event: redimo_domov_kamery_zapis
        event_data:
          hotove: "{{ {subor: now().timestamp() | int} }}"

  # Jediná vec, ktorú od tohto modulu dostane AI: hotová veta. Kamera, obraz ani iná služba v ňom byť nesmie.
  redimo_domov_vonku_kto:
    alias: "Kto bol vonku"
    description: >-
      Povie, či je teraz niekto vonku pri dome a kedy tam niekto bol naposledy za posledných dvadsaťštyri hodín. Kto to je, nevie.
      Vráti hotovú vetu.
    icon: mdi:account-question
    mode: parallel
    max: 5
    fields:
      miesto:
        name: "Miesto"
        description: "Miesto vonku, napríklad dvor alebo brána. Bez hodnoty sú to všetky miesta."
        example: "dvor"
        selector: {text: }
    sequence:
      - variables:
          vysledok:
            veta: >-
[% if snimace %]
              {%- from 'redimo_domov.jinja' import cas_slovom, zoznam_slovom -%}
              [[ mapa() | trim | indent(14) ]]
              [[ vyber("dom.miesta") | trim | indent(14) ]]
              {%- set teraz = now().timestamp() -%}
              {%- set navstevy = state_attr('[[ pamat ]]', 'navstevy') or {} -%}
              {%- set r = namespace(vidi=[], mlci=[], boli=[]) -%}
              {%- for m in dom.vyber -%}
              {%- set vidi = is_state(m.s, 'on') -%}
              {%- if vidi -%}{%- set r.vidi = r.vidi + [m.kde] -%}
              {%- elif states(m.s) in ['unavailable', 'unknown'] -%}
              {%- set r.mlci = r.mlci + [m.kde | replace('pri snímači ', '')] -%}
              {%- endif -%}
              {%- for od, koniec in navstevy.get(m.s, []) if not vidi and teraz - (koniec or od) < 86400 -%}
              {%- set r.boli = r.boli + [(koniec or od, m.kde)] -%}
              {%- endfor -%}
              {%- endfor -%}
              {%- macro kedy(cas) -%}
              {%- set d = as_local(as_datetime(cas)) -%}
              {{- 'dnes ' if d.date() == now().date() else 'včera ' -}}{{- cas_slovom(d, 'o', true) -}}
              {%- endmacro -%}
              {%- set sleduje = state_attr('[[ pamat ]]', 'sleduje') or teraz -%}
              {%- if not dom.vyber -%}Na tom mieste nemám snímač, ktorý rozpozná osobu.
              {%- else -%}
              {%- if r.vidi -%}Práve teraz vidím niekoho {{ zoznam_slovom(r.vidi | unique | list) }}.
              {%- elif r.mlci | length == dom.vyber | length -%}Teraz to neviem, snímače osôb mi neodpovedajú.
              {%- else -%}Teraz nikoho nevidím.
              {%- endif -%}
              {%- if r.vidi -%}
              {%- elif r.boli %} Naposledy {{ kedy((r.boli | max)[0]) }} {{ (r.boli | max)[1] }}.
              {%- elif teraz - sleduje < 86400 %} Sledovať som začala {{ kedy(sleduje) }}, odvtedy som nikoho nevidela.
              {%- else %} Ani za posledných dvadsaťštyri hodín som nikoho nevidela.
              {%- endif -%}
              {%- if 0 < r.mlci | length < dom.vyber | length -%}
              {{- ' Neodpovedá mi snímač ' if r.mlci | length == 1 else ' Neodpovedajú mi snímače ' -}}
              {{- zoznam_slovom(r.mlci | unique | list) }}.
              {%- endif -%}
              {%- endif -%}
[% else %]
              Neviem, nemám snímač, ktorý rozpozná osobu.
[% endif %]
      - stop: "Hotovo."
        response_variable: vysledok

automation:
[% if snimace %]
  # Kto kde bol. Z toho dom odpovedá a rozozná obyvateľa, ktorý práve vyšiel z domu.
  - id: redimo_domov_kamery_zaznam
    alias: "Kamery: záznam osôb"
    description: "Zapisuje, kedy snímače videli osobu a kedy sa otvorili vchodové dvere. Drží sa len posledný deň."
    mode: queued
    max: 50
    triggers:
      - trigger: state
        id: osoba
        entity_id: [[ snimace | y ]]
        to: ["on", "off"]
[% if vchod %]
      - trigger: state
        id: dvere
        entity_id: [[ vchod | y ]]
        from: "off"
        to: "on"
[% endif %]
      # Čo sa zmenilo počas štartu, to spúšťače nevidia, preto sa záznam porovná so skutočnosťou.
      - trigger: homeassistant
        id: start
        event: start
      - trigger: event
        id: nasadenie
        event_type: automation_reloaded
    actions:
      - event: redimo_domov_kamery_zapis
        event_data:
          # Kým Home Assistant nebežal, nevidel nič. Po štarte preto nesmie tvrdiť, že celý deň nikto nebol.
          sleduje: "{{ now().timestamp() | int if trigger.id == 'start' else 0 }}"
          dvere: "{{ now().timestamp() | int if trigger.id == 'dvere' else 0 }}"
          navstevy: >-
            {%- set teraz = now().timestamp() | int -%}
            {%- set stare = state_attr('[[ pamat ]]', 'navstevy') or {} -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for s in [[ snimace | y ]] -%}
            {%- set n = namespace(z=[]) -%}
            {%- for x in stare.get(s, []) if not x[1] or teraz - x[1] < 86400 -%}{%- set n.z = n.z + [x] -%}{%- endfor -%}
            {%- set od, koniec = n.z[-1] if n.z else (0, 1) -%}
            {%- if is_state(s, 'on') and koniec -%}
            {#- Snímač, ktorý na chvíľu preblikne, hovorí stále o tej istej návšteve. -#}
            {%- set n.z = n.z[:-1] + [ [od, 0] ] if teraz - koniec < 60 else n.z[-9:] + [ [teraz, 0] ] -%}
            {%- elif is_state(s, 'off') and not koniec -%}
            {%- set n.z = n.z[:-1] + [ [od, teraz] ] -%}
            {%- endif -%}
            {%- set ns.z = ns.z + [(s, n.z)] -%}
            {%- endfor -%}
            {{ dict(ns.z) }}

  - id: redimo_domov_kamery_osoba
    alias: "Kamery: osoba vonku"
    description: "Osobu, ktorá v noci alebo v prázdnom dome ostala vonku aspoň 10 sekúnd, napíše do telefónov aj so snímkou."
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
      - trigger: state
        id: osoba
        entity_id: [[ snimace | y ]]
        to: "on"
        for:
          seconds: 10
      - trigger: homeassistant
        id: start
        event: start
    actions:
      # Po štarte sa snímače a telefóny chvíľu pripájajú.
      - if: "{{ trigger.id == 'start' }}"
        then:
          - delay: 60
      - repeat:
          for_each: >-
            {%- set ns = namespace(z=[trigger.entity_id] if trigger.id == 'osoba' else []) -%}
            {%- for s in ([[ snimace | y ]] if trigger.id == 'start' else []) if is_state(s, 'on')
                and (now() - states[s].last_changed).total_seconds() >= 10 -%}
            {%- set ns.z = ns.z + [s] -%}
            {%- endfor -%}
            {{ ns.z }}
          sequence:
            # Počíta sa až tu. Beh z radu musí vidieť, čo zapísal ten pred ním, inak by to isté miesto ohlásili oba.
            - variables:
                p: >-
                  {%- from 'redimo_domov.jinja' import je_noc, niekto_doma, telefony_osob -%}
                  [[ mapa() | trim | indent(18) ]]
                  {%- set m = dom.miesta | selectattr('s', 'eq', repeat.item) | first -%}
                  {%- set teraz = now().timestamp() -%}
                  {%- set navsteva = ((state_attr('[[ pamat ]]', 'navstevy') or {}).get(m.s) or [ [teraz, 0] ]) | last -%}
                  {%- set hlasene = (state_attr('[[ pamat ]]', 'hlasene') or {}).get(m.id, 0) -%}
                  {%- set doma = niekto_doma() == 'true' and not is_state('input_boolean.redimo_domov_dovolenka', 'on')
[% if modul("odchod") %]
                      and not is_state('input_boolean.redimo_domov_odchod_prec', 'on')
[% endif %]
                      -%}
                  {%- set noc = je_noc() == 'true' -%}
                  {#- Dvere otvorené najviac dve minúty pred príchodom osoby alebo neskôr: je to niekto z domu, nie zlodej. -#}
                  {%- set domaci = (state_attr('[[ pamat ]]', 'dvere') or 0) > navsteva[0] - 120 -%}
                  {#- Keď obraz nemá kto dostať, snímka ani nevznikne. -#}
                  {%- set komu = telefony_osob([[ ns.dospeli | list | y ]], [[ telefony | y ]]) != '' -%}
                  {{ dict(m, doma=doma, noc=noc, komu=komu, hlas=(noc or not doma) and not domaci and teraz - hlasene >= 600) }}
            - if: "{{ p.hlas }}"
              then:
                [[ odfot("p.kamera", "p.kamera.split('.')[1] ~ '_osoba.jpg' if p.kamera and p.komu else ''")
                   | trim | indent(16) ]]
                - variables:
                    sprava: "Vidím niekoho {{ p.kde }}.{{ '' if p.doma else ' Doma nikto nie je.' }}"
[% if ns.hovori %]
                # Tichý režim má prednosť, naliehavé hlásenie by ho prebilo. Ide pred správou, aby ho jej chyba nezobrala.
                - if: >-
                    {{ p.noc and p.doma and is_state('input_boolean.redimo_domov_kamery_nahlas_noc', 'on')
                       and not is_state('input_boolean.redimo_domov_ticho', 'on') }}
                  then:
                    - action: script.turn_on
                      target:
                        entity_id: script.redimo_domov_povedz
                      data:
                        variables:
                          text: "{{ sprava }}"
                          miestnost: dom
                          naliehave: true
[% endif %]
                # Správu, ktorá sa nezačala posielať, skúša o minútu znova, najviac päťkrát. Zapíše sa až tá, čo odišla.
                - repeat:
                    count: 5
                    sequence:
                      - condition: template
                        value_template: "{{ [[ nevybavene() ]] }}"
                      - variables:
                          pred: "{{ now().timestamp() }}"
                      - action: script.turn_on
                        continue_on_error: true
                        target:
                          entity_id: script.redimo_domov_napis
                        data:
                          variables:
                            text: >-
                              {{ sprava }}
                              {{- '' if cesta or not p.kamera else ' Kamera obraz nedala.' if p.komu
                                  else ' Obraz nemám komu poslať.' }}
                            obrazok: "{{ cesta }}"
                            osoby: [[ ns.dospeli | list | y ]]
                      - if: "{{ [[ odislo() ]] }}"
                        then:
                          - event: redimo_domov_kamery_zapis
                            event_data:
                              hlasene: "{{ {p.id: now().timestamp() | int} }}"
                      - wait_template: "{{ not [[ nevybavene() ]] }}"
                        timeout: 60
                        continue_on_timeout: true

[% endif %]
  # Snímka, o ktorú niekto požiadal vetou. Veta kameru sama neovláda, len pošle žiadosť. Obraz ide len ľuďom v žiadosti.
  - id: redimo_domov_kamery_ziadost
    alias: "Kamery: snímka na požiadanie"
    description: "Urobí snímku a pošle ju do telefónu toho, kto o ňu požiadal, inak správcom."
    mode: queued
    max: 5
    triggers:
      - trigger: event
        event_type: redimo_domov_kamery_ziadost
    # Udalosť vie poslať aj aplikácia v ktoromkoľvek telefóne, preto sa kamera aj právo vidieť obraz overia znova tu.
    conditions:
      - condition: template
        value_template: >-
          {{ trigger.event.data.kamera in [[ kamery | y ]] }}
    actions:
      [[ odfot("trigger.event.data.kamera", "trigger.event.data.kamera.split('.')[1] ~ '_ziadost.jpg'") | trim | indent(6) ]]
      - action: script.redimo_domov_napis
        data:
          text: >-
            {{ 'Kamera ' ~ trigger.event.data.meno ~ '. Ak je na obrázku len znak Home Assistanta, kamera obraz nedala.'
               if cesta else 'Kamera ' ~ trigger.event.data.meno ~ ' mi obraz nedala, snímku nemám.' }}
          obrazok: "{{ cesta }}"
          osoby: >-
            {{ trigger.event.data.osoby | select('in', [[ ns.dospeli | list | y ]]) | list }}
          sukromne: true

  - id: redimo_domov_kamery_vypadok
    alias: "Kamery: výpadok"
    description: "Raz napíše o kamere, ktorá viac než hodinu nedáva obraz."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/10"
    actions:
      - variables:
          p: >-
            [[ mapa(false) | trim | indent(12) ]]
            {%- set teraz = now().timestamp() | int -%}
            {%- set v = namespace(zmeny=[], mena=[]) -%}
            {%- for k in dom.kamery if k.e not in [[ roly("kamery.nehlasit") | y ]] -%}
            {%- set z = (state_attr('[[ pamat ]]', 'vypadok') or {}).get(k.e) or {'od': 0, 'pisane': 0} -%}
            {%- set nejde = states(k.e) in ['unavailable', 'unknown'] -%}
            {%- if nejde and not z.od -%}{%- set v.zmeny = v.zmeny + [(k.e, {'od': teraz, 'pisane': z.pisane})] -%}
            {%- elif z.od and not nejde -%}{%- set v.zmeny = v.zmeny + [(k.e, {'od': 0, 'pisane': z.pisane})] -%}
            {#- O kamere, ktorá vypadáva stále dokola, stačí jedna správa denne. -#}
            {%- elif nejde and teraz - z.od >= 3600 and z.pisane < z.od and teraz - z.pisane >= 86400 -%}
            {%- set v.zmeny = v.zmeny + [(k.e, {'od': z.od, 'pisane': teraz})] -%}
            {%- set v.mena = v.mena + [k.meno] -%}
            {%- endif -%}
            {%- endfor -%}
            {{ {'zmeny': dict(v.zmeny), 'mena': v.mena} }}
      - condition: template
        value_template: "{{ p.zmeny | length > 0 }}"
      - variables:
          pred: "{{ now().timestamp() }}"
      - if: "{{ p.mena | length > 0 }}"
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_napis
            data:
              variables:
                text: >-
                  {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
                  {{ ('Kamera ' ~ p.mena[0] ~ ' už viac než hodinu nedáva obraz.') if p.mena | length == 1
                     else 'Kamery ' ~ zoznam_slovom(p.mena) ~ ' už viac než hodinu nedávajú obraz.' }}
      # Správa, ktorá neodišla, sa o desať minút skúsi znova.
      - condition: template
        value_template: "{{ not p.mena or [[ odislo() ]] }}"
      - event: redimo_domov_kamery_zapis
        event_data:
          vypadok: "{{ p.zmeny }}"

  - id: redimo_domov_kamery_upratanie
    alias: "Kamery: mazanie snímok"
    description: "Snímky staršie než 23 hodín prepíše prázdnym obrázkom, aby žiadna neostala dlhšie než deň."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/30"
      - trigger: homeassistant
        event: start
    actions:
      - repeat:
          # O súbore bez záznamu nevieme, aký je starý, napríklad keď bol modul vypnutý. Preto sa prepíše tiež.
          for_each: >-
            {%- set snimky = state_attr('[[ pamat ]]', 'snimky') or {} -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for s in ([[ ns.subory | y ]] + snimky | list) | unique -%}
            {%- set cas = snimky.get(s, 1) -%}
            {%- if cas and now().timestamp() - cas > 82800 -%}{%- set ns.z = ns.z + [s] -%}{%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
          sequence:
            # Súbor, ktorý sa prepísať nedá, nenechá starú snímku v ostatných.
            [[ odfot("''", "repeat.item") | trim | indent(12) ]]

intent_script:
  RedimoDomovKameryKto:
    action:
      - action: script.redimo_domov_vonku_kto
        data:
          miesto: "{{ miesto | default('', true) }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Teraz to neviem zistiť.' }}"
  RedimoDomovKameryPosli:
    action:
      - variables:
          p: >-
            {%- from 'redimo_domov.jinja' import telefony_osob, zoznam_slovom -%}
            [[ mapa(false) | trim | indent(12) ]]
            [[ vyber("dom.kamery") | trim | indent(12) ]]
            {%- set n = namespace(k={}, kto=[], ide=false) -%}
            {%- for k in dom.vyber if states(k.e) not in ['unavailable', 'unknown'] and not n.k -%}
            {%- set n.k = k -%}
            {%- endfor -%}
            {#- Kto sa pýta, vie Home Assistant len z aplikácie, v ktorej je človek prihlásený. Hlasová jednotka to nevie. -#}
            {%- set ucet = context.user_id if context is defined else none -%}
            {%- set telefony = [[ telefony | y ]] | reject('is_state', 'unavailable') | list -%}
            {%- for o in states.person if ucet and o.attributes.get('user_id') == ucet -%}
            {%- set jeho = [o.entity_id] + (o.attributes.get('device_trackers') or []) | list -%}
            {%- for id_, e in [[ ns.dospeli | y ]].items() if e and e in jeho and telefony_osob([id_], telefony) -%}
            {%- set n.kto = n.kto + [id_] -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- set osoby = n.kto or [[ vlastnici | y ]] -%}
            {%- set mam = ('Mám kameru ' if dom.kamery | length == 1 else 'Mám kamery ')
                ~ zoznam_slovom(dom.kamery | map(attribute='meno') | list) ~ '.' -%}
            {%- if not dom.vyber -%}{%- set veta = 'Takú kameru nemám. ' ~ mam -%}
            {%- elif not z and dom.kamery | length > 1 -%}
            {%- set veta = [[ ("Povedzte, z ktorej kamery." if vykanie else "Povedz, z ktorej kamery.") | y ]] ~ ' ' ~ mam -%}
            {%- elif not n.k -%}{%- set veta = 'Kamera ' ~ dom.vyber[0].meno ~ ' teraz nedáva obraz.' -%}
            {%- elif not telefony_osob(osoby, telefony) -%}
            {%- set veta = 'Obraz smiem poslať len do telefónu správcu domácnosti a ten nepoznám.' -%}
            {%- else -%}
            {%- set n.ide = true -%}
            {%- set komu = [[ ("do vášho telefónu." if vykanie else "do tvojho telefónu.") | y ]] if n.kto
                else [[ ("správcom domácnosti." if vlastnici | length > 1 else "správcovi domácnosti.") | y ]] -%}
            {%- set veta = 'Obraz z kamery ' ~ n.k.meno ~ ' posielam ' ~ komu -%}
            {%- endif -%}
            {{ {'veta': veta, 'kamera': n.k.e if n.ide else '', 'meno': n.k.meno if n.ide else '', 'osoby': osoby} }}
      - if: "{{ p.kamera != '' }}"
        then:
          - event: redimo_domov_kamery_ziadost
            event_data:
              kamera: "{{ p.kamera }}"
              meno: "{{ p.meno }}"
              osoby: "{{ p.osoby }}"
      - stop: "Hotovo."
        response_variable: p
    speech:
      text: "{{ action_response.veta if action_response else 'Teraz to neviem urobiť.' }}"
