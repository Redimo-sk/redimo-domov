[# Kontroly bežia mimo Home Assistanta, aby zistili aj to, že nejde on sám. Sem posielajú len výsledok, udalosťou
   redimo_domov_samokontrola_zapis:
     hlas      strážca hlasu (kardea_strazca.py) pri každej zmene a raz za hodinu: cas, nejde {vec → co, od, dovod}, opravene,
               miestne (prečo reč prepisuje dom sám: strop, limit, brana, internet), aktualizacia (cas a nová verzia za posledný deň)
     naklady   odhad nákladov na AI v dolároch: den, dnes, mesiac, druhy, bez_ceny, modely, strop
     kontrola  nočná kontrola domu (rd/kontrola.py): cas, nalezy [co, rada]
     straz     denná stráž počítača (rd/straz.py) každú štvrťhodinu, aj keď zámerne mlčí: cas, nalezy [co, rada]
     siet      sieť domácností (stav služby siete): zapnuta, dovera [uzol, veta], komu dom verí najviac a prečo
     dom       čo dom urobil sám (dennik.py v integrácii): od, riadky [den, kluc a meno automatizácie, co, cas, behov, n, kde]
   Senzor si ich pamätá aj po reštarte. #]
[# Slová k denníku: čo sa stalo → sloveso, vec, dve veci, päť vecí a rod. Čo sa neráta, má len prvé dve. #]
[% set svetla = ["svetlo", "svetlá", "svetiel", "s"] %]
[% set zariadenia = ["zariadenie", "zariadenia", "zariadení", "s"] %]
[% set rolety = ["roletu", "rolety", "roliet", "z"] %]
[% set SLOVA = {"light on": ["rozsvietila"] + svetla, "light off": ["zhasla"] + svetla,
                "switch on": ["zapla"] + zariadenia, "switch off": ["vypla"] + zariadenia,
                "fan on": ["zapla", "ventilátor"], "fan off": ["vypla", "ventilátor"],
                "humidifier on": ["zapla", "zvlhčovač"], "humidifier off": ["vypla", "zvlhčovač"],
                "cover on": ["vytiahla"] + rolety, "cover off": ["zatiahla"] + rolety,
                "valve on": ["pustila", "vodu"], "valve off": ["zatvorila", "vodu"],
                "lock on": ["zamkla", "dvere"], "lock off": ["odomkla", "dvere"],
                "vacuum on": ["pustila", "vysávač"], "vacuum off": ["poslala", "vysávač do nabíjačky"],
                "media_player on": ["pustila", "hudbu"], "media_player off": ["zastavila", "hudbu"],
                "climate on": ["zapla", "kúrenie"], "climate off": ["vypla", "kúrenie"],
                "climate up": ["zvýšila", "teplotu"], "climate down": ["znížila", "teplotu"]} %]
[# Prečo to dom urobil: začiatok id automatizácie bez redimo_domov_. Dôvod musí platiť vždy, nie len zvyčajne. Dvojica je pre
   zapnutie a pre vypnutie. Čo tu nie je, napríklad automatizácia domácnosti, povie svoje meno. #]
[% set prazdny = ["lebo sa niekto práve vrátil", "lebo dom ostal prázdny"] %]
[% set DOVODY = {"svetla_prazdny_dom": prazdny, "odchod_prazdny_dom": prazdny, "odchod_minuta": prazdny,
                 "odchod_navrat": "lebo sa niekto vrátil domov", "odchod_omyl": "lebo niekto bol predsa doma",
                 "svetla_noc": "lebo už nikto nebol hore",
                 "svetla_pohyb": ["lebo som zbadala pohyb", "lebo sa tam už nikto nehýbal"],
                 "kurenie_izby": "podľa nastavenia kúrenia", "kurenie_kotol": "podľa teploty v miestnostiach",
                 "poistka_mrazu": "aby nič nezamrzlo", "poistka_teploty": "lebo bola mimo dovolených hodnôt",
                 "tv_casovac": "lebo uplynul dohodnutý čas", "tv_prazdna": "lebo v izbe nikto nebol",
                 "hudba": "podľa nastavenia hudby", "budik_svitanie": "lebo sa blížil budík", "budik_zvon": "lebo zvonil budík",
                 "zavlaha": "pri polievaní záhrady", "zavlaha_strazca": "aby voda netiekla dlhšie, než má",
                 "vzduch_odsavanie": ["lebo bolo vlhko", "lebo vlhkosť klesla alebo bežal dosť dlho"],
                 "spotrebice_vysavac_sam": "lebo nikto nebol doma", "dohlad": "lebo niekde tiekla voda"} %]
[# Dôvody, z ktorých sa o ľuďoch nedá zistiť nič. Hosť, dieťa, hlasová jednotka a neznámy účet počujú len tieto. Nový dôvod sem
   pridaj, len keď nehovorí o príchode, odchode, pohybe, spánku ani o tom, či je niekto doma. #]
[% set NIE_O_LUDOCH = ["kurenie_izby", "kurenie_kotol", "poistka_mrazu", "poistka_teploty", "tv_casovac", "hudba", "zavlaha",
                       "zavlaha_strazca", "vzduch_odsavanie", "dohlad"] %]
[# Spoločné pre obe odpovede: zapisane sú riadky, ktoré človek myslí, keď povie „dnes“, veta je jeden z nich. O pol jednej v noci
   je dnešok ešte aj deň, ktorý sa práve skončil. #]
[% macro denne() %]
{%- from 'redimo_domov.jinja' import cas_slovom, zoznam_slovom, pocet_slovom, cislo_slovom, kde -%}
{%- set SLOVA = [[ SLOVA | y ]] -%}
{%- set DOVODY = [[ DOVODY | y ]] -%}
{#- Kto sa pýta, vie len integrácia. Keď neodpovie, platí to ako nie. -#}
{%- set smie = (pyta_sa | default({}, true)).get('ludia') is true -%}
{%- set VIAC = 'Viac poviem v telefóne tomu, kto to smie vedieť.' -%}
{%- set dom = state_attr('sensor.redimo_domov_samokontrola', 'dom') or {} -%}
{%- set zaciatok = today_at('00:00') - timedelta(days=1 if now().hour < 4 else 0) -%}
{%- set zapisane = (dom.get('riadky') or []) | selectattr('cas', 'ge', zaciatok.timestamp())
    | selectattr('co', 'in', SLOVA) | list -%}
{%- macro druh(kluc) -%}
{%- set k = kluc | replace('redimo_domov_', '') -%}
{%- set ns = namespace(p='') -%}
{%- for p in DOVODY if k == p or k.startswith(p ~ '_') -%}
{%- if p | length > ns.p | length -%}{%- set ns.p = p -%}{%- endif -%}
{%- endfor -%}
{{- ns.p -}}
{%- endmacro -%}
{#- Nahlas stačí štvrťhodina, „o siedmej tridsaťjeden“ nikto nepovie. Presný čas je na stránke Domov. -#}
{%- macro hodina(cas) -%}
{{- (cas_slovom(((cas / 900) | round * 900) | timestamp_custom('%H:%M'), 'o', true) | string)[2:] -}}
{%- endmacro -%}
{%- macro kedy(cas) -%}
{%- set vcera = 'včera ' if cas < today_at('00:00').timestamp() else '' -%}
{{- 'pred chvíľou' if now().timestamp() - cas < 300 else vcera ~ 'okolo ' ~ hodina(cas) -}}
{%- endmacro -%}
{%- macro veta(r, raz=false) -%}
{%- set s, prve = SLOVA[r.co], r.kde[0] | default('') -%}
{%- set ns = namespace(sloveso=s[0], vec=s[1:], miesta=[]) -%}
{%- if r.co.startswith('media_player') and state_attr(prve, 'device_class') == 'tv' -%}
{%- set ns.sloveso = 'zapla' if r.co.endswith('on') else 'vypla' -%}{%- set ns.vec = ['televízor'] -%}
{%- elif r.co.startswith('climate o') and states(prve) in ['cool', 'dry', 'fan_only'] -%}{%- set ns.vec = ['klimatizáciu'] -%}
{%- elif r.co.startswith('cover') and state_attr(prve, 'device_class') in ['door', 'garage', 'gate', 'window', 'damper'] -%}
{%- set ns.sloveso = 'otvorila' if r.co.endswith('on') else 'zatvorila' -%}{%- set ns.vec = SLOVA['switch on'][1:] -%}
{%- endif -%}
{#- Čas, miesto, počet aj meno zariadenia by prezradili, kedy a kde kto bol. -#}
{%- if not smie -%}
{%- set k = druh(r.kluc) | string -%}
{%- set d = DOVODY[k] if k in [[ NIE_O_LUDOCH | y ]] else '' -%}
{%- set d = d if d is string else d[0 if r.co.endswith('on') else 1] -%}
{{- ns.sloveso[0] | upper ~ ns.sloveso[1:] ~ ' som ' ~ (ns.vec[1] if ns.vec | length > 1 else ns.vec[0])
    ~ (', ' if d.startswith(('lebo', 'aby')) else ' ' if d else '') ~ d }}.
{%- else -%}
{%- for e in r.kde -%}{%- set ns.miesta = ns.miesta + [kde(area_id(e)) | string] -%}{%- endfor -%}
{%- set miesta = ns.miesta | select | unique | list -%}
{%- set raz = raz or r.behov == 1 -%}
{#- Zariadenie povie meno, ostatné stačí miesto. -#}
{%- set predmet = ns.vec[0] ~ (' ' ~ (state_attr(prve, 'friendly_name') or '') if ns.vec[0] == 'zariadenie' else '')
    if ns.vec | length == 1 or raz and r.n == 1 else pocet_slovom(r.n, *ns.vec) if raz else ns.vec[1] -%}
{%- set s_miestom = raz and 0 < miesta | length <= 3 and not predmet.startswith('zariadenie ') -%}
{%- set predmet = predmet ~ (' ' ~ zoznam_slovom(miesta) if s_miestom else '') -%}
{%- set d = DOVODY.get(druh(r.kluc) | string, 'podľa automatizácie ' ~ r.meno) -%}
{%- set d = d if d is string else d[0 if r.co.endswith('on') else 1] -%}
{%- set d = (', ' if d.startswith(('lebo', 'aby')) else ' ') ~ d -%}
{%- set cas = kedy(r.cas) | string -%}
{%- set text = (cas ~ ' som ' ~ ns.sloveso ~ ' ' ~ predmet ~ d) if raz
    else cislo_slovom(r.behov) ~ 'krát som ' ~ ns.sloveso ~ ' ' ~ predmet ~ d ~ ', naposledy ' ~ cas -%}
{{- text[0] | upper ~ text[1:] }}.
{%- endif -%}
{%- endmacro -%}
[% endmacro %]
[% set tyka = profil.asistentka.oslovovanie == "tykanie" %]
[% set ucet = ("tvojho" if tyka else "vášho") ~ " účtu umelej inteligencie" %]
# Modul samokontrola, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
  redimo_domov_samokontrola_hlas:
    name: "Strážiť, či hlas funguje"
    icon: mdi:account-voice
  redimo_domov_samokontrola_ai:
    name: "Skúšať aj rozhovor s AI, raz za hodinu za zlomok centa"
    icon: mdi:chat-question
  # Nula v sume môže byť aj stratené nastavenie. Toto zapne len povel alebo automatizácia nižšie, keď sumu naozaj niekto zrušil.
  redimo_domov_samokontrola_bez_stropu:
    name: "Mesačnú sumu za AI zrušil človek"
    icon: mdi:cash-remove

# Dolár je mena, v ktorej účtuje poskytovateľ. Kurz dom bez internetu nepozná, preto ho neprepočítava.
input_number:
  redimo_domov_samokontrola_strop_ai:
    name: "Najviac za AI mesačne, nula je bez stropu"
    icon: mdi:cash-lock
    min: 0
    max: 200
    step: 1
    unit_of_measurement: "$"
    mode: box

automation:
  - id: redimo_domov_samokontrola_zrusena_suma
    alias: "Redimo Domov: zapamätaj si zrušenú mesačnú sumu za AI"
    mode: queued
    triggers:
      - trigger: state
        entity_id: input_number.redimo_domov_samokontrola_strop_ai
    conditions: >-
      {{ trigger.from_state is not none and trigger.from_state.state | is_number
         and trigger.to_state is not none and trigger.to_state.state | is_number }}
    actions:
      - action: "input_boolean.turn_{{ 'off' if trigger.to_state.state | float > 0 else 'on' }}"
        target:
          entity_id: input_boolean.redimo_domov_samokontrola_bez_stropu

template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_samokontrola_zapis
    sensor:
      - name: "Redimo Domov samokontrola"
        unique_id: redimo_domov_samokontrola
        icon: mdi:stethoscope
        state: "{{ now().isoformat() }}"
        attributes:
[% if suhlas("dennik_30_dni") %]
          slova: >-
            {{ [[ SLOVA | y ]] }}
          dovody: >-
            {{ [[ DOVODY | y ]] }}
[% endif %]
          archiv: "{{ [[ 'true' if suhlas('dennik_30_dni') else 'false' ]] }}"
[% for cast in ["hlas", "naklady", "kontrola", "straz", "siet", "dom"] %]
          [[ cast ]]: "{{ trigger.event.data.get('[[ cast ]]') or this.attributes.get('[[ cast ]]') or {} }}"
[% endfor %]

script:
  redimo_domov_samokontrola_stav:
    alias: "Zisti, čo je v neporiadku"
    description: >-
      Vráti jednou odpoveďou, čo je v dome v neporiadku: snímače, dvere a okná, počítač a jeho disky, hlas a povely, a čo našla
      nočná kontrola. Nič nemení a nič neopravuje.
    icon: mdi:stethoscope
    mode: parallel
    max: 5
    sequence:
[% if modul("dohlad") %]
      - action: script.redimo_domov_dohlad_stav
        response_variable: dohlad
[% endif %]
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import cas_slovom, zoznam_slovom, pocet_slovom -%}
            {%- set hlas = state_attr('sensor.redimo_domov_samokontrola', 'hlas') or {} -%}
            {%- set nocna = state_attr('sensor.redimo_domov_samokontrola', 'kontrola') or {} -%}
            {%- set snimace = dohlad | default({}, true) -%}
            {#- Stráž počítača sa ozýva každú štvrťhodinu, aj keď mlčí kvôli zálohe alebo aktualizácii. Keď dlho nie, jej posledné
                slovo už nič nehovorí: stojí stroj mozog alebo sa výsledok nedá odovzdať. -#}
            {%- set straz = state_attr('sensor.redimo_domov_samokontrola', 'straz') or {} -%}
            {%- set cerstva = straz and now().timestamp() - straz.get('cas', 0) < 10800 -%}
            {%- set pocitac = (straz.get('nalezy') or []) if cerstva else [] -%}
            {%- set ns = namespace(zle=[], neviem=[]) -%}
            {%- if is_state('input_boolean.redimo_domov_samokontrola_hlas', 'off') -%}
            {%- set ns.neviem = ns.neviem + ['Stráženie hlasu je vypnuté.'] -%}
            {#- Strážca sa ozve aspoň raz za hodinu. Keď mlčí dlhšie, jeho posledná správa už nič nehovorí. -#}
            {%- elif now().timestamp() - hlas.get('cas', 0) > 7200 -%}
            {%- set ns.neviem = ns.neviem + ['Neviem, či hlas funguje, dlho ho nikto neskúšal.'] -%}
            {%- else -%}
            {%- for od, polozky in (hlas.get('nejde') or {}).values() | groupby('od') -%}
            {%- set mena = polozky | map(attribute='co') | unique | list -%}
            {%- set co = zoznam_slovom(mena) | string -%}
            {#- „o tretej“ → „od tretej“ -#}
            {%- set kedy = ' od' ~ (cas_slovom(od | timestamp_custom('%H:%M'), 'o', true) | string)[1:]
                if od | timestamp_custom('%Y-%m-%d') == now().strftime('%Y-%m-%d')
                else ' od včera' if now().timestamp() - od < 86400 else ' už vyše dňa' -%}
            {%- set ns.zle = ns.zle + [co[0] | upper ~ co[1:]
                ~ (' nejde' if mena | count == 1 and mena[0] != 'slovenské povely' else ' nejdú') ~ kedy ~ '.'] -%}
            {%- endfor -%}
            {%- endif -%}
            {%- set nasla = nocna.get('nalezy') or [] -%}
            {%- set stara = nocna and now().timestamp() - nocna.cas > 180000 -%}
            {%- if stara -%}{%- set ns.neviem = ns.neviem + ['Nočná kontrola domu už vyše dvoch dní nebežala.'] -%}{%- endif -%}
            {%- if straz and not cerstva -%}
            {%- set ns.neviem = ns.neviem + ['Neviem, či je počítač v poriadku, jeho stráž sa vyše troch hodín neozvala.'] -%}
            {%- endif -%}
            {%- set vety = ([snimace.veta] if snimace.get('veta') else []) + pocitac[:2] | map(attribute='co') | list
                + ([ [[ ("Na počítači je toho viac, povedz" if tyka else "Na počítači je toho viac, povedzte") | y ]]
                     ~ ' to agentovi.'] if pocitac | length > 2 else []) + ns.zle + ns.neviem
                + (['Hlas aj povely fungujú.'] if not ns.zle and not ns.neviem else [])
                + (['Pri nočnej kontrole som našla ' ~ pocet_slovom(nasla | length, 'vec', 'veci', 'vecí', 'z') ~ '.']
                   + nasla[:2] | map(attribute='co') | list
                   + [ [[ ("Povedz" if tyka else "Povedzte") | y ]] ~ ' to agentovi, '
                      ~ ('všetko' if nasla | length > 2 else 'rady') ~ ' ukáže stránka Domov.'] if nasla
                   else ['Nočná kontrola nič nenašla.'] if nocna and not stara else []) -%}
            {{ {'ok': snimace.get('ok', true) and not pocitac and not ns.zle and not ns.neviem and not nasla,
                'veta': vety | join(' ')} }}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_samokontrola_dnes:
    alias: "Čo dom dnes urobil sám"
    description: >-
      Vráti, čo dom dnes urobil sám od seba, kedy a prečo, napríklad kedy a prečo zhasol svetlá. Použi aj na otázku, prečo sa
      niečo samo zaplo alebo vyplo. Čo urobil človek, v tom nie je. Nič nemení.
    icon: mdi:clipboard-text-clock
    mode: parallel
    max: 5
    sequence:
      - action: redimo_domov.dennik_smie
        response_variable: pyta_sa
      - variables:
          vysledok: >-
            [[ denne() | trim | indent(12) ]]
            {#- Rovnaký dôvod je jedna veta, aj keď sa vo viacerých izbách svietilo podľa pohybu. -#}
            {%- set ns = namespace(z={}, vety=[]) -%}
            {%- for r in zapisane -%}
            {%- set k = (druh(r.kluc) | string or r.kluc) ~ ' ' ~ r.co -%}
            {%- set s = ns.z.get(k) -%}
            {%- set novy = r if s is none else dict(r if r.cas >= s.cas else s, behov=r.behov + s.behov) -%}
            {%- set ns.z = dict(ns.z.items() | list + [(k, novy)]) -%}
            {%- endfor -%}
            {#- Že svetlo po pohybe zase zhaslo alebo voda dotiekla, to je samozrejmé. -#}
            {%- for k, r in ns.z.items() if not (k.endswith(' off') and k[:-3] ~ 'on' in ns.z
                and k.split(' ')[0] in ['svetla_pohyb', 'zavlaha', 'budik_zvon', 'hudba']) -%}
            {%- set v = veta(r) | string -%}
            {%- if v not in ns.vety | map(attribute=1) | list -%}{%- set ns.vety = ns.vety + [(r.cas, v)] -%}{%- endif -%}
            {%- endfor -%}
            {%- set viac = [VIAC] if ns.vety and not smie else [] -%}
            {%- set hlas = state_attr('sensor.redimo_domov_samokontrola', 'hlas') or {} -%}
            {%- set nova = [hlas.aktualizacia] if hlas.get('aktualizacia') else [] -%}
            {%- for u in (hlas.get('opravene') or []) + nova if u.cas >= zaciatok.timestamp() -%}
            {%- set text = kedy(u.cas) ~ (' som reštartovala ' ~ u.co ~ ', lebo nefungoval.' if 'co' in u
                else ' som prešla na novú verziu ' ~ u.verzia ~ '.') -%}
            {%- set ns.vety = ns.vety + [(u.cas, text[0] | upper ~ text[1:])] -%}
            {%- endfor -%}
            {%- set vety = (ns.vety | sort)[-5:] | map(attribute=1) | list -%}
            {%- set vety = vety + viac + (['Ostatné ukáže stránka Domov.'] if ns.vety | length > 5 else [])
                + (['Zapisujem si to od ' ~ hodina(dom.od) ~ '.'] if dom.get('od', 0) > zaciatok.timestamp() else []) -%}
            {{ {'veta': 'Neviem, čo som dnes robila, denník domu sa nespustil.' if not dom
                else vety | join(' ') if ns.vety else (['Dnes som sama zatiaľ nič neurobila.'] + vety) | join(' ')} }}
      - stop: "Hotovo."
        response_variable: vysledok

  # Posledná vec, ktorú dom urobil sám. Čo hovorí, o čo ide, napríklad light off alebo len off; prázdne je čokoľvek.
  redimo_domov_samokontrola_preco:
    alias: "Redimo Domov: prečo si to urobila"
    mode: parallel
    max: 5
    sequence:
      - action: redimo_domov.dennik_smie
        response_variable: pyta_sa
      - variables:
          vysledok: >-
            [[ denne() | trim | indent(12) ]]
            {%- set ns = namespace(r=none) -%}
            {%- for r in zapisane if r.co.endswith(co | default('', true) | string) -%}
            {%- if ns.r is none or r.cas >= ns.r.cas -%}{%- set ns.r = r -%}{%- endif -%}
            {%- endfor -%}
            {{ {'veta': veta(ns.r, true) ~ ('' if smie else ' ' ~ VIAC) if ns.r is not none
                else 'O ničom takom neviem. Mohol to urobiť niekto vypínačom, hlasom alebo v aplikácii.'} }}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_samokontrola_naklady:
    alias: "Zisti, koľko stojí umelá inteligencia"
    description: "Vráti odhad, koľko stála umelá inteligencia dnes a tento mesiac, a mesačný strop. Nič nemení."
    icon: mdi:cash-clock
    mode: parallel
    max: 5
    sequence:
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import pocet_slovom -%}
            {%- macro suma(x) -%}
            {%- set centy = (x * 100) | round(0) | int -%}
            {%- if centy < 1 -%}menej ako cent
            {%- elif centy < 100 -%}asi {{ pocet_slovom(centy, 'cent', 'centy', 'centov', 'm') }}
            {%- else -%}asi {{ pocet_slovom(centy // 100, 'dolár', 'doláre', 'dolárov', 'm') }}
            {{- ' a ' ~ pocet_slovom(centy % 100, 'cent', 'centy', 'centov', 'm') if centy % 100 else '' -}}
            {%- endif -%}
            {%- endmacro -%}
            {%- set n = state_attr('sensor.redimo_domov_samokontrola', 'naklady') or {} -%}
            {%- set strop = states('input_number.redimo_domov_samokontrola_strop_ai') | float(0) -%}
            {%- set tento = n.get('den', '')[:7] == now().strftime('%Y-%m') -%}
            {%- set mesiac = n.mesiac if tento else 0 -%}
            {%- set dnes = n.dnes if n.get('den') == now().strftime('%Y-%m-%d') else 0 -%}
            {%- set veta = 'Umelá inteligencia ' ~ ('dnes stála ' ~ suma(dnes) ~ ' a tento mesiac ' ~ suma(mesiac) if dnes > 0
                else 'dnes nestála nič, tento mesiac stála ' ~ suma(mesiac) if mesiac > 0
                else 'tento mesiac podľa mňa ešte nič nestála') ~ '.' -%}
            {%- if tento and n.bez_ceny -%}
            {%- set veta = veta ~ ' Pri niektorých odpovediach cenu nepoznám, ' ~ ('rátam pri nich s najvyššou, suma je preto len odhad.'
                if strop > 0 else 'skutočná suma je preto vyššia.') -%}
            {%- endif -%}
            {%- if strop > 0 -%}
            {%- set veta = veta ~ (' Mesačná suma sa minula, voľný rozhovor stojí do prvého v mesiaci.' if mesiac >= strop
                else ' Najviac to smie byť ' ~ pocet_slovom(strop, 'dolár', 'doláre', 'dolárov', 'm') ~ ' mesačne.') -%}
            {%- endif -%}
            {{ {'dnes': dnes, 'mesiac': mesiac, 'strop': strop, 'veta': veta} }}
      - stop: "Hotovo."
        response_variable: vysledok

intent_script:
  RedimoDomovSamokontrolaStav:
    action:
      - action: script.redimo_domov_samokontrola_stav
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Neviem, stav domu sa mi nepodarilo zistiť.' }}"
  RedimoDomovSamokontrolaDnes:
    action:
      - action: script.redimo_domov_samokontrola_dnes
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Neviem, denník domu sa mi nepodarilo prečítať.' }}"
  RedimoDomovSamokontrolaPreco:
    action:
      - action: script.redimo_domov_samokontrola_preco
        data:
          co: "{{ co | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Neviem, denník domu sa mi nepodarilo prečítať.' }}"
  RedimoDomovSamokontrolaNaklady:
    action:
      - action: script.redimo_domov_samokontrola_naklady
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Neviem, náklady sa mi nepodarilo zistiť.' }}"
  RedimoDomovSamokontrolaStrop:
    action:
      - action: input_number.set_value
        target:
          entity_id: input_number.redimo_domov_samokontrola_strop_ai
        data:
          value: "{{ suma | default(0) | int(0) }}"
      # Kde už nula bola, sa jej stav nezmení a automatizácia o povele nevie.
      - action: "input_boolean.turn_{{ 'off' if suma | default(0) | int(0) else 'on' }}"
        target:
          entity_id: input_boolean.redimo_domov_samokontrola_bez_stropu
    speech:
      text: >-
        {%- from 'redimo_domov.jinja' import pocet_slovom -%}
        {%- set s = suma | default(0) | int(0) -%}
        {{ 'Dobre, umelá inteligencia smie mesačne stáť najviac ' ~ pocet_slovom(s, 'dolár', 'doláre', 'dolárov', 'm')
           ~ '. Potom rozhovor do konca mesiaca prestane a povely pôjdu ďalej.' if s else
           'Dobre, mesačnú sumu na umelú inteligenciu už nestrážim.' }}
[% for zamer, vec, sluzba, veta in [
  ("StrazZapni", "hlas", "turn_on", "Dobre, budem skúšať, či hlas funguje. Keď sa zasekne, opravím ho."),
  ("StrazVypni", "hlas", "turn_off", "Dobre, hlas už strážiť nebudem. Keď prestane fungovať, sama sa neozvem."),
  ("AiZapni", "ai", "turn_on", "Dobre, raz za hodinu krátko vyskúšam aj rozhovor. Stojí to zlomok centa z " ~ ucet ~ "."),
  ("AiVypni", "ai", "turn_off", "Dobre, rozhovor už skúšať nebudem.")] %]
  RedimoDomovSamokontrola[[ zamer ]]:
    action:
      - action: input_boolean.[[ sluzba ]]
        target:
          entity_id: input_boolean.redimo_domov_samokontrola_[[ vec ]]
    speech:
      text: [[ veta | y ]]
[% endfor %]
