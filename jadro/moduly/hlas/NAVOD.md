# Hlásenia

## Čo to robí
Dom hlási v izbe alebo všade. V tichu bežné správy len píše. Hlásenia potrebujú aj ďalšie moduly.
- Po prvom rozhovore asistentka vysvetlí, že je umelá inteligencia (AI) a môže sa mýliť. Povie, čo si pamätá a kto to vypne. V ďalšej izbe sa raz predstaví ako AI. Novému členovi to napíše do telefónu.
- Keď hlasová jednotka chýba alebo nefunguje, ozve sa reproduktor izby. Bez internetu znie miestny hlas trochu inak.
- Ak jednotka počúva alebo odpovedá vyše dvoch minút, dom ju načíta znova najviac dvakrát za hodinu. Ak to nepomôže, napíše vám.
- Druhá správa počká najviac minútu, potom ju dom len napíše. Ak správa nikde nezaznie, napíše ju a v tichej izbe skúsi ešte raz (snímač Redimo Domov nezaznelo). Či ju niekto počul, nevie.
- Nebezpečenstvo hlási hneď aj v noci. Prerušenú správu napíše. Dospelý môže skriptom Stíšiť známu poruchu stíšiť len označenú poruchu. Nebezpečenstvo zaznie vždy.
- Podľa pohybu, vypínačov, televízora, hudby, hlasu a dverí dom odhaduje, či ešte niekto bdie. Kým ste hore, len podľa hodín nezhasne, nestíši ani neuberie teplo. Údaj sa neukladá ani neopúšťa dom.
- Meno vyberiete vy alebo asistentka. Budiace slovo závisí od jednotky a zmenou mena sa nemení. Na „Ako sa voláš?“ vám povie aj to, ako ju osloviť.

