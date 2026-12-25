# Centrála siete

Centrála je obyčajný uzol [siete domácností](SIET.md) s ďalšou úlohou: vydáva preukazy, denne uzatvára denník a zapisuje rozhodnutia ľudí.
Beží na vlastnom stroji, nikdy nie v domácnosti ani na stroji s Redimo ID. Do vydania nepatrí, v repozitári je, aby ju mohol
prevziať nástupca. Keď vypadne, domy pracujú ďalej a po dni uzatvára denník rada, ak už vznikla. **V prevádzke zatiaľ nie je.**
V laboratóriu bežala 25. 12. 2026 podľa tohto návodu na čistom Debiane 13 s dvoma relé a domami, aj s výpadkom a návratom.

## Čo smie a čo nikdy
- **Smie:** vydať, obnoviť a zrušiť preukaz; prijať alebo vrátiť príspevok; oznámiť, zastaviť a pustiť hlavné vydanie; zmazať jeden text;
  na žiadosť majiteľa zmazať celý uzol, najviac 200 denne; stiahnuť vetvu; rozhodnúť o námietke; uznať alebo odobrať uzlu
  spôsobilosť do rady; určiť ciele obdobia; podpísať zoznam relé; potvrdiť alebo zrušiť, čo v jej tichu rozhodla rada.
- **Nikdy:** nepozná meno, účet ani e-mail, kód uzla k účtu priradí len Redimo ID. Adresu volajúceho nezapíše. Uzlu nezmení kľúč bez
  jeho podpisu, v dome nič nezapne ani neprečíta. Nehlasuje a hlasy nemaže. Cudzí text vydá portálu len ako údaj.
- Po každom spustení nepodpíše nič (`nedobehol`), kým tri iné uzly a väčšina rady nepotvrdia, kde sieť je. Kód `dvojnik` znamená, že
  s tými istými kľúčmi beží ešte jedna.

## Z čoho sa skladá
| Služba | Používateľ | Vidí |
|---|---|---|
| `redimo-centrala-podpis` | `redimo-centrala-podpis` | kľúče; nemá sieť a podpisuje len pre `redimo-centrala` |
| `redimo-centrala-uzly` | `redimo-centrala-uzly` | internet, databázu siete a sieťový kľúč; pracovný kľúč nie |
| `redimo-centrala-portal` | `redimo-centrala` | vnútornú adresu, na nej len toho, kto má kľúč k `portal.crt` |
| `redimo-centrala-kolo` | `redimo-centrala` | nemá sieť; každých desať minút uzávierka, tep a kontrola úsekov, raz za obdobie ciele |

Príkazy pre človeka: `sudo -u redimo-centrala python3 -I /opt/redimo-centrala/jadro/siet/sluzba_centrala.py stav`, úplný zoznam vypíše
program bez parametra.

## Spustenie
1. Debian 13, balíky `mariadb-server python3-cryptography python3-pymysql python3-venv git`, traja používatelia z tabuľky (`useradd --system
   --no-create-home --shell /usr/sbin/nologin …`). Klon repozitára na poslednom vydaní patrí používateľovi root v `/opt/redimo-centrala`.
   Knižnica iroh: `python3 -m venv --system-site-packages /opt/redimo-centrala-iroh` a v ňom
   `pip install --no-deps --require-hashes -r /opt/redimo-centrala/instalacia/mozog/iroh.lock`.
2. `mariadb < /opt/redimo-centrala/instalacia/centrala/databaza.sql`
3. **Kľúče** (`nastroje/centrala_kluce.py`). Hlavný vznikne na počítači, ktorý nikdy nebude v sieti: `hlavny`. Na stroji centrály vytvorí
   `ziadost /run/redimo-centrala-kluce` ostatné. Súbor `ziadost.json` a jeho odtlačok z obrazovky preneste k hlavnému kľúču,
   `poverenie … --seria 1 --od 0` ho podpíše. Potom na stroji centrály `siet PRIECINOK POVERENIE HLAVNY RELE VYSTUP` spraví súbor
   `siet.json`: jeden patrí do `/etc/redimo-centrala/`, druhý do vydania ako `instalacia/siet.json`. `HLAVNY` je verejný hlavný kľúč. Opíšte
   ho z obrazovky, na ktorej vznikol, nie zo súboru: poverenie od iného kľúča by z cudzieho stroja urobilo centrálu všetkých domov, preto
   ho program odmietne. `RELE` je súbor JSON s adresou centrály v poli
   `centrala` a zoznamom relé v poli `rele`. Treba v ňom aspoň dve a nie všetky od Redima, preto si ich pripravte vopred (kapitola Relé).
   **Odporúčame hlavný kľúč chrániť heslom a držať mimo každej siete:** kto ho má, je pre domy centrálou. Kto všetky tajomstvá drží
   v trezore, môže doň hlavný kľúč poslať rúrou, `hlavny - … | trezor`, a pri poverení naspäť, `trezor | poverenie - …`. Chráni ho heslo
   z `--heslo KDE` (súbor alebo rúra, nikdy argument), bez neho len s výslovným `--bez-hesla`. Vznikne aj použije sa v priestore bez siete
   (`unshare -n`). Na obrazovku ani do súboru ho program neposiela, výstup musí byť skutočná rúra.
