"""
Bot de patch notes do ROB RUN -> Discord (em pt-br)

Consulta os anúncios oficiais do ROB RUN na Steam, traduz os novos para
português do Brasil e posta no Discord através de um webhook.

Por padrão roda UMA vez e termina (ideal para o GitHub Actions).
Para rodar em loop no seu PC:  python robrun_patchnotes_bot.py --loop
Para testar (posta o último agora):  python robrun_patchnotes_bot.py --teste

A URL do webhook vem da variável de ambiente DISCORD_WEBHOOK_URL.
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from deep_translator import GoogleTranslator

# ---------------- CONFIGURAÇÃO ----------------
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "COLE_AQUI_A_URL_DO_WEBHOOK")
APP_ID = 4262460          # ID do ROB RUN na Steam
INTERVALO_MIN = 10        # de quantos em quantos minutos checar
SO_PATCH_NOTES = True     # False = posta qualquer anúncio oficial (inclui avisos de manutenção)
NOME_DO_BOT = "Rob Run • Patch Notes"
COR_EMBED = 0xE63946
ARQUIVO_ESTADO = Path(__file__).with_name("vistos.json")
# ------------------------------------------------

PALAVRAS_PATCH = ("patch", "update", "hotfix", "atualiza", "changelog", "notes")
TAGS_IGNORADAS = r"list|olist|u|strike|spoiler|quote|code|hr|table|tr|td|th|noparse|p|center"

tradutor = GoogleTranslator(source="auto", target="pt")


# ---------- Steam ----------
def buscar_noticias():
    r = requests.get(
        "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/",
        params={"appid": APP_ID, "count": 15, "maxlength": 0, "format": "json"},
        timeout=30,
    )
    r.raise_for_status()
    itens = r.json()["appnews"]["newsitems"]
    # só anúncios oficiais da desenvolvedora (ignora notícias de sites terceiros)
    return [i for i in itens if i.get("feedname") == "steam_community_announcements"]


def eh_patch(item):
    tags = item.get("tags") or []
    titulo = item["title"].lower()
    return "patchnotes" in tags or any(p in titulo for p in PALAVRAS_PATCH)


# ---------- Limpeza do texto da Steam (BBCode -> Markdown do Discord) ----------
def limpar(texto):
    t = texto.replace("\r", "")
    t = re.sub(r"\[img\].*?\[/img\]", "", t, flags=re.S | re.I)
    t = re.sub(r"\[previewyoutube[^\]]*\].*?\[/previewyoutube\]", "", t, flags=re.S | re.I)
    t = re.sub(r"\[h[1-6]\](.*?)\[/h[1-6]\]", r"\n**\1**\n", t, flags=re.S | re.I)
    t = re.sub(r"\[b\](.*?)\[/b\]", r"**\1**", t, flags=re.S | re.I)
    t = re.sub(r"\[i\](.*?)\[/i\]", r"\1", t, flags=re.S | re.I)
    t = re.sub(r"\[url=[^\]]*\](.*?)\[/url\]", r"\1", t, flags=re.S | re.I)
    t = re.sub(r"\[\*\]", "\n• ", t)
    t = re.sub(rf"\[/?(?:{TAGS_IGNORADAS})(?:=[^\]]*)?\]", "", t, flags=re.I)
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


# ---------- Tradução ----------
def traduzir_texto(txt):
    if not txt.strip():
        return txt
    for _ in range(3):  # tenta de novo se o tradutor falhar
        try:
            return tradutor.translate(txt) or txt
        except Exception:
            time.sleep(2)
    return txt  # se não conseguir, mantém o original


def traduzir_linha(linha):
    if not linha.strip():
        return linha
    bullet = linha.startswith("• ")
    corpo = linha[2:] if bullet else linha
    negrito = corpo.startswith("**") and corpo.endswith("**") and corpo.count("**") == 2
    corpo = corpo.replace("**", "")
    traduzido = traduzir_texto(corpo)
    if negrito:
        traduzido = f"**{traduzido}**"
    return ("• " if bullet else "") + traduzido


def traduzir(texto):
    return "\n".join(traduzir_linha(l) for l in texto.split("\n"))


# ---------- Discord ----------
def enviar(item, titulo_pt, texto_pt):
    if len(texto_pt) > 3900:
        texto_pt = texto_pt[:3900].rsplit("\n", 1)[0] + "\n\n… *(continua no link acima)*"
    payload = {
        "username": NOME_DO_BOT,
        "embeds": [
            {
                "title": titulo_pt[:250],
                "url": item["url"],
                "description": texto_pt,
                "color": COR_EMBED,
                "footer": {"text": "Tradução automática • Fonte: Steam"},
                "timestamp": datetime.fromtimestamp(item["date"], timezone.utc).isoformat(),
            }
        ],
    }
    r = requests.post(WEBHOOK_URL, json=payload, timeout=30)
    r.raise_for_status()


# ---------- Controle do que já foi postado ----------
def carregar_vistos():
    if ARQUIVO_ESTADO.exists():
        return set(json.loads(ARQUIVO_ESTADO.read_text()))
    return set()


def salvar_vistos(vistos):
    ARQUIVO_ESTADO.write_text(json.dumps(sorted(vistos)))


# ---------- Principal ----------
def checar(teste=False):
    primeira_vez = not ARQUIVO_ESTADO.exists()
    vistos = carregar_vistos()

    itens = buscar_noticias()
    if SO_PATCH_NOTES:
        itens = [i for i in itens if eh_patch(i)]

    # Na primeira execução só "memoriza" o que já existe, pra não spammar o canal
    if primeira_vez and not teste:
        salvar_vistos({i["gid"] for i in itens})
        print(f"Primeira execução: {len(itens)} posts antigos marcados como vistos. Aguardando novos.")
        return

    novos = itens[:1] if teste else [i for i in itens if i["gid"] not in vistos]

    if teste:
        vistos |= {i["gid"] for i in itens}

    for item in sorted(novos, key=lambda i: i["date"]):
        titulo_pt = traduzir_texto(item["title"])
        texto_pt = traduzir(limpar(item["contents"]))
        enviar(item, titulo_pt, texto_pt)
        vistos.add(item["gid"])
        salvar_vistos(vistos)
        print(f"Postado: {item['title']}")
        time.sleep(2)


def main():
    if "COLE_AQUI" in WEBHOOK_URL:
        sys.exit("Configure a variável DISCORD_WEBHOOK_URL com a URL do webhook.")

    if "--teste" in sys.argv:
        checar(teste=True)
        return

    if "--uma-vez" in sys.argv:  # usado na nuvem (GitHub Actions): checa uma vez e encerra
        checar()
        return

    if "--loop" in sys.argv:
        print(f"Bot ligado. Checando a cada {INTERVALO_MIN} min...")
        while True:
            try:
                checar()
            except Exception as e:
                print("Erro (vou tentar de novo no próximo ciclo):", e)
            time.sleep(INTERVALO_MIN * 60)

    checar()  # roda uma vez e termina


if __name__ == "__main__":
    main()
