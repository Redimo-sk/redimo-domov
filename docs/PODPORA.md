# Podpora: strana Redima v kanáli

Program `podpora/podpora.py` preberá správy domácností, otázky dáva agentovi a schválené odpovede odosiela. Beží v Redime
na vlastnom stroji, nie na stroji s Redimo ID. Do vydania ani do domácnosti nepatrí, v repozitári je, aby ho mohol prevziať
nástupca. Správy a čísla opisuje [KANAL-PROTOKOL.md](KANAL-PROTOKOL.md), platia rovnako pre obe strany.
**Na vlastnom stroji beží, do Redimo ID sa prihlási a celú cestu otázky prešiel so skúšobným. Skutočnú otázku ešte nedostal.**
Čo k nej chýba, je v kapitole Čo treba pred prvou otázkou.

## Kto čo smie
| Kto | Čo robí | Príkazy |
|---|---|---|
| služba | overí podpis a tvar, uloží, skopíruje na druhý stroj, potvrdí; odošle schválené | `sluzba` |
| agent | dostane otázku ako údaj v pevnom obale a vráti návrh; kľúče ani kód domácnosti nevidí | `dalsia`, `navrh` |
| človek | rozhodne o každej odpovedi (nasledujúca kapitola) | `uprav`, `otazky`, `ukaz`, `schval`, `vrat`, `vybav` |

- **Čo smie odísť samo, určuje jediný súbor `podpora/pravidla.json`.** Predvolene len potvrdenie prijatia: potvrdenka
  a skúška spojenia, bez textu. Osobitnú správu „prijali sme“ neposielame, hlas v dome by ju ohlásil ako odpoveď.
- Riadok s osobným údajom alebo tajomstvom sa z prijatej správy neuloží. Odpoveď s takým údajom program odmietne.
- Jednu odpoveď smie agent dať viacerým otázkam s rovnakým modulom a kódom chyby. Každá domácnosť dostane vlastnú správu
  s vlastným podpisom a citovať otázku v nej nejde. Človek schvaľuje znenie raz.
- Oznam o vydaní: `oznam <vydania.json> <verzia>` a `schval`. Domácnosť ho dostane raz, aj keď príkaz zopakujete.
- `stav` ukáže všetko naraz. Kód 0 = v poriadku, 1 = porucha, 3 = čaká sa na človeka. Úplný zoznam príkazov dá `--help`.
- Súbor `/etc/redimo-podpora/STOP` zastaví prijímanie aj odosielanie. Výmazy sa čítajú ďalej.

## Práca človeka
Stačí jeden príkaz v termináli stroja podpory:

```
sudo redimo-podpora uprav
```
V editore ukáže otázku a pod ňou návrh agenta alebo prázdne miesto na odpoveď. Po uložení (v editore nano Ctrl+O, Enter, Ctrl+X)
vypíše presné znenie a opýta sa, či má odísť. Bez napísaného „áno“ neodíde nič a znenie počká ako návrh.

| Príkaz | Čo spraví |
|---|---|
| `uprav` | to, čo je opísané vyššie, s prvou otázkou zo zoznamu; inú určí jej id alebo odtlačok návrhu |
| `otazky` | otvorené otázky: ktorá čaká na človeka, ktorá na agenta a odtlačok jej návrhu |
| `ukaz <odtlačok alebo id>` | celý rozhovor a presné znenie návrhu |
| `schval <odtlačok>` | ukáže znenie, opýta sa a až potom ho dá na odoslanie |
| `vrat <odtlačok> <dôvod>` | návrh odmietne a agent pripraví iný |
| `vybav <id>` | uzavrie otázku bez odpovede, napríklad poďakovanie |

Doplnená alebo zmazaná otázka starý návrh zruší. Či domácnosť odpoveď prečítala, sa podpora nedozvie, otázku má za vybavenú, keď
odpoveď so stavom `vyriesene` alebo `treba_viac` prijalo Redimo ID.

### Ako sa človek dozvie, že otázka čaká
Program sám nikomu nepíše. Služba každú pol minútu zapíše `/run/redimo-podpora-stav/stav.json` a prečíta ho iný program, napríklad
dohľad správcu:

