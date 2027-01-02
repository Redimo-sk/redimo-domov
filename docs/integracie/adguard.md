# AdGuard Home

## Na čo to je
AdGuard Home je domáci server DNS. Zariadeniam v sieti zablokuje reklamy, sledovače a škodlivé stránky. Beží ako doplnok v Home
Assistante alebo na inom počítači doma. Integrácia AdGuard v Home Assistante ukáže počty blokovaní a dovolí ho na chvíľu vypnúť.
Dom ho nepotrebuje; stroje domácnosti ho však používajú, keď je DNS celej siete.

## Čo potrebujete
- Doplnok AdGuard Home v Home Assistante alebo AdGuard Home na inom počítači doma, s pevnou adresou.
- Prístup do smerovača, kde ho nastavíte ako DNS pre domácu sieť.

## Postup pre človeka
1. Nainštalujte AdGuard Home a pri prvom spustení mu nastavte heslo správcu.
2. V jeho nastavení **vypnite záznam dotazov alebo ho skráťte na deň** a zapnite anonymizáciu adries klientov.
3. V smerovači ho nastavte ako DNS. Ako záložný DNS dajte smerovač alebo verejný server, aby dom fungoval, aj keď AdGuard stojí.
4. Stroje domácnosti s adresou zo smerovača dostanú nový DNS samy. Pri pevných adresách je DNS v nastavení inštalácie, pole
   `siet` ([SERVERY.md](../SERVERY.md), Čo nastaviť na mieste); zmenu naplánujte podľa tej kapitoly. Keď stroj nastaveniu
   nezodpovedá, povie to `bin/domov over 01-stroje`.
5. V Home Assistante pridajte integráciu AdGuard Home, ak chcete jeho prehľad.

## Postup pre agenta
- Smie: spustiť `bin/domov over` a keď hlási, že nejde internet, navrhnúť človeku pozrieť v AdGuarde blokované dotazy.
- AdGuard neinštaluje, nevypína a jeho záznam dotazov nečíta. Nastavenie smerovača a DNS urobí a potvrdí človek.

## Nastavenie v Redimo Domov
Do profilu nepatrí nič. Aktualizácie, účty AI a podpora potrebujú, aby AdGuard neblokoval GitHub a adresy poskytovateľov, ktoré
používate ([aktualizacie.md](aktualizacie.md), [ucty_ai.md](ucty_ai.md)).

## Ako overíte, že to funguje
`bin/domov over` nehlási, že nejde internet. V AdGuarde na stránke prehľadu rastie počet dotazov.

## Časté chyby
- **Po zapnutí AdGuardu nejde aktualizácia alebo účet AI:** blokuje ich zoznam. V AdGuarde pozrite blokované dotazy a doménu
  povoľte.
- **Keď doplnok stojí, nejde internet:** v smerovači chýba záložný DNS.
- **Stroj s pevnou adresou používa starý DNS:** pevné adresy a DNS si stroj berie pri vytvorení. Postupujte podľa
  [SERVERY.md](../SERVERY.md), Čo nastaviť na mieste.

## Ako to odpojiť a vymazať
V smerovači vráťte pôvodný DNS, pri pevných adresách aj v nastavení inštalácie ([SERVERY.md](../SERVERY.md)). Integráciu a
doplnok v Home Assistante zmažte, s doplnkom zmizne aj jeho záznam.

## Súkromie a čo odchádza von
AdGuard posiela dotazy na ďalší server DNS podľa vášho nastavenia; ten vidí, aké stránky zariadenia v dome hľadajú. **Záznam
dotazov prezrádza, kto čo a kedy robí na internete**, preto ho majte vypnutý alebo krátky a prístup k AdGuardu len pre správcu.
Dom ani agent ho nečítajú a nikam neposielajú.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/adguard/
- https://github.com/hassio-addons/addon-adguard-home

## Overené
AdGuard Home ako DNS domácej siete so strojmi domácnosti: zatiaľ neoverené na zariadení.