**Pred každým povelom ju oslovte**, aj keď sa po „Nastav budík“ spýta „Na koľkú?“.
Počúvanie po odpovedi je vypnuté. Po súhlase ho zapnete na stránke Domov pre každú izbu s overenou jednotkou a miestnym prepisom zvlášť. [Čo overiť a kam idú slová](../../../docs/UDAJE.md#čo-dostane-účet-ai).
Bez oslovenia môžete nadviazať otázkou. Povel sa nevykoná. Pri hudbe, televízore, práci či zvonení budíka treba nové oslovenie.
„Ticho“, „nič“ alebo „to je všetko“ ukončí rozhovor alebo vypne zvoniaci budík.

**Prirodzený hlas.** S účtom Google alebo Mistral povedzte po povolení „Predstav hlasy“ a vyberte si z troch hlasov. Dovtedy hovorí miestny. Google má prednosť, Mistral má v slovenčine prízvuk.
- Po `bin/domov suhlas prirodzeny_hlas ano` dostáva poskytovateľ text odpovedí a hlásení, najviac 30 000 znakov denne. Súhlas odvoláte slovom `nie`.
- Tisíc viet stojí dolár až dva. Po vyčerpaní mesačnej sumy na AI, bez internetu alebo po dvoch sekundách čakania vetu povie miestny hlas.
- Nebezpečenstvo hlási miestny hlas. Prirodzený ho zastúpi, len ak miestny nezaznie nikde v izbe.

**Rozhovor o dnešku.** Na „Mám si vziať dáždnik?“ či „Čo ma dnes čaká?“ asistentka odpovie podľa toho, čo vie. Čo nevie, prizná.
- Až po `bin/domov suhlas rozhovor_dnes ano` dostane AI s otázkou deň, sviatok, počasie, spoločný kalendár na dnes a zajtra a čo je otvorené. Súhlas odvoláte slovom `nie`.
- Len pri otázke z vlastného telefónu pridá dom aj to, kto je doma, a najviac päť zapamätaných viet. Pri hosťoch a hlasových jednotkách ich vynechá. Osobné kalendáre, opis a miesto udalosti neposiela nikdy.

## Čo povedať
„Ešte som hore.“ „Nechaj svietiť.“ Dom tri hodiny nič sám nezhasne ani nestíši. „Dobrú noc.“ Dom odvtedy vie, že sa spí.

„Dnes nezhasínaj.“ „Dnes ráno mi nič nehovor.“ „Dnes nekontroluj okná.“ „Čo máš dnes vypnuté?“ Rutiny sa vrátia o štvrtej
ráno. Vodu, dym, plyn a mráz dom stráži ďalej. „Čo spravíš v noci?“ „Čo spravíš zajtra ráno?“ „Čo by sa stalo, keby sme teraz
odišli?“ Pri skúške dom nič nezmení.

„Nové svetlo je v kuchyni.“ „Zaraď novú zásuvku do spálne.“ „Nové zariadenie nepoužívaj.“

„Zapni tichý režim.“ „Už hovor zase nahlas.“ „Ideme na dovolenku.“ „Vrátili sme sa z dovolenky.“
„Kto si?“ „Si človek?“ „Nahrávaš ma?“ „Kde sú moje slová?“ Odpovie aj bez internetu a podľa toho, čo dom naozaj používa.
„Odteraz sa voláš Iris.“ „Vyber si meno sama.“ Nové meno potvrdí správca v telefóne.
„Zopakuj to.“ „Čo si povedala?“ Povie znova, čo v tej izbe naposledy zaznelo, najviac desať minút staré.
„Nepočúvaj bez oslovenia“ vypne počúvanie po odpovedi vo všetkých izbách.
„Predstav hlasy.“ „Druhý hlas.“ „Hovor miestnym hlasom.“
„Vypni súhrn dňa.“ „Zapni súhrn dňa.“ Platí to pre rozhovor s AI, keď ste ho povolili.

„Odomkni predné dvere.“ „Otvor garáž.“ „Vypni alarm.“ „Zapni bojler.“ Toto dom nikdy neurobí sám. Pošle žiadosť do
telefónu, a až keď ju do minúty potvrdíte, vykoná ju. Hlasom sa potvrdiť nedá.
„Zamkni.“ „Zapni alarm.“ „Zatvor vodu.“ „Vypni bojler.“ Na toto potvrdenie netreba.

Oboje funguje, len keď to správca povolil v profile domácnosti (`citlive` v `domacnost.json`).

## Čo nastaviť
| Kde | Čo |
|---|---|
| Tichý režim | bežné správy dom len napíše, poplach hlási aj nahlas |
| Noc od, Noc do | v noci platí to isté; na začiatku je to od desiatej večer do šiestej ráno |
| Dovolenka | dom vie, že ste dlhšie preč; využívajú to ďalšie moduly |
| Hlas asistentky | miestny alebo jeden z troch prirodzených; vidíte to, až keď ste ich povolili |
| Rozhovor vie o dnešku | súhrn dňa pre AI sa ukáže až po povolení |

- Telefóny pre správy (`oznamenia.telefony` v `roly.json`). Ak chýbajú alebo správu neprijme žiadny, nájdete ju v aplikácii Home Assistant.
- Izby pre spoločné hlásenia (`hlasenia` v `miestnosti.json`). Poplach pri vode, dyme a plyne zaznie všade.
- Skutočné tlačidlo vnútri na potvrdenie bez telefónu (`potvrdenie.tlacidlo` v `roly.json`). V izbe musí byť hlasová jednotka alebo reproduktor, aby dom najprv povedal, čo sa otvorí a odkiaľ žiadosť prišla.

## Ako to vypnúť
`bin/domov modul vypni hlas` a potom `bin/domov sprav 09-moduly`. Moduly, ktoré hlásenia potrebujú, sa vypnú tiež.

## Pomoc a súkromie

- Pri ohrození volajte 112. Dom sám nikomu nevolá. Keď dostane prepis „horí“, „spadla som“ či „dedko nedýcha“,
  poradí zavolať aj bez internetu. Bez oslovenia nezačne počúvať. Na rozpoznanie sa pri núdzi nespoliehajte.
- Ak si želáte upozorniť blízkych, do roly `nudza.upozornit` vyberte ich telefóny a povoľte
  `bin/domov suhlas nudza_blizki ano`. Dostanú iba upozornenie bez prepisu. Doručenie nie je zaručené.
- „Máme hostí“ presmeruje súkromné hlásenia do nastavených telefónov domácnosti. Režim ukončíte vetou
  „hostia odišli“, sám skončí o štvrtej ráno. Dom rozpoznáva témy podľa slov, pri citlivej správe označte aj pole Súkromná správa.
- Pri filme počkajú bežné hlásenia do 21.55, zhrnutia do 22.45. Potom dom píše. Časy a prepínač odkladu nájdete
  v nastaveniach hlásení. Použijú sa prehrávače v role `media.film`, inak televízory. Prepínač Pracujem platí najviac osem hodín.
- Pre telefonát povoľte `bin/domov suhlas odklad_hovor ano`, do `roly.json` dajte snímač hovoru do roly
  `hovor.<id osoby>` a so súhlasom danej osoby zapnite jej prepínač v Home Assistante. Po dvoch hodinách dom prestane čakať.
  Oba súhlasy odvoláte rovnakým príkazom so slovom `nie`.
- Keď dve jednotky zachytia rovnakú vetu, dom sa ju pokúsi vybaviť raz. Do desiatich minút po povele povedzte
  v tej istej izbe „stále to nesvieti“ alebo „nefunguje to“. Dom znova prečíta stav zariadenia bez opakovania povelu.
