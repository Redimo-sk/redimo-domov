[# Závlaha. Roly: zavlaha.okruhy, zavlaha.hlavny, zavlaha.dazd, zavlaha.pocasie, zavlaha.vlhkost_pody.
   Číslo okruhu je jeho poradie v role. Makro sa vkladá ako [[ makro() | trim | indent(n) ]], n je odsadenie riadka.

   Prečo voda netečie bez konca: okruh otvára jediné miesto, automatizácia fronta, a len s bežiacim časovačom okruhu. Časovač je
   povolenie tiecť, najviac na hodinu. Čo tečie bez neho, zatvorí strážca: po uplynutí času, po štarte, po návrate spojenia, na
   povel a každú minútu. Pred vypnutím Home Assistanta sa zatvorí všetko a časovač reštart neprežije: po páde sa zatvorí, čo
   ostalo tiecť, a nerozhoduje o tom starý údaj z disku. #]
[% set ns = namespace(okruhy=[], hovori=false) %]
[% for e in roly("zavlaha.okruhy") %]
[% set _ = ns.okruhy.append({"n": loop.index, "entita": e}) %]
[% endfor %]
[% set okruhy = ns.okruhy %]
[% set entity = okruhy | map(attribute="entita") | list %]
[# Ako okruhy volajú ľudia, je v moduly/zavlaha.json: tvar mena -> číslo okruhu. Dom mená sám neskloňuje. #]
[% set tvary = namespace(z={}, chyby=[]) %]
[% for o in profil.udaje("zavlaha").get("okruhy", []) %]
[% set o = o if o is mapping else {} %]
[% set mena = o.get("tvary", []) %]
[% set mena = [] if mena is string or mena is not iterable else mena | select("string") | map("slova") | map("lower") | map("trim") | select | list %]
[% if o.get("entita") not in entity or not mena or mena | map("zhoda") | select("in", tvary.z | map("zhoda") | list) | list %]
[% set _ = tvary.chyby.append("V súbore moduly/zavlaha.json opravte okruh „" ~ o.get("entita", "bez mena") ~ "“: potrebuje " ~
                              "entita z roly zavlaha.okruhy a tvary, zoznam mien, ktoré nemá iný okruh ani bez dĺžňov a mäkčeňov.") %]
[% else %]
[% for meno in mena %]
[% set _ = tvary.z.update({meno: entity.index(o.entita) + 1}) %]
[% endfor %]
[% endif %]
[% endfor %]
[# Oslovenie v tvare, ktorý si domácnosť zvolila. #]
[% set tyka = profil.asistentka.oslovovanie == "tykanie" %]
[% set chces = ("chceš" if tyka else "chcete") | safe %]
[% set povedz = "povedz" if tyka else "povedzte" %]
[% set pustis = ("pustíš" if tyka else "pustíte") | safe %]
[% set zatvor = "atvor" if tyka else "atvorte" %]
[% set skontroluj = "Skontroluj" if tyka else "Skontrolujte" %]
[% set hlavny = rola("zavlaha.hlavny") %]
[% set dazd = roly("zavlaha.dazd") %]
[% set pocasie = rola("zavlaha.pocasie") %]
[% set vlhkost = roly("zavlaha.vlhkost_pody") %]
[% set vie_dazd = dazd | length > 0 or pocasie is not none %]
[% set cidla = dazd + vlhkost + ([pocasie] if pocasie else []) %]
[% for m in profil.miestnosti if m.hlasenia and (m.satelit or m.reproduktor) %]
[% set ns.hovori = true %]
[% endfor %]
[% set dni = {"pondelok": "v pondelok", "utorok": "v utorok", "streda": "v stredu", "stvrtok": "vo štvrtok",
              "piatok": "v piatok", "sobota": "v sobotu", "nedela": "v nedeľu"} %]
[# --- Výrazy a texty pre Home Assistant --- #]
[% macro zatvoreny(e) %]
states('[[ e ]]') in ['closed', 'off']
[%- endmacro %]
[% macro tecie(e) %]
states('[[ e ]]') not in ['closed', 'off', 'unavailable', 'unknown']
[%- endmacro %]
[# Naštartoval Home Assistant pred menej než piatimi minútami? Dátum zimy sa mení len raz za čas, čerstvý je preto po štarte. #]
[% macro po_starte() %]
(now() - [states['input_number.redimo_domov_zavlaha_zima_den'].last_changed,
          states['input_number.redimo_domov_zavlaha_zima_mesiac'].last_changed] | min).total_seconds() < 300
[%- endmacro %]
[# Celý stav závlahy v premennej z. Zoznamy zapnute, tecu, mlci, bezia a poruchy majú čísla okruhov, mena a minuty sú
   podľa poradia, fronta má n a minuty, vysledok je [dátum, kód, hodnota]. brani a hodnota: plyn, zima, porucha alebo hlavny. #]
[% macro stav() %]
{%- set z = namespace(mena=[], minuty=[], zapnute=[], tecu=[], mlci=[], bezia=[], poruchy=[], fronta=[], vysledok=[],
    brani='', hodnota='') -%}
{%- for e in [[ entity | y ]] -%}
{%- set n, p = loop.index, 'redimo_domov_zavlaha_okruh_' ~ loop.index -%}
{%- set meno = states('input_text.' ~ p ~ '_nazov') | trim -%}
{%- set z.mena = z.mena + [meno if meno not in ['', 'unknown', 'unavailable'] else 'Okruh ' ~ n] -%}
{%- set m = [60, states('input_number.' ~ p ~ '_minuty') | float(10) | int] | min -%}
{%- set m = [1, m] | max -%}
{%- set z.minuty = z.minuty + [m] -%}
{%- if states(e) in ['unavailable', 'unknown'] -%}{%- set z.mlci = z.mlci + [n] -%}
{%- elif states(e) not in ['closed', 'off'] -%}{%- set z.tecu = z.tecu + [n] -%}{%- endif -%}
{%- if is_state('input_boolean.' ~ p ~ '_zapnuty', 'on') -%}{%- set z.zapnute = z.zapnute + [n] -%}{%- endif -%}
{%- if is_state('input_boolean.' ~ p ~ '_bezi', 'on') -%}{%- set z.bezia = z.bezia + [n] -%}{%- endif -%}
{%- if is_state('input_boolean.' ~ p ~ '_porucha', 'on') -%}{%- set z.poruchy = z.poruchy + [n] -%}{%- endif -%}
{%- endfor -%}
{%- for f in states('input_text.redimo_domov_zavlaha_fronta').split(',') if f is match('^[0-9]+:[0-9]+$') -%}
{%- set n, m = f.split(':')[0] | int(0), f.split(':')[1] | int(0) -%}
{%- if 1 <= n <= z.mena | length and m > 0 -%}
{%- set z.fronta = z.fronta + [{'n': n, 'minuty': [60, m] | min}] -%}
{%- endif -%}
{%- endfor -%}
{%- set z.vysledok = (states('input_text.redimo_domov_zavlaha_vysledok') ~ '||').split('|') -%}
{%- from 'redimo_domov.jinja' import poplach_svetiel -%}
{%- if poplach_svetiel(true) -%}{%- set z.brani = 'plyn' -%}
{%- elif is_state('input_boolean.redimo_domov_zavlaha_zima', 'on') -%}{%- set z.brani = 'zima' -%}
{%- elif z.poruchy -%}{%- set z.brani = 'porucha' -%}{%- set z.hodnota = z.poruchy[0] -%}
[% if hlavny %]
{%- elif [[ zatvoreny(hlavny) ]] -%}{%- set z.brani = 'hlavny' -%}
[% endif %]
{%- endif -%}
[% endmacro %]
[# Rozvrh v premennej r: dni sú zapnuté dni (pondelok je 0), cas je prázdny, keď sa nedá prečítať, zima_bola a zima_bude
   sú posledný (aj dnešný) a najbližší ďalší začiatok zimy ako RRRR-MM-DD. #]
[% macro rozvrh() %]
{%- set r = namespace(dni=[], cas=states('input_datetime.redimo_domov_zavlaha_cas'), zima_bola='', zima_bude='') -%}
{%- if r.cas[2:3] != ':' -%}{%- set r.cas = '' -%}{%- endif -%}
{%- for den in [[ dni.keys() | list | y ]] -%}
{%- if is_state('input_boolean.redimo_domov_zavlaha_' ~ den, 'on') -%}{%- set r.dni = r.dni + [loop.index0] -%}{%- endif -%}
{%- endfor -%}
{%- set mesiac = states('input_number.redimo_domov_zavlaha_zima_mesiac') | int(0) -%}
{%- set cislo = states('input_number.redimo_domov_zavlaha_zima_den') | int(0) -%}
{%- if 1 <= mesiac <= 12 and cislo >= 1 -%}
{#- Deň, ktorý v mesiaci nie je, znamená jeho posledný deň. -#}
{%- set cislo = [cislo, 28 if mesiac == 2 else (30 if mesiac in [4, 6, 9, 11] else 31)] | min -%}
{%- set den = '%02d-%02d' | format(mesiac, cislo) -%}
{%- set rok, dnes = now().year, now().strftime('%Y-%m-%d') -%}
{%- set tento = rok ~ '-' ~ den -%}
{%- set r.zima_bola = tento if tento <= dnes else (rok - 1) ~ '-' ~ den -%}
{%- set r.zima_bude = tento if tento > dnes else (rok + 1) ~ '-' ~ den -%}
{%- endif -%}
[% endmacro %]
[# Veta ku kódu výsledku. Pred ňou musí byť stav() a premenné kod a hodnota. #]
[% macro veta_kodu() %]
{%- from 'redimo_domov.jinja' import pocet_slovom, teplota_slovom -%}
{%- if kod == 'hotovo' -%}Dnes som polievala, pustila som {{ pocet_slovom(hodnota, 'okruh', 'okruhy', 'okruhov', 'm') }}.
{%- elif kod == 'bezi' -%}Práve polievam.
{%- elif kod == 'nedokoncila' -%}Začala som, ale nestihla som všetko.
{%- elif kod == 'zastavena' -%}Polievanie niekto zastavil.
{%- elif kod == 'ziadny_okruh' -%}Nie je zapnutý žiadny okruh.
{%- elif kod == 'plyn' -%}Pri úniku plynu závlahu nespínam.
{%- elif kod == 'zima' -%}Je zapnutý zimný režim závlahy.
{%- elif kod == 'porucha' -%}
{%- set n = hodnota | int(0) -%}
{{ z.mena[n - 1] if 1 <= n <= z.mena | length else 'Okruh' }} sa nezatvoril, preto nepolievam.
{%- elif kod == 'hlavny' -%}Hlavný ventil je zatvorený.
{%- elif kod == 'teplota' -%}
{%- set t = teplota_slovom(hodnota) | trim -%}
Vonku {{ 'boli' if t.endswith('stupne') else ('bol' if t.endswith('stupeň') else 'bolo') }}
{{ 'len ' ~ t if t else 'menej než päť stupňov' }}.
{%- elif kod == 'dazd_bol' -%}Za posledný deň pršalo.
{%- elif kod == 'vlhkost' -%}Pôda je dosť vlhká.
{%- elif kod == 'dazd_bude' -%}Podľa predpovede má pršať.
{%- elif kod == 'nedostupne' -%}Okruhy sa nepodarilo pustiť.
{%- endif -%}
[% endmacro %]
[# --- Kroky skriptov a automatizácií. Parameter „premenna“ je meno premennej Home Assistanta alebo číslo. --- #]
[# Prečo sa teraz vodu pustiť nedá, do premennej odmietnutie. Prázdny text znamená, že sa to dá. #]
[# vyber je číslo okruhu, ktorý človek povedal menom. 0 sú všetky zapnuté, -1 znamená, že taký okruh v dome nie je. #]
[% macro odmietni() %]
- variables:
    dlzka: "{{ [60, minuty | default(0, true) | int(0)] | min }}"
    ktory: "{{ okruh | default('', true) | string | trim }}"
    vyber: >-
      [[ stav() | trim | indent(6) ]]
      {%- set n = namespace(z=0) -%}
      {%- for meno, cislo in [[ tvary.z | y ]].items() if ktory and meno | slugify == ktory | slugify -%}
      {%- set n.z = cislo -%}
      {%- endfor -%}
      {%- for meno in z.mena -%}
      {%- if ktory and not n.z and meno | slugify == ktory | slugify -%}{%- set n.z = loop.index -%}{%- endif -%}
      {%- endfor -%}
      {{ (n.z or -1) if ktory else 0 }}
    odmietnutie: >-
      [[ stav() | trim | indent(6) ]]
      {%- from 'redimo_domov.jinja' import zoznam_slovom -%}
      {%- set kod = z.brani or ('' if z.zapnute else 'ziadny_okruh') -%}
      {%- set hodnota = z.hodnota -%}
      {%- if vyber == -1 -%}Okruh {{ ktory }} nepoznám. {{ 'Mám okruh ' if z.mena | length == 1 else 'Mám okruhy ' }}
      {{- zoznam_slovom(z.mena) }}.
      {%- elif not kod and vyber and vyber not in z.zapnute -%}
      Okruh {{ z.mena[vyber - 1] }} je v nastavení vypnutý, preto ho nepolejem.
      {%- elif not kod and (z.fronta or z.bezia) -%}
      Už polievam. Ak [[ chces ]] začať odznova, [[ povedz ]] najprv: zastav závlahu.
      {%- else -%}
      [[ veta_kodu() | trim | indent(6) ]]
      {%- endif -%}
[% endmacro %]
[# Čo sa poleje: „Trávnik a Záhony, každý desať minút“. Pred textom musí byť premenná dlzka, 0 je nastavenie okruhu. #]
[% macro co_poleje() %]
[[ stav() | trim ]]
{%- from 'redimo_domov.jinja' import pocet_slovom, zoznam_slovom -%}
{%- set d = namespace(mena=[], minuty=[]) -%}
{%- for n in z.zapnute if not vyber or n == vyber -%}
{%- set d.mena = d.mena + [z.mena[n - 1]] -%}{%- set d.minuty = d.minuty + [dlzka or z.minuty[n - 1]] -%}
{%- endfor -%}
{%- set m = d.minuty[0] if d.minuty | unique | list | length == 1 else 0 -%}
{{ zoznam_slovom(d.mena) if d.mena | length < 5 else pocet_slovom(d.mena | length, 'okruh', 'okruhy', 'okruhov', 'm') }},
{{ 'každý ' if d.mena | length > 1 else '' }}
{{- 'podľa nastavenia' if m == 0 else ('jednu minútu' if m == 1 else
    pocet_slovom(m, 'minútu', 'minúty', 'minút', 'z' if m < 5 else 'm')) }}
[%- endmacro %]
[# co je zatvor alebo otvor. Otvoriť okruh smie len automatizácia fronty. #]
[% macro povel(e, co) %]
[% if co == "zatvor" %]
- condition: template
  value_template: "{% from 'redimo_domov.jinja' import poplach_svetiel %}{{ not poplach_svetiel(true) }}"
[% endif %]
[% if e.split(".")[0] == "switch" %]
- action: switch.[[ "turn_on" if co == "otvor" else "turn_off" ]]
[% else %]
- action: valve.[[ "open_valve" if co == "otvor" else "close_valve" ]]
[% endif %]
  continue_on_error: true
  target:
    entity_id: [[ e ]]
[% endmacro %]
[# Spustí skript závlahy na pozadí. Povely ventilom a hlásenia idú len takto: chyba integrácie, chýbajúca služba ani zaseknutý
   ventil potom nezastavia ďalší pokus, hlavný ventil ani zápis poruchy. Samotné continue_on_error zachytí len časť chýb. #]
[% macro spusti(skript) %]
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_zavlaha_[[ skript ]]
[% endmacro %]
[# co je okruh_1, okruh_2… alebo hlavny. #]
[% macro zatvor_trikrat(co, e) %]
- repeat:
    sequence:
      [[ spusti("povel_" ~ co) | trim | indent(6) ]]
      - wait_template: "{{ [[ zatvoreny(e) ]] }}"
        timeout: 30
        continue_on_timeout: true
    until: "{{ [[ zatvoreny(e) ]] or repeat.index >= 3 }}"
[% endmacro %]
[# Bez premennej text vyprázdni. #]
[% macro zapis(co, premenna=none) %]
- action: input_text.set_value
  continue_on_error: true
  target:
    entity_id: input_text.redimo_domov_zavlaha_[[ co ]]
  data:
    value: "[% if premenna is not none %]{{ [[ premenna ]] }}[% endif %]"
[% endmacro %]
[% macro zapis_vysledok(kod, premenna=none) %]
- action: input_text.set_value
  continue_on_error: true
  target:
    entity_id: input_text.redimo_domov_zavlaha_vysledok
  data:
    value: "{{ now().strftime('%Y-%m-%d') }}|[[ kod ]]|[% if premenna is not none %]{{ [[ premenna ]] }}[% endif %]"
[% endmacro %]
[# Naplní frontu zapnutými okruhmi. Dĺžka 0 znamená, že každý okruh má svoju. Fronta sa zapisuje posledná, spúšťa polievanie. #]
[% macro napln(premenna=0) %]
- variables:
    nova_fronta: >-
      [[ stav() | trim | indent(6) ]]
      {%- set f = namespace(z=[]) -%}
      {%- for n in z.zapnute if not vyber | default(0) or n == vyber -%}
      {%- set m = [60, [[ premenna ]] | int(0)] | min -%}
      {%- set f.z = f.z + [n ~ ':' ~ (m if m > 0 else z.minuty[n - 1])] -%}
      {%- endfor -%}
      {{ f.z | join(',') }}
- action: input_datetime.set_datetime
  target:
    entity_id: input_datetime.redimo_domov_zavlaha_fronta_do
  data:
    datetime: >-
      {%- set spolu = nova_fronta.split(',') | map('regex_replace', '^.*:', '') | map('int', 0) | sum -%}
      {{ (now() + timedelta(minutes=spolu + 90)).strftime('%Y-%m-%d %H:%M:%S') }}
[[ zapis_vysledok("bezi", 0) | trim ]]
[[ zapis("fronta", "nova_fronta") | trim ]]
[% endmacro %]
[# Odoberie okruh z fronty. Číta ju znova, aby nevrátil to, čo medzitým niekto zastavil. #]
[% macro odober(premenna) %]
- variables:
    zvysok_fronty: >-
      [[ stav() | trim | indent(6) ]]
      {%- set f = namespace(z=[]) -%}
      {%- for o in z.fronta if o.n != [[ premenna ]] -%}{%- set f.z = f.z + [o.n ~ ':' ~ o.minuty] -%}{%- endfor -%}
      {{ f.z | join(',') }}
[[ zapis("fronta", "zvysok_fronty") | trim ]]
[% endmacro %]
[# Okruh je preukázateľne zatvorený. #]
[% macro uvolni(n) %]
- action: timer.cancel
  continue_on_error: true
  target:
    entity_id: timer.redimo_domov_zavlaha_okruh_[[ n ]]
- action: input_boolean.turn_off
  continue_on_error: true
  target:
    entity_id:
      - input_boolean.redimo_domov_zavlaha_okruh_[[ n ]]_bezi
      - input_boolean.redimo_domov_zavlaha_okruh_[[ n ]]_porucha
      - input_boolean.redimo_domov_zavlaha_okruh_[[ n ]]_ohlasena
[% endmacro %]
[# Začalo sa hlásenie, ktoré spustil tento beh? Skript, ktorý niekto premenoval alebo má priveľa behov, sa potichu nespustí.
   Premenná zaciatok je čas tesne pred ním. #]
[% macro odislo(skript) %]
as_timestamp(state_attr('script.redimo_domov_[[ skript ]]', 'last_triggered'), 0) >= zaciatok
[%- endmacro %]
[% macro napis(premenna) %]
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_napis
  data:
    variables:
      text: "{{ [[ premenna ]] }}"
[% endmacro %]
[% macro povedz_domu(premenna, naliehave) %]
- action: script.turn_on
  continue_on_error: true
  target:
    entity_id: script.redimo_domov_povedz
  data:
    variables:
      text: "{{ [[ premenna ]] }}"
      miestnost: dom
      naliehave: [[ naliehave | y ]]
[% endmacro %]
[# Koniec skriptu, ktorý vracia text. #]
[% macro vrat(premenna) %]
- variables:
    vysledok: {text: "{{ [[ premenna ]] }}"}
- stop: "Hotovo."
  response_variable: vysledok
[% endmacro %]
# Modul zavlaha, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.
[# Neznámy kľúč zastaví nasadenie a jeho text sa vypíše, tak sa človek dozvie, čo opraviť. #]
[% for chyba in tvary.chyby %]
# [[ {}[chyba] ]]
[% endfor %]
input_boolean:
[% for id, kedy in dni.items() %]
  redimo_domov_zavlaha_[[ id ]]: {name: [[ ("Polievať " ~ kedy) | y ]], icon: "mdi:calendar-check"}
[% endfor %]
  redimo_domov_zavlaha_zima: {name: "Zimný režim závlahy", icon: "mdi:snowflake"}
  redimo_domov_zavlaha_zima_zavrela: {name: "Závlaha: vodu pustenú v zime som zatvorila", icon: "mdi:snowflake-alert"}
[% for o in okruhy %]
  redimo_domov_zavlaha_okruh_[[ o.n ]]_zapnuty: {name: "Okruh [[ o.n ]]: polievať", icon: "mdi:sprinkler-variant"}
  redimo_domov_zavlaha_okruh_[[ o.n ]]_bezi: {name: "Okruh [[ o.n ]]: pustený", icon: "mdi:water"}
  redimo_domov_zavlaha_okruh_[[ o.n ]]_porucha: {name: "Okruh [[ o.n ]]: nezatvoril sa", icon: "mdi:water-alert"}
  redimo_domov_zavlaha_okruh_[[ o.n ]]_ohlasena: {name: "Okruh [[ o.n ]]: poruchu som ohlásila", icon: "mdi:account-check"}
[% endfor %]

input_datetime:
  redimo_domov_zavlaha_cas: {name: "Začiatok polievania", icon: "mdi:clock-outline", has_date: false, has_time: true}
  redimo_domov_zavlaha_fronta_do: {name: "Závlaha: dokedy dokončiť", icon: "mdi:clock-end", has_date: true, has_time: true}

input_number:
  redimo_domov_zavlaha_zima_den:
    {name: "Začiatok zimného režimu závlahy: deň", icon: "mdi:calendar", min: 1, max: 31, step: 1, mode: box}
  redimo_domov_zavlaha_zima_mesiac:
    {name: "Začiatok zimného režimu závlahy: mesiac", icon: "mdi:calendar-month", min: 1, max: 12, step: 1, mode: box}
[% if vlhkost %]
  redimo_domov_zavlaha_vlhkost:
    {name: "Nepolievať od vlhkosti pôdy", icon: "mdi:water-percent", min: 10, max: 90, step: 5, unit_of_measurement: "%",
     mode: box}
[% endif %]
[% for o in okruhy %]
  redimo_domov_zavlaha_okruh_[[ o.n ]]_minuty:
    {name: "Okruh [[ o.n ]]: dĺžka polievania", icon: "mdi:timer-outline", min: 1, max: 60, step: 1, unit_of_measurement: min,
     mode: box}
[% endfor %]

# Bez predvolenej hodnoty, aby po reštarte ostalo, čo si závlaha pamätala.
input_text:
  redimo_domov_zavlaha_fronta: {name: "Závlaha: čo ešte poliať", min: 0, max: 255}
  redimo_domov_zavlaha_vysledok: {name: "Závlaha: posledný výsledok", min: 0, max: 255}
  redimo_domov_zavlaha_plan_hotovy: {name: "Závlaha: vybavený termín", min: 0, max: 255}
[% if vie_dazd %]
  redimo_domov_zavlaha_prsalo: {name: "Závlaha: kedy naposledy pršalo", min: 0, max: 255}
[% endif %]
  redimo_domov_zavlaha_zima_spracovana: {name: "Závlaha: posledný začiatok zimy", min: 0, max: 255}
[% for o in okruhy %]
  redimo_domov_zavlaha_okruh_[[ o.n ]]_nazov: {name: "Okruh [[ o.n ]]: názov", icon: "mdi:label-outline", min: 0, max: 40}
[% endfor %]

# Kým časovač beží, okruh smie tiecť, nikdy dlhšie než hodinu. Reštart časovače zámerne zruší.
timer:
[% for o in okruhy %]
  redimo_domov_zavlaha_okruh_[[ o.n ]]: {name: "Okruh [[ o.n ]]: čas do zatvorenia", icon: "mdi:timer-sand", duration: "01:00:00"}
[% endfor %]
  # Kým beží, Home Assistant sa vypína a závlaha nesmie pustiť ďalší okruh.
  redimo_domov_zavlaha_vypina_sa: {name: "Závlaha: Home Assistant sa vypína", icon: "mdi:power", duration: "00:05:00"}

script:
  # Samotný povel na zatvorenie. Nový pokus preruší predošlý, preto ho nezdrží ventil, ktorý neodpovedá.
[% for o in okruhy %]
  redimo_domov_zavlaha_povel_okruh_[[ o.n ]]:
    alias: "Závlaha: povel ventilu okruhu [[ o.n ]]"
    icon: mdi:water-off
    mode: restart
    sequence:
      [[ povel(o.entita, "zatvor") | trim | indent(6) ]]
[% endfor %]
[% if hlavny %]
  redimo_domov_zavlaha_povel_hlavny:
    alias: "Závlaha: povel hlavnému ventilu"
    icon: mdi:water-off
    mode: restart
    sequence:
      [[ povel(hlavny, "zatvor") | trim | indent(6) ]]
[% endif %]

[% for o in okruhy %]
  redimo_domov_zavlaha_zatvor_okruh_[[ o.n ]]:
    alias: "Závlaha: zatvor okruh [[ o.n ]]"
    icon: mdi:water-off
    # „Zastav závlahu“ počas zatvárania pošle ventilu povel hneď, nečaká na ďalší pokus.
    mode: restart
    sequence:
      - action: timer.cancel
        continue_on_error: true
        target:
          entity_id: timer.redimo_domov_zavlaha_okruh_[[ o.n ]]
      [[ zatvor_trikrat("okruh_" ~ o.n, o.entita) | trim | indent(6) ]]
      - if: "{{ [[ zatvoreny(o.entita) ]] }}"
        then:
          - stop: "Okruh je zatvorený."
[% if hlavny %]
      # O poruche, ktorú človek už pozná, môže hlavný ventil otvoriť. Zatvorí ho znova, len keď okruh naozaj hlási, že tečie.
      - if: "{{ [[ tecie(o.entita) ]] or is_state('input_boolean.redimo_domov_zavlaha_okruh_[[ o.n ]]_ohlasena', 'off') }}"
        then:
          [[ zatvor_trikrat("hlavny", hlavny) | trim | indent(10) ]]
[% endif %]
      [[ zapis("fronta") | trim | indent(6) ]]
      [[ zapis_vysledok("porucha", o.n) | trim | indent(6) ]]
      # Porucha platí hneď, nech sa hlásenie podarí alebo nie. Okruh, ktorý sa medzitým zatvoril, by v nej ostal navždy.
      - if: "{{ not ([[ zatvoreny(o.entita) ]]) }}"
        then:
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_zavlaha_okruh_[[ o.n ]]_porucha
      # O tej istej poruche hovorí raz, zatvárať skúša ďalej. Hlásenie, ktoré sa nezačalo, príde pri ďalšom pokuse.
      - condition: template
        value_template: "{{ not is_state('input_boolean.redimo_domov_zavlaha_okruh_[[ o.n ]]_ohlasena', 'on') }}"
      - variables:
          zaciatok: "{{ now().timestamp() }}"
          sprava: >-
            [[ stav() | trim | indent(12) ]]
            {%- set n = [[ o.n ]] -%}
            Pozor, {{ z.mena[n - 1] }} sa nezatvoril a voda môže tiecť.
[% if hlavny %]
            {{ 'Hlavný ventil som zatvorila.' if [[ zatvoreny(hlavny) ]]
               else 'Nezatvoril sa ani hlavný ventil, z[[ zatvor ]] vodu rukou.' }}
[% else %]
            Z[[ zatvor ]] prívod vody rukou.
[% endif %]
      [[ napis("sprava") | trim | indent(6) ]]
[% if ns.hovori %]
      [[ povedz_domu("sprava", true) | trim | indent(6) ]]
[% endif %]
      - if: >-
          {{ not ([[ zatvoreny(o.entita) ]]) and ([[ odislo("napis") ]][% if ns.hovori %] or [[ odislo("povedz") ]][% endif %]) }}
        then:
          - action: input_boolean.turn_on
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_zavlaha_okruh_[[ o.n ]]_ohlasena

[% endfor %]
  # Vráti kod a hodnota. Prázdny kod znamená polievať, neznámy alebo starý údaj polievaniu nebráni.
  redimo_domov_zavlaha_rozhodni:
    alias: "Závlaha: rozhodni, či polievať"
    icon: mdi:weather-partly-rainy
    mode: single
    max_exceeded: silent
    sequence:
      - variables:
[% if pocasie %]
          cerstve: >-
            {%- set w = states['[[ pocasie ]]'] -%}
            {{ w is not none and (now() - w.last_reported).total_seconds() < 10800 }}
          typ: >-
            {%- set f = state_attr('[[ pocasie ]]', 'supported_features') | int(0) if cerstve else 0 -%}
            {{ 'hourly' if f | bitwise_and(2) else ('daily' if f | bitwise_and(1)
               else ('twice_daily' if f | bitwise_and(4) else '')) }}
[% endif %]
          dovod: >-
            [[ stav() | trim | indent(12) ]]
            {%- set d = namespace(kod=z.brani if z.zapnute else 'ziadny_okruh', hodnota=z.hodnota if z.zapnute else '') -%}
[% if pocasie %]
            {%- set t = state_attr('[[ pocasie ]]', 'temperature') | float(99) if cerstve else 99 -%}
            {%- if state_attr('[[ pocasie ]]', 'temperature_unit') == '°F' -%}{%- set t = (t - 32) / 1.8 -%}{%- endif -%}
            {%- if not d.kod and t < 5 -%}{%- set d.kod = 'teplota' -%}{%- set d.hodnota = t | round(1) -%}{%- endif -%}
[% endif %]
[% if vie_dazd %]
            {%- set prsalo = as_timestamp(states('input_text.redimo_domov_zavlaha_prsalo'), 0) -%}
            {%- if not d.kod and now().timestamp() - prsalo < 86400 -%}{%- set d.kod = 'dazd_bol' -%}{%- endif -%}
[% endif %]
[% if vlhkost %]
            {%- set v = namespace(z=[]) -%}
            {%- for e in [[ vlhkost | y ]] if states[e] is not none and 0 <= states(e) | float(-1) <= 100
                and (now() - states[e].last_reported).total_seconds() < 86400 -%}
            {%- set v.z = v.z + [states(e) | float(0)] -%}
            {%- endfor -%}
            {%- set priemer = (v.z | sum) / (v.z | length) if v.z else -1 -%}
            {%- if not d.kod and priemer >= states('input_number.redimo_domov_zavlaha_vlhkost') | float(50) -%}
            {%- set d.kod = 'vlhkost' -%}{%- set d.hodnota = priemer | round(0) | int -%}
            {%- endif -%}
[% endif %]
            {{ {'kod': d.kod, 'hodnota': d.hodnota} }}
[% if pocasie %]
      - if: "{{ dovod.kod == '' and typ != '' }}"
        then:
          - action: weather.get_forecasts
            continue_on_error: true
            target:
              entity_id: [[ pocasie ]]
            data:
              type: "{{ typ }}"
            response_variable: predpoved
          - variables:
              # Predpoveď má časy v UTC, preto sa dnešok porovnáva cez časové značky.
              dovod: >-
                {%- set od = now() - timedelta(hours=1) if typ == 'hourly' else today_at('00:00') -%}
                {%- set po = (now() if typ == 'hourly' else od) + timedelta(days=1) -%}
                {%- set p = namespace(sanca=-1, mm=-1, dazd=false) -%}
                {%- set zaznamy = (predpoved | default({}, true)).get('[[ pocasie ]]', {}).get('forecast') or [] -%}
                {%- for f in zaznamy if od.timestamp() <= as_timestamp(f.datetime, 0) < po.timestamp() -%}
                {%- set p.sanca = [p.sanca, f.get('precipitation_probability') | float(-1)] | max -%}
                {%- set mm = f.get('precipitation') | float(-1) -%}
                {%- if mm >= 0 -%}{%- set p.mm = [p.mm, 0] | max + mm -%}{%- endif -%}
                {%- if f.get('condition') in ['rainy', 'pouring', 'lightning-rainy'] -%}{%- set p.dazd = true -%}{%- endif -%}
                {%- endfor -%}
                {%- set mm = p.mm * (25.4 if state_attr('[[ pocasie ]]', 'precipitation_unit') == 'in' else 1) -%}
                {%- set prsi = p.dazd if p.sanca < 0 and mm < 0 else (p.sanca < 0 or p.sanca >= 60) and (mm < 0 or mm >= 2) -%}
                {{ {'kod': 'dazd_bude' if prsi else '', 'hodnota': ''} }}
          - stop: "Rozhodnuté."
            response_variable: dovod
[% endif %]
      - stop: "Rozhodnuté."
        response_variable: dovod

  # Hlas sa sem nedostane: žiadosť mu vybaví integrácia redimo_domov a tento skript spustí, až keď ju človek potvrdí. Meno
  # „pusti vodu“ hovorí strážcovi, že skript patrí medzi ventily.
  redimo_domov_zavlaha_pusti_vodu:
    alias: "Závlaha: pusti vodu"
    icon: mdi:sprinkler-variant
    mode: single
    max_exceeded: silent
    fields:
      minuty:
        name: "Minúty"
        description: "Koľko minút má tiecť každý okruh, 1 až 60. Bez hodnoty platí nastavenie okruhu."
        selector:
          number: {min: 1, max: 60, unit_of_measurement: min}
      okruh:
        name: "Okruh"
        description: "Meno jedného okruhu. Bez hodnoty sa polejú všetky zapnuté."
        selector:
          text:
    sequence:
      [[ odmietni() | trim | indent(6) ]]
      - if: "{{ odmietnutie != '' }}"
        then:
          [[ vrat("odmietnutie") | trim | indent(10) ]]
      - variables:
          popis: >-
            [[ co_poleje() | trim | indent(12) ]]
          sprava: "Polejem: {{ popis }}."
      [[ napln("dlzka") | trim | indent(6) ]]
      [[ vrat("sprava") | trim | indent(6) ]]

  # Čo by sa stalo, keby niekto vodu pustil. Číta to integrácia, aby človek vedel, čo potvrdzuje.
  redimo_domov_zavlaha_ziadost:
    alias: "Závlaha: čo by sa polialo"
    icon: mdi:help-circle-outline
    mode: parallel
    fields:
      minuty:
        name: "Minúty"
        description: "Koľko minút má tiecť každý okruh, 1 až 60. Bez hodnoty platí nastavenie okruhu."
        selector:
          number: {min: 1, max: 60, unit_of_measurement: min}
      okruh:
        name: "Okruh"
        description: "Meno jedného okruhu. Bez hodnoty sa polejú všetky zapnuté."
        selector:
          text:
    sequence:
      [[ odmietni() | trim | indent(6) ]]
      - variables:
          popis: >-
            [[ co_poleje() | trim | indent(12) ]]
          vysledok: {smie: "{{ odmietnutie == '' }}", text: "{{ odmietnutie or popis }}"}
      - stop: "Hotovo."
        response_variable: vysledok

  redimo_domov_zavlaha_zastav:
    alias: "Závlaha: zastav"
    description: >-
      Zastaví polievanie záhrady a zatvorí všetky okruhy závlahy, aj tie pustené rukou. Vráti vetu, ako to dopadlo.
    icon: mdi:water-off
    mode: single
    max_exceeded: silent
    sequence:
      - variables:
          rozbehnuta: "{{ states('input_text.redimo_domov_zavlaha_vysledok').split('|')[1:2] == ['bezi'] }}"
          bezala: "{{ rozbehnuta or states('input_text.redimo_domov_zavlaha_fronta') not in ['', 'unknown', 'unavailable'] }}"
      # Výsledok ide pred frontou. Prázdna fronta hneď spustí automatiku a tá by zastavenie zapísala ako hotové polievanie.
      - if: "{{ rozbehnuta }}"
        then:
          [[ zapis_vysledok("zastavena") | trim | indent(10) ]]
      [[ zapis("fronta") | trim | indent(6) ]]
      - variables:
          zatvorit: >-
            [[ stav() | trim | indent(12) ]]
            {{ (z.tecu + z.bezia) | unique | list }}
      # Zatvára strážca. Skript sám žiadny ventil neovláda, preto ho smie spustiť aj AI.
      - event: redimo_domov_zavlaha_zastav
      - wait_template: >-
          [[ stav() | trim | indent(10) ]]
          {{ (z.tecu + z.mlci) | select('in', zatvorit) | list | length == 0 }}
        timeout: 10
        continue_on_timeout: true
      - variables:
          sprava: >-
            [[ stav() | trim | indent(12) ]]
            {%- if (z.tecu + z.mlci) | select('in', zatvorit) | list -%}Závlahu zastavujem, zatvorenie ešte nemám potvrdené.
            {%- elif zatvorit or bezala -%}Závlaha je zastavená.
            {%- else -%}Závlaha nebežala.
            {%- endif -%}
            {%- for n in z.mlci if n not in zatvorit %} {{ z.mena[n - 1] }} sa neozýva.{% endfor -%}
      [[ vrat("sprava") | trim | indent(6) ]]

  redimo_domov_zavlaha_kedy:
    alias: "Závlaha: kedy sa bude polievať"
    description: "Povie, kedy sa bude najbližšie polievať záhrada, alebo že sa práve polieva. Nič nespúšťa."
    icon: mdi:calendar-clock
    mode: single
    max_exceeded: silent
    sequence:
      - variables:
          sprava: >-
            [[ stav() | trim | indent(12) ]]
            [[ rozvrh() | trim | indent(12) ]]
            {%- from 'redimo_domov.jinja' import cas_slovom, zoznam_slovom -%}
            {%- set k = namespace(o=-1, mena=[]) -%}
            {%- for n in z.tecu -%}{%- set k.mena = k.mena + [z.mena[n - 1]] -%}{%- endfor -%}
            {%- for i in range(8) -%}
            {%- if k.o < 0 and (now().weekday() + i) % 7 in r.dni and (i > 0 or r.cas > now().strftime('%H:%M:%S')) -%}
            {%- set k.o = i -%}
            {%- endif -%}
            {%- endfor -%}
            {%- if z.brani == 'zima' -%}Je zapnutý zimný režim závlahy, polievať nebudem.
            {%- elif k.mena -%}Práve {{ 'polievam' if z.vysledok[1] == 'bezi' else 'tečie' }}: {{ zoznam_slovom(k.mena) }}.
            {%- elif not z.zapnute -%}Nie je zapnutý žiadny okruh.
            {%- elif k.o < 0 -%}Nie je zapnutý žiadny deň polievania.
            {%- elif not r.cas -%}Začiatok polievania nie je nastavený.
            {%- else -%}
            {%- set den = now() + timedelta(days=k.o) -%}
            {%- set kedy = ['dnes', 'zajtra'][k.o] if k.o < 2 else [[ dni.values() | list | y ]][den.weekday()] -%}
            {%- set kedy = kedy ~ ' ' ~ cas_slovom(r.cas, 'o') -%}
            {%- if r.zima_bude and r.zima_bude <= den.strftime('%Y-%m-%d') -%}
            Najbližší termín je {{ kedy }}. Dovtedy sa zapne zimný režim, polievať nebudem.
            {%- else -%}Najbližšie budem polievať {{ kedy }}[% if vie_dazd %], ak nebude pršať[% endif %].
            {%- endif -%}
            {%- endif -%}
      [[ vrat("sprava") | trim | indent(6) ]]

  redimo_domov_zavlaha_preco:
    alias: "Závlaha: prečo sa nepolievalo"
    description: "Povie, ako dopadlo dnešné polievanie záhrady alebo prečo sa dnes nepolievalo. Nič nespúšťa."
    icon: mdi:help-circle-outline
    mode: single
    max_exceeded: silent
    sequence:
      - variables:
          sprava: >-
            [[ stav() | trim | indent(12) ]]
            [[ rozvrh() | trim | indent(12) ]]
            {%- from 'redimo_domov.jinja' import cas_slovom -%}
            {%- set dnesny = z.vysledok[0] == now().strftime('%Y-%m-%d') -%}
            {%- set kod = z.vysledok[1] if dnesny else ('zima' if z.brani == 'zima' else '') -%}
            {%- set hodnota = z.vysledok[2] -%}
            {%- if kod -%}
            [[ veta_kodu() | trim | indent(12) ]]
            {%- elif now().weekday() not in r.dni -%}Na dnes polievanie nie je nastavené.
            {%- elif r.cas > now().strftime('%H:%M:%S') -%}Dnes mám polievať až {{ cas_slovom(r.cas, 'o') }}.
            {%- else -%}Neviem, o dnešnom polievaní nemám záznam.
            {%- endif -%}
      [[ vrat("sprava") | trim | indent(6) ]]

  redimo_domov_zavlaha_zima_zapni:
    alias: "Závlaha: zapni zimný režim"
    icon: mdi:snowflake
    mode: single
    max_exceeded: silent
    sequence:
      - variables:
          sprava: >-
            {{ 'Zimný režim závlahy už je zapnutý.' if is_state('input_boolean.redimo_domov_zavlaha_zima', 'on')
               else 'Zimný režim závlahy je zapnutý, vodu nepustím ani na povel.' }}
      - action: input_boolean.turn_on
        target:
          entity_id: input_boolean.redimo_domov_zavlaha_zima
      [[ vrat("sprava") | trim | indent(6) ]]

automation:
  # Jediné miesto, kde sa okruh otvára. Jeden beh urobí jeden krok, preto sa po reštarte dá pokračovať.
  - id: redimo_domov_zavlaha_fronta
    alias: "Závlaha: polievaj po okruhoch"
    description: "Púšťa okruhy z fronty jeden po druhom a zapíše, ako to dopadlo."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: input_text.redimo_domov_zavlaha_fronta
      # Predošlý okruh je zatvorený.
      - trigger: state
        entity_id:
[% for o in okruhy %]
          - input_boolean.redimo_domov_zavlaha_okruh_[[ o.n ]]_bezi
[% endfor %]
        to: "off"
      - trigger: homeassistant
        event: start
      - trigger: time_pattern
        minutes: "/1"
    variables:
      # kod ukončí polievanie, co je krok s prvým okruhom fronty: odober, mlci alebo pust. Oboje prázdne znamená čakať.
      krok: >-
        [[ stav() | trim | indent(8) ]]
        {%- set prvy = z.fronta[0] if z.fronta else {'n': 1, 'minuty': 1} -%}
        {%- set meno, pocet = z.mena[prvy.n - 1], z.vysledok[2] | int(0) -%}
        {%- set k = namespace(kod='', hodnota='', co='', veta='') -%}
        {%- if is_state('timer.redimo_domov_zavlaha_vypina_sa', 'active') -%}
        {%- elif not z.fronta -%}
        {%- if z.vysledok[1] == 'bezi' and not z.bezia -%}
        {%- if pocet > 0 -%}{%- set k.kod = 'hotovo' -%}{%- set k.hodnota = pocet -%}
        {#- Čerstvý zápis znamená, že fronta sa ešte len napĺňa. -#}
        {%- elif (now() - states['input_text.redimo_domov_zavlaha_vysledok'].last_reported).total_seconds() > 5 -%}
        {%- set k.kod = 'nedostupne' -%}
        {%- endif -%}
        {%- endif -%}
        {%- elif now().strftime('%Y-%m-%d %H:%M:%S') > states('input_datetime.redimo_domov_zavlaha_fronta_do') -%}
        {%- set k.kod = 'nedokoncila' -%}
        {%- elif z.brani -%}{%- set k.kod = z.brani -%}{%- set k.hodnota = z.hodnota -%}
        {%- elif prvy.n in z.bezia -%}{%- set k.co = 'odober' -%}
        {%- elif z.tecu or z.bezia -%}
        {%- elif prvy.n in z.mlci -%}
        {%- set k.co = 'mlci' -%}{%- set k.veta = meno ~ ' sa neozýva, vynechala som ho.' -%}
        {%- else -%}
        {%- set k.co = 'pust' -%}{%- set k.veta = meno ~ ' sa nepodarilo pustiť.' -%}
        {%- endif -%}
        {{ {'kod': k.kod, 'zaznam': now().strftime('%Y-%m-%d') ~ '|' ~ k.kod ~ '|' ~ k.hodnota, 'co': k.co, 'veta': k.veta,
            'n': prvy.n, 'minuty': prvy.minuty, 'entita': [[ entity | y ]][prvy.n - 1]} }}
    conditions:
      - "{{ krok.kod != '' or krok.co != '' }}"
    actions:
      - if: "{{ krok.kod != '' }}"
        then:
          [[ zapis("vysledok", "krok.zaznam") | trim | indent(10) ]]
          [[ zapis("fronta") | trim | indent(10) ]]
          - stop: "Polievanie sa skončilo."
      # Po reštarte sa ventily ozvú až po chvíli, preto okruh nevynechá hneď.
      - if: "{{ krok.co == 'mlci' }}"
        then:
          - wait_template: "{{ states(krok.entita) not in ['unavailable', 'unknown'] }}"
            timeout: 60
            continue_on_timeout: true
          - if: "{{ states(krok.entita) not in ['unavailable', 'unknown'] }}"
            then:
              - stop: "Okruh sa ozval, pustí ho ďalší beh."
[% for o in okruhy %]
      - if: "{{ krok.co == 'pust' and krok.n == [[ o.n ]] }}"
        then:
          - action: input_boolean.turn_on
            target:
              entity_id: input_boolean.redimo_domov_zavlaha_okruh_[[ o.n ]]_bezi
          # Časovač ide pred vodou. Podľa neho sa pozná, že vodu pustila závlaha.
          - action: timer.start
            target:
              entity_id: timer.redimo_domov_zavlaha_okruh_[[ o.n ]]
            data:
              duration:
                minutes: "{{ krok.minuty }}"
          # Tesne pred otvorením sa všetko overí znova: niekto mohol závlahu zastaviť, zapnúť zimný režim alebo reštartovať dom.
          - if: >-
              [[ stav() | trim | indent(14) ]]
              {{ not (is_state('timer.redimo_domov_zavlaha_okruh_[[ o.n ]]', 'active') and z.fronta | length > 0
                 and z.brani == '' and is_state('input_boolean.redimo_domov_zavlaha_zima', 'off')
                 and not is_state('timer.redimo_domov_zavlaha_vypina_sa', 'active')) }}
            then:
              [[ uvolni(o.n) | trim | indent(14) ]]
              - stop: "Voda sa medzitým pustiť nesmie."
          [[ povel(o.entita, "otvor") | trim | indent(10) ]]
          - wait_template: "{{ [[ tecie(o.entita) ]] }}"
            timeout: 60
            continue_on_timeout: true
[% endfor %]
      # Stav sa číta znova. Keď závlahu medzitým niekto zastavil, jeho výsledok sa neprepíše.
      - variables:
          teraz: >-
            [[ stav() | trim | indent(12) ]]
            {{ {'bezi': z.vysledok[1] == 'bezi', 'tecie': krok.n in z.tecu, 'pocet': z.vysledok[2] | int(0) + 1} }}
      - if: "{{ krok.co != 'mlci' and teraz.bezi and teraz.tecie }}"
        then:
          [[ zapis_vysledok("bezi", "teraz.pocet") | trim | indent(10) ]]
      [[ odober("krok.n") | trim | indent(6) ]]
      # Okruh, ktorý sa neotvoril, a okruh, ktorý niekto zastavil, kým sa otváral. Povel na zatvorenie mohol prísť pred otvorením.
      - if: "{{ krok.co == 'pust' and not (teraz.bezi and teraz.tecie) }}"
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: "script.redimo_domov_zavlaha_zatvor_okruh_{{ krok.n }}"
      - condition: template
        value_template: "{{ krok.co == 'mlci' or (krok.co == 'pust' and teraz.bezi and not teraz.tecie) }}"
      [[ napis("krok.veta") | trim | indent(6) ]]

  - id: redimo_domov_zavlaha_plan
    alias: "Závlaha: začni v nastavený čas"
    description: "V zvolený deň a čas rozhodne, či polievať. Zmeškaný začiatok dobehne do dvoch hodín."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time
        at: input_datetime.redimo_domov_zavlaha_cas
      - trigger: homeassistant
        id: start
        event: start
    variables:
      # Prázdny termín znamená, že teraz sa začínať nemá.
      termin: >-
        [[ rozvrh() | trim | indent(8) ]]
        {%- if r.cas and now().weekday() in r.dni and today_at(r.cas) <= now() <= today_at(r.cas) + timedelta(hours=2) -%}
        {{ now().strftime('%Y-%m-%d') ~ ' ' ~ r.cas[:5] }}
        {%- endif -%}
    conditions:
      - "{{ termin != '' and not is_state('input_text.redimo_domov_zavlaha_plan_hotovy', termin) }}"
    actions:
[% if cidla %]
      # Po štarte sa počasie a snímače ozvú až po chvíli. Bez nich by polievala aj po daždi.
      - if: "{{ trigger.id == 'start' }}"
        then:
          - wait_template: >-
              {{ [[ cidla | y ]] | map('states') | select('in', ['unknown', 'unavailable']) | list | length == 0 }}
            timeout: 120
            continue_on_timeout: true
[% endif %]
      # Keď sa už polieva, termín je tým vybavený.
      - if: "{{ states('input_text.redimo_domov_zavlaha_fronta') in ['', 'unknown', 'unavailable'] }}"
        then:
          - action: script.redimo_domov_zavlaha_rozhodni
            continue_on_error: true
            response_variable: dovod
          - variables:
              kod: "{{ (dovod | default({}, true)).get('kod', '') }}"
              hodnota: "{{ (dovod | default({}, true)).get('hodnota', '') }}"
              zaznam: "{{ now().strftime('%Y-%m-%d') ~ '|' ~ kod ~ '|' ~ hodnota }}"
          - if: "{{ kod == '' }}"
            then:
              [[ napln() | trim | indent(14) ]]
            else:
              [[ zapis("vysledok", "zaznam") | trim | indent(14) ]]
          # Poruchu a zatvorený hlavný ventil musí vyriešiť človek, preto sa o nich dozvie hneď.
          - if: "{{ kod in ['porucha', 'hlavny'] }}"
            then:
              - variables:
                  veta: >-
                    [[ stav() | trim | indent(20) ]]
                    [[ veta_kodu() | trim | indent(20) ]]
              [[ napis("veta") | trim | indent(14) ]]
      [[ zapis("plan_hotovy", "termin") | trim | indent(6) ]]

  - id: redimo_domov_zavlaha_rucne
    alias: "Závlaha: vodu pustil človek"
    description: "Aj vode pustenej rukou dá strop jednej hodiny. V zime pripomenie zimný režim."
    initial_state: true
    mode: queued
    max: 20
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ entity | y ]]
        from: ["closed", "off", "closing"]
        to: ["open", "opening", "on"]
    variables:
      okruh: "{{ trigger.entity_id }}"
      n: >-
        {{ [[ entity | y ]].index(trigger.entity_id) + 1 }}
    conditions:
      # Keď vodu púšťa závlaha, časovač už beží.
      - "{{ not is_state('timer.redimo_domov_zavlaha_okruh_' ~ n, 'active') }}"
      # Kým dom okruh zatvára, „otvorený“ je len oneskorené hlásenie ventilu.
      - "{{ not is_state('script.redimo_domov_zavlaha_zatvor_okruh_' ~ n, 'on') }}"
    actions:
      - condition: template
        value_template: "{{ states(okruh) not in ['closed', 'off', 'unavailable', 'unknown'] }}"
      # Po štarte môže ventil až teraz ohlásiť vodu, ktorá tečie od predtým. Bez povelu z aplikácie to nie je človek.
      - if: >-
          {{ (trigger.to_state.context | default({}, true)).user_id | default(none, true) is none
             and [[ po_starte() | indent(13) ]] }}
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: "script.redimo_domov_zavlaha_zatvor_okruh_{{ n }}"
          - stop: "Voda tiekla od predtým."
      - action: timer.start
        continue_on_error: true
        target:
          entity_id: "timer.redimo_domov_zavlaha_okruh_{{ n }}"
        data:
          duration:
            minutes: 60
      - action: input_boolean.turn_on
        continue_on_error: true
        target:
          entity_id: "input_boolean.redimo_domov_zavlaha_okruh_{{ n }}_bezi"
      - condition: template
        value_template: "{{ is_state('input_boolean.redimo_domov_zavlaha_zima', 'on') }}"
      # Dvakrát po sebe vodu proti vôli človeka nezatvorí.
      - variables:
          zatvorit: "{{ not is_state('input_boolean.redimo_domov_zavlaha_zima_zavrela', 'on') }}"
          sprava: >-
            Je zapnutý zimný režim závlahy
            {{- ', vodu zatváram. Keď ju [[ pustis ]] znova, nechám ju tiecť najviac hodinu.' if zatvorit
                else '. Vodu nechávam tiecť, najviac hodinu.' }}
      - if: "{{ zatvorit }}"
        then:
          - action: script.turn_on
            continue_on_error: true
            target:
              entity_id: "script.redimo_domov_zavlaha_zatvor_okruh_{{ n }}"
          - action: input_boolean.turn_on
            target:
              entity_id: input_boolean.redimo_domov_zavlaha_zima_zavrela
        else:
          - action: input_boolean.turn_off
            target:
              entity_id: input_boolean.redimo_domov_zavlaha_zima_zavrela
      [[ povedz_domu("sprava", false) | trim | indent(6) ]]

  - id: redimo_domov_zavlaha_zatvorene
    alias: "Závlaha: okruh sa zatvoril"
    description: "Uvoľní okruh, ktorý dom zatvoril, aby mohol ísť ďalší."
    initial_state: true
    mode: queued
    max: 20
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: [[ entity | y ]]
        to: ["closed", "off"]
        for:
          seconds: 5
    actions:
      # S bežiacim časovačom môže byť „zatvorený“ len starý stav, ktorý ventil ohlásil pri otváraní. Keby okruh o časovač prišiel,
      # dom by ho mal za pustený rukou a tiekol by hodinu. Keď ho naozaj zatvoril človek, uvoľní ho o dve minúty strážca.
[% for o in okruhy %]
      - if: >-
          {{ trigger.entity_id == '[[ o.entita ]]' and [[ zatvoreny(o.entita) ]]
             and not is_state('timer.redimo_domov_zavlaha_okruh_[[ o.n ]]', 'active') }}
        then:
          [[ uvolni(o.n) | trim | indent(10) ]]
[% endfor %]

  - id: redimo_domov_zavlaha_strazca
    alias: "Závlaha: stráž, aby voda netiekla"
    description: "Zatvorí okruh, ktorý tečie bez povolenia. Kontroluje po štarte, po uplynutí času, na povel a každú minútu."
    initial_state: true
    mode: queued
    max: 10
    max_exceeded: silent
    triggers:
[% for o in okruhy %]
      - trigger: event
        event_type: timer.finished
        event_data:
          entity_id: timer.redimo_domov_zavlaha_okruh_[[ o.n ]]
[% endfor %]
      - trigger: event
        id: zastav
        event_type: redimo_domov_zavlaha_zastav
      - trigger: homeassistant
        event: start
      - trigger: state
        entity_id: [[ entity | y ]]
        from: ["unavailable", "unknown"]
        to: ["open", "opening", "on"]
      - trigger: time_pattern
        id: minuta
        minutes: "/1"
    variables:
      # Okruh v poruche skúša pri minútovej kontrole zatvoriť len každých desať minút, aby ventil nepreťažila. Kým o nej človek
      # nevie, skúša to hneď, ako sa predošlý pokus skončí.
      kroky: >-
        [[ stav() | trim | indent(8) ]]
        {%- set skusit = trigger.id != 'minuta' or now().minute % 10 == 0 -%}
        {%- set zastav = trigger.id == 'zastav' -%}
        {%- set po_starte = [[ po_starte() | indent(8) ]] -%}
        {%- set k = namespace(zatvor=[], uvolni=[]) -%}
        {%- for e in [[ entity | y ]] -%}
        {%- set n, p = loop.index, 'redimo_domov_zavlaha_okruh_' ~ loop.index -%}
        {%- set bezi = states['input_boolean.' ~ p ~ '_bezi'] -%}
        {%- set okruh = states[e] if states[e] is not none else bezi -%}
        {%- set dlho = (now() - okruh.last_changed).total_seconds() -%}
        {%- set smie = is_state('timer.' ~ p, 'active') -%}
        {%- set tecie_zle = n in z.tecu and (zastav or po_starte or n in z.bezia or dlho > 120) -%}
        {%- set mlci_dlho = n in z.mlci and n in z.bezia and dlho > 180 -%}
        {%- set treba = zastav and n in z.bezia or not smie and (tecie_zle or mlci_dlho) or zastav and n in z.tecu -%}
        {%- if treba and (skusit or n not in z.poruchy or is_state('input_boolean.' ~ p ~ '_ohlasena', 'off')) -%}
        {%- set k.zatvor = k.zatvor + [n] -%}
        {#- Zatvoril ho človek, zatvoril sa sám alebo to ostalo zapísané spred reštartu. -#}
        {%- elif n not in z.tecu + z.mlci and n in z.bezia + z.poruchy
            and ((po_starte and not smie) or (dlho > 120 and (now() - bezi.last_changed).total_seconds() > 120)) -%}
        {%- set k.uvolni = k.uvolni + [n] -%}
        {%- endif -%}
        {%- endfor -%}
        {{ {'zatvor': k.zatvor, 'uvolni': k.uvolni} }}
    conditions:
      - "{{ (kroky.zatvor + kroky.uvolni) | length > 0 }}"
    actions:
      # Zatváranie, ktoré už beží, preruší len povel človeka. Inak by sa nikdy nedostalo k hlavnému ventilu a k hláseniu.
[% for o in okruhy %]
      - if: >-
          {{ [[ o.n ]] in kroky.zatvor
             and (trigger.id == 'zastav' or not is_state('script.redimo_domov_zavlaha_zatvor_okruh_[[ o.n ]]', 'on')) }}
        then:
          [[ spusti("zatvor_okruh_" ~ o.n) | trim | indent(10) ]]
      - if: "{{ [[ o.n ]] in kroky.uvolni }}"
        then:
          [[ uvolni(o.n) | trim | indent(10) ]]
[% endfor %]

  - id: redimo_domov_zavlaha_vypnutie
    alias: "Závlaha: zatvor pred vypnutím"
    description: "Kým Home Assistant nebeží, vodu nemá kto strážiť. Preto okruhy zatvorí skôr, než sa vypne alebo reštartuje."
    initial_state: true
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: homeassistant
        event: shutdown
    actions:
      - action: timer.start
        continue_on_error: true
        target:
          entity_id: timer.redimo_domov_zavlaha_vypina_sa
      # Aj okruh, ktorý sa práve otvára a ešte hlási, že je zatvorený.
[% for o in okruhy %]
      - if: "{{ [[ tecie(o.entita) ]] or is_state('input_boolean.redimo_domov_zavlaha_okruh_[[ o.n ]]_bezi', 'on') }}"
        then:
          [[ spusti("povel_okruh_" ~ o.n) | trim | indent(10) ]]
[% endfor %]
      # Home Assistant na túto automatizáciu čaká najviac dvadsať sekúnd, potom rozrobené povely zruší.
      - delay: 1
      - wait_template: >-
          {{ [[ entity | y ]] | map('states') | reject('in', ['closed', 'off', 'unavailable', 'unknown']) | list | length == 0 }}
        timeout: 15
        continue_on_timeout: true

[% if vie_dazd %]
  - id: redimo_domov_zavlaha_dazd
    alias: "Závlaha: zapamätaj si dážď"
    description: "Keď prší aspoň desať minút, zapíše si čas posledného dažďa."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time_pattern
        minutes: "/10"
    conditions:
      - >-
        {%- set d = namespace(prsi=false) -%}
        {%- for e in [[ dazd | y ]] if is_state(e, 'on') and (now() - states[e].last_changed).total_seconds() >= 600 -%}
        {%- set d.prsi = true -%}
        {%- endfor -%}
[% if pocasie %]
        {%- set w = states['[[ pocasie ]]'] -%}
        {%- if w is not none and w.state in ['rainy', 'pouring', 'lightning-rainy']
            and (now() - w.last_changed).total_seconds() >= 600 and (now() - w.last_reported).total_seconds() < 10800 -%}
        {%- set d.prsi = true -%}
        {%- endif -%}
[% endif %]
        {{ d.prsi }}
    actions:
      - variables:
          teraz: "{{ now().isoformat() }}"
      [[ zapis("prsalo", "teraz") | trim | indent(6) ]]

[% endif %]
  - id: redimo_domov_zavlaha_zima_datum
    alias: "Závlaha: začiatok zimy"
    description: "V nastavený deň raz za rok zapne zimný režim. Kto ho potom vypne, tomu ho do ďalšej zimy nezapne."
    mode: single
    max_exceeded: silent
    triggers:
      - trigger: time
        at: "00:00:00"
      - trigger: homeassistant
        event: start
      - trigger: state
        entity_id:
          - input_number.redimo_domov_zavlaha_zima_den
          - input_number.redimo_domov_zavlaha_zima_mesiac
        # Deň a mesiac sa menia po jednom. Minúta stačí, aby sa nerátalo s napoly zmeneným dátumom.
        for:
          minutes: 1
    variables:
      zima: >-
        [[ rozvrh() | trim | indent(8) ]]
        {%- set dnes = now().strftime('%Y-%m-%d') -%}
        {%- set stara = states('input_text.redimo_domov_zavlaha_zima_spracovana') -%}
        {%- set nova = r.zima_bola != '' and (stara < r.zima_bola or stara is not match('^[0-9]{4}-')) -%}
        {%- set sekundy = as_timestamp(dnes ~ 'T00:00:00', 0) - as_timestamp(r.zima_bola ~ 'T00:00:00', 0) -%}
        {{ {'hranica': r.zima_bola if nova else '', 'zapnut': nova and (sekundy / 86400) | round(0) <= 150} }}
    conditions:
      - "{{ zima.hranica != '' }}"
    actions:
      - if: "{{ zima.zapnut }}"
        then:
          - action: input_boolean.turn_on
            target:
              entity_id: input_boolean.redimo_domov_zavlaha_zima
      [[ zapis("zima_spracovana", "zima.hranica") | trim | indent(6) ]]

  - id: redimo_domov_zavlaha_zima_zmena
    alias: "Závlaha: zmena zimného režimu"
    description: "Po zapnutí zimného režimu zastaví závlahu. Po vypnutí zabudne, že v zime zatvorila vodu pustenú rukou."
    mode: queued
    max_exceeded: silent
    triggers:
      - trigger: state
        entity_id: input_boolean.redimo_domov_zavlaha_zima
        from: ["off", "on"]
        to: ["off", "on"]
    actions:
      - if: "{{ trigger.to_state.state == 'on' }}"
        then:
          [[ spusti("zastav") | trim | indent(10) ]]
        else:
          - action: input_boolean.turn_off
            continue_on_error: true
            target:
              entity_id: input_boolean.redimo_domov_zavlaha_zima_zavrela

intent_script:
  # Na „polej záhradu“ odpovedá integrácia redimo_domov, lebo pustenie vody potvrdzuje človek. Zastaviť ju smie hlas vždy.
  RedimoDomovZavlahaZastav:
    action:
      - action: script.redimo_domov_zavlaha_zastav
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: >-
        {{ action_response.text if action_response
           else 'Zastavenie závlahy nemám potvrdené. [[ skontroluj ]], či voda netečie.' }}
  RedimoDomovZavlahaKedy:
    action:
      - action: script.redimo_domov_zavlaha_kedy
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.text if action_response else 'Neviem zistiť, kedy sa bude polievať.' }}"
  RedimoDomovZavlahaPreco:
    action:
      - action: script.redimo_domov_zavlaha_preco
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.text if action_response else 'Neviem zistiť, ako dopadlo dnešné polievanie.' }}"
  RedimoDomovZavlahaZimaZapni:
    action:
      - action: script.redimo_domov_zavlaha_zima_zapni
        response_variable: vysledok
      - stop: "Hotovo."
        response_variable: vysledok
    speech:
      text: "{{ action_response.text if action_response else 'Zimný režim závlahy sa mi nepodarilo zapnúť.' }}"
