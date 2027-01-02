[# Ráno a večer celej domácnosti. Kto hovorí, modul nevie, preto oslovuje všetkých.

   Čo sa pamätá (všetko prežije reštart):
     povedane      kedy naposledy ranný prehľad zaznel; „dobré ráno“ ho podľa toho v ten deň nezopakuje
     poslane       kedy ho dom poslal sám po budíku; druhý budík ho neposiela znova
     pripomenute   kedy naposledy odišlo večerné pripomenutie
     ticho         tichý režim na noc zapol modul; zapnutý človekom modul nevypína
     ticho_do      dokedy
     cita          ktorý kalendár alebo predpoveď sa práve číta; po chybe v ňom ostane
     plne          v ktorý deň mal kalendár naposledy nejakú udalosť; podľa toho dom vie, či jeho výpadok stojí za reč
   Nový pomocník s dátumom má v Home Assistante dnešný deň o polnoci, preto „dnes“ platí len s časom po polnoci. #]
[% from "meniny.tpl" import MENINY %]
[% set rodinne = roly("kalendar.rodina") | reject("in", roly("kalendar.osobne")) | list %]
[% set pocasie = rola("pocasie.domov") %]
[% set media = roly("media.vypnut_v_noci") %]
[% set nechat = roly("svetla.nocne") + roly("svetla.nezhasinat") %]
[% set nevsimat = roly("dom.nehlasit") %]
[% set budik = modul("budik") %]
[% set izby_s_hlasom = profil.miestnosti | selectattr("hlasenia") | selectattr("satelit") | map(attribute="id") | list
     + profil.miestnosti | selectattr("hlasenia") | selectattr("reproduktor") | map(attribute="id") | list %]
[% set kalendare = rodinne %]
[# Smie dom sám ráno po budíku a večer pred zajtrajškom hovoriť? Jediné miesto tých podmienok: používa ich rutina aj skúška
   nanečisto. Vstup cas je chvíľa vo tvare 2026-01-15T06:00, prázdny text je teraz. #]
[% macro rano_smie(cas="''") %]{% from 'redimo_domov.jinja' import vypnute_dnes %}{{ vypnute_dnes('rano', [[ cas | safe ]]) != 'true' }}[% endmacro %]
[% macro vecer_smie(cas="''") %]{% from 'redimo_domov.jinja' import vypnute_dnes %}{{ is_state('input_boolean.redimo_domov_rano_vecer_pripomienka', 'on') and vypnute_dnes('vecer', [[ cas | safe ]]) != 'true' }}[% endmacro %]
[# Čo je v dome otvorené. Vráti mená, počet snímačov a koľko z nich neodpovedá. #]
[% macro otvorene() %]
{%- set ns = namespace(mena=[], vsetky=0, mlci=0) -%}
{%- for s in states.binary_sensor if s.attributes.get('device_class') in ['door', 'window', 'garage_door', 'opening']
    and s.entity_id not in [[ nevsimat | y ]] and not is_hidden_entity(s.entity_id) -%}
{%- set ns.vsetky = ns.vsetky + 1 -%}
{%- if s.state == 'on' -%}{%- set ns.mena = ns.mena + [s.name] -%}
{%- elif s.state in ['unavailable', 'unknown'] -%}{%- set ns.mlci = ns.mlci + 1 -%}{%- endif -%}
{%- endfor -%}
{%- for s in states.cover if s.attributes.get('device_class') in ['door', 'garage', 'gate', 'window']
    and s.entity_id not in [[ nevsimat | y ]] and not is_hidden_entity(s.entity_id) -%}
{%- set ns.vsetky = ns.vsetky + 1 -%}
{%- if s.state in ['open', 'opening'] -%}{%- set ns.mena = ns.mena + [s.name] -%}
{%- elif s.state in ['unavailable', 'unknown'] -%}{%- set ns.mlci = ns.mlci + 1 -%}{%- endif -%}
{%- endfor -%}
{{ {'mena': ns.mena | unique | list, 'vsetky': ns.vsetky, 'mlci': ns.mlci} }}
[%- endmacro %]
[# Zoznam otvoreného z premennej stav, najviac tri mená. #]
[% macro zoznam_otvoreneho() %]
{%- from 'redimo_domov.jinja' import zoznam_slovom, pocet_slovom -%}
{%- set m = stav.mena -%}
{%- if m | length > 3 -%}{{ m[:3] | join(', ') }} a ešte {{ pocet_slovom(m | length - 3, 'ďalšie', 'ďalšie', 'ďalších') }}
{%- else -%}{{ zoznam_slovom(m) if m else '' }}{%- endif -%}
[% endmacro %]
[# Čo z prehrávačov ešte beží. Reproduktor v stave on nič nehrá, televízor beží, kým nie je vypnutý. #]
[% macro bezi(zoznam) %]
{%- set ns = namespace(z=[]) -%}
{%- for e in [[ zoznam ]] -%}
{%- set druh = state_attr(e, 'device_class') -%}
{%- if states(e) not in ['off', 'standby', 'unavailable', 'unknown']
    and (druh == 'tv' or states(e) in ['playing', 'buffering'] or (states(e) == 'on' and druh != 'speaker')) -%}
{%- set ns.z = ns.z + [e] -%}
{%- endif -%}
{%- endfor -%}
{{ ns.z }}
[%- endmacro %]
[# Veta o najbližšom budíku. Modul budik pre každú miestnosť drží opakovanie a čas, kedy naozaj zazvoní. #]
[% macro budik_veta() %]
[% if budik %]
{%- from 'redimo_domov.jinja' import cas_slovom -%}
{%- set ns = namespace(casy=[], zapnute=0, zle=0, dovolenka=false) -%}
{%- for s in states.input_select if s.entity_id.startswith('input_select.redimo_domov_budik_opakovanie_') -%}
{%- set cas = states('input_datetime.redimo_domov_budik_najblizsie_' ~ s.entity_id.split('_opakovanie_')[1]) -%}
{%- if s.state in ['raz', 'pracovné dni', 'každý deň'] -%}
{%- if cas[4:5] != '-' -%}{%- set ns.zle = ns.zle + 1 -%}
{%- elif s.state != 'raz' and is_state('input_boolean.redimo_domov_dovolenka', 'on') -%}{%- set ns.dovolenka = true -%}
{%- elif cas > now().strftime('%Y-%m-%d %H:%M:%S') -%}{%- set ns.casy = ns.casy + [cas] -%}
{%- endif -%}
{%- elif s.state != 'vypnutý' -%}{%- set ns.zle = ns.zle + 1 -%}
{%- endif -%}
{%- endfor -%}
{%- if ns.casy -%}
{%- set k = strptime(ns.casy | sort | first, '%Y-%m-%d %H:%M:%S') -%}
{%- set dni = (k.date() - now().date()).days -%}
{%- set den = 'dnes' if dni == 0 else ('zajtra' if dni == 1 else
    ['v pondelok', 'v utorok', 'v stredu', 'vo štvrtok', 'v piatok', 'v sobotu', 'v nedeľu'][k.weekday()]) -%}
{{ 'Najbližší budík' if ns.casy | length > 1 else 'Budík' }} zazvoní {{ den }} {{ cas_slovom(k, 'o', true) }}.
{%- elif ns.zle -%}Neviem zistiť, kedy je budík.
{%- elif ns.dovolenka -%}Počas dovolenky budík nezvoní.
{%- else -%}Budík nie je nastavený.
{%- endif -%}
[% endif %]
[%- endmacro %]
[# Povel jednému zariadeniu na pozadí, aby pokazené nezastavilo ostatné ani náhradný spôsob. #]
[% macro povel(sluzba, zariadenie) %]
- action: script.turn_on
  target:
    entity_id: script.redimo_domov_rano_vecer_povel
  data:
    variables:
      sluzba: [[ sluzba ]]
      zariadenie: "{{ [[ zariadenie ]] }}"
[% endmacro %]
[# „k1=2026-01-15 k2=2026-01-10“ z dvojíc značka a deň, do pomocníka plne. #]
[% macro plne_text(dvojice) %]([[ dvojice | safe ]] | map('join', '=') | join(' '))[% endmacro %]
[# Domáce termíny z prehľadu ľudia už počuli, modul pamat ich dnes nezopakuje. #]
[% macro zazneli() %]
- event: redimo_domov_rano_vecer_terminy
  event_data:
    zaznelo: "{{ doma_dnes.kluce }}"
[% endmacro %]
[# Skript, ktorý prečíta jeden kalendár alebo predpoveď. Nečakaná chyba služby ukončí celý prehľad, preto si zdroj vopred poznačí
   a po prečítaní značku zmaže. Zdroj, ktorý v značke ostal, sa desať minút nečíta, ďalší pokus tak povie aspoň ostatné. #]
[% macro zdroj(skript, nazov, sluzba, co) %]
  redimo_domov_rano_vecer_[[ skript ]]:
    alias: [[ ("Redimo Domov: " ~ nazov) | y ]]
    mode: parallel
    max: 20
    variables:
      pokazene: >-
        {%- set s = states['input_text.redimo_domov_rano_vecer_cita'] -%}
        {{ s.state.split() if s is not none and (now() - s.last_changed).total_seconds() < 600 else [] }}
    sequence:
      # zle: zdroj mal niečo povedať a nepodarilo sa ho prečítať. Prázdny zoznam sám znamená, že na ten deň nič nie je.
      - if: "{{ zdroj == '' or znacka in pokazene }}"
        then:
          - variables:
              vysledok: {udaje: [], zle: "{{ zdroj != '' }}"}
          - stop: "Nečíta sa."
            response_variable: vysledok
      - action: input_text.set_value
        target:
          entity_id: input_text.redimo_domov_rano_vecer_cita
        data:
          value: "{{ (pokazene + [znacka]) | join(' ') }}"
      - action: [[ sluzba ]]
        continue_on_error: true
        target:
          entity_id: "{{ zdroj }}"
        data:
[[ caller() | trim | indent(10, true) ]]
        response_variable: odpoved
      - action: input_text.set_value
        target:
          entity_id: input_text.redimo_domov_rano_vecer_cita
        data:
          value: "{{ pokazene | join(' ') }}"
      - variables:
          polozky: >-
            {{ odpoved[zdroj].get('[[ co ]]') if odpoved is defined and odpoved is mapping and odpoved.get(zdroj) is mapping else none }}
          platne: "{{ polozky is sequence and polozky is not string and polozky is not mapping }}"
          vysledok:
            udaje: "{{ polozky if platne else [] }}"
            zle: "{{ not platne }}"
      - stop: "Hotovo."
        response_variable: vysledok
[% endmacro %]
[# Hlásenie na pozadí. Prehľad odišiel, až keď sa naozaj začalo: skript, ktorý niekto premenoval alebo má priveľa behov, sa
   potichu nespustí. Premenná zaciatok je čas tesne pred hlásením a odislo() sa pýta až po ňom. #]
[% macro hlasenie(skript, premenne, automaticky=false) %]
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_[[ skript ]]
  data:
    variables:
[% for meno, vyraz in premenne.items() %]
      [[ meno ]]: "{{ [[ vyraz | safe ]] }}"
[% endfor %]
[% if skript == "povedz" and not automaticky %]
      bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
[% endif %]
[% endmacro %]
[% macro odislo(skript) %]
as_timestamp(state_attr('script.redimo_domov_[[ skript ]]', 'last_triggered'), 0) >= zaciatok
[%- endmacro %]
[# Prehľad na pozadí. Keď ho ukončí chyba zdroja, skúsi sa znova bez neho, spolu najviac trikrát. Do pomocníka hotove skript
   zapíše, že prehľad odišiel. #]
[# Čas sa začína rokom, teda dvojkou. Stav „unknown“ by pri porovnaní textov vyzeral ako neskorší. #]
[% macro odisiel(hotove) %]
zaciatok <= states('input_datetime.redimo_domov_rano_vecer_[[ hotove ]]') < '3'
[%- endmacro %]
[% macro pokusy(skript, hotove, premenne) %]
- variables:
    zaciatok: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"
- repeat:
    sequence:
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_rano_vecer_[[ skript ]]
        data:
          variables:
[% for meno, vyraz in premenne.items() %]
            [[ meno ]]: "{{ [[ vyraz | safe ]] }}"
[% endfor %]
      - wait_template: "{{ is_state('script.redimo_domov_rano_vecer_[[ skript ]]', 'off') }}"
        timeout: 180
        continue_on_timeout: true
      # Ďalší pokus o chvíľu, aby prekážka mala čas pominúť.
      - wait_template: "{{ [[ odisiel(hotove) ]] }}"
        timeout: 10
        continue_on_timeout: true
    until: "{{ repeat.index >= 3 or [[ odisiel(hotove) ]] }}"
[% endmacro %]
# Modul rano_vecer, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_boolean:
[% for id, meno in [("bez_budika", "Bez budíka povedať prehľad o desiatej"), ("suhrn", "Večer zhrnúť dom"), ("kratko", "Krátke večerné zhrnutie"),
    ("pocasie", "Zhrnúť počasie"), ("ulohy", "Pripomenúť úlohy bez obsahu"), ("dom", "Zhrnúť stav domu")] %]
  redimo_domov_rano_vecer_[[ id ]]:
    name: [[ meno | y ]]
[% endfor %]
  redimo_domov_rano_vecer_pripomienka:
    name: "Večer pripomenúť zajtrajšok"
    icon: mdi:calendar-clock
  redimo_domov_rano_vecer_volno:
    name: "Cez víkend, sviatok a voľno povedať ráno menej"
    icon: mdi:beach
  redimo_domov_rano_vecer_ticho:
    name: "Ráno a večer: nočné ticho zapol dom"
    icon: mdi:weather-night

input_datetime:
  redimo_domov_rano_vecer_suhrn_cas:
    name: "Večer zhrnúť dom o"
    has_date: false
    has_time: true
  redimo_domov_rano_vecer_pripomienka_cas:
    name: "Zajtrajšok pripomenúť o"
    icon: mdi:clock-outline
    has_date: false
    has_time: true
  redimo_domov_rano_vecer_ticho_do:
    name: "Ráno a večer: nočné ticho do"
    icon: mdi:weather-sunset-up
    has_date: true
    has_time: true
  redimo_domov_rano_vecer_povedane:
    name: "Ráno a večer: ranný prehľad zaznel"
    icon: mdi:weather-sunny
    has_date: true
    has_time: true
  redimo_domov_rano_vecer_poslane:
    name: "Ráno a večer: ranný prehľad po budíku"
    icon: mdi:alarm-check
    has_date: true
    has_time: true
  redimo_domov_rano_vecer_pripomenute:
    name: "Ráno a večer: večerné pripomenutie"
    icon: mdi:calendar-check
    has_date: true
    has_time: true

input_text:
[% if suhlas("bateria_telefonu") and roly("telefon.bateria") %]
  redimo_domov_rano_vecer_bateria:
    name: "Posledná pripomienka nabíjania"
    max: 10
[% endif %]
  redimo_domov_rano_vecer_otazky:
    name: "Večer posledná otázka na budík"
    max: 20
  redimo_domov_rano_vecer_cita:
    name: "Ráno a večer: čo sa práve číta"
    icon: mdi:calendar-sync
    max: 255
  redimo_domov_rano_vecer_plne:
    name: "Ráno a večer: kedy bolo v kalendári naposledy niečo"
    icon: mdi:calendar-check
    max: 255

script:
  redimo_domov_rano_vecer_rano:
    alias: "Ranný prehľad"
    description: >-
      Vráti ranný prehľad pre celú domácnosť: pozdrav, meniny, počasie, dnešné udalosti a čo ostalo otvorené. Raz za
      deň, znova len so zopakovaním.
    icon: mdi:weather-sunset-up
    mode: parallel
    max: 5
    fields:
      zopakovat:
        name: "Zopakovať"
        description: "Áno, keď človek chce prehľad počuť znova. Inak nevypĺňať."
        selector:
          boolean:
    # Po budíku príde ešte od_budika a miestnost, kde zvonil.
    variables:
      sam: "{{ od_budika | default(false) | bool(false) or bez_budika | default(false) | bool(false) }}"
      znova: "{{ zopakovat | default(false) | bool(false) }}"
      dnes: "{{ now().strftime('%Y-%m-%d') }}"
      je_rano: "{{ 3 <= now().hour < 12 }}"
      # „Dnes ráno mi nič nehovor“ platí len pre to, čo dom povie sám. Kto pozdraví, dostane odpoveď.
      smie: "[[ rano_smie() ]]"
      povedane: "{{ states('input_datetime.redimo_domov_rano_vecer_povedane') }}"
      poslane: "{{ states('input_datetime.redimo_domov_rano_vecer_poslane') }}"
      nedavno: >-
        {{ povedane[11:] > '00:00:00' and 0 <= now().timestamp() - as_timestamp(povedane, 0) < 5400 }}
      uz_povedane: "{{ povedane[:10] == dnes and povedane[11:] > '00:00:00' }}"
      uz_poslane: "{{ poslane[:10] == dnes and poslane[11:] > '00:00:00' }}"
      # Po budíku práve hovorí sám; „dobré ráno“ v tej minúte ho nezopakuje. V tichu len píše, vtedy odpovie celý.
      prave_hovori: >-
        {% from 'redimo_domov.jinja' import je_ticho -%}
        {{ uz_poslane and je_ticho() != 'true' and (now().strftime('%Y-%m-%d %H:%M:%S') <=
           (strptime(poslane, '%Y-%m-%d %H:%M:%S') + timedelta(seconds=60)).strftime('%Y-%m-%d %H:%M:%S')) }}
    sequence:
      - if: "{{ sam and not (od_budika | default(false) | bool(false)) and now().hour < 10 }}"
        then:
          - stop: "Bez budíka je do desiatej ticho."
      - if: "{{ sam and (nedavno or now().strftime('%H:%M') > '11:30' or not je_rano) }}"
        then:
          - stop: "Čas ranného prehľadu už prešiel alebo práve zaznel."
      # Ráno sa skončí nočné ticho, ktoré zapla dobrá noc.
      - if: "{{ je_rano and is_state('input_boolean.redimo_domov_rano_vecer_ticho', 'on') }}"
        then:
          - action: script.redimo_domov_rano_vecer_koniec_noci
      - if: "{{ sam and (not smie or not je_rano or uz_povedane or uz_poslane) }}"
        then:
          - stop: "Dnes už netreba."
      - if: "{{ not sam and not znova and (uz_povedane or nedavno or prave_hovori) }}"
        then:
          - variables:
              vysledok:
                ok: true
                veta: >-
                  {{ 'Dobré ráno.' if prave_hovori and not uz_povedane else
                     'Dobré ráno. Ranný prehľad už dnes zaznel. Znova ho poviem na vetu zopakuj ráno.' }}
          - stop: "Už zaznel."
            response_variable: vysledok
      - action: script.redimo_domov_rano_vecer_udaje
        data:
          posun: 0
        response_variable: udaje
[% if modul("pamat") %]
      # Narodeniny, výročia a sezónne práce z pripomienok. Keď tu zaznejú, o deviatej sa už neopakujú.
      - action: script.redimo_domov_pamat_dnes
        continue_on_error: true
        response_variable: terminy
[% endif %]
      - variables:
          doma_dnes: "{{ terminy if terminy is defined and terminy is mapping else {'co': [], 'kluce': []} }}"
          meniny_mesiace: [[ MENINY | y ]]
          mena: "{{ meniny_mesiace[now().month - 1].split('|')[now().day - 1] }}"
          stav: >-
            [[ otvorene() | indent(12) ]]
          otvorene_mena: >-
            [[ zoznam_otvoreneho() | trim | indent(12) ]]
          veta: >-
            {%- from 'redimo_domov.jinja' import sviatok -%}
            {%- set d = now().toordinal() -%}
            {%- set dnes_je = sviatok(dnes) | trim -%}
            {#- Kto dnes nikam nemusí, dostane najviac tri veci: najprv program a termíny, potom počasie a meniny. -#}
            {%- set kratko = is_state('input_boolean.redimo_domov_rano_vecer_volno', 'on')
                and (now().weekday() > 4 or dnes_je != '' or udaje.volno) -%}
            {%- set m = mena.split(',') | select | list -%}
            {%- set ludia = m[:-1] | join(', ') ~ ' a ' ~ m[-1] if m | length > 1 else m | join -%}
            {%- set pozdrav = ['Dobré ráno.', 'Dobré ráno všetkým.', 'Prajem vám dobré ráno.', 'Krásne ráno.'][d % 4] -%}
            {%- set meniny = '' if not m else
                (['Meniny majú dnes ', 'Dnes majú meniny ', 'Dnes oslavujú meniny '] if m | length > 1
                 else ['Meniny má dnes ', 'Dnes má meniny ', 'Dnes oslavuje meniny '])[d % 3] ~ ludia ~ '.' -%}
            {%- set vonku = ['Počasie na dnes: ', 'Predpoveď na dnes: ', 'Vonku nás dnes čaká: '][(d + 1) % 3] ~ udaje.pocasie ~ '.'
                if udaje.pocasie else '' -%}
            {%- set program = 'Dnešný program nájdete v kalendári.' if udaje.udalosti else '' -%}
            {%- set dvere = 'Niečo zostalo otvorené.' if otvorene_mena else '' -%}
            {%- set nezabudnut = 'Na dnes máte pripomienky v telefóne.' if doma_dnes.co else '' -%}
            {#- Každé ráno iné poradie: z čísla dňa sa vyberá jedna z možných postupností. -#}
            {%- set ns = namespace(zost=[meniny, vonku, program, nezabudnut, dvere] | select | list, k=d,
                von=[pozdrav] + (['Dnes je sviatok, ' ~ dnes_je ~ '.'] if dnes_je else [])) -%}
            {%- if kratko -%}{%- set ns.zost = ([program, nezabudnut, vonku, meniny] | select | list)[:3] -%}{%- endif -%}
            {%- for i in range(ns.zost | length) -%}
            {%- set n = ns.zost | length -%}
            {%- set j = ns.k % n -%}
            {%- set ns.von = ns.von + [ns.zost[j]] -%}
            {%- set ns.zost = ns.zost[:j] + ns.zost[j + 1:] -%}
            {%- set ns.k = ns.k // n -%}
            {%- endfor -%}
            {{ (ns.von + (['Niektoré údaje sa nepodarilo overiť.'] if udaje.neprecitane else [])) | join(' ') }}
      - if: "{{ sam }}"
        then:
          - variables:
              zaciatok: "{{ now().timestamp() }}"
              kam: >-
                {{ miestnost if miestnost | default('') in [[ izby_s_hlasom | y ]] else 'dom' }}
          [[ hlasenie("povedz", {"text": "veta", "miestnost": "kam", "sukromne": "true", "suhrn": "true"}) | trim | indent(10) ]]
          # Zapíše sa hneď, aby „dobré ráno“ nezopakovalo, čo dom práve hovorí.
          - condition: template
            value_template: "{{ [[ odislo("povedz") ]] }}"
          - action: input_datetime.set_datetime
            continue_on_error: true
            target:
              entity_id: input_datetime.redimo_domov_rano_vecer_poslane
            data:
              datetime: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"
          - wait_template: "{{ not is_state('script.redimo_domov_povedz', 'on') }}"
            timeout: 120
            continue_on_timeout: true
          # Len napísaný prehľad ešte nezaznel, „dobré ráno“ ho povie nahlas.
          - if: >-
              {%- set s = states['sensor.redimo_domov_povedane'] -%}
              {{ s is not none and s.last_changed.timestamp() >= zaciatok
                 and s.attributes.get('pocute') | default([], true) | length > 0 }}
            then:
              - action: input_datetime.set_datetime
                target:
                  entity_id: input_datetime.redimo_domov_rano_vecer_povedane
                data:
                  datetime: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"
              [[ zazneli() | trim | indent(14) ]]
        else:
          # Prehľad, ktorý si človek prečítal v aplikácii, nezaznel. „Dobré ráno“ ho potom povie celý a pripomienky zopakuje.
          - condition: template
            value_template: >-
              {%- from 'redimo_domov.jinja' import z_aplikacie -%}
              {{ not (bez_hlasenia | default(false) | bool(false) or z_aplikacie(context) == 'true') }}
          [[ zazneli() | trim | indent(10) ]]
          # Pozdrav uprostred noci dnešné ráno neminie.
          - if: "{{ now().hour >= 3 }}"
            then:
              - action: input_datetime.set_datetime
                continue_on_error: true
                target:
                  entity_id: input_datetime.redimo_domov_rano_vecer_povedane
                data:
                  datetime: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"
      - variables:
          vysledok:
            ok: true
            veta: "{{ veta }}"
      - stop: "Hotovo."
        response_variable: vysledok

  # Počasie a udalosti na dnes (posun 0) alebo zajtra (posun 1). Čo na ten deň nie je, ostane prázdne, čo sa nepodarilo
  # prečítať, to povie neprecitane. Dva prehľady naraz idú po sebe, aby druhý nepokladal práve čítaný kalendár za pokazený.
  redimo_domov_rano_vecer_udaje:
    alias: "Redimo Domov: počasie a udalosti"
    mode: queued
    max: 5
    variables:
      den: "{{ (now() + timedelta(days=posun | int(0))).strftime('%Y-%m-%d') }}"
      od: "{{ den ~ ' 00:00:00' if posun | int(0) else now().strftime('%Y-%m-%d %H:%M:%S') }}"
      koniec: "{{ (now() + timedelta(days=posun | int(0) + 1)).strftime('%Y-%m-%d 00:00:00') }}"
    sequence:
[% for e in kalendare %]
      # Jeden kalendár po druhom, aby pokazený nezobral ostatné.
      - action: script.redimo_domov_rano_vecer_kalendar
        continue_on_error: true
        data:
          znacka: k[[ loop.index ]]
          zdroj: [[ e ]]
          od: "{{ od }}"
          koniec: "{{ koniec }}"
        response_variable: kal[[ loop.index ]]
[% endfor %]
[% if pocasie %]
      - action: script.redimo_domov_rano_vecer_predpoved
        continue_on_error: true
        data:
          znacka: p
          zdroj: [[ pocasie ]]
        response_variable: predpoved
[% endif %]
      - variables:
          # Pre každý kalendár deň, keď v ňom naposledy niečo bolo. Kalendár, ktorý sa prečítať nepodarilo, má ten svoj doterajší.
          plne: >-
            {%- set ns = namespace(z={}, zle=[], bolo={}) -%}
            {%- for x in states('input_text.redimo_domov_rano_vecer_plne').split() if '=' in x -%}
            {%- set ns.bolo = dict(ns.bolo.items() | list + [(x.split('=')[0], x.split('=')[1])]) -%}
            {%- endfor -%}
            {%- set kalendare = [
[% for e in kalendare %]
                ('k[[ loop.index ]]', kal[[ loop.index ]] if kal[[ loop.index ]] is defined else none),
[% endfor %]
                ] -%}
            {%- for znacka, k in kalendare -%}
            {%- set v_nom = k is mapping and k.get('udaje', []) | length > 0 -%}
            {%- set kedy = now().strftime('%Y-%m-%d') if v_nom else ns.bolo.get(znacka, '') -%}
            {%- if kedy -%}{%- set ns.z = dict(ns.z.items() | list + [(znacka, kedy)]) -%}{%- endif -%}
            {%- if k is not mapping or k.get('zle') -%}{%- set ns.zle = ns.zle + [znacka] -%}{%- endif -%}
            {%- endfor -%}
            {{ {'dni': ns.z, 'zle': ns.zle} }}
      - if: "{{ states('input_text.redimo_domov_rano_vecer_plne') != [[ plne_text("plne.dni.items()") ]] }}"
        then:
          - action: input_text.set_value
            continue_on_error: true
            target:
              entity_id: input_text.redimo_domov_rano_vecer_plne
            data:
              value: "{{ [[ plne_text("plne.dni.items()") ]] }}"
      - variables:
          vysledok:
            # Celodenné voľno v spoločnom kalendári, ktoré platí pre celú domácnosť.
            volno: >-
              {%- from 'redimo_domov.jinja' import volno_komu -%}
              {%- set ns = namespace(volno=false) -%}
[% for e in kalendare %]
              {%- set k = kal[[ loop.index ]] if kal[[ loop.index ]] is defined and kal[[ loop.index ]] is mapping else {} -%}
              {%- for u in k.get('udaje', [])[:500] if u.get('visibility', '') | lower != 'private' and not (u.get('summary', '') | string | regex_search([[ skryt_udalost | y ]])) and u.get('start', '') | string | length <= 10
                  and volno_komu(u.get('summary', '')) | trim == 'vsetci' -%}
              {%- set ns.volno = true -%}
              {%- endfor -%}
[% endfor %]
              {{ ns.volno }}
            # Kalendár, v ktorom posledné dva týždne niečo bývalo, a teraz nie je jasné, či aj zajtra.
            chyba_plny: >-
              {%- set ns = namespace(z=false) -%}
              {%- for znacka in plne.zle if plne.dni.get(znacka, '') >= (now() - timedelta(days=14)).strftime('%Y-%m-%d') -%}
              {%- set ns.z = true -%}
              {%- endfor -%}
              {{ ns.z }}
            zle: "{{ plne.zle }}"
            neprecitane: >-
              {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
              {%- set mena = {
[% for e in kalendare %]
[% if kalendare | length > 1 %]
                  'k[[ loop.index ]]': 'kalendár ' ~ (state_attr('[[ e ]]', 'friendly_name') or '') | string
                      | regex_replace('\\s+', ' ') | truncate(40, true, ''),
[% else %]
                  'k[[ loop.index ]]': 'kalendár',
[% endif %]
[% endfor %]
                  } -%}
              {%- set ns = namespace(zle=[]) -%}
              {%- for znacka in plne.zle -%}{%- set ns.zle = ns.zle + [mena[znacka] | trim] -%}{%- endfor -%}
[% if pocasie %]
              {%- set bez_pocasia = predpoved is not defined or predpoved is not mapping or predpoved.get('zle') -%}
              {%- set ns.zle = ns.zle + (['predpoveď počasia'] if bez_pocasia else []) -%}
[% endif %]
              {{ 'Nepodarilo sa mi prečítať ' ~ zoznam_slovom(ns.zle) ~ '.' if ns.zle else '' }}
            udalosti: >-
              {%- from 'redimo_domov.jinja' import cas_slovom, zoznam_slovom, pocet_slovom -%}
              {%- set ns = namespace(u=[], texty=[]) -%}
[% for e in kalendare %]
              {%- if kal[[ loop.index ]] is defined and kal[[ loop.index ]] is mapping -%}
              {%- for u in kal[[ loop.index ]].get('udaje', [])[:500] if not is_state('input_boolean.redimo_domov_hostia', 'on') and u.get('visibility', '') | lower != 'private' and not (u.get('summary', '') | string | regex_search([[ skryt_udalost | y ]])) -%}
              {%- set nazov = u.get('summary', '') | string | regex_replace('\\s+', ' ') | trim | regex_replace('[.!?;:, ]+$', '') -%}
              {%- set nazov = nazov[:60] | trim or 'udalosť bez názvu' -%}
              {%- set zac = u.get('start', '') | string -%}
              {%- set t = none if zac | length <= 10 else as_local(as_datetime(zac)) -%}
              {%- if t is none -%}{%- set ns.u = ns.u + [(0, 'celý deň ' ~ nazov)] -%}
              {%- elif t.strftime('%Y-%m-%d %H:%M:%S') < od -%}{%- set ns.u = ns.u + [(1, ('ešte ' if posun | int(0) else 'teraz ') ~ nazov)] -%}
              {%- else -%}{%- set ns.u = ns.u + [(t.timestamp(), cas_slovom(t, 'o') ~ ' ' ~ nazov)] -%}
              {%- endif -%}
              {%- endfor -%}
              {%- endif -%}
[% endfor %]
              {%- for x in ns.u | sort if x[1] not in ns.texty -%}{%- set ns.texty = ns.texty + [x[1]] -%}{%- endfor -%}
              {%- if ns.texty | length > 3 -%}
              {{ ns.texty[:3] | join(', ') }} a ešte {{ pocet_slovom(ns.texty | length - 3, 'ďalšia', 'ďalšie', 'ďalších', 'z') }}
              {%- else -%}{{ zoznam_slovom(ns.texty) if ns.texty else '' }}{%- endif -%}
            pocasie: >-
[% if pocasie %]
              {%- from 'redimo_domov.jinja' import teplota_slovom -%}
              {%- set slovom = {'clear-night': 'jasno', 'sunny': 'slnečno', 'partlycloudy': 'polooblačno', 'cloudy': 'oblačno',
                  'fog': 'hmla', 'rainy': 'dážď', 'pouring': 'silný dážď', 'lightning': 'búrky', 'lightning-rainy': 'búrky s dažďom',
                  'snowy': 'sneženie', 'snowy-rainy': 'dážď so snehom', 'hail': 'krupobitie', 'windy': 'veterno',
                  'windy-variant': 'veterno a oblačno', 'exceptional': 'výnimočné počasie'} -%}
              {%- set zoznam = predpoved.udaje if predpoved is defined and predpoved is mapping else [] -%}
              {%- set ns = namespace(d=none) -%}
              {#- Len predpoveď na ten istý deň, stará sa nepoužije. -#}
              {%- for f in zoznam if as_local(as_datetime(f.datetime)).strftime('%Y-%m-%d') == den -%}
              {%- set ns.d = ns.d or f -%}
              {%- endfor -%}
              {%- if zoznam and (not ns.d or (states['[[ pocasie ]]'] is not none
                  and now().timestamp() - states['[[ pocasie ]]'].last_updated.timestamp() > 43200)) -%}
              Predpoveď je zastaraná
              {%- elif ns.d -%}
              {%- set hore, dole = ns.d.get('temperature') | float(none), ns.d.get('templow') | float(none) -%}
              {{ [slovom.get(ns.d.get('condition'), ''),
                  'najviac ' ~ teplota_slovom(hore | round(0)) if hore is not none else '',
                  'najmenej ' ~ teplota_slovom(dole | round(0)) if dole is not none else ''] | select | join(', ') }}
              {%- endif -%}
[% endif %]
      - stop: "Hotovo."
        response_variable: vysledok

[% call zdroj("kalendar", "udalosti z kalendára", "calendar.get_events", "events") %]
start_date_time: "{{ od }}"
end_date_time: "{{ koniec }}"
[% endcall %]

[% if pocasie %]
[% call zdroj("predpoved", "predpoveď počasia", "weather.get_forecasts", "forecast") %]
type: daily
[% endcall %]

[% endif %]
  # Čo dom povie večer vopred.
  redimo_domov_rano_vecer_zajtra:
    alias: "Redimo Domov: pripomienka na zajtra"
    mode: single
    max_exceeded: silent
    sequence:
      - action: script.redimo_domov_rano_vecer_udaje
        data:
          posun: "{{ posun }}"
        response_variable: udaje
[% if budik %]
      # Sviatok, pre ktorý budík nezazvoní, alebo otázka, na koľkú ho nastaviť.
      - action: script.redimo_domov_budik_vecer
        continue_on_error: true
        data:
          posun: "{{ posun }}"
        response_variable: o_budiku
[% endif %]
      - variables:
          budik: >-
            [[ budik_veta() | trim | indent(12) ]]
          # Ozve sa len pre udalosť alebo budík v ten deň, a keď sa budík alebo zvyčajne plný kalendár nedá zistiť. Samo počasie
          # na to nestačí, ani keď sa ho nepodarilo prečítať.
          text: >-
            {%- from 'redimo_domov.jinja' import sviatok -%}
            {%- set zvoni = 'zazvoní zajtra' if posun else 'zazvoní dnes' -%}
            {%- set navyse = o_budiku.veta if o_budiku is defined and o_budiku is mapping else '' -%}
            {%- set je_co = udaje.udalosti or zvoni in budik or budik.startswith('Neviem') or navyse or udaje.chyba_plny -%}
            {%- set meno = sviatok((now() + timedelta(days=posun)).strftime('%Y-%m-%d')) | trim -%}
            {%- set v = [('Je sviatok, ' ~ meno ~ '.') if meno and 'sviatok' not in navyse else '',
                         'Pozrite si, prosím, program v kalendári.' if udaje.udalosti else '',
                         'Počasie: ' ~ udaje.pocasie ~ '.' if udaje.pocasie else '',
                         'Niektoré údaje sa nepodarilo overiť.' if udaje.neprecitane else '',
                         '' if navyse and budik.startswith('Budík nie je') else budik, navyse] | select | list -%}
            {%- if is_state('input_boolean.redimo_domov_hostia', 'on') -%}
            {%- set v = ['Program a budík si skontrolujte v telefóne.'] -%}
            {%- endif -%}
            {{ (['Pripomienka na zajtra.' if posun else 'Pripomienka na dnes.'] + v) | join(' ') if je_co else '' }}
      # Do prázdneho domu sa nehovorí, príde to do telefónu.
      - variables:
          zaciatok: "{{ now().timestamp() }}"
          doma: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
      - if: "{{ text != '' and doma }}"
        then:
          [[ hlasenie("povedz", {"text": "text", "sukromne": "true", "suhrn": "true"}) | trim | indent(10) ]]
      - if: "{{ text != '' and not doma }}"
        then:
          [[ hlasenie("napis", {"text": "text"}) | trim | indent(10) ]]
      - condition: template
        value_template: "{{ text == '' or ([[ odislo("povedz") ]] if doma else [[ odislo("napis") ]]) }}"
      # O nečitateľnom kalendári sa raz povedalo. Večer sa preň dom znova sám neozve, kým sa v ňom zase niečo neprečíta.
      - if: "{{ text != '' and udaje.zle | length > 0 }}"
        then:
          - action: input_text.set_value
            continue_on_error: true
            target:
              entity_id: input_text.redimo_domov_rano_vecer_plne
            data:
              value: >-
                {{ states('input_text.redimo_domov_rano_vecer_plne').split()
                   | reject('match', '^(' ~ udaje.zle | join('|') ~ ')=') | join(' ') }}
      - action: input_datetime.set_datetime
        target:
          entity_id: input_datetime.redimo_domov_rano_vecer_pripomenute
        data:
          datetime: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"

  redimo_domov_rano_vecer_noc:
    alias: "Dobrú noc"
    description: >-
      Zhasne svetlá okrem nočných, zastaví hudbu a televízor, stíši hlásenia na noc a vráti vetu, čo ostalo otvorené a
      kedy je budík. Nič nezamyká a alarm nezapína.
    icon: mdi:weather-night
    mode: queued
    max: 3
    variables:
      svetla: >-
        {% from 'redimo_domov.jinja' import svetla_domu -%}
        {{ svetla_domu().split(',') | select | reject('in', [[ nechat | y ]]) | list }}
      zhasnut: "{{ svetla | select('is_state', 'on') | list }}"
      # Televízor sa vypne, hudba zastaví aj pozastavená. Reproduktor, ktorý nič nehrá, ostane tak.
      bezia: >-
        [[ bezi(media | y) | trim | indent(8) ]]
      hraju: >-
        {{ bezia + [[ media | y ]] | reject('in', bezia) | select('is_state', 'paused') | list }}
    sequence:
      # Odteraz smie dom uberať podľa hodín, aj keď sa ešte niekto prejde do postele.
      - event: redimo_domov_rano_vecer_dobru_noc
      - repeat:
          for_each: "{{ zhasnut }}"
          sequence:
            [[ povel("homeassistant.turn_off", "repeat.item") | trim | indent(12) ]]
      - repeat:
          for_each: "{{ hraju }}"
          sequence:
            - action: script.turn_on
              target:
                entity_id: script.redimo_domov_rano_vecer_stop
              data:
                variables:
                  prehravac: "{{ repeat.item }}"
      - if: "{{ zhasnut | length + hraju | length > 0 }}"
        then:
          - wait_template: >-
              {%- set ostava -%}
              [[ bezi("hraju") | trim | indent(14) ]]
              {%- endset -%}
              {{ zhasnut | select('is_state', 'on') | list | length == 0 and ostava | trim == '[]' }}
            timeout: 8
            continue_on_timeout: true
      # Ticho, ktoré zapol človek, ostáva jeho; ráno ho dom nevypne. Ticho, ktoré zapol film, noc prevezme, inak by ho koniec
      # filmu vypol uprostred noci.
      - if: >-
          {{ is_state('input_boolean.redimo_domov_ticho', 'off')
             or is_state('input_boolean.redimo_domov_rano_vecer_ticho', 'on')
             or state_attr('sensor.redimo_domov_svetla_film', 'ticho') == true }}
        then:
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_ticho
          # Do konca noci, najdlhšie desať hodín, aby dom po dobrej noci ráno nebol ticho celý deň.
          - action: input_datetime.set_datetime
            continue_on_error: true
            target:
              entity_id: input_datetime.redimo_domov_rano_vecer_ticho_do
            data:
              datetime: >-
                {%- set po = states('input_datetime.redimo_domov_noc_do') -%}
                {%- set strop = now() + timedelta(hours=10) -%}
                {%- set k = today_at(po) if po[2:3] == ':' else strop -%}
                {%- set k = k if k > now() else k + timedelta(days=1) -%}
                {{ (k if k < strop else strop).strftime('%Y-%m-%d %H:%M:%S') }}
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_rano_vecer_ticho
      - variables:
          stav: >-
            [[ otvorene() | indent(12) ]]
          otvorene_mena: >-
            [[ zoznam_otvoreneho() | trim | indent(12) ]]
          idu: >-
            [[ bezi("hraju") | trim | indent(12) ]]
          budik: >-
            [[ budik_veta() | trim | indent(12) ]]
          den_otazky: "{{ (now() - timedelta(hours=4)).strftime('%Y-%m-%d') }}"
          pred: "{{ states('input_text.redimo_domov_rano_vecer_otazky') }}"
          kolko: "{{ pred[11:] | int(0) if pred[:10] == den_otazky else 0 }}"
          opytat: >-
[% if budik %]
            {{ budik == 'Budík nie je nastavený.' and is_state('input_boolean.redimo_domov_budik_otazka', 'on') and kolko < 2 }}
[% else %]
            {{ false }}
[% endif %]
      - if: "{{ opytat }}"
        then:
          - action: input_text.set_value
            target:
              entity_id: input_text.redimo_domov_rano_vecer_otazky
            data:
              value: "{{ den_otazky ~ ' ' ~ (kolko + 1) }}"
      - variables:
          vysledok:
            ok: true
            veta: >-
              {%- from 'redimo_domov.jinja' import pocet_slovom, zoznam_slovom -%}
              {%- set svietia = zhasnut | select('is_state', 'on') | list -%}
              {%- set mrtve = svetla | select('is_state', ['unavailable', 'unknown']) | list -%}
              {%- set v = ['Dobrú noc.'] -%}
              {%- if svietia -%}{%- set v = v + ['Nepodarilo sa mi zhasnúť ' ~ pocet_slovom(svietia | length, 'svetlo', 'svetlá', 'svetiel') ~ '.'] -%}
              {%- elif zhasnut -%}{%- set v = v + ['Zhasla som svetlá.'] -%}{%- endif -%}
              {%- if mrtve -%}{%- set v = v + ['Jedno svetlo neodpovedá.' if mrtve | length == 1 else
                  'Niektoré svetlá neodpovedajú.'] -%}{%- endif -%}
              {%- if idu -%}{%- set v = v + ['Nepodarilo sa mi vypnúť: '
                  ~ zoznam_slovom(idu | map('state_attr', 'friendly_name') | map('default', 'prehrávač', true) | list) ~ '.'] -%}
              {%- elif hraju -%}{%- set v = v + ['Vypla som, čo ešte hralo.'] -%}{%- endif -%}
              {%- set ticho = stav.mlci -%}
              {%- set bez = ('jeden snímač na dverách a oknách neodpovedá' if ticho == 1 else
                  'niektoré snímače na dverách a oknách neodpovedajú') -%}
              {%- if otvorene_mena -%}{%- set v = v + ['Otvorené ostalo: ' ~ otvorene_mena ~ (', ' ~ bez if ticho else '') ~ '.'] -%}
              {%- elif ticho -%}{%- set v = v + [(bez[:1] | upper) ~ bez[1:] ~ '.'] -%}
              {%- elif stav.vsetky -%}{%- set v = v + ['Snímače nehlásia nič otvorené.'] -%}{%- endif -%}
              {%- set poplach = states.alarm_control_panel | map(attribute='state') | list -%}
              {%- if 'disarmed' in poplach -%}{%- set v = v + ['Alarm nie je zapnutý.'] -%}
              {%- elif poplach and poplach | reject('in', ['unavailable', 'unknown']) | list | length == 0 -%}
              {%- set v = v + ['Neviem zistiť, či je alarm zapnutý.'] -%}{%- endif -%}
              {{ 'Dobrú noc. Podrobnosti si skontrolujte v telefóne.' if is_state('input_boolean.redimo_domov_hostia', 'on')
                 else (v + ['Na koľkú mám nastaviť budík?' if opytat else budik]) | select | join(' ') }}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_rano_vecer_povel:
    alias: "Redimo Domov: povel na noc"
    mode: parallel
    max: 100
    sequence:
      - action: "{{ sluzba }}"
        target:
          entity_id: "{{ zariadenie }}"

  # Jeden prehrávač. Kto sa nedá zastaviť, pozastaví sa alebo vypne.
  redimo_domov_rano_vecer_stop:
    alias: "Redimo Domov: zastav prehrávač na noc"
    mode: parallel
    max: 30
    sequence:
      # Práve môže znieť poplach, aj dlhý. Prehrávač stíchne až po ňom.
      - wait_template: "{{ not is_state('script.redimo_domov_povedz', 'on') }}"
        timeout: 900
        continue_on_timeout: false
      - if: "{{ state_attr(prehravac, 'device_class') != 'tv' and states(prehravac) in ['playing', 'buffering', 'paused'] }}"
        then:
          [[ povel("media_player.media_stop", "prehravac") | trim | indent(10) ]]
          - wait_template: "{{ states(prehravac) not in ['playing', 'buffering'] }}"
            timeout: 3
            continue_on_timeout: true
          - if: "{{ states(prehravac) in ['playing', 'buffering'] }}"
            then:
              [[ povel("media_player.media_pause", "prehravac") | trim | indent(14) ]]
              - wait_template: "{{ states(prehravac) not in ['playing', 'buffering'] }}"
                timeout: 2
                continue_on_timeout: true
      - if: >-
          {%- set ostava -%}
          [[ bezi("[prehravac]" | safe) | trim | indent(10) ]]
          {%- endset -%}
          {{ ostava | trim != '[]' }}
        then:
          [[ povel("media_player.turn_off", "prehravac") | trim | indent(10) ]]

  redimo_domov_rano_vecer_koniec_noci:
    alias: "Redimo Domov: koniec nočného ticha"
    mode: single
    max_exceeded: silent
    sequence:
      - action: input_boolean.turn_off
        continue_on_error: true
        target:
          entity_id: input_boolean.redimo_domov_ticho
      - action: input_boolean.turn_off
        continue_on_error: true
        target:
          entity_id: input_boolean.redimo_domov_rano_vecer_ticho

  # Skúška nanečisto (redimo_domov_nanecisto): čo modul povie sám zajtra ráno (kedy rano) a dnes večer (kedy noc). Nič nemení,
  # podmienky sú tie isté makrá ako v automatizáciách.
  redimo_domov_rano_vecer_nanecisto:
    alias: "Redimo Domov: ráno a večer nanečisto"
    mode: parallel
    max: 5
    variables:
      # Ráno, na ktoré sa človek pýta: po polnoci to, ktoré ešte len príde. Ráno začína koncom noci.
      rano_cas: >-
        {%- set po = states('input_datetime.redimo_domov_noc_do') -%}
        {%- set den = now() if now().hour < 4 else now() + timedelta(days=1) -%}
        {{ den.strftime('%Y-%m-%d') ~ 'T' ~ (po[:5] if po[2:3] == ':' else '06:00') }}
      # Večerné pripomenutie, len keď ešte len príde.
      vecer_cas: >-
        {%- set cas = states('input_datetime.redimo_domov_rano_vecer_pripomienka_cas') -%}
        {{ now().strftime('%Y-%m-%d') ~ 'T' ~ cas[:5] if cas[2:3] == ':' and cas[:5] > now().strftime('%H:%M') else '' }}
      rano_smie: "[[ rano_smie("rano_cas") ]]"
      vecer_smie: "[[ vecer_smie("vecer_cas") ]]"
    sequence:
      - variables:
[% if budik %]
          budik: >-
            [[ budik_veta() | trim | indent(12) ]]
[% endif %]
          vysledok:
            veta: >-
              {%- from 'redimo_domov.jinja' import cas_slovom -%}
              {%- set v = [] -%}
              {%- if kedy == 'rano' -%}
[% if budik %]
              {%- set zvoni = 'zazvoní' in budik -%}
              {%- set v = [budik, ('Po budíku poviem ranný prehľad.' if rano_smie
                  else 'Ranný prehľad po budíku nepoviem, je na dnes vypnutý.') if zvoni else ''] -%}
[% else %]
              {%- set v = ['Ranný prehľad poviem na vetu dobré ráno.'] -%}
[% endif %]
              {%- elif kedy == 'noc' and vecer_cas != '' and vecer_smie -%}
              {%- set v = ['Večer ' ~ cas_slovom(vecer_cas, 'o') ~ ' pripomeniem zajtrajšok, ak na zajtra niečo je.'] -%}
              {%- endif -%}
              {{ v | select | join(' ') }}
      - stop: "Hotovo."
        response_variable: vysledok

automation:
[% if suhlas("bateria_telefonu") and roly("telefon.bateria") %]
  - id: redimo_domov_rano_vecer_bateria
    alias: "Ráno a večer: slabá batéria telefónu"
    mode: single
    triggers:
      - trigger: time_pattern
        minutes: "/15"
    variables:
      dnes: "{{ now().strftime('%Y-%m-%d') }}"
      slabe: >-
        {%- set ns = namespace(z=[]) -%}
        {%- for e in [[ roly("telefon.bateria") | y ]] if 0 <= states(e) | float(-1) <= 20 -%}
        {%- set ns.z = ns.z + [e] -%}
        {%- endfor -%}
        {{ ns.z }}
    conditions:
      - "{{ 20 <= now().hour < 22 and slabe and states('input_text.redimo_domov_rano_vecer_bateria') != dnes }}"
    actions:
      - action: script.redimo_domov_napis
        data:
          text: "Telefón má slabú batériu. Nezabudnite ho na noc nabiť."
      - action: input_text.set_value
        target:
          entity_id: input_text.redimo_domov_rano_vecer_bateria
        data:
          value: "{{ dnes }}"
[% endif %]
  - id: redimo_domov_rano_vecer_bez_budika
    alias: "Ráno bez budíka po desiatej"
    triggers:
      - trigger: time
        at: "10:00:00"
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_rano_vecer_bez_budika', 'on') }}"
      - >-
        {{ not states.input_select | selectattr('entity_id', 'search', '^input_select.redimo_domov_budik_opakovanie_')
           | rejectattr('state', 'eq', 'vypnutý') | list }}
    actions:
      - action: script.redimo_domov_rano_vecer_rano
        data:
          bez_budika: true

  - id: redimo_domov_rano_vecer_suhrn
    alias: "Večer zhrnúť dom"
    triggers:
      - trigger: time
        at: input_datetime.redimo_domov_rano_vecer_suhrn_cas
    conditions:
      - "{{ is_state('input_boolean.redimo_domov_rano_vecer_suhrn', 'on') }}"
      - "{% from 'redimo_domov.jinja' import vypnute_dnes %}{{ vypnute_dnes('vecer') != 'true' }}"
    actions:
      - variables:
          zajtra: "{{ dict() }}"
      - if: "{{ is_state('input_boolean.redimo_domov_rano_vecer_pocasie', 'on') }}"
        then:
          - action: script.redimo_domov_rano_vecer_udaje
            data:
              posun: 1
            continue_on_error: true
            response_variable: zajtra
      - variables:
          stav: >-
            [[ otvorene() | indent(12) ]]
          text: >-
            {%- set kratko = is_state('input_boolean.redimo_domov_rano_vecer_kratko', 'on') -%}
            {%- set v = [] -%}
            {%- if is_state('input_boolean.redimo_domov_rano_vecer_dom', 'on') -%}
            {%- set dom = state_attr('sensor.redimo_domov_samokontrola', 'dom') or {} -%}
            {%- set od = today_at('04:00') - timedelta(days=1 if now().hour < 4 else 0) -%}
            {%- set zaznamy = (dom.get('riadky') or []) | selectattr('cas', 'ge', od.timestamp()) | list -%}
            {%- set v = v + ['Niečo ostalo otvorené.' if stav.mena else 'Stav okien a dverí neviem overiť.'
                if stav.mlci or not stav.vsetky else 'Snímače nehlásia nič otvorené.'] -%}
            {%- if not kratko -%}
            {%- set v = v + ['Dnešný denník neviem overiť.' if not dom else
                'Dnes dom automaticky upravil osvetlenie.' if zaznamy | selectattr('co', 'in', ['light on', 'light off']) | list
                else 'V denníku sú dnes automatické zmeny.' if zaznamy else 'V denníku dnes nevidím zmeny.'] -%}
            {%- endif -%}
            {%- endif -%}
            {%- if is_state('input_boolean.redimo_domov_rano_vecer_ulohy', 'on') -%}
            {%- set n = states('todo.redimo_domov_pamat_pripomienky') | int(none) -%}
            {%- set v = v + (['Úlohy neviem overiť.'] if n is none else ['V telefóne čakajú úlohy.'] if n else []) -%}
            {%- endif -%}
            {%- if is_state('input_boolean.redimo_domov_rano_vecer_pocasie', 'on') -%}
            {%- set p = (zajtra | default({}, true)).get('pocasie') -%}
            {%- set v = v + ['Predpoveď na zajtra: ' ~ p ~ '.' if p else 'Počasie na zajtra neviem overiť.'] -%}
            {%- endif -%}
            {{ (v[:2] if kratko else v) | join(' ') }}
      - condition: template
        value_template: "{{ text != '' }}"
      [[ hlasenie("povedz", {"text": "text", "sukromne": "true", "suhrn": "true"}, automaticky=true) | trim | indent(6) ]]

[% if budik %]
  - id: redimo_domov_rano_vecer_po_budiku
    alias: "Ráno: prehľad po budíku"
    description: "Po vypnutí budíka povie ranný prehľad, raz za deň."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: event
        event_type: redimo_domov_budik_zastaveny
    conditions:
      # V jednej izbe môže zvoniť viacerým. Kým tam má niekto vstávať neskôr, prehľad počká na posledný budík, inak by ho zobudil.
      - >-
        {%- set ns = namespace(este_spi=false) -%}
        {%- set izba = trigger.event.data.get('miestnost', '') -%}
        {%- for ktory in ['', '_druhy', '_treti'] if izba -%}
        {%- set kedy = states('input_datetime.redimo_domov_budik_najblizsie_' ~ izba ~ ktory) -%}
        {%- if states('input_select.redimo_domov_budik_opakovanie_' ~ izba ~ ktory) in ['raz', 'pracovné dni', 'každý deň']
            and now().strftime('%Y-%m-%d %H:%M:%S') < kedy < now().strftime('%Y-%m-%d 12:00:00') -%}
        {%- set ns.este_spi = true -%}
        {%- endif -%}
        {%- endfor -%}
        {{ not ns.este_spi }}
      - "[[ rano_smie() ]]"
    actions:
      [[ pokusy("rano", "poslane", {"od_budika": "true", "miestnost": "trigger.event.data.get('miestnost', '')"})
         | trim | indent(6) ]]

[% endif %]
  # Ručne vypnuté ticho už domu nepatrí; keď ho človek znova zapne, ráno ho nevypne.
  - id: redimo_domov_rano_vecer_ticho_rucne
    alias: "Večer: nočné ticho vypol človek"
    description: "Keď niekto vypne tichý režim, dom si ho už neprivlastňuje."
    mode: queued
    max: 3
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: input_boolean.redimo_domov_ticho
        to: "off"
    actions:
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.redimo_domov_rano_vecer_ticho

  - id: redimo_domov_rano_vecer_noc_uplynula
    alias: "Ráno: skončiť nočné ticho"
    description: "Po skončení noci vypne tichý režim, ktorý zapla dobrá noc. Dobehne aj po reštarte."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        event: start
    conditions:
      - >-
        {%- set k = states('input_datetime.redimo_domov_rano_vecer_ticho_do') -%}
        {{ is_state('input_boolean.redimo_domov_rano_vecer_ticho', 'on') and k[4:5] == '-'
           and now().strftime('%Y-%m-%d %H:%M:%S') >= k }}
    actions:
      - action: script.redimo_domov_rano_vecer_koniec_noci

  - id: redimo_domov_rano_vecer_pripomienka
    alias: "Večer: pripomenúť zajtrajšok"
    description: "V nastavenom čase povie zajtrajší program, počasie a budík. Keď na zajtra nič nie je, mlčí."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time
        at: input_datetime.redimo_domov_rano_vecer_pripomienka_cas
      - trigger: homeassistant
        event: start
    conditions:
      - >-
        {%- set cas = states('input_datetime.redimo_domov_rano_vecer_pripomienka_cas') -%}
        {%- if is_state('input_boolean.redimo_domov_rano_vecer_pripomienka', 'on') and cas[2:3] == ':' -%}
        {%- set t = today_at(cas) -%}
        {%- set t = t if t <= now() else t - timedelta(days=1) -%}
        {%- set bolo = states('input_datetime.redimo_domov_rano_vecer_pripomenute') -%}
        {{ now().timestamp() - t.timestamp() < 7200
           and (bolo[4:5] != '-' or bolo < t.strftime('%Y-%m-%d %H:%M:%S')) }}
        {%- else -%}false{%- endif -%}
      - "[[ vecer_smie() ]]"
    variables:
      # Po polnoci je „zajtra“ ešte ráno, ktoré príde po tejto noci.
      posun: "{{ 1 if now().hour >= 4 else 0 }}"
    actions:
      [[ pokusy("zajtra", "pripomenute", {"posun": "posun"}) | trim | indent(6) ]]

intent_script:
  RedimoDomovRanoVecerRano:
    action:
      - action: script.redimo_domov_rano_vecer_rano
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Dobré ráno. Prehľad sa mi nepodarilo pripraviť.' }}"
  RedimoDomovRanoVecerZopakuj:
    action:
      - action: script.redimo_domov_rano_vecer_rano
        data:
          zopakovat: true
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Prehľad sa mi nepodarilo pripraviť.' }}"
  RedimoDomovRanoVecerNoc:
    action:
      - action: script.redimo_domov_rano_vecer_noc
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Dobrú noc. Dom sa mi nepodarilo pripraviť na noc.' }}"
