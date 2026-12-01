# Vídeo viral ARAMATTI — Precificação na Reforma (ReTri)

**Arquivo final:** `ARAMATTI_reforma_viral.mp4`: vertical 1080×1920 (Reels/TikTok/Shorts), 30 fps, 50,8 s, áudio em −14 LUFS.
**Capa sugerida:** `capa.jpg`

## Roteiro (narração)
Voz feminina neural pt-BR (`pt-BR-ThalitaMultilingualNeural`, +7% de velocidade):

1. Em 2027, a sua margem pode encolher... e você nem vai perceber.
2. Chegam o IBS e a CBS. O PIS e a COFINS deixam de existir.
3. E o preço que funciona hoje pode não fechar a conta amanhã.
4. Foi pra isso que a Aramatti criou a Precificação na Reforma.
5. Você escolhe como compra e como vende... e vê, nota por nota, como é hoje e como fica.
6. Quanto volta de crédito. Quanto de imposto sai do preço. E quanto sobra de margem.
7. E o melhor: o preço exato pra manter a margem de hoje. Ano a ano, até 2032.
8. Não espere a reforma chegar pra descobrir.
9. Faça o diagnóstico Radar Aramatti, em aramatti.com.br (lido corrido: "Ara-matti ponto com ponto bê érre"). Leva cerca de três minutos, e sem documentos.
10. Entre em contato pelo Instagram ou WhatsApp para ter acesso ao nosso acompanhamento da Reforma Tributária.

Pronúncia: "Ara - Matti", lido como duas palavras (Á-ra MÁ-tti). A grafia "Ara Mátti" existe só no texto enviado à voz.

## Edição
| Tempo | Cena |
|---|---|
| 0–5 s | Gancho: "2027" em dourado, "ENCOLHER" encolhendo na tela |
| 5–9,6 s | IBS/CBS entram, PIS/COFINS riscados com o carimbo "EXTINTOS" |
| 9,6–12,7 s | Preço de hoje, com o carimbo "NÃO FECHA" |
| 12,7–16 s | Flash, logo ARAMATTI, título e selo ReTri |
| 16–33 s | Gravação do simulador com zooms, destaques dourados, números animados e legendas palavra a palavra |
| 33–35 s | "Não espere a Reforma chegar" (relógio animado) |
| 35–43 s | Cortina dourada e chamada final: Radar Aramatti, aramatti.com.br |
| 43–50,8 s | Contato: Instagram @aramattisolucoes e WhatsApp (67) 99664-6220, para o acompanhamento da Reforma Tributária |

Paleta da ARAMATTI, **sem azul-escuro**: creme/champanhe, degradês dourados (#8f5f10 → #c99a2e → #f6dc8a), texto em marrom café (#2e2012) e vermelho #a3271a só para perdas.
O logo usa a imagem enviada, com o nome trocado de azul-escuro para marrom café (`assets/logo_espresso.png`).
Fonte: Poppins, a mesma do site.

Números mostrados = exemplo da própria gravação do simulador (margem 40,7% → 39,3%; preço para manter a margem R$ 1.599,78).

## Como regenerar
```bash
./gerar.sh /caminho/gravacao_original.mp4
```
Para mudar texto ou voz, edite `src/narration.py`. O tempo das cenas e das legendas se ajusta sozinho pelos tempos das palavras (`src/timeline.py`).
A trilha e os efeitos são sintetizados em `src/music.py`, sem direitos autorais de terceiros.
