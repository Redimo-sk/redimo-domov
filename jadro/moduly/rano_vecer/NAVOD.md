# Ráno a večer

## Čo to robí
- **Ráno** po vypnutí budíka alebo na „dobré ráno“ povie pozdrav, meniny, počasie, dnešné udalosti a čo ostalo
  otvorené. Raz za deň, každé ráno trochu inak. Čo nevie, to nepovie.
- **Na dobrú noc** zhasne svetlá okrem nočných, zastaví hudbu a televízor, povie, čo je otvorené a kedy zazvoní budík,
  a zapne tichý režim do rána.
- **Večer vopred** môže pripomenúť zajtrajší program, počasie a budík. Na začiatku je to vypnuté.

Nič nezamyká a alarm nezapína. Keď alarm máte a nie je zapnutý, len to povie.

## Čo povedať
„Dobré ráno.“ „Zopakuj ráno.“ „Dobrú noc.“ „Ideme spať.“

Dobrá noc platí pre celý dom, nech ju povie ktokoľvek a kdekoľvek.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Večer pripomenúť zajtrajšok | zapne večerné pripomenutie | vypnuté |
| Zajtrajšok pripomenúť o | kedy ho povie | 19:00 |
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
- **Chýba počasie alebo udalosti:** dom ich práve nevie zistiť, alebo nemá kalendár či predpoveď v profile.
- **Niečo po dobrej noci nezhaslo alebo hrá ďalej:** dom to povie. Skontrolujte, či je zariadenie zapojené a na Wi-Fi.
- **Hlási dvere, ktoré sú stále otvorené:** dajte ich agentovi do `dom.nehlasit`.
- **Meniny nesedia:** povedzte to svojmu agentovi, kalendár menín je súčasť modulu.

## Ako to vypnúť
`bin/domov modul vypni rano_vecer` a potom `bin/domov sprav 09-moduly`. Ak je práve nočný tichý režim, vypnite ho
vetou „vypni tichý režim“.