```json
{"cas": "2027-01-20T08:16:05Z", "kod": 3, "otazky_pre_cloveka": 1, "najstarsia_od": "2027-01-20T08:15:31Z",
 "navrhy_na_schvalenie": 0, "domacnosti_cakaju_na_suhlas": 0, "poruchy": []}
```

| Pole | Význam |
|---|---|
| `cas` | kedy vznikol; keď je starší než 5 minút alebo súbor chýba, služba nebeží |
| `kod` | 0 = v poriadku, 1 = porucha, 3 = čaká sa na človeka; rovnaký vráti príkaz `stav` |
| `otazky_pre_cloveka`, `najstarsia_od` | koľko otázok čaká na človeka a odkedy tá najstaršia |
| `navrhy_na_schvalenie` | odpovede a oznamy, ktoré čakajú na schválenie |
| `domacnosti_cakaju_na_suhlas` | zaregistrované domácnosti, ktorým človek v portáli ešte nepotvrdil súhlas; kód to nemení |
| `poruchy` | vety pre človeka |

Dohľad ho má čítať aspoň každých 5 minút a poslať človeku správu, keď niečo čaká, pribudla porucha alebo je súbor starý. Text
otázky ani kód domácnosti v ňom nie sú, smie teda ísť aj na telefón. Kým sa agent na otázky aspoň raz za hodinu nespýta, čaká na
človeka každá otvorená otázka.

## Výmaz a uchovávanie
Čo majiteľ zmaže v portáli, zmizne do hodiny aj tu a v kópii, spolu s odpoveďou naň. Program sa na to pýta sám:
`GET /erasures?since=ČAS` vráti `{"erasures": [{"project", "id"}], "next": ČAS, "more": áno alebo nie}`. Kým program výmazy po spustení
neprečíta, nič neodošle ani neukáže. Ostatné texty zmaže po 40 dňoch (protokol žiada aspoň 35), otvorené otázky až po
vybavení. Čas, číslo a odtlačok ostanú. V zálohách celého stroja je text do konca ich lehoty.

## Obnova
Každá domácnosť má vlastný súbor SQLite v `/var/lib/redimo-podpora/domy/`. **Čo ešte nie je v overenej kópii na druhom
stroji, sa nepotvrdí ani neodošle,** po obnove z nej preto nič nechýba a nič neodíde dvakrát. Raz za hodinu sa skopíruje
všetko, aj rozpracované návrhy. Staršie kópie sa nedržia, ostal by v nich zmazaný text.
- **Obnovené Redimo ID:** obe strany sa zosúladia samy. Program si aj bez novej správy raz za deň overí, či Redimo ID
  má to, čo každej domácnosti poslal naposledy. Len keď odpoveď čaká na otázku domácnosti, ktorá sa neozvala, povie to po
  hodine `stav`; ak sa už neozve, odpoveď vynechá príkaz `preskoc`.
- **Stratený súbor:** kým chýba a kópia existuje, program ho nezaloží nanovo, aby ju neprepísal. Zastavte službu, skopírujte obsah
  `/mnt/redimo-podpora-kopia` do `/var/lib/redimo-podpora` (vlastník `redimo-podpora`, práva 700) a spustite ju.
- **Stratený stroj:** nový nainštalujte najprv bez disku s kópiou, služba sa vtedy nespustí. Potom disk pripojte, obsah
  `/var/lib/redimo-podpora` nahraďte kópiou, oboje dajte účtu `redimo-podpora` (`chown -R`) a inštaláciu zopakujte. Kľúče na
  disku ani v kópii neboli, správca ich prinesie aj na nový stroj. Naraz smie bežať len jedna podpora.
- **Stroj ovládol niekto cudzí:** v Redimo ID zneplatnite oba kľúče, aktivujte náhradný podpisový, zaregistrujte nový prihlasovací
  a prineste ich na nový stroj.
- **Staršia záloha než kópia:** program to spozná. Neodoslané odpovede vráti človeku, lebo iná už mohla odísť, a `stav`
  vymenuje čísla správ, ktorých obsah treba pozrieť v portáli. Ak je zo staršej zálohy aj Redimo ID, jeho správca musí
  posunúť číslovanie.
