[# Budík má každý reproduktor z roly budik.reproduktor. Patrí miestnosti, ktorá ho má v profile, inak sa miestnosť zistí
   až v Home Assistante z oblasti reproduktora. V jednej izbe môže zvoniť viacerým ľuďom, preto má každý reproduktor aj ďalšie
   budíky s vlastným časom: spalna, spalna_druhy, spalna_treti. Prvý je ten, na ktorý myslí „zobuď ma“ bez mena.

   Čo sa pamätá pre každý budík:
     cas, opakovanie   čo si človek nastavil
     pre               komu patrí, prázdne, keď to dom nevie
     najblizsie        kedy naozaj zazvoní; posúva sa až po zvonení, preto budík prežije reštart aj výpadok prúdu
     vynechat          deň, v ktorý sa nebudí; pri jednorazovom budíku 2000-01-02 znamená, že v ten deň zvoní namiesto opakovaného
     zvoni             práve zvoní; vypnutím sa zvonenie skončí

   Budík na pracovné dni sviatok a voľno v spoločnom kalendári vynechá, keď je tak nastavený. Vždy podľa najbližsie, ktoré sa každú hodinu
   prepočíta. V pochybnosti zvoní: starý alebo nečitateľný kalendár voľnom nie je a jednorazový budík zvoní aj na sviatok.

   Hlasitosť a stíšenie spred budíka drží sensor.redimo_domov_budik_predtym, prežije reštart. Dvojica je [hlasitosť, stíšený]:
     videne            čo reproduktor naposledy hlásil, keď na ňom budík nehral; vypnutý prehrávač totiž nehlási nič
     povodne           pre každú miestnosť reproduktory, na ktorých budík hrá, a čo sa na nich má vrátiť
     nase              posledné hlasitosti, ktoré na reproduktore nastavil budík; iná je od človeka
     vracia            reproduktory, na ktorých budík skončil a hlasitosť sa ešte vracia: h je dvojica, ktorá sa má vrátiť, nase
                       hlasitosti po budíku, od kedy skončil, najviac dokedy sa to skúša, obsah čo vtedy hral. Po uplynutí času
                       alebo keď začne hrať hudba, záznam ostane len ako pamäť pre ďalší budík, kým hlasitosť niekto nezmení. #]
[% set svetla = roly("budik.svetlo") %]
[% set vas = ("ťa" if profil.asistentka.oslovovanie == "tykanie" else "vás") | safe %]
[% set skontroluj = "skontroluj" if profil.asistentka.oslovovanie == "tykanie" else "skontrolujte" %]
[% set tvoj = ("tvoj" if profil.asistentka.oslovovanie == "tykanie" else "váš") | safe %]
[% set mate = ("máš" if profil.asistentka.oslovovanie == "tykanie" else "máte") | safe %]
[% set povedz_slovo = "povedz" if profil.asistentka.oslovovanie == "tykanie" else "povedzte" %]
[% set kalendare = roly("kalendar.rodina") %]
[% set ns = namespace(izby={}, mena={}, oblasti={}, satelity={}, hovoria={}, pri={}, ine=[]) %]
[% for m in profil.miestnosti %]
[% set _ = ns.oblasti.update({m.id: m.oblast_ha or ""}) %]
[% set _ = m.satelit and ns.satelity.update({m.id: m.satelit}) %]
[% set _ = ns.hovoria.update({m.id: [m.satelit, m.reproduktor] | select | list}) %]
[% set _ = m.satelit and m.reproduktor and ns.pri.update({m.reproduktor: ns.pri.get(m.reproduktor, []) + [m.satelit]}) %]
[% set _ = m.hlasenia and m.reproduktor and m.reproduktor not in roly("budik.reproduktor") and ns.ine.append({"p": m.reproduktor, "izba": "", "m": m.id}) %]
[% endfor %]
[% for e in roly("budik.reproduktor") %]
[% set m = (profil.miestnosti | selectattr("reproduktor", "equalto", e) | list + [none])[0] %]
[% set id = m.id if m else "r_" ~ e.split(".")[1] %]
[% set _ = ns.izby.update({id: {"reproduktor": e, "miestnost": m.id if m else "", "oblast": (m.oblast_ha or "") if m else "",
                                "kde": m.kde if m else "", "zaklad": id}}) %]
[% set _ = ns.mena.update({id: "Budík " ~ (m.kde if m else e.split(".")[1].replace("_", " "))}) %]
[% endfor %]
[% set prva = (ns.izby | list)[0] %]
[% set viac_izieb = ns.izby | length > 1 %]
[# Ďalšie budíky v tej istej izbe idú až za prvé, aby povel bez mena našiel prvý. #]
[% for id, i in ns.izby.items() | list %]
[% for znak, slovom in [("druhy", "druhý"), ("treti", "tretí")] %]
[% set _ = ns.izby.update({id ~ "_" ~ znak: dict(i, zaklad=id)}) %]
[% set _ = ns.mena.update({id ~ "_" ~ znak: ns.mena[id] ~ ", " ~ slovom}) %]
[% endfor %]
[% endfor %]
[# V dome jedného človeka sú všetky budíky jeho a netreba hovoriť, čí sa zmenil. #]
[% set viac_ludi = profil.osoby | rejectattr("rola", "equalto", "host") | list | length > 1 %]
[# Skripty, ktoré pripravujú zvuk. V dome, ktorý nemá čím hovoriť, hlas nie je. #]
[% set pripravuju = ["script.redimo_domov_budik_zahraj"]
     + (["script.redimo_domov_vyslov"] if ns.hovoria.values() | sum(start=[]) else []) %]
[# Budík, ktorého sa povel týka: miestnosť, kde povel zaznel alebo ktorú človek povedal. Inak prázdny text. #]
[% macro izba_povelu() %]
{%- from 'redimo_domov.jinja' import miesto -%}
{%- set text = miestnost | default('', true) | string | trim -%}
{%- set m = miesto(text) | trim if text else '' -%}
{%- set ns = namespace(id='') -%}
{%- for id_, i in izby.items() if text -%}
{%- set oblast = i.oblast or area_id(i.reproduktor) -%}
{%- if not ns.id and ((m and i.miestnost == m) or (oblast and oblast in [text, oblasti.get(m)])) -%}{%- set ns.id = id_ -%}{%- endif -%}
{%- endfor -%}
{{ ns.id }}
[% endmacro %]
[# Kto povie „vypni budík“ vedľa v kuchyni, myslí ten, ktorý práve počuje. #]
[% macro izba_zvoniaca() %]
{%- set ns = namespace(zvonia=[]) -%}
{%- for id_ in izby if is_state('input_boolean.redimo_domov_budik_zvoni_' ~ id_, 'on') -%}{%- set ns.zvonia = ns.zvonia + [id_] -%}{%- endfor -%}
{%- set v_izbe = izby.items() | selectattr('1.zaklad', 'eq', tu) | map(attribute='0') | list -%}
{%- set tu_zvonia = ns.zvonia | select('in', v_izbe) | list -%}
{{ (tu_zvonia or ([tu] if tu and not ns.zvonia else ns.zvonia) or ['[[ prva ]]'])[0] }}
[% endmacro %]
[# Komu budík patrí: meno z vety („zobuď Petra“), inak ten, kto povel poslal zo svojho účtu. Meno, ktoré dom nepozná, ostane, ako
   zaznelo. Hlasová jednotka človeka nepozná, vtedy je prázdne. Premennú context má Home Assistant až v krokoch skriptu. #]
[% macro komu() %]
{%- from 'redimo_domov.jinja' import clen, clen_uctu -%}
{%- set text = kto | default('', true) | string | trim -%}
{{ (clen(text, 'koho') | trim or text[:40]) if text else clen_uctu(context.user_id if context is defined else none) | trim }}
[% endmacro %]
[# Budíky izby zaklad s tým, čo je na nich nastavené, v poradí. #]
[% macro budiky_izby() %]
{%- set ns = namespace(z=[]) -%}
{%- for id_, i in izby.items() if i.zaklad == zaklad -%}
{%- set pre = states('input_text.redimo_domov_budik_pre_' ~ id_) -%}
{%- set opak = states('input_select.redimo_domov_budik_opakovanie_' ~ id_) -%}
{%- set ns.z = ns.z + [{'id': id_, 'opak': opak, 'zapnuty': opak in ['raz', 'pracovné dni', 'každý deň'],
    'pre': pre if pre not in ['unknown', 'unavailable'] else '', 'cas': states('input_datetime.redimo_domov_budik_cas_' ~ id_),
    'kedy': states('input_datetime.redimo_domov_budik_najblizsie_' ~ id_),
    'bez': states('input_datetime.redimo_domov_budik_vynechat_' ~ id_),
    'zvoni': is_state('input_boolean.redimo_domov_budik_zvoni_' ~ id_, 'on')}] -%}
{%- endfor -%}
{{ ns.z }}
[% endmacro %]
[# Budík zo zoznamu tu_su, ktorého sa povel týka: z aplikácie presne ten jeden, inak podľa mena, času a dňa. Kto má vlastný
   účet, ruší svoj. Keď ich ostane viac, výsledok je prázdny a dom sa opýta: budík niekoho iného nesmie zrušiť potichu. #]
[% macro vyber() %]
{%- set menom = kto | default('', true) | string | trim != '' -%}
{%- set zap = tu_su | selectattr('zapnuty') | list -%}
{%- set koho = [pre] if menom else ([pre, ''] if pre else zap | map(attribute='pre') | list) -%}
{%- set jeho = zap | selectattr('pre', 'in', koho) | list -%}
{%- set zvonia = jeho | selectattr('zvoni') | list -%}
{%- set ns = namespace(z=[]) -%}
{%- for b in jeho if not o_kolkej
    or (b.cas[3:5] == o_kolkej[3:5] and (b.cas[:2] | int(-1)) % 12 == (o_kolkej[:2] | int(-2)) % 12) -%}
{%- set ns.z = ns.z + [b] -%}
{%- endfor -%}
{%- set ten_den = ns.z | selectattr('kedy', 'match', vynechat) | list if vynechat else [] -%}
{%- set ns.z = ten_den if ns.z | length > 1 and ten_den else ns.z -%}
{%- if presny or budik | default('') -%}{{ presny }}
{%- elif zvonia or ns.z | length == 1 -%}{{ (zvonia + ns.z)[0].id }}
{%- else -%}{{ '' if zap or menom else zaklad }}
{%- endif -%}
[% endmacro %]
[# „na pracovné dni o šiestej ráno (Jana)“: budík z premennej b, aby ho človek vedel pomenovať. #]
[% macro ktory_je() %]{{ ('na ' ~ b.opak ~ ' ' if b.opak != 'raz' else '') ~ cas_slovom(b.cas, 'o', true) ~ (' (' ~ b.pre ~ ')' if b.pre else '') }}[% endmacro %]
[# Zapnuté budíky izby zo zoznamu tu_su v jednej vete a príklad, ako niektorý zrušiť. #]
[% macro zoznam_budikov() %]
Zapnuté sú{{ ': ' }}
{%- for b in tu_su | selectattr('zapnuty') -%}{{ '; ' if loop.index > 1 }}[[ ktory_je() ]]{%- endfor -%}
. [[ povedz_slovo | capitalize ]] napríklad: {{ 'vynechaj ' ~ slovo_dna if slovo_dna | default('') else 'zruš' }} budík {{ cas_slovom((tu_su | selectattr('zapnuty') | list)[0].cas, 'o') }}.
[%- endmacro %]
[# Prečo sa v deň RRRR-MM-DD nepracuje: volno(deň, kto) je názov sviatku, „voľno“ podľa spoločného kalendára, alebo prázdny
   text. Voľno s menom platí len pre budík toho človeka. Kalendár, ktorý sa viac než deň nepodarilo prečítať, sa neráta. vynecha
   je, či podľa toho budík mlčí. #]
[% macro volno_def() %]
{%- from 'redimo_domov.jinja' import sviatok -%}
{%- set vynecha = is_state('input_select.redimo_domov_budik_sviatky', 'nezvoní') -%}
{%- macro volno(den, kto) -%}
{%- set ns = namespace(v=sviatok(den) | trim) -%}
[% if kalendare %]
{%- for precitane, dni in (state_attr('sensor.redimo_domov_budik_volno', 'kalendare') or {}).values() -%}
{%- if not ns.v and precitane > now().timestamp() - 93600 and ('' in dni.get(den, []) or (kto and kto in dni.get(den, []))) -%}
{%- set ns.v = 'voľno' -%}
{%- endif -%}
{%- endfor -%}
[% endif %]
{{- ns.v -}}
{%- endmacro -%}
[% endmacro %]
[# Kedy zazvoní budík, v sekundách do premennej k, nula, keď to nie je známe. Čas, ktorý pri posune hodín nie je, zazvoní o
   hodinu neskôr. Čas, ktorý je na jeseň dvakrát a pri nastavení budíka už raz bol, znamená ten druhý. #]
[% macro okamih(ktory) %]
{%- set n = states('input_datetime.redimo_domov_budik_najblizsie_' ~ [[ ktory ]]) -%}
{%- if n[4:5] == '-' -%}
{%- set k = strptime(n, '%Y-%m-%d %H:%M:%S').replace(tzinfo=now().tzinfo) -%}
{%- set prvy, druhy = k.timestamp(), k.replace(fold=1).timestamp() -%}
{%- set nastavene = states['input_datetime.redimo_domov_budik_najblizsie_' ~ [[ ktory ]]].last_changed.timestamp() -%}
{%- set k = druhy if prvy < druhy and prvy <= nastavene else prvy -%}
{%- else -%}{%- set k = 0 -%}{%- endif -%}
[% endmacro %]
[# Spoločné premenné: čo je nastavené pre budík izba. #]
[% macro nastavene() %]
opak: "{{ states('input_select.redimo_domov_budik_opakovanie_' ~ izba) }}"
zapnuty: "{{ opak in ['raz', 'pracovné dni', 'každý deň'] }}"
cas_budika: "{{ states('input_datetime.redimo_domov_budik_cas_' ~ izba) }}"
bez_dna: "{{ states('input_datetime.redimo_domov_budik_vynechat_' ~ izba) }}"
zvoni: "{{ is_state('input_boolean.redimo_domov_budik_zvoni_' ~ izba, 'on') }}"
najblizsie: "{{ states('input_datetime.redimo_domov_budik_najblizsie_' ~ izba) }}"
majitel: "{{ states('input_text.redimo_domov_budik_pre_' ~ izba) | replace('unknown', '') | replace('unavailable', '') }}"
zazvoni: >-
  [[ okamih("izba") | trim | indent(2) ]]{{ k }}
[% endmacro %]
[# Ktorý z budíkov izby (moje) je na rade: zo zapnutých, pre ktorých platí podmienka ktory s časom k, ten najskorší. Inak prvy. #]
[% macro na_rade(prvy, moje, ktory) %]
{%- set ns = namespace(id='[[ prvy ]]', kedy=none) -%}
{%- for id_ in [[ moje | y ]]
    if states('input_select.redimo_domov_budik_opakovanie_' ~ id_) in ['raz', 'pracovné dni', 'každý deň'] -%}
[[ okamih("id_") | trim ]]
{%- if [[ ktory | safe ]] and (ns.kedy is none or k < ns.kedy) -%}{%- set ns.id = id_ -%}{%- set ns.kedy = k -%}{%- endif -%}
{%- endfor -%}
{{ ns.id }}
[% endmacro %]
[# Zvoní budík izba? #]
[% set ZVONI = "'input_boolean.redimo_domov_budik_zvoni_' ~ izba" | safe %]
[% macro zije() %]is_state([[ ZVONI ]], 'on')[% endmacro %]
[# Je to stále to zvonenie, ktoré sa začalo v čase zaciatok? Odložený budík zvoní znova a povel spred odloženia už preň neplatí.
   Všetko, čo beží na pozadí, sa na to pýta tesne pred povelom aj hneď po ňom, lebo príprava zvuku trvá niekoľko sekúnd. #]
[% macro to_iste() %]([[ zije() ]] and states[ [[ ZVONI ]] ].last_changed.timestamp() <= zaciatok)[% endmacro %]
[% macro dalej() %][[ to_iste() ]] and now().timestamp() < koniec[% endmacro %]
[% macro uroven() %](cielova * 0.2 ** (1 - [1, (now().timestamp() - zaciatok) / nabeh] | min)) | round(3)[% endmacro %]
[# Reproduktory, na ktorých hral budík izba, a čo sa na nich má vrátiť. #]
[% macro povodne() %]((state_attr('sensor.redimo_domov_budik_predtym', 'povodne') or {}).get(izba) or {})[% endmacro %]
[% macro pamat(co) %](state_attr('sensor.redimo_domov_budik_predtym', '[[ co ]]') or {})[% endmacro %]
[# Reproduktory, na ktorých sa hlasitosť ešte vracia. #]
[% macro vracane() %]([[ pamat("vracia") ]].items() | selectattr('1.najviac', 'gt', now().timestamp()) | map(attribute=0) | list)[% endmacro %]
[# Je hlasitosť h v zozname? Prehrávače ju zaokrúhľujú na celé percentá. #]
[% macro blizko(h, zoznam) %]([[ zoznam | safe ]] | select('number') | select('ge', [[ h | safe ]] - 0.015) | select('le', [[ h | safe ]] + 0.015) | list | length > 0)[% endmacro %]
[# V dome, kde nemá čo hovoriť, modul hlas tieto skripty nemá. #]
[% macro poplach_ide() %][% if ns.hovoria.values() | select | list %](is_state('script.redimo_domov_povedz_poplach', 'on') or is_state('script.redimo_domov_povedz_neskor', 'on'))[% else %]false[% endif %][% endmacro %]
[# Môže na prehrávači z premennej prehravac znieť hlásenie, ktoré nepatrí budíku? Povel stop by ho zrušil. Prehrávač, ktorý povely
   prijíma neskoro, ho ešte ani nemusí hlásiť, preto rozhodujú skripty. Vetu budíka zruší modul hlas sám. Keď sa v izbe práve
   rozpráva jednotka, reproduktor nehovorí. #]
[% macro cudzie_hlasenie() %]
([[ poplach_ide() ]] or (is_state('script.redimo_domov_povedz', 'on') and is_state('script.redimo_domov_budik_hovor', 'off')
 and [[ ns.pri | y ]].get(prehravac, []) | select('is_state', ['listening', 'processing', 'responding']) | list | length == 0))
[%- endmacro %]
[# Ako je na tom vracanie hlasitosti na prehrávači p so záznamom r:
     clovek   hlási hlasitosť, ktorú nenastavil budík ani vracanie
     caka     prehrávač neodpovedá, ešte neprijal predošlý povel, znie poplach alebo zatiaľ nie je jasné, čo hrá
     hotovo   má, čo mal pred budíkom, a nič po budíku na ňom nehrá
     hudba    hrá niečo, čo budík nepustil
     zvysok   stále hrá to, čo pustil budík
     vrat     hlasitosť alebo stíšenie treba poslať znova #]
[% macro vracanie_def() %]
{%- macro vracanie(p, r) -%}
{%- set h = state_attr(p, 'volume_level') -%}
{%- set hra = states(p) in ['playing', 'buffering'] -%}
{%- set obsah = state_attr(p, 'media_content_id') | default('', true) | string -%}
{%- set hudba = (state_attr('sensor.redimo_domov_hudba_stav', 'prehravace') or {}).get(p) or {} -%}
{%- set nova = hudba.get('stav') in ['pusta', 'hra'] and hudba.get('od', 0) >= r.od | int -%}
{%- set hovori = hra and not nova and ('/tts_proxy/' in obsah
    or [[ (["script.redimo_domov_povedz"] + pripravuju) | y ]] | select('is_state', 'on') | list | length > 0) -%}
{%- set od = states[p].last_changed.timestamp() if hra else 0 -%}
{%- set zvysok = hra and not nova and not hovori and ('redimo_domov/budik.wav' in obsah or (obsah == r.obsah and od <= r.od)) -%}
{%- set nejasne = hra and not nova and not hovori and not zvysok and obsah == '' and now().timestamp() - od < 15 -%}
{%- set vratena = (r.h[0] is none or h is none or [[ blizko("h", "[r.h[0]]") ]])
    and not (r.h[1] and state_attr(p, 'is_volume_muted') == false) -%}
{#- Poplach si hlasitosť mení sám a po sebe ju vráti, za zmenu človeka sa preto brať nesmie. -#}
{%- if states(p) in ['unavailable', 'unknown'] or [[ poplach_ide() ]] -%}caka
{%- elif h is not none and r.h[0] is not none and not [[ blizko("h", "(r.nase + [r.h[0]])") ]] -%}clovek
{#- Povel, ktorý ešte čaká v prehrávači, zmenu človeka nezakryje, preto až tu. -#}
{%- elif is_state('script.redimo_domov_budik_zvuk', 'on') or nejasne or (hovori and vratena) -%}caka
{%- elif zvysok -%}zvysok
{%- elif vratena -%}hotovo
{%- elif hra and not hovori -%}hudba
{%- else -%}vrat
{%- endif -%}
{%- endmacro -%}
[% endmacro %]
[# Má miestnosť práve čím hovoriť? Vstup je meno premennej. #]
[% macro ma_hlas(kam) %]([[ ns.hovoria | y ]].get([[ kam ]], []) | reject('is_state', 'unavailable') | reject('is_state', 'unknown') | list | length > 0)[% endmacro %]
[# Reproduktor, ktorý má práve zvoniť vlastným budíkom, sa nechá tak. Prepínač zvoni nestačí, budíky v tej istej minúte
   začínajú naraz. Vstup je premenná s jeho budíkom, prázdny text je reproduktor bez budíka. #]
[% macro ma_vlastny(sused) %]
([[ sused ]] != '' and (
[% for znak in ["", "_druhy", "_treti"] %]
 (not is_state('input_select.redimo_domov_budik_opakovanie_' ~ [[ sused ]] ~ '[[ znak ]]', 'vypnutý')
  and states('input_datetime.redimo_domov_budik_najblizsie_' ~ [[ sused ]] ~ '[[ znak ]]') <= now().strftime('%Y-%m-%d %H:%M:%S'))
[% if not loop.last %]
 or
[% endif %]
[% endfor %]
 ))
[%- endmacro %]
[# Hlasitosť alebo stíšenie na pozadí. Chyba prehrávača by inak zastavila melódiu, ktorá má prísť po nich, aj upratanie po budíku.
   zvuk_hotovy počká, kým sa vykonajú, aby melódia nezačala nahlas. #]
[% macro zvuk(pole, hodnota) %]
- action: script.turn_on
  target:
    entity_id: script.redimo_domov_budik_zvuk
  data:
    variables:
      prehravac: "{{ prehravac }}"
      [[ pole ]]: "{{ [[ hodnota | safe ]] }}"
[% endmacro %]
[% macro zvuk_hotovy() %]
- wait_template: "{{ is_state('script.redimo_domov_budik_zvuk', 'off') }}"
  timeout: 2
  continue_on_timeout: true
[% endmacro %]
[# Vráti prehrávaču z premennej prehravac dvojicu z premennej predtym. #]
[% macro vrat_zvuk() %]
- if: "{{ predtym[0] is not none }}"
  then:
    [[ zvuk("hlasitost", "predtym[0]") | trim | indent(4) ]]
- if: "{{ predtym[1] }}"
  then:
    [[ zvuk("stisit", "true") | trim | indent(4) ]]
[% endmacro %]
[# Stíši prehrávač z premennej prehravac. Prvý povel ide aj vtedy, keď ešte nehrá: pokyn na hranie mohol odísť pred chvíľou. Kým
   ho prehrávač neprijme, ďalšie sa neposielajú. Prišli by neskoro a zastavili by, čo si medzitým niekto pustil. #]
[% macro stichni() %]
- repeat:
    for_each: ["media_player.media_stop", "media_player.media_pause", "media_player.turn_off"]
    sequence:
      - if: >-
          {{ (repeat.index == 1 or (states(prehravac) in ['playing', 'buffering'] and is_state('script.redimo_domov_budik_povel', 'off')))
             and not [[ cudzie_hlasenie() | trim | indent(13) ]] }}
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_budik_povel
            data:
              variables:
                sluzba: "{{ repeat.item }}"
                prehravac: "{{ prehravac }}"
          - wait_template: "{{ states(prehravac) not in ['playing', 'buffering'] }}"
            timeout: 3
            continue_on_timeout: true
[% endmacro %]
[# Veta v miestnosti. Budík je dôvod hovoriť aj v noci a v tichom režime, preto naliehavo. Po vypnutí budíka už nezaznie. #]
[% macro povedz(kam) %]
- action: script.turn_on
  target:
    entity_id: script.redimo_domov_budik_hovor
  data:
    variables:
      text: "{{ vstavaj }}"
      miestnost: "{{ [[ kam ]] }}"
      izba: "{{ izba }}"
      zaciatok: "{{ zaciatok }}"
[% endmacro %]
[# Práve môže znieť poplach, melódia ho nepretne. Budenie počká najviac minútu. #]
[% macro pocka_na_hlasenie() %]
- wait_template: "{{ not is_state('script.redimo_domov_povedz', 'on') or not [[ to_iste() ]] }}"
  timeout: 60
  continue_on_timeout: true
[% endmacro %]
[# To isté v miestnosti kam a počká, kým dohovorí. Chyba hlásenia zvonenie nezastaví. zaznelo() hovorí, či vetu bolo naozaj počuť;
   staršie hlásenie neplatí. #]
[% macro povedz_a_pockaj() %]
[[ povedz("kam") | trim ]]
- wait_template: "{{ not is_state('script.redimo_domov_budik_hovor', 'on') and not is_state('script.redimo_domov_povedz', 'on') }}"
  timeout: 90
  continue_on_timeout: true
[% endmacro %]
[% macro zaznelo() %]
kam in (state_attr('sensor.redimo_domov_povedane', 'pocute') or [])
   and (now() - states['sensor.redimo_domov_povedane'].last_changed).total_seconds() < 15
[%- endmacro %]
[# Najbližší čas budíka po okamihu od, bez dňa bez, na pracovné dni aj bez sviatkov a voľna človeka kto. Vstupy sú mená
   premenných. Voľno dlhšie než štyridsať dní zatiaľ skončí posledným z nich, aby sa budík nikdy nevypol sám; každú hodinu sa to
   prepočíta. #]
[% macro dalsie(cas, opak, od, bez, kto) %]
[[ volno_def() | trim ]]
{%- set ns = namespace(dalsie='', hocico='') -%}
{%- for i in range(40 if [[ cas ]][2:3] == ':' else 0) -%}
{%- if not ns.dalsie -%}
{%- set d = today_at([[ cas ]]) + timedelta(days=i) -%}
{%- set den = d.strftime('%Y-%m-%d') -%}
{%- if d.timestamp() > [[ od ]] | float and den != [[ bez ]] and ([[ opak ]] != 'pracovné dni' or d.weekday() < 5) -%}
{%- set ns.hocico = d.strftime('%Y-%m-%d %H:%M:%S') -%}
{%- if [[ opak ]] != 'pracovné dni' or not vynecha or not volno(den, [[ kto ]]) -%}{%- set ns.dalsie = ns.hocico -%}{%- endif -%}
{%- endif -%}
{%- endif -%}
{%- endfor -%}
{%- set ns.dalsie = ns.dalsie or ns.hocico -%}
[% endmacro %]
[# Dovetok k budíku na pracovné dni, keď zajtra nezvoní pre sviatok alebo voľno. Vstupy sú mená premenných. #]
[% macro zajtra_je(opak, najblizsie, kto) %]
[[ volno_def() | trim ]]
{%- set z = now() + timedelta(days=1) -%}
{%- set preco = volno(z.strftime('%Y-%m-%d'), [[ kto ]]) if [[ opak ]] == 'pracovné dni' and vynecha and z.weekday() < 5
    and [[ najblizsie ]][:10] > z.strftime('%Y-%m-%d') else '' -%}
{{ ' Zajtra ' ~ ('je voľno' if preco == 'voľno' else 'je sviatok, ' ~ preco) ~ '.' if preco }}
[%- endmacro %]
[# „zajtra“ a „o pol siedmej ráno“ z textu 2026-01-15 06:30:00. Medzery okolo makra patria do vety, preto ich neodstraňuje. #]
[% macro den(text) %]
{% set k = strptime([[ text ]], '%Y-%m-%d %H:%M:%S') -%}
{%- set dni = (k.date() - now().date()).days -%}
{{- 'dnes' if dni == 0 else ('zajtra' if dni == 1 else
    ['v pondelok', 'v utorok', 'v stredu', 'vo štvrtok', 'v piatok', 'v sobotu', 'v nedeľu'][k.weekday()]) }}
[% endmacro %]
[% macro kedy(text) %]
[[ den(text) ]]
{{- ' ' ~ cas_slovom(k, 'o', true) }}
[% endmacro %]
[% set zaklady = ns.izby.values() | map(attribute="zaklad") | unique | join(", ") %]
[% macro pole_miestnost() %]
miestnost:
  name: "Miestnosť"
  description: [[ ("Ktorý budík: " ~ zaklady ~ ". Bez hodnoty je to " ~ prva ~ ".") | y ]]
  example: "[[ prva ]]"
  selector:
    text:
[% endmacro %]
# Modul budik, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
input_number:
  redimo_domov_budik_hlasitost:
    name: "Hlasitosť budíka"
    icon: mdi:volume-high
    min: 5
    max: 100
    step: 5
    unit_of_measurement: "%"
    mode: slider
  redimo_domov_budik_trvanie:
    name: "Budík zvoní najviac"
    icon: mdi:timer-outline
    min: 1
    max: 30
    step: 1
    unit_of_measurement: min
    mode: box
[% if svetla %]
  redimo_domov_budik_svitanie:
    name: "Rozsvecovať pred budíkom"
    icon: mdi:weather-sunset-up
    min: 0
    max: 60
    step: 1
    unit_of_measurement: min
    mode: box
[% endif %]

input_select:
  # Prvá hodnota je pre dom, v ktorom budík zvonil už pred touto voľbou. Nový dom dostane druhú.
  redimo_domov_budik_sviatky:
    name: "Budík na pracovné dni cez sviatky a voľno"
    icon: mdi:calendar-star
    options: ["zvoní, deň vopred to povie", "nezvoní", "zvoní"]
[% for id in ns.izby %]
  redimo_domov_budik_opakovanie_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": opakovanie") | y ]]
    icon: mdi:calendar-refresh
    options: ["vypnutý", "raz", "pracovné dni", "každý deň"]
[% endfor %]

input_text:
  redimo_domov_budik_stanica:
    name: "Adresa rádia na budenie"
    icon: mdi:radio
    max: 255
[% for id in ns.izby %]
  redimo_domov_budik_pre_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": komu") | y ]]
    icon: mdi:account-clock
    max: 40
[% endfor %]

input_boolean:
  redimo_domov_budik_radio:
    name: "Budiť rádiom"
    icon: mdi:radio
  redimo_domov_budik_otazka:
    name: "Večer sa opýtať, keď na zajtra nie je budík"
    icon: mdi:chat-question
[% for id in ns.izby %]
  # Po reštarte sa začína s vypnutým, zmeškané zvonenie spustí automatizácia podľa najbližšieho času.
  redimo_domov_budik_zvoni_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": práve zvoní") | y ]]
    icon: mdi:alarm-light
    initial: false
[% endfor %]

input_datetime:
[% for id in ns.izby %]
  redimo_domov_budik_cas_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": čas") | y ]]
    icon: mdi:alarm
    has_date: false
    has_time: true
  redimo_domov_budik_najblizsie_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": najbližšie zazvoní") | y ]]
    icon: mdi:alarm-check
    has_date: true
    has_time: true
  redimo_domov_budik_vynechat_[[ id ]]:
    name: [[ (ns.mena[id] ~ ": vynechať deň") | y ]]
    icon: mdi:alarm-snooze
    has_date: true
    has_time: false
[% endfor %]

template:
  # Všetko sa dopĺňa po reproduktoroch. Prázdne povodne miestnosť vymaže, vracia vymaže reproduktor s hodnotou none.
  - triggers:
      - trigger: event
        event_type: redimo_domov_budik_predtym
    sensor:
      - name: "Redimo Domov budik predtym"
        unique_id: redimo_domov_budik_predtym
        icon: mdi:volume-medium
        state: "{{ now().isoformat() }}"
        attributes:
          videne: >-
            {{ dict((this.attributes.get('videne') or {}).items() | list + (trigger.event.data.get('videne') or {}).items() | list) }}
          povodne: >-
            {%- set doteraz = this.attributes.get('povodne') or {} -%}
            {%- set izba, nove = trigger.event.data.get('izba', ''), trigger.event.data.get('povodne') or {} -%}
            {%- set spolu = dict((doteraz.get(izba) or {}).items() | list + nove.items() | list) if nove else {} -%}
            {{ dict(doteraz.items() | list + [(izba, spolu)]) if izba else doteraz }}
          nase: >-
            {{ dict((this.attributes.get('nase') or {}).items() | list + (trigger.event.data.get('nase') or {}).items() | list) }}
          vracia: >-
            {%- set doteraz, nove = this.attributes.get('vracia') or {}, trigger.event.data.get('vracia') or {} -%}
            {{ dict(dict(doteraz.items() | list + nove.items() | list).items() | rejectattr(1, 'none') | list) }}
[% if kalendare %]
  # Voľno zo spoločných kalendárov: pre každý, kedy sa ho podarilo prečítať, a deň -> komu voľno patrí. Prázdne meno znamená
  # všetkým.
  - triggers:
      - trigger: event
        event_type: redimo_domov_budik_volno
    sensor:
      - name: "Redimo Domov budik volno"
        unique_id: redimo_domov_budik_volno
        icon: mdi:calendar-check
        state: "{{ now().isoformat() }}"
        attributes:
          kalendare: >-
            {{ dict((this.attributes.get('kalendare') or {}).items() | list
                    + [(trigger.event.data.kalendar, [now().timestamp() | int, trigger.event.data.dni])]) }}
[% endif %]

script:
  redimo_domov_budik_nastav:
    alias: "Nastav budík"
    description: >-
      Nastaví budík na čas alebo o koľko minút má zazvoniť a vráti vetu, kedy zazvoní. Doterajší budík toho istého človeka
      nahradí. V jednej miestnosti môže mať budík viac ľudí, vtedy vyplň Komu.
    icon: mdi:alarm-plus
    mode: queued
    max: 5
    fields:
      cas:
        name: "Čas"
        description: "Čas v tvare HH:MM, 24 hodín, napríklad 06:30. Prázdne, keď je vyplnené Za koľko minút."
        example: "06:30"
        selector:
          text:
      minut:
        name: "Za koľko minút"
        description: "O koľko minút od teraz má zazvoniť, najviac 1440. Inak nevypĺňať."
        example: "20"
        selector:
          number:
            min: 1
            max: 1440
      opakovanie:
        name: "Opakovanie"
        description: "raz, pracovné dni alebo každý deň. Bez hodnoty je to raz."
        example: "raz"
        selector:
          text:
      den:
        name: "Deň"
        description: "dnes alebo zajtra. Bez hodnoty je to najbližší možný deň."
        example: "zajtra"
        selector:
          text:
[[ pole_miestnost() | indent(6, true) ]]
      kto:
        name: "Komu"
        description: "Meno človeka, ktorého má zobudiť. Bez hodnoty je to ten, kto o budík žiada."
        example: "Peter"
        selector:
          text:
    # Z hlasu prídu ešte minuta (minúty za hodinou), cast_dna, dalsi („zobuď ma aj o siedmej“) a nejasny: hodina ako „o šiestej“
    # môže byť ranná aj večerná. Z aplikácie príde budik: presne ten budík izby, ktorý má človek pred očami.
    variables:
      izby: [[ ns.izby | y ]]
      oblasti: [[ ns.oblasti | y ]]
      tu: >-
        [[ izba_povelu() | trim | indent(8) ]]
      zaklad: "{{ tu or '[[ prva ]]' }}"
      presny: "{{ budik if budik is defined and budik in izby and izby[budik].zaklad == zaklad else '' }}"
      kde_slovom: >-
        {%- from 'redimo_domov.jinja' import kde -%}
        {{ (izby[zaklad].kde or kde(area_id(izby[zaklad].reproduktor)))
           if zaklad != tu and (miestnost | default('', true) or [[ viac_izieb ]]) else '' }}
      za: "{{ minut | default(0, true) | int(0) }}"
      novy_opak: >-
        {%- set o = opakovanie | default('raz', true) | string | trim | lower -%}
        {{ o if o in ['pracovné dni', 'každý deň'] and za == 0 else 'raz' }}
      tu_su: >-
        [[ budiky_izby() | trim | indent(8) ]]
      # Po polnoci je „zajtra“ ešte ráno, ktoré príde po tejto noci.
      cielovy_den: >-
        {%- set d = den | default('', true) | string | trim | lower -%}
        {{ (now() + timedelta(days=1 if d == 'zajtra' and now().hour >= 5 else 0)).strftime('%Y-%m-%d') if d in ['dnes', 'zajtra'] else '' }}
    sequence:
      - variables:
          pre: >-
            [[ komu() | trim | indent(12) ]]
          nove: >-
            {%- set text = cas | default('', true) | string | trim -%}
            {%- set c = text.split(':') -%}
            {%- set h = c[0] | int(-1) -%}
            {%- set m = (c[1] | int(-1) if c | length > 1 else 0) + minuta | default(0, true) | int(0) -%}
            {%- set pol = h % 12 -%}
            {%- set cast = cast_dna | default('', true) -%}
            {%- if not (nejasny | default(false) | bool(false)) or h < 1 or h > 12 -%}{%- set hodiny = [h] -%}
            {%- elif cast == 'rano' -%}{%- set hodiny = [pol] -%}
            {%- elif cast == 'vecer' -%}{%- set hodiny = [pol + 12] -%}
            {%- elif cast == 'noc' -%}{%- set hodiny = [pol if pol < 6 else pol + 12] -%}
            {%- elif novy_opak == 'raz' -%}{%- set hodiny = [pol, pol + 12] -%}
            {#- Opakovaný budík bez časti dňa je ranný, inak by „pracovné dni o šiestej“ povedané doobeda budili podvečer. -#}
            {%- else -%}{%- set hodiny = [h] -%}
            {%- endif -%}
            [[ volno_def() | trim | indent(12) ]]
            {%- set majitel = states('input_text.redimo_domov_budik_pre_' ~ presny) if presny else pre -%}
            {%- set ns = namespace(d=none, hocico=none, i=0) -%}
            {%- if 0 < za <= 1440 -%}
            {{ (utcnow() + timedelta(minutes=za, seconds=30)).astimezone(now().tzinfo).strftime('%Y-%m-%d %H:%M:00') }}
            {%- elif text | regex_match('^[0-9]{1,2}(:[0-9]{2}){0,2}$') and 0 <= h < 24 and 0 <= m < 60 and za == 0 -%}
            {%- for i in range(40) -%}
            {%- for x in hodiny if ns.d is none or ns.i == i -%}
            {%- set d = today_at('%02d:%02d' % (x, m)) + timedelta(days=i) -%}
            {%- if d.timestamp() <= now().timestamp() < d.replace(fold=1).timestamp() -%}{%- set d = d.replace(fold=1) -%}{%- endif -%}
            {%- if d.timestamp() > now().timestamp() and (not cielovy_den or d.strftime('%Y-%m-%d') == cielovy_den)
                and (novy_opak != 'pracovné dni' or d.weekday() < 5) and (ns.d is none or d < ns.d) -%}
            {%- set ns.hocico = d -%}
            {%- if novy_opak != 'pracovné dni' or not vynecha or not volno(d.strftime('%Y-%m-%d'), majitel) -%}
            {%- set ns.d = d -%}{%- set ns.i = i -%}
            {%- endif -%}
            {%- endif -%}
            {%- endfor -%}
            {%- endfor -%}
            {%- set ns.d = ns.d or ns.hocico -%}
            {{ ns.d.strftime('%Y-%m-%d %H:%M:%S') if ns.d is not none else '' }}
            {%- endif -%}
          # Ktorý budík izby to bude: svoj toho istého druhu (jednorazový, opakovaný) sa zmení, inak pribudne ďalší. Kto svoj
          # ešte nemá, zmení ten, pri ktorom meno nie je. Budík s iným menom sa neprepíše nikdy.
          izba: >-
            {%- set menom = kto | default('', true) | string | trim != '' -%}
            {%- set zap = tu_su | selectattr('zapnuty') | list -%}
            {%- set svoje = zap | selectattr('pre', 'eq', pre) | list
                or ([] if menom else zap | selectattr('pre', 'eq', '') | list) -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for b in svoje if (b.opak == 'raz') == (novy_opak == 'raz') and not dalsi | default(false) | bool(false) -%}
            {%- set ns.z = ns.z + [b.id] -%}
            {%- endfor -%}
            {%- set volne = tu_su | rejectattr('zapnuty') | map(attribute='id') | list -%}
            {{ presny if presny or budik | default('') else (ns.z + volne + [''])[0] }}
          zvoniaci: "{{ (tu_su | selectattr('zvoni') | map(attribute='id') | list + [''])[0] }}"
          # Čo sa tým prepíše. V dome viacerých ľudí to môže patriť niekomu, kto o zmene nevie, preto sa to povie.
          prepisany: >-
            {{ tu_su | selectattr('id', 'eq', izba) | selectattr('zapnuty') | rejectattr('zvoni') | list
               if [[ viac_ludi ]] and not pre and not presny else [] }}
          bol_namiesto: >-
            {{ tu_su | selectattr('id', 'eq', izba) | selectattr('zapnuty') | selectattr('bez', 'eq', '2000-01-02') | list | length > 0 }}
      - if: "{{ nove == '' or izba == '' }}"
        then:
          - variables:
              vysledok:
                ok: false
                veta: >-
                  {%- from 'redimo_domov.jinja' import cas_slovom -%}
                  {%- if nove == '' -%}
                  {{ 'Ten čas už bol, budík som nemenila.' if cielovy_den else
                     'Nerozumela som, na kedy budík nastaviť. Nič som nemenila.' }}
                  {%- elif budik | default('') -%}Taký budík tu nemám. Nič som nemenila.
                  {%- else -%}Viac budíkov už v tejto izbe mať neviem. [[ zoznam_budikov() | trim | indent(18) ]]
                  {%- endif -%}
          - stop: "Nie je jasné, na kedy alebo ktorý."
            response_variable: vysledok
      - if: "{{ bol_namiesto }}"
        then:
          - action: script.redimo_domov_budik_vrat
            continue_on_error: true
            data:
              budik: "{{ izba }}"
      # „Zobuď ma zajtra o ôsmej“ pri budíku na každý deň o šiestej: ten istý človek (alebo oba bez mena) chce ísť raz inokedy.
      # Opakovaný sa na ten deň vynechá. Budík s iným menom zazvoní aj tak a povie sa to.
      - variables:
          teraz_su: >-
            [[ budiky_izby() | trim | indent(12) ]]
          ine: >-
            {{ teraz_su | selectattr('zapnuty') | rejectattr('id', 'in', [izba, zvoniaci]) | selectattr('kedy', 'match', nove[:10])
               | list if not dalsi | default(false) | bool(false) else [] }}
          namiesto: >-
            {{ ine | selectattr('pre', 'eq', pre) | rejectattr('opak', 'eq', 'raz') | list
               if novy_opak == 'raz' and za == 0 and (bol_namiesto or not presny) else [] }}
          tiez: >-
            {%- set mozno_jeho = ['', pre] if pre else ine | map(attribute='pre') | list -%}
            {{ ine | rejectattr('id', 'in', namiesto | map(attribute='id') | list) | selectattr('pre', 'in', mozno_jeho) | list
               if not presny else [] }}
      # Keď v miestnosti práve zvoní, nový čas zvonenie ukončí. Opakovaný budík pritom ostane na ďalší deň.
      - if: "{{ zvoniaci != '' }}"
        then:
          - action: script.turn_on
            target:
              entity_id: script.redimo_domov_budik_ukonci
            data:
              variables:
                izba: "{{ zvoniaci }}"
                ako: "{{ 'odklad' if zvoniaci == izba else 'vynechat' }}"
                nove: "{{ nove if zvoniaci == izba else '' }}"
                bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
      - action: input_datetime.set_datetime
        target:
          entity_id: "input_datetime.redimo_domov_budik_vynechat_{{ izba }}"
        data:
          date: "{{ '2000-01-02' if namiesto else '2000-01-01' }}"
      - action: input_datetime.set_datetime
        target:
          entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ izba }}"
        data:
          datetime: "{{ nove }}"
      - action: input_datetime.set_datetime
        target:
          entity_id: "input_datetime.redimo_domov_budik_cas_{{ izba }}"
        data:
          time: "{{ nove[11:] }}"
      # Meno pri zmene času v aplikácii ostáva, komu bol.
      - if: "{{ not presny }}"
        then:
          - action: input_text.set_value
            continue_on_error: true
            target:
              entity_id: "input_text.redimo_domov_budik_pre_{{ izba }}"
            data:
              value: "{{ pre }}"
      - action: input_select.select_option
        target:
          entity_id: "input_select.redimo_domov_budik_opakovanie_{{ izba }}"
        data:
          option: "{{ novy_opak }}"
      - repeat:
          for_each: "{{ namiesto }}"
          sequence:
            - variables:
                teraz: "{{ now().timestamp() }}"
                bez: "{{ nove[:10] }}"
                jeho_cas: "{{ repeat.item.cas }}"
                jeho_opak: "{{ repeat.item.opak }}"
                potom: >-
                  [[ dalsie("jeho_cas", "jeho_opak", "teraz", "bez", "pre") | trim | indent(18) ]]{{ ns.dalsie }}
            - action: input_datetime.set_datetime
              target:
                entity_id: "input_datetime.redimo_domov_budik_vynechat_{{ repeat.item.id }}"
              data:
                date: "{{ bez }}"
            - action: input_datetime.set_datetime
              target:
                entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ repeat.item.id }}"
              data:
                datetime: "{{ potom }}"
      # Potvrdí len to, čo je naozaj zapísané.
      - wait_template: >-
          {{ is_state('input_datetime.redimo_domov_budik_najblizsie_' ~ izba, nove)
             and is_state('input_select.redimo_domov_budik_opakovanie_' ~ izba, novy_opak) }}
        timeout: 3
        continue_on_timeout: true
      - variables:
          vysledok:
            ok: "{{ wait.completed }}"
            veta: >-
              {%- from 'redimo_domov.jinja' import cas_slovom -%}
              {%- set dni = (strptime(nove[:10], '%Y-%m-%d').date() - now().date()).days -%}
              {%- set den_slovom = 'dnes' if dni == 0 else ('zajtra' if dni == 1 else '') -%}
              {%- if not wait.completed -%}Budík sa mi nepodarilo nastaviť.
              {%- else -%}
              {%- set komu_ho = kto | default('', true) | string | trim -%}
              {%- if novy_opak == 'raz' -%}Dobre, {{ 'budík (' ~ pre ~ ') zazvoní' if komu_ho and komu_ho == pre else 'zobudím ' ~ (komu_ho or '[[ vas ]]') }}{{ ' ' ~ kde_slovom if kde_slovom }} [[ kedy("nove") | trim | indent(14) ]].
              {%- else -%}Dobre, budík{{ ' ' ~ kde_slovom if kde_slovom }}{{ ' (' ~ pre ~ ')' if pre }} je na {{ novy_opak }} {{ cas_slovom(nove[11:], 'o', true) }}. Prvý raz zazvoní [[ den("nove") | trim | indent(14) ]].
              [[ zajtra_je("novy_opak", "nove", "pre") | trim | indent(14) ]]
              {%- if is_state('input_boolean.redimo_domov_dovolenka', 'on') %} Kým je zapnutá dovolenka, nezvoní.{%- endif -%}
              {%- endif -%}
              {#- Budík nesmie zmiznúť ani pribudnúť potichu. -#}
              {%- for b in prepisany if b.kedy != nove or b.opak != novy_opak %} Doterajší budík [[ ktory_je() ]] tým neplatí.{%- endfor -%}
              {%- for b in namiesto %} Budík [[ ktory_je() ]] {{ den_slovom }} nezazvoní.{%- endfor -%}
              {%- for b in tiez[:1] %} Budík [[ ktory_je() ]] zazvoní tiež. Ak nemá, [[ povedz_slovo ]]: {{ 'vynechaj ' ~ den_slovom if den_slovom else 'zruš' }} budík {{ cas_slovom(b.cas, 'o') }}.{%- endfor -%}
              {%- if states(izby[izba].reproduktor) in ['unavailable', 'unknown'] %} Reproduktor však teraz neodpovedá, [[ skontroluj ]] ho.{%- endif -%}
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  # Jednorazový budík zvoní v ten deň namiesto opakovaného. Keď ho človek zruší alebo zmení skôr, než zazvonil, opakovaný sa
  # vráti.
  redimo_domov_budik_vrat:
    alias: "Redimo Domov: vráť opakovaný budík"
    mode: queued
    max: 10
    variables:
      izby: [[ ns.izby | y ]]
      zaklad: "{{ izby[budik].zaklad }}"
      den: "{{ states('input_datetime.redimo_domov_budik_najblizsie_' ~ budik)[:10] }}"
      namiesto: "{{ is_state('input_datetime.redimo_domov_budik_vynechat_' ~ budik, '2000-01-02') }}"
      tu_su: >-
        [[ budiky_izby() | trim | indent(8) ]]
      teraz: "{{ now().timestamp() }}"
    sequence:
      - condition: template
        value_template: "{{ namiesto }}"
      - repeat:
          for_each: "{{ tu_su | selectattr('zapnuty') | rejectattr('opak', 'eq', 'raz') | selectattr('bez', 'eq', den) | list }}"
          sequence:
            - variables:
                ziadny: ""
                jeho_cas: "{{ repeat.item.cas }}"
                jeho_opak: "{{ repeat.item.opak }}"
                jeho_pre: "{{ repeat.item.pre }}"
                potom: >-
                  [[ dalsie("jeho_cas", "jeho_opak", "teraz", "ziadny", "jeho_pre") | trim | indent(18) ]]{{ ns.dalsie }}
            - action: input_datetime.set_datetime
              target:
                entity_id: "input_datetime.redimo_domov_budik_vynechat_{{ repeat.item.id }}"
              data:
                date: "2000-01-01"
            - action: input_datetime.set_datetime
              target:
                entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ repeat.item.id }}"
              data:
                datetime: "{{ potom }}"
      - action: input_datetime.set_datetime
        target:
          entity_id: "input_datetime.redimo_domov_budik_vynechat_{{ budik }}"
        data:
          date: "2000-01-01"

  redimo_domov_budik_zrus:
    alias: "Zruš budík"
    description: >-
      Zruší budík alebo vynechá jeden deň a vráti vetu, ako to dopadlo. Keď budík práve zvoní, len ho vypne.
    icon: mdi:alarm-off
    mode: queued
    max: 5
    fields:
      den:
        name: "Vynechať deň"
        description: "dnes alebo zajtra, keď sa má vynechať len jeden deň. Bez hodnoty sa budík zruší celý."
        example: "zajtra"
        selector:
          text:
[[ pole_miestnost() | indent(6, true) ]]
      kto:
        name: "Koho"
        description: "Meno človeka, ktorého budík sa má zrušiť, keď ich je v miestnosti viac."
        example: "Peter"
        selector:
          text:
    # Z hlasu príde ešte cas, minuta a cast_dna: „zruš budík o šiestej“. Z aplikácie budik, presne ten jeden.
    variables:
      izby: [[ ns.izby | y ]]
      oblasti: [[ ns.oblasti | y ]]
      tu: >-
        [[ izba_povelu() | trim | indent(8) ]]
      slovo_dna: "{{ den | default('', true) | string | trim | lower }}"
      vynechat: >-
        {{ (now() + timedelta(days=1 if slovo_dna == 'zajtra' and now().hour >= 5 else 0)).strftime('%Y-%m-%d')
           if slovo_dna in ['dnes', 'zajtra'] else '' }}
      # „Dnes ma nebuď“ z izby bez budíka patrí tomu, ktorý práve počuť.
      najblizsi_budik: >-
        {%- if slovo_dna and (tu or slovo_dna != 'dnes') -%}{{ tu or '[[ prva ]]' }}
        {%- else -%}
        [[ izba_zvoniaca() | trim | indent(8) ]]
        {%- endif -%}
      zaklad: "{{ izby[najblizsi_budik].zaklad }}"
      presny: "{{ budik if budik is defined and budik in izby and izby[budik].zaklad == zaklad else '' }}"
    sequence:
      - variables:
          pre: >-
            [[ komu() | trim | indent(12) ]]
          tu_su: >-
            [[ budiky_izby() | trim | indent(12) ]]
          o_kolkej: >-
            {%- set c = (cas | default('', true) | string).split(':') -%}
            {{ '%02d:%02d' % (c[0] | int(0), c[1] | int(0) + minuta | default(0, true) | int(0)) if c | length > 1 else '' }}
          ktory: >-
            [[ vyber() | trim | indent(12) ]]
          izba: "{{ ktory or zaklad }}"
[[ nastavene() | indent(10, true) ]]
          teraz: "{{ now().timestamp() }}"
          dnesny: "{{ vynechat == now().strftime('%Y-%m-%d') }}"
          # Kedy zazvoní, keď sa ten deň vynechá. Jednorazový budík na iný deň ostáva, ako bol.
          po_vynechani: >-
            {%- if najblizsie[:10] != vynechat and not (zvoni and dnesny) -%}{{ najblizsie }}
            {%- else -%}
            [[ dalsie("cas_budika", "opak", "teraz", "vynechat", "majitel") | trim | indent(12) ]]{{ ns.dalsie }}
            {%- endif -%}
      - if: "{{ ktory == '' }}"
        then:
          - variables:
              vysledok:
                ok: false
                veta: >-
                  {%- from 'redimo_domov.jinja' import cas_slovom -%}
                  {%- set jediny = tu_su | selectattr('zapnuty') | list | length == 1 -%}
                  {%- set komu_ho = pre if kto | default('', true) | string | trim or jediny else '' -%}
                  {%- if budik | default('') -%}Taký budík tu nemám. Nič som nezrušila.
                  {%- elif not tu_su | selectattr('zapnuty') | list -%}Budík nie je nastavený.
                  {%- else -%}
                  {{ 'Budík o tomto čase tu nemám.' if o_kolkej else ('Pre meno ' ~ komu_ho ~ ' tu budík nemám.' if komu_ho
                     else 'Budíkov je tu viac, nič som nezrušila.') }} [[ zoznam_budikov() | trim | indent(18) ]]
                  {%- endif -%}
          - stop: "Nie je jasné, ktorý."
            response_variable: vysledok
      - choose:
          - conditions: "{{ zvoni and (vynechat == '' or (dnesny and opak == 'raz')) }}"
            sequence:
              - action: script.redimo_domov_budik_zastav
                data:
                  miestnost: "{{ izby[izba].oblast or area_id(izby[izba].reproduktor) or '' }}"
                  bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
                response_variable: vysledok
              - stop: "Zvonenie je vypnuté."
                response_variable: vysledok
          - conditions: "{{ not zapnuty }}"
            sequence:
              - variables:
                  vysledok: {ok: true, veta: "Budík nie je nastavený."}
              - stop: "Niet čo rušiť."
                response_variable: vysledok
          - conditions: "{{ vynechat != '' and not (opak == 'raz' and najblizsie[:10] == vynechat) }}"
            sequence:
              - if: "{{ opak != 'raz' }}"
                then:
                  - action: input_datetime.set_datetime
                    target:
                      entity_id: "input_datetime.redimo_domov_budik_vynechat_{{ izba }}"
                    data:
                      date: "{{ vynechat }}"
                  - action: input_datetime.set_datetime
                    target:
                      entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ izba }}"
                    data:
                      datetime: "{{ po_vynechani }}"
              - if: "{{ zvoni and dnesny }}"
                then:
                  - action: script.turn_on
                    target:
                      entity_id: script.redimo_domov_budik_ukonci
                    data:
                      variables:
                        izba: "{{ izba }}"
                        ako: clovek
                        nove: "{{ po_vynechani }}"
                        bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
              - wait_template: >-
                  {{ is_state('input_datetime.redimo_domov_budik_najblizsie_' ~ izba, po_vynechani)
                     and not (dnesny and [[ zije() ]]) }}
                timeout: 3
                continue_on_timeout: true
              - variables:
                  vysledok:
                    ok: "{{ wait.completed }}"
                    veta: >-
                      {%- from 'redimo_domov.jinja' import cas_slovom -%}
                      {%- if not wait.completed -%}Budík sa mi nepodarilo zmeniť.
                      {#- Po polnoci je „zajtra“ ešte dnešné ráno, hovorí sa deň podľa kalendára. -#}
                      {%- else -%}Dobre, {{ slovo_dna if slovo_dna == 'dnes' or not dnesny else ('dnes ráno' if cas_budika < '12' else 'dnes') }} {{ kto | default('', true) | string | trim or '[[ vas ]]' }} budiť nebudem. Najbližšie zazvoní [[ kedy("po_vynechani") | trim | indent(22) ]].
                      {%- endif -%}
              - stop: "Hotovo."
                response_variable: vysledok
        default:
          # Kto povedal „zajtra ma nebuď“, nechce ani opakovaný budík, ktorý ten jednorazový na zajtra nahradil. Inak sa
          # opakovaný vráti.
          - variables:
              vratia_sa: >-
                {{ tu_su | selectattr('zapnuty') | rejectattr('opak', 'eq', 'raz') | selectattr('bez', 'eq', najblizsie[:10])
                   | list if opak == 'raz' and bez_dna == '2000-01-02' and vynechat == '' else [] }}
          - if: "{{ bez_dna == '2000-01-02' and vynechat != '' }}"
            then:
              - action: input_datetime.set_datetime
                target:
                  entity_id: "input_datetime.redimo_domov_budik_vynechat_{{ izba }}"
                data:
                  date: "2000-01-01"
          - if: "{{ vratia_sa | length > 0 }}"
            then:
              - action: script.redimo_domov_budik_vrat
                continue_on_error: true
                data:
                  budik: "{{ izba }}"
          - action: input_select.select_option
            target:
              entity_id: "input_select.redimo_domov_budik_opakovanie_{{ izba }}"
            data:
              option: "vypnutý"
          - wait_template: "{{ is_state('input_select.redimo_domov_budik_opakovanie_' ~ izba, 'vypnutý') }}"
            timeout: 3
            continue_on_timeout: true
          - variables:
              vysledok:
                ok: "{{ wait.completed }}"
                veta: >-
                  {%- from 'redimo_domov.jinja' import cas_slovom -%}
                  {%- if not wait.completed -%}Budík sa mi nepodarilo zrušiť.
                  {%- elif opak == 'raz' -%}Dobre, budík [[ kedy("najblizsie") | trim | indent(18) ]]{{ ' (' ~ majitel ~ ')' if majitel }} je zrušený.
                  {%- else -%}Dobre, budík na {{ opak }} {{ cas_slovom(cas_budika, 'o', true) }}{{ ' (' ~ majitel ~ ')' if majitel }} je zrušený.
                  {%- endif -%}
                  {%- for b in vratia_sa %} Budík [[ ktory_je() ]] zazvoní ako zvyčajne.{%- endfor -%}
          - stop: "Hotovo."
            response_variable: vysledok

  redimo_domov_budik_zastav:
    alias: "Zastav budík"
    description: >-
      Vypne budík, ktorý práve zvoní, alebo ho odloží, a vráti vetu, ako to dopadlo. Keď nezvoní a má zazvoniť do troch
      hodín, dnešné budenie vynechá. Inak budík zruší.
    icon: mdi:alarm-snooze
    mode: queued
    max: 5
    fields:
      odloz_minut:
        name: "Odložiť o minúty"
        description: "O koľko minút sa má zvoniaci budík odložiť, zvyčajne 10. Bez hodnoty sa vypne."
        example: "10"
        selector:
          number:
            min: 1
            max: 60
[[ pole_miestnost() | indent(6, true) ]]
    # Z vety „už som hore“ príde ešte hore: budík, ktorý má zvoniť až neskôr, vtedy ostáva.
    variables:
      izby: [[ ns.izby | y ]]
      oblasti: [[ ns.oblasti | y ]]
      tu: >-
        [[ izba_povelu() | trim | indent(8) ]]
      zvoniaca: >-
        [[ izba_zvoniaca() | trim | indent(8) ]]
      zaklad: "{{ izby[zvoniaca].zaklad }}"
      tu_su: >-
        [[ budiky_izby() | trim | indent(8) ]]
    sequence:
      # Keď v izbe nič nezvoní, patrí „už som hore“ aj „vypni budík“ jedinému budíku, inak budíku toho, kto to hovorí zo svojho
      # účtu. Kde to nie je jasné, ostanú všetky: ráno môže vstať jeden a druhý ešte musí zazvoniť.
      - variables:
          pre: >-
            [[ komu() | trim | indent(12) ]]
          jeho: >-
            {{ tu_su | selectattr('zapnuty') | selectattr('pre', 'eq', pre) | map(attribute='id') | list if pre else [] }}
          zapnute: "{{ tu_su | selectattr('zapnuty') | map(attribute='id') | list }}"
          izba: >-
            {{ zvoniaca if tu_su | selectattr('zvoni') | list
               else ((zapnute if zapnute | length == 1 else jeho) + [zvoniaca])[0] }}
          nejasny: "{{ zapnute | length > 1 and not jeho and not tu_su | selectattr('zvoni') | list }}"
[[ nastavene() | indent(10, true) ]]
          minut: "{{ [odloz_minut | default(0, true) | int(0), 60] | min }}"
          po_budiku: >-
            [[ dalsie("cas_budika", "opak", "zazvoni", "bez_dna", "majitel") | trim | indent(12) ]]{{ ns.dalsie }}
          onedlho: "{{ zapnuty and 0 < zazvoni - now().timestamp() < 10800 }}"
          # Meno toho, komu v tú istú minútu a v tej istej izbe zvonil spolu s týmto ešte jeden budík.
          aj_pre: >-
            {{ tu_su | selectattr('zapnuty') | rejectattr('id', 'eq', izba) | selectattr('kedy', 'eq', najblizsie)
               | map(attribute='pre') | select | list | join(', ') }}
      # Premenná z vetvy sa von nemusí dostať, preto odpoveď vracia každá vetva sama.
      - choose:
          - conditions: "{{ nejasny and minut == 0 and hore | default(false) | bool(false) }}"
            sequence:
              - variables:
                  vysledok:
                    ok: true
                    veta: >-
                      {%- from 'redimo_domov.jinja' import cas_slovom -%}
                      Dobre. Budíky ostávajú, neviem, ktorý je [[ tvoj ]]. [[ zoznam_budikov() | trim | indent(22) ]]
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ zvoni }}"
            sequence:
              - action: script.turn_on
                target:
                  entity_id: script.redimo_domov_budik_ukonci
                data:
                  variables:
                    izba: "{{ izba }}"
                    ako: "{{ 'odklad' if minut > 0 else 'clovek' }}"
                    nove: "{{ (utcnow() + timedelta(minutes=minut, seconds=30)).astimezone(now().tzinfo).strftime('%Y-%m-%d %H:%M:00') if minut > 0 else '' }}"
                    vsetky: "{{ minut > 0 }}"
                    bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
              - wait_template: "{{ is_state('input_boolean.redimo_domov_budik_zvoni_' ~ izba, 'off') }}"
                timeout: 3
                continue_on_timeout: true
              - variables:
                  vysledok:
                    ok: "{{ wait.completed }}"
                    veta: >-
                      {%- from 'redimo_domov.jinja' import pocet_slovom -%}
                      {%- if not wait.completed -%}Budík sa mi nepodarilo vypnúť.
                      {%- elif minut > 0 -%}Dobre, zazvoním znova o {{ 'minútu' if minut == 1 else pocet_slovom(minut, 'minútu', 'minúty', 'minút', 'z') }}.
                      {%- else -%}Budík je vypnutý.{{ ' Dobré ráno.' if 4 <= now().hour < 11 }}{{ ' Zvonil aj pre meno ' ~ aj_pre ~ '.' if aj_pre }}
                      {%- endif -%}
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ minut > 0 }}"
            sequence:
              - variables:
                  vysledok: {ok: false, veta: "Budík teraz nezvoní, nie je čo odložiť."}
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ not zapnuty }}"
            sequence:
              - variables:
                  vysledok:
                    ok: true
                    veta: "{{ 'Dobre.' if hore | default(false) | bool(false) else 'Budík nie je nastavený.' }}"
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ onedlho and not nejasny }}"
            sequence:
              - action: script.redimo_domov_budik_ukonci
                data:
                  izba: "{{ izba }}"
                  ako: vynechat
                  nove: "{{ po_budiku }}"
                  bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
              - variables:
                  vysledok:
                    ok: true
                    veta: >-
                      {%- from 'redimo_domov.jinja' import cas_slovom -%}
                      Dobre, [[ kedy("najblizsie") | trim | indent(22) ]] už budiť nebudem.
                      {%- if opak != 'raz' and po_budiku %} Ďalší budík je [[ kedy("po_budiku") | trim | indent(22) ]].{%- endif -%}
              - stop: "Hotovo."
                response_variable: vysledok
          - conditions: "{{ hore | default(false) | bool(false) }}"
            sequence:
              - variables:
                  vysledok:
                    ok: true
                    veta: >-
                      {%- from 'redimo_domov.jinja' import cas_slovom -%}
                      Dobre. Budík ostáva, zazvoní [[ kedy("najblizsie") | trim | indent(22) ]].
              - stop: "Hotovo."
                response_variable: vysledok
        default:
          - action: script.redimo_domov_budik_zrus
            data:
              miestnost: "{{ izby[izba].oblast or area_id(izby[izba].reproduktor) or '' }}"
              budik: "{{ '' if nejasny else izba }}"
              bez_hlasenia: "{{ bez_hlasenia | default(false) }}"
            response_variable: vysledok
          - stop: "Budík je zrušený."
            response_variable: vysledok

  redimo_domov_budik_kedy:
    alias: "Kedy zvoní budík"
    description: >-
      Vráti vetu, kedy najbližšie zazvoní budík. Nič nemení.
    icon: mdi:alarm-check
    mode: parallel
    max: 5
    fields:
[[ pole_miestnost() | indent(6, true) ]]
    variables:
      izby: [[ ns.izby | y ]]
      oblasti: [[ ns.oblasti | y ]]
      tu: >-
        [[ izba_povelu() | trim | indent(8) ]]
      izba: "{{ tu or '[[ prva ]]' }}"
    sequence:
      - variables:
          vysledok:
            ok: true
            veta: >-
              {%- from 'redimo_domov.jinja' import cas_slovom, kde -%}
              {%- set ns = namespace(vety=[], tu=[]) -%}
              {%- set zaklad = izby[izba].zaklad -%}
              {%- for id_, i in izby.items() -%}
              {%- set pre = states('input_text.redimo_domov_budik_pre_' ~ id_) -%}
              {%- set pre = pre if pre not in ['unknown', 'unavailable'] else '' -%}
              {%- set najblizsie = states('input_datetime.redimo_domov_budik_najblizsie_' ~ id_) -%}
              {%- set opak = states('input_select.redimo_domov_budik_opakovanie_' ~ id_) -%}
              {%- set miesto_budika = i.kde or kde(area_id(i.reproduktor)) -%}
              {%- if opak in ['raz', 'pracovné dni', 'každý deň'] and najblizsie[4:5] == '-' -%}
              {%- set veta -%}
              Budík{{ ' ' ~ miesto_budika if miesto_budika and [[ viac_izieb ]] }}{{ ' (' ~ pre ~ ')' if pre }}{{ ' ' -}}
              {%- if is_state('input_boolean.redimo_domov_budik_zvoni_' ~ id_, 'on') -%}práve zvoní.
              {%- elif opak != 'raz' and is_state('input_boolean.redimo_domov_dovolenka', 'on') -%}
              je na {{ opak }} {{ cas_slovom(najblizsie, 'o', true) }}, ale kým je zapnutá dovolenka, nezvoní.
              {%- else -%}zazvoní [[ kedy("najblizsie") | trim | indent(14) ]].{{ ' Je na ' ~ opak ~ '.' if opak != 'raz' }}
              [[ zajtra_je("opak", "najblizsie", "pre") | trim | indent(14) ]]
              {%- endif -%}
              {%- endset -%}
              {%- if i.zaklad == zaklad -%}{%- set ns.tu = ns.tu + [veta] -%}
              {%- else -%}{%- set ns.vety = ns.vety + [veta] -%}
              {%- endif -%}
              {%- endif -%}
              {%- endfor -%}
              {%- if [[ viac_izieb ]] and zaklad == tu and not ns.tu -%}
              {%- set ns.tu = ['Budík ' ~ (izby[tu].kde or kde(area_id(izby[tu].reproduktor))) ~ ' nie je nastavený.'] -%}
              {%- endif -%}
              {%- set ns.vety = ns.tu + ns.vety -%}
              {{ ns.vety | join(' ') if ns.vety else 'Budík nie je nastavený.' }}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_budik_volby:
    alias: "Budík cez sviatky a večerná otázka"
    description: >-
      Určí, či má budík na pracovné dni zvoniť aj cez sviatky a voľno a či sa má dom večer opýtať, keď na zajtra budík nie je.
      Vráti vetu, čo platí.
    icon: mdi:calendar-star
    mode: queued
    max: 5
    fields:
      sviatky:
        name: "Cez sviatky a voľno"
        description: "zvoní alebo nezvoní. Bez hodnoty sa nemení."
        example: "nezvoní"
        selector:
          text:
      otazka:
        name: "Večer sa opýtať"
        description: "áno, keď sa má dom večer opýtať, na koľkú nastaviť budík. nie to vypne. Bez hodnoty sa nemení."
        example: "áno"
        selector:
          text:
    variables:
      cez: "{{ sviatky | default('', true) | string | trim | lower }}"
      pytat: "{{ otazka | default('', true) | string | trim | lower }}"
    sequence:
      - if: "{{ cez in ['zvoní', 'nezvoní'] }}"
        then:
          - action: input_select.select_option
            target:
              entity_id: input_select.redimo_domov_budik_sviatky
            data:
              option: "{{ cez }}"
      - if: "{{ pytat == 'áno' }}"
        then:
          - action: input_boolean.turn_on
            target:
              entity_id: input_boolean.redimo_domov_budik_otazka
      - if: "{{ pytat == 'nie' }}"
        then:
          - action: input_boolean.turn_off
            target:
              entity_id: input_boolean.redimo_domov_budik_otazka
      - wait_template: >-
          {{ (cez not in ['zvoní', 'nezvoní'] or is_state('input_select.redimo_domov_budik_sviatky', cez))
             and (pytat not in ['áno', 'nie']
                  or is_state('input_boolean.redimo_domov_budik_otazka', 'on' if pytat == 'áno' else 'off')) }}
        timeout: 3
        continue_on_timeout: true
      - variables:
          vysledok:
            ok: "{{ wait.completed and (cez in ['zvoní', 'nezvoní'] or pytat in ['áno', 'nie']) }}"
            veta: >-
              {%- if not wait.completed -%}Nepodarilo sa mi to nastaviť.
              {%- elif cez == 'nezvoní' -%}Dobre, budík na pracovné dni cez sviatky{{ ' a voľno v kalendári' if [[ kalendare | length > 0 ]] }} nezazvoní. Deň vopred to poviem.
              {%- elif cez == 'zvoní' -%}Dobre, budík na pracovné dni zazvoní aj cez sviatky.
              {%- elif pytat == 'áno' -%}Dobre, večer sa opýtam, na koľkú nastaviť budík, keď na ďalší pracovný deň žiadny nebude.
              {%- elif pytat == 'nie' -%}Dobre, večer sa na budík pýtať nebudem.
              {%- else -%}Nerozumela som, čo zmeniť. Nič som nemenila.
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

[% if kalendare %]
  # Celodenné voľno z jedného kalendára na štyridsať dní. Na pozadí, aby pokazený kalendár nezdržal ostatné ani budík. Kým sa ho
  # nepodarí prečítať, platí najviac deň stará odpoveď.
  redimo_domov_budik_kalendar:
    alias: "Redimo Domov: voľno v kalendári"
    mode: parallel
    max: 10
    sequence:
      - action: calendar.get_events
        continue_on_error: true
        target:
          entity_id: "{{ kalendar }}"
        data:
          start_date_time: "{{ now().strftime('%Y-%m-%d 00:00:00') }}"
          end_date_time: "{{ (now() + timedelta(days=40)).strftime('%Y-%m-%d 00:00:00') }}"
        response_variable: odpoved
      - condition: template
        value_template: "{{ odpoved is defined and odpoved is mapping and kalendar in odpoved }}"
      - event: redimo_domov_budik_volno
        event_data:
          kalendar: "{{ znacka }}"
          dni: >-
            {%- from 'redimo_domov.jinja' import volno_komu -%}
            {%- set ns = namespace(dni={}) -%}
            {%- set dnes = strptime(now().strftime('%Y-%m-%d'), '%Y-%m-%d') -%}
            {%- for u in odpoved[kalendar].get('events', [])[:500] if u.get('visibility', '') | lower != 'private' and not (u.get('summary', '') | string | regex_search([[ skryt_udalost | y ]])) and u.get('start', '') | string | length == 10 -%}
            {%- set komu = volno_komu(u.get('summary', '')) | trim -%}
            {%- set od = [strptime(u.start, '%Y-%m-%d', dnes), dnes] | max -%}
            {%- set po = strptime(u.get('end', '') | string, '%Y-%m-%d', none) or od + timedelta(days=1) -%}
            {%- for i in range([40, [1, (po - od).days] | max] | min if komu else 0) -%}
            {%- set den = (od + timedelta(days=i)).strftime('%Y-%m-%d') -%}
            {%- set mena = (ns.dni.get(den, []) + ([''] if komu == 'vsetci' else komu.split(','))) | unique | list -%}
            {%- set ns.dni = dict(ns.dni.items() | list + [(den, mena)]) -%}
            {%- endfor -%}
            {%- endfor -%}
            {{ ns.dni }}

[% endif %]
  # Čo treba večer vedieť o budíku na zajtra: že pre sviatok alebo voľno nezazvoní, že zazvoní aj tak, alebo že chýba. Prázdna
  # veta je nič. Povie ju večerné pripomenutie modulu rano_vecer, a kde nie je, automatizácia nižšie.
  redimo_domov_budik_vecer:
    alias: "Redimo Domov: budík na zajtra"
    mode: parallel
    max: 5
    sequence:
      - variables:
          izby: [[ ns.izby | y ]]
          vysledok:
            veta: >-
              {%- from 'redimo_domov.jinja' import cas_slovom -%}
              [[ volno_def() | trim | indent(14) ]]
              {%- set d = now() + timedelta(days=posun | int(1)) -%}
              {%- set den, slovom = d.strftime('%Y-%m-%d'), 'zajtra' if posun | int(1) else 'dnes' -%}
              {%- set ns = namespace(zvonia=[], mlcia=[], zrusene=false, preco='') -%}
              {%- for id_, i in izby.items() -%}
              {%- set opak = states('input_select.redimo_domov_budik_opakovanie_' ~ id_) -%}
              {%- if opak in ['raz', 'pracovné dni', 'každý deň'] -%}
              {%- set b = {'opak': opak, 'cas': states('input_datetime.redimo_domov_budik_cas_' ~ id_)} -%}
              {%- set preco = volno(den, states('input_text.redimo_domov_budik_pre_' ~ id_))
                  if opak == 'pracovné dni' and d.weekday() < 5 else '' -%}
              {%- if states('input_datetime.redimo_domov_budik_najblizsie_' ~ id_)[:10] == den -%}
              {%- set ns.zvonia = ns.zvonia + [dict(b, preco=preco)] -%}
              {%- elif states('input_datetime.redimo_domov_budik_vynechat_' ~ id_) == den -%}{%- set ns.zrusene = true -%}
              {%- elif preco -%}{%- set ns.mlcia = ns.mlcia + [dict(b, preco=preco)] -%}
              {%- endif -%}
              {%- endif -%}
              {%- endfor -%}
              {%- set zvonia_napriek = ns.zvonia | selectattr('preco') | list -%}
              {%- set ns.preco = ((ns.mlcia + zvonia_napriek) | map(attribute='preco') | list + [''])[0] -%}
              {%- set uvod = (slovom | capitalize)
                  ~ (' [[ mate ]] v kalendári voľno' if ns.preco == 'voľno' else ' je sviatok, ' ~ ns.preco) -%}
              {%- if is_state('input_boolean.redimo_domov_dovolenka', 'on') -%}
              {%- elif ns.mlcia -%}
              {{ uvod }}, preto {{ 'budík na pracovné dni nezazvoní' if ns.mlcia | length == 1 else 'budíky na pracovné dni nezazvonia' }}. Ak [[ vas ]] mám zobudiť, [[ povedz_slovo ]]: zobuď ma {{ slovom }} {{ cas_slovom(ns.mlcia[0].cas, 'o') }}.
              {%- elif zvonia_napriek and is_state('input_select.redimo_domov_budik_sviatky', 'zvoní, deň vopred to povie') -%}
              {{ uvod }}, a budík na pracovné dni {{ cas_slovom(zvonia_napriek[0].cas, 'o', true) }} aj tak zazvoní. Ak nemá, [[ povedz_slovo ]]: {{ slovom }} ma nebuď. Keď nemá zvoniť cez žiadny sviatok, [[ povedz_slovo ]]: cez sviatky ma nebuď.
              {%- elif is_state('input_boolean.redimo_domov_budik_otazka', 'on') and d.weekday() < 5 and not volno(den, '')
                  and not ns.zrusene and not ns.zvonia | selectattr('cas', 'lt', '12') | list -%}
              {{ slovom | capitalize }} je pracovný deň a budík nie je nastavený. Na koľkú? [[ povedz_slovo | capitalize ]] napríklad: zobuď ma {{ slovom }} o pol siedmej.
              {%- endif -%}
      - stop: "Hotovo."
        response_variable: vysledok

  # Jediné miesto, kde sa zvonenie končí: posunie čas, stíši reproduktory, vráti hlasitosť a pošle udalosť. ako: clovek, sam
  # (vypršal čas), odklad (zazvoní v čase nove), vynechat, zmeskany (nezvonilo, aj pre sviatok). S vsetky sa odložia aj budíky,
  # ktoré zvonili spolu s ním.
  redimo_domov_budik_ukonci:
    alias: "Redimo Domov: koniec budíka"
    mode: parallel
    max: 10
    variables:
      izby: [[ ns.izby | y ]]
[[ nastavene() | indent(6, true) ]]
      teraz: "{{ now().timestamp() }}"
      # Budík tej istej izby na tú istú minútu zvonil spolu s týmto, preto sa spolu aj skončia.
      spolu: >-
        {%- set ns = namespace(z=[izba]) -%}
        {%- for id_, i in izby.items() if ako in ['clovek', 'sam', 'odklad'] and id_ != izba and i.zaklad == izby[izba].zaklad
            and states('input_select.redimo_domov_budik_opakovanie_' ~ id_) in ['raz', 'pracovné dni', 'každý deň']
            and states('input_datetime.redimo_domov_budik_najblizsie_' ~ id_) == najblizsie -%}
        {%- set ns.z = ns.z + [id_] -%}
        {%- endfor -%}
        {{ ns.z }}
    sequence:
      # Najprv nový čas, až potom zvoni. Opačne by zvonenie skončilo skôr, než by bolo jasné prečo.
      - repeat:
          for_each: "{{ spolu }}"
          sequence:
            - variables:
                budik: "{{ repeat.item }}"
                jeho_opak: "{{ states('input_select.redimo_domov_budik_opakovanie_' ~ budik) }}"
                jeho_cas: "{{ states('input_datetime.redimo_domov_budik_cas_' ~ budik) }}"
                jeho_bez: "{{ states('input_datetime.redimo_domov_budik_vynechat_' ~ budik) }}"
                jeho_pre: "{{ states('input_text.redimo_domov_budik_pre_' ~ budik) }}"
                odlozi: "{{ ako == 'odklad' and (budik == izba or vsetky | default(false) | bool(false)) }}"
                # Aj po jednorazovom budíku ostane čas v budúcnosti. Keby ho človek hneď znova zapol, nesmie sa rozozvučať.
                druh: "{{ jeho_opak if jeho_opak == 'pracovné dni' else 'každý deň' }}"
                potom: >-
                  {%- if nove | default('', true) and (odlozi or budik == izba) -%}{{ nove }}
                  {%- else -%}
                  [[ dalsie("jeho_cas", "druh", "teraz", "jeho_bez", "jeho_pre") | trim | indent(18) ]]{{ ns.dalsie }}
                  {%- endif -%}
            - if: "{{ potom != '' }}"
              then:
                - action: input_datetime.set_datetime
                  continue_on_error: true
                  target:
                    entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ budik }}"
                  data:
                    datetime: "{{ potom }}"
            - if: "{{ not odlozi and (jeho_opak == 'raz' or potom == '') }}"
              then:
                - action: input_select.select_option
                  continue_on_error: true
                  target:
                    entity_id: "input_select.redimo_domov_budik_opakovanie_{{ budik }}"
                  data:
                    option: "vypnutý"
      - action: input_boolean.turn_off
        continue_on_error: true
        target:
          entity_id: "input_boolean.redimo_domov_budik_zvoni_{{ izba }}"
      # Zisťuje sa až teraz: kým budík zvonil, mohol pribudnúť ďalší reproduktor. Na ktorom zvoní aj budík inej miestnosti, tomu
      # hlasitosť vráti až ten.
      - variables:
          hrali: "{{ [[ povodne() ]] }}"
          vracia: >-
            {%- set ns = namespace(ine=[], z=[]) -%}
            {%- for id_, co in [[ pamat("povodne") ]].items()
                if id_ != izba and is_state('input_boolean.redimo_domov_budik_zvoni_' ~ id_, 'on') -%}
            {%- set ns.ine = ns.ine + co | list -%}
            {%- endfor -%}
            {%- for e, v in hrali.items() if e not in ns.ine -%}
            {%- set ns.z = ns.z + [(e, {'h': v, 'nase': [[ pamat("nase") ]].get(e) or [],
                'od': teraz, 'najviac': teraz + 300, 'obsah': state_attr(e, 'media_content_id') | default('', true) | string})] -%}
            {%- endfor -%}
            {{ dict(ns.z) }}
      # Zapíše sa skôr, než odíde prvý povel, aby to prežilo aj reštart uprostred.
      - event: redimo_domov_budik_predtym
        event_data:
          izba: "{{ izba }}"
          povodne: {}
          nase: "{{ dict.fromkeys(vracia, []) }}"
          vracia: "{{ vracia }}"
      # Zmeškaný budík nestíši nič.
      - repeat:
          for_each: "{{ hrali | list if ako != 'zmeskany' else [] }}"
          sequence:
            - variables:
                prehravac: "{{ repeat.item }}"
            [[ stichni() | trim | indent(12) ]]
      # Hlasitosť sa vracia hneď a jedným povelom, len poplach, hudba a zmena človeka majú prednosť. Či ju prehrávač naozaj má,
      # stráži skript vracaj na pozadí, aby na pomalý prehrávač nikto nečakal.
      - repeat:
          for_each: >-
            [[ vracanie_def() | trim | indent(12) ]]
            {%- set ns = namespace(z=[]) -%}
            {%- for p, r in vracia.items() if vracanie(p, r) | trim in ['vrat', 'zvysok'] -%}
            {%- set ns.z = ns.z + [p] -%}
            {%- endfor -%}
            {{ ns.z }}
          sequence:
            - variables:
                prehravac: "{{ repeat.item }}"
                predtym: "{{ hrali[prehravac] }}"
            [[ vrat_zvuk() | trim | indent(12) ]]
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_budik_vracaj
      # Hlas a melódia, ktoré sa ešte len pripravovali, sa zastavia samy. Ranný prehľad chvíľu počká, aby nezastavili jeho.
      - wait_template: >-
          {{ [[ pripravuju | y ]] | select('is_state', 'on') | list | length == 0 }}
        timeout: 5
        continue_on_timeout: true
      - if: "{{ ako in ['clovek', 'sam'] }}"
        then:
          - event: redimo_domov_budik_zastaveny
            event_data:
              miestnost: "{{ izby[izba].miestnost }}"
              kto: "{{ ako }}"
      - if: "{{ ako == 'sam' }}"
        then:
          - action: script.redimo_domov_povedz
            continue_on_error: true
            data:
              text: >-
                {%- from 'redimo_domov.jinja' import kde, pocet_slovom -%}
                {%- set miesto_budika = izby[izba].kde or kde(area_id(izby[izba].reproduktor)) -%}
                Budík{{ ' ' ~ miesto_budika if miesto_budika }} zvonil {{ pocet_slovom(states('input_number.redimo_domov_budik_trvanie') | int(15), 'minútu', 'minúty', 'minút', 'z') }}, preto som ho vypla.
              miestnost: "{{ izby[izba].miestnost or izba }}"
              bez_hlasenia: "{{ bez_hlasenia | default(false) }}"

  # Vracia hlasitosť po budíku, kým ju prehrávač naozaj nemá, najviac päť minút. Niektoré prehrávače po každej novej skladbe
  # aj desiatky sekúnd neprijmú nijaký povel. Naraz čaká vždy len jeden: povel, ktorý by prišiel po človeku, by mu hlasitosť
  # prepísal. Záznamy drží snímač, preto po reštarte pokračuje.
  redimo_domov_budik_vracaj:
    alias: "Redimo Domov: vracanie hlasitosti po budíku"
    mode: queued
    max: 2
    max_exceeded: silent
    sequence:
      - wait_template: "{{ [[ vracane() ]] | length > 0 }}"
        timeout: 3
        continue_on_timeout: true
      - repeat:
          while: "{{ [[ vracane() ]] | length > 0 }}"
          sequence:
            - repeat:
                for_each: "{{ [[ vracane() ]] }}"
                sequence:
                  - variables:
                      prehravac: "{{ repeat.item }}"
                      r: "{{ [[ pamat("vracia") ]].get(prehravac) or {} }}"
                      predtym: "{{ r.get('h') or [none, false] }}"
                      hlasi: "{{ [state_attr(prehravac, 'volume_level'), state_attr(prehravac, 'is_volume_muted') == true] }}"
                      co: >-
                        [[ vracanie_def() | trim | indent(24) ]]
                        {{ vracanie(prehravac, r) | trim if r else '' }}
                  - choose:
                      - conditions: "{{ co == 'hotovo' }}"
                        sequence:
                          - event: redimo_domov_budik_predtym
                            event_data:
                              vracia: "{{ {prehravac: none} }}"
                              videne: "{{ {prehravac: hlasi} if hlasi[0] is not none else {} }}"
                      # Odteraz sa stráži hlasitosť človeka. Povel, ktorý ešte čaká v prehrávači, by ju inak zmenil.
                      - conditions: "{{ co == 'clovek' }}"
                        sequence:
                          - event: redimo_domov_budik_predtym
                            event_data:
                              vracia: "{{ {prehravac: dict(r, h=[hlasi[0], false], nase=r.nase + [predtym[0]])} }}"
                      - conditions: "{{ co == 'hudba' }}"
                        sequence:
                          - event: redimo_domov_budik_predtym
                            event_data:
                              vracia: "{{ {prehravac: dict(r, najviac=0)} }}"
                      - conditions: "{{ co in ['vrat', 'zvysok'] }}"
                        sequence:
                          - if: "{{ co == 'zvysok' and is_state('script.redimo_domov_budik_povel', 'off') }}"
                            then:
                              [[ stichni() | trim | indent(30) ]]
                          - if: "{{ not [[ poplach_ide() ]] }}"
                            then:
                              [[ vrat_zvuk() | trim | indent(30) ]]
            - wait_template: >-
                [[ vracanie_def() | trim | indent(16) ]]
                {%- set ns = namespace(dalej=[[ vracane() ]] | length == 0) -%}
                {%- for p in [[ vracane() ]] if vracanie(p, [[ pamat("vracia") ]][p]) | trim in ['hotovo', 'clovek'] -%}
                {%- set ns.dalej = true -%}
                {%- endfor -%}
                {{ ns.dalej }}
              timeout: 5
              continue_on_timeout: true

  # Hrá na jednom reproduktore, kým budík niekto nevypne alebo kým reproduktor hrať neprestane.
  redimo_domov_budik_hraj:
    alias: "Redimo Domov: budík na reproduktore"
    mode: parallel
    max: 20
    sequence:
      # Doterajšiu hlasitosť a stíšenie si zapamätá raz. Vypnutý reproduktor ich neukáže, vtedy platí, čo hlásil naposledy.
      - if: "{{ prehravac not in [[ povodne() ]] }}"
        then:
          - variables:
              predtym: >-
                {%- set ns = namespace(z=[state_attr(prehravac, 'volume_level'), state_attr(prehravac, 'is_volume_muted')]) -%}
                {#- Po predošlom budíku sa ešte nevrátila, platí tá spred neho. Inú si medzitým nastavil človek. -#}
                {%- set r = [[ pamat("vracia") ]].get(prehravac) -%}
                {%- if r and (ns.z[0] is none or [[ blizko("ns.z[0]", "r.nase") ]]) -%}{%- set ns.z = r.h -%}{%- endif -%}
                {#- Keď na ňom už hrá budík inej miestnosti, hlasitosť je jeho, nie domácnosti. -#}
                {%- for ine in (state_attr('sensor.redimo_domov_budik_predtym', 'povodne') or {}).values() if prehravac in ine -%}
                {%- set ns.z = ine[prehravac] -%}
                {%- endfor -%}
                {%- set v = (state_attr('sensor.redimo_domov_budik_predtym', 'videne') or {}).get(prehravac) or [none, none] -%}
                {{ [ns.z[0] if ns.z[0] is not none else v[0], ns.z[1] if ns.z[1] is not none else v[1]] }}
          - if: "{{ [[ to_iste() ]] and states(prehravac) in ['off', 'standby'] }}"
            then:
              - action: script.turn_on
                target:
                  entity_id: script.redimo_domov_budik_povel
                data:
                  variables:
                    sluzba: media_player.turn_on
                    prehravac: "{{ prehravac }}"
              - wait_template: "{{ state_attr(prehravac, 'volume_level') is not none }}"
                timeout: 3
                continue_on_timeout: true
          - if: "{{ [[ to_iste() ]] }}"
            then:
              - event: redimo_domov_budik_predtym
                event_data:
                  izba: "{{ izba }}"
                  povodne: >-
                    {{ {prehravac: [predtym[0] if predtym[0] is not none else state_attr(prehravac, 'volume_level'),
                                    (predtym[1] if predtym[1] is not none else state_attr(prehravac, 'is_volume_muted')) == true]} }}
                  vracia: "{{ {prehravac: none} }}"
              - wait_template: "{{ prehravac in [[ povodne() ]] }}"
                timeout: 3
                continue_on_timeout: true
          # Čo hralo predtým, stíchne, inak by vyzeralo, že budík už hrá.
          - if: "{{ [[ to_iste() ]] and states(prehravac) in ['playing', 'buffering'] }}"
            then:
              - action: script.turn_on
                target:
                  entity_id: script.redimo_domov_budik_povel
                data:
                  variables:
                    sluzba: media_player.media_stop
                    prehravac: "{{ prehravac }}"
              - wait_template: "{{ states(prehravac) not in ['playing', 'buffering'] }}"
                timeout: 3
                continue_on_timeout: true
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_budik_zahraj
        data:
          variables:
            izba: "{{ izba }}"
            zaciatok: "{{ zaciatok }}"
            prehravac: "{{ prehravac }}"
            hlasitost: "{{ [[ uroven() ]] }}"
            url: "{{ url }}"
      - wait_template: "{{ is_state(prehravac, 'playing') or not [[ to_iste() ]] }}"
        timeout: 10
        continue_on_timeout: true
      # Melódia sa po dohraní pustí znova a trochu hlasnejšie, rádio len zosilnie.
      - repeat:
          while: "{{ is_state(prehravac, 'playing') and [[ dalej() ]] }}"
          sequence:
            - wait_template: "{{ not is_state(prehravac, 'playing') or not [[ to_iste() ]] }}"
              timeout: 15
              continue_on_timeout: true
            - if: "{{ [[ dalej() ]] }}"
              then:
                - action: script.turn_on
                  target:
                    entity_id: script.redimo_domov_budik_zahraj
                  data:
                    variables:
                      izba: "{{ izba }}"
                      zaciatok: "{{ zaciatok }}"
                      prehravac: "{{ prehravac }}"
                      hlasitost: "{{ [[ uroven() ]] }}"
                      url: "{{ '' if is_state(prehravac, 'playing') else url }}"
                - wait_template: "{{ is_state(prehravac, 'playing') or not [[ to_iste() ]] }}"
                  timeout: 10
                  continue_on_timeout: true
      # Reproduktor, ktorý pribudol neskôr a melódiu nehrá, skúsi vo svojej miestnosti ešte hlas.
      - if: >-
          {{ potom_hlas | default('', true) != '' and [[ dalej() ]] and [[ ma_hlas("potom_hlas") ]] }}
        then:
          [[ povedz("potom_hlas") | trim | indent(10) ]]

  # Reproduktor môže hlásiť, že hrá, a nepočuť ho. Keď budík nikto nevypne, hlavný hrá ďalej a pridáva sa k nemu hlas
  # a po jednom ďalšie reproduktory.
  redimo_domov_budik_pridaj:
    alias: "Redimo Domov: budík nikto nevypol"
    mode: parallel
    max: 10
    sequence:
      - wait_template: "{{ not [[ to_iste() ]] }}"
        timeout: "{{ [180, (koniec - zaciatok) / 2] | min | int }}"
        continue_on_timeout: true
      - condition: template
        value_template: "{{ not wait.completed and [[ dalej() ]] }}"
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_napis
        data:
          variables:
            text: "{{ nazov }} ešte nikto nevypol. Možno ho nepočuť, skúšam zobudiť aj inak."
      - repeat:
          while: "{{ [[ dalej() ]] }}"
          sequence:
            - variables:
                dalsi: "{{ zalohy[repeat.index - 1] if repeat.index <= zalohy | length else {} }}"
                # Nevypočutú vetu modul hlas napíše do telefónu, preto sa skúša čoraz redšie.
                hlasom: >-
                  {{ repeat.index in [1, 2, 4, 8, 16, 32, 64]
                     or (state_attr('sensor.redimo_domov_povedane', 'pocute') or []) | length > 0 }}
            # Reproduktor ide pred hlasom, na vlastnú vetu by inak čakal.
            [[ pocka_na_hlasenie() | trim | indent(12) ]]
            - if: >-
                {{ dalsi | length > 0 and [[ dalej() ]] and states(dalsi.p) not in ['unavailable', 'unknown']
                   and dalsi.p not in [[ povodne() ]] and not [[ ma_vlastny("dalsi.izba") | indent(19) ]] }}
              then:
                - action: script.turn_on
                  target:
                    entity_id: script.redimo_domov_budik_hraj
                  data:
                    variables:
                      izba: "{{ izba }}"
                      prehravac: "{{ dalsi.p }}"
                      url: "{{ melodia }}"
                      zaciatok: "{{ zaciatok }}"
                      koniec: "{{ koniec }}"
                      nabeh: "{{ nabeh }}"
                      cielova: "{{ cielova }}"
                      vstavaj: "{{ vstavaj }}"
                      potom_hlas: "{{ dalsi.m }}"
            # Keď hlavný nehrá, hlas v miestnosti už skúša samo zvonenie.
            - wait_template: "{{ is_state(reproduktor, 'playing') or not [[ to_iste() ]] }}"
              timeout: 5
              continue_on_timeout: true
            - if: >-
                {{ wait.completed and hlasom and [[ dalej() ]] and [[ ma_hlas("miestnost") ]] }}
              then:
                [[ povedz("miestnost") | trim | indent(16) ]]
            - wait_template: "{{ not [[ to_iste() ]] }}"
              timeout: 20
              continue_on_timeout: true

  # Veta budíka v jednej miestnosti. Kým beží, vie sa, že hovorí budík. Po vypnutí budíka ju modul hlas zruší, aj keď ešte čaká.
  redimo_domov_budik_hovor:
    alias: "Redimo Domov: veta budíka"
    mode: parallel
    max: 10
    sequence:
      - action: script.redimo_domov_povedz
        data:
          text: "{{ text }}"
          miestnost: "{{ miestnost }}"
          naliehave: true
          plati_kym: "{{ [[ ZVONI ]] }}"
          plati_od: "{{ zaciatok }}"

  # Povel pre jeden reproduktor. Beží na pozadí, aby pokazený reproduktor nezdržal zvonenie.
  redimo_domov_budik_povel:
    alias: "Redimo Domov: povel pre reproduktor"
    mode: parallel
    max: 20
    sequence:
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_prehravaca %}{{ not poplach_prehravaca() }}"
      - action: "{{ sluzba }}"
        target:
          entity_id: "{{ prehravac }}"

  # Hlasitosť alebo stíšenie jedného reproduktora, tiež na pozadí.
  redimo_domov_budik_zvuk:
    alias: "Redimo Domov: hlasitosť reproduktora"
    mode: parallel
    max: 20
    sequence:
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_prehravaca %}{{ not poplach_prehravaca() }}"
      - if: "{{ stisit is defined }}"
        then:
          - action: media_player.volume_mute
            target:
              entity_id: "{{ prehravac }}"
            data:
              is_volume_muted: "{{ stisit }}"
        else:
          - action: media_player.volume_set
            target:
              entity_id: "{{ prehravac }}"
            data:
              volume_level: "{{ hlasitost }}"

  # Nastaví hlasitosť a keď dostane url, začne hrať. Tesne pred hraním overí, že budík medzitým nikto nevypol.
  redimo_domov_budik_zahraj:
    alias: "Redimo Domov: zvuk budíka"
    mode: parallel
    max: 20
    sequence:
      - condition: template
        value_template: "{{ [[ to_iste() ]] }}"
      - if: "{{ state_attr(prehravac, 'is_volume_muted') == true }}"
        then:
          [[ zvuk("stisit", "false") | trim | indent(10) ]]
      - variables:
          nase: "{{ [[ pamat("nase") ]].get(prehravac) or [] }}"
      - if: "{{ nase[-1:] != [hlasitost] }}"
        then:
          - event: redimo_domov_budik_predtym
            event_data:
              nase: "{{ {prehravac: (nase + [hlasitost])[-3:]} }}"
      [[ zvuk("hlasitost", "hlasitost") | trim | indent(6) ]]
      [[ zvuk_hotovy() | trim | indent(6) ]]
      - condition: template
        value_template: "{{ url != '' and [[ to_iste() ]] }}"
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_prehravaca %}{{ not poplach_prehravaca() }}"
      - action: media_player.play_media
        continue_on_error: true
        target:
          entity_id: "{{ prehravac }}"
        data:
          media_content_id: "{{ url }}"
          media_content_type: music
      # Kým sa melódia pripravovala, mohol budík niekto vypnúť. Povel na zastavenie prišiel skôr, než začala hrať.
      - if: "{{ not [[ to_iste() ]] }}"
        then:
          [[ stichni() | trim | indent(10) ]]
[% if svetla %]

  redimo_domov_budik_rozsviet:
    alias: "Redimo Domov: svitanie"
    mode: parallel
    max: 20
    sequence:
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel() }}"
      - if: "{{ jas > 0 }}"
        then:
          - action: light.turn_on
            target:
              entity_id: "{{ svetlo }}"
            data:
              brightness_pct: "{{ jas }}"
        else:
          - action: light.turn_on
            target:
              entity_id: "{{ svetlo }}"
[% endif %]

automation:
[# Budík sa dá meniť aj v aplikácii. Vtedy treba prepočítať, kedy zazvoní. Povel hlasom to už urobil sám. #]
  - id: redimo_domov_budik_plan
    alias: "Budík: prepočítať po zmene"
    description: "Keď človek zmení čas alebo opakovanie, zistí, kedy má budík zazvoniť najbližšie."
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id:
[% for id in ns.izby %]
          - input_datetime.redimo_domov_budik_cas_[[ id ]]
          - input_select.redimo_domov_budik_opakovanie_[[ id ]]
[% endfor %]
        # Čas a opakovanie sa menia po sebe, počká na oboje.
        for:
          seconds: 2
    variables:
      izba: "{{ trigger.entity_id | regex_replace('^.*redimo_domov_budik_(cas|opakovanie)_', '') }}"
[[ nastavene() | indent(6, true) ]]
      teraz: "{{ now().timestamp() }}"
      nove: >-
        [[ dalsie("cas_budika", "opak", "teraz", "bez_dna", "majitel") | trim | indent(8) ]]{{ ns.dalsie }}
      sedi: >-
        {{ zazvoni > teraz and najblizsie[11:] == cas_budika and najblizsie[:10] != bez_dna
           and (opak != 'pracovné dni' or najblizsie == nove) }}
    conditions:
      # Po reštarte sa hodnoty len načítajú, to nie je zmena. Zmeškané zvonenie by sa inak stratilo.
      - "{{ trigger.from_state is not none and trigger.from_state.state not in ['unavailable', 'unknown'] }}"
    actions:
      - choose:
          - conditions: "{{ zvoni and not zapnuty }}"
            sequence:
              - action: script.redimo_domov_budik_ukonci
                data:
                  izba: "{{ izba }}"
                  ako: clovek
          # Jednorazový budík, ktorý zvoní namiesto opakovaného, niekto vypol prepínačom.
          - conditions: "{{ not zapnuty and bez_dna == '2000-01-02' }}"
            sequence:
              - action: script.redimo_domov_budik_vrat
                data:
                  budik: "{{ izba }}"
          - conditions: "{{ zapnuty and not zvoni and not sedi and nove != '' }}"
            sequence:
              - action: input_datetime.set_datetime
                target:
                  entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ izba }}"
                data:
                  datetime: "{{ nove }}"

  # Raz za hodinu prečíta kalendáre a budík na pracovné dni posunie podľa nich a podľa sviatkov, aj späť, keď voľno odpadlo.
  # Budíka, ktorý zvoní, je odložený alebo má zazvoniť do minúty, sa nedotkne.
  - id: redimo_domov_budik_volno
    alias: "Budík: sviatky a voľno"
    description: "Raz za hodinu zistí, kedy je sviatok alebo voľno, a budíku na pracovné dni podľa toho určí najbližšie zvonenie."
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: 7
      - trigger: homeassistant
        event: start
      - trigger: state
        entity_id: input_select.redimo_domov_budik_sviatky
[% if kalendare %]
      - trigger: state
        id: precitane
        entity_id: sensor.redimo_domov_budik_volno
[% endif %]
    variables:
      budiky: >-
        {%- set ns = namespace(z=[]) -%}
        {%- for id_ in [[ ns.izby | list | y ]]
            if is_state('input_select.redimo_domov_budik_opakovanie_' ~ id_, 'pracovné dni') -%}
        {%- set ns.z = ns.z + [id_] -%}
        {%- endfor -%}
        {{ ns.z }}
    conditions:
      - "{{ budiky | length > 0 }}"
    actions:
[% if kalendare %]
      - if: "{{ trigger.id != 'precitane' }}"
        then:
[% for e in kalendare %]
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_budik_kalendar
            data:
              variables:
                znacka: k[[ loop.index ]]
                kalendar: [[ e ]]
[% endfor %]
[% endif %]
      - repeat:
          for_each: "{{ budiky }}"
          sequence:
            - variables:
                izba: "{{ repeat.item }}"
[[ nastavene() | indent(16, true) ]]
                teraz: "{{ now().timestamp() }}"
                nove: >-
                  [[ dalsie("cas_budika", "opak", "teraz", "bez_dna", "majitel") | trim | indent(18) ]]{{ ns.dalsie }}
            - if: >-
                {{ zapnuty and not zvoni and zazvoni > teraz + 90 and najblizsie[11:] == cas_budika
                   and nove not in ['', najblizsie] }}
              then:
                - action: input_datetime.set_datetime
                  continue_on_error: true
                  target:
                    entity_id: "input_datetime.redimo_domov_budik_najblizsie_{{ izba }}"
                  data:
                    datetime: "{{ nove }}"

  - id: redimo_domov_budik_vecer
    alias: "Budík: večer povedať, čo je zajtra iné"
    description: >-
      Večer povie, že budík pre sviatok alebo voľno nezazvoní. Keď ste to zapli, opýta sa, na koľkú ho nastaviť, ak zajtra
      žiadny nie je.
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time
        at: "19:00:00"
      - trigger: homeassistant
        event: start
    conditions:
      # Raz za večer, po reštarte najneskôr do deviatej.
      - >-
        {%- set bolo = this.attributes.last_triggered if this is defined and this else none -%}
        {{ 19 <= now().hour < 21 and (not bolo or as_local(bolo).strftime('%Y-%m-%d') != now().strftime('%Y-%m-%d')) }}
[% if modul("rano_vecer") %]
      # Zapnuté večerné pripomenutie to povie spolu so zajtrajším programom.
      - "{{ not is_state('input_boolean.redimo_domov_rano_vecer_pripomienka', 'on') }}"
[% endif %]
    actions:
      - action: script.redimo_domov_budik_vecer
        data:
          posun: 1
        response_variable: zajtra
      - condition: template
        value_template: "{{ zajtra is defined and zajtra is mapping and zajtra.veta != '' }}"
      - if: "{% from 'redimo_domov.jinja' import niekto_doma %}{{ niekto_doma() == 'true' }}"
        then:
          - action: script.redimo_domov_povedz
            data:
              text: "{{ zajtra.veta }}"
              miestnost: dom
        else:
          - action: script.redimo_domov_napis
            data:
              text: "{{ zajtra.veta }}"

[% set vsetky = (roly("budik.reproduktor") + ns.ine | map(attribute="p") | list) | unique | list %]
  # Vypnutý prehrávač hlasitosť nehlási, preto si ju treba pamätať skôr. Kým na ňom hrá budík, neplatí.
  - id: redimo_domov_budik_pamataj
    alias: "Budík: zapamätať hlasitosť"
    description: "Pamätá si, ako hlasno mal reproduktor pred budíkom, aby sa to po budíku dalo vrátiť."
    mode: queued
    max: 20
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ vsetky | y ]]
      - trigger: homeassistant
        event: start
      - trigger: event
        event_type: automation_reloaded
    variables:
      nove: >-
        {%- set videne = state_attr('sensor.redimo_domov_budik_predtym', 'videne') or {} -%}
        {%- set hra = (state_attr('sensor.redimo_domov_budik_predtym', 'povodne') or {}).values() | map('list') | sum(start=[]) -%}
        {%- set vracia = [[ pamat("vracia") ]] -%}
        {%- set ns = namespace(z=[]) -%}
        {%- for e in [[ vsetky | y ]] if e not in hra + [[ vracane() ]] and state_attr(e, 'volume_level') is not none -%}
        {%- set v = [state_attr(e, 'volume_level'), state_attr(e, 'is_volume_muted') == true] -%}
        {%- if (e not in vracia and videne.get(e) != v) or (e in vracia and not [[ blizko("v[0]", "(vracia[e].nase + [vracia[e].h[0]])") ]]) -%}
        {%- set ns.z = ns.z + [(e, v)] -%}
        {%- endif -%}
        {%- endfor -%}
        {{ dict(ns.z) }}
    conditions:
      - "{{ nove | length > 0 }}"
    actions:
      - event: redimo_domov_budik_predtym
        event_data:
          videne: "{{ nove }}"
          # Hlasitosť po budíku, ktorá sa nevrátila včas, medzitým niekto zmenil. Pôvodná už neplatí.
          vracia: "{{ dict.fromkeys(nove, none) }}"

  - id: redimo_domov_budik_vracanie
    alias: "Budík: dokončiť vracanie hlasitosti"
    description: "Keď sa vracanie hlasitosti po budíku prerušilo, napríklad reštartom, pokračuje v ňom."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: homeassistant
        event: start
      - trigger: event
        event_type: automation_reloaded
      - trigger: time_pattern
        minutes: "/1"
    conditions:
      - "{{ [[ vracane() ]] | length > 0 and is_state('script.redimo_domov_budik_vracaj', 'off') }}"
    actions:
      - action: script.turn_on
        target:
          entity_id: script.redimo_domov_budik_vracaj

