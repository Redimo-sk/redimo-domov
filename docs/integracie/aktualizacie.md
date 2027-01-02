# Aktualizácie z GitHubu

## Na čo to je
Podľa vašej voľby si dom sám nainštaluje nové podpísané vydanie Redimo Domov: všetky, len bezpečnostné, alebo žiadne. Pri zlyhaní sa
sám vráti na predošlú verziu.

## Čo potrebujete
- Internet.
- Vašu odpoveď na otázku aktualizácií. Kým neodpoviete, dom nič nehľadá ani neinštaluje.

## Postup pre človeka
1. V Proxmoxe na svojom počítači, Shell: `cd /opt/redimo-domov`.
2. Vyberte jednu možnosť: `bin/domov suhlas aktualizacie vsetky`, `bin/domov suhlas aktualizacie bezpecnostne` alebo
   `bin/domov suhlas aktualizacie ziadne`.
3. Čo je nainštalované a čo príde, ukáže `bin/domov aktualizacia`.

## Postup pre agenta
- Smie: spýtať sa otázkou z [NAVOD-AGENT.md](../NAVOD-AGENT.md) (Otázky pre človeka) a zapísať odpoveď človeka. Bez odpovede príkaz
  nespúšťa.
- Smie: `bin/domov aktualizacia`, `bin/domov aktualizacie odlozit 7` a `bin/domov vrat` na želanie človeka.

## Nastavenie v Redimo Domov
Voľba je v `/etc/redimo-domov/aktualizacie.json`. Dom inštaluje medzi 9:00 a 20:00, bežnú aktualizáciu ohlási deň vopred,
bezpečnostnú hodinu vopred.

## Ako overíte, že to funguje
`bin/domov aktualizacia` ukáže nainštalovanú verziu a vašu voľbu.

## Časté chyby
- **Nové vydanie neprišlo:** voľba je `ziadne`, aktualizácie sú odložené, alebo nejde internet.
- **Po aktualizácii niečo nejde:** `bin/domov vrat` vráti predošlú verziu, `bin/domov vrat --len-programy` zachová dnešné údaje.

## Ako to odpojiť a vymazať
`bin/domov suhlas aktualizacie ziadne`, alebo po druhoch `bin/domov aktualizacie funkcne vypnut` a
`bin/domov aktualizacie bezpecnostne vypnut`. Odložiť na 1 až 14 dní: `bin/domov aktualizacie odlozit 7`. Bez aktualizácií si
bezpečnostné opravy musíte sledovať a inštalovať sami.

## Súkromie a čo odchádza von
Pri voľbe všetky alebo len bezpečnostné sa dom raz za hodinu pýta GitHubu na nové vydanie. GitHub pritom vidí internetovú adresu
domácnosti. Nič iné neodchádza.

## Oficiálna dokumentácia
- [VYDAVANIE.md](../VYDAVANIE.md), ako sa vydanie podpisuje a overuje
- https://docs.github.com/en/repositories/releasing-projects-on-github

## Overené
Samočinné aktualizácie a návrat prešli na virtuálnom počítači ([README.md](../../README.md)). V skutočnej domácnosti: zatiaľ
neoverené na zariadení.
