[% set pred = rola("pocasie.domov") or "" %]
[% set volby = profil.udaje("pocasie") %]
[% set sn = namespace(t=[]) %]
[% for e in roly("pocasie.teplota") if e.startswith("sensor.") %]
[% set _ = sn.t.append(e) %]
[% endfor %]
[% set teplomery = sn.t %]
input_boolean:
  redimo_domov_pocasie_vonku:
    name: "Čidlo meteostanice je vonku"
    icon: mdi:weather-partly-cloudy

template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_pocasie_zapis
    sensor:
      - name: "Redimo Domov počasie"
        unique_id: redimo_domov_pocasie
        state: "{{ now().isoformat() }}"
        attributes:
[% for k in ["dnes", "vcera", "noc", "hodiny", "spravy", "stanica", "odchylka", "ticho", "cas"] %]
          [[ k ]]: "{{ trigger.event.data.rozbor.[[ k ]] }}"
[% endfor %]

automation:
  - id: redimo_domov_pocasie_kontrola
    alias: "Počasie: merania a výstrahy"
    mode: single
    triggers:
      - trigger: time_pattern
        minutes: "/5"
    actions:
[% if pred %]
      - action: weather.get_forecasts
        continue_on_error: true
        target:
          entity_id: [[ pred ]]
        data:
          type: hourly
        response_variable: predpoved
      - variables:
          hodinova: >-
            {%- set p = predpoved if predpoved is defined and predpoved is mapping else {} -%}
            {%- set z = p.get('[[ pred ]]') -%}
            {{ z.forecast[:48] if z is mapping and z.get('forecast') is sequence else [] }}
      - action: weather.get_forecasts
        continue_on_error: true
        target:
          entity_id: [[ pred ]]
        data:
          type: daily
        response_variable: denne
[% endif %]
      - variables:
          rozbor: >-
            {%- from 'redimo_domov.jinja' import meranie, vonkajsia_teplota -%}
            {%- set teraz = now().timestamp() | int -%}
            {%- set den = now().date() | string -%}
            {%- set vcera = (now().date() - timedelta(days=1)) | string -%}
            {%- set s = states['sensor.redimo_domov_pocasie'] -%}
            {%- set b = s.attributes if s is not none else {} -%}
            {%- set stare = b.get('dnes') or {} -%}
            {%- set predosle = stare if stare.get('den') == vcera else b.get('vcera') or {} -%}
            {%- set d = stare if stare.get('den') == den else {} -%}
            {%- set medzera = teraz - b.get('cas', 0) > 1800 -%}
            {%- if medzera and stare.get('den') == vcera -%}
            {%- set predosle = dict(stare, zrazky_chyba=true, vietor_chyba=true, naraz_chyba=true) -%}
            {%- endif -%}
            {%- set von = vonkajsia_teplota() | from_json -%}
            {%- set potvrdene = is_state('input_boolean.redimo_domov_pocasie_vonku', 'on') -%}
            {%- set rozdiel = (von.merana - von.pred) | abs if von.merana is not none and von.pred is not none else none -%}
            {%- set ok = potvrdene and (rozdiel is none or rozdiel <= 12) -%}
            {%- set odchylka = (b.get('odchylka') or teraz) if rozdiel is not none and rozdiel > 12 else 0 -%}
            {%- set ticho = (b.get('ticho') or teraz - (von.vek or 0)) if potvrdene and von.merana is none and [[ teplomery | y ]] else 0 -%}
            {%- set m = namespace(h={}, dnes={'den': den}, noc={}, hodiny=[], vety=[], spravy=b.get('spravy') or {},
                narazy=[], minima=[], mokro=false, dvere=false, mm=0) -%}
            {%- set m.h = {'teplota': von.merana if ok and von.doma else none} -%}
[% for k, dolna, horna in [("vietor",0,300), ("naraz",0,400), ("zrazky",0,1500), ("tlak",500,1100), ("vlhkost",0,100), ("uv",0,30), ("bateria",0,100)] %]
            {%- set m.h = dict(m.h, [[ k ]]=meranie('[[ rola("pocasie." ~ k) or "" ]]', [[ dolna ]], [[ horna ]], [[ 86400 if k == "bateria" else 1800 ]]) | float(none) if ok else none) -%}