- **Bez druhého stroja:** kým nie je, správca to vedome povie pri inštalácii voľbou `--bez-kopie`. Správa sa potom potvrdí,
  len čo je uložená tu. Po strate stroja sa vráti iba to, čo je v jeho vlastnej zálohe, a platí predošlý bod. `stav` to stále
  pripomína.

## Inštalácia
Na čistom Debiane 13, ako správca:
1. `apt-get install -y git python3`, potom klon repozitára na poslednom vydaní do `/opt/redimo-podpora`. Musí patriť účtu root.
2. Do `/mnt/redimo-podpora-kopia` pripojte prázdny disk z iného stroja, aj po reštarte. Ak sieťový disk nedovolí správcovi meniť
   vlastníka, dajte ho na jeho stroji účtu s číslom, ktoré má `redimo-podpora`, práva 700, a vytvorte na ňom prázdny súbor
   `toto-je-kopia-podpory`. Podľa neho program spozná, že disk je naozaj pripojený.
3. `python3 -I /opt/redimo-podpora/podpora/instaluj.py nainstaluj`, bez disku s kópiou pridajte `--bez-kopie`.
4. Správca prinesie kľúče (nasledujúca kapitola). Na poradí nezáleží, služba na ne počká.

| Čo vznikne | Kde | Kto to vidí |
|---|---|---|
| účet služby bez prihlásenia a jej sklad | `/var/lib/redimo-podpora` | len `redimo-podpora` |
| jednotka so stropmi pamäte, procesora a procesov | `/etc/systemd/system/redimo-podpora.service` | každý |
| krátky prehľad pre iný program | `/run/redimo-podpora-stav/stav.json` | každý |
| účet `agent-podpory`, cez sudo smie len `dalsia` a `navrh` | `/etc/sudoers.d/redimo-podpora` | root |
| príkaz pre človeka | `/usr/local/sbin/redimo-podpora` | spustí ho správca |

- Inštaláciu môžete zopakovať kedykoľvek a treba to po každej novej verzii. Existujúci účet ani údaj sa nezmení.
- `instaluj.py over` len číta. Kód 0 = v poriadku, 1 = treba opraviť, 3 = čaká sa už len na človeka alebo na spojenie. Rozlíši,
  či sa Redimo ID nedá dosiahnuť, alebo či bránu nepúšťa.
- `instaluj.py odober` zastaví službu a zruší prístup agenta. Správy, účty a kópia ostanú, o nich rozhodne človek.

### Kľúče
Brána má dva: `podpis.pem` (Ed25519) podpisuje odpovede, `prihlasenie.pem` (P-256) ju prihlási do Redimo ID, oba PEM PKCS8. Drží
ich len trezor. Na stroj ich po každom štarte aj pri výmene prinesie správca do `/run/redimo-podpora/`, teda do pamäte, nikdy na
disk: priečinok s právami 700, súbory 600, vlastník `redimo-podpora`.

- Kým chýbajú, sú poškodené alebo podpisový nie je v `instalacia/kanal_kluce_redima.json`, služba beží, s nikým sa nespája a
  `stav` povie, na čo čaká. Rozbehne sa sama do niekoľkých sekúnd po ich príchode.
- Výmenu si všimne do minúty, reštart netreba. Súbor, ktorý sa práve prepisuje, platné kľúče nezruší.
- `instaluj.py kluce` vypíše ich verejné časti na porovnanie. Súkromné program nevypíše nikdy.
- Nový kľúč vznikne na inom počítači a ide rovno do trezora: `instaluj.py novy-kluc podpis | <príkaz trezora>`, rovnako
  `prihlasenie`. Na obrazovku vypíše len verejnú časť. Do súboru, na obrazovku ani na stroji podpory ho nevytvorí: súkromný
  kľúč na disku by prežil reštart a odniesla by ho záloha.

## Čo treba pred prvou otázkou

