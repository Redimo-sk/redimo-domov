#!/usr/bin/env python3
"""Nastavenie brány modelov (LiteLLM) podľa účtov AI, ktoré má domácnosť v trezore.

  kardea_brana_config.py zapis    zapíše nastavenie, vypíše „zmenené“ alebo „nezmenené“
  kardea_brana_config.py over     nič nemení; 0 = nastavenie zodpovedá účtom v trezore, 1 = nezodpovedá. Druhý riadok je JSON
                                  zoznam: čo o ktorom účte ukázala posledná skúška
  kardea_brana_config.py skuska   účtu, ktorý s dnešným kľúčom ešte neodpovedal, pošle jednu krátku otázku a krátky text pre
                                  pamäť. Stojí to zlomok centa, platí to účet domácnosti
  kardea_brana_config.py zostav   nastavenie len vypíše

Program pozná iba mená kľúčov účtov a kedy boli vložené (`domov-trezor zoznam`), hodnotu žiadneho nečíta. V nastavení sú
odkazy os.environ/MENO, hodnoty dostane až služba LiteLLM. JSON je zároveň platný YAML.
"""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

CIEL = "/opt/kardea/litellm/config.yaml"
TREZOR = "/usr/local/sbin/domov-trezor"
BRANA = "http://127.0.0.1:4000"
KLUC_BRANY = "/etc/kardea/litellm_key"
SKUSKY = "/var/lib/kardea/ucty_ai.json"        # ako dopadla skúška účtov; z kľúča je v ňom len čas, kedy ho človek vložil
PAMAT = "kardea-embed"
# Kontrola, že asistentka netvrdí, čo neurobila. LiteLLM ju hľadá v priečinku nastavenia, prenáša ju tam krok 05-ucty.
PRAVDA = "kardea_brana_pravda.kontrola"
# Koľko čo stálo a mesačný strop. Je prvý, lebo po strope sa poskytovateľovi už nič nepošle.
STROP = "kardea_brana_strop.strop"

# Poradie rozhoduje: prvý účet v trezore je hlavný, ďalšie sú záloha.
# Kľúč v trezore: (meno pre človeka, model pre každú úlohu).
POSKYTOVATELIA = {
    "MISTRAL_API_KEY": ("Mistral", {
        "kardea-auto": "mistral/mistral-large-latest", "kardea-hlbka": "mistral/mistral-large-latest",
        "kardea-stt": "mistral/voxtral-mini-latest", PAMAT: "mistral/mistral-embed"}),
    "ANTHROPIC_API_KEY": ("Anthropic", {
        "kardea-auto": "anthropic/claude-haiku-5-5", "kardea-hlbka": "anthropic/claude-sonnet-5-6"}),
    "OPENAI_API_KEY": ("OpenAI", {
        "kardea-auto": "openai/gpt-5.4-mini", "kardea-hlbka": "openai/gpt-5.6",
        "kardea-stt": "openai/gpt-4o-mini-transcribe", PAMAT: "openai/text-embedding-3-small"}),
    "GEMINI_API_KEY": ("Google", {
        "kardea-auto": "gemini/gemini-3.5-flash-lite", "kardea-hlbka": "gemini/gemini-3.6-flash",
        "kardea-stt": "openai/gemini-transcribe-1", PAMAT: "gemini/gemini-embedding-2"}),
}
# Prepis cez Google táto verzia LiteLLM nevie. Jeho model preto ukazuje späť na bránu, na cestu z kardea_brana_google.py.
GOOGLE = "kardea_brana_google.google"
CEZ_BRANU = {"openai/gemini-transcribe-1": {
    "api_base": "http://127.0.0.1:4000/kardea/google", "api_key": "os.environ/LITELLM_MASTER_KEY"}}
# Úloha: (časový strop v sekundách, druh modelu).
ULOHY = {"kardea-auto": (12, None), "kardea-hlbka": (60, None),
         "kardea-stt": (15, "audio_transcription"), PAMAT: (30, "embedding")}
