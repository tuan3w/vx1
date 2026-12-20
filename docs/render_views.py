#!/usr/bin/env python3
"""Render the screenshots in docs/ from the GDS with KLayout's Python module (pip install klayout).

    python3 docs/render_views.py [--out docs]

Three views of gds/double_wide_openframe_project_wrapper.gds.gz (6400 x 4000 and two of 3200 x 2000 pixels) and a to-scale floorplan as SVG. Layers 65 to 72 (datatype 20) are drawn in fixed colours:
diffusion green, poly red, li1 purple, met1 blue, met2 orange, met3 cyan, met4 pink, met5 brown. The whole-area view leaves out diffusion, poly
and drawn text, and outlines the four macros (boxes and labels exist only in the rendered view, not in the GDS). Close-ups are boxes in micrometres.
"""
import argparse
from pathlib import Path

import klayout.db as db
import klayout.lay as lay

ROOT = Path(__file__).resolve().parent.parent
GDS = ROOT / "gds" / "double_wide_openframe_project_wrapper.gds.gz"
COLOURS = {65: 0x2CA02C, 66: 0xD62728, 67: 0x9467BD, 68: 0x1F77B4, 69: 0xFF7F0E, 70: 0x17BECF, 71: 0xE377C2, 72: 0x8C564B}
MACROS = ("sa_wrap_west", "sa_wrap_north", "sa_wrap_south", "sa_array")
LABELS = {"sa_wrap_west": "west macro", "sa_wrap_north": "north macro", "sa_wrap_south": "south macro", "sa_array": "47 x 76 array"}
VIEWS = {  # name: (box in um or None for the whole area, layers drawn, outline the macros, pixels)
    "layout-full": (None, (67, 68, 69, 70, 71, 72), True, (6400, 4000)),
    "layout-pe": ((3254, 2145, 3454, 2270), (65, 66, 67, 68, 69), False, (3200, 2000)),
    "layout-west-edge": ((0, 1900, 520, 2150), tuple(COLOURS), False, (3200, 2000)),
}
OUTLINE = (1000, 0)   # scratch layer of the rendered copy


def render(name, box, layers, outline, size, out):
    lv = lay.LayoutView()
    lv.load_layout(str(GDS), True)
    ly = lv.active_cellview().layout()
    top = ly.top_cell()
    if outline:
        shapes = top.shapes(ly.layer(*OUTLINE))
        for inst in top.each_inst():
            if inst.cell.name in MACROS:
                b = inst.dbbox()
                shapes.insert(b)
    lv.clear_layers()
    for ln in layers:
        node = lay.LayerPropertiesNode()
        node.source = f"{ln}/20@1"
        node.fill_color = node.frame_color = COLOURS[ln]
        node.dither_pattern = 0
        node.width = 1
        lv.insert_layer(lv.end_layers(), node)
    if outline:
        node = lay.LayerPropertiesNode()
        node.source = f"{OUTLINE[0]}/{OUTLINE[1]}@1"
        node.fill_color = node.frame_color = 0x000000
        node.dither_pattern = 1   # hollow
        node.width = 6
        lv.insert_layer(lv.end_layers(), node)
    lv.max_hier()
    lv.set_config("background-color", "#ffffff")
    lv.set_config("grid-visible", "false")
    lv.set_config("text-visible", "false")
    lv.zoom_fit() if box is None else lv.zoom_box(db.DBox(*box))
    lv.save_image(str(out / f"{name}.png"), *size)


def floorplan(path):
    """A to-scale drawing of the four macros inside the user area, as SVG, so that it can be zoomed without loss."""
    ly = db.Layout()
    ly.read(str(GDS))
    top = ly.top_cell()
    boxes = {inst.cell.name: inst.dbbox() for inst in top.each_inst() if inst.cell.name in MACROS}
    w, h = top.dbbox().width(), top.dbbox().height()
    k = 1000 / w
    fills = {"sa_wrap_west": "#d8e6f3", "sa_wrap_north": "#fde8d0", "sa_wrap_south": "#d6f0f3", "sa_array": "#e9f3dc"}
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {h * k + 30:.0f}" font-family="sans-serif" font-size="16">',
           f'<rect x="0" y="0" width="1000" height="{h * k:.1f}" fill="#fff" stroke="#000" stroke-width="2"/>']
    for name in MACROS:
        b = boxes[name]
        x, y, bw, bh = (b.left - top.dbbox().left) * k, (top.dbbox().top - b.top) * k, b.width() * k, b.height() * k
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(bh, 3):.1f}" fill="{fills[name]}" stroke="#000" stroke-width="1.5"/>')
        label = f"{LABELS[name]}: {b.width():,.0f} x {b.height():,.0f} um"
        tx, ty, anchor = (x + bw / 2, y + bh / 2, "middle")
        if name == "sa_wrap_west":
            tx, anchor = x + 4, "start"
            out.append(f'<text x="{x + 4:.1f}" y="{y + bh / 2:.1f}" transform="rotate(-90 {x + 14:.1f} {y + bh / 2:.1f})" text-anchor="middle">{label}</text>')
            continue
        if name == "sa_wrap_south":
            ty = y + bh + 20
        out.append(f'<text x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}">{label}</text>')
    out.append(f'<text x="500" y="{h * k + 22:.0f}" text-anchor="middle">user area 6,754.63 x 4,766.63 um</text></svg>')
    path.write_text("\n".join(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs"))
    out = Path(ap.parse_args().out)
    for name, (box, layers, outline, size) in VIEWS.items():
        render(name, box, layers, outline, size, out)
        print(name)
    floorplan(out / "floorplan.svg")


main()
