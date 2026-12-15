# -*- coding: utf-8 -*-
"""把 RegCM4 误差订正数据集页面中的等经纬 GIF 动图重投影为 Lambert 投影。"""
import json
import numpy as np
import rasterio  # noqa: F401  (仅确保环境一致)
from pyproj import CRS, Transformer
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.patches import Polygon as MplPolygon
from matplotlib.font_manager import FontProperties
from shapely.geometry import shape
from shapely.ops import unary_union, transform as sh_transform
from scipy.ndimage import binary_closing, distance_transform_edt
from PIL import Image

BASE = "D:/WorkSpace/2026/ClimateChangeData网站"
SRC_GIF = f"{BASE}/regcm4-bias-corrected-source.gif"
PROV = f"{BASE}/中国_省_201610.geojson"
OUT_GIF = f"{BASE}/static/images/regcm4-bias-corrected.gif"
TMP_FRAME = "C:/Users/lenovo/AppData/Local/Temp/qdm_frame_{}.png"

# 源 GIF 的经纬网格（由刻度像素标定）：70–140°E，15–55°N；
# 边框像素：x 77→70°E, 593→140°E；y 79→50°N, 300→20°N
PX0, PX1, LON0, LON1 = 77.0, 593.0, 70.0, 140.0
PY50, PY20, LAT50, LAT20 = 79.0, 300.0, 50.0, 20.0
SX = (PX1 - PX0) / (LON1 - LON0)          # px per degree
SY = (PY20 - PY50) / (LAT50 - LAT20)      # px per degree

# 各帧标注
FRAMES = [
    dict(title="(a) Change of Ts in DJF, ensR, °C", notes=["ΔT=2.6"]),
    dict(title="(c) Change of Ts in DJF, ensR_QM, °C", notes=["ΔT=2.3", "COR=0.75"]),
    dict(title="(e) Change of Ts in DJF, ensR_QDM, °C", notes=["ΔT=2.6", "COR=1.00"]),
]

FP = FontProperties(fname="C:/Windows/Fonts/msyhbd.ttc")
FONT_LATIN = dict(family="DejaVu Sans")

# ---------- 投影 ----------
LCC = CRS.from_proj4("+proj=lcc +lat_1=25 +lat_2=47 +lat_0=35 +lon_0=105 "
                     "+x_0=0 +y_0=0 +ellps=WGS84 +datum=WGS84 +units=m +no_defs")
WGS = CRS.from_epsg(4326)
to_lcc = Transformer.from_crs(WGS, LCC, always_xy=True)
to_wgs = Transformer.from_crs(LCC, WGS, always_xy=True)

def proj_geom(g):
    return sh_transform(lambda xx, yy, z=None: to_lcc.transform(xx, yy), g)

# ---------- 行政区 ----------
with open(PROV, encoding="utf-8") as f:
    gj = json.load(f)
land_geoms, border_lines = [], []
for ft in gj["features"]:
    geom, gs = ft["geometry"], shape(ft["geometry"])
    if geom["type"] in ("Polygon", "MultiPolygon"):
        land_geoms.append(gs)
    elif geom["type"] in ("LineString", "MultiLineString"):
        border_lines.append(gs)

poly_patches = []
for gs in land_geoms:
    polys = list(gs.geoms) if gs.geom_type == "MultiPolygon" else [gs]
    for p in polys:
        pp = proj_geom(p)
        poly_patches.append(MplPolygon(np.array(pp.exterior.coords), closed=True))

def line_segs(gs_list):
    segs = []
    for gs in gs_list:
        lines = list(gs.geoms) if gs.geom_type == "MultiLineString" else [gs]
        for ln in lines:
            if ln.geom_type == "LineString":
                segs.append(np.array(proj_geom(ln).coords))
    return segs

dash_segs = line_segs(border_lines)

# ---------- 目标 Lambert 网格 ----------
lon_c = np.array([73, 136, 73, 136, 73, 136, 104.5, 104.5])
lat_c = np.array([17, 17, 54, 54, 17, 54, 17, 54])
bx, by = to_lcc.transform(lon_c, lat_c)
x_min, x_max = bx.min(), bx.max()
y_min, y_max = by.min(), by.max()

NX, NY = 1400, 980
xg = np.linspace(x_min, x_max, NX)
yg = np.linspace(y_max, y_min, NY)  # 从北到南
XX, YY = np.meshgrid(xg, yg)
LON, LAT = to_wgs.transform(XX, YY)

# 源图上的采样像素坐标
px = PX0 + (LON - LON0) * SX
py = PY50 + (LAT50 - LAT) * SY
inb = (px >= 78) & (px <= 592) & (py >= 43) & (py <= 336)

# 中国陆域掩膜（Lambert 网格像素坐标下栅格化多边形，含内环/岛屿）
from PIL import ImageDraw
_mask_img = Image.new("L", (NX, NY), 0)
_draw = ImageDraw.Draw(_mask_img)
def _to_px(coords):
    xs = (coords[:, 0] - x_min) / (x_max - x_min) * (NX - 1)
    ys = (y_max - coords[:, 1]) / (y_max - y_min) * (NY - 1)
    return list(zip(xs.tolist(), ys.tolist()))
