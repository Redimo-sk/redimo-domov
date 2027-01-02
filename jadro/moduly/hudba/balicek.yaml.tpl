[# Hudba. Modul má záznam ku každému reproduktoru, na ktorom niečo pustil. Miestnosť je len cesta k reproduktoru, lebo dve
   miestnosti môžu mať spoločný.

   sensor.redimo_domov_hudba_stav, atribút prehravace, reproduktor -> záznam:
     druh, stanica  radio alebo hudba, id stanice
     spolu          značka jedného spustenia, majú ju všetky reproduktory, ktoré hrajú to isté
     stav           pusta (ešte nie je isté, že hrá), hra, stoji (pozastavil ju človek), konci
     od, naposledy  kedy sa zmenil stav a kedy do hudby naposledy zasiahol človek; vypnut_o je čas z „vypni o pol hodiny“
     obsah          čo prehrávač hlásil, keď začal hrať; keď hlási iné, pustil to niekto iný
     nazov, posledne, strop  pesnička, pesničky, ktoré už boli, a či sa tejto noci už použil nočný strop
   Atribút stisene, reproduktor -> hlasitosť pred rozhovorom a počas neho.

   Mení ich udalosť redimo_domov_hudba_zapis. S ak_spolu platí zmena len pre záznam, ktorý tú značku ešte má, preto povel
   človeka vždy vyhrá nad púšťaním, ktoré ešte beží. #]
[% set h = namespace(izby={}, repy={}, saty={}, zvonenia=[], zdroj=[], stanice={}, mena=[], chyby=[]) %]
[% for m in profil.miestnosti %]
[% set _ = h.izby.update({m.id: {"kde": m.kde, "oblast": m.oblast_ha or "", "rep": m.reproduktor or ""}}) %]
[% if m.reproduktor and m.reproduktor not in h.repy %]
[% set _ = h.repy.update({m.reproduktor: {"izba": m.id, "kde": m.kde}}) %]
[% endif %]
[# Televízor, na ktorom hrá aj hudba, pri rozhovore stišuje modul tv. Dva moduly naraz by si hlasitosť prepisovali. #]
[% if m.reproduktor and m.satelit and not (modul("tv") and m.reproduktor in roly("tv.televizory")) %]
[% set _ = h.saty.update({m.satelit: m.reproduktor}) %]
[% endif %]
[% endfor %]
[% set skupina = rola("hudba.skupina") or "" %]
[% set jednotlive = h.repy | list | reject("eq", skupina) | list %]
[% if skupina %]
[% set _ = h.repy.update({skupina: {"izba": "dom", "kde": "všade"}}) %]
[% endif %]
[% macro cleny() %]
((state_attr('[[ skupina ]]', 'entity_id') or state_attr('[[ skupina ]]', 'group_members') or [[ jednotlive | y ]]) | select('in', [[ jednotlive | y ]]) | unique | list)
[% endmacro %]
[% macro clenovia(zoznam) %]
[% if skupina %]
(([[ zoznam ]] | reject('eq', '[[ skupina ]]') | list + ([[ cleny() | trim | replace('\n', ' ') ]] if '[[ skupina ]]' in [[ zoznam ]] else [])) | unique | list)
[% else %][[ zoznam ]][% endif %]
[% endmacro %]
[# Prepínače „práve zvoní“ z modulu budik, ten má pre každý reproduktor z roly tri. #]
[% if modul("budik") %]
[% for e in roly("budik.reproduktor") %]
[% set m = (profil.miestnosti | selectattr("reproduktor", "equalto", e) | list + [none])[0] %]
[% for ktory in ["", "_druhy", "_treti"] %]
[% set _ = h.zvonenia.append("input_boolean.redimo_domov_budik_zvoni_" ~ (m.id if m else "r_" ~ e.split(".")[1]) ~ ktory) %]
[% endfor %]
[% endfor %]
[% endif %]
[% set zvonenia = "['" ~ h.zvonenia | join("', '") ~ "']" if h.zvonenia else "[]" %]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[# Id staníc sú rovnaké ako vo vety.yaml.tpl. Záložná adresa je tá istá bez šifrovania, niektoré prehrávače ho nezvládnu. #]
[% set predvolene = [
  ("slovensko", "Rádio Slovensko", "icecast.stv.livebox.sk/slovensko_128.mp3"),
  ("regina", "Rádio Regina", "icecast.stv.livebox.sk/regina-ba_128.mp3"),
  ("devin", "Rádio Devín", "icecast.stv.livebox.sk/devin_128.mp3"),
  ("fm", "Rádio FM", "icecast.stv.livebox.sk/fm_128.mp3"),
  ("expres", "Rádio Expres", "stream.bauermedia.sk/128.mp3"),
  ("europa2", "Európa 2", "stream.bauermedia.sk/europa2.mp3"),
  ("melody", "Rádio Melody", "stream.bauermedia.sk/melody-hi.mp3"),
  ("rock", "Rádio Rock", "stream.bauermedia.sk/rock-hi.mp3"),
  ("fun", "Fun rádio", "stream.funradio.sk:8000/fun128.mp3"),
  ("vlna", "Rádio Vlna", "stream.radiovlna.sk/vlna-hi.mp3")
] %]
[# Stanica domácnosti nahradí predvolenú, ktorá má rovnaké id alebo meno. #]
[% for s in profil.udaje("hudba").get("stanice", []) %]
[% set s = s if s is mapping else {} %]
[% set adresy = s.get("adresy", []) %]
[% set adresy = ([adresy] if adresy is string else adresy) | list %]
[% set _ = h.zdroj.append({"id": s.get("id", "") ~ "", "meno": (s.get("meno", "") ~ "") | trim, "adresy": adresy[:2]}) %]
[% endfor %]
[% set vlastne = h.zdroj | map(attribute="id") | list + h.zdroj | map(attribute="meno") | map("lower") | list %]
[% for id, meno, cesta in predvolene if id not in vlastne and meno | lower not in vlastne %]
[% set _ = h.zdroj.append({"id": id, "meno": meno, "adresy": ["https://" ~ cesta, "http://" ~ cesta]}) %]
[% endfor %]
[% for s in h.zdroj %]
[% set zle = namespace(je=not s.id[:1].isalpha() or not s.meno or not s.adresy or s.id in h.stanice or s.meno in h.mena) %]
[% for z in s.id if z not in "abcdefghijklmnopqrstuvwxyz0123456789_" %][% set zle.je = true %][% endfor %]
[% for a in s.adresy if not (a is string and a.startswith(("https://", "http://"))) %][% set zle.je = true %][% endfor %]
[% if zle.je %]
[% set _ = h.chyby.append("V súbore moduly/hudba.json opravte stanicu „" ~ (s.meno or s.id or "bez mena") ~ "“: potrebuje " ~
     "vlastné meno, vlastné id z malých písmen bez diakritiky a číslic, ktoré sa začína písmenom, a aspoň jednu adresu. " ~
     "Adresa sa začína https:// alebo http://.") %]
[% else %]
[# co je štvrtý pád do vety „Púšťam …“: Rádio Expres, ale stanicu Európa 2. #]
[% set co = s.meno if "rádio" in s.meno | lower else "stanicu " ~ s.meno %]
[% set _ = h.stanice.update({s.id: {"meno": s.meno, "co": co, "adresy": s.adresy}}) %]
[% set _ = h.mena.append(s.meno) %]
[% endif %]
[% endfor %]
[# --- Výrazy pre šablóny Home Assistanta. Argument je meno premennej. --- #]
[% macro zaznamy() %](state_attr('sensor.redimo_domov_hudba_stav', 'prehravace') or {})[% endmacro %]
[% macro zaznam(rep) %]([[ zaznamy() ]].get([[ rep ]]) or {})[% endmacro %]
[% macro stisene() %](state_attr('sensor.redimo_domov_hudba_stav', 'stisene') or {})[% endmacro %]
[% macro hra(rep) %](states([[ rep ]]) in ['playing', 'buffering'])[% endmacro %]
[# Na reproduktore znie niečo iné, než pustil modul. Kto obsah nehlási, o tom sa to nevie. #]
[% macro ine(rep) %]([[ moj(rep) ]] and state_attr([[ rep ]], 'media_content_id') not in [none, '', [[ moj(rep) ]]])[% endmacro %]
[% macro moj(rep) %][[ zaznam(rep) ]].get('obsah')[% endmacro %]
[# Pozná prehrávač povel? Čísla sú príznaky Home Assistanta: 1 pauza, 4 hlasitosť, 256 vypnúť, 4096 zastaviť, 131072 prechádzať
   médiá, 1048576 vložiť hlásenie do hudby. #]
[% macro vie(rep, povel) %](state_attr([[ rep ]], 'supported_features') | int(0) | bitwise_and([[ povel ]]) > 0)[% endmacro %]
[% macro strop() %](states('input_number.redimo_domov_hudba_strop') | float(25) / 100)[% endmacro %]
[% macro povedz_ide() %]is_state('script.redimo_domov_povedz', 'on')[% endmacro %]
[# Môže práve dom hovoriť cez tento reproduktor? Z toho, čo prehrávač hlási, sa to nepozná: hlas sa môže ešte len načítavať. #]
[% macro hlasi(rep) %]([[ povedz_ide() ]] and [[ hra(rep) ]])[% endmacro %]
[% macro zvoni() %]([[ zvonenia | safe ]] | select('is_state', 'on') | list | length > 0)[% endmacro %]
[# Reproduktory, na ktorých práve hrá budík. Vedie si ich modul budik. #]
[% macro budiace() %][% if h.zvonenia %]([[ budik_hra() ]] if [[ zvoni() ]] else [])[% else %][][% endif %][% endmacro %]
[% macro budik_hra() %]
(state_attr('sensor.redimo_domov_budik_predtym', 'povodne') or {}).values() | map('list') | sum(start=[])
[%- endmacro %]
[# Reproduktory z ciele, kde toto spustenie ešte čaká, či bude hrať. #]
[% macro cakaju(ciele) %]([[ ciele ]] | select('in', [[ pustane() ]]) | list)[% endmacro %]
[% macro pustane() %]
[[ zaznamy() ]].items() | selectattr('1.spolu', 'eq', spolu) | selectattr('1.stav', 'eq', 'pusta') | map(attribute=0) | list
[%- endmacro %]
[% macro kde_slovom(kto) %]zoznam_slovom(REPY.items() | selectattr(0, 'in', [[ kto ]]) | map(attribute='1.kde'))[% endmacro %]
[% macro neodpovedaju(kto) %]
{{ 'Reproduktor' if [[ kto ]] | length == 1 else 'Reproduktory' }} {{ [[ kde_slovom(kto) ]] }}
{{- ' neodpovedá.' if [[ kto ]] | length == 1 else ' neodpovedajú.' }}
[%- endmacro %]
[# Text šablóny: tie reproduktory zo zoznamu, pre ktoré platí podmienka. Reproduktor je v nej rep. #]
[% macro vyber(zoznam, ak) %]
{%- set ns = namespace(z=[]) -%}
{%- for rep in [[ zoznam | safe ]] if [[ ak | safe ]] -%}{%- set ns.z = ns.z + [rep] -%}{%- endfor -%}
{{ ns.z }}
[% endmacro %]
[% macro film(zoznam, opatrne) %]
{%- from 'redimo_domov.jinja' import pozera_sa -%}
{%- set ns = namespace(blok=false) -%}
{%- for r in [[ clenovia(zoznam) | trim ]] -%}
{%- set oblast = ([[ h.izby | y ]].values() | selectattr('rep', 'eq', r) | map(attribute='oblast') | first | default('')) or area_id(r) -%}
{%- if pozera_sa(oblast, [[ opatrne | safe ]]) | trim == 'true' -%}{%- set ns.blok = true -%}{%- endif -%}
{%- endfor -%}
{{ ns.blok }}
[% endmacro %]
[% macro kontrola_filmu() %]
[% if suhlas("tv_pozeranie") and modul("tv") %]
- variables:
    film: >-
      [[ film("repy", "automaticky | default(false)") | trim | indent(6) ]]
    chyba: "{{ 'Na televízore tam niečo hrá. Hudbu môžem pustiť v inej izbe.' if film else '' }}"
[[ ak_chyba() ]]
[% endif %]
[% endmacro %]
[% macro hraju_a_vedia(zoznam, povel) %][[ vyber(zoznam, hra("rep") ~ " and " | safe ~ vie("rep", povel)) ]][% endmacro %]
[# --- Kroky skriptov, vkladajú sa ako zapis("repy", "none") | indent(n). --- #]
[# Rovnaká zmena pre všetky reproduktory zo zoznamu komu, none záznam zmaže. #]
[% macro zapis(komu, zmena, spolu="", kam="prehravace") %]
- event: redimo_domov_hudba_zapis
  event_data:
    [[ kam ]]: "{{ dict.fromkeys([[ komu | safe ]], [[ zmena | safe ]]) }}"
[% if spolu %]
    ak_spolu: "{{ [[ spolu ]] }}"
[% endif %]
[% endmacro %]
[# Každý reproduktor dostane povel zvlášť a na pozadí, aby pokazený nezdržal ani nezastavil ostatné. #]
[% macro povel(komu, sluzba, udaje="{}") %]
- repeat:
    for_each: "{{ [[ komu | safe ]] }}"
    sequence:
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_hudba_povel
        data:
          variables:
            rep: "{{ repeat.item }}"
            sluzba: [[ sluzba | safe ]]
            udaje: "{{ [[ udaje | safe ]] }}"
[% endmacro %]
[# Keď dom v noci utíchne a v tichom režime stíši reproduktory, ktoré sú nad stropom, raz za noc. Nikdy nezosilní. #]
[% macro na_strop(komu) %]
- variables:
    strop: "{{ [[ strop() ]] }}"
    nad_stropom: >-
      {%- from 'redimo_domov.jinja' import dom_spi -%}
      {%- set ns = namespace(z=[]) -%}
      {%- for rep in [[ clenovia(komu) | trim ]] if dom_spi() == 'true' and not [[ zaznam("rep") ]].get('strop')
          and state_attr(rep, 'volume_level') | float(0) > strop + 0.01 -%}{%- set ns.z = ns.z + [rep] -%}{%- endfor -%}
      {{ ns.z }}
[[ povel("nad_stropom", "media_player.volume_set", "{'volume_level': strop}") ]]
[%- endmacro %]
[# Kým sa hudba púšťala, človek ju zastavil. Prehrávač ju mohol dostať skôr, preto sa zastaví, len čo sa ozve. #]
[% macro zastav_zrusene() %]
- variables:
    zrusene: >-
      {%- set ns = namespace(z=[]) -%}
      {%- for rep in ciele if [[ zaznam("rep") ]].get('stav', 'konci') == 'konci' and [[ hra("rep") ]]
          and rep not in [[ budiace() ]] -%}{%- set ns.z = ns.z + [rep] -%}{%- endfor -%}
      {{ ns.z }}
- if: "{{ zrusene | length > 0 }}"
  then:
    - action: script.turn_on
      target:
        entity_id: script.redimo_domov_hudba_skonci
      data:
        variables:
          repy: "{{ zrusene }}"
          aj_cudzie: true
[% endmacro %]
[% macro ak_chyba() %]
- if: "{{ chyba != '' }}"
  then:
    - variables:
        vysledok:
          odpoved: "{{ chyba }}"
    - stop: "Nejde to."
      response_variable: vysledok
[% endmacro %]
[% macro pocka_na_hlasenie() %]
- wait_template: "{{ not [[ povedz_ide() ]] }}"
  timeout: 300
  continue_on_timeout: true
[% endmacro %]
[# Začiatok skriptov pre hlas a AI: ktorých reproduktorov sa povel týka (repy) a ako sa tá miestnosť povie (kde). #]
[% macro zaciatok(hrajuce) %]
- action: script.redimo_domov_hudba_kde
  data:
    miestnost: "{{ miestnost | default('', true) }}"
    odkial: "{{ odkial | default('', true) }}"
    hrajuce: [[ hrajuce ]]
  response_variable: ciel
- variables:
    repy: "{{ ciel.repy }}"
    kde: "{{ ciel.kde }}"
    teraz: "{{ now().timestamp() | int }}"
    chyba: >-
      {{ ciel.chyba or ([[ ("Práve zvoní budík. " ~ ("Vypnete" if vykanie else "Vypneš") ~ " ho vetou: vypni budík.") | y ]]
         if ciel.repy | select('in', [[ budiace() ]]) | list else '') }}
[[ ak_chyba() ]]
[%- endmacro %]
[% macro polia_miesta() %]
miestnost:
  name: "Miestnosť"
  description: [[ ("Id miestnosti alebo dom pre celý dom. Prázdne, keď ju človek nepovedal. Reproduktor má: " ~
                   (h.repy.values() | map(attribute="izba") | join(", ") or "žiadna") ~ ".") | y ]]
  example: "dom"
  selector:
    text:
odkial:
  name: "Odkiaľ povel prišiel"
  description: "Id oblasti Home Assistanta, v ktorej človek povel povedal. Prázdne, keď nie je známa."
  selector:
    text:
[% endmacro %]
[# Vyberie, čo sa bude hrať, zapíše to a pustí na pozadí. Berie repy, druh, stanica, spolu a naviac, čo sa ešte zapíše. #]
[% macro pusti(naviac, ak_spolu="") %]
[% set zaznam = "dict({'druh': druh, 'stanica': stanica, 'spolu': spolu, 'stav': 'pusta', 'od': now().timestamp() | int, " ~
                "'obsah': '', 'nazov': ''}, **" ~ naviac ~ ")" %]
[[ zapis("repy", zaznam, ak_spolu) | trim ]]
- action: script.turn_on
  target:
    entity_id: script.redimo_domov_hudba_hraj
  data:
    variables:
      repy: "{{ repy }}"
      druh: "{{ druh }}"
      stanica: "{{ stanica }}"
      spolu: "{{ spolu }}"
      polozky: "{{ vybrane.polozky }}"
      bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
      automaticky: [[ "true" if ak_spolu else '"{{ automaticky | default(false) }}"' | safe ]]
[%- endmacro %]
[# Reproduktory z plánu hlasitosti, ktoré ešte nehlásia, čo mali nastaviť. Hrubý krok hlasitosti nevadí. #]
[% macro nezmenene() %]
{%- set ns = namespace(z=[]) -%}
{%- for rep, h in plan.h.items() if (state_attr(rep, 'volume_level') | float(9) - h) | abs > 0.05 -%}
{%- set ns.z = ns.z + [rep] -%}
{%- endfor -%}
[% endmacro %]
# Modul hudba, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
[# Neznámy kľúč zastaví nasadenie a jeho text sa vypíše, tak sa človek dozvie, čo opraviť. #]
[% for chyba in h.chyby %]
# [[ {}[chyba] ]]
[% endfor %]
input_select:
  redimo_domov_hudba_stanica:
    name: "Obľúbená stanica"
    icon: mdi:radio
    options: [[ h.mena | y ]]

input_number:
  redimo_domov_hudba_strop:
    name: "Najvyššia hlasitosť v noci"
    icon: mdi:volume-low
    min: 5
    max: 100
    step: 5
    unit_of_measurement: "%"
    mode: slider
  redimo_domov_hudba_minuty:
    name: "Skončiť bez zásahu po"
    icon: mdi:timer-off-outline
    min: 15
    max: 720
    step: 15
    unit_of_measurement: min
    mode: box

# Čo modul pustil a kde je hudba stíšená kvôli rozhovoru. Prežije reštart. Človek to nenastavuje.
template:
  - triggers:
      - trigger: event
        event_type: redimo_domov_hudba_zapis
    sensor:
      - name: "Redimo Domov hudba stav"
        unique_id: redimo_domov_hudba_stav
        icon: mdi:music
        state: "{{ now().isoformat() }}"
        attributes:
          pokracovanie: >-
            {{ trigger.event.data.get('pokracovanie', this.attributes.get('pokracovanie') or {}) }}
[% for kam in ["prehravace", "stisene"] %]
          [[ kam ]]: >-
            {%- set spolu = trigger.event.data.get('ak_spolu') -%}
            {%- set ns = namespace(z=this.attributes.get('[[ kam ]]') or {}) -%}
            {%- for rep, zmena in (trigger.event.data.get('[[ kam ]]') or {}).items() -%}
            {%- set stary = ns.z.get(rep) or {} -%}
            {%- if not spolu or stary.get('spolu') == spolu -%}
            {%- set ns.z = dict(ns.z.items() | rejectattr(0, 'eq', rep) | list
                + ([] if zmena is none else [(rep, dict(stary, **zmena))])) -%}
            {%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
[% endfor %]

script:
  # --- vnútorné skripty, hlas ani AI ich nevolajú -------------------------------------------------------------------------
  # Ktorých reproduktorov sa povel týka, ktoré neodpovedajú, a miestnosť slovom. Inak veta, prečo to nejde.
  redimo_domov_hudba_kde:
    alias: "Redimo Domov: hudba, ktorá miestnosť"
    mode: parallel
    max: 20
    variables:
      IZBY: [[ h.izby | y ]]
      REPY: [[ h.repy | y ]]
      vysledok: >-
        {%- from 'redimo_domov.jinja' import miesto, zoznam_slovom -%}
        {%- set text = miestnost | default('', true) | string | trim -%}
        {%- set chcem = miesto(text) | trim if text else '' -%}
        {%- set len_hrajuce = hrajuce | default(false) | bool(false) -%}
        {%- set z = [[ zaznamy() ]] -%}
        {%- set ns = namespace(mozne=[], stoja=[], mrtve=[], tu='', repy=[], chyba='') -%}
[% if skupina %]
        {%- set skupina = '[[ skupina ]]' -%}
        {%- set spolu = len_hrajuce and (z.get(skupina) or {}).get('stav') in ['hra', 'pusta', 'stoji'] -%}
        {%- for rep in ([skupina] if spolu else [[ jednotlive | y ]]) -%}
[% else %]
        {%- for rep in REPY -%}
[% endif %]
        {%- set stav = (z.get(rep) or {}).get('stav') -%}
        {#- Melódia budíka má prestávky, aj vtedy zvoní. -#}
        {%- if len_hrajuce -%}
        {%- if [[ hra("rep") ]] or stav in ['pusta', 'hra'] or rep in [[ budiace() ]] -%}{%- set ns.mozne = ns.mozne + [rep] -%}
        {%- elif stav == 'stoji' -%}{%- set ns.stoja = ns.stoja + [rep] -%}
        {%- endif -%}
        {%- elif states[rep] is none or is_state(rep, 'unavailable') -%}{%- set ns.mrtve = ns.mrtve + [rep] -%}
        {%- else -%}{%- set ns.mozne = ns.mozne + [rep] -%}
        {%- endif -%}
        {%- endfor -%}
        {%- for id, i in IZBY.items() if i.rep and i.oblast and i.oblast == odkial | default('', true) -%}
        {%- set ns.tu = id -%}
        {%- endfor -%}
        {%- set izba = IZBY.get(chcem or ns.tu) or {'kde': '', 'rep': ''} -%}
        {%- set Kde = izba.kde[:1] | upper ~ izba.kde[1:] -%}
        {%- if not REPY -%}{%- set ns.chyba = 'V dome nemám žiadny reproduktor.' -%}
        {%- elif chcem == 'dom' -%}
        {%- set ns.repy = ns.mozne + ns.stoja -%}
        {%- set ns.chyba = '' if ns.repy else ('Teraz nič nehrá.' if len_hrajuce else 'Žiadny reproduktor neodpovedá.') -%}
        {%- elif text and chcem not in IZBY -%}{%- set ns.chyba = 'Takú miestnosť nepoznám.' -%}
        {%- elif chcem and not izba.rep -%}{%- set ns.chyba = Kde ~ ' nemám reproduktor.' -%}
        {%- elif izba.rep and izba.rep in ns.mozne + ns.stoja -%}{%- set ns.repy = [izba.rep] -%}
        {%- elif izba.rep and not len_hrajuce -%}{%- set ns.chyba = 'Reproduktor ' ~ izba.kde ~ ' neodpovedá.' -%}
        {%- elif chcem -%}{%- set ns.chyba = Kde ~ ' teraz nič nehrá.' -%}
        {%- elif not len_hrajuce and [[ jednotlive | length ]] > 1 -%}{%- set ns.chyba = 'V ktorej miestnosti to má hrať?' -%}
        {%- else -%}
        {%- set jedine = ns.mozne or ns.stoja -%}
        {%- if jedine | length == 1 -%}{%- set ns.repy = jedine -%}
        {%- elif jedine -%}
        {%- set ns.chyba = 'Hrá ' ~ [[ kde_slovom("jedine") ]]
            ~ '. Ktorú miestnosť [[ ("myslíte" if vykanie else "myslíš") | safe ]]?' -%}
        {%- elif ns.mrtve -%}{%- set ns.chyba = 'Reproduktor ' ~ [[ kde_slovom("ns.mrtve") ]] ~ ' neodpovedá.' -%}
        {%- else -%}{%- set ns.chyba = 'Teraz nič nehrá.' -%}
        {%- endif -%}
        {%- endif -%}
[% if skupina %]
        {%- if chcem == 'dom' and not len_hrajuce and states(skupina) not in ['unknown', 'unavailable'] -%}
        {%- set ns.repy = [skupina] -%}{%- set ns.chyba = '' -%}
        {%- elif spolu and izba.rep and izba.rep in [[ jednotlive | y ]] -%}
        {%- set ns.repy = [skupina] -%}{%- set ns.chyba = '' -%}
        {%- endif -%}
[% endif %]
        {%- if chcem == 'dom' -%}{%- set kde = 'všade' -%}
        {%- elif izba.rep in ns.repy -%}{%- set kde = izba.kde -%}
        {%- else -%}{%- set kde = REPY[ns.repy[0]].kde if ns.repy else '' -%}
        {%- endif -%}
        {{ {'repy': ns.repy, 'mrtve': ns.mrtve, 'kde': kde, 'chyba': ns.chyba} }}
    sequence:
      - stop: "Hotovo."
        response_variable: vysledok

  # Jeden povel pre jeden reproduktor. Beží na pozadí. Hlásenie nepretne nikdy, môže to byť poplach.
  redimo_domov_hudba_povel:
    alias: "Redimo Domov: hudba, povel pre reproduktor"
    mode: parallel
    max: 50
    variables:
      zastavuje: "{{ sluzba in ['media_player.media_stop', 'media_player.media_pause', 'media_player.turn_off'] }}"
      bolo: "{{ [[ zaznam("rep") ]].get('spolu', '') }}"
    sequence:
      - if: "{{ zastavuje }}"
        then:
          # Zastaví sa až po hlásení a len keď medzitým nikto nepustil niečo nové.
          - wait_template: "{{ not [[ hlasi("rep") ]] }}"
            timeout: 300
            continue_on_timeout: true
      - condition: template
        value_template: >-
          {{ not (sluzba == 'media_player.play_media' and [[ povedz_ide() ]])
             and not (zastavuje and ([[ hlasi("rep") ]] or [[ zaznam("rep") ]].get('spolu', bolo) != bolo)) }}
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_prehravaca %}{{ not poplach_prehravaca() }}"
      - action: "{{ sluzba }}"
        target:
          entity_id: "{{ rep }}"
        data: "{{ udaje }}"

  # Čo sa má skúsiť, po poradí: adresy stanice, alebo tri náhodné pesničky, najprv tie, čo dávno nehrali. Bez súborov nič.
  redimo_domov_hudba_vyber:
    alias: "Redimo Domov: hudba, čo pustiť"
    mode: parallel
    max: 20
    variables:
      STANICE: [[ h.stanice | y ]]
      REPY: [[ h.repy | y ]]
      # Priečinok ukáže len prehrávač, ktorý vie prechádzať médiá. Keď to cieľový nevie, prečíta ho iný.
      citaci: >-
        [[ vyber("(repy + REPY | list)", "states(rep) != 'unavailable' and " | safe ~ vie("rep", 131072)) | trim | indent(8) ]]
      citac: "{{ citaci | first | default('') }}"
    sequence:
      - if: "{{ druh == 'hudba' and citac != '' }}"
        then:
          - action: media_player.browse_media
            continue_on_error: true
            target:
              entity_id: "{{ citac }}"
            data:
              media_content_type: ""
              media_content_id: media-source://media_source/local/hudba
            response_variable: priecinok
          - variables:
              vysledok: >-
                {%- set koren = (priecinok | default({}, true)).get(citac) -%}
                {%- set deti = (koren.children if koren else []) or [] -%}
                {%- set zvuky = deti | selectattr('media_content_type', 'match', 'audio/') | list -%}
                {%- set ns = namespace(z=[], boli=[[ zaznam("repy[0]" | safe) ]].get('posledne') or []) -%}
                {%- for n in range(3) -%}
                {%- set volne = zvuky | rejectattr('media_content_id', 'in', ns.z | map(attribute='id') | list) | list -%}
                {%- set nove = volne | rejectattr('media_content_id', 'in', ns.boli) | list
                    or volne | rejectattr('media_content_id', 'in', ns.boli[-1:]) | list or volne -%}
                {%- if nove -%}
                {%- set obnov = volne | selectattr('media_content_id', 'eq', skladba | default('')) | list -%}
                {%- set c = obnov[0] if obnov else nove | random -%}
                {%- set nazov = c.title | default('', true) | string | regex_replace('[.][A-Za-z0-9]{2,4}$', '') -%}
                {%- set ns.z = ns.z + [{'id': c.media_content_id | string, 'nazov': nazov}] -%}
                {%- endif -%}
                {%- endfor -%}
                {{ {'polozky': ns.z} }}
          - stop: "Hotovo."
            response_variable: vysledok
      - variables:
          vysledok: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for a in (STANICE.get(stanica) or {}).get('adresy', []) if druh == 'radio' -%}
            {%- set ns.z = ns.z + [{'id': a, 'nazov': ''}] -%}
            {%- endfor -%}
            {{ {'polozky': ns.z} }}
      - stop: "Hotovo."
        response_variable: vysledok

  # Pustí hudbu a do desiatich sekúnd overí, že naozaj hrá, inak skúsi ďalšiu položku. Keď nepomôže nič, povie pravdu.
  # Beží na pozadí, aby odpoveď nečakala.
  redimo_domov_hudba_hraj:
    alias: "Redimo Domov: hudba, púšťanie"
    mode: parallel
    max: 20
    variables:
      STANICE: [[ h.stanice | y ]]
      REPY: [[ h.repy | y ]]
    sequence:
      # Zápis toho, kto púšťanie spustil, sa prejaví o chvíľu.
      - wait_template: "{{ [[ cakaju("repy") ]] | length > 0 }}"
        timeout: 2
        continue_on_timeout: true
      - repeat:
          for_each: "{{ polozky }}"
          sequence:
            # Hlásenie, ktoré práve znie, hudba nikdy nepretne, ani dlhé.
            [[ pocka_na_hlasenie() | trim | indent(12) ]]
            - variables:
                polozka: "{{ repeat.item }}"
                ciele: "{{ [[ cakaju("repy") ]] }}"
[% if suhlas("tv_pozeranie") and modul("tv") %]
            - variables:
                film: >-
                  [[ film("ciele", "automaticky") | trim | indent(18) ]]
            - if: "{{ film }}"
              then:
                [[ zapis("ciele", "none", "spolu") | trim | indent(16) ]]
                - stop: "Začal sa film."
[% endif %]
            - if: "{{ ciele | length > 0 and ([[ zvoni() ]] or [[ povedz_ide() ]]) }}"
              then:
                [[ zapis("ciele", "none", "spolu") | trim | indent(16) ]]
                - stop: "Zvoní budík alebo dom stále hovorí, hudba počká na ďalší povel."
            - if: "{{ ciele | length > 0 }}"
              then:
                [[ na_strop("ciele") | trim | indent(16) ]]
                # Čo hralo doteraz, stíchne. Jeho „playing“ by inak vyzeralo, že nová stanica už hrá.
                - variables:
                    hrali: >-
                      [[ hraju_a_vedia("ciele", 4096) | trim | indent(22) ]]
                [[ povel("hrali", "media_player.media_stop") | trim | indent(16) ]]
                - wait_template: "{{ ciele | select('is_state', ['playing', 'buffering']) | list | length == 0 }}"
                  timeout: 2
                  continue_on_timeout: true
                # Hlásenie sa mohlo začať až teraz. Kým znelo, mohol niekto hudbu zastaviť.
                [[ pocka_na_hlasenie() | trim | indent(16) ]]
                - variables:
                    ciele: "{{ [[ cakaju("ciele") ]] }}"
                    zacalo: "{{ now().timestamp() }}"
                    zvuk: "{{ {'media_content_type': 'music', 'media_content_id': polozka.id} }}"
[% if suhlas("tv_pozeranie") and modul("tv") %]
                - variables:
                    film: >-
                      [[ film("ciele", "automaticky") | trim | indent(22) ]]
                - if: "{{ film }}"
                  then:
                    [[ zapis("ciele", "none", "spolu") | trim | indent(20) ]]
                    - stop: "Počas hlásenia sa začal film."
[% endif %]
                [[ povel("ciele", "media_player.play_media", "zvuk") | trim | indent(16) ]]
                # Vypnutý prehrávač hlasitosť nehlási. Keď sa ozve nad nočným stropom, do sekundy sa stíši.
                - repeat:
                    sequence:
                      - wait_template: "{{ ciele | reject('is_state', 'playing') | list | length == 0 }}"
                        timeout: 1
                        continue_on_timeout: true
                      [[ na_strop("ciele") | trim | indent(22) ]]
                      [[ zastav_zrusene() | trim | indent(22) ]]
                    until: "{{ repeat.index >= 6 or ciele | reject('is_state', 'playing') | list | length == 0 }}"
                # Niektorý prehrávač tvrdí, že hrá, hneď po povele a že adresa nejde, zistí až o pár sekúnd. Iný o tom povie, až
                # keď sa ho opýtame. Rozhoduje preto, čo hlási osem sekúnd po povele.
                - delay: "{{ [zacalo + 7 - now().timestamp(), 1] | max }}"
                [[ povel("ciele", "homeassistant.update_entity") | trim | indent(16) ]]
                - delay: 1
                # Hlásenie, ktoré prišlo práve teraz, by vyzeralo ako hudba.
                [[ pocka_na_hlasenie() | trim | indent(16) ]]
                - variables:
                    hraju: >-
                      {{ [[ cakaju("ciele") ]] | select('is_state', 'playing') | reject('in', [[ budiace() ]]) | list
                         if not [[ povedz_ide() ]] else [] }}
                [[ zastav_zrusene() | trim | indent(16) ]]
                - event: redimo_domov_hudba_zapis
                  event_data:
                    ak_spolu: "{{ spolu }}"
                    prehravace: >-
                      {%- from 'redimo_domov.jinja' import dom_spi -%}
                      {%- set ns = namespace(z=[]) -%}
                      {%- for rep in hraju -%}
                      {%- set boli = ([[ zaznam("rep") ]].get('posledne') or []) + ([polozka.id] if druh == 'hudba' else []) -%}
                      {%- set ns.z = ns.z + [(rep, {'stav': 'hra', 'od': now().timestamp() | int, 'nazov': polozka.nazov, 'polozka': polozka.id,
                          'obsah': state_attr(rep, 'media_content_id') or '', 'posledne': boli[-20:],
                          'strop': dom_spi() == 'true'})] -%}
                      {%- endfor -%}
                      {{ dict(ns.z) }}
                # Kým sa zápis neprejaví, ďalší pokus by prerušil, čo už hrá.
                - wait_template: "{{ [[ cakaju("hraju") ]] | length == 0 }}"
                  timeout: 2
                  continue_on_timeout: true
      - variables:
          zvysne: "{{ [[ cakaju("repy") ]] }}"
      - condition: template
        value_template: "{{ zvysne | length > 0 }}"
      - variables:
          hrali: >-
            [[ hraju_a_vedia("zvysne", 4096) | trim | indent(12) ]]
      [[ povel("hrali", "media_player.media_stop") | trim | indent(6) ]]
      [[ zapis("zvysne", "none", "spolu") | trim | indent(6) ]]
[% if skupina %]
      - if: "{{ '[[ skupina ]]' in zvysne }}"
        then:
          - action: script.redimo_domov_hudba_zaloha
            data:
              bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
              druh: "{{ druh }}"
              stanica: "{{ stanica }}"
              polozky: "{{ polozky }}"
            response_variable: zaloha
          - if: "{{ zaloha.ok }}"
            then:
              - stop: "Hudbu preberie reproduktor."
[% endif %]
      - action: script.redimo_domov_povedz
        continue_on_error: true
        data:
          bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
          miestnost: "{{ REPY[zvysne[0]].izba if zvysne | length == 1 else 'dom' }}"
          text: >-
            {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
            {%- set mrtve = zvysne | select('is_state', 'unavailable') | list -%}
            {%- set zive = zvysne | reject('in', mrtve) | list -%}
            {%- set co = (STANICE.get(stanica) or {}).get('co', 'rádio') if druh == 'radio' else 'hudbu' -%}
            {%- if zive -%}
            {{ co[:1] | upper ~ co[1:] }} sa mi {{ [[ kde_slovom("zive") ]] }} nepodarilo pustiť.
            {{- ' Skúsila som aj záložnú adresu.' if druh == 'radio' and polozky | length > 1 }}
            {%- endif -%}
            {%- if mrtve %} [[ neodpovedaju("mrtve") | trim | indent(12) ]]{%- endif -%}

[% if skupina %]
  redimo_domov_hudba_zaloha:
    alias: "Redimo Domov: náhradný reproduktor"
    mode: single
    sequence:
      - variables:
          repy: >-
            {{ ([[ cleny() | trim ]] | select('is_state', ['idle', 'off', 'standby'])
                | reject('in', [[ zaznamy() ]]) | list)[:1] }}
          spolu: "{{ 'z' ~ (now().timestamp() * 1000000) | int }}"
          teraz: "{{ now().timestamp() | int }}"
          automaticky: true
          vybrane: {polozky: "{{ polozky }}"}
          vysledok:
            ok: >-
              {{ repy and polozky and not [[ zvoni() ]] and states('[[ skupina ]]') not in ['playing', 'buffering'] and true or false }}
      - if: "{{ vysledok.ok }}"
        then:
          [[ pusti("{'naposledy': teraz}") | trim | indent(10) ]]
      - stop: "Výsledok náhrady."
        response_variable: vysledok
[% endif %]
  # Zastaví hudbu a overí to. Vráti reproduktory, ktoré stále hrajú. Čo pustil niekto iný, zastaví len s aj_cudzie.
  redimo_domov_hudba_skonci:
    alias: "Redimo Domov: hudba, skončiť"
    mode: parallel
    max: 20
    variables:
      ciele: >-
        {%- set ns = namespace(z=[]) -%}
        {%- for rep in repy if rep not in [[ budiace() ]] and (aj_cudzie or not [[ ine("rep") ]]) -%}
        {%- set ns.z = ns.z + [rep] -%}
        {%- endfor -%}
        {{ ns.z }}
      nase: "{{ ciele | select('in', [[ zaznamy() ]]) | list }}"
      hovoria: >-
        [[ vyber("ciele", hlasi("rep")) | trim | indent(8) ]]
      hned: "{{ ciele | reject('in', hovoria) | list }}"
    sequence:
      # Najprv značka. Inak by to vyzeralo, že pesnička dohrala, a pustila by sa ďalšia.
      [[ zapis("nase", "{'stav': 'konci', 'od': now().timestamp() | int}") | trim | indent(6) ]]
      # Kým dom hovorí, povel počká na koniec hlásenia.
      - repeat:
          for_each: "{{ hovoria }}"
          sequence:
            - action: script.turn_on
              target:
                entity_id: script.redimo_domov_hudba_povel
              data:
                variables:
                  rep: "{{ repeat.item }}"
                  sluzba: >-
                    {{ 'media_player.media_stop' if [[ vie("repeat.item", 4096) ]] else 'media_player.media_pause'
                       if [[ vie("repeat.item", 1) ]] else 'media_player.turn_off' }}
                  udaje: "{{ {} }}"
      # Nie každý prehrávač pozná každý povel. Skúša sa, čo hlási, že vie, kým hrá.
      - repeat:
          for_each:
            - {vie: 4096, sluzba: media_player.media_stop}
            - {vie: 1, sluzba: media_player.media_pause}
            - {vie: 256, sluzba: media_player.turn_off}
          sequence:
            - variables:
                sluzba: "{{ repeat.item.sluzba }}"
                hraju: >-
                  [[ hraju_a_vedia("hned", "repeat.item.vie") | trim | indent(18) ]]
            - if: "{{ hraju | length > 0 }}"
              then:
                [[ povel("hraju", '"{{ sluzba }}"') | trim | indent(16) ]]
                - wait_template: "{{ hraju | select('is_state', ['playing', 'buffering']) | list | length == 0 }}"
                  timeout: 3
                  continue_on_timeout: true
      - variables:
          vysledok:
            nezastavene: "{{ hned | select('is_state', ['playing', 'buffering']) | list }}"
            po_hlaseni: "{{ hovoria }}"
      # Kto ešte hrá, tomu ostane „konci“ a o minútu sa to skúsi znova.
      [[ zapis("(nase | reject('in', vysledok.nezastavene) | list)", "none") | trim | indent(6) ]]
      - stop: "Hotovo."
        response_variable: vysledok

  # Po rozhovore vráti hlasitosť. Keď ju medzitým zmenil človek, nechá jeho.
  redimo_domov_hudba_vrat:
    alias: "Redimo Domov: hudba, vrátiť hlasitosť"
    mode: parallel
    max: 20
    variables:
      bolo: "{{ [[ stisene() ]].get(rep) or {} }}"
    sequence:
      # Ešte sa rozpráva druhá izba s tým istým reproduktorom, alebo reproduktor neodpovedá. Neskôr sa to skúsi znova.
      - condition: template
        value_template: >-
          {{ bolo | length > 0 and not is_state(rep, 'unavailable')
             and [[ h.saty | y ]].items() | selectattr(1, 'eq', rep) | map(attribute=0)
                 | select('is_state', ['listening', 'processing', 'responding']) | list | length == 0 }}
      - variables:
          # Vypnutý prehrávač hlasitosť nehlási. Vrátiť ju treba aj jemu, inak by nabudúce hral potichu.
          teraz: "{{ state_attr(rep, 'volume_level') | float(bolo.stisena) }}"
          # Prehrávač, ktorý ešte hlási pôvodnú hlasitosť, sa len oneskoril.
          vratit: >-
            {{ rep not in [[ budiace() ]]
               and ((teraz - bolo.stisena) | abs <= 0.03 or (teraz - bolo.pred) | abs <= 0.01) }}
      - if: "{{ vratit }}"
        then:
          [[ povel("[rep]", "media_player.volume_set", "{'volume_level': bolo.pred}") | trim | indent(10) ]]
          - wait_template: "{{ (state_attr(rep, 'volume_level') | float(bolo.pred) - bolo.pred) | abs <= 0.05 }}"
            timeout: 3
            continue_on_timeout: true
      # Keď sa hlasitosť nevrátila, zápis ostane a o minútu sa to skúsi znova.
      - if: "{{ not vratit or (state_attr(rep, 'volume_level') | float(bolo.pred) - bolo.pred) | abs <= 0.05 }}"
        then:
          [[ zapis("[rep]", "none", kam="stisene") | trim | indent(10) ]]

  # --- skripty pre hlas a AI, každý vráti odpoved, vetu pre človeka --------------------------------------------------------
  redimo_domov_hudba_pokracuj:
    alias: "Redimo Domov: pokračuj v hudbe"
    mode: single
    sequence:
      - variables:
          z: "{{ state_attr('sensor.redimo_domov_hudba_stav', 'pokracovanie') or {} }}"
          chyba: >-
            {%- if co != 'hudba' -%}Mám pokračovať vo filme alebo v hudbe?
            {%- elif not 0 <= now().timestamp() - z.get('od', 0) < 14400 -%}Za posledné štyri hodiny nemám zastavenú hudbu.
            {%- endif -%}
[% if modul("tv") and roly("tv.televizory") %]
          pauza: >-
            {{ [[ roly("tv.televizory") | y ]] | select('is_state', 'paused') | list }}
      - if: "{{ co != 'hudba' and pauza | length == 1 }}"
        then:
[% for tv in roly("tv.televizory") %]
          - if: "{{ pauza[0] == '[[ tv ]]' }}"
            then:
              - action: script.redimo_domov_tv_urob_[[ tv.split(".")[1] ]]
                data:
                  povel: pokracuj
                response_variable: film
              - variables:
                  vysledok: {odpoved: "{{ film.veta }}"}
              - stop: "Pokračovanie filmu."
                response_variable: vysledok
[% endfor %]
[% endif %]
      [[ ak_chyba() | trim | indent(6) ]]
      - action: script.redimo_domov_hudba_pusti
        data:
          bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
          miestnost: "{{ z.miestnost }}"
          co: "{{ z.co }}"
          stanica: "{{ z.stanica }}"
          skladba: "{{ z.skladba }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_hudba_pusti:
    alias: "Pusti rádio alebo hudbu"
    description: >-
      Pustí rádio alebo vlastnú hudbu domácnosti v miestnosti alebo v celom dome. Vráti vetu, ako to dopadlo.
    icon: mdi:radio
    mode: parallel
    max: 10
    fields:
      co:
        name: "Čo"
        description: "Hodnota radio je rozhlasová stanica, hudba sú vlastné pesničky domácnosti v náhodnom poradí."
        default: radio
        example: "radio"
        selector:
          select:
            options: [radio, hudba]
      stanica:
        name: "Stanica"
        description: [[ ("Len pri rádiu, jedna z týchto: " ~ (h.mena | join(", ")) ~ ". Prázdne znamená obľúbenú stanicu.") | y ]]
        selector:
          text:
      [[ polia_miesta() | trim | indent(6) ]]
    variables:
      STANICE: [[ h.stanice | y ]]
      REPY: [[ h.repy | y ]]
    sequence:
      [[ zaciatok("false") | trim | indent(6) ]]
      [[ kontrola_filmu() | trim | indent(6) ]]
      - variables:
          druh: "{{ 'hudba' if co | default('', true) | string | trim | lower == 'hudba' else 'radio' }}"
          stanica: >-
            {%- set chcem = stanica | default('', true) | string | slugify -%}
            {%- set hladam = chcem or states('input_select.redimo_domov_hudba_stanica') | slugify -%}
            {%- set ns = namespace(id='' if chcem else STANICE | list | first) -%}
            {%- for id, s in STANICE.items() if hladam in [id, s.meno | slugify] -%}{%- set ns.id = id -%}{%- endfor -%}
            {{ ns.id if druh == 'radio' else '' }}
          spolu: "{{ 's' ~ (now().timestamp() * 1000000) | int }}"
          chyba: >-
[% if skupina %]
            {%- set g = '[[ skupina ]]' -%}
            {%- set ns = namespace(cudzie=false) -%}
            {%- for rep in [[ cleny() | trim ]] if [[ hra("rep") ]] and (not [[ zaznam("rep") ]] or [[ ine("rep") ]]) -%}
            {%- set ns.cudzie = true -%}
            {%- endfor -%}
            {%- if g in repy and (ns.cudzie or [[ hra("g") ]]) and (not [[ zaznam("g") ]] or [[ ine("g") ]]) -%}Na reproduktore už niečo hrá. Nechám ho hrať.
            {%- elif g not in repy and [[ zaznam("g") ]].get('stav') in ['hra', 'pusta'] -%}Najprv treba zastaviť hudbu v skupine.
            {%- elif [[ zvoni() ]] -%}Práve zvoní budík, hudbu teraz nepustím.
[% else %]
            {%- if [[ zvoni() ]] -%}Práve zvoní budík, hudbu teraz nepustím.
[% endif %]
            {%- elif druh == 'radio' and not stanica -%}Takú stanicu nepoznám.
            {%- endif -%}
      [[ ak_chyba() | trim | indent(6) ]]
      - action: script.redimo_domov_hudba_vyber
        data:
          skladba: "{{ skladba | default('') }}"
          druh: "{{ druh }}"
          stanica: "{{ stanica }}"
          repy: "{{ repy }}"
        response_variable: vybrane
      - variables:
          chyba: >-
            {%- if not vybrane.polozky -%}Priečinok s hudbou je prázdny alebo sa nedá prečítať.
            {%- elif druh == 'hudba' and skladba | default('') and vybrane.polozky[0].id != skladba -%}Tú skladbu už nevidím.
            {%- endif -%}
      [[ ak_chyba() | trim | indent(6) ]]
      [[ pusti("{'naposledy': teraz}") | trim | indent(6) ]]
      - variables:
          vysledok:
            odpoved: >-
              {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
              Púšťam {{ STANICE[stanica].co if druh == 'radio' else 'hudbu' }} {{ kde }}.
              {%- if ciel.mrtve %} [[ neodpovedaju("ciel.mrtve") | trim | indent(14) ]]{%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_hudba_dalsia:
    alias: "Pusti ďalšiu stanicu alebo pesničku"
    description: >-
      Pri rádiu, ktoré už hrá, pustí nasledujúcu stanicu, pri vlastnej hudbe domácnosti inú pesničku. Platí všade, kde hrá
      to isté. Vráti vetu, ako to dopadlo.
    icon: mdi:skip-next
    mode: parallel
    max: 10
    fields:
      [[ polia_miesta() | trim | indent(6) ]]
    variables:
      STANICE: [[ h.stanice | y ]]
    sequence:
      [[ zaciatok("true") | trim | indent(6) ]]
      - variables:
          # Čo pustil niekto iný, to sa neprepína.
          nase: >-
            [[ vyber("repy", zaznam("rep") ~ " and not " | safe ~ ine("rep")) | trim | indent(12) ]]
          znacky: "{{ [[ zaznamy() ]].items() | selectattr(0, 'in', nase) | map(attribute='1.spolu') | list }}"
          repy: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for rep, z in [[ zaznamy() ]].items() if z.spolu in znacky and z.stav != 'konci' and not [[ ine("rep") ]] -%}
            {%- set ns.z = ns.z + [rep] -%}
            {%- endfor -%}
            {{ ns.z }}
          druh: "{{ [[ zaznam("nase[0]" | safe) ]].druh if nase else '' }}"
          stanica: >-
            {%- set idy = STANICE | list -%}
            {%- set stara = [[ zaznam("nase[0]" | safe) ]].get('stanica') if nase else '' -%}
            {{ (idy[(idy.index(stara) + 1) % idy | length] if stara in idy else idy[0]) if druh == 'radio' else '' }}
          spolu: "{{ 's' ~ (now().timestamp() * 1000000) | int }}"
          chyba: >-
            {%- if [[ zvoni() ]] -%}Práve zvoní budík, hudbu teraz nepustím.
            {%- elif not nase -%}Toto som nepustila ja, ďalšiu pustiť neviem.
            {%- elif druh == 'radio' and STANICE | length == 1 -%}Mám len jednu stanicu.
            {%- endif -%}
      [[ ak_chyba() | trim | indent(6) ]]
      [[ kontrola_filmu() | trim | indent(6) ]]
      - action: script.redimo_domov_hudba_vyber
        data:
          druh: "{{ druh }}"
          stanica: "{{ stanica }}"
          repy: "{{ repy }}"
        response_variable: vybrane
      - variables:
          chyba: "{{ '' if vybrane.polozky else 'Priečinok s hudbou je prázdny alebo sa nedá prečítať.' }}"
      [[ ak_chyba() | trim | indent(6) ]]
      [[ pusti("{'naposledy': teraz}") | trim | indent(6) ]]
      - variables:
          vysledok:
            odpoved: "Púšťam {{ STANICE[stanica].co if druh == 'radio' else 'ďalšiu pesničku' }}."
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_hudba_hlasitost:
    alias: "Zmeň hlasitosť hudby"
    description: >-
      Stíši alebo zosilní to, čo práve hrá v miestnosti alebo v celom dome, alebo nastaví presnú hlasitosť. V noci a v
      tichom režime platí najvyššia hlasitosť z nastavení. Vráti vetu, ako to dopadlo.
    icon: mdi:volume-high
    mode: parallel
    max: 10
    fields:
      smer:
        name: "Smer"
        description: "Hodnota tichsie stíši o kúsok, hlasnejsie zosilní o kúsok, presne nastaví hlasitosť z poľa uroven."
        required: true
        example: "tichsie"
        selector:
          select:
            options: [tichsie, hlasnejsie, presne]
      uroven:
        name: "Úroveň"
        description: "Hlasitosť v percentách od 1 do 100. Len keď je smer presne."
        example: 30
        selector:
          number:
            min: 1
            max: 100
            unit_of_measurement: "%"
      [[ polia_miesta() | trim | indent(6) ]]
    variables:
      REPY: [[ h.repy | y ]]
    sequence:
      [[ zaciatok("true") | trim | indent(6) ]]
      - variables:
[% if skupina %]
          repy: >-
            {{ [[ clenovia("repy") | trim ]] }}
[% endif %]
          smer: "{{ smer | default('', true) | string | trim | lower }}"
          uroven: "{{ uroven | default(0, true) | int(0) }}"
          # Povel prišiel hlasom, preto je hudba práve stíšená. Ráta sa z hlasitosti pred rozhovorom a povel stíšenie ukončí.
          plan: >-
            {%- from 'redimo_domov.jinja' import dom_spi -%}
            {%- set ns = namespace(h={}, neviem=[], strop=false) -%}
            {%- for rep in repy -%}
            {%- set v = ([[ stisene() ]].get(rep) or {}).get('pred', state_attr(rep, 'volume_level')) -%}
            {%- if v is none and smer != 'presne' -%}{%- set ns.neviem = ns.neviem + [rep] -%}
            {%- else -%}
            {%- if smer == 'presne' -%}{%- set chcem = uroven / 100 -%}
            {%- elif smer == 'hlasnejsie' -%}{%- set chcem = (v + 0.1, 1) | min -%}
            {%- else -%}{%- set chcem = ((v - 0.1, 0.05) | max, v) | min -%}
            {%- endif -%}
            {#- Nad nočný strop povel nepridá, ale čo tam človek rukou nastavil, to nestíši. -#}
            {%- set najviac = ([[ strop() ]], v or 0) | max if dom_spi() == 'true' else 1 -%}
            {%- set ns.strop = ns.strop or chcem > najviac -%}
            {%- set ns.h = dict(ns.h, **{rep: [chcem, najviac] | min | round(2)}) -%}
            {%- endif -%}
            {%- endfor -%}
            {{ {'h': ns.h, 'neviem': ns.neviem, 'strop': ns.strop} }}
          chyba: >-
            {{ '' if smer in ['tichsie', 'hlasnejsie'] or 1 <= uroven <= 100 else 'Hlasitosť môže byť od jedna do sto.' }}
      [[ ak_chyba() | trim | indent(6) ]]
      - variables:
          nase: "{{ plan.h | select('in', [[ zaznamy() ]]) | list }}"
      [[ zapis("nase", "{'naposledy': teraz}") | trim | indent(6) ]]
      [[ povel("(plan.h | list)", "media_player.volume_set", "{'volume_level': plan.h[repeat.item]}") | trim | indent(6) ]]
      - wait_template: >-
          [[ nezmenene() | trim | indent(10) ]]
          {{ ns.z | length == 0 }}
        timeout: 3
        continue_on_timeout: true
      - variables:
          nejde: >-
            [[ nezmenene() | trim | indent(12) ]]
            {{ plan.neviem + ns.z }}
      # Až teraz sa stíšenie kvôli rozhovoru končí. Keby prehrávač neposlúchol, vráti sa hlasitosť, aká bola.
      [[ zapis("(plan.h | reject('in', nejde) | list)", "none", kam="stisene") | trim | indent(6) ]]
      - variables:
          vysledok:
            odpoved: >-
              {%- from 'redimo_domov.jinja' import cislo_slovom, zoznam_slovom -%}
              {%- if nejde -%}Hlasitosť {{ [[ kde_slovom("nejde") ]] }} sa mi nepodarilo zmeniť.
              {%- elif plan.strop -%}Teraz hrám najviac na {{ cislo_slovom(([[ strop() ]] * 100) | round | int) }}.
              {%- elif repy | length > 1 -%}Dobre.
              {%- else -%}Hlasitosť {{ kde }} je {{ cislo_slovom((plan.h[repy[0]] * 100) | round | int) }}.
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_hudba_zastav:
    alias: "Zastav hudbu"
    description: >-
      Zastaví to, čo práve hrá v miestnosti alebo v celom dome, hneď alebo o zadaný počet minút. Vráti vetu, ako to dopadlo.
    icon: mdi:stop
    mode: parallel
    max: 10
    fields:
      minuty:
        name: "O koľko minút"
        description: "Za koľko minút sa má hudba vypnúť, od 0 do 720. Nula alebo prázdne znamená hneď."
        default: 0
        example: 30
        selector:
          number:
            min: 0
            max: 720
            unit_of_measurement: min
      [[ polia_miesta() | trim | indent(6) ]]
    variables:
      REPY: [[ h.repy | y ]]
    sequence:
      [[ zaciatok("true") | trim | indent(6) ]]
      - variables:
          minuty: "{{ ((minuty | default(0, true) | int(0), 0) | max, 720) | min }}"
          nase: "{{ repy | select('in', [[ zaznamy() ]]) | list }}"
          chyba: "{{ 'Toto som nepustila ja, vypnúť to viem len hneď.' if minuty > 0 and not nase else '' }}"
      [[ ak_chyba() | trim | indent(6) ]]
      - if: "{{ minuty > 0 }}"
        then:
          [[ zapis("nase", "{'vypnut_o': teraz + minuty * 60, 'naposledy': teraz}") | trim | indent(10) ]]
          - variables:
              vysledok:
                odpoved: >-
                  {%- from 'redimo_domov.jinja' import cas_slovom, zoznam_slovom -%}
                  {%- set o = (utcnow() + timedelta(minutes=minuty)).astimezone(now().tzinfo).strftime('%H:%M') -%}
                  Hudbu {{ kde if nase | length == repy | length else [[ kde_slovom("nase") ]] }} vypnem {{ cas_slovom(o, 'o') }}.
          - stop: "Hotovo."
            response_variable: vysledok
      - variables:
          posledne: >-
            {%- set ns = namespace(z={}, platne=true) -%}
            {%- for rep in repy -%}
            {%- set z = [[ zaznam("rep") ]] -%}
            {%- if z.get('stav') != 'hra' or [[ ine("rep") ]] or (ns.z and z.spolu != ns.z.spolu) -%}
            {%- set ns.platne = false -%}
            {%- else -%}{%- set ns.z = z -%}{%- endif -%}
            {%- endfor -%}
            {{ {'co': ns.z.druh, 'stanica': ns.z.stanica, 'skladba': (ns.z.get('posledne') or [''])[-1],
                'miestnost': REPY[repy[0]].izba if repy | length == 1 else 'dom', 'od': teraz}
               if ns.platne and ns.z else {} }}
      - action: script.redimo_domov_hudba_skonci
        data:
          repy: "{{ repy }}"
          aj_cudzie: true
        response_variable: koniec
      - if: "{{ hlasom | default(false) and not koniec.nezastavene and not koniec.po_hlaseni }}"
        then:
          - event: redimo_domov_hudba_zapis
            event_data:
              pokracovanie: "{{ posledne }}"
      - variables:
          vysledok:
            odpoved: >-
              {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
              {%- if koniec.nezastavene -%}Hudbu {{ [[ kde_slovom("koniec.nezastavene") ]] }} sa mi nepodarilo vypnúť.
              {%- elif koniec.po_hlaseni -%}Hudba {{ kde }} skončí hneď po hlásení.
              {%- else -%}Hudba {{ kde }} je vypnutá.
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  # „Vypni to“, „zosilni“: podľa toho, čo v izbe práve ide, urobí to hudba alebo televízor. Beží oboje, má prednosť hudba.
  redimo_domov_hudba_to:
    alias: "Redimo Domov: hudba alebo televízor"
    mode: parallel
    max: 10
    sequence:
[% if modul("tv") and roly("tv.televizory") %]
      - action: script.redimo_domov_hudba_kde
        data:
          miestnost: "{{ miestnost | default('', true) }}"
          odkial: "{{ odkial | default('', true) }}"
          hrajuce: true
        response_variable: ciel
      - variables:
          IZBY: [[ h.izby | y ]]
          hraju: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for rep in ciel.repy -%}
            {%- set nasa = [[ zaznam("rep") ]].get('stav') in ['pusta', 'hra'] or rep in [[ budiace() ]] -%}
            {#- Na televízore znie hudba, len keď ju pustil dom. Inak je to film. -#}
            {%- if nasa or rep not in [[ roly("tv.televizory") | y ]] and [[ hra("rep") ]] -%}{%- set ns.z = ns.z + [rep] -%}{%- endif -%}
            {%- endfor -%}
            {{ ns.z }}
          bezia: >-
            {{ [[ roly("tv.televizory") | y ]] | reject('is_state', ['off', 'standby', 'unavailable', 'unknown']) | list }}
          televizor: >-
            {%- from 'redimo_domov.jinja' import miesto -%}
            {%- set izba = miesto(miestnost | default('', true)) if miestnost | default('', true) else '' -%}
            {%- set oblast = (IZBY.get(izba) or {}).get('oblast') if izba else odkial | default('', true) -%}
            {%- set tu = (IZBY.values() | selectattr('oblast', 'eq', oblast) | map(attribute='rep') | list + [''])[0] -%}
            {%- set ns = namespace(tv='') -%}
            {#- Z dvoch televízorov v izbe ten, ktorý hrá. #}
            {%- for t in bezia | select('is_state', 'playing') | list + bezia if oblast and area_id(t) == oblast -%}{%- set ns.tv = ns.tv or t -%}{%- endfor -%}
            {%- if menovane | default('', true) or izba == 'dom' -%}
            {%- elif ns.tv -%}{{ '' if tu and tu in hraju else ns.tv }}
            {#- Keď vie, z ktorej izby kto hovorí, televízor v inej izbe nevypne. #}
            {%- elif not oblast and not hraju and bezia | length == 1 -%}{{ bezia[0] }}
            {%- elif not oblast and not hraju and bezia -%}viac
            {%- elif not izba and not hraju and bezia -%}inde
            {%- endif -%}
          povel_tv: >-
            {{ {'vypni': 'vypni', 'zastav': 'zastav', 'tichsie': 'stis', 'hlasnejsie': 'zosilni', 'presne': 'hlasitost'}[povel] }}
      - if: "{{ televizor in ['viac', 'inde'] }}"
        then:
          - variables:
              vysledok:
                odpoved: "{{ 'Zapnutých je viac televízorov.' if televizor == 'viac' else 'Tu nič nehrá, televízor ide v inej miestnosti.' }} [[ "Povedzte" if vykanie else "Povedz" ]] aj miestnosť."
          - stop: "Hotovo."
            response_variable: vysledok
[% for tv in roly("tv.televizory") %]
      - if: "{{ televizor == '[[ tv ]]' }}"
        then:
          - action: script.redimo_domov_tv_urob_[[ tv.split(".")[1] ]]
            data:
              povel: "{{ povel_tv }}"
              cislo: "{{ uroven | default(0, true) }}"
            response_variable: odpoved_tv
          - variables:
              vysledok:
                odpoved: "{{ odpoved_tv.veta }}"
          - stop: "Hotovo."
            response_variable: vysledok
[% endfor %]
[% endif %]
      - if: "{{ povel in ['vypni', 'zastav'] }}"
        then:
          - action: script.redimo_domov_hudba_zastav
            data:
              hlasom: "{{ hlasom | default(false) }}"
              miestnost: "{{ miestnost | default('', true) }}"
              odkial: "{{ odkial | default('', true) }}"
            response_variable: vysledok
          - stop: "Hotovo."
            response_variable: vysledok
        else:
          - action: script.redimo_domov_hudba_hlasitost
            data:
              smer: "{{ povel }}"
              uroven: "{{ uroven | default(0, true) }}"
              miestnost: "{{ miestnost | default('', true) }}"
              odkial: "{{ odkial | default('', true) }}"
            response_variable: vysledok
          - stop: "Hotovo."
            response_variable: vysledok

  redimo_domov_hudba_co_hra:
    alias: "Čo to hrá"
    description: >-
      Povie, ktorá stanica alebo pesnička práve hrá v miestnosti alebo v celom dome. Nič nemení.
    icon: mdi:music-note
    mode: parallel
    max: 10
    fields:
      [[ polia_miesta() | trim | indent(6) ]]
    variables:
      STANICE: [[ h.stanice | y ]]
      REPY: [[ h.repy | y ]]
    sequence:
      [[ zaciatok("true") | trim | indent(6) ]]
      - variables:
          vysledok:
            odpoved: >-
              {%- set ns = namespace(vety=[]) -%}
              {%- for rep in repy -%}
              {%- set z = [[ zaznam("rep") ]] -%}
              {%- set stanica = STANICE.get(z.get('stanica')) or {'meno': '', 'co': 'hudbu'} -%}
              {%- set nazov = state_attr(rep, 'media_title') | default('', true) | string | trim -%}
              {%- set autor = state_attr(rep, 'media_artist') | default('', true) | string | trim -%}
              {%- set tu = kde if repy | length == 1 else REPY[rep].kde -%}
              {%- if z.get('stav') == 'stoji' -%}{%- set veta = ' je hudba pozastavená.' -%}
              {%- elif z.get('stav') == 'pusta' -%}{%- set veta = ' práve púšťam ' ~ stanica.co ~ '.' -%}
              {%- else -%}
              {%- set moja = z and not [[ ine("rep") ]] -%}
              {%- if moja and z.druh == 'radio' -%}{%- set co = stanica.meno -%}
              {%- elif nazov -%}{%- set co = [autor, nazov] | select | join(', ') -%}
              {%- else -%}{%- set co = z.get('nazov') if moja else '' -%}
              {%- endif -%}
              {%- set veta = ' hrá ' ~ co ~ '.' if co else ' niečo hrá, ale neviem čo.' -%}
              {%- endif -%}
              {%- set ns.vety = ns.vety + [tu[:1] | upper ~ tu[1:] ~ veta] -%}
              {%- endfor -%}
              {{ ns.vety | join(' ') }}
      - stop: "Hotovo."
        response_variable: vysledok

[% if h.repy %]
automation:
[% if h.saty %]
  # Stíši len hudbu, ktorú pustil dom. Jednotka, ktorá je zároveň reproduktorom, sa stíši sama.
  - id: redimo_domov_hudba_stisit
    alias: "Hudba: stíšiť pri rozhovore"
    mode: parallel
    max: 20
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ h.saty | list | y ]]
        from: idle
        to: [listening, processing, responding]
    variables:
      SATY: [[ h.saty | y ]]
      rep: "{{ SATY[trigger.entity_id] }}"
      v: "{{ state_attr(rep, 'volume_level') | float(0) }}"
    conditions:
      - >-
        {{ [[ zaznam("rep") ]].get('stav') == 'hra' and [[ hra("rep") ]] and not [[ ine("rep") ]]
           and v > 0.05 and [[ vie("rep", 4) ]] and rep not in [[ stisene() ]] and rep not in [[ budiace() ]]
           and (device_id(rep) is none or device_id(rep) != device_id(trigger.entity_id)) }}
    actions:
      # Najprv zápis: keby sa po stíšení nestihol, pôvodnú hlasitosť by už nikto nevedel vrátiť.
      [[ zapis("[rep]", "{'pred': v, 'stisena': (v * 0.3) | round(2)}", kam="stisene") | trim | indent(6) ]]
      [[ povel("[rep]", "media_player.volume_set", "{'volume_level': (v * 0.3) | round(2)}") | trim | indent(6) ]]
      # Prehrávač s hrubými krokmi nastaví inú hodnotu. Zapíše sa skutočná, inak by vyzerala ako zásah človeka.
      - wait_template: "{{ state_attr(rep, 'volume_level') not in [none, v] or rep not in [[ stisene() ]] }}"
        timeout: 3
        continue_on_timeout: true
      - if: "{{ rep in [[ stisene() ]] and state_attr(rep, 'volume_level') | float(v) < v }}"
        then:
          [[ zapis("[rep]", "{'stisena': state_attr(rep, 'volume_level')}", kam="stisene") | trim | indent(10) ]]

  - id: redimo_domov_hudba_vratit
    alias: "Hudba: vrátiť hlasitosť po rozhovore"
    mode: parallel
    max: 20
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ h.saty | list | y ]]
        to: idle
        for:
          seconds: 1
    variables:
      SATY: [[ h.saty | y ]]
    actions:
      - action: script.redimo_domov_hudba_vrat
        data:
          rep: "{{ SATY[trigger.entity_id] }}"

[% endif %]
  # Reproduktor prestal hrať a modul ho nezastavil. Po hlásení hudbu vráti, po dohranej pesničke pustí ďalšiu, inak nechá ticho.
[% if skupina and jednotlive %]
  - id: redimo_domov_hudba_vlastna
    alias: "Hudba: člen skupiny hrá niečo vlastné"
    mode: restart
    triggers:
      - trigger: state
        entity_id: [[ jednotlive | y ]]
        attribute: media_content_id
    variables:
      g: "[[ skupina ]]"
      z: "{{ [[ zaznam("g") ]] }}"
      rep: "{{ trigger.entity_id }}"
      obsah: "{{ state_attr(rep, 'media_content_id') }}"
    conditions:
      - >-
        {{ z.get('stav') == 'hra' and z.get('obsah') and obsah and obsah != z.obsah
           and rep in [[ cleny() | trim ]] and not [[ povedz_ide() ]] and not [[ zvoni() ]] }}
    actions:
      [[ zapis("[g]", "none", "z.spolu") | trim | indent(6) ]]
[% endif %]
[% if skupina %]
  - id: redimo_domov_hudba_vypadok
    alias: "Hudba: skupina sa odpojila"
    mode: single
    triggers:
      - trigger: state
        entity_id: [[ skupina ]]
        to: unavailable
    variables:
      g: "[[ skupina ]]"
      z: "{{ [[ zaznam("g") ]] }}"
    conditions:
      - "{{ z.get('stav') == 'hra' and trigger.from_state is not none and trigger.from_state.state == 'playing' }}"
      - "{{ not z.get('obsah') or trigger.from_state.attributes.get('media_content_id') == z.obsah }}"
    actions:
      - delay: 3
      - condition: template
        value_template: "{{ is_state(g, 'unavailable') and [[ zaznam("g") ]].get('spolu') == z.spolu }}"
      [[ zapis("[g]", "none", "z.spolu") | trim | indent(6) ]]
      - action: script.redimo_domov_hudba_zaloha
        data:
          druh: "{{ z.druh }}"
          stanica: "{{ z.stanica }}"
          polozky: "{{ [{'id': z.polozka, 'nazov': z.nazov}] }}"
        response_variable: zaloha
[% endif %]
  - id: redimo_domov_hudba_skoncila
    alias: "Hudba: keď prestane hrať"
    mode: parallel
    max: 20
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ h.repy | list | y ]]
        from: [playing, buffering]
        to: [idle, "off", standby, paused]
    variables:
      REPY: [[ h.repy | y ]]
      STANICE: [[ h.stanice | y ]]
      rep: "{{ trigger.entity_id }}"
      zaznam: "{{ [[ zaznam("rep") ]] }}"
      # Prečo stíchol, sa číta hneď, o chvíľu by to už neplatilo:
      #   koniec     zastavil ho človek, iný skript, alebo hral niečo cudzie
      #   dohrala    pesnička došla na koniec
      #   hlasenie   naposledy hral hlas domu, hudbu teda prerušilo hlásenie
      #   prerusena  hlásenie práve ide, možno sa sem ešte len chystá
      #   zlyhala    stanica stíchla do minúty po spustení alebo sa jej minul zásobník, vysielanie teda vypadlo
      preco: >-
        {%- set a, kedy = trigger.from_state.attributes, trigger.to_state.last_changed.timestamp() -%}
        {%- set povedz = states['script.redimo_domov_povedz'] -%}
        {%- set po_hlaseni = 0 if povedz.state == 'on' else kedy - povedz.last_changed.timestamp() -%}
        {%- set obsah = a.get('media_content_id') or '' -%}
        {%- set nase = obsah == zaznam.get('obsah', '') -%}
        {#- Kto nehlási, čo hrá, a hlásenie nevie vložiť do hudby. Hlásenie na ňom znelo, len keď izba nemá inú jednotku. -#}
        {%- set ns = namespace(jednotka=false) -%}
        {%- for s, r in [[ h.saty | y ]].items() if r == rep and states(s) not in ['unavailable', 'unknown'] -%}
        {%- set ns.jednotka = true -%}
        {%- endfor -%}
        {%- set nehlasi = not obsah and nase and not ns.jednotka and not [[ vie("rep", 1048576) ]] -%}
        {#- Zastavil ho povel v aplikácii alebo iný skript? Zmena stavu si pamätá pôvodcu povelu spred piatich sekúnd. Povely
            modulu to nie sú, ten by záznam zmenil skôr. -#}
        {%- set c = trigger.to_state.context -%}
        {%- set moje = states.script | selectattr('entity_id', 'match', 'script[.]redimo_domov_hudba_')
            | map(attribute='context.id') | list -%}
        {%- set povel = c.id not in moje and (c.user_id is not none or c.id in states.script | map(attribute='context.id') | list
            or c.id in states.automation | map(attribute='context.id') | list) -%}
        {%- set hralo = kedy - trigger.from_state.last_changed.timestamp() -%}
        {%- set dlzka, pozicia = a.get('media_duration') | float(0), a.get('media_position') | float(-1) -%}
        {%- set odohrane = pozicia + kedy - as_timestamp(a.get('media_position_updated_at'), kedy) if pozicia >= 0 else hralo -%}
        {%- if trigger.to_state.state == 'paused' -%}pauza
        {%- elif (obsah and not nase and po_hlaseni < 60) or (nehlasi and po_hlaseni < 10) -%}hlasenie
        {%- elif not nase or povel -%}koniec
        {%- elif zaznam.get('druh') == 'hudba' and (odohrane >= dlzka - 8 if dlzka > 0 else hralo >= 30) -%}dohrala
        {%- elif po_hlaseni == 0 -%}prerusena
        {%- elif zaznam.get('druh') == 'radio'
            and (kedy - zaznam.get('od', 0) < 60 or trigger.from_state.state == 'buffering') -%}zlyhala
        {%- else -%}koniec
        {%- endif -%}
    conditions:
      - "{{ zaznam.get('stav') == 'hra' }}"
    actions:
      - wait_template: "{{ not [[ povedz_ide() ]] or preco in ['koniec', 'zlyhala', 'pauza'] }}"
        timeout: 60
        continue_on_timeout: true
      - delay: 2
      - variables:
          druh: "{{ zaznam.druh }}"
          stanica: "{{ zaznam.stanica }}"
          co: >-
            {%- from 'redimo_domov.jinja' import dom_spi -%}
            {%- set z = [[ zaznam("rep") ]] -%}
            {%- set znie = [[ hra("rep") ]] -%}
            {#- Medzitým znelo niečo ďalšie. O tom, čo bude potom, rozhodne až jeho koniec. -#}
            {%- set potom = trigger.to_state -%}
            {%- set novsie = states[rep].last_changed > potom.last_changed and is_state(rep, potom.state) -%}
            {%- if z.get('spolu') != zaznam.spolu or z.get('stav') != 'hra' -%}nic
            {%- elif preco in ['koniec', 'zlyhala'] -%}
            {{- 'nic' if znie and not [[ ine("rep") ]] and not [[ povedz_ide() ]] else preco }}
            {%- elif znie or novsie -%}nic
            {%- elif is_state(rep, 'paused') -%}stoji
            {%- elif [[ zvoni() ]] or now().timestamp() >= (z.get('vypnut_o') or 1e12) -%}koniec
            {%- elif preco == 'dohrala' or (preco == 'hlasenie' and dom_spi() != 'true') -%}znova
            {%- else -%}koniec
            {%- endif -%}
          # Pesnička je všade rovnaká, preto ďalšia pustí celú skupinu. Rádio stačí vrátiť tam, kde stíchlo.
          repy: >-
            {%- set ns = namespace(z=[rep]) -%}
            {%- for r, z in [[ zaznamy() ]].items() if druh == 'hudba' and r != rep and z.spolu == zaznam.spolu
                and z.stav == 'hra' and not [[ ine("r") ]] -%}
            {%- set ns.z = ns.z + [r] -%}
            {%- endfor -%}
            {{ ns.z }}
          # Reproduktory jednej skupiny skončia naraz, značka preto musí byť pre každý iná.
          spolu: "{{ rep ~ (now().timestamp() * 1000000) | int }}"
      - choose:
          - conditions: "{{ co == 'znova' }}"
            sequence:
              - action: script.redimo_domov_hudba_vyber
                data:
                  druh: "{{ druh }}"
                  stanica: "{{ stanica }}"
                  repy: "{{ repy }}"
                response_variable: vybrane
              # Zápis platí len pri doterajšej značke, preto z viacerých súbežných behov hudbu pustí jediný.
              [[ pusti("{}", "zaznam.spolu") | trim | indent(14) ]]
          - conditions: "{{ co == 'stoji' }}"
            sequence:
              [[ zapis("[rep]", "{'stav': 'stoji', 'od': now().timestamp() | int}", "zaznam.spolu") | trim | indent(14) ]]
          - conditions: "{{ co in ['koniec', 'zlyhala'] }}"
            sequence:
              [[ zapis("[rep]", "none", "zaznam.spolu") | trim | indent(14) ]]
              - if: "{{ co == 'zlyhala' }}"
                then:
                  - action: script.redimo_domov_povedz
                    continue_on_error: true
                    data:
                      miestnost: "{{ REPY[rep].izba }}"
                      text: >-
                        Vysielanie stanice {{ (STANICE.get(stanica) or {}).get('meno', '') }} sa {{ REPY[rep].kde }} prerušilo.

  # Kto otočil hlasitosťou na reproduktore, ten hudbu počúva. V noci hlasitosť mení aj dom, preto vtedy neplatí.
  - id: redimo_domov_hudba_zasah
    alias: "Hudba: človek zmenil hlasitosť"
    mode: parallel
    max: 20
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ h.repy | list | y ]]
        attribute: volume_level
    variables:
      rep: "{{ trigger.entity_id }}"
    conditions:
      - >-
        {%- from 'redimo_domov.jinja' import dom_spi -%}
        {{ [[ zaznam("rep") ]].get('stav') == 'hra' and rep not in [[ stisene() ]] and dom_spi() != 'true'
           and now().timestamp() - [[ zaznam("rep") ]].get('naposledy', 0) > 60 }}
    actions:
      [[ zapis("[rep]", "{'naposledy': now().timestamp() | int}") | trim | indent(6) ]]

  # Raz za minútu: koniec po čase, nočný strop a upratanie toho, čo sa po reštarte alebo výpadku už nestane samo.
  - id: redimo_domov_hudba_minuta
    alias: "Hudba: priebežná kontrola"
    mode: queued
    max: 2
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      - trigger: state
        entity_id: input_boolean.redimo_domov_ticho
        to: "on"
    variables:
      REPY: [[ h.repy | y ]]
      # Vrátiť hlasitosť, keď rozhovor skončil a automatizácia to nestihla.
      vratit: "{{ [[ stisene() ]] | list }}"
      plan: >-
        {%- from 'redimo_domov.jinja' import dom_spi, niekto_hore -%}
        {%- set t, ticho = now().timestamp(), dom_spi() == 'true' -%}
        {%- set minuty = states('input_number.redimo_domov_hudba_minuty') | float(180) -%}
        {%- set povedz = states['script.redimo_domov_povedz'] -%}
        {%- set hlasi = povedz.state == 'on' or t - povedz.last_changed.timestamp() < 60 -%}
        {%- set ns = namespace(zabudni=[], hra=[], skonci=[], strop=[], rano=[]) -%}
        {%- for rep, z in [[ zaznamy() ]].items() -%}
        {#- Dohodnutý čas platí presne, aj keď je neskôr než koniec bez zásahu. Ten počká, kým je niekto hore. -#}
        {%- set koniec = z.stav == 'konci' or (t >= z.vypnut_o if z.get('vypnut_o')
            else t >= z.get('naposledy', 0) + minuty * 60 and niekto_hore() != 'true') -%}
        {%- if rep not in REPY or rep in [[ budiace() ]] -%}{%- set ns.zabudni = ns.zabudni + [rep] -%}
        {%- elif z.stav == 'pusta' -%}
        {#- Púšťanie, ktoré prerušil reštart, sa už neopakuje. -#}
        {%- if t - z.od > 10 and is_state('script.redimo_domov_hudba_hraj', 'off') -%}
        {%- set ns.zabudni = ns.zabudni + [rep] -%}
        {%- endif -%}
        {%- elif not [[ hra("rep") ]] -%}
        {#- Po reštarte sa prehrávač ozve až o chvíľu, pozastavená hudba počká. Kto minútu mlčí, skončil. -#}
        {%- if koniec or (states(rep) not in ['paused', 'unavailable', 'unknown'] and not hlasi
            and t - states[rep].last_changed.timestamp() > 60) -%}{%- set ns.zabudni = ns.zabudni + [rep] -%}{%- endif -%}
        {#- Hlásenie znie na tom istom reproduktore, hudba sa po ňom vráti. -#}
        {%- elif [[ ine("rep") ]] -%}{%- if not hlasi -%}{%- set ns.zabudni = ns.zabudni + [rep] -%}{%- endif -%}
        {%- elif koniec -%}{%- set ns.skonci = ns.skonci + [rep] -%}
        {%- elif z.stav == 'stoji' -%}{%- set ns.hra = ns.hra + [rep] -%}
        {%- elif ticho and not z.get('strop') and rep not in [[ stisene() ]] -%}{%- set ns.strop = ns.strop + [rep] -%}
        {%- elif not ticho and z.get('strop') -%}{%- set ns.rano = ns.rano + [rep] -%}
        {%- endif -%}
        {%- endfor -%}
        {{ {'zabudni': ns.zabudni, 'hra': ns.hra, 'skonci': ns.skonci, 'strop': ns.strop, 'rano': ns.rano} }}
    actions:
      - repeat:
          for_each: "{{ vratit }}"
          sequence:
            - action: script.redimo_domov_hudba_vrat
              data:
                rep: "{{ repeat.item }}"
      - if: "{{ plan.zabudni | length > 0 }}"
        then:
          [[ zapis("plan.zabudni", "none") | trim | indent(10) ]]
      - if: "{{ plan.hra | length > 0 }}"
        then:
          [[ zapis("plan.hra", "{'stav': 'hra', 'od': now().timestamp() | int}") | trim | indent(10) ]]
      # Strop sa použije raz za noc. Keď si potom človek pridá rukou, ostane to tak. Ráno dom sám nezosilní.
      - if: "{{ plan.strop | length > 0 }}"
        then:
          [[ na_strop("plan.strop") | trim | indent(10) ]]
          [[ zapis("plan.strop", "{'strop': true}") | trim | indent(10) ]]
      - if: "{{ plan.rano | length > 0 }}"
        then:
          [[ zapis("plan.rano", "{'strop': false}") | trim | indent(10) ]]
      - if: "{{ plan.skonci | length > 0 }}"
        then:
          - variables:
              znova: "{{ [[ zaznamy() ]].items() | selectattr('1.stav', 'eq', 'konci') | map(attribute=0) | list }}"
          - action: script.redimo_domov_hudba_skonci
            data:
              repy: "{{ plan.skonci }}"
              aj_cudzie: false
            response_variable: koniec
          - variables:
              nejde: "{{ koniec.nezastavene | reject('in', znova) | list }}"
          - if: "{{ nejde | length > 0 }}"
            then:
              - action: script.redimo_domov_napis
                continue_on_error: true
                data:
                  text: >-
                    {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
                    Hudbu {{ [[ kde_slovom("nejde") ]] }} sa mi nepodarilo vypnúť.

[% endif %]
intent_script:
[% for zamer, skript, polia in [
  ("Pusti", "pusti", {"co": "co", "stanica": "stanica"}), ("Dalsia", "dalsia", {}),
  ("Hlasitost", "to", {"povel": "smer", "uroven": "uroven", "menovane": "co"}), ("To", "to", {"povel": "povel"}),
  ("Pokracuj", "pokracuj", {"co": "co"}), ("Zastav", "zastav", {}),
  ("VypniO", "zastav", {"minuty": "minuty"}), ("CoHra", "co_hra", {})] %]
  RedimoDomovHudba[[ zamer ]]:
    action:
      - action: script.redimo_domov_hudba_[[ skript ]]
        continue_on_error: true
        data:
          miestnost: "{{ izba | default('') }}"
          odkial: "{{ preferred_area_id | default('') }}"
[% if zamer in ["Zastav", "To"] %]
          hlasom: true
[% endif %]
[% for pole, slot in polia.items() %]
          [[ pole ]]: "{{ [[ slot ]] | default('') }}"
[% endfor %]
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.odpoved if action_response else 'Nepodarilo sa mi to.' }}"
[% endfor %]
