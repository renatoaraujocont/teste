"""Prepara os assets visuais a partir das imagens enviadas.

- logo_espresso.png: logo ARAMATTI com o texto azul-escuro trocado por marrom café
- logo_feather.png: mesma imagem com bordas esfumadas (para pousar no fundo creme)
- retri_badge.png: recorte do logo ReTri da tela do app
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
A = os.path.join(HERE, "..", "assets")
ESP = np.array([46, 32, 18], dtype=np.float32)  # marrom café (substitui o azul-escuro)

logo = np.asarray(Image.open(os.path.join(A, "aramatti_logo_original.jpg")).convert("RGB")).astype(np.float32)
h, w, _ = logo.shape
y0, y1 = 690, 975  # faixa do nome ARAMATTI + slogan
band = logo[y0:y1]
r, g, b = band[..., 0], band[..., 1], band[..., 2]
lum = 0.299 * r + 0.587 * g + 0.114 * b
not_gold = (r - b) < 45
bright = lum > 225
bg = np.median(band[bright & not_gold], axis=0)
lum_bg = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
lum_ink = 16.0
a = np.clip((lum_bg - lum) / (lum_bg - lum_ink), 0, 1)
a = np.where(not_gold, a, 0)[..., None]
# onde há tinta, reconstrói: fundo estimado*(1-a) + café*a (evita franja azulada)
band_new = np.where(a > 0.02, bg * (1 - a) + ESP * a, band)
logo[y0:y1] = band_new
out = Image.fromarray(np.clip(logo, 0, 255).astype(np.uint8))
out.save(os.path.join(A, "logo_espresso.png"))

# versão com bordas esfumadas (máscara elíptica suave)
mask = Image.new("L", (w, h), 0)
d = ImageDraw.Draw(mask)
d.ellipse([90, 120, w - 90, h - 120], fill=255)
mask = mask.filter(ImageFilter.GaussianBlur(70))
feather = out.convert("RGBA")
feather.putalpha(mask)
feather.save(os.path.join(A, "logo_feather.png"))

# selo ReTri recortado da tela do app (logo + slogan), cantos arredondados
retri = Image.open(os.path.join(A, "retri_tela.jpg")).convert("RGB")
crop = retri.crop((150, 455, 1110, 945))
m = Image.new("L", crop.size, 0)
ImageDraw.Draw(m).rounded_rectangle([0, 0, crop.size[0] - 1, crop.size[1] - 1], radius=60, fill=255)
badge = crop.convert("RGBA")
badge.putalpha(m)
badge.save(os.path.join(A, "retri_badge.png"))
print("ok", bg, out.size, badge.size)