# Horná cena jednej odpovede pre mesačný strop (kardea_brana_strop.py): dolárov, za koľko začatých znakov otázky, pri prepise
# bajtov nahrávky (desať sekúnd), a najdlhšia odpoveď. Odloží sa pred otázkou a ostane zarátaná, keď LiteLLM cenu modelu nepozná.
# Má byť vyššia než skutočná cena ktoréhokoľvek účtu. Pri zmene modelov ju porovnajte s cenníkmi.
HORNA_CENA = {"kardea-auto": (0.15, 100_000, 8192), "kardea-hlbka": (0.4, 100_000, 16384),
              "kardea-stt": (0.001, 320_000, 0), PAMAT: (0.001, 5_000, 0)}
BEZ_UCTU = "Rozhovor zatiaľ nie je zapnutý. Zariadenia ovládať môžete."
# Posledná záloha rozhovoru: keď neodpovie žiadny účet, brána povie túto vetu a nič to nestojí. Pri jedinom účte ju
# kardea_brana_strop.py spresní dôvodom, pri viacerých by sa dôvody miešali.
VETA = "-veta"
NEODPOVEDA = "Umelá inteligencia práve neodpovedá. Skúste to o chvíľu. Povely v dome fungujú ďalej."
# Kód, ktorým brána odpovie na skúšku účtu: (prečo neodpovedal, čo s tým).
KREDIT = ("lebo nemá kredit alebo dosiahol svoj limit", "Doplňte kredit alebo zvýšte limit na stránke poskytovateľa.")
DOVODY = {401: ("lebo poskytovateľ neprijal jeho kľúč",
                "Vytvorte u poskytovateľa nový kľúč a v konzole stroja mozog zadajte domov-trezor vloz {kluc}."),
          402: KREDIT, 429: KREDIT, 503: ("lebo poskytovateľ je nedostupný", "Skúste to neskôr.")}
INY_DOVOD = ("lebo poskytovateľ skúšku odmietol",
             "Pozrite sa na stránke poskytovateľa, či je účet aktívny a či smie používať modely AI.")
NEVIE_SA = 423                                 # brána skúšku neposlala, napríklad sa minula mesačná suma
# Prirodzený hlas: tri hlasy na výber a hotová požiadavka, do ktorej Home Assistant doplní vetu a hlas. Prvý účet v poradí má
# prednosť. Brána ju len prepustí a pridá kľúč účtu, preto zvuk ide prúdom a dom začne hovoriť skôr, než je veta celá. Google bez
# `store` ukladá každú požiadavku na 55 dní. Mistral slovenský hlas nemá, jeho hlasy si nechajú svoj prízvuk. OpenAI hlasové
# modely 6. 1. 2027 vypína a Anthropic ich nemá.
HLASY = {
    "GEMINI_API_KEY": {
        "prizvuk": False, "cesta": "/gemini/v1beta/interactions", "hlavicky": {"x-pass-api-revision": "2026-05-20"},
        "hlasy": {"Sulafat": "Sulafat", "Aoede": "Aoede", "Kore": "Kore"},
        "telo": {"model": "gemini-3.8-flash-lite-tts", "store": False, "stream": True, "response_format": {"type": "audio"},
                 "generation_config": {"speech_config": [{"voice": "{hlas}"}]},
                 "input": [{"type": "user_input", "content": [{"type": "text", "text": "{veta}", "annotations": [{
                     "type": "speech_metadata", "style": "warm, calm and natural, native Slovak pronunciation"}]}]}]}},
    "MISTRAL_API_KEY": {
        "prizvuk": True, "cesta": "/mistral/v1/audio/speech", "hlavicky": {},
        "hlasy": {"Olivia": "voice_3146", "Irina": "voice_3155", "Elena": "voice_483"},
        "telo": {"model": "voxtral-mini-tts-3-0", "stream": True, "input": "{veta}", "voice_id": "{hlas}", "language": "sk",
                 "response_format": "wav"}}}


