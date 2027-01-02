[# Prosba o pomoc. Iné moduly pošlú udalosť redimo_domov_prosba, keď dom potrebuje ruky, a tento modul poprosí jedného človeka,
   ktorý je doma. Nebezpečenstvo sem nepatrí, to hlási dohľad hneď a všetkým.

   Udalosť redimo_domov_prosba má pevný tvar:
     vec      krátke označenie, ktoré sa nemení, kým trvá tá istá vec; tú istú vec dom prijme raz
     co       čo treba urobiť, neurčitkom: „vymeniť batériu v zariadení Okno“
     miesto   id miestnosti z profilu alebo oblasti Home Assistanta, aj prázdne
     preco    jedna veta: „Batéria je slabá.“
     hotovo   podľa čoho sa pozná, že je hotovo: {"entita": …, "stav": [stavy]} alebo {"entita": …, "nad": číslo}; prázdne, keď sa
              to overiť nedá
     deti     smie o to poprosiť aj dieťa, keď to rodič povolil

   Čo si modul pamätá v súkromnom úložisku (prežije reštart):
     rad      vec → čo, kde, prečo, odkedy (od), nie skôr než (po), koľkokrát odložená (neskor), kto už povedal, že nejde
              (skusene), a od kedy sa overuje snímačom (overit)
     teraz    prosba, na ktorú sa čaká: vec, komu, kedy, kluc
     dnes     kluc → o čo koho kedy poprosila a ako to dopadlo; dva dni
     bolo     vec → kedy sa skončila; týždeň, aby sa tá istá vec neozvala znova
     udrzba   vec → čo ostalo bez pomoci; správa dohľadu o údržbe to raz pripomenie; dva dni
     pauza    do kedy o nič neprosiť #]
[% set tyka = profil.asistentka.oslovovanie == "tykanie" %]
[% set P = "redimo_domov_prosba" %]
[% set telefony = roly("oznamenia.telefony") %]
[# Veci, ktoré denná kontrola dohľadu nájde sama a sama ich pripomenie. Ostatné, čo ostalo bez pomoci, zapíše prosba do údržby. #]
[% set OBNOVI = "^dohlad (bateria|ticho|tyzden|nikdy)[ ]" %]
[% set ns = namespace(izby={}, ludia=[], mena={}) %]
[% for m in profil.miestnosti if m.hlasenia and (m.satelit or m.reproduktor) %]
[% set _ = ns.izby.update({m.id: m.oblast_ha or ""}) %]
[% endfor %]
[# Hosťa dom o nič neprosí. Dieťa len o to, čo rodič povolil. #]
[% for o in profil.osoby if o.rola != "host" %]
[% set _ = ns.ludia.append({"id": o.id, "meno": o.oslovenie, "kde": o.pritomnost or "", "dieta": o.rola == "dieta"}) %]
[% set _ = ns.mena.update({o.id: o.oslovenie}) %]
[% endfor %]
[% set odpovedzte = "Odpovedz" if tyka else "Odpovedzte" %]
[% set povedzte = "Povedz" if tyka else "Povedzte" %]
[% set myslite = "myslíš" if tyka else "myslíte" %]
[# Stav pamäte: a, rad, teraz, dnes a t. #]
[% macro pamat() %]
{%- set a = prosby -%}
{%- set rad, teraz, dnes = a.get('rad') or {}, a.get('teraz') or {}, a.get('dnes') or {} -%}
{%- set t = now().timestamp() | int -%}
{%- set dostupne = [[ telefony | y ]] | reject('is_state', 'unavailable') | list -%}
[% endmacro %]
[# Kto sa pýta: id člena domácnosti podľa jeho účtu v Home Assistante (context.user_id). Hlasová jednotka účet nemá a hosť
   medzi členmi nie je, vtedy je id prázdne. Výsledok je ucet a ja.id. #]
[% macro ja() %]
{%- set ucet = context.user_id if context is defined and context.user_id else od_uctu | default(none) -%}
{%- set ja = namespace(id='') -%}
{%- for s in states.person if ucet and s.attributes.get('user_id') == ucet -%}
{%- for o in [[ ns.ludia | y ]] if o.kde and o.kde in [s.entity_id] + (s.attributes.get('device_trackers') or []) | list -%}
{%- set ja.id = o.id -%}
{%- endfor -%}
{%- endfor -%}
[% endmacro %]
[# Je vec h hotová podľa snímača? Výsledok je je. #]
[% macro hotove() %]
{%- set s = states[h.entita] if h.get('entita') else none -%}
{%- set je = s is not none and (s.state in (h.get('stav') or []) or h.get('nad') is number and s.state | float(-1) > h.nad) -%}
[% endmacro %]
[# Koho sa dá o vec pol poprosiť: k.z sú tí, ktorí sú doma, najprv dospelí; k.zostali sú všetci, kto
   ešte nepovedal, že to nejde, aj keď práve nie sú doma. #]
[% macro kto() %]
{%- set k = namespace(z=[], zostali=0) -%}
{%- set deti_smu = is_state('input_boolean.[[ P ]]_deti', 'on') and pol.get('deti') == true -%}
{%- for o in [[ ns.ludia | y ]] if o.id not in (pol.get('skusene') or []) and (not o.dieta or deti_smu) -%}
{%- set k.zostali = k.zostali + 1 -%}
{%- set st = states(o.kde) if o.kde else 'unknown' -%}
{%- if st in ['home', 'on'] -%}
{%- set k.z = k.z + [dict(o, tel=telefony_osob([o.id], dostupne).split(',') | select | list)] -%}
{%- endif -%}
{%- endfor -%}
{%- set k.z = k.z | sort(attribute='dieta') | list -%}
[% endmacro %]
[# Osobný snímač musí potvrdiť konkrétnu izbu aj čas merania. Pohyb ani poloha doma nestačia. #]
[% macro izba() %]
{%- set izby = [[ ns.izby | y ]] -%}
{%- set iz = state_attr(x.kde, 'redimo_domov_izba') -%}
{%- set meranie = state_attr(x.kde, 'redimo_domov_izba_cas') | float(0) -%}
{%- set iz = iz if iz is string and iz in izby and 0 <= t - meranie <= 90 else '' -%}
[% endmacro %]
[# Krátka veta pre človeka o, čo, kde a prečo. Výsledok je veta. #]
[% macro text() %]
{%- set miesto = kde(pol.get('miesto', '')) | string -%}
{%- set veta = o.meno ~ ', mám prosbu. ' ~ (miesto[:1] | upper ~ miesto[1:] ~ ' treba ' if miesto else 'Treba ') ~ pol.co ~ '.'
    ~ (' ' ~ pol.preco if pol.get('preco') else '') -%}
[% endmacro %]
# Modul prosba, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
  redimo_domov_prosba_deti:
    name: "Prosiť aj deti o drobnosti"
    icon: mdi:human-child

automation:
  - id: redimo_domov_prosba_prijmi
    alias: "Prosba: prijať, o čo treba poprosiť"
    description: >-
      Iný modul pošle udalosť redimo_domov_prosba. Tú istú vec prijme raz a do týždňa po jej konci znova nie. Udalosť zlého tvaru
      zahodí.
    mode: queued
    max: 20
    max_exceeded: silent
    triggers:
      - trigger: event
        event_type: redimo_domov_prosba
    trace: {stored_traces: 0}
    actions:
      - action: redimo_domov.prosby
        response_variable: prosby
      - variables:
          nova: >-
            {%- set d = trigger.event.data -%}
            {%- set rad, bolo = prosby.get('rad') or {}, prosby.get('bolo') or {} -%}
            {%- set vec, co, preco, miesto = d.get('vec'), d.get('co'), d.get('preco', ''), d.get('miesto', '') -%}
            {%- set h = d.get('hotovo') or {} -%}
            {%- set stav = h.get('stav') or [] if h is mapping else [] -%}
            {%- set tvar = vec is string and co is string and preco is string and miesto is string
                and 0 < vec | length <= 160 and 0 < co | trim | length <= 160 and preco | length <= 200 and miesto | length <= 80
                and h is mapping and (not h.get('entita') or h.entita is string and h.entita | length <= 160 and h.entita | regex_match('^[a-z_]+[.][a-z0-9_]+$'))
                and stav is sequence and stav is not string and stav is not mapping and stav | count <= 12
                and stav | select('string') | list | count == stav | count and stav | map('length') | max | default(0) <= 80 and (h.get('nad') is none or h.nad is number) -%}
            {%- if tvar and vec not in rad and vec not in bolo and rad | count < 20 -%}
            {{ {vec: {'co': co | trim | regex_replace('[.]+$', ''), 'miesto': miesto, 'preco': preco | trim,
                'hotovo': dict(entita=h.entita, stav=stav | map('string') | list, nad=h.get('nad')) if h.get('entita') else {},
                'deti': d.get('deti') == true, 'od': now().timestamp() | int, 'po': 0, 'neskor': 0, 'skusene': []}} }}
            {%- else -%}{{ {} }}{%- endif -%}
      - condition: template
        value_template: "{{ nova | count > 0 }}"
      - action: redimo_domov.prosby
        response_variable: zapis
        data:
          rad: "{{ nova }}"
          clenovia: [[ ns.ludia | map(attribute="kde") | select | list | y ]]

  - id: redimo_domov_prosba_pytaj
    alias: "Prosba: poprosiť človeka o pomoc"
    description: >-
      Najviac jedna prosba naraz a tri prosby za deň. Nie v noci, v tichom režime, keď všetci spia, počas filmu ani keď sa s domom
      práve hovorí. Hovorí iba v potvrdenej izbe adresáta alebo píše do jeho telefónu. Na odpoveď čaká dve hodiny
      a znova sa nepýta. Čo sa medzitým vybavilo samo, overí podľa snímača.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    conditions:
      # Kým odpoveď ešte čaká na snímač, nič sa nemení.
      - "{{ not is_state('script.[[ P ]]_odpoved', 'on') }}"
    trace: {stored_traces: 0}
    actions:
      - action: redimo_domov.prosby
        response_variable: prosby
      - variables:
          p: >-
            {%- from 'redimo_domov.jinja' import je_ticho, niekto_doma, niekto_hore, telefony_osob, kde, HOSTIA -%}
            [[ pamat() | trim | indent(12) ]]
            {%- set den = now().strftime('%Y-%m-%d') -%}
            {%- set z = namespace(rad=[], bolo=[], dnes=[], udrzba=[], teraz='', pytaj={}, prec=[]) -%}
            {#- Čo je už hotové, sa zabudne. Čo snímač ani po hodine nepotvrdil, alebo tri dni čaká, ide do dennej údržby. -#}
            {%- for vec, pol in rad.items() -%}
            {%- set h = pol.get('hotovo') or {} -%}
            [[ hotove() | trim | indent(12) ]]
            {%- set ide = teraz.get('vec') == vec -%}
            {%- if je -%}
            {%- set z.rad = z.rad + [(vec, none)] -%}{%- set z.bolo = z.bolo + [(vec, t)] -%}{%- set z.prec = z.prec + [vec] -%}
            {#- Kto ešte povie „hotovo“, tomu dom len poďakuje. -#}
            {%- if ide -%}{%- set z.teraz = dict(teraz, hotove=t) -%}{%- endif -%}
            {%- for kluc, d in dnes.items() if d.vec == vec and d.vysledok not in ['overene', 'hotovo', 'samo'] -%}
            {%- set z.dnes = z.dnes + [(kluc, dict(d, vysledok='overene' if d.vysledok == 'neoverene' else 'samo'))] -%}
            {%- endfor -%}
            {%- elif (pol.get('overit') and t - pol.overit >= 3600) or (pol.get('pokus') and t - pol.pokus >= 7200)
                or (not ide and t - pol.get('od', t) >= 259200) -%}
            {%- set z.rad = z.rad + [(vec, none)] -%}{%- set z.bolo = z.bolo + [(vec, t)] -%}{%- set z.prec = z.prec + [vec] -%}
            {%- if not vec | regex_match([[ OBNOVI | y ]]) -%}{%- set z.udrzba = z.udrzba + [(vec, {'co': pol.co, 'od': t})] -%}{%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {%- if teraz.get('hotove') and t - teraz.hotove >= 600 -%}{%- set z.teraz = {} -%}{%- endif -%}
            {#- Bez odpovede dve hodiny: znova sa nepýta a vec ostane v dennej údržbe. -#}
            {%- set cakam = teraz.get('vec', '') != '' and not teraz.get('hotove') and z.teraz == '' -%}
            {%- if cakam and (teraz.vec not in rad or t - teraz.get('kedy', 0) >= 7200) -%}
            {%- set z.teraz = {} -%}
            {%- if teraz.vec in rad -%}
            {%- set z.rad = z.rad + [(teraz.vec, none)] -%}{%- set z.bolo = z.bolo + [(teraz.vec, t)] -%}
            {%- set z.prec = z.prec + [teraz.vec] -%}
            {%- if not teraz.vec | regex_match([[ OBNOVI | y ]]) -%}
            {%- set z.udrzba = z.udrzba + [(teraz.vec, {'co': rad[teraz.vec].co, 'od': t})] -%}
            {%- endif -%}
            {%- endif -%}
            {%- if teraz.get('kluc') in dnes -%}
            {%- set z.dnes = z.dnes + [(teraz.kluc, dict(dnes[teraz.kluc], vysledok='bez_odpovede'))] -%}
            {%- endif -%}
            {%- endif -%}
            {%- set cakam = cakam and z.teraz == '' -%}
            {#- Film a rozhovor: zapnutý televízor, film v prehrávači a hlasová jednotka, ktorá práve počúva alebo hovorí. -#}
            {%- set f = namespace(ano=false) -%}
            {%- for s in states.media_player if s.attributes.get('device_class') == 'tv'
                and s.state not in ['off', 'standby', 'unavailable', 'unknown'] or s.state in ['playing', 'paused', 'buffering']
                and s.attributes.get('media_content_type') in ['movie', 'tvshow', 'video', 'episode'] -%}
            {%- set f.ano = true -%}
            {%- endfor -%}
            {%- for s in states.assist_satellite if s.state in ['listening', 'processing', 'responding']
                or (now() - s.last_changed).total_seconds() < 120 -%}
            {%- set f.ano = true -%}
            {%- endfor -%}
            {#- Tri oslovenia za deň, aj keď je to tá istá vec po odklade. Každé oslovenie má v dnes vlastný kľúč. -#}
            {%- set oslovene_dnes = dnes.values() | selectattr('den', 'eq', den) | list | count -%}
            {%- set smie = not cakam and not f.ano and t >= a.get('pauza', 0) | int(0) and je_ticho() != 'true'
                and niekto_doma() == 'true' and niekto_hore() == 'true' and not is_state('script.redimo_domov_povedz', 'on') -%}
            {%- for vec, pol in rad.items() | sort(attribute='1.od') -%}
            {%- if smie and not z.pytaj and vec not in z.prec and not pol.get('overit') and not pol.get('pokus') and pol.get('po', 0) <= t
                and oslovene_dnes < 3 -%}
            [[ kto() | trim | indent(12) ]]
            {%- if k.zostali == 0 -%}
            {#- Každý, koho sa dalo, povedal, že to nejde. -#}
            {%- set z.rad = z.rad + [(vec, none)] -%}{%- set z.bolo = z.bolo + [(vec, t)] -%}
            {%- if not vec | regex_match([[ OBNOVI | y ]]) -%}{%- set z.udrzba = z.udrzba + [(vec, {'co': pol.co, 'od': t})] -%}{%- endif -%}
            {%- elif k.z -%}
            {%- set dor = namespace(o={}, ako='', kam='', host=false) -%}
            {%- for e in HOSTIA if states(e) not in ['not_home', 'off'] -%}{%- set dor.host = true -%}{%- endfor -%}
[% if profil.osoby | selectattr("rola", "eq", "host") | rejectattr("pritomnost") | list %]
            {%- set dor.host = true -%}
[% endif %]
            {%- for x in k.z if dor.ako == '' -%}
            [[ izba() | trim | indent(12) ]]
            {%- set dor.o = x -%}{%- set dor.kam = '' if dor.host else iz -%}
            {%- set dor.ako = 'izba' if dor.kam else 'telefon' if x.tel else '' -%}
            {%- endfor -%}
            {%- if dor.ako -%}
            {%- set o = dor.o -%}
            [[ text() | trim | indent(12) ]]
            {%- set ako, kam = dor.ako, dor.kam -%}
            {%- set z.pytaj = {'vec': vec, 'komu': o.id, 'kde': o.kde, 'ako': ako, 'kam': kam, 'tel': o.tel, 'kedy': t, 'kluc': t ~ ' ' ~ vec, 'co': pol.co,
                'den': den, 'text': veta ~ ((' ' ~ [[ odpovedzte | y ]] ~ ' v aplikácii hotovo, neskôr alebo nejde to.') if ako == 'izba' else '')} -%}
            {%- endif -%}
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {{ {'rad': dict(z.rad), 'bolo': dict(z.bolo), 'dnes': dict(z.dnes), 'udrzba': dict(z.udrzba), 'teraz': z.teraz,
                'pytaj': z.pytaj} }}
      - if: "{{ p.rad | count + p.bolo | count + p.dnes | count + p.udrzba | count > 0 or p.teraz != '' }}"
        then:
          - action: redimo_domov.prosby
            response_variable: zapis
            data:
              rad: "{{ p.rad }}"
              bolo: "{{ p.bolo }}"
              dnes: "{{ p.dnes }}"
              udrzba: "{{ p.udrzba }}"
              teraz: "{{ p.teraz }}"
      - condition: template
        value_template: "{{ p.pytaj | count > 0 }}"
      # Aj keď sa stratí potvrdenie alebo dom medzitým reštartuje, tú istú prosbu neposielame každú minútu.
      - action: redimo_domov.prosby
        response_variable: zapis
        data:
          rad: "{{ {p.pytaj.vec: dict(prosby.rad[p.pytaj.vec], pokus=p.pytaj.kedy)} }}"
      # Pri hlasnom oslovení rozhoduje výsledok tohto hovoru. Pri telefóne musí sedieť značka aj adresát.
      - choose:
          - conditions: "{{ p.pytaj.ako == 'izba' }}"
            sequence:
              - action: script.redimo_domov_povedz
                data:
                  text: "{{ p.pytaj.text }}"
                  miestnost: "{{ p.pytaj.kam }}"
                  len_nahlas: true
                response_variable: hovor
              - if: "{{ hovor is not mapping or not hovor.get('povedane') }}"
                then:
                  - stop: "Prosba nezaznela, počká na údržbu."
          - conditions: "{{ p.pytaj.ako == 'telefon' }}"
            sequence:
              - action: script.redimo_domov_napis
                data:
                  text: "{{ p.pytaj.text }}"
                  osoby: "{{ [p.pytaj.komu] }}"
                  sukromne: true
                  cislo: "{{ p.pytaj.kedy }}"
                  tlacidla: >-
                    {{ [{'action': 'REDIMO_DOMOV_PROSBA_HOTOVO_' ~ p.pytaj.kedy, 'title': 'Hotovo'},
                        {'action': 'REDIMO_DOMOV_PROSBA_NESKOR_' ~ p.pytaj.kedy, 'title': 'Neskôr'},
                        {'action': 'REDIMO_DOMOV_PROSBA_NEJDE_' ~ p.pytaj.kedy, 'title': 'Nejde to'}] }}
              - wait_template: >-
                  {{ p.pytaj.tel | map('regex_replace', '^', p.pytaj.kedy ~ ' ')
                     | select('in', state_attr('sensor.redimo_domov_prijate', 'posledne') or []) | list | count > 0 }}
                timeout: 40
                continue_on_timeout: false
      - action: redimo_domov.prosby
        response_variable: zapis
        data:
          rad: "{{ {p.pytaj.vec: prosby.rad[p.pytaj.vec]} }}"
          teraz: "{{ {'vec': p.pytaj.vec, 'komu': p.pytaj.komu, 'kde': p.pytaj.kde, 'ako': p.pytaj.ako, 'kedy': p.pytaj.kedy, 'kluc': p.pytaj.kluc} }}"
          dnes: >-
            {{ {p.pytaj.kluc: {'vec': p.pytaj.vec, 'co': p.pytaj.co, 'komu': p.pytaj.komu, 'kde': p.pytaj.kde, 'kedy': p.pytaj.kedy,
                'den': p.pytaj.den, 'vysledok': 'caka'}} }}

  # Tlačidlo pod správou v telefóne. Odpoveď dostane späť len ten, koho dom prosil.
  - id: redimo_domov_prosba_tlacidlo
    alias: "Prosba: odpoveď tlačidlom"
    mode: queued
    max: 5
    max_exceeded: silent
    triggers:
      - trigger: event
        event_type: mobile_app_notification_action
    conditions:
      - "{{ (trigger.event.data.get('action') or '') is string and (trigger.event.data.get('action') or '').startswith('REDIMO_DOMOV_PROSBA_') }}"
    trace: {stored_traces: 0}
    actions:
      - action: redimo_domov.prosby
        response_variable: prosby
      - variables:
          casti: "{{ trigger.event.data.action.split('_') }}"
          komu: "{{ (prosby.get('teraz') or {}).get('komu', '') }}"
      - condition: template
        value_template: >-
          {{ casti | count == 5 and casti[3] in ['HOTOVO', 'NESKOR', 'NEJDE']
             and casti[4] == (prosby.get('teraz') or {}).get('kedy', '') | string and komu != '' }}
      - action: script.[[ P ]]_odpoved
        continue_on_error: true
        data:
          odpoved: "{{ casti[3] | lower }}"
          znacka: "{{ casti[4] }}"
          od_uctu: "{{ trigger.event.context.user_id if trigger.event.context is defined else '' }}"
        response_variable: vysledok
      - condition: template
        value_template: "{{ komu != '' and vysledok is defined and vysledok is mapping and vysledok.get('veta', '') != '' }}"
      - action: script.turn_on
        continue_on_error: true
        target:
          entity_id: script.redimo_domov_napis
        data:
          variables:
            text: "{{ vysledok.veta }}"
            osoby: "{{ [komu] }}"
            sukromne: true
            potichu: true

script:
  # Odpoveď na prosbu. Hlas aj tlačidlo idú sem, dom povie, čo sa naozaj stalo.
  redimo_domov_prosba_odpoved:
    alias: "Odpoveď na prosbu domu"
    icon: mdi:hand-heart
    mode: queued
    max: 5
    variables:
      chcem: "{{ odpoved | default('', true) | string | slugify }}"
      # Značka prosby príde len z tlačidla. Staré tlačidlo novú prosbu nevybaví.
      ktora: "{{ znacka | default('', true) | string }}"
    trace: {stored_traces: 0}
    sequence:
      - action: redimo_domov.prosby
        response_variable: prosby
      - variables:
          p: >-
            {%- from 'redimo_domov.jinja' import cas_slovom, telefony_osob -%}
            [[ pamat() | trim | indent(12) ]]
            [[ ja() | trim | indent(12) ]]
            {%- set vec = teraz.get('vec', '') -%}
            {%- set pol = rad.get(vec) or {} -%}
            {%- set kluc = teraz.get('kluc', '') -%}
            {%- set platna = ktora | string in ['', teraz.get('kedy', '') | string] -%}
            {%- set jeho = ja.id != '' and ja.id == teraz.get('komu') -%}
            {%- set z = namespace(stav='', veta='', iny=false) -%}
            {%- if not ja.id or (vec or a.get('caka')) and not jeho -%}
            {%- set z.veta = [[ ("Teraz od teba nič nepotrebujem." if tyka else "Teraz od vás nič nepotrebujem.") | y ]] if ucet
                else [[ (odpovedzte ~ " tlačidlom pod správou v telefóne.") | y ]] -%}
            {%- elif not platna -%}
            {%- set z.veta = 'Táto prosba už neplatí.' -%}
            {%- elif teraz.get('hotove') -%}
            {%- set z.stav = 'overene' -%}
            {%- set z.veta = 'Ďakujem, už to vidím.' if chcem == 'hotovo' else 'To už je hotové, ďakujem.' -%}
            {%- elif chcem == 'pauza' -%}
            {%- set z.stav = 'pauza' -%}
            {%- set z.veta = 'Dobre, do' ~ cas_slovom(now() + timedelta(hours=3), 'o')[1:] ~ ' nikoho o nič prosiť nebudem.' -%}
            {%- elif not vec or not pol -%}
            {%- set z.veta = 'Táto prosba už neplatí.' if ktora else 'Teraz nič nepotrebujem.' -%}
            {%- elif chcem == 'hotovo' -%}
            {%- set z.stav = 'hotovo' -%}
            {%- elif chcem == 'neskor' and pol.get('neskor', 0) < 2 -%}
            {%- set z.stav = 'neskor' -%}
            {%- set z.veta = 'Dobre, pripomeniem to ' ~ cas_slovom(now() + timedelta(hours=1), 'o') ~ '.' -%}
            {%- elif chcem in ['neskor', 'nejde'] -%}
            {%- set pol = dict(pol, skusene=(pol.get('skusene') or []) + [teraz.komu]) -%}
            [[ kto() | trim | indent(12) ]]
            {%- set z.stav = 'nejde' -%}{%- set z.iny = k.zostali > 0 -%}
            {%- set z.veta = 'Dobre, poprosím niekoho iného.' if z.iny else 'Dobre, nechám to na dennú údržbu.' -%}
            {%- else -%}
            {%- set z.veta = [[ ("Neviem, čo tým " ~ myslite ~ ". " ~ povedzte ~ " hotovo, neskôr alebo nejde to.") | y ]] -%}
            {%- endif -%}
            {{ {'stav': z.stav, 'iny': z.iny, 'veta': z.veta, 'kluc': kluc, 'cakaj': pol.get('hotovo') or {},
                'udrzba': not vec | regex_match([[ OBNOVI | y ]])} }}
      - if: "{{ p.stav == 'hotovo' and p.cakaj.get('entita', '') != '' }}"
        then:
          - wait_template: >-
              {%- set h = p.cakaj -%}
              [[ hotove() | trim | indent(14) ]]
              {{ je }}
            timeout: 15
            continue_on_timeout: true
      - variables:
          v: >-
            {%- if p.stav == 'hotovo' -%}
            {%- set h = p.cakaj -%}
            [[ hotove() | trim | indent(12) ]]
            {%- if h.get('entita') and not je -%}
            {{ dict(p, stav='neoverene', veta='Ďakujem. Snímač to zatiaľ neukazuje, ešte to sledujem.') }}
            {%- else -%}
            {{ dict(p, stav='overene' if je else 'hotovo', veta='Ďakujem, už to vidím.' if je else 'Ďakujem.') }}
            {%- endif -%}
            {%- else -%}{{ p }}{%- endif -%}
      - if: "{{ v.stav != '' }}"
        then:
          - action: redimo_domov.prosby
            response_variable: zapis
            data:
              kluc: "{{ v.kluc }}"
              vysledok: "{{ v.stav }}"
              iny: "{{ v.iny }}"
              udrzba_ak_nejde: "{{ v.udrzba }}"
      - variables:
          vysledok:
            veta: "{{ v.veta }}"
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_prosba_dnes:
    alias: "O čo dom dnes prosil"
    description: >-
      Vráti vetu, o čo dom dnes poprosil toho, kto sa pýta, a ako to dopadlo, a či teraz o nič neprosí. Prosby povie len členovi
      domácnosti, ktorého pozná podľa účtu v aplikácii. Nič nemení. Použi, keď sa na to človek pýta.
    icon: mdi:hand-heart
    mode: parallel
    max: 5
    trace: {stored_traces: 0}
    sequence:
      - action: redimo_domov.prosby
        response_variable: prosby
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import cas_slovom -%}
            [[ pamat() | trim | indent(12) ]]
            [[ ja() | trim | indent(12) ]]
            {%- set den = now().strftime('%Y-%m-%d') -%}
            {%- set mena = [[ ns.mena | y ]] -%}
            {%- set slovom = {'caka': 'čakám na odpoveď', 'neskor': 'odložené na neskôr', 'pauza': 'odložené',
                'nejde': 'nešlo to', 'bez_odpovede': 'bez odpovede', 'overene': 'je to hotové', 'hotovo': 'je to hotové',
                'neoverene': 'vraj hotové, snímač to zatiaľ neukazuje', 'samo': 'už je to v poriadku'} -%}
            {%- set z = namespace(vety=[], veci=[]) -%}
            {#- Pri každej veci len posledná prosba. Komu a o čo dom prosil, povie len tomu, koho prosil; hlasová jednotka účet
                nemá a hosť medzi členmi nie je. -#}
            {%- set dnesne = dnes.values() | selectattr('den', 'eq', den) | list -%}
            {%- for d in dnesne | selectattr('komu', 'eq', ja.id) | sort(attribute='kedy', reverse=true) -%}
            {%- if d.vec not in z.veci -%}
            {%- set z.veci = z.veci + [d.vec] -%}
            {%- set z.vety = [mena.get(d.komu, '') ~ ': ' ~ d.co ~ ', ' ~ slovom.get(d.vysledok, '')] + z.vety -%}
            {%- endif -%}
            {%- endfor -%}
            {%- set vety = ['Dnes som prosila o toto. ' ~ z.vety | join('. ') ~ '.'] if z.vety
                else ['Dnes som ' ~ [[ ("ťa" if tyka else "vás") | y ]] ~ ' o nič neprosila.'] if ja.id
                else ['O čo som dnes koho prosila, poviem každému len to jeho, keď sa ma spýta v aplikácii.'] -%}
            {%- set pauza = a.get('pauza', 0) | int(0) -%}
            {%- if pauza > t -%}
            {%- set vety = vety + ['Do' ~ cas_slovom(now() + timedelta(seconds=pauza - t), 'o')[1:] ~ ' o nič neprosím.'] -%}
            {%- endif -%}
            {{ {'veta': vety | join(' ')} }}
      - stop: "Hotovo."
        response_variable: vysledok

intent_script:
[% for zamer, odpoved in [("Hotovo", "hotovo"), ("Neskor", "neskor"), ("Nejde", "nejde"), ("Pauza", "pauza")] %]
  RedimoDomovProsba[[ zamer ]]:
    action:
      - action: script.[[ P ]]_odpoved
        data:
          odpoved: [[ odpoved ]]
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Odpoveď sa mi teraz nepodarilo zapísať.' }}"
[% endfor %]
  RedimoDomovProsbaDnes:
    action:
      - action: script.[[ P ]]_dnes
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Teraz to neviem zistiť.' }}"