for _gs in land_geoms:
    _polys = list(_gs.geoms) if _gs.geom_type == "MultiPolygon" else [_gs]
    for _p in _polys:
        _pp = proj_geom(_p)
        _draw.polygon(_to_px(np.asarray(_pp.exterior.coords)), fill=255)
        for _ring in _pp.interiors:
            _draw.polygon(_to_px(np.asarray(_ring.coords)), fill=0)
inside_cn = np.array(_mask_img) > 0

# ---------- 逐帧处理 ----------
src = Image.open(SRC_GIF)
n_frames = getattr(src, "n_frames", 1)
assert n_frames == 3, n_frames

frames_out = []
for fi in range(n_frames):
    src.seek(fi)
    rgb = np.array(src.convert("RGB"))
    R, G, B = rgb[..., 0].astype(int), rgb[..., 1].astype(int), rgb[..., 2].astype(int)
    # 有效色：真正的数据色——亮黄/橙（R≥245 且 R-B≥20）、深红（R≥195 且 G,B≤95）、纯白（≈0 值）。
    # 省界/文字黑线的灰色或棕灰色抗锯齿过渡像素一律排除，由最近邻填充。
    valid = ((R >= 245) & (R - B >= 20)) | ((R >= 195) & (G <= 95) & (B <= 95)) | (np.minimum(np.minimum(R, G), B) >= 250)
    idx = distance_transform_edt(~valid, return_distances=False, return_indices=True)
    filled = rgb[idx[0], idx[1]].astype(np.uint8)

    r2 = np.where(inb, np.rint(py).astype(int), 0)
    c2 = np.where(inb, np.rint(px).astype(int), 0)
    r2 = np.clip(r2, 0, rgb.shape[0] - 1)
    c2 = np.clip(c2, 0, rgb.shape[1] - 1)
    warped = filled[r2, c2]
    mask = inb & inside_cn
    rgba = np.zeros((NY, NX, 4), dtype=np.uint8)
    rgba[..., :3] = warped
    rgba[..., 3] = np.where(mask, 255, 0)

    # ---------- 绘图 ----------
    fig = plt.figure(figsize=(8.8, 5.2), dpi=120, facecolor="white")
    ax = fig.add_axes([0.085, 0.13, 0.87, 0.76])
    ax.set_facecolor("white")
    ax.imshow(rgba, extent=(x_min, x_max, y_min, y_max), origin="upper",
              interpolation="nearest", zorder=2)

    # 省界 / 海岸线（黑色细线）
    ax.add_collection(PatchCollection(poly_patches, facecolor="none",
                                      edgecolor="#111111", linewidth=0.55, zorder=4))

    # 南海诸岛插图
    axin = ax.inset_axes([0.79, 0.055, 0.185, 0.36])
    axin.set_facecolor("white")
    axin.add_collection(PatchCollection(poly_patches, facecolor="#f3f1e8",
                                        edgecolor="#111111", linewidth=0.45, zorder=3))
    axin.add_collection(LineCollection(dash_segs, colors="#111111", linewidths=0.9, zorder=4))
    ix1, iy1 = to_lcc.transform(106, 3)
    ix2, iy2 = to_lcc.transform(123, 24)
    axin.set_xlim(ix1, ix2); axin.set_ylim(iy1, iy2)
    axin.set_aspect("equal", adjustable="box")
    axin.set_xticks([]); axin.set_yticks([])
    for sp in axin.spines.values():
        sp.set_edgecolor("#111111"); sp.set_linewidth(0.8)

    ax.set_xlim(x_min, x_max)
    ax.set_ylim(y_min, y_max)
    ax.set_aspect("equal", adjustable="box")

    # 刻度（经度/纬度）
    xt = [70, 80, 90, 100, 110, 120, 130, 140]
    yt = [20, 30, 40, 50]
    ax.set_xticks([to_lcc.transform(v, 35)[0] for v in xt])
    ax.set_xticklabels([f"{v}°E" for v in xt], fontsize=8.5, **FONT_LATIN)
    ax.set_yticks([to_lcc.transform(105, v)[1] for v in yt])
    ax.set_yticklabels([f"{v}°N" for v in yt], fontsize=8.5, **FONT_LATIN)
    ax.tick_params(direction="out", length=3, width=0.8, colors="#111111")
    for sp in ax.spines.values():
        sp.set_edgecolor("#111111"); sp.set_linewidth(1.0)

    # 标题与注记
    fig.text(0.5, 0.935, FRAMES[fi]["title"], ha="center", va="center",
             fontsize=13, **FONT_LATIN, color="#111111")
    for k, note in enumerate(FRAMES[fi]["notes"]):
        ax.text(0.035, 0.185 - k * 0.085, note, transform=ax.transAxes,
                fontsize=12, **FONT_LATIN, color="#111111", zorder=8)

    fp_out = TMP_FRAME.format(fi)
    fig.savefig(fp_out, dpi=120, facecolor="white")
    plt.close(fig)
    frames_out.append(fp_out)
    print("frame", fi, "done")

# ---------- 合成 GIF ----------
imgs = [Image.open(p).convert("RGB") for p in frames_out]
base = imgs[0].quantize(colors=128, method=Image.MEDIANCUT, dither=Image.NONE)
final = [base] + [im.quantize(palette=base, dither=Image.NONE) for im in imgs[1:]]
base.save(OUT_GIF, save_all=True, append_images=final[1:], duration=1000, loop=0, optimize=True)
print("GIF 已生成:", OUT_GIF)
