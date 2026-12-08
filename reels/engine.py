"""Silnik rolek AleOdlot: z listy scen (wideo/zdjęcie + napisy) robi pionowe MP4 1080x1920."""
import os, math, shutil, subprocess, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
HERE = os.path.dirname(os.path.abspath(__file__))
YELLOW, WHITE, ORANGE = (255, 214, 64), (255, 255, 255), (255, 122, 48)
XF = 0.3  # długość przejścia między scenami (s)


def font(weight, size):
    return ImageFont.truetype(os.path.join(HERE, "fonts", f"Inter-{weight}.otf"), size)


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


# ---------------- źródła obrazu ----------------
class VideoSrc:
    def __init__(self, path, dur, workdir, start=None):
        self.dir = tempfile.mkdtemp(dir=workdir)
        length = probe_duration(path)
        if start is None:
            start = max(0.0, min(length - dur - 0.3, length * 0.2))
        vf = f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},eq=saturation=1.12:contrast=1.04"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{start:.2f}", "-i", path,
                        "-t", f"{dur + 0.4:.2f}", "-vf", vf, "-q:v", "3",
                        os.path.join(self.dir, "%04d.jpg")], check=True)
        self.n = len(os.listdir(self.dir))
        if self.n == 0:
            raise RuntimeError(f"brak klatek z {path}")

    def frame(self, t):
        i = max(1, min(self.n, int(t * FPS) + 1))
        return Image.open(os.path.join(self.dir, f"{i:04d}.jpg")).convert("RGB")


class PhotoSrc:
    """Efekt Ken Burns: powolny zoom i przesunięcie."""
    def __init__(self, path, dur, z0=1.0, z1=1.12, fy0=0.5, fy1=0.5):
        from PIL import ImageEnhance
        im = Image.open(path).convert("RGB")
        im = ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.12)).enhance(1.04)
        s = max(W / im.width, H / im.height) * 1.15
        self.im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
        self.dur, self.z0, self.z1, self.fy0, self.fy1 = dur, z0, z1, fy0, fy1

    def frame(self, t):
        k = ease(t / self.dur) * 0.6 + min(1, t / self.dur) * 0.4
        z = (self.z0 + (self.z1 - self.z0) * k) / 1.15
        cw, ch = W / z, H / z
        fy = self.fy0 + (self.fy1 - self.fy0) * k
        cx, cy = self.im.width / 2, ch / 2 + (self.im.height - ch) * fy
        return self.im.resize((W, H), Image.BICUBIC, box=(cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))


def probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


# ---------------- napisy ----------------
def fit_font(text, weight, size, max_w=960):
    f = font(weight, size)
    while size > 40:
        b = f.getbbox(text)
        if b[2] - b[0] <= max_w:
            return f
        size -= 6
        f = font(weight, size)
    return f


def text_block(lines):
    """lines: [(tekst, weight, size, kolor, odstęp_po)] -> warstwa RGBA z miękkim cieniem."""
    pad = 60
    rows = []
    for txt, wgt, size, col, gap in lines:
        f = fit_font(txt, wgt, size)
        rows.append((txt, f, col, gap, f.getbbox(txt)))
    w = max(b[2] - b[0] for *_, b in rows) + pad * 2
    h = sum(b[3] - b[1] + g for _, _, _, g, b in rows) + pad * 2
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = pad
    for txt, f, col, gap, b in rows:
        x = (w - (b[2] - b[0])) / 2 - b[0]
        ImageDraw.Draw(sh).text((x, y - b[1] + 6), txt, font=f, fill=(0, 0, 0, 170))
        ImageDraw.Draw(lay).text((x, y - b[1]), txt, font=f, fill=col + (255,))
        y += b[3] - b[1] + gap
    sh = sh.filter(ImageFilter.GaussianBlur(14))
    sh.alpha_composite(lay)
    return sh


def pill(text, size, bg, fg, padx=70, h=None):
    f = font("Black", size)
    b = f.getbbox(text)
    h = h or int(size * 2.0)
    w = b[2] - b[0] + padx * 2
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=bg)
    d.text(((w - (b[2] - b[0])) / 2 - b[0], (h - (b[3] - b[1])) / 2 - b[1]), text, font=f, fill=fg)
    return im


