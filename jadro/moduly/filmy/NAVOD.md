# Filmy

## Čo to robí
Dom navrhne film zo spoločnej knižnice a na požiadanie ho pustí na televízore.

## Čo nastaviť
Najprv pripojte knižnicu v Home Assistante. V prehliadači médií overte, že cez vybraný prehrávač
vidíte spoločné filmy a diely a že sa dajú pustiť na hlavnom televízore. Prihlásenie ostáva v integrácii.
Vyberte knižnicu bez súkromných videí. Dom prechádza iba jej priečinky a neprijíma internetové adresy titulov.

V profile nastavte `filmy.kniznica` na tento prehrávač. Prvý z `tv.televizory` musí vedieť prehrať
rovnaké identifikátory a typy médií. Zapnite modul Televízor a potvrďte `bin/domov suhlas filmy ano`.
Bez knižnice sa nič neprehľadáva. Ak chcete funkciu vypnúť, použite `bin/domov suhlas filmy nie`.

## Čo povedať

- „Čo si dnes pozrieme?“, „Niečo iné“, „Niečo krátke“ alebo „Niečo vianočné“.
- „Už sme videli“ preskočí film. „Nepáči sa mi“ vyradí aj jeho pokračovania. V telefóne funguje
  „Moje odmietnuté filmy“ a „Zabudni moje odmietnuté filmy“. Odmietnutia ovplyvňujú spoločný výber.
- „Nájdi film“ a názov, „Kto v tom hrá?“ alebo „Komédia do dvoch hodín pre desaťročné dieťa“.
- „Výber dňa“, „Pusti ten prvý“ alebo „Pusti film“ a názov. Pri obsadenom televízore potvrďte
  voľbu do troch minút. „Zastav“ zruší čakanie. Už odoslaný povel sa nedá vziať späť.
- „Čo sme pozerali naposledy?“, „Čo máme nedopozerané?“, „Dopozeraj film“ alebo „Pokračuj v seriáli“.
  História patrí prihlásenému dospelému. Spoločný hlas ju nepovie a rovnako ako deťom ponúkne len tituly od nula rokov.

Od poludnia sú v rozhovore v telefóne tlačidlá s dnešným výberom. Do súboru `moduly/filmy.json` v profile
môžete pridať zoznamy žánrov `oblubene` a `neoblubene`. Tipy vyberá dom. Ak zvolíte úlohu AI
v role `filmy.vyber` a dáte súhlas `filmy_ai`, pošle jej najviac 40 názvov s rokom na zoradenie.
Použije len poradie platných položiek. Bez súhlasu ani pri chybe ju nepotrebuje.

## Čo musí vedieť knižnica

Prehliadač médií má poskytovať triedy `movie` a `episode`. Miestny katalóg sa obnovuje po hodine,
najviac 3 000 titulov z 200 priečinkov. Výber a odmietnutia sú v súkromnom úložisku Home Assistanta.
Históriu dom nekopíruje. Nie každá integrácia poskytuje podrobnosti. Ak ich sprístupňuje cez snímače
alebo šablóny Home Assistanta, priraďte im tieto nepovinné roly.

- `filmy.udaje` má atribút `tituly`, slovník podľa presného `media_content_id`. Pri titule môže byť
  `iny` (druhý názov), `rok`, `sekundy` (celá dĺžka), `vek` (najnižší vek), zoznamy `zanre` a `herci`,
  `kolekcia`, `vianoce`, `sukromne`, `serial` (stále id), `seria` a `diel`. Obsadenie sa dopĺňa po 60 tituloch.
- `filmy.historia` je zoznam snímačov. Každý má atribút `profil` s id osoby v domácnosti a `pozeranie`
  so zoznamom záznamov. Záznam má `id` titulu, `kedy` v ISO 8601 s časovým pásmom a `pozicia` v sekundách.
  Záznam s `sukromne` nastaveným na true sa vynechá. Pri cudzej službe stačí `kedy` a názov v `sluzba`.
  Čítanie povoľte osobitne súhlasom `filmy_historia`. Oprávnenia k pôvodným snímačom nastavte aj v Home Assistante.
  Na pokračovanie musí televízor hlásiť id prehrávaného titulu a podporovať posun.

## Ako to vypnúť
Po odvolaní súhlasu vypnite modul príkazom `bin/domov modul vypni filmy` a potom spustite `bin/domov sprav 09-moduly`.
