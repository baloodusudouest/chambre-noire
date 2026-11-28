"""Fabrique les caméras simulées des tests (cam3.y4m : un tirage ; cam4.y4m : quatre) : python3 tools/fausse_camera.py /home/claude/e2e"""
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1440, 1080

def tirage(w, h, graine):
    r = np.random.default_rng(graine)
    y, x = np.mgrid[0:h, 0:w]
    img = np.stack([(x / w * 200 + 30), (y / h * 180 + 40), ((x + y) / (w + h) * 160 + 60)], -1)
    img += r.normal(0, 12, img.shape)
    t = Image.fromarray(np.clip(img, 0, 255).astype("uint8"))
    d = ImageDraw.Draw(t)
    for _ in range(8):
        a, b = r.integers(0, w), r.integers(0, h)
        d.ellipse([a, b, a + w // 5, b + h // 5], fill=tuple(int(v) for v in r.integers(0, 255, 3)))
    return t

def scene(rects):
    fond = Image.new("RGB", (W, H), (34, 88, 52))
    bruit = np.random.default_rng(1).normal(0, 4, (H, W, 3))
    fond = Image.fromarray(np.clip(np.asarray(fond, float) + bruit, 0, 255).astype("uint8"))
    for i, (x, y, w, h, ang) in enumerate(rects):
        t = tirage(w, h, i + 3).convert("RGBA").rotate(ang, expand=True, resample=Image.BICUBIC)
        fond.paste(t, (x, y), t)
    return fond.filter(ImageFilter.GaussianBlur(0.6))

def ecrire(chemin, img, n=60):
    a = np.asarray(img.convert("YCbCr"))
    Y = a[:, :, 0]
    U = a[::2, ::2, 1]; V = a[::2, ::2, 2]
    with open(chemin, "wb") as f:
        f.write(f"YUV4MPEG2 W{W} H{H} F15:1 Ip A1:1 C420jpeg\n".encode())
        for _ in range(n):
            f.write(b"FRAME\n"); f.write(Y.tobytes()); f.write(U.tobytes()); f.write(V.tobytes())

dossier = sys.argv[1]
ecrire(f"{dossier}/cam3.y4m", scene([(150, 110, 1120, 830, 3)]))
ecrire(f"{dossier}/cam4.y4m", scene([(90, 70, 520, 380, 0), (800, 80, 520, 380, 0), (90, 600, 520, 380, 0), (800, 600, 520, 380, 0)]))
