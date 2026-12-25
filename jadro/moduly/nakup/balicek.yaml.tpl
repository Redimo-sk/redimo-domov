[# Nákupný zoznam je obyčajný zoznam úloh Home Assistanta, človek ho vidí a mení aj v aplikácii. Založí ho krok 09-moduly
   (kardea_ha_pripomienky.py). #]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[% set skuste = ("Skúste to o chvíľu." if vykanie else "Skús to o chvíľu.") | safe %]
[% set povedzte = ("Povedzte" if vykanie else "Povedz") | safe %]
[% set ZOZNAM = "todo.redimo_domov_nakup_zoznam" %]
[% set NEOZYVA = "Nákupný zoznam sa mi neozýva" | safe %]
[# Z vyslovenej vety Home Assistant čiarky vynechá: „mlieko chlieb a vajcia“. Tieto slová sú každé samostatná vec, preto sa
   zoznam z nich rozdelí. Čo tu nie je, ostane pokope, napríklad „toaletný papier“ alebo „kokosové mlieko“. #]
[% set BEZNE = [
  "mlieko mlieka chlieb chleba chleby chlebov rozok rozky rozkov zemle zemli pecivo peciva maslo masla vajce vajcia vajec",
  "syr syra syry sunka sunku sunky salama salamu salamy klobasa klobasu klobasy parky parkov maso masa kura kurca ryba",
  "rybu ryby jogurt jogurty jogurtov tvaroh tvarohu tvarohy smotana smotanu smotany zemiaky zemiakov cibula cibulu cibule",
  "cesnak cesnaku mrkva mrkvu mrkvy paprika papriku papriky paradajky paradajok uhorka uhorku uhorky uhoriek salat",
  "kapusta kapustu kapusty jablka jablk hrusky hrusiek banany bananov citron citrony pomarance pomarancov hrozno hrozna",
  "ryza ryzu ryze cestoviny cestovin muka muku muky cukor cukru sol soli olej oleja ocot octu korenie kava kavu kavy caj",
  "caju caje cokolada cokoladu cokolady med medu dzem dzemu orechy orechov voda vodu vody mineralka mineralku mineralky",
  "dzus dzusu dzusy pivo piva vino vina mydlo mydla sampon utierky servitky plienky sviecky baterky"
] | join(" ") | replace(" ", "|") | safe %]
[# Množstvo patrí k veci, ktorá za ním nasleduje: „dve kilá zemiakov chlieb“. #]
[% set MNOZSTVO = [
  "[0-9]+(?:kg|g|l|ml|ks)? jeden jedna jednu jedno dva dve tri styri pat sest sedem osem devat desat pol tucet par kilo",
  "kila kil kg deka dkg g gramov liter litra litre litrov l balenie balenia baleni balik balicek balicky flasa flasu",
  "flase krabica krabicu krabice vrecko vrecka sacok kus kusy kusov ks"
] | join(" ") | replace(" ", "|") | safe %]
[# Slovo w bez pádovej koncovky: „zemiaky“ a „zemiakov“, „paradajky“ a „paradajok“ sú to isté, „mäso“ a „maslo“ nie. Tvary, ktoré
   sa menia inak, sú vypísané. #]
[% macro kmen(w) %]
({'chlieb': 'chleb', 'vajec': 'vajc', 'cukor': 'cukr', 'ocot': 'oct'}.get([[ w ]], [[ w ]])
 | regex_replace('(?<=...)(?:ie|o)k$', 'k') | regex_replace('(?<=...)(?:ov|eho|iho|ej|ych|ich|ia|ie|iu|[aeiouy])$', ''))
[%- endmacro %]
[% macro nacitaj() %]
- action: todo.get_items
  continue_on_error: true
  target:
    entity_id: [[ ZOZNAM ]]
  data:
    status: [needs_action]
  response_variable: uloha
- variables:
    treba: >-
      {{ (uloha.get('[[ ZOZNAM ]]') or {}).get('items') or [] if uloha is defined and uloha is mapping else [] }}
[%- endmacro %]
[# Veci z vety v premennej veci: oddelí ich čiarka, „a“, alebo sa rozdelia bežné veci z BEZNE. Tú istú vec vráti raz. #]
[% macro rozdel() %]
{%- set ns = namespace(z=[], mam=[]) -%}
{%- set text = veci | default('', true) | string | regex_replace('[{}<>\\[\\]|]', ' ') | trim -%}
{%- for cast in (text | regex_replace('\\s*[,;\\n]\\s*|\\s+(?:(?:a|aj|ešte|tiež|plus)\\s+)+', '|')).split('|') -%}
{%- set cast = cast | regex_replace('^\\s*(?:(?:a|aj|ešte|tiež|nejaký|nejakú|nejaké)\\s+)+|[\\s.!?]+$', '') | trim -%}
{%- set slova = cast.split() -%}
{%- set b = namespace(bezne=slova | length > 1, veci=[], pred=[]) -%}
{%- for s in slova -%}
{%- if s | slugify | regex_match('^(?:[[ MNOZSTVO ]])$') -%}{%- set b.pred = b.pred + [s] -%}
{%- elif s | slugify | regex_match('^(?:[[ BEZNE ]])$') -%}
{%- set b.veci = b.veci + [(b.pred + [s]) | join(' ')] -%}{%- set b.pred = [] -%}
{%- else -%}{%- set b.bezne = false -%}{%- endif -%}
{%- endfor -%}
{%- for v in (b.veci if b.bezne and not b.pred else [cast])
    if v | slugify | length > 1 and v | length <= 80 and v | slugify not in ns.mam -%}
{%- set ns.z = ns.z + [v] -%}{%- set ns.mam = ns.mam + [v | slugify] -%}
{%- endfor -%}
{%- endfor -%}
{{ ns.z[:30] }}
[%- endmacro %]
# Modul nakup, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
script:
  redimo_domov_nakup_pridaj:
    alias: "Pridaj na nákup"
    description: >-
      Zapíše jednu alebo viac vecí na nákupný zoznam domácnosti. Použi ho, len keď o to človek požiadal. Čo na zozname už je,
      druhýkrát nepridá. Vráti vetu, čo zapísal, tú povedz.
    icon: mdi:cart-plus
    mode: queued
    max: 10
    fields:
      veci:
        name: "Čo kúpiť"
        description: "Veci oddelené čiarkou, aj s množstvom, ak ho človek povedal."
        required: true
        example: "mlieko, dva chleby"
        selector:
          text:
    variables:
      chcem: >-
        [[ rozdel() | trim | indent(8) ]]
    sequence:
      - if: "{{ not chcem }}"
        then:
          - variables:
              vysledok:
                ok: false
                veta: "Nerozumela som, čo mám zapísať. [[ povedzte ]] napríklad: pridaj mlieko na nákup."
          - stop: "Nedá sa."
            response_variable: vysledok
      [[ nacitaj() | trim | indent(6) ]]
      - variables:
          mala: "{{ treba | map(attribute='summary') | map('slugify') | list }}"
      - repeat:
          for_each: "{{ chcem }}"
          sequence:
            - if: "{{ uloha is defined and repeat.item | slugify not in mala }}"
              then:
                - action: todo.add_item
                  continue_on_error: true
                  target:
                    entity_id: [[ ZOZNAM ]]
                  data:
                    item: "{{ repeat.item }}"
      [[ nacitaj() | trim | indent(6) ]]
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
            {%- set su = treba | map(attribute='summary') | map('slugify') | list -%}
            {%- set ns = namespace(nove=[], boli=[], zle=[]) -%}
            {%- for v in chcem -%}
            {%- if v | slugify in mala -%}{%- set ns.boli = ns.boli + [v] -%}
            {%- elif v | slugify in su -%}{%- set ns.nove = ns.nove + [v] -%}
            {%- else -%}{%- set ns.zle = ns.zle + [v] -%}{%- endif -%}
            {%- endfor -%}
            {%- set vety = ['Na nákup som zapísala: ' ~ zoznam_slovom(ns.nove) ~ '.'] if ns.nove else [] -%}
            {%- set vety = vety + ['Na zozname už je: ' ~ zoznam_slovom(ns.boli) ~ '.'] if ns.boli else vety -%}
            {%- set vety = vety + ['[[ NEOZYVA ]], nič som nezapísala. [[ skuste ]]'] if ns.zle and not ns.nove
                else (vety + ['Nepodarilo sa zapísať: ' ~ zoznam_slovom(ns.zle) ~ '.'] if ns.zle else vety) -%}
            {{ {'ok': not ns.zle, 'pridane': ns.nove, 'veta': vety | join(' ')} }}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_nakup_zoznam:
    alias: "Čo treba kúpiť"
    description: "Vráti vetu o tom, čo je na nákupnom zozname domácnosti. Použi, len keď sa na to človek pýta."
    icon: mdi:cart-outline
    mode: queued
    max: 5
    sequence:
      [[ nacitaj() | trim | indent(6) ]]
      - variables:
          vysledok:
            ok: "{{ uloha is defined }}"
            pocet: "{{ treba | length }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import zoznam_slovom, pocet_slovom -%}
              {%- set v = treba | map(attribute='summary') | list -%}
              {%- if uloha is not defined -%}[[ NEOZYVA ]]. [[ skuste ]]
              {%- elif not v -%}Nákupný zoznam je prázdny.
              {%- elif v | length <= 12 -%}Treba kúpiť: {{ zoznam_slovom(v) }}.
              {%- else -%}Na zozname je {{ pocet_slovom(v | length, 'vec', 'veci', 'vecí', 'z') }}. Posledné sú:
              {{- ' ' ~ zoznam_slovom(v[-12:]) }}.
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_nakup_kupene:
    alias: "Odškrtni z nákupu"
    description: >-
      Odškrtne z nákupného zoznamu, čo už je kúpené alebo netreba. Použi ho, len keď to človek povedal. Na celý zoznam daj do
      poľa slovo všetko. Vráti vetu, ako to dopadlo, tú povedz.
    icon: mdi:cart-check
    mode: queued
    max: 10
    fields:
      veci:
        name: "Čo je kúpené"
        description: "Veci oddelené čiarkou, alebo slovo všetko."
        required: true
        example: "mlieko, chlieb"
        selector:
          text:
    variables:
      chcem: >-
        [[ rozdel() | trim | indent(8) ]]
      vsetko: "{{ veci | default('', true) | slugify in ['vsetko', 'cely_zoznam', 'cely_nakup'] }}"
    sequence:
      [[ nacitaj() | trim | indent(6) ]]
      - variables:
          # Najprv presne tá istá vec, potom rovnaké slová bez pádovej koncovky, aby „múka“ našla „múku“. Keď sedí viac vecí alebo
          # sa slovo len podobne začína, neodškrtne nič a opýta sa.
          n: >-
            {%- set ns = namespace(je=[], viac=[], neni=[]) -%}
            {%- for v in ([] if vsetko else chcem) -%}
            {%- set presne = treba | selectattr('summary', 'defined') | list -%}
            {%- set m = namespace(z=[], asi=[]) -%}
            {%- for t in presne if t.summary | slugify == v | slugify -%}{%- set m.z = [t] -%}{%- endfor -%}
            {%- for t in (presne if not m.z else []) -%}
            {%- set zhoda = namespace(n=0, asi=0) -%}
            {%- set slova = (v | slugify).split('_') -%}
            {%- for s in slova -%}
            {%- set je = namespace(ano=false, asi=false) -%}
            {%- for w in (t.summary | slugify).split('_') -%}
            {%- if [[ kmen("w") | trim | indent(12) ]] == [[ kmen("s") | trim | indent(12) ]] -%}
            {%- set je.ano = true -%}{%- endif -%}
            {%- set d = [3, ([w | length, s | length] | min) - 2] | max -%}
            {%- if w[:d] == s[:d] and -4 < w | length - s | length < 4 -%}{%- set je.asi = true -%}{%- endif -%}
            {%- endfor -%}
            {%- set zhoda.n = zhoda.n + (1 if je.ano else 0) -%}
            {%- set zhoda.asi = zhoda.asi + (1 if je.ano or je.asi else 0) -%}
            {%- endfor -%}
            {%- if zhoda.n == slova | length -%}{%- set m.z = m.z + [t] -%}
            {%- elif zhoda.asi == slova | length -%}{%- set m.asi = m.asi + [t.summary] -%}{%- endif -%}
            {%- endfor -%}
            {%- if m.z | length == 1 -%}{%- set ns.je = ns.je + m.z -%}
            {%- elif m.z -%}{%- set ns.viac = ns.viac + m.z | map(attribute='summary') | list -%}
            {%- else -%}{%- set ns.viac = ns.viac + m.asi -%}{%- set ns.neni = ns.neni + [v] -%}{%- endif -%}
            {%- endfor -%}
            {%- set viac = ns.viac | reject('in', ns.je | map(attribute='summary') | list) | unique | list -%}
            {{ {'je': treba if vsetko else ns.je, 'viac': viac, 'neni': ns.neni} }}
      - repeat:
          for_each: "{{ n.je | map(attribute='uid') | unique | list }}"
          sequence:
            - action: todo.update_item
              continue_on_error: true
              target:
                entity_id: [[ ZOZNAM ]]
              data:
                item: "{{ repeat.item }}"
                status: completed
      - variables:
          predtym: "{{ treba | length }}"
      [[ nacitaj() | trim | indent(6) ]]
      - variables:
          vysledok: >-
            {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
            {%- set ostali = treba | map(attribute='uid') | list -%}
            {%- set hotove = n.je | rejectattr('uid', 'in', ostali) | map(attribute='summary') | unique | list -%}
            {%- set zle = n.je | length > 0 and not hotove -%}
            {%- if uloha is not defined or zle -%}{%- set vety = ['[[ NEOZYVA ]], nič som neodškrtla. [[ skuste ]]'] -%}
            {%- elif predtym == 0 -%}{%- set vety = ['Nákupný zoznam je prázdny.'] -%}
            {%- elif not vsetko and not chcem -%}{%- set vety = ['Nerozumela som, čo mám odškrtnúť.'] -%}
            {%- else -%}
            {%- set vety = ['Odškrtla som: ' ~ zoznam_slovom(hotove) ~ '.'] if hotove else [] -%}
            {%- set vety = vety + ['Na zozname je ' ~ zoznam_slovom(n.viac) ~ '. [[ povedzte ]] to celým názvom.'] if n.viac else vety -%}
            {%- set vety = vety + ['Na zozname nemám: ' ~ zoznam_slovom(n.neni) ~ '.'] if n.neni else vety -%}
            {%- set vety = vety + ['Na zozname už nič neostalo.'] if hotove and not ostali else vety -%}
            {%- endif -%}
            {{ {'ok': hotove | length > 0, 'odskrtnute': hotove, 'veta': vety | join(' ')} }}
      - stop: "Hotovo."
        response_variable: vysledok

automation:
  - id: redimo_domov_nakup_upratanie
    alias: "Nákup: kúpené veci"
    description: "V noci odstráni zo zoznamu odškrtnuté veci. Dovtedy sa dajú vrátiť v aplikácii."
    mode: single
    triggers:
      - trigger: time
        at: "03:25:00"
    actions:
      - action: todo.remove_completed_items
        continue_on_error: true
        target:
          entity_id: [[ ZOZNAM ]]

intent_script:
[% for zamer, skript, pole in [("Pridaj", "pridaj", True), ("Zoznam", "zoznam", False), ("Kupene", "kupene", True)] %]
  RedimoDomovNakup[[ zamer ]]:
    action:
      - action: script.redimo_domov_nakup_[[ skript ]]
[% if pole %]
        data:
          veci: "{{ veci }}"
[% endif %]
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else '[[ NEOZYVA ]].' }}"
[% endfor %]
