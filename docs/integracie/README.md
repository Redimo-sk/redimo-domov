# Integrácie

Integrácia je všetko, s čím sa dom spája: systém počítača, Home Assistant, vaše zariadenia, účty a služby na internete. Tu je
zoznam všetkých, ktoré Redimo Domov pozná, a ku každej návod. Ten istý zoznam je pre programy v [zoznam.json](zoznam.json).

Zoznam vypíše aj počítač, ešte pred inštaláciou: v priečinku `/opt/redimo-domov` napíšte `bin/domov navod`. Celý návod k jednej
integrácii ukáže `bin/domov navod <kľúč>`, napríklad `bin/domov navod home_assistant`.

Celú inštaláciu krok za krokom opisuje [NAVOD-SAM.md](../NAVOD-SAM.md) pre vás bez agenta a [NAVOD-AGENT.md](../NAVOD-AGENT.md)
pre agenta. Príklady v návodoch patria vymyslenej domácnosti z priečinka `domacnost-vzor/` s adresami 192.0.2.x.

## Ako čítať tabuľku
- **Internet:** nie = ide bez internetu; pri inštalácii = len keď sa pridáva alebo aktualizuje; voliteľne = ide aj bez neho,
  s ním vie viac; áno = bez internetu nejde.
- **Platba:** nie = bez poplatku; podľa výrobcu = platíte zariadenie alebo službu, ak ju výrobca účtuje; áno = účet je platený.
- **Súhlas:** čo posiela údaje mimo domu, počúva alebo sleduje, kto je doma, je na začiatku vypnuté. Zapnete to príkazom
  `bin/domov suhlas <vec> ano` a vypnete `bin/domov suhlas <vec> nie`. Kto nesúhlasí, tomu táto časť nebeží, ostatné ide ďalej.
  Prehľad všetkých súhlasov ukáže `bin/domov suhlasy`.

