"""Generate Clango's premium Glassmorphism app icon (taskbar, Start menu, Explorer, and in-app)."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter


def _rounded_squircle_mask(size: int, pad: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle([pad, pad, size - pad - 1, size - pad - 1], radius=radius, fill=255)
    return mask


def draw_glass_icon(size: int = 1024, dev: bool = False) -> Image.Image:
    """Render a crisp, luminous obsidian-emerald glass squircle microphone icon."""
    # Supersample 2x for razor-sharp curves and highlights
    s = size * 2
    pad = int(s * 0.045)
    inner = s - pad * 2
    radius = int(inner * 0.235)

    accent_hi = (94, 234, 212) if not dev else (56, 189, 248)     # Mint / cyan catchlight
    accent_mid = (16, 185, 129) if not dev else (14, 165, 233)    # Emerald core
    accent_deep = (5, 118, 84) if not dev else (3, 105, 161)      # Deep teal shadow
    glow_rgb = (16, 185, 129) if not dev else (14, 165, 233)

    # 1. Base transparent canvas + subtle outer drop glow (very restrained so Start menu stays crisp)
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    mask = _rounded_squircle_mask(s, pad, radius)

    # 2. Rich deep obsidian-teal glass background (radial depth without muddiness)
    bg = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    px = bg.load()
    cx, cy = s * 0.5, s * 0.44
    inv_r = 1.0 / (inner * 0.72)
    for y in range(pad, s - pad, 4):
        dy = (y - cy) * inv_r
        for x in range(pad, s - pad, 4):
            dx = (x - cx) * inv_r
            # Vertical dark obsidian -> rich emerald-tinted bottom
            vy = (y - pad) / float(inner)
            dist = min(1.0, math.sqrt(dx * dx + dy * dy))
            base_r = int(9 + (6 - 9) * vy + (1 - dist) * (8 if not dev else 6))
            base_g = int(14 + (38 - 14) * vy + (1 - dist) * (26 if not dev else 18))
            base_b = int(18 + (32 - 18) * vy + (1 - dist) * (24 if not dev else 34))
            c = (max(0, min(255, base_r)), max(0, min(255, base_g)), max(0, min(255, base_b)), 255)
            for yy in range(y, min(s - pad, y + 4)):
                for xx in range(x, min(s - pad, x + 4)):
                    px[xx, yy] = c

    # Ambient emerald orb inside lower-center glass tile
    orb = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    od = ImageDraw.Draw(orb)
    od.ellipse(
        [int(s * 0.16), int(s * 0.18), int(s * 0.84), int(s * 0.86)],
        fill=(*glow_rgb, 68),
    )
    od.ellipse(
        [int(s * 0.25), int(s * 0.54), int(s * 0.75), int(s * 1.02)],
        fill=(*accent_hi, 48),
    )
    orb = orb.filter(ImageFilter.GaussianBlur(radius=int(s * 0.11)))
    bg = Image.alpha_composite(bg, orb)

    # Top-left frosted glass diagonal sheen
    sheen = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen)
    sd.polygon(
        [(pad, pad), (s - pad, pad), (s - pad, int(s * 0.36)), (pad, int(s * 0.58))],
        fill=(255, 255, 255, 20),
    )
    sd.ellipse(
        [int(s * -0.10), int(s * -0.22), int(s * 0.82), int(s * 0.44)],
        fill=(255, 255, 255, 28),
    )
    sheen = sheen.filter(ImageFilter.GaussianBlur(radius=int(s * 0.035)))
    bg = Image.alpha_composite(bg, sheen)

    # Clip glass background to squircle
    canvas.paste(bg, (0, 0), mask)

    # 3. Crisp specular glass bezel rim (bright top-left catchlight fading softly)
    rim = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rim_w = max(4, int(s * 0.014))
    rd.rounded_rectangle(
        [pad + rim_w // 2, pad + rim_w // 2, s - pad - rim_w // 2 - 1, s - pad - rim_w // 2 - 1],
        radius=radius,
        outline=(255, 255, 255, 72),
        width=rim_w,
    )
    # Emerald inner glow border along bottom
    inner_rim = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ird = ImageDraw.Draw(inner_rim)
    ird.rounded_rectangle(
        [pad + int(rim_w * 1.4), pad + int(rim_w * 1.4), s - pad - int(rim_w * 1.4), s - pad - int(rim_w * 1.4)],
        radius=max(10, radius - rim_w),
        outline=(*accent_hi, 78),
        width=max(2, int(s * 0.008)),
    )
    canvas = Image.alpha_composite(canvas, rim)
    canvas = Image.alpha_composite(canvas, inner_rim)

    # 4. Crisp sculptural microphone silhouette (with soft ambient halo behind it)
    mcx = s // 2
    cap_w = int(s * 0.255)
    cap_h = int(s * 0.375)
    cap_x0 = mcx - cap_w // 2
    cap_x1 = mcx + cap_w // 2
    cap_y0 = int(s * 0.205)
    cap_y1 = cap_y0 + cap_h

    stroke = int(s * 0.064)
    arc_pad = int(s * 0.105)
    arc_x0 = cap_x0 - arc_pad
    arc_x1 = cap_x1 + arc_pad
    arc_y0 = int(s * 0.345)
    arc_y1 = int(s * 0.69)
    arm_y = (arc_y0 + arc_y1) // 2
    r_cap = stroke // 2
    left_x = arc_x0 + r_cap
    right_x = arc_x1 - r_cap

    stem_top = arc_y1 - stroke // 2 - 4
    stem_bot = int(s * 0.79)
    base_w = int(s * 0.30)
    base_h = stroke
    base_y0 = stem_bot - base_h // 2
    base_y1 = base_y0 + base_h

    def _paint_mic_mask(target: Image.Image) -> None:
        md = ImageDraw.Draw(target)
        # Capsule
        md.rounded_rectangle([cap_x0, cap_y0, cap_x1, cap_y1], radius=cap_w // 2, fill=255)
        # Subtle acoustic side notches punched cleanly
        nh = max(4, int(s * 0.028))
        nw = int(s * 0.062)
        for frac in (0.335, 0.415):
            ny = int(s * frac)
            md.rounded_rectangle([cap_x0 - 2, ny, cap_x0 + nw, ny + nh], radius=nh // 2, fill=0)
            md.rounded_rectangle([cap_x1 - nw, ny, cap_x1 + 2, ny + nh], radius=nh // 2, fill=0)
        # Cradle U-arc
        md.arc([arc_x0, arc_y0, arc_x1, arc_y1], start=0, end=180, fill=255, width=stroke)
        md.ellipse([left_x - r_cap, arm_y - r_cap - 1, left_x + r_cap, arm_y + r_cap], fill=255)
        md.ellipse([right_x - r_cap, arm_y - r_cap - 1, right_x + r_cap, arm_y + r_cap], fill=255)
        # Stem + rounded base
        md.rectangle([mcx - stroke // 2, stem_top, mcx + stroke // 2, stem_bot], fill=255)
        md.rounded_rectangle([mcx - base_w // 2, base_y0, mcx + base_w // 2, base_y1], radius=base_h // 2, fill=255)

    mic_mask = Image.new("L", (s, s), 0)
    _paint_mic_mask(mic_mask)

    # Soft dark contact shadow under mic for floating 3D glass separation
    shadow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    shadow_mask = Image.new("L", (s, s), 0)
    _paint_mic_mask(shadow_mask)
    shadow_fill = Image.new("RGBA", (s, s), (0, 0, 0, 145))
    shadow_layer.paste(shadow_fill, (0, int(s * 0.018)), shadow_mask)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=int(s * 0.025)))
    canvas = Image.alpha_composite(canvas, shadow_layer)

    # Luminous emerald bloom behind mic
    bloom_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bloom_fill = Image.new("RGBA", (s, s), (*glow_rgb, 120))
    bloom_layer.paste(bloom_fill, (0, 0), mic_mask)
    bloom_layer = bloom_layer.filter(ImageFilter.GaussianBlur(radius=int(s * 0.045)))
    canvas = Image.alpha_composite(canvas, bloom_layer)

    # Metallic/glass vertical gradient fill for the mic itself (mint top -> emerald mid -> teal base)
    mic_grad = Image.new("RGBA", (s, s), (0, 0, 0, 255))
    gpx = mic_grad.load()
    y_min, y_max = cap_y0, base_y1
    span = max(1.0, float(y_max - y_min))
    for y in range(y_min, y_max + 1):
        t = (y - y_min) / span
        if t < 0.45:
            u = t / 0.45
            cr = int(accent_hi[0] + (accent_mid[0] - accent_hi[0]) * u)
            cg = int(accent_hi[1] + (accent_mid[1] - accent_hi[1]) * u)
            cb = int(accent_hi[2] + (accent_mid[2] - accent_hi[2]) * u)
        else:
            u = (t - 0.45) / 0.55
            cr = int(accent_mid[0] + (accent_deep[0] - accent_mid[0]) * u)
            cg = int(accent_mid[1] + (accent_deep[1] - accent_mid[1]) * u)
            cb = int(accent_mid[2] + (accent_deep[2] - accent_mid[2]) * u)
        for x in range(arc_x0 - 4, arc_x1 + 4):
            gpx[x, y] = (cr, cg, cb, 255)

    # Crisp glass highlight strip on left-top curve of the mic capsule
    spec = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    spd = ImageDraw.Draw(spec)
    spd.rounded_rectangle(
        [cap_x0 + int(cap_w * 0.16), cap_y0 + int(cap_h * 0.06), cap_x0 + int(cap_w * 0.42), cap_y0 + int(cap_h * 0.52)],
        radius=int(cap_w * 0.12),
        fill=(255, 255, 255, 118),
    )
    spec = spec.filter(ImageFilter.GaussianBlur(radius=int(s * 0.012)))
    mic_grad = Image.alpha_composite(mic_grad, spec)

    # Composite mic cleanly onto glass tile
    mic_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    mic_layer.paste(mic_grad, (0, 0), mic_mask)
    canvas = Image.alpha_composite(canvas, mic_layer)

    # Downsample to target size cleanly
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def draw_icon_preview_sheet(icon: Image.Image, out_path: Path) -> None:
    """Create a preview showing the icon at 256, 64, 48, 32, and 16px on dark & light taskbars."""
    sheet = Image.new("RGB", (920, 400), "#101418")
    d = ImageDraw.Draw(sheet)
    # Dark half (Windows 11 dark taskbar)
    d.rectangle([0, 0, 920, 200], fill="#14181C")
    # Light half (Windows 11 light taskbar)
    d.rectangle([0, 200, 920, 400], fill="#E6EBF0")

    sizes = [256, 96, 64, 48, 32, 24, 16]
    # Top row: dark bg (smaller icons centered)
    x = 34
    for sz in sizes[1:]:
        ic = icon.resize((sz, sz), Image.Resampling.LANCZOS)
        sheet.paste(ic, (x, 100 - sz // 2), ic)
        x += sz + 40
    # Big 256 preview right side
    big = icon.resize((176, 176), Image.Resampling.LANCZOS)
    sheet.paste(big, (710, 12), big)

    # Bottom row: light bg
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

    master = draw_glass_icon(1024, dev=False)
    master_dev = draw_glass_icon(1024, dev=True)

    master.save(res_dir / "AppIcon-Source.png", "PNG")
    master_dev.save(res_dir / "AppIcon-Dev-Source.png", "PNG")

    png_512 = master.resize((512, 512), Image.Resampling.LANCZOS)
    png_512.save(assets_dir / "clango.png", "PNG")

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
