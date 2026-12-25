# Ráno a večer

## Čo to robí
- **Ráno** po vypnutí budíka alebo na „dobré ráno“ povie pozdrav, meniny, počasie, dnešné udalosti a čo ostalo
  otvorené. S modulom Pamäť a pripomienky aj dnešné narodeniny a iné domáce termíny. Raz za deň, každé ráno trochu inak. Cez
  víkend, sviatok a voľno povie najviac tri veci. Kalendár alebo počasie, ktoré sa nepodarilo prečítať, pomenuje. Keď v tej istej
  izbe zvoní ešte niekomu neskôr, počká na jeho budík.
- **Na dobrú noc** zhasne svetlá okrem nočných, zastaví hudbu a televízor, povie, čo je otvorené a kedy zazvoní budík,
  a zapne tichý režim do rána. Dom odvtedy vie, že sa spí, a nočné kúrenie nečaká.
- **Večer vopred** pripomenie zajtrajší program, počasie a budík a povie, že je sviatok a budík nezazvoní. Keď na zajtra nič
  nie je, mlčí. Kalendár, v ktorom inak niečo býva a teraz sa nedá prečítať, spomenie raz.

Nič nezamyká a alarm nezapína. Keď alarm máte a nie je zapnutý, len to povie.

## Čo povedať
„Dobré ráno.“ „Zopakuj ráno.“ „Dobrú noc.“ „Ideme spať.“

Dobrá noc platí pre celý dom, nech ju povie ktokoľvek a kdekoľvek.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Večer pripomenúť zajtrajšok | zapne večerné pripomenutie | zapnuté |
| Zajtrajšok pripomenúť o | kedy ho povie | 19:00 |
| Cez víkend, sviatok a voľno povedať ráno menej | voľno je celodenná udalosť „Voľno“ alebo „Dovolenka“ | zapnuté |
| Čítať aj osobné kalendáre | nahlas číta aj udalosti jednotlivcov; počuje ich každý, kto je nablízku | vypnuté |

Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti:

| Rola | Čo doň patrí |
|---|---|
| `kalendar.rodina` | spoločné kalendáre domácnosti |
| `kalendar.osobne` | osobné kalendáre; čítajú sa len po zapnutí |
| `pocasie.domov` | predpoveď počasia pre váš dom |
| `svetla.nocne` | čo má po dobrej noci ostať svietiť |
| `svetla.nezhasinat` | čo sa nemá zhasínať nikdy, napríklad akvárium |
| `media.vypnut_v_noci` | reproduktory a televízory, ktoré sa majú na noc zastaviť |
| `dom.nehlasit` | čo smie ostať otvorené alebo zapnuté; platí naraz pre dobrú noc, odchod aj dohľad |

Otvorené dvere a okná pozná sám zo snímačov v Home Assistante.

## Keď to nejde
- **Po budíku nič nepovedal, ale prišla správa do telefónu:** ešte bola noc alebo tichý režim. Povedzte „dobré ráno“.
  Koniec noci si nastavíte pri položke Noc do.
- **Chýba počasie alebo udalosti:** na ten deň nič nie je, alebo dom nemá kalendár či predpoveď v profile. Čo sa nepodarilo
  prečítať, to povie. V Home Assistante potom skontrolujte prihlásenie do kalendára.
- **Niečo po dobrej noci nezhaslo alebo hrá ďalej:** dom to povie. Skontrolujte, či je zariadenie zapojené a na Wi-Fi.
- **Hlási dvere, ktoré sú stále otvorené:** dajte ich agentovi do `dom.nehlasit`.
- **Meniny nesedia:** povedzte to svojmu agentovi, kalendár menín je súčasť modulu.

## Ako to vypnúť
`bin/domov modul vypni rano_vecer` a potom `bin/domov sprav 09-moduly`. Ak je práve nočný tichý režim, vypnite ho
vetou „vypni tichý režim“.
