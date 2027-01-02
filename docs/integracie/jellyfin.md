# Jellyfin

## Na čo to je
Jellyfin je domáci server s vašimi filmami, seriálmi a hudbou. Home Assistant cez integráciu Jellyfin prehliada jeho knižnicu a
vidí prehrávače, na ktorých beží aplikácia Jellyfin. Dom z nej vie navrhnúť a pustiť film ([kniznica_filmov.md](kniznica_filmov.md)).

## Čo potrebujete
- Server Jellyfin v domácej sieti a na ňom používateľa pre Home Assistant, ktorý vidí len spoločnú knižnicu.
- Televízor v Home Assistante, ktorý vie filmy z Jellyfinu prehrať, a zapnutý modul `tv`.
- Súhlas `filmy`.

## Postup pre človeka
1. V Jellyfine vytvorte používateľa pre Home Assistant a dajte mu prístup len ku knižniciam bez súkromných videí.
2. V Home Assistante pridajte integráciu Jellyfin a zadajte adresu servera, napríklad `http://192.0.2.50:8096`, a tohto
   používateľa. Heslo ostáva v integrácii.
3. V Home Assistante v časti Médiá overte, že filmy vidíte a dajú sa pustiť na hlavnom televízore.
4. Ďalej podľa [kniznica_filmov.md](kniznica_filmov.md): rola `filmy.kniznica` a `bin/domov suhlas filmy ano`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Integráciu nepridáva, heslo nepýta. O súhlasy `filmy`, `filmy_historia` a `filmy_ai` sa len opýta.

## Nastavenie v Redimo Domov
Rola `filmy.kniznica` je prehrávač Jellyfinu, ktorý v Home Assistante ukazuje knižnicu. Hlavný televízor je prvý v
`tv.televizory`. Ostatné voľby opisuje [modul Filmy](../../jadro/moduly/filmy/NAVOD.md).

## Ako overíte, že to funguje
Povedzte „Čo si dnes pozrieme?“ a potom „Pusti ten prvý“.

## Časté chyby
- **Nič neponúkne:** chýba rola `filmy.kniznica` alebo súhlas `filmy`, alebo používateľ nevidí žiadnu knižnicu.
- **Film sa nepustí:** televízor nevie prehrať film z Jellyfinu. Na televízore nainštalujte aplikáciu Jellyfin a použite jej
  prehrávač, ak ho Home Assistant ukáže.
- **Vidí súkromné videá:** zúžte prístup používateľa v Jellyfine.

## Ako to odpojiť a vymazať
Postupujte podľa [kniznica_filmov.md](kniznica_filmov.md), potom integráciu Jellyfin v Home Assistante zmažte a používateľa pre
Home Assistant v Jellyfine odstráňte.

## Súkromie a čo odchádza von
Knižnica ostáva na vašom serveri. Tituly z nej dom ponúka a púšťa len so súhlasom `filmy`. Históriu pozerania dom číta len so súhlasom `filmy_historia`. So súhlasom `filmy_ai` pošle AI
najviac 40 názvov s rokom. Obrázky a popisy filmov si Jellyfin sťahuje z internetu podľa svojho nastavenia.

## Oficiálna dokumentácia
- https://jellyfin.org/docs/
- https://www.home-assistant.io/integrations/jellyfin/

## Overené
Modul Filmy s Jellyfinom: zatiaľ neoverené na zariadení.
