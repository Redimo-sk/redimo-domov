# Nový samostatný dom bez účtu AI

Samostatný dom má vlastného správcu, vlastné stroje a vlastnú identitu. Môže sa zapojiť do siete
Redimo Domov bez členstva v domácej skupine. Správca druhého domu tým nezískava prístup k zariadeniam,
zálohám ani rozhovorom.

Pred výberom stroja si pozrite [serverové roly a nastavenia](SERVERY.md).

## Pred prvým štartom

1. Overte [požiadavky](POZIADAVKY.md) a vyberte samostatný počítač. **Inštalátor vymaže celý
   cieľový disk.** Pri nejasnom cieli, existujúcej inštalácii alebo potrebných údajoch zastavte.
2. Vychádzajte z [overeného vydania](VYDAVANIE.md). Postupujte podľa
   [návodu na inštaláciu](NAVOD-AGENT.md#začiatok) pre nový dom. Nepoužívajte obraz, trezor,
   zálohu ani prihlásenie z inej domácnosti. Vzorový profil slúži iba ako príklad.
3. V kroku `05-ucty` môžete pokračovať bez poskytovateľa AI. V kroku `06-domacnost` skontrolujte
   miestny návrh s človekom. Neuvádzajte údaje z profilu vo verejnom repozitári ani v hlásení chyby.
   Skutočné zariadenia zapájajte až po dohode so správcom.
4. Odovzdajte postupne podľa `bin/domov dalsi`. Pred pripojením do siete rozhodnite o aktualizáciách
   a vlastných zálohách. Ak je záloha odložená, obnova zostáva neoverená.

## Čo beží samo

Nový profil navrhuje hlas, dohľad a samokontrolu už od prvého dňa. Po ich prijatí a dokončení inštalácie
používajú existujúce služby a časovače. Nepridávajte druhý časovač. Platená skúška AI zostáva vypnutá.
[Strážca hlasu](../jadro/moduly/samokontrola/NAVOD.md) môže po opakovanej poruche obnoviť miestny
hlas, prepis a bránu modelov v rámci denných limitov. Pri pretrvávajúcej poruche môže poslať upozornenie.
Ak potrebujete úplné ticho, pred aktiváciou overte aj túto cestu.

[Pracovisko agenta](../jadro/moduly/agenti/NAVOD.md) je voliteľné. Automatické opravy miestnych služieb
neprihlasujú agenta a neschvaľujú jeho návrhy. Pri neprítomnom účte nemožno sľúbiť prácu vzdialeného modelu.

## Ako odlíšiť miestnu prevádzku od členstva v sieti

| Čo overujete | Kde hľadať doklad |
|---|---|
| Miestny hlas a povely | Na stroji mozog prečíta `/opt/kardea/bin/kardea_strazca.py stav` výsledok poslednej kontroly. Sledujte `vysledok` a `kontroly_24h`. |
| Pozvánka a súhlas | `bin/domov siet stav` ukáže podmienky. Ak dom nemá pozvánku, pokračuje miestne. |
| Preukaz | Oprávnený človek dokončí [krok 14](NAVOD-AGENT.md#sieť-domácností-v-kroku-14) vo svojom termináli. Výzvu ani obnovovací kód neposielajte do chatu. |
| Pripojenie | `bin/domov siet uzol --json` má vrátiť [kód 0](SIET.md#samostatný-uzol). Po reštarte počkajte na novú výmenu. Pri čakaní na preukaz neopakujte žiadosť. |

Pre odovzdanie stačí verzia, čas a výsledok každého bodu. Chýbajúci doklad označte ako neoverený.
Ak staršie vydanie príkaz alebo položku nepozná, výsledok je tiež neoverený.
