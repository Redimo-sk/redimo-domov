#!/usr/bin/env python3
"""Nastavenie brány modelov (LiteLLM) podľa účtov AI, ktoré má domácnosť v trezore.

  kardea_brana_config.py zapis    zapíše nastavenie, vypíše „zmenené“ alebo „nezmenené“
  kardea_brana_config.py over     nič nemení; 0 = nastavenie zodpovedá účtom v trezore, 1 = nezodpovedá
  kardea_brana_config.py zostav   nastavenie len vypíše

Program pozná iba mená kľúčov (`domov-trezor zoznam`), hodnotu žiadneho nečíta. V nastavení sú
odkazy os.environ/MENO, hodnoty dostane až služba LiteLLM. JSON je zároveň platný YAML.
"""
import json
import os
import subprocess
import sys
import tempfile

CIEL = "/opt/kardea/litellm/config.yaml"
TREZOR = "/usr/local/sbin/domov-trezor"
PAMAT = "kardea-embed"
# Kontrola, že Kardea netvrdí, čo neurobila. LiteLLM ju hľadá v priečinku nastavenia, prenáša ju tam krok 05-ucty.
PRAVDA = "kardea_brana_pravda.kontrola"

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
}
# Úloha: (časový strop v sekundách, druh modelu).
ULOHY = {"kardea-auto": (25, None), "kardea-hlbka": (60, None),
         "kardea-stt": (15, "audio_transcription"), PAMAT: (30, "embedding")}
BEZ_UCTU = "Rozhovor zatiaľ nie je zapnutý. Zariadenia ovládať môžete."


def aktivne_kluce() -> set:
    """Mená aktívnych položiek trezora."""
    hotovo = subprocess.run([TREZOR, "zoznam"], capture_output=True, text=True, encoding="utf-8", timeout=30)
    if hotovo.returncode != 0:
        raise RuntimeError("trezor sa nepodarilo prečítať: " + hotovo.stderr.strip()[:200])
    riadky = (r.split() for r in hotovo.stdout.splitlines())
    return {r[0] for r in riadky if len(r) >= 2 and r[-1] == "aktívny"}


def _model(meno: str, model: str, kluc: str, uloha: str) -> dict:
    cas, druh = ULOHY[uloha]
    zaznam = {"model_name": meno, "litellm_params": {
        "model": model, "api_key": f"os.environ/{kluc}", "timeout": cas, "stream_timeout": cas}}
    if druh:
        zaznam["model_info"] = {"mode": druh}
    return zaznam


def model_pamate(nastavenie: dict | None) -> set:
    return {z["litellm_params"].get("model") for z in (nastavenie or {}).get("model_list", []) if z["model_name"] == PAMAT}


def zostav(kluce, stare: dict | None = None) -> dict:
    """Nastavenie pre prítomné účty. `stare` je dnešné nastavenie, z neho sa drží model pamäte."""
    modely, zalohy = [], []
    for uloha in ULOHY:
        ponuka = [(k, m[uloha]) for k, (_, m) in POSKYTOVATELIA.items() if k in kluce and uloha in m]
        if uloha == PAMAT:
            # Čísla z rôznych modelov sa nedajú porovnať. Pamäť preto ostáva pri svojom modeli aj vtedy, keď jeho
            # účet zmizne: radšej nehľadá, než by hľadala zle. Zmena modelu znamená prepočítať celú pamäť.
            ponuka = [(k, m[PAMAT]) for k, (_, m) in POSKYTOVATELIA.items() if m.get(PAMAT) in model_pamate(stare)] or ponuka[:1]
        mena = [uloha if i == 0 else f"{uloha}-zaloha{i}" for i in range(len(ponuka))]
        modely += [_model(meno, model, kluc, uloha) for meno, (kluc, model) in zip(mena, ponuka)]
        if len(mena) > 1:
            zalohy.append({uloha: mena[1:]})
        if not ponuka and uloha in ("kardea-auto", "kardea-hlbka"):
            modely.append({"model_name": uloha, "litellm_params": {
                "model": "openai/bez-uctu", "api_key": "bez-uctu", "mock_response": BEZ_UCTU}})
    return {
        "model_list": modely,
        # Pri chybe sa neopakuje, hneď odpovie záloha.
        "litellm_settings": {"drop_params": True, "num_retries": 0, "request_timeout": 60,
                             "fallbacks": zalohy, "telemetry": False, "callbacks": [PRAVDA]},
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


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("zapis", "over", "zostav"):
        print("Použitie: kardea_brana_config.py zapis | over | zostav", file=sys.stderr)
        return 2
    try:
        kluce = aktivne_kluce()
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
            return 0 if dnes == ma_byt else 1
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