[# Reproduktor je v izbe jeden, preto má jednu automatizáciu pre všetky svoje budíky. Zvoní ten, ktorému prišiel čas najskôr.
   Ďalší príde na rad, len čo tento skončí; na tú istú minútu zvonia spolu. #]
[% for id, i in ns.izby.items() if id == i.zaklad %]
[% set z = namespace(zalohy=[]) %]
[% set moje = ns.izby.items() | selectattr("1.zaklad", "equalto", id) | map(attribute="0") | list %]
[% for id2, j in ns.izby.items() if id2 == j.zaklad and id2 != id %]
[% set _ = z.zalohy.append({"p": j.reproduktor, "izba": id2, "m": j.miestnost}) %]
[% endfor %]
  # Každú minútu sa pozrie, či je čas. Kým zvoní, ďalšia minúta sa preskočí. Po reštarte zvoní, ak neprešlo 30 minút.
  - id: redimo_domov_budik_zvon_[[ id ]]
    alias: [[ (ns.mena[id] ~ ": zvonenie") | y ]]
    description: "Zvoní od tichého po nastavenú hlasitosť. Keď reproduktor nehrá, skúša ďalšie a napíše do telefónu."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/1"
      - trigger: homeassistant
        id: start
        event: start
    variables:
      izba: >-
        [[ na_rade(id, moje, "0 < k <= now().timestamp()") | trim | indent(8) ]]
[[ nastavene() | indent(6, true) ]]
      nazov: [[ ns.mena[id] | y ]]
      reproduktor: [[ i.reproduktor ]]
      # Pri štarte rozhoduje, aký starý bol termín, keď Home Assistant načítal pomocníkov. Samotný štart chvíľu trvá.
      meska: >-
        {%- set nacitany = states['input_datetime.redimo_domov_budik_najblizsie_' ~ izba].last_changed -%}
        {{ (nacitany if trigger.id == 'start' else now()).timestamp() - zazvoni }}
      # Cez media source, rovnako ako hlas. Adresu /local niektoré prehrávače neprijmú.
      melodia: media-source://media_source/local/redimo_domov/budik.wav
      satelity: [[ ns.satelity | y ]]
      oblasti: [[ ns.oblasti | y ]]
[% if i.miestnost %]
      miestnost: "[[ i.miestnost ]]"
[% else %]
      miestnost: >-
        {%- set ns = namespace(id='') -%}
        {%- for id_, oblast in oblasti.items() if oblast and oblast == area_id('[[ i.reproduktor ]]') -%}{%- set ns.id = id_ -%}{%- endfor -%}
        {{ ns.id }}
[% endif %]
    conditions:
      - "{{ zapnuty and 0 < zazvoni <= now().timestamp() }}"
      # Budík práve zapnutý v aplikácii môže mať ešte starý čas, o chvíľu ho prepočíta automatizácia plan.
      - >-
        {%- set zapnuty_od = states['input_select.redimo_domov_budik_opakovanie_' ~ izba].last_changed -%}
        {{ trigger.id == 'start' or (now() - zapnuty_od).total_seconds() > 5 }}
    actions:
      - choose:
          # Priveľmi oneskorený budík, opakovaný budík počas dovolenky a budík na pracovné dni cez sviatok: len sa posunie na
          # ďalší deň.
          - conditions: >-
              [[ volno_def() | trim | indent(14) ]]
              {{ meska > 1800 or (opak != 'raz' and is_state('input_boolean.redimo_domov_dovolenka', 'on'))
                 or (opak == 'pracovné dni' and vynecha and volno(najblizsie[:10], majitel) != '') }}
            sequence:
              - action: script.redimo_domov_budik_ukonci
                data:
                  izba: "{{ izba }}"
                  ako: zmeskany
        default:
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: "input_boolean.redimo_domov_budik_zvoni_{{ izba }}"
          - variables:
              zaciatok: "{{ now().timestamp() }}"
              trvanie: "{{ [30, [1, states('input_number.redimo_domov_budik_trvanie') | int(15)] | max] | min }}"
              koniec: "{{ zaciatok + trvanie * 60 }}"
              # Na plnú hlasitosť sa dostane za dve minúty, pri krátkom zvonení za polovicu času.
              nabeh: "{{ [120, trvanie * 30] | min }}"
              cielova: "{{ states('input_number.redimo_domov_budik_hlasitost') | float(40) / 100 }}"
              stanica: >-
                {%- set s = states('input_text.redimo_domov_budik_stanica') | trim -%}
                {{ s if is_state('input_boolean.redimo_domov_budik_radio', 'on') and s | regex_match('^(https?|media-source)://') else '' }}
              # „Jana a Peter, je pol siedmej, čas vstávať.“ Bez mien len čas.
              vstavaj: >-
                {%- from 'redimo_domov.jinja' import cas_slovom, zoznam_slovom -%}
                {%- set ns = namespace(mena=[]) -%}
                {%- for id_ in [[ moje | y ]] if not is_state('input_select.redimo_domov_budik_opakovanie_' ~ id_, 'vypnutý')
                    and is_state('input_datetime.redimo_domov_budik_najblizsie_' ~ id_, najblizsie) -%}
                {%- set ns.mena = ns.mena + [states('input_text.redimo_domov_budik_pre_' ~ id_)] -%}
                {%- endfor -%}
                {%- set mena = zoznam_slovom(ns.mena | reject('in', ['', 'unknown', 'unavailable']) | list) -%}
                {%- set cas_teraz = cas_slovom() | trim -%}
                {{ mena ~ ', ' ~ cas_teraz if mena else cas_teraz[:1] | upper ~ cas_teraz[1:] }}, čas vstávať.
              # Záložné reproduktory: izba je ich vlastný budík, m je miestnosť, v ktorej stoja.
              zalohy: >-
                {%- set ns = namespace(z=[]) -%}
                {%- for x in [[ (z.zalohy + ns.ine) | y ]] -%}
                {%- set m = x.m or (oblasti.items() | selectattr(1, 'equalto', area_id(x.p)) | map(attribute=0) | list + [''])[0] -%}
                {%- set ns.z = ns.z + [{'p': x.p, 'izba': x.izba, 'm': m}] -%}
                {%- endfor -%}
                {{ ns.z }}
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: script.redimo_domov_budik_pridaj
            data:
              variables:
                izba: "{{ izba }}"
                nazov: "{{ nazov }}"
                reproduktor: "{{ reproduktor }}"
                miestnost: "{{ miestnost }}"
                zalohy: "{{ zalohy }}"
                melodia: "{{ melodia }}"
                vstavaj: "{{ vstavaj }}"
                zaciatok: "{{ zaciatok }}"
                koniec: "{{ koniec }}"
                nabeh: "{{ nabeh }}"
                cielova: "{{ cielova }}"
          [[ pocka_na_hlasenie() | trim | indent(10) ]]
          # Jedno kolo skúša postupne všetko, čím sa dá zobudiť. Kto hrá, hrá ďalej, kým budík niekto nevypne.
          - repeat:
              while: "{{ [[ dalej() ]] }}"
              sequence:
                - repeat:
                    for_each: >-
                      {%- set mrtve = ['unavailable', 'unknown'] -%}
                      {%- set ns = namespace(z=[]) -%}
                      {%- if states(reproduktor) not in mrtve -%}
                      {%- set ns.z = ([{'co': 'zvuk', 'p': reproduktor, 'url': stanica}] if stanica and repeat.index == 1 else [])
                          + [{'co': 'zvuk', 'p': reproduktor, 'url': melodia}] -%}
                      {%- endif -%}
                      {%- if repeat.index == 1 -%}{%- set ns.z = ns.z + [{'co': 'sprava', 'p': '', 'url': ''}] -%}{%- endif -%}
                      {%- set satelit = satelity.get(miestnost, '') -%}
                      {%- if satelit and states(satelit) not in mrtve and device_id(satelit) -%}
                      {%- for e in device_entities(device_id(satelit)) if e.startswith('media_player.') and e != reproduktor and states(e) not in mrtve -%}
                      {%- set ns.z = ns.z + [{'co': 'zvuk', 'p': e, 'url': melodia}] -%}
                      {%- endfor -%}
                      {%- endif -%}
                      {#- Nevypočutú vetu modul hlas napíše do telefónu. Aby neprichádzala každú minútu, hlas sa skúša čoraz redšie. -#}
                      {%- set hlasom = repeat.index in [1, 2, 4, 8, 16, 32, 64] -%}
                      {%- if hlasom -%}
                      {%- set ns.z = ns.z + [{'co': 'hlas', 'p': reproduktor, 'url': '', 'm': miestnost}] -%}
                      {%- endif -%}
                      {%- for x in zalohy if states(x.p) not in mrtve -%}
                      {%- set ns.z = ns.z + [{'co': 'zvuk', 'p': x.p, 'url': melodia, 'izba': x.izba}] -%}
                      {%- if hlasom and x.m not in ['', miestnost] -%}
                      {%- set ns.z = ns.z + [{'co': 'hlas', 'p': x.p, 'url': '', 'izba': x.izba, 'm': x.m}] -%}
                      {%- endif -%}
                      {%- endfor -%}
                      {{ ns.z }}
                    sequence:
                      - variables:
                          co: "{{ repeat.item.co }}"
                          prehravac: "{{ repeat.item.p }}"
                          url: "{{ repeat.item.url }}"
                          sused: "{{ repeat.item.get('izba', '') }}"
                          kam: "{{ repeat.item.get('m', '') }}"
                          zaloha: "{{ 'izba' in repeat.item }}"
                      # Medzi dvoma prehratiami je aj hrajúci reproduktor chvíľu ticho. Druhé hranie by melódiu púšťalo dvakrát.
                      - if: "{{ zaloha and prehravac in [[ povodne() ]] and [[ dalej() ]] }}"
                        then:
                          - wait_template: "{{ is_state(prehravac, 'playing') or not [[ to_iste() ]] }}"
                            timeout: 3
                            continue_on_timeout: true
                      - choose:
                          - conditions: "{{ not ([[ dalej() ]]) }}"
                            sequence: []
                          - conditions: >-
                              {{ [[ ma_vlastny("sused") | indent(30) ]] }}
                            sequence: []
                          # Na tomto už hrá skript pridaj.
                          - conditions: "{{ zaloha and prehravac in [[ povodne() ]] and is_state(prehravac, 'playing') }}"
                            sequence: []
                          - conditions: >-
                              {{ co == 'hlas' and not [[ ma_hlas("kam") ]] }}
                            sequence: []
                          - conditions: "{{ co == 'sprava' }}"
                            sequence:
                              - action: script.turn_on
                                target:
                                  entity_id: script.redimo_domov_napis
                                data:
                                  variables:
                                    text: >-
                                      {{ vstavaj }} {{ nazov }} na svojom reproduktore nehrá, skúšam zobudiť inak.
                          - conditions: "{{ co == 'hlas' }}"
                            sequence:
                              [[ povedz_a_pockaj() | trim | indent(30) ]]
                              # Opakuje, len kým vetu naozaj počuť. Potom sa skúsi všetko odznova.
                              - repeat:
                                  while: >-
                                    {{ [[ dalej() ]] and [[ zaznelo() | indent(33) ]] }}
                                  sequence:
                                    - wait_template: "{{ not [[ to_iste() ]] }}"
                                      timeout: 20
                                      continue_on_timeout: true
                                    - if: "{{ [[ dalej() ]] }}"
                                      then:
                                        # Keď hovorí reproduktor, pridáva hlasitosť rovnako ako melódia.
                                        - if: "{{ prehravac in [[ povodne() ]] }}"
                                          then:
                                            - action: script.turn_on
                                              target:
                                                entity_id: script.redimo_domov_budik_zahraj
                                              data:
                                                variables:
                                                  izba: "{{ izba }}"
                                                  zaciatok: "{{ zaciatok }}"
                                                  prehravac: "{{ prehravac }}"
                                                  hlasitost: "{{ [[ uroven() ]] }}"
                                                  url: ""
                                        [[ povedz_a_pockaj() | trim | indent(40) ]]
                        default:
                          - action: script.redimo_domov_budik_hraj
                            continue_on_error: true
                            data:
                              izba: "{{ izba }}"
                              prehravac: "{{ prehravac }}"
                              url: "{{ url }}"
                              zaciatok: "{{ zaciatok }}"
                              koniec: "{{ koniec }}"
                              nabeh: "{{ nabeh }}"
                              cielova: "{{ cielova }}"
                - wait_template: "{{ not ([[ dalej() ]]) }}"
                  timeout: 20
                  continue_on_timeout: true
          # Povel hlasom už všetko upratal. Tu sa rieši vypršaný čas a vypnutie prepínačom v aplikácii.
          - variables:
              este_zvoni: "{{ [[ to_iste() ]] }}"
          - if: "{{ este_zvoni or is_state('input_datetime.redimo_domov_budik_najblizsie_' ~ izba, najblizsie) }}"
            then:
              - action: script.redimo_domov_budik_ukonci
                data:
                  izba: "{{ izba }}"
                  ako: "{{ 'sam' if este_zvoni else 'clovek' }}"

[% if svetla %]
[% macro nase() %]
is_state(svetlo, 'on') and (jas < 10 or (now() - states[svetlo].last_updated).total_seconds() < 150)
   and predtym * 2.55 - 13 <= state_attr(svetlo, 'brightness') | float(-99) <= jas * 2.55 + 13
[%- endmacro %]
[# Svetlá tejto miestnosti. Keď je budík len jeden, patria mu všetky. #]
[% set v_izbe = profil.roly_zoznam("svetla." ~ i.miestnost) if i.miestnost else [] %]
[% set pevne = svetla | select("in", v_izbe) | list if viac_izieb else svetla %]
  # Svetlo začne v pravej chvíli a pridáva každú minútu. Čo človek zmení, to už nemení.
  - id: redimo_domov_budik_svitanie_[[ id ]]
    alias: [[ (ns.mena[id] ~ ": svitanie") | y ]]
    description: "Pred budíkom pomaly rozsvieti. Svetlo, ktoré už svieti, nechá tak."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        id: minuta
        minutes: "/1"
      - trigger: homeassistant
        id: start
        event: start
    variables:
      izba: >-
        [[ na_rade(id, moje, "k > now().timestamp()") | trim | indent(8) ]]
[[ nastavene() | indent(6, true) ]]
      minuty: "{{ states('input_number.redimo_domov_budik_svitanie') | int(0) }}"
      ostava: "{{ (zazvoni - now().timestamp()) / 60 }}"
    conditions:
      # Odložený budík má iný čas, než je nastavený, a vtedy sa znova nerozsvecuje.
      - >-
        {{ minuty > 0 and zapnuty and najblizsie[11:] == cas_budika
           and (0 if trigger.id == 'start' else minuty - 1) < ostava <= minuty
           and (opak == 'raz' or not is_state('input_boolean.redimo_domov_dovolenka', 'on')) }}
    actions:
      - variables:
          start_jas: "{{ [100 * (1 - ostava / minuty) ** 2, 1] | max }}"
          svetla: >-
            {%- set oblast = [% if i.oblast %]'[[ i.oblast ]]'[% else %]area_id('[[ i.reproduktor ]]')[% endif %] -%}
            {%- set ns = namespace(z=[]) -%}
            {%- for s in [[ svetla | y ]] if (s in [[ pevne | y ]] or (oblast and area_id(s) == oblast))
                and (is_state(s, 'off') or (trigger.id == 'start' and is_state(s, 'on')
                     and state_attr(s, 'brightness') | float(255) <= start_jas * 2.55 + 13)) -%}
            {%- set ns.z = ns.z + [s] -%}
            {%- endfor -%}
            {{ ns.z }}
      - condition: template
        value_template: "{{ svetla | length > 0 }}"
      - repeat:
          while: >-
            {{ is_state('input_datetime.redimo_domov_budik_najblizsie_' ~ izba, najblizsie)
               and not is_state('input_select.redimo_domov_budik_opakovanie_' ~ izba, 'vypnutý')
               and now().timestamp() < zazvoni + 30 }}
          sequence:
            - variables:
                prvy: "{{ repeat.index == 1 }}"
                podiel: "{{ [1, 1 - (zazvoni - now().timestamp()) / 60 / minuty] | min }}"
                jas: "{{ [100 * podiel ** 2, 1] | max | round(0) | int }}"
                predtym: "{{ [100 * ([0, podiel - 1 / minuty] | max) ** 2, 1] | max }}"
            - repeat:
                for_each: "{{ svetla }}"
                sequence:
                  - variables:
                      svetlo: "{{ repeat.item }}"
                      # Svetlo, ktoré sa nedá stmievať, sa zapne až s budíkom.
                      stmieva: "{{ (state_attr(svetlo, 'supported_color_modes') or ['brightness']) | list != ['onoff'] }}"
                      # Naše je, keď má jas z predošlej minúty a zmenilo sa pred chvíľou. Na začiatku sa jas mení len málo, tam sa čas neberie.
                      nase: >-
                        {{ [[ nase() | indent(24) ]] }}
                  - if: "{{ (prvy or nase) if stmieva else (podiel == 1 and is_state(svetlo, 'off')) }}"
                    then:
                      - action: script.turn_on
                        target:
                          entity_id: script.redimo_domov_budik_rozsviet
                        data:
                          variables:
                            svetlo: "{{ svetlo }}"
                            jas: "{{ jas if stmieva else 0 }}"
            - wait_template: >-
                {%- from 'redimo_domov.jinja' import poplach_svetiel -%}
                {{ poplach_svetiel() == 'true' or not is_state('input_datetime.redimo_domov_budik_najblizsie_' ~ izba, najblizsie)
                   or is_state('input_select.redimo_domov_budik_opakovanie_' ~ izba, 'vypnutý') }}
              timeout: "{{ 60 - now().second }}"
              continue_on_timeout: true
            - if: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ poplach_svetiel() == 'true' }}"
              then:
                - stop: "Poplach prerušil svitanie."
      # Budík niekto zrušil alebo presunul skôr, než zazvonil. Zhasne len to, čo rozsvietil a človek odvtedy nezmenil.
      - condition: template
        value_template: "{{ now().timestamp() < zazvoni }}"
      # Svetlo, ktoré sa práve rozsvecuje, by inak ostalo svietiť.
      - wait_template: "{{ is_state('script.redimo_domov_budik_rozsviet', 'off') }}"
        timeout: 5
        continue_on_timeout: true
      - variables:
          podiel: "{{ 1 - (zazvoni - now().timestamp()) / 60 / minuty }}"
          jas: "{{ [100 * podiel ** 2, 1] | max }}"
          predtym: "{{ [100 * ([0, podiel - 1 / minuty] | max) ** 2, 1] | max }}"
          zhasnut: >-
            {%- set ns = namespace(z=[]) -%}
            {%- for svetlo in svetla if [[ nase() | indent(12) ]] -%}{%- set ns.z = ns.z + [svetlo] -%}{%- endfor -%}
            {{ ns.z }}
      - condition: template
        value_template: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel() }}"
      - if: "{{ zhasnut | length > 0 }}"
        then:
          - action: light.turn_off
            continue_on_error: true
            target:
              entity_id: "{{ zhasnut }}"