4. Kľúče `pracovny`, `podpisovy`, `sietovy` a kľúče certifikátov `uzly.key` a `vnutorny.key` uložte do trezora. Po každom štarte ich
   prinesie do `/run/redimo-centrala-kluce` (root, práva 600). Jednotka `redimo-centrala-kluce` počká, kým sú všetky celé a patria k certifikátom
   aj k sieti, až potom pustí ostatné služby. Kľúč `obnovovaci` uložte k hlavnému a zo stroja ho zmažte (`zasifruj` a `odsifruj`).
5. `/etc/redimo-centrala/nastavenie.json` a vedľa neho certifikáty `uzly.crt` (verejný), `vnutorny.crt` a `portal.crt` (klient portálu):
   `{"siet": "/etc/redimo-centrala/siet.json", "uzly": {"port": 443}, "portal": {"adresa": "<vnútorná adresa>", "port": 8443}}`
   Keď pred centrálou stojí vstupný server, platí kapitola Za prostredníkom. Číslo posledného vydania berie centrála zo súboru `VERZIA` v klone.
   Kým klon nie je na vydaní, doplňte ho ako `"verzia"`, inak neposiela `tep`.
   Patrí sem aj `hlavna.bundle` z posledného vydania, bez neho sa každé kolo skončí chybou. Po obnove certifikátu treba
   `redimo-centrala-uzly` reštartovať.
6. Firewall: z internetu len TCP 443, z vnútornej siete len port portálu z jeho stroja, von HTTPS a DNS.
7. Jednotky z `instalacia/centrala/` (okrem relé) do `/etc/systemd/system/` a zapnúť. Potom raz `zaloz`.
8. Po každom vydaní posuňte klon, zopakujte body 2 a 7 bez `zaloz` (pribudnúť môže tabuľka aj jednotka) a služby reštartujte. Do
   `/etc/redimo-centrala/` skopírujte `hlavna.bundle` z vydania (podľa neho sa kontrolujú balíky riešení) a sieti ho oznámte príkazom
   `vydanie <priečinok vydania>`. Zastaví ho `zastav`, ďalej ho pustí `pust`. Kým `hlavna.bundle` chýba, uzávierka vyjde, ale beh `kolo`
   skončí chybou, lebo nemá podľa čoho skontrolovať riešenia.

Po každom štarte centrála čaká, kým jej domy potvrdia, kde jej denník končí. Ozývajú sa po desiatich minútach, preto smie `stav` do dvadsiatich
minút hovoriť, že nevedie, a preukaz dovtedy nevydá. V prázdnej sieti stačí minúta.

Do laboratória stačí `centrala_kluce.py skusobne`. Ostré vydanie s týmito kľúčmi sa nezostaví a dom, ktorý nie je na skúšobnom
počítači, ich odmietne.

## Záloha a obnova
Denne `mariadb-dump --single-transaction --databases kardea centrala`, zašifrovať a po 30 dňoch zmazať, inak by v nej ostalo, čo už domy
zmazali. **`/var/lib/redimo-centrala-podpis` sa nezálohuje.** Kľúče sú v trezore, hlavný a obnovovací mimo stroja.

Obnova: zastavte služby, obnovte databázu, zmažte obsah `/var/lib/redimo-centrala-podpis` a služby spustite. Čo v zálohe chýba, prinesú domy
samy, dovtedy centrála nič nepodpíše. Čo ešte treba, povie `stav`. Keď sú domy len dva a niektorý mlčí, môže zaň zaručiť človek: `potvrd-stav`.
Bez zálohy stačí prázdna databáza, nikdy však `zaloz`: to by začalo druhú sieť.

## Záložná centrála
- **Príprava:** na inom mieste rovnaký postup, `siet.json` je z vydania. Z kroku 3 stačí `ziadost`, hlavná z nej príkazom
  `preukaz ziadost.json` vypíše preukaz. Cestu k nemu dajte do nastavenia záložnej (`"preukaz": "…"`) a jeho kód do nastavenia hlavnej
  (`"zalozne": ["…"]`). Odvtedy záložná drží kópiu a nič nepodpisuje. Do dvoch rokov prevzatie raz vyskúšajte tam aj späť: uzol, ktorý sieť
  nikdy neviedol ani nič nezapísal, by z nej ako nečinný zmizol.
- **Prevzatie len na príkaz povereného človeka:** `stav` ukáže číslo poslednej uzávierky, hlavný kľúč podpíše `poverenie … --uzol KOD --od`
  o jedno vyššie, `--seria` tiež o jedno vyššia než posledná, a záložná ho dostane príkazom `prevezmi`. Doterajšia hlavná stíchne hneď,
  ako sa o ňom dozvie. Späť sa vedenie vracia rovnako, ďalším poverením.
- **Ukradnutý pracovný kľúč:** `ziadost <nový priečinok> --uzol KOD`, poverenie so `--zneuzity`, nový kľúč `pracovny` do trezora aj do
  `/run/redimo-centrala-kluce`, reštart `redimo-centrala-podpis`, `prevezmi` a po uzávierke `vydaj-znova N`,
  kde N je posledná uzávierka spred krádeže. Preukazy vydané neskôr posúdi človek.