## Zoznam
| Kľúč a návod | Na čo v dome | Kto ju využíva | Internet | Účet | Platba | Kde ostávajú údaje | Súhlas |
|---|---|---|---|---|---|---|---|
| [proxmox](proxmox.md) | systém počítača s tromi strojmi domácnosti | kroky `00-pripravenost`, `01-stroje`, `12-zalohy` | pri inštalácii | správca root | nie | na vašom počítači | netreba |
| [home_assistant](home_assistant.md) | pozná a ovláda zariadenia | modul `hlas`, kroky `04-ha`, `06-domacnost`, `08-hlas` | pri inštalácii | miestny správca | nie | stroj `ha` | netreba |
| [ha_aplikacia](ha_aplikacia.md) | upozornenia a potvrdenia v telefóne | moduly `hlas`, `odchod`, `odkazy`, `prosba` | voliteľne | účet člena | nie | telefón a stroj `ha` | `pritomnost_aplikacia`, `poloha` |
| [hlasova_jednotka](hlasova_jednotka.md) | mikrofón a reproduktor v izbe | moduly `hlas`, `casovac`, `nakup`, `otazky` | pri inštalácii | nie | podľa výrobcu | zvuk ostáva doma | `prepis_uctom`, `pocuvanie_po_odpovedi`, `mlcanie` |
| [miestny_hlas](miestny_hlas.md) | prepis a hlas bez internetu | moduly `hlas`, `samokontrola` | pri inštalácii | nie | nie | stroj `ha` | netreba |
| [esphome_hlas](esphome_hlas.md) | hlasová jednotka s programom ESPHome | modul `hlas`, kroky `08-hlas`, `09-moduly` | pri inštalácii | nie | podľa výrobcu | zvuk ostáva doma | `prepis_uctom`, `pocuvanie_po_odpovedi`, `mlcanie` |
| [wyoming](wyoming.md) | prepis a hlas z iného počítača doma | moduly `hlas`, `samokontrola`, krok `08-hlas` | pri inštalácii | nie | nie | stroj `ha` alebo počítač doma | netreba |
| [google_cloud](google_cloud.md) | spoľahlivejší prepis a prirodzený hlas | modul `hlas`, kroky `05-ucty`, `08-hlas` | áno | kľúč API | áno | u Googlu | `prepis_uctom`, `prirodzeny_hlas` |
| [zariadenia](zariadenia.md) | svetlá, kúrenie, snímače, spotrebiče, zámky | moduly `svetla`, `kurenie`, `dohlad`, `vzduch`, `spotrebice`, `zavlaha`, `odchod`, `budik`, `tv`, `hudba` | voliteľne | podľa výrobcu | podľa výrobcu | stroj `ha`, prípadne výrobca | netreba |
| [tuya](tuya.md) | zariadenia Tuya cez cloud výrobcu | moduly `svetla`, `kurenie`, `spotrebice`, `dohlad`, `vzduch` | áno | Smart Life alebo Tuya | podľa výrobcu | u Tuya | netreba |
| [localtuya](localtuya.md) | zariadenia Tuya bez cloudu | moduly `svetla`, `kurenie`, `spotrebice`, `dohlad`, `vzduch` | pri inštalácii | Tuya len raz | podľa výrobcu | v domácej sieti | netreba |
| [sonoff_ewelink](sonoff_ewelink.md) | vypínače, relé a snímače Sonoff | moduly `svetla`, `kurenie`, `spotrebice`, `dohlad` | voliteľne | eWeLink pri Wi-Fi | podľa výrobcu | doma, v cloude eWeLink | netreba |
| [broadlink](broadlink.md) | infračervené a rádiové ovládanie, učenie kódov | moduly `tv`, `vzduch` | pri inštalácii | len pri prvom pripojení | podľa výrobcu | Home Assistant | netreba |
| [xiaomi](xiaomi.md) | čističky, vysávače, teplomery Xiaomi | moduly `vzduch`, `spotrebice`, `svetla`, `dohlad` | voliteľne | Xiaomi pri Wi-Fi | podľa výrobcu | doma, prípadne u Xiaomi | netreba |
| [lg_thinq](lg_thinq.md) | spotrebiče a televízory LG | moduly `spotrebice`, `tv` | áno | LG ThinQ | podľa výrobcu | u LG | netreba |
| [roomba](roomba.md) | roboty Roomba a Braava | modul `spotrebice` | pri inštalácii | iRobot Home | podľa výrobcu | doma, mapa u iRobotu | netreba |
| [zigbee](zigbee.md) | snímače a spínače bez internetu | moduly `dohlad`, `svetla`, `kurenie`, `vzduch`, `odchod` | pri inštalácii | nie | podľa výrobcu | Home Assistant | netreba |
| [mqtt](mqtt.md) | zbernica správ zariadení | kroky `04-ha`, `09-moduly` | nie | prihlásenie zariadenia | nie | stroj `ha` | netreba |
| [meteostanica](meteostanica.md) | vlastná stanica pri dome | moduly `pocasie`, `vzduch`, `zavlaha`, `kurenie` | nie | nie | podľa výrobcu | Home Assistant | netreba |
| [kurenie_izby](kurenie_izby.md) | kotol a teplota podľa izieb | moduly `kurenie`, `dohlad` | voliteľne | podľa výrobcu | podľa výrobcu | stroj `ha`, prípadne výrobca | `mraz_cykly` po posúdení kúrenárom |
| [victron](victron.md) | solárna elektráreň len na čítanie | modul `dohlad` | nie | nie | podľa výrobcu | v domácej sieti | netreba |
| [tlaciaren_ipp](tlaciaren_ipp.md) | stav a náplne tlačiarne | modul `dohlad` | nie | nie | nie | Home Assistant | netreba |
| [adguard](adguard.md) | domáci DNS, blokovanie reklám | krok `01-stroje` | voliteľne | správca AdGuardu | nie | kde AdGuard beží | netreba, záznam dotazov vypnutý |
| [ping_smerovac](ping_smerovac.md) | kto je doma cez Ping alebo smerovač | moduly `odchod`, `kurenie`, `spotrebice` | nie | pri smerovači | nie | Home Assistant | `pritomnost` pre zdroj domu, inak súhlas člena |
| [merace_energii](merace_energii.md) | spotreba elektriny, vody a plynu | moduly `dohlad`, `spotrebice`, krok `15-aplikacia` | voliteľne | podľa výrobcu | podľa výrobcu | Home Assistant a aplikácia domu | netreba |
| [sprava_budovy](sprava_budovy.md) | systém budovy (KNX, Modbus) | moduly `kurenie`, `dohlad` | nie | od správcu budovy | podľa výrobcu | Home Assistant | netreba, súhlas správcu budovy |
| [pocasie](pocasie.md) | výstrahy, počasie ráno, vetranie | moduly `pocasie`, `rano_vecer`, `vzduch`, `otazky` | áno | podľa služby | podľa služby | u služby počasia | `ovzdusie` pre prach |
| [kalendar](kalendar.md) | program dňa a voľno | moduly `rano_vecer`, `otazky` | voliteľne | podľa kalendára | podľa kalendára | u poskytovateľa kalendára | `osobny_kalendar` |
| [google_kalendar](google_kalendar.md) | kalendár a úlohy Google | moduly `rano_vecer`, `otazky` | áno | Google, vlastný klient OAuth | nie | u Googlu a v Home Assistante | `osobny_kalendar` |
| [miestne_zoznamy](miestne_zoznamy.md) | nákup, pripomienky a miestny kalendár | moduly `nakup`, `pamat`, `rano_vecer` | nie | nie | nie | stroj `ha` | netreba |
| [google_pocasie](google_pocasie.md) | predpoveď a prach od Googlu | moduly `pocasie`, `rano_vecer`, `vzduch` | áno | kľúč API Google | áno | Google dostane polohu domu | `ovzdusie` pre prach |
| [cas_cesty](cas_cesty.md) | čas cesty cez Google alebo Waze | nikto, len Home Assistant (krok `04-ha`) | áno | pri Google kľúč API | podľa výrobcu | služba dostane začiatok a cieľ | netreba, len pevné miesta |
| [kniznica_filmov](kniznica_filmov.md) | filmy hlasom | moduly `filmy`, `tv` | voliteľne | podľa knižnice | podľa knižnice | Home Assistant | `filmy`, `filmy_historia`, `filmy_ai` |
| [google_cast](google_cast.md) | reproduktory a skupina pre celý dom | moduly `hlas`, `hudba`, `budik`, `tv` | voliteľne | účet Google | podľa výrobcu | zvuk ide na reproduktor doma | netreba |
| [google_asistent](google_asistent.md) | bežné zariadenia cez Google Asistenta | modul `hlas`, krok `08-hlas` | áno | Google a Home Assistant Cloud | áno | u Googlu, citlivé zariadenia nie | netreba, pripája len človek |
| [alexa](alexa.md) | bežné zariadenia cez Alexu | modul `hlas`, krok `08-hlas` | áno | Amazon a Home Assistant Cloud | áno | u Amazonu, citlivé zariadenia nie | netreba, pripája len človek |
| [youtube](youtube.md) | kanály YouTube v Home Assistante | nikto, len Home Assistant (krok `04-ha`) | áno | Google, vlastný klient OAuth | nie | Google vidí sledované kanály | netreba, pripája len človek |
| [music_assistant](music_assistant.md) | hudba z rôznych zdrojov | modul `hudba` | voliteľne | pri hudobnej službe | podľa výrobcu | doma, hudobná služba vidí výber | netreba |
| [dlna](dlna.md) | hudba na zariadeniach DLNA | moduly `hudba`, `tv` | nie | nie | nie | len v domácej sieti | netreba |
| [android_tv_remote](android_tv_remote.md) | televízor s Google TV alebo Android TV | moduly `tv`, `filmy` | nie | nie | nie | len v domácej sieti | `tv_pozeranie` |
| [tcl](tcl.md) | televízor TCL podľa jeho systému | modul `tv` | voliteľne | nie | podľa výrobcu | len v domácej sieti | `tv_pozeranie` |
| [smartthings](smartthings.md) | televízory a spotrebiče cez Samsung | moduly `tv`, `spotrebice` | áno | účet Samsung | podľa výrobcu | u Samsungu | `tv_pozeranie` |
| [jellyfin](jellyfin.md) | domáci server filmov | moduly `filmy`, `tv` | voliteľne | používateľ Jellyfin | nie | na vašom serveri | `filmy`, `filmy_historia`, `filmy_ai` |
| [kamery](kamery.md) | kamera bez obrazu, snímka v aplikácii | modul `kamery` | pri inštalácii | podľa výrobcu | podľa výrobcu | Home Assistant | `obraz_kamery`, `osoba_pri_dverach` |
| [go2rtc](go2rtc.md) | rýchly obraz kamier | modul `kamery` | nie | nie | nie | v domácej sieti | `obraz_kamery`, `osoba_pri_dverach` |
| [kamera_rtsp_onvif](kamera_rtsp_onvif.md) | sieťová kamera bez účtu výrobcu | modul `kamery` | nie | účet v kamere | podľa výrobcu | Home Assistant | `obraz_kamery`, `osoba_pri_dverach` |
| [frigate](frigate.md) | záznam kamier a rozpoznanie osoby | modul `kamery` | pri inštalácii | nie | nie | disk Frigate | `obraz_kamery`, `osoba_pri_dverach` |
| [pritomnost_siet](pritomnost_siet.md) | kto je doma podľa Wi-Fi | moduly `pritomnost`, `odchod` | nie | účet člena | nie | stroj `mozog` a `ha` | `pritomnost` |
| [verejne_udaje](verejne_udaje.md) | kurz meny, obyvatelia, voľby | povel hlasom | áno | nie | nie | u služby len dopyt | `hladanie_vo_svete` |
| [ucty_ai](ucty_ai.md) | voľný rozhovor s asistentkou | moduly `pamat`, `samokontrola`, `ucenie`, `filmy`, krok `05-ucty` | áno | kľúč API | áno | u poskytovateľa AI | `prepis_uctom`, `prirodzeny_hlas`, `pamat_vyznam`, `rozhovor_dnes`, `mlcanie`, `rozhovor_plan` |
| [agent_domacnosti](agent_domacnosti.md) | zmeny domu podľa želaní | moduly `agenti`, `ucenie`, krok `10-agenti` | áno | predplatné | áno | stroj `agenti` a poskytovateľ | `ucenie_agent` |
| [ulozisko_zaloh](ulozisko_zaloh.md) | denná záloha | krok `12-zalohy` | nie | pri sieťovom disku | nie | miesto zálohy | netreba |
| [google_disk](google_disk.md) | ďalšia kópia zálohy Home Assistanta | doplnok ku kroku `12-zalohy` | áno | Google, vlastný klient OAuth | podľa výrobcu | zašifrovaná na Google Disku | netreba, pripája len človek |
| [google_fotky](google_fotky.md) | album Google Fotiek v Home Assistante | nikto, len Home Assistant (krok `04-ha`) | áno | Google, vlastný klient OAuth | podľa výrobcu | u Googlu, len čo sami nahráte | netreba, pripája len človek |
| [aktualizacie](aktualizacie.md) | nové vydania | krok `13-odovzdanie` | áno | nie | nie | GitHub vidí adresu | `aktualizacie` |
| [git_hostitel](git_hostitel.md) | kópia doplnkov mimo domu | krok `16-git` | áno | u hostiteľa | nie | u hostiteľa | netreba, pripája len človek |
| [sluzby](sluzby.md) | služby v domácej sieti | krok `17-sluzby` | nie | nie | podľa výrobcu | služba vie len áno alebo nie | netreba, potvrdzuje správca |
| [kanal](kanal.md) | podpora Redimo | modul `kanal`, krok `11-kanal` | áno | Redimo ID | nie | Redimo | `kanal` |
| [siet_domacnosti](siet_domacnosti.md) | výmena skúseností s inými domami | modul `siet`, krok `14-siet` | áno | Redimo ID | nie | všetky domy v sieti | `siet` |
| [aplikacia_redimo](aplikacia_redimo.md) | vlastná aplikácia a tablet | krok `15-aplikacia` | nie | nie | nie | stroj `mozog` a telefón | `tablet_pin`, `tablet_zobudenie`, `pozadie_spravy` |