def vlozene() -> dict:
    """Aktívne položky trezora a kedy ich človek vložil. Podľa času sa pozná vymenený kľúč."""
    hotovo = subprocess.run([TREZOR, "zoznam"], capture_output=True, text=True, encoding="utf-8", timeout=30)
    if hotovo.returncode != 0:
        raise RuntimeError("trezor sa nepodarilo prečítať: " + hotovo.stderr.strip()[:200])
    riadky = (r.split() for r in hotovo.stdout.splitlines())
    return {r[0]: " ".join(r[1:-1]) for r in riadky if len(r) >= 2 and r[-1] == "aktívny"}


def _model(meno: str, model: str, kluc: str, uloha: str) -> dict:
    cas, druh = ULOHY[uloha]
    zaznam = {"model_name": meno, "litellm_params": {
        "model": model, "api_key": f"os.environ/{kluc}", "timeout": cas, "stream_timeout": 6 if uloha == "kardea-auto" else cas, **CEZ_BRANU.get(model, {})},
        "model_info": dict(zip(("strop_dolarov", "strop_za", "strop_vystup"), HORNA_CENA[uloha]))}
    if druh is None:
        zaznam["model_info"]["ucet"] = POSKYTOVATELIA[kluc][0]
    if druh:
        zaznam["model_info"]["mode"] = druh
    return zaznam


def _veta(meno: str, text: str) -> dict:
    """Model, ktorý nikam nevolá, brána zaň odpovie pevnou vetou."""
    return {"model_name": meno, "litellm_params": {"model": "openai/bez-uctu", "api_key": "bez-uctu", "mock_response": text}}


def model_pamate(nastavenie: dict | None) -> set:
    return {z["litellm_params"].get("model") for z in (nastavenie or {}).get("model_list", []) if z["model_name"] == PAMAT}


def hlas(nastavenie: dict) -> dict | None:
    """Prirodzený hlas cez účet, ktorý brána naozaj používa, aj s menom účtu, alebo None."""
    ucty = {z["litellm_params"].get("api_key") for z in nastavenie.get("model_list", [])}
    return next(({"ucet": POSKYTOVATELIA[kluc][0], **h} for kluc, h in HLASY.items() if f"os.environ/{kluc}" in ucty), None)


def rozhovor(nastavenie: dict) -> bool:
    """Je za voľným rozhovorom účet domácnosti, alebo len pevná odpoveď?"""
    return any(z["model_name"] == "kardea-auto" and "mock_response" not in z["litellm_params"] for z in nastavenie["model_list"])


def zostav(kluce, stare: dict | None = None) -> dict:
    """Nastavenie pre prítomné účty. `stare` je dnešné nastavenie, z neho sa drží model pamäte."""
    modely, zalohy = [], []
    for uloha in ULOHY:
        ponuka = [(k, m[uloha]) for k, (_, m) in POSKYTOVATELIA.items() if k in kluce and uloha in m]
        if uloha == PAMAT:
            # Čísla z rôznych modelov sa nedajú porovnať. Pamäť preto ostáva pri svojom modeli aj vtedy, keď jeho
            # účet zmizne: radšej nehľadá, než by hľadala zle. Zmena modelu znamená prepočítať celú pamäť.
            ponuka = [(k, m[PAMAT]) for k, (_, m) in POSKYTOVATELIA.items() if m.get(PAMAT) in model_pamate(stare)] or ponuka[:1]
        if uloha == "kardea-stt":
            ponuka = ponuka[:1]                         # zvuk ide len poskytovateľovi zo súhlasu prepis_uctom, zastúpi ho dom
        mena = [uloha if i == 0 else f"{uloha}-zaloha{i}" for i in range(len(ponuka))]
        modely += [_model(meno, model, kluc, uloha) for meno, (kluc, model) in zip(mena, ponuka)]
        if uloha in ("kardea-auto", "kardea-hlbka"):
            if ponuka:
                mena.append(uloha + VETA)
                modely.append({**_veta(mena[-1], NEODPOVEDA), "model_info": {"jediny_ucet": len(ponuka) == 1}})
            else:
                modely.append(_veta(uloha, BEZ_UCTU))
        if len(mena) > 1:
            zalohy.append({uloha: mena[1:]})
    return {
        "model_list": modely,
        # Pri chybe sa neopakuje, hneď odpovie záloha. V rozhovore je posledná veta, človek preto nepočuje anglickú chybu.
        "litellm_settings": {"drop_params": True, "num_retries": 0, "request_timeout": 60,
                             "fallbacks": zalohy, "telemetry": False,
                             "callbacks": [STROP, PRAVDA, *([GOOGLE] if "GEMINI_API_KEY" in kluce else [])]},
        "general_settings": {"master_key": "os.environ/LITELLM_MASTER_KEY"},
    }


