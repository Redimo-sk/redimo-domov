# BroadLink: infračervené a rádiové ovládanie

## Na čo to je
BroadLink napodobní diaľkový ovládač. Vyšle infračervený kód (televízor, klimatizácia, ventilátor) alebo pri niektorých modeloch
rádiový kód 433 alebo 315 MHz (tienenie, zásuvky na ovládač). Kódy sa naučí z vášho pôvodného ovládača. Ide v domácej sieti,
bez internetu.

## Čo potrebujete
- Prevodník BroadLink, ktorý Home Assistant podporuje, napríklad RM4 mini alebo RM4 pro (rádiové kódy len pri „pro“).
- Pôvodný ovládač zariadenia.
- Pevnú adresu prevodníka v smerovači. Aplikáciu BroadLink potrebujete len na prvé pripojenie k Wi-Fi.

## Postup pre človeka
1. Pripojte prevodník k Wi-Fi podľa návodu výrobcu a nastavte mu v smerovači pevnú adresu.
2. V Home Assistante pridajte integráciu BroadLink. Ak hlási, že je zariadenie zamknuté, odomknite ho v aplikácii BroadLink.
3. **Učenie kódu:** v Home Assistante spustite akciu `remote.learn_command` pre prevodník, zadajte zariadenie (napríklad
   `televizor`) a názov povelu (napríklad `zapnut`). Do 30 sekúnd namierte pôvodný ovládač na prevodník a stlačte tlačidlo.
   Pri rádiovom kóde zvoľte druh `rf`: najprv tlačidlo podržte, kým prevodník nenájde frekvenciu, potom ho krátko stlačte.
4. Skúste kód akciou `remote.send_command`. Keď funguje, zabalte ho do skriptu s jasným menom, napríklad „Zapnúť televízor“.
5. Skript zapíšte do profilu (časť Nastavenie v Redimo Domov) a spustite `bin/domov sprav 09-moduly`.

**Bezpečnostné hranice:** rádiové kódy brány, garáže, zámku, alarmu a kotla sa do BroadLink **neučte**. Dom nevie zistiť, čo
kód spína, a strážca hlasu by ho nepoznal ako citlivý. Väčšina brán má navyše meniaci sa kód, ktorý napodobnený nefunguje alebo
ovládač odpojí. Ohrev na infračervený ovládač (klimatizácia v režime kúrenia, ohrievač) patrí do `citlive.zariadenia` ako
`ohrev`, aby jeho zapnutie čakalo na potvrdenie človeka.

**Odborník:** bránu, garáž a alarm pripojí do domu ich servisný technik cez podporovaný modul výrobcu, nie cez napodobnený kód.

## Postup pre agenta
- Smie: navrhnúť roly do profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Kódy sa neučí a nevysiela. Skript s kódom brány, garáže, zámku, alarmu ani kotla nevytvorí ani nenavrhne.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
- Televízor, ktorý sa po vypnutí odpojí od siete: skript zapnutia do roly `tv.zapnutie`
  ([modul Televízor](../../jadro/moduly/tv/NAVOD.md)).
- Ventilátor na ovládač: do roly `vzduch.ventilator_<miestnosť>` ([modul Vzduch](../../jadro/moduly/vzduch/NAVOD.md)).
- Skript, z ktorého mena nevidno, čo robí, zapíšte do `citlive.zariadenia` s druhom alebo `bezne`.

## Ako overíte, že to funguje
Povedzte „Zapni televízor.“ Televízor sa zapne. Prevodník musí na zariadenie vidieť, infračervený lúč neprejde stenou.

## Časté chyby
- **Učenie skončí bez kódu:** ovládač bol ďaleko alebo slabá batéria. Dajte ho na pár centimetrov od prevodníka.
- **Kód sa naučí, ale zariadenie nereaguje:** prevodník nevidí na zariadenie, alebo ovládač posiela pri každom stlačení iný kód.
- **Integrácia hlási zamknuté zariadenie:** odomknite ho v aplikácii BroadLink a pridajte znova.

## Ako to odpojiť a vymazať
Vyberte skripty z profilu, spustite `bin/domov sprav 09-moduly`, skripty zmažte a integráciu BroadLink v Home Assistante
odstráňte. Naučené kódy zmažete akciou `remote.delete_command`.

## Súkromie a čo odchádza von
Kódy a povely ostávajú v domácej sieti a v Home Assistante. Prevodník môže komunikovať s cloudom BroadLink podľa podmienok výrobcu;
zabráni tomu zákaz internetu pre prevodník v smerovači. Dom BroadLink nič neposiela.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/broadlink/

## Overené
Učenie a vysielanie kódov so skutočným prevodníkom: zatiaľ neoverené na zariadení.