[% endfor %]
            {%- set z = states['[[ rola("pocasie.zrazky") or "" ]]'] if m.h.zrazky is not none else none -%}
            {%- if z is not none and (z.last_reported | default(z.last_updated)).timestamp() < today_at('00:00').timestamp() -%}
            {%- set m.h = dict(m.h, zrazky=none) -%}
            {%- endif -%}
            {#- Zrážkomer hlási dnešný úhrn. Opakované odčítanie tej istej hodnoty nepridá ďalší dážď. -#}
            {%- for k in ['zrazky','vietor','naraz'] -%}
            {%- set x = m.h[k] -%}
            {%- set hodnoty = [d.get(k), x] | reject('none') | list -%}
            {%- set chyba = medzera or x is none or d.get(k ~ '_chyba', not d and now().hour > 0)
                or (k == 'zrazky' and x is not none and d.get(k) is not none and x < d[k]) -%}
            {%- set m.dnes = dict(m.dnes, **{k: hodnoty | max if hodnoty else none, k ~ '_chyba': chyba}) -%}
            {%- endfor -%}
            {%- set den_noci = den if now().hour < 20 else (now().date() + timedelta(days=1)) | string -%}
            {%- set noc = b.get('noc') or {} -%}
            {%- if medzera and now().hour >= 7 and noc.get('den') == den and b.get('cas',0) < today_at('06:30').timestamp() -%}
            {%- set noc = dict(noc, chyba=true) -%}
            {%- endif -%}
            {%- if now().hour >= 20 or now().hour < 7 -%}
            {%- set n = noc if noc.get('den') == den_noci else {} -%}
            {%- set hodnoty = [n.get('t'), m.h.teplota] | reject('none') | list -%}
            {%- set noc = {'den': den_noci, 't': hodnoty | min if hodnoty else none,
                'chyba': medzera or m.h.teplota is none or n.get('chyba', now().hour != 20 or now().minute > 5),
                'minimum': ([n.get('minimum'), von.merana if von.overena else von.pred] | reject('none') | list | min | default(none))} -%}
            {%- endif -%}
            {%- set pred = '[[ pred ]]' -%}
            {%- set naraz = meranie(pred, 0, 400, 7200, 'wind_gust_speed') | float(none) -%}
            {%- set m.narazy = [naraz, m.h.naraz if von.overena else none] | reject('none') | list -%}
            {%- set hodinove = hodinova | default([]) -%}
            {%- set zdroj = denne.get(pred) if denne is defined and denne is mapping else none -%}
            {%- set dni = zdroj.forecast[:8] if zdroj is mapping and zdroj.get('forecast') is sequence else [] -%}
            {%- set zajtra = (now().date() + timedelta(days=1)) | string -%}
            {%- for f in (hodinove or dni)[:48] if f is mapping -%}
            {%- set cas = as_datetime(f.get('datetime') or '', none) -%}
            {%- if cas is not none -%}
            {%- set cas = as_local(cas) -%}
            {%- set datum = cas.date() | string -%}
            {%- set o = cas.timestamp() - teraz -%}
            {%- set g = f.get('wind_gust_speed') | float(-1) -%}
            {%- if 0 <= g <= 400 and (0 <= o < 21600 if hodinove else datum == den) -%}
            {%- set m.narazy = m.narazy + [g] -%}
            {%- endif -%}
            {%- set t = f.get('temperature' if hodinove else 'templow') | float(-100) -%}
            {%- if -60 <= t <= 60 and ((datum == den and cas.hour >= 20 or datum == zajtra and cas.hour < 7)
                if hodinove else datum == zajtra) -%}{%- set m.minima = m.minima + [t] -%}{%- endif -%}
            {%- if hodinove and -3600 < o <= 0 -%}
            {%- set m.mm = [0, [f.get('precipitation') | float(0), 300] | min] | max -%}
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {#- Posledných 24 hodín. V každej hodine ostáva len prírastok meradla a samostatný odhad. -#}
            {%- set hod = teraz // 3600 -%}
            {%- set hodiny = (b.get('hodiny') or [])[-24:] -%}
            {%- set predtym = hodiny[-1] if hodiny and hodiny[-1].h == hod else {} -%}
            {%- set mm = m.h.zrazky -%}
            {%- set prirastok = mm - (d.get('zrazky') or 0) if von.overena and mm is not none else 0 -%}
            {%- set m.hodiny = (hodiny | selectattr('h','gt',hod-24) | selectattr('h','lt',hod) | list)
                + [{'h': hod, 'mm': predtym.get('mm',0) + [prirastok,0] | max, 'odhad': [m.mm,predtym.get('odhad',0)] | max}] -%}
            {%- set zrazky = m.hodiny | sum(attribute='mm' if von.overena and mm is not none else 'odhad') -%}
            {%- for e in [[ (roly("pocasie.dazd") + roly("pocasie.domov")) | unique | list | y ]] if states[e] is not none
                and teraz - (states[e].last_reported | default(states[e].last_updated)).timestamp() <= 1800 -%}
            {%- set m.mokro = m.mokro or (is_state(e,'on') and (von.overena or not [[ teplomery | y ]]))
                or states(e) in ['rainy','pouring','lightning-rainy','snowy-rainy'] -%}
            {%- endfor -%}
            {%- for e in [[ roly("dvere.vchod") | y ]] if is_state(e,'on') and teraz - states[e].last_changed.timestamp() <= 86400 -%}
            {%- set m.dvere = true -%}
            {%- endfor -%}
            {%- set lad = noc.get('den') == den and noc.get('minimum') is not none and noc.minimum < 0
                and zrazky >= [[ volby.get("lad_mm", 0.3) | float(0.3) ]] -%}
            {%- for k, plati, pauza, text in [
                ('vietor', m.narazy and m.narazy | max > [[ volby.get("naraz",60) | float(60) ]], 21600, 'Hrozia silné nárazy vetra. Treba zabezpečiť voľné veci vonku.'),
                ('mraz', 14 <= now().hour < 22 and m.minima and m.minima | min < [[ volby.get("mraz",0) | float(0) ]], 259200, 'V noci môže mrznúť. Citlivé rastliny treba zakryť.'),
                ('lad', now().hour == 7 and lad, 72000, 'Po nočnom mraze a zrážkach môže byť poľadovica.'),
                ('dvere', 7 <= now().hour < 22 and m.mokro and m.dvere, 10800, 'Prší a vchodové dvere sú otvorené.'),
                ('cidlo', odchylka and teraz - odchylka >= 10800, 86400, 'Teplota sa výrazne líši od predpovede. Je už čidlo vonku?'),
                ('ticho', ticho and teraz - ticho >= 21600, 86400, 'Meteostanica sa šesť hodín neozvala. Treba skontrolovať spojenie.'),
                ('bateria', m.h.bateria is not none and m.h.bateria <= [[ volby.get("bateria",20) | float(20) ]], 86400, 'Batéria meteostanice je slabá. Treba ju vymeniť.'),
                ('chyba', pred and (hodinove or dni) and not m.narazy, 604800, 'V predpovedi chýbajú nárazy vetra. Neviem na ne upozorniť.')] -%}
            {%- if plati and teraz - m.spravy.get(k, 0) >= pauza[% if modul("dohlad") %] and k not in ['bateria', 'ticho'][% endif %] -%}
            {%- set m.vety = m.vety + [text] -%}
            {%- set m.spravy = dict(m.spravy, **{k: teraz}) -%}
            {%- endif -%}
            {%- endfor -%}
            {{ {'dnes': m.dnes, 'vcera': predosle if predosle.get('den') == vcera else {}, 'noc': noc, 'hodiny': m.hodiny,
                'spravy': m.spravy, 'stanica': m.h, 'odchylka': odchylka, 'ticho': ticho, 'cas': teraz, 'text': m.vety | join(' ')} }}
      - if: "{{ rozbor.text != '' }}"
        then:
          - action: script.redimo_domov_napis
            data:
              text: "{{ rozbor.text }}"
      - event: redimo_domov_pocasie_zapis
        event_data:
          rozbor: "{{ rozbor }}"

intent_script:
  RedimoDomovPocasieMinule:
    speech:
      text: >-
        {%- set noc = druh == 'noc' -%}
        {%- set z = state_attr('sensor.redimo_domov_pocasie', 'noc' if noc else 'vcera') or {} -%}
        {%- set k = 't' if noc else 'zrazky' if druh == 'dazd' else 'vietor' if z.get('vietor') is not none else 'naraz' -%}
        {%- set den = (now().date() - timedelta(days=0 if noc else 1)) | string -%}
        {%- if z.get('den') != den or z.get(k) is none -%}Nemám z toho času merania zo stanice.
        {%- else -%}
        {%- if noc -%}V noci {{ 'mrzlo' if z.t < 0 else 'som mráz nezaznamenala' }}, minimum bolo {{ z.t }} °C.
        {%- elif druh == 'dazd' -%}Včera napršalo {{ z[k] }} mm.
        {%- else -%}Včera bol najsilnejší {{ 'vietor' if k == 'vietor' else 'náraz vetra' }} {{ z[k] }} km/h.
        {%- endif -%}
        {{- ' Merania sú neúplné.' if z.get('chyba' if noc else k ~ '_chyba') else '' }}
        {%- endif -%}
