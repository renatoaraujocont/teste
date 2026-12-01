"""Linha do tempo do vídeo, ancorada nos tempos das palavras da narração."""
import json
import os

W, H, FPS = 1080, 1920, 30
VO = 0.30  # a narração entra 0,3 s depois do primeiro quadro
ALIASES = {"ara": "aramatti", "áramatti": "aramatti"}  # grafias usadas só para a pronúncia da voz


class Timeline:
    def __init__(self, words_path):
        raw = json.load(open(words_path))
        self.words = [(w["t"] + VO, w["d"], w["w"]) for w in raw]
        self._idx = {}
        for i, (_, _, w) in enumerate(self.words):
            key = ALIASES.get(w.lower(), w.lower())
            self._idx.setdefault(key, []).append(i)
        self.vo_end = self.words[-1][0] + self.words[-1][1]
        self.dur = round((self.vo_end + 1.9) * FPS) / FPS

        a = self.at
        self.T = T = {}
        T["B"] = a("chegam") - 0.12            # IBS/CBS
        T["C"] = a("e", 4) - 0.12              # "E o preço que funciona hoje"
        T["D"] = a("foi") - 0.10               # revelação da marca
        T["card"] = a("reforma", 1) + 0.32     # tela do simulador sobe
        T["E1"] = a("você", 2) - 0.10          # compra e venda
        T["E2"] = a("vê") - 0.20               # nota por nota
        T["F1"] = a("quanto", 1) - 0.20        # crédito
        T["F2"] = a("quanto", 2) - 0.20        # imposto
        T["F3"] = a("quanto", 3) - 0.28        # margem
        T["G"] = a("melhor") - 0.30            # preço para manter a margem
        T["H"] = a("ano", 1) - 0.20            # ano a ano
        T["I"] = a("espere") - 0.30            # não espere
        T["Iout"] = T["I"] - 0.05
        T["J"] = a("faça") - 0.22              # chamada final
        T["K"] = a("entre") - 0.30             # contato: Instagram / WhatsApp

    def at(self, word, n=1):
        return self.words[self._idx[word.lower()][n - 1]][0]

    def end_of(self, word, n=1):
        i = self._idx[word.lower()][n - 1]
        return self.words[i][0] + self.words[i][1]

    def sfx_events(self):
        """(tempo, tipo, volume) para a trilha de efeitos."""
        a, T = self.at, self.T
        ev = [
            (0.03, "impact", 0.9),
            (a("sua") - 0.08, "whoosh_s", 0.35),
            (a("encolher") + 0.12, "shrink", 0.5),
            (T["B"] - 0.08, "whoosh", 0.6),
            (a("ibs"), "pop", 0.6), (a("cbs"), "pop", 0.6),
            (a("pis"), "pop_lo", 0.5), (a("cofins"), "pop_lo", 0.5),
            (a("deixam") + 0.05, "swipe", 0.4), (a("deixam") + 0.25, "swipe", 0.4),
            (a("existir"), "thud", 0.7),
            (T["C"] - 0.12, "whoosh", 0.6),
            (a("fechar") + 0.1, "thud", 0.8),
            (T["D"] - 0.9, "riser", 0.45),
            (T["D"], "impact", 0.8), (T["D"] + 0.55, "shimmer", 0.45),
            (a("precificação") - 0.05, "whoosh_s", 0.4),
            (T["card"], "whoosh", 0.55),
            (T["E2"], "whoosh_s", 0.4), (a("nota", 1), "pop", 0.45),
            (T["F1"], "whoosh_s", 0.4), (a("volta") - 0.05, "pop", 0.55),
            (T["F2"], "whoosh_s", 0.4), (a("imposto") + 0.05, "pop", 0.55),
            (T["F3"], "whoosh_s", 0.4), (a("sobra") + 0.1, "ticks", 0.4),
            (T["G"], "whoosh_s", 0.4), (a("exato") - 0.02, "ticks", 0.35), (a("exato") + 0.55, "shimmer", 0.5),
            (T["H"], "whoosh_s", 0.4), (a("2032") - 0.05, "pop", 0.5),
            (T["Iout"] - 0.3, "whoosh", 0.6), (a("não", 2), "impact", 0.75),
            (T["J"] - 0.05, "whoosh", 0.6), (T["J"] + 0.25, "shimmer", 0.45),
            (a("aramatti", 3) - 0.05, "pop", 0.6),
            (a("três") - 0.1, "pop_lo", 0.45), (a("documentos") - 0.05, "pop_lo", 0.45),
            (T["K"] + 0.05, "whoosh", 0.55), (a("instagram") - 0.08, "pop", 0.55),
            (a("whatsapp") - 0.08, "pop", 0.55), (a("acompanhamento") - 0.05, "shimmer", 0.45),
        ]
        return sorted(ev)


def default_timeline(build_dir):
    return Timeline(os.path.join(build_dir, "words.json"))


if __name__ == "__main__":
    import sys
    tl = default_timeline(sys.argv[1])
    print("dur", tl.dur, "vo_end", round(tl.vo_end, 2))
    for k, v in tl.T.items():
        print(f"{k:5s} {v:6.2f}")