- Po prevzatí aj po výmene relé dajte do ďalšieho vydania nový `siet.json`, spraví ho príkaz `rele`.

## Relé
Prepojovací server prepošle zašifrované spojenie dvoch domov, obsah nevidí. Knižnica domov verí len certifikátom verejných autorít a mená
prekladá iba cez DNS, súbor `/etc/hosts` nečíta: relé s vlastnou autoritou by nenašli ani v laboratóriu. Treba aspoň dva od nezávislých
prevádzkovateľov v EÚ alebo EHP so zmluvou, každý na vlastnom stroji a na inej linke: overený program `iroh-relay` 1.7.0 v
`/opt/redimo-rele`, `rele.toml` a `redimo-rele.service`. Jednotka pred štartom overí odtlačok programu a nezapisuje nič. Server sa mení na
dve vydania: v prvom príkaz `rele` nový pridá, až v ďalšom starý uberie. Naraz to program odmietne, domy na starom a novom vydaní by sa
nestretli. Miesto relé, ktoré ešte nikto neprevádzkuje, smie v zozname držať meno s koncovkou `.invalid`: domy sa oň nepokúšajú, kým však
nie je skutočné, pri výpadku prvého sa domy navzájom nenájdu.

Jeden dom na ňom drží stále jedno spojenie a každú minútu urobí tri krátke, spolu asi 25 MB denne. Tisíc domov je teda stále 2,5 Mbit/s.
Certifikát s kľúčom ECDSA prenos zmenší. Samotný program má pri pár domoch 2 MB pamäte.

## Za prostredníkom
Centrála aj relé môžu stáť za vstupným serverom, ktorý už port 443 má. V domácom ani firemnom smerovači tak netreba otvoriť ďalší port.
Vzor pre nginx je `instalacia/centrala/vstup-nginx.conf`.

| Kam | Z internetu | Od vstupu dnu |
|---|---|---|
| centrála | TCP 443, len `POST /siet/v1/vymena`, najviac 256 KiB | HTTPS na jej port |
| relé | TCP 443, WebSocket na `/relay` (HTTP/1.1), `/ping`; TCP 80 len `/generate_204` | HTTP na port 8080 |

- **Centrála hovorí TLS aj so vstupným serverom.** Obsah odpovedí nepodpisuje, preto ho po vnútornej sieti chráni len ono. Stačí vlastný
  certifikát: vstup verí práve jemu (`proxy_ssl_trusted_certificate`) a z internetu ho nikto nevidí. Do nastavenia patrí adresa vstupu,
  `"uzly": {"port": 443, "prostrednik": "192.0.2.5"}`: strop spojení na jednu adresu potom drží vstup, adresy domov centrála nedostane
  a kto príde odinakiaľ, nedostane ani bajt.
- **Relé vlastné TLS nemá:** z `rele.toml` vynechajte časť `[tls]` a `http_bind_addr` nastavte na vnútornú adresu a port 8080. V `relay_urls` nechajte
  verejnú adresu, inak sa naň domy neprihlásia: podpis pri prihlásení je viazaný práve na ňu, aby sa ním cudzie relé nevydávalo za dom. Obsah spojení je
  šifrovaný od domu k domu, po vnútornej sieti ide len to, čo relé vidí aj tak. Certifikát vstupu musí byť z verejnej autority: domy veria na
  relé len im, vlastnú pridať nejde.
- Stropy vo vzore sú zámerne vyššie než bežné: dom posiela pri prvom stiahnutí siete stovky správ za sebou a za jednou adresou operátora
  môže byť domov viac. Odmietnutá požiadavka výmenu preruší a dom ide hodinu inou cestou.
- **Bez UDP** sa stratí len zisťovanie verejnej adresy domu (QUIC, port 7842), teda priame spojenie medzi domami. Predvolene je vypnuté aj
  tak a celé spojenie ide cez relé na TCP 443.
- Vstup, centrála a relé na jednej linke padnú spolu. Preto má zoznam vždy aj relé inde.

## Keď centrála stíchne natrvalo
Denník uzatvára rada a sieť ide ďalej. Po roku ticha hlavnej aj záložnej smie zvoliť nástupcu spomedzi oporných uzlov. Ten spustí tento
program s vlastnými kľúčmi, nepoužíva meno Redima a od Redimo ID neprevezme, komu ktorý kód patrí. Keď sa Redimo vráti s hlavným
kľúčom, vedie znova ono. Domy nástupcu uznajú z podpísanej uzávierky rady, ktorá ho zvolila. Kto má prednosť, keď sa pôvodná centrála vráti,
určuje [SIET.md](SIET.md), kapitola Kto rozhoduje: bez nového poverenia hlavným kľúčom len drží kópiu. Vtedy podpíšte `poverenie` na ďalšie číslo
a zadajte `prevezmi`. **Zatiaľ chýba** príkaz, ktorým by sa dom ako nástupca ponúkol.
