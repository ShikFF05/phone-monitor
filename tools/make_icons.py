from PIL import Image, ImageDraw

def make(size, path):
    img = Image.new("RGBA", (size, size), (11, 15, 20, 255))
    d = ImageDraw.Draw(img)
    # мягкое свечение
    for i in range(size // 2, 0, -1):
        alpha = int(6 * (1 - i / (size / 2)))
        d.ellipse([size/2 - i, size/2 - i, size/2 + i, size/2 + i], fill=(34, 197, 94, alpha))
    # пульс
    cx, cy = size / 2, size / 2
    r = size * 0.16
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(74, 222, 128, 255))
    # кардиограмма
    w = size * 0.62
    x0 = cx - w / 2
    y = cy
    pts = [(x0, y), (x0 + w * 0.18, y), (x0 + w * 0.28, y - size * 0.09),
           (x0 + w * 0.40, y + size * 0.09), (x0 + w * 0.52, y), (x0 + w, y)]
    d.line(pts, fill=(74, 222, 128, 255), width=max(2, size // 48), joint="curve")
    img.save(path)

make(192, r"D:\program\phone-monitor\web\icon-192.png")
make(512, r"D:\program\phone-monitor\web\icon-512.png")
print("icons ok")
