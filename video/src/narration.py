"""Gera a narração em pt-BR (voz feminina neural) e os tempos de cada palavra.

Uso: python3 src/narration.py <pasta_saida>
Saída: narration.mp3 + words.json
"""
import asyncio, json, os, ssl, sys
import edge_tts
import edge_tts.communicate as ec

VOICE = "pt-BR-ThalitaMultilingualNeural"
RATE = "+7%"
PITCH = "+0Hz"

# Pronúncia: "Ara - Matti", lido como duas palavras (Á-ra MÁ-tti), sem ênfase no "ti" final.
# A grafia só existe no texto enviado à voz; na tela continua "ARAMATTI".
PRONUNCIA = {"Aramatti": "Ara Mátti", "aramatti": "Ara Mátti"}

# Roteiro (cada linha vira uma frase; reticências criam pausas naturais)
SCRIPT = [
    "Em 2027, a sua margem pode encolher... e você nem vai perceber.",
    "Chegam o IBS e a CBS. O PIS e a COFINS deixam de existir.",
    "E o preço que funciona hoje pode não fechar a conta amanhã.",
    "Foi pra isso que a Aramatti criou a Precificação na Reforma.",
    "Você escolhe como compra e como vende... e vê, nota por nota, como é hoje e como fica.",
    "Quanto volta de crédito. Quanto de imposto sai do preço. E quanto sobra de margem.",
    "E o melhor: o preço exato pra manter a margem de hoje. Ano a ano, até 2032.",
    "Não espere a reforma chegar pra descobrir.",
    "Faça o diagnóstico Radar Aramatti, em aramatti, ponto, com, ponto, bê érre. Leva cerca de três minutos, e sem documentos.",
    "Entre em contato pelo Instagram ou WhatsApp para ter acesso ao nosso acompanhamento da Reforma Tributária.",
]

if hasattr(ec, "SSL_CTX") and os.path.exists("/root/.ccr/ca-bundle.crt"):
    ec.SSL_CTX = ssl.create_default_context(cafile="/root/.ccr/ca-bundle.crt")


async def main(out):
    os.makedirs(out, exist_ok=True)
    text = " ".join(SCRIPT)
    for escrito, falado in PRONUNCIA.items():
        text = text.replace(escrito, falado)
    kw = dict(rate=RATE, pitch=PITCH, boundary="WordBoundary")
    if os.environ.get("HTTPS_PROXY"):
        kw["proxy"] = os.environ["HTTPS_PROXY"]
    c = edge_tts.Communicate(text, VOICE, **kw)
    words = []
    with open(os.path.join(out, "narration.mp3"), "wb") as f:
        async for ch in c.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append({"t": ch["offset"] / 1e7, "d": ch["duration"] / 1e7, "w": ch["text"]})
    json.dump(words, open(os.path.join(out, "words.json"), "w"), ensure_ascii=False, indent=1)
    print(f"{len(words)} palavras, fim em {words[-1]['t'] + words[-1]['d']:.2f}s")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