def _text(nastavenie: dict) -> str:
    return json.dumps(nastavenie, ensure_ascii=False, indent=2) + "\n"


def zapis(cesta: str, text: str) -> None:
    """Zapíše nastavenie naraz, aby ho služba nikdy nevidela rozpísané."""
    fd, docasny = tempfile.mkstemp(dir=os.path.dirname(cesta), prefix=".config.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(docasny, 0o644)
        os.replace(docasny, cesta)
    except BaseException:
        os.unlink(docasny)
        raise


# --- odpovedá účet naozaj? ---

def modely_uctu(nastavenie: dict, kluc: str) -> dict:
    """Čím sa účet vyskúša: {"rozhovor": záznam modelu, "pamat": záznam modelu}. Čo cez neho nejde, to chýba."""
    jeho = [z for z in nastavenie["model_list"] if z["litellm_params"].get("api_key") == f"os.environ/{kluc}"]
    najdene = {co: next((z for z in jeho if z["model_name"].startswith(meno)), None)
               for co, meno in (("rozhovor", "kardea-auto"), ("pamat", PAMAT))}
    return {co: z for co, z in najdene.items() if z}


def _opytaj(co: str, model: str, kluc_brany: str) -> int:
    """Kód odpovede, 0 = nejde samotná brána. Bez záloh, inak by za odmietnutý účet odpovedal iný alebo veta."""
    telo = {"model": model, "disable_fallbacks": True, "metadata": {"redimo_domov": "skuska"}}
    if co == "pamat":
        cesta, telo["input"] = "/v1/embeddings", ["Ahoj."]
    else:
        cesta, telo["messages"], telo["max_tokens"] = "/v1/chat/completions", [{"role": "user", "content": "Ahoj."}], 16
    ziadost = urllib.request.Request(BRANA + cesta, json.dumps(telo).encode(), {
        "Authorization": "Bearer " + kluc_brany, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(ziadost, timeout=60) as odpoved:
            return odpoved.status
    except urllib.error.HTTPError as e:
        return e.code
    except (OSError, http.client.HTTPException):
        return 0


def _skusky() -> dict:
    try:
        with open(SKUSKY, encoding="utf-8") as f:
            dane = json.load(f)
        return dane if isinstance(dane, dict) else {}
    except (OSError, ValueError):               # bez výsledku sa účet len vyskúša znova
        return {}


def _kody(skuska, vlozeny: str, modely: dict) -> dict:
    """Výsledok skúšky, ak patrí k dnešnému kľúču a dnešným modelom, inak nič."""
    if not isinstance(skuska, dict) or skuska.get("vlozene") != vlozeny or skuska.get("modely") != _mena(modely):
        return {}
    kody = skuska.get("kody")
    return kody if isinstance(kody, dict) and all(isinstance(k, int) for k in kody.values()) else {}


def _mena(modely: dict) -> dict:
    return {co: z["litellm_params"]["model"] for co, z in modely.items()}


def vyskusaj(nastavenie: dict, kluce: dict) -> None:
    """Účet, ktorý s týmto kľúčom už odpovedal, sa znova neplatí. Odmietnutý áno, človek mu mohol doplniť kredit."""
    with open(KLUC_BRANY, encoding="utf-8") as f:
        kluc_brany = f.read().strip()
    vysledky = {k: v for k, v in _skusky().items() if k in kluce}
    for kluc in (k for k in POSKYTOVATELIA if k in kluce):
        modely = modely_uctu(nastavenie, kluc)
        if set(_kody(vysledky.get(kluc), kluce[kluc], modely).values()) == {200}:
            continue
        kody = {co: _opytaj(co, z["model_name"], kluc_brany) for co, z in modely.items()}
        if not {0, NEVIE_SA} & set(kody.values()):
            vysledky[kluc] = {"vlozene": kluce[kluc], "modely": _mena(modely), "kody": kody, "kedy": int(time.time())}
            zapis(SKUSKY, json.dumps(vysledky, ensure_ascii=False) + "\n")       # hneď, aby sa po prerušení neplatilo znova


def _stav_uctu(kluc: str, kody: dict) -> dict:
    ucet = f"Účet AI {POSKYTOVATELIA[kluc][0]}"
    if not kody:
        return {"co": f"{ucet} s dnešným kľúčom ešte nie je vyskúšaný, nevie sa teda, či odpovedá.", "priznaj": True,
                "rada": "Spustite krok 05-ucty. Keď je minutá mesačná suma na AI, vyskúša sa až po jej zvýšení."}
    zle = next((co for co in ("rozhovor", "pamat") if kody.get(co, 200) != 200), None)
    if zle is None:
        return {"co": f"{ucet} pri skúške odpovedal.", "rada": "", "priznaj": False}
    dovod, rada = DOVODY.get(503 if kody[zle] >= 500 else kody[zle], INY_DOVOD)
    co = (f"{ucet} pri skúške neodpovedal, {dovod}. Voľný rozhovor cez neho teraz nejde, povely v dome fungujú ďalej."
          if zle == "rozhovor" else f"{ucet} pri skúške odpovedal, text pre pamäť však nespracoval, {dovod}.")
    return {"co": co, "priznaj": True, "rada": rada.format(kluc=kluc) + " Potom spustite krok 05-ucty, účet sa vyskúša znova."}


def stav_uctov(nastavenie: dict, kluce: dict) -> list:
    """Čo o účtoch ukázala posledná skúška, vetami pre človeka. Nič neposiela."""
    vysledky = _skusky()
    return [_stav_uctu(k, _kody(vysledky.get(k), kluce[k], modely_uctu(nastavenie, k))) for k in POSKYTOVATELIA if k in kluce]


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("zapis", "over", "zostav", "skuska"):
        print("Použitie: kardea_brana_config.py zapis | over | zostav | skuska", file=sys.stderr)
        return 2
    try:
        kluce = vlozene()
        try:
            with open(CIEL, encoding="utf-8") as f:
                dnes = f.read()
        except FileNotFoundError:
            dnes = ""
        ma_byt = _text(zostav(kluce, json.loads(dnes) if dnes else None))
        ucty = [meno for kluc, (meno, _) in POSKYTOVATELIA.items() if kluc in kluce]
        if argv[0] == "zostav":
            print(ma_byt, end="")
        elif argv[0] == "over":
            caka = [meno for kluc, (meno, m) in POSKYTOVATELIA.items()
                    if m.get(PAMAT) in model_pamate(json.loads(ma_byt)) and kluc not in kluce]
            print("Účty AI: " + (", ".join(ucty) or "žiadny")
                  + (f". Pamäť čaká na účet {caka[0]}, s iným by sa musela celá prepočítať" if caka else ""))
            print(json.dumps(stav_uctov(json.loads(ma_byt), kluce), ensure_ascii=False))
            return 0 if dnes == ma_byt else 1
        elif argv[0] == "skuska":
            vyskusaj(json.loads(ma_byt), kluce)
        else:
            if dnes != ma_byt:
                zapis(CIEL, ma_byt)
            print("nezmenené" if dnes == ma_byt else "zmenené")
        return 0
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
        print(f"Nastavenie brány modelov sa nepodarilo spracovať: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
