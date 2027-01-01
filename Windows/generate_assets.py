"""Generate Clango's flagship luminous Spatial-Glass app icon (Explorer, Taskbar, Start menu, and in-app)."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter


def _squircle_mask(size: int, pad: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle([pad, pad, size - pad - 1, size - pad - 1], radius=radius, fill=255)
    return mask


def draw_flagship_icon(size: int = 1024, dev: bool = False) -> Image.Image:
    """Render a crisp, ultra-luminous Spatial Glass Clango icon (violet-obsidian + crystal mint/white mic)."""
    s = size * 2
    pad = int(s * 0.04)
    inner = s - pad * 2
    radius = int(inner * 0.24)

    # Palette: rich velvet indigo-obsidian base with electric violet + crystal emerald-aqua dual glow
    if not dev:
        top_rgb = (27, 19, 54)
        bot_rgb = (9, 24, 36)
        orb_a = (124, 77, 255)   # Electric violet (matches Spatial Frost #7C4DFF)
        orb_b = (16, 212, 162)   # Crystal mint-emerald
        mic_top = (255, 255, 255)
        mic_mid = (224, 247, 250)
        mic_bot = (110, 231, 183)
        wave_rgb = (167, 139, 250)
    else:
        top_rgb = (14, 28, 52)
        bot_rgb = (7, 18, 34)
        orb_a = (56, 189, 248)
        orb_b = (99, 102, 241)
        mic_top = (255, 255, 255)
        mic_mid = (224, 242, 254)
        mic_bot = (56, 189, 248)
        wave_rgb = (125, 211, 252)

    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    mask = _squircle_mask(s, pad, radius)

    # 1. Velvet vertical gradient base (fast 4px block fill, downsampled later with Lanczos)
    bg = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    px = bg.load()
    for y in range(pad, s - pad, 4):
        vy = (y - pad) / float(inner)
        r = int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * vy)
        g = int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * vy)
        b = int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * vy)
        c = (r, g, b, 255)
        for yy in range(y, min(s - pad, y + 4)):
            for xx in range(pad, s - pad):
                px[xx, yy] = c

    # 2. Dual luminous spatial orbs inside the glass tile
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([int(s * -0.05), int(s * -0.08), int(s * 0.72), int(s * 0.68)], fill=(*orb_a, 185))
    gd.ellipse([int(s * 0.28), int(s * 0.36), int(s * 1.08), int(s * 1.12)], fill=(*orb_b, 165))
    gd.ellipse([int(s * 0.24), int(s * 0.20), int(s * 0.76), int(s * 0.72)], fill=(255, 255, 255, 42))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=int(s * 0.14)))
    bg = Image.alpha_composite(bg, glow)

    # 3. Diagonal frosted glass specular sheen across upper-left
    sheen = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen)
    sd.ellipse([int(s * -0.22), int(s * -0.28), int(s * 0.96), int(s * 0.44)], fill=(255, 255, 255, 58))
    sheen = sheen.filter(ImageFilter.GaussianBlur(radius=int(s * 0.04)))
    bg = Image.alpha_composite(bg, sheen)

    canvas.paste(bg, (0, 0), mask)

    # 4. Crisp two-layer glass bezel rim
    rim = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rw = max(6, int(s * 0.015))
    rd.rounded_rectangle(
        [pad + rw // 2, pad + rw // 2, s - pad - rw // 2 - 1, s - pad - rw // 2 - 1],
        radius=radius,
        outline=(255, 255, 255, 118),
        width=rw,
    )
    canvas = Image.alpha_composite(canvas, rim)

    # Subtle bottom-inner mint rim
    rim2 = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    rd2 = ImageDraw.Draw(rim2)
    off = int(rw * 1.5)
    rd2.rounded_rectangle(
        [pad + off, pad + off, s - pad - off, s - pad - off],
        radius=max(12, radius - rw),
        outline=(*orb_b, 85),
        width=max(3, int(s * 0.008)),
    )
    canvas = Image.alpha_composite(canvas, rim2)

    # 5. Subtle twin acoustic soundwave arcs flanking the mic capsule
    mcx = s // 2
    cap_y_mid = int(s * 0.39)
    wave_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wave_layer)
    for rad_frac, alpha_v, thick_frac in ((0.275, 155, 0.022), (0.355, 92, 0.018)):
        rx = int(s * rad_frac)
        ry = int(s * rad_frac * 0.92)
        tw = max(4, int(s * thick_frac))
        bbox = [mcx - rx, cap_y_mid - ry, mcx + rx, cap_y_mid + ry]
        wd.arc(bbox, start=150, end=210, fill=(*wave_rgb, alpha_v), width=tw)
        wd.arc(bbox, start=-30, end=30, fill=(*orb_b, alpha_v), width=tw)
    canvas = Image.alpha_composite(canvas, wave_layer)

    # 6. Bold, ultra-legible sculptural microphone silhouette
    cap_w = int(s * 0.27)
    cap_h = int(s * 0.395)
    cap_x0 = mcx - cap_w // 2
    cap_x1 = mcx + cap_w // 2
    cap_y0 = int(s * 0.185)
    cap_y1 = cap_y0 + cap_h

    stroke = int(s * 0.068)
    arc_pad = int(s * 0.102)
    arc_x0 = cap_x0 - arc_pad
    arc_x1 = cap_x1 + arc_pad
    arc_y0 = int(s * 0.34)
    arc_y1 = int(s * 0.695)
    arm_y = (arc_y0 + arc_y1) // 2
    r_cap = stroke // 2
    left_x = arc_x0 + r_cap
    right_x = arc_x1 - r_cap

    stem_top = arc_y1 - stroke // 2 - 4
    stem_bot = int(s * 0.805)
    base_w = int(s * 0.32)
    base_h = stroke
    base_y0 = stem_bot - base_h // 2
    base_y1 = base_y0 + base_h

    def _paint_mic_mask(target: Image.Image) -> None:
        md = ImageDraw.Draw(target)
        # Main capsule
        md.rounded_rectangle([cap_x0, cap_y0, cap_x1, cap_y1], radius=cap_w // 2, fill=255)
        # Clean horizontal acoustic grill lines punched lightly for polish
        nh = max(4, int(s * 0.025))
        nw = int(s * 0.072)
        for frac in (0.315, 0.395, 0.475):
            ny = int(s * frac)
            md.rounded_rectangle([cap_x0 - 2, ny, cap_x0 + nw, ny + nh], radius=nh // 2, fill=0)
            md.rounded_rectangle([cap_x1 - nw, ny, cap_x1 + 2, ny + nh], radius=nh // 2, fill=0)
        # Cradle U-arc
        md.arc([arc_x0, arc_y0, arc_x1, arc_y1], start=0, end=180, fill=255, width=stroke)
        md.ellipse([left_x - r_cap, arm_y - r_cap - 1, left_x + r_cap, arm_y + r_cap], fill=255)
        md.ellipse([right_x - r_cap, arm_y - r_cap - 1, right_x + r_cap, arm_y + r_cap], fill=255)
        # Stem & rounded base
        md.rectangle([mcx - stroke // 2, stem_top, mcx + stroke // 2, stem_bot], fill=255)
        md.rounded_rectangle([mcx - base_w // 2, base_y0, mcx + base_w // 2, base_y1], radius=base_h // 2, fill=255)

    mic_mask = Image.new("L", (s, s), 0)
    _paint_mic_mask(mic_mask)

    # Floating contact shadow behind mic
    shadow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    shadow_fill = Image.new("RGBA", (s, s), (8, 5, 22, 165))
    shadow_layer.paste(shadow_fill, (0, int(s * 0.022)), mic_mask)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=int(s * 0.028)))
    canvas = Image.alpha_composite(canvas, shadow_layer)

    # Soft luminous aura behind mic
    aura = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    aura_fill = Image.new("RGBA", (s, s), (*orb_b, 110))
    aura.paste(aura_fill, (0, 0), mic_mask)
    aura = aura.filter(ImageFilter.GaussianBlur(radius=int(s * 0.048)))
    canvas = Image.alpha_composite(canvas, aura)

    # Crisp pearl-white -> frost-cyan -> crystal-mint vertical gradient fill for mic
    mic_grad = Image.new("RGBA", (s, s), (255, 255, 255, 255))
    gpx = mic_grad.load()
    span = max(1.0, float(base_y1 - cap_y0))
    for y in range(cap_y0, base_y1 + 1):
        t = (y - cap_y0) / span
        if t < 0.50:
            u = t / 0.50
            c = (
                int(mic_top[0] + (mic_mid[0] - mic_top[0]) * u),
                int(mic_top[1] + (mic_mid[1] - mic_top[1]) * u),
                int(mic_top[2] + (mic_mid[2] - mic_top[2]) * u),
                255,
            )
        else:
            u = (t - 0.50) / 0.50
            c = (
                int(mic_mid[0] + (mic_bot[0] - mic_mid[0]) * u),
                int(mic_mid[1] + (mic_bot[1] - mic_mid[1]) * u),
                int(mic_mid[2] + (mic_bot[2] - mic_mid[2]) * u),
                255,
            )
        for x in range(arc_x0 - 4, arc_x1 + 4):
            gpx[x, y] = c

    mic_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    mic_layer.paste(mic_grad, (0, 0), mic_mask)
    canvas = Image.alpha_composite(canvas, mic_layer)

    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def draw_icon_preview_sheet(icon: Image.Image, out_path: Path) -> None:
    sheet = Image.new("RGB", (920, 400), "#101418")
    d = ImageDraw.Draw(sheet)
    d.rectangle([0, 0, 920, 200], fill="#111319")
    d.rectangle([0, 200, 920, 400], fill="#F4F0FF")

    sizes = [256, 96, 64, 48, 32, 24, 16]
    x = 34
    for sz in sizes[1:]:
        ic = icon.resize((sz, sz), Image.Resampling.LANCZOS)
        sheet.paste(ic, (x, 100 - sz // 2), ic)
        x += sz + 40
    big = icon.resize((176, 176), Image.Resampling.LANCZOS)
    sheet.paste(big, (710, 12), big)

    x = 34
    for sz in sizes[1:]:
        ic = icon.resize((sz, sz), Image.Resampling.LANCZOS)
        sheet.paste(ic, (x, 300 - sz // 2), ic)
        x += sz + 40
    sheet.paste(big, (710, 212), big)
    sheet.save(out_path, "PNG")


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    assets_dir = root / "assets"
    res_dir = root / "Resources"
    assets_dir.mkdir(parents=True, exist_ok=True)
    res_dir.mkdir(parents=True, exist_ok=True)

    master = draw_flagship_icon(1024, dev=False)
    master_dev = draw_flagship_icon(1024, dev=True)

    master.save(res_dir / "AppIcon-Source.png", "PNG")
    master_dev.save(res_dir / "AppIcon-Dev-Source.png", "PNG")
    master.resize((512, 512), Image.Resampling.LANCZOS).save(assets_dir / "clango.png", "PNG")

    sizes = [16, 24, 32, 48, 64, 128, 256]
    frames = [master.resize((sz, sz), Image.Resampling.LANCZOS) for sz in sizes]
    ico_path = assets_dir / "clango.ico"
    frames[-1].save(
        ico_path,
        format="ICO",
        sizes=[(sz, sz) for sz in sizes],
        append_images=frames[:-1],
    )

    with Image.open(ico_path) as check:
        available = sorted({s[0] for s in check.info.get("sizes", [])})
        print(f"Generated {ico_path} with sizes: {available}")
    preview_path = assets_dir / "icon_preview.png"
    draw_icon_preview_sheet(master, preview_path)
    print(f"Generated {preview_path}")


if __name__ == "__main__":
    main()
