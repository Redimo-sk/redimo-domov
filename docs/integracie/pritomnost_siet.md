# Kto je doma podľa domácej siete

## Na čo to je
Modul `pritomnost` spozná, že je člen doma, podľa toho, či je jeho telefón v domácej Wi-Fi. Polohu telefónu na to nepotrebuje.
Moduly ako Odchod a príchod tak vedia, kto je doma, aj keď telefón polohu neposiela.

## Čo potrebujete
- Súhlas `pritomnost`. Na začiatku je vypnutý.
- Vlastný účet člena v Home Assistante a jeho osobu (`person.…`) v profile domácnosti, pole `pritomnost`.
- Telefón člena na domácej Wi-Fi a aplikáciu Home Assistant otvorenú cez domácu adresu.

## Postup pre človeka
1. Správca zapne modul: `bin/domov suhlas pritomnost ano`. Do minúty sa v Home Assistante objaví voľba Môj telefón v domácej sieti.
2. Každý člen, ktorý chce, ju otvorí **na svojom telefóne na domácej Wi-Fi**: Nastavenia, Zariadenia a služby, Redimo Domov,
   Nastaviť, Môj telefón v domácej sieti, a vyberie Toto zariadenie je môj telefón.
3. Za iného člena to nevyberie nikto, ani správca.

## Postup pre agenta
- Smie: opýtať sa správcu na súhlas a jeho odpoveď zapísať `bin/domov suhlas pritomnost ano` alebo `nie`.
- Telefón za člena nevyberá a zoznam zariadení siete nečíta.

## Nastavenie v Redimo Domov
Program `kardea_pritomnost.py` na stroji `mozog` spúšťa každú minútu časovač, ktorý nasadí krok `09-moduly`. Výsledok je
`device_tracker.redimo_domov_pritomnost_…` pri osobe člena. Podrobne to opisuje [MODULY.md](../MODULY.md#kto-je-doma-podľa-domácej-siete).

## Ako overíte, že to funguje
Člen v tej istej voľbe vidí, či ho dom v sieti vidí a kedy sa telefón ozval naposledy. V Home Assistante je jeho osoba doma.

## Časté chyby
- **Voľba v ponuke chýba:** modul nebeží. Skontrolujte súhlas a spustite `bin/domov sprav 09-moduly`.
- **Po reštarte routera dom sieti chvíľu neverí:** je to zámer. Osoba sa vtedy riadi polohou z telefónu.
- **Telefón si zmenil súkromnú adresu v sieti:** člen voľbu zopakuje.

## Ako to odpojiť a vymazať
Člen voľbu zruší v tom istom formulári, adresa sa zabudne hneď. Celé to vypne `bin/domov suhlas pritomnost nie`; vypnutie modulu
vymaže posledný stav.

## Súkromie a čo odchádza von
Nič neodchádza. Program sa pozerá len na adresu a MAC telefónu, ktorý si člen vybral, bez práv správcu a bez internetu. Ukladá sa
len posledný stav, na stroji `mozog` v `/var/lib/kardea/pritomnost.json` a v Home Assistante.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/person/
- https://www.home-assistant.io/integrations/device_tracker/

## Overené
Zatiaľ neoverené na zariadení ([NAVOD-AGENT.md](../NAVOD-AGENT.md), tabuľka modulov: `pritomnost` ešte nie).