## Bezpečnosť vo všetkých integráciách
- Odomknutie, otvorenie brány, vypnutie alarmu, otvorenie vody a zapnutie ohrevu vždy čakajú na potvrdenie človeka v telefóne.
  Zamknúť, zapnúť alarm alebo zavrieť vodu sa dá hneď ([NAVOD-CLOVEK.md](../NAVOD-CLOVEK.md#dvere-brána-a-alarm-hlasom)).
- Pri úniku plynu dom sám nič nespína, ani uzáver, ani svetlá. Upozorní a opakuje to
  ([modul Dohľad](../../jadro/moduly/dohlad/NAVOD.md)).
- Agent ani zmena od neho nikdy neovládajú zámky, brány, alarm, kamery, uzávery a kotol.
- Kotol, rozvádzač, plyn, vodu, zámok a bránu zapája len odborník s oprávnením, podľa návodu výrobcu. Vlastné poistky
  zariadení ostávajú zapnuté a dom ich nenahrádza. Návod takej integrácie má časti Bezpečnostné hranice a Odborník.

## Nový návod
Každý návod `docs/integracie/<kľúč>.md` má tieto časti v tomto poradí: Na čo to je, Čo potrebujete, Postup pre človeka, Postup
pre agenta, Nastavenie v Redimo Domov, Ako overíte, že to funguje, Časté chyby, Ako to odpojiť a vymazať, Súkromie a čo odchádza
von, Oficiálna dokumentácia, Overené. Postup v ponukách výrobcu alebo Home Assistanta, ktorý sa nedá overiť z tohto repozitára,
patrí do časti Overené ako neoverený. Položku pridajte aj do `zoznam.json` a do tabuľky vyššie.