### Od správcu stroja
1. Vlastný stroj s Debianom 13: 1 procesor, 1 GB pamäte, 10 GB disku, bez odkladacieho priestoru (swap), aby sa kľúče z pamäte
   nedostali na disk. Nič iné na ňom nebeží.
2. Po každom štarte stroja a pri výmene priniesť oba kľúče z trezora, opisuje to kapitola Kľúče.
3. Disk z iného stroja pre kópiu, pripojený aj po reštarte, alebo vedomé rozhodnutie zatiaľ byť bez nej.
4. Von povoliť HTTPS na `id.redimo.sk`, DNS, presný čas a archív Debianu; pre nástroj agenta aj adresu jeho poskytovateľa. Dnu len
   správa stroja, podpora nepočúva na žiadnom porte.
5. Účet človeka, ktorý odpovede schvaľuje, s právom sudo.
6. Dohľad, ktorý číta `stav.json` a pošle človeku správu, že otázka čaká.
7. Nástroj agenta prihlásený pod účtom `agent-podpory` a niečo, čo ho pravidelne spustí: vypýta si `dalsia` a odpoveď vráti
   cez `navrh`. Toto v repozitári zatiaľ nie je. Dovtedy odpovedá človek príkazom `uprav`.

### Od Redimo ID
1. Brána `redimo-podpora` s `client_id` rovnakého mena a agentom podpory. Z výstupu `instaluj.py kluce` zaregistrovať
   `prihlasenie` ako prihlasovací kľúč (ES256) a `podpis` ako podpisový v stave `active`. Náhradný podpisový zaregistrovať ako
   `pending`. Služba sa po registrácii prihlási sama do 5 minút.
2. Pre každú domácnosť: jej kód, kľúče po porovnaní odtlačkov, aktívny súhlas domácnosti aj agenta podpory a zapnutý kanál.
   Kým súhlas čaká, `stav` to pri domácnosti povie a podpora od nej nič nežiada. Keď ho človek potvrdí, začne sama: otázku
   prijme do minúty a odpoveď pošle hneď po schválení.
3. Bráne podpory odpovedať takto. Prvé dva body už skutočné Redimo ID potvrdilo, ostatné sa ukážu až s aktívnym súhlasom, dovtedy
   je `/peers` prázdny a `/gaps` vracia 404:
   - `GET /me`: všetky domácnosti s poľami `project`, `channel_open` a `grants`, v nich len agenti podpory s `agent` a `status`;
   - `GET /erasures` podľa kapitoly Výmaz. V protokole zatiaľ nie je. `since` je čas `RRRR-MM-DDThh:mm:ssZ` alebo predošlé `next`,
     zoznam siaha aspoň 43 dní dozadu a prežije aj obnovu servera;
   - `GET /peers`: podpisové kľúče všetkých domácností v `peers`, zneplatnené v `revoked`, obe s kódom domácnosti v `gateway`;
   - `GET /inbox`: správy zo všetkých domácností spolu;
   - `GET /gaps` s kódom domácnosti v `from`.
4. Odpoveď podpory prijať vo vlákne, ktoré založila domácnosť, a dovoliť podpore založiť vlákna `vydania` a `stav`.
5. Potvrdiť, že limit 240 pokusov za hodinu platí pre celú bránu podpory, nie pre jednu domácnosť. Program s tým ráta.
6. Dohodnúť, ako sa podpora dozvie, že domácnosť odpoveď odmietla, napríklad pre zneplatnený kľúč. Dnes ju má za doručenú.
7. Skúška naživo so skúšobnou domácnosťou skôr, než príde prvá skutočná: otázka, odpoveď, výmaz a zneplatnený kľúč.

### Od vydania a domácnosti
1. Verejná časť hlavného a náhradného podpisového kľúča je v `instalacia/kanal_kluce_redima.json`. Domácnosti ich poznajú až
   z podpísaného vydania, ktoré tento zoznam obsahuje.
2. Domácnosť zatiaľ nemá príkaz, ktorým by otázku vytvorila, ani taký, ktorý by ukázal prijatú odpoveď ([KANAL.md](KANAL.md)). Bez
   nich sa prvá otázka poslať nedá.