[% endif %]
[% endfor %]
intent_script:
  RedimoDomovBudikNastav:
    action:
      - action: script.redimo_domov_budik_nastav
        data:
          cas: "{{ cas | default('') }}"
          minuta: "{{ minuta | default(0) }}"
          minut: "{{ minuty | default(0) }}"
          cast_dna: "{{ cast | default('') }}"
          nejasny: true
          den: "{{ den | default('') }}"
          opakovanie: "{{ opakovanie | default('raz') }}"
          kto: "{{ kto | default('') }}"
          dalsi: "{{ dalsi is defined }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo nastaviť.' }}"
  RedimoDomovBudikVynechaj:
    action:
      - action: script.redimo_domov_budik_zrus
        data:
          den: "{{ den }}"
          cas: "{{ cas | default('') }}"
          minuta: "{{ minuta | default(0) }}"
          kto: "{{ kto | default('') }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo zmeniť.' }}"
  RedimoDomovBudikZrus:
    action:
      - action: script.redimo_domov_budik_zrus
        data:
          cas: "{{ cas | default('') }}"
          minuta: "{{ minuta | default(0) }}"
          kto: "{{ kto | default('') }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo zrušiť.' }}"
  RedimoDomovBudikVypni:
    action:
      - action: script.redimo_domov_budik_zastav
        data:
          hore: "{{ co == 'hore' }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo vypnúť.' }}"
  RedimoDomovBudikOdloz:
    action:
      - action: script.redimo_domov_budik_zastav
        data:
          odloz_minut: "{{ minuty | default(10) }}"
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Budík sa mi nepodarilo odložiť.' }}"
  RedimoDomovBudikVolby:
    action:
      - action: script.redimo_domov_budik_volby
        data:
          sviatky: "{{ sviatky | default('') }}"
          otazka: "{{ otazka | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Nepodarilo sa mi to nastaviť.' }}"
  RedimoDomovBudikKedy:
    action:
      - action: script.redimo_domov_budik_kedy
        data:
          miestnost: "{{ preferred_area_id | default('') }}"
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.veta if action_response else 'Neviem zistiť, kedy je budík.' }}"