def place(img, layer, cy, a, rise=50, scale=1.0):
    if a <= 0.01:
        return
    l = layer
    if scale != 1.0:
        l = l.resize((max(1, int(l.width * scale)), max(1, int(l.height * scale))), Image.BICUBIC)
    if a < 1:
        l = l.copy()
        l.putalpha(l.getchannel("A").point(lambda v: int(v * a)))
    img.alpha_composite(l, (int((W - l.width) / 2), int(cy - l.height / 2 + (1 - a) * rise)))


def _topgrad():
    g = np.zeros((H, W, 4), np.uint8)
    g[..., 3] = (np.clip(1 - np.arange(H) / 1100, 0, 1) ** 1.6 * 120).astype(np.uint8)[:, None]
    return Image.fromarray(g, "RGBA")


TOPGRAD = None


# ---------------- sceny ----------------
class Scene:
    def __init__(self, src, dur, kind="text", texts=None, tag=None, data=None):
        self.src, self.dur, self.kind, self.texts, self.tag, self.data = src, dur, kind, texts or [], tag, data or {}

    def draw(self, t):
        img = self.src.frame(t).convert("RGBA")
        if self.kind == "end":
            return self._end(img, t)
        if self.kind == "price":
            return self._price(img, t)
        img.alpha_composite(TOPGRAD)
        if self.tag is not None:
            place(img, self.tag, 300, ease((t - 0.05) / 0.35), rise=20)
        for layer, cy, tin in self.texts:
            a = min(ease((t - tin) / 0.35), 1 - ease((t - (self.dur - 0.15)) / 0.2))
            place(img, layer, cy, a)
        return img

    def _dark(self, img, t, amount=140):
        img.alpha_composite(Image.new("RGBA", (W, H), (8, 14, 40, int(amount * ease(t / 0.5)))))

    def _price(self, img, t):
        d = self.data
        self._dark(img, t, 120)
        place(img, d["l1"], 560, ease((t - 0.1) / 0.35))
        k = ease((t - 0.45) / 0.9)
        val = int(round(d["price"] * k))
        num = text_block([(f"{val:,}".replace(",", " ") + " zł", "Black", 190, YELLOW, 0)])
        pop = 1 + 0.07 * math.sin(min(1, max(0, (t - 1.35) / 0.3)) * math.pi)
        if t > 0.45:
            place(img, num, 800, 1.0, rise=0, scale=pop)
        place(img, d["l3"], 1000, ease((t - 1.3) / 0.35))
        return img

    def _end(self, img, t):
        d = self.data
        self._dark(img, t, 140)
        place(img, d["title"], 700, ease((t - 0.15) / 0.4))
        a = ease((t - 0.6) / 0.35)
        if a > 0.01:
            sc = 0.7 + 0.3 * min(1, a * 1.1) + (0.05 * math.sin((t - 1.6) * 5) if t > 1.6 else 0)
            place(img, d["pill"], 960, a, rise=0, scale=sc)
        place(img, d["sub"], 1110, ease((t - 1.0) / 0.4))
        return img


def render(scenes, out_path, audio_path=None):
    """scenes: lista Scene. Zapisuje MP4; zwraca długość w sekundach."""
    global TOPGRAD
    if TOPGRAD is None:
        TOPGRAD = _topgrad()
    starts, s = [], 0.0
    for sc in scenes:
        starts.append(s)
        s += sc.dur
    total = s
    n = int(round(total * FPS))
    tmp = out_path + ".tmp.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    if audio_path:
        cmd += ["-i", audio_path, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", tmp]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(n):
        T = f / FPS
        i = max(k for k in range(len(scenes)) if starts[k] <= T + 1e-9)
        t = T - starts[i]
        cur = scenes[i].draw(t)
        if i > 0 and t < XF:
            prev = scenes[i - 1].draw(scenes[i - 1].dur + t)
            k = ease(t / XF)
            z = 1.06 - 0.06 * k
            if z > 1.001:
                cw, ch = W / z, H / z
                cur = cur.resize((W, H), Image.BICUBIC, box=((W - cw) / 2, (H - ch) / 2, (W + cw) / 2, (H + ch) / 2))
            cur = Image.blend(prev, cur, k)
        p.stdin.write(cur.convert("RGB").tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg nie zapisał wideo")
    os.replace(tmp, out_path)
    return total
