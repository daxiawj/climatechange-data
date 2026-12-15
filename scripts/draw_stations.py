# -*- coding: utf-8 -*-
"""绘制 CN05.1 中国国家级气象台站分布图（带地形晕渲底图）。"""
import json
import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import from_bounds
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon, Rectangle, FancyArrowPatch
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from mpl_toolkits.axes_grid1.inset_locator import inset_axes
from shapely.geometry import shape

BASE = "D:/WorkSpace/2026/ClimateChangeData网站"
TIF = r"C:/Users/lenovo/AppData/Local/Temp/ne_50m_sr/NE1_50M_SR_W/NE1_50M_SR_W.tif"
PROV = f"{BASE}/中国_省_201610.geojson"
STATIONS = f"{BASE}/stations-geo.csv"
OUT = f"{BASE}/static/images/cn05-stations-map.png"

FONT = "C:/Windows/Fonts/simhei.ttf"
fp = FontProperties(fname=FONT)
fp_b = FontProperties(fname="C:/Windows/Fonts/msyhbd.ttc")

# ---------- 1. 地形晕渲底图（裁剪中国区域） ----------
bbox = (67, 2, 137, 56)  # west, south, east, north
with rasterio.open(TIF) as ds:
    win = from_bounds(*bbox, transform=ds.transform)
    elev = ds.read(window=win)          # (3, H, W) RGB
    tr = ds.window_transform(win)

# 用原始 RGB 区分海陆：Natural Earth SR_W 中海洋为蓝色（B 明显大于 R）
R = elev[0].astype(np.float32); G = elev[1].astype(np.float32) if False else elev[1].astype(np.float32)
B = elev[2].astype(np.float32)
sea = (B > R + 12) & (B > G + 5)          # 海洋掩膜

# 陆地：亮度驱动的山体晕渲，低地浅青灰、高地灰白（现代清爽配色）
lum = (0.299 * R + 0.587 * G + 0.114 * B)
# 仅在陆地上统计分位，避免海洋影响
lo = np.percentile(lum[~sea], 3)
hi = np.percentile(lum[~sea], 97)
g = np.clip((lum - lo) / (hi - lo + 1e-6), 0, 1)
land = np.zeros((*g.shape, 3), dtype=np.float32)
land[..., 0] = 0.84 - 0.14 * g + 0.10 * g ** 4   # R
land[..., 1] = 0.88 - 0.13 * g + 0.10 * g ** 4   # G
land[..., 2] = 0.85 - 0.10 * g + 0.12 * g ** 4   # B：高处转灰白

# 海洋：柔和的水蓝渐变
ocean = np.zeros_like(land)
ocean[..., 0] = 0.76; ocean[..., 1] = 0.85; ocean[..., 2] = 0.91

terrain = np.where(sea[..., None], ocean, land)
terrain = np.clip(terrain, 0, 1)

# extent 直接取裁剪时使用的地理范围（west, east, south, north）
ext = (bbox[0], bbox[2], bbox[1], bbox[3])

# ---------- 2. 行政区与境界线 ----------
with open(PROV, encoding="utf-8") as f:
    gj = json.load(f)

land_polys = []      # 面（陆地/岛屿）
boundary_lines = []  # 境界线（含南海断续线）
for ft in gj["features"]:
    geom = ft["geometry"]
    gshape = shape(geom)
    name = ft["properties"].get("name", "")
    if geom["type"] in ("Polygon", "MultiPolygon"):
        land_polys.append(gshape)
    elif geom["type"] in ("LineString", "MultiLineString"):
        boundary_lines.append(gshape)

def poly_patches(gs):
    pats = []
    for gs_ in gs:
        polys = list(gs_.geoms) if gs_.geom_type == "MultiPolygon" else [gs_]
        for p in polys:
            pats.append(MplPolygon(np.array(p.exterior.coords), closed=True))
    return pats

def line_segments(gs):
    segs = []
    for gs_ in gs:
        lines = list(gs_.geoms) if gs_.geom_type == "MultiLineString" else [gs_]
        for ln in lines:
            segs.append(np.array(ln.coords))
    return segs

all_patches = poly_patches(land_polys)
all_segs = line_segments(boundary_lines)

# ---------- 3. 站点 ----------
df = pd.read_csv(STATIONS, encoding="utf-8-sig")
style = {
    "基准站": dict(color="#c0392b", size=26, marker="o", edge="#7b1c12", lw=0.5, z=7, label="基准站 Reference"),
    "基本站": dict(color="#e67e22", size=13, marker="o", edge="#a3520f", lw=0.3, z=6, label="基本站 National"),
    "一般站": dict(color="#2c7fb8", size=7, marker="o", edge="none", lw=0, z=5, label="一般站 Regional"),
}

# ---------- 4. 主图 ----------
plt.rcParams["axes.unicode_minus"] = False
fig = plt.figure(figsize=(14, 11), dpi=200, facecolor="#f7f9fb")
ax = fig.add_axes([0.08, 0.10, 0.84, 0.80])
ax.set_facecolor("#dfe9f2")
ax.imshow(terrain, extent=ext, origin="upper", interpolation="bilinear", zorder=1)

# 陆地边界（省界）：白色描边打底
pc_w = PatchCollection(all_patches, facecolor="none", edgecolor="white",
                       linewidth=1.1, alpha=0.75, zorder=3)
ax.add_collection(pc_w)
# 省界：浅灰细线
pc = PatchCollection(all_patches, facecolor="none", edgecolor="#6c7a89",
                     linewidth=0.5, alpha=0.9, zorder=3)
ax.add_collection(pc)
# 境界线（含南海断续线）—— 深灰实线，完整保留数据中每一段
lc = LineCollection(all_segs, colors="#2c3e50", linewidths=1.2, zorder=4)
ax.add_collection(lc)

# 站点
for typ, st in style.items():
    sub = df[df["type"] == typ]
    ax.scatter(sub["Lon_n"], sub["Lat_n"], s=st["size"], c=st["color"],
               marker=st["marker"], edgecolors=st["edge"], linewidths=st["lw"],
               zorder=st["z"], label=st["label"], alpha=0.92)

ax.set_xlim(72, 136)
ax.set_ylim(17, 55)
ax.set_aspect("equal", adjustable="box")
ax.set_xticks(np.arange(75, 136, 5))
ax.set_yticks(np.arange(20, 56, 5))
ax.tick_params(labelsize=9, colors="#2c3e50")
ax.set_xlabel("经度 Longitude (°E)", fontproperties=fp, fontsize=11, color="#2c3e50", labelpad=8)
ax.set_ylabel("纬度 Latitude (°N)", fontproperties=fp, fontsize=11, color="#2c3e50", labelpad=8)
for spine in ax.spines.values():
    spine.set_edgecolor("#95a5a6")
    spine.set_linewidth(1.0)

# 标题
fig.text(0.08, 0.945, "CN05.1 中国国家级气象台站分布",
         fontproperties=fp_b, fontsize=22, color="#1b3a5c", va="top")
fig.text(0.08, 0.912, "Distribution of National Meteorological Stations in China (CN05.1)",
         fontsize=11, color="#5d6d7e", va="top", style="italic")
fig.text(0.08, 0.884, "2421 个台站　|　基准站 211 · 基本站 631 · 一般站 1579　|　地形晕渲底图",
         fontproperties=fp, fontsize=10.5, color="#7f8c8d", va="top")

# 图例
handles = [Line2D([0], [0], marker="o", ls="", color="w",
                  markerfacecolor=style[t]["color"], markeredgecolor=style[t]["edge"],
                  markersize=style[t]["size"] ** 0.5 * 1.5, label=style[t]["label"])
           for t in ("基准站", "基本站", "一般站")]
leg = ax.legend(handles=handles, loc="upper left", frameon=True, fontsize=10,
                prop=fp, framealpha=0.92, edgecolor="#bdc3c7", borderpad=0.9)
leg.get_frame().set_facecolor("#ffffff")

# 指北针
arrow = FancyArrowPatch((0.955, 0.87), (0.955, 0.93), transform=fig.transFigure,
                        arrowstyle="-|>", mutation_scale=18, linewidth=1.4, color="#1b3a5c")
fig.add_artist(arrow)
fig.text(0.955, 0.945, "N", fontproperties=fp_b, fontsize=12, ha="center", va="bottom", color="#1b3a5c")

# ---------- 5. 南海诸岛插图 ----------
axin = inset_axes(ax, width="20%", height="30%", loc="lower right",
                  bbox_to_anchor=(0, 0.02, 1, 1), bbox_transform=ax.transAxes,
                  borderpad=0.5)
axin.set_facecolor("#dfe9f2")
axin.imshow(terrain, extent=ext, origin="upper", interpolation="bilinear", zorder=1)
pc2 = PatchCollection(all_patches, facecolor="#e8eef3", edgecolor="#7f8c8d",
                      linewidth=0.4, alpha=0.95, zorder=3)
axin.add_collection(pc2)
lc2 = LineCollection(all_segs, colors="#34495e", linewidths=0.9, zorder=4)
axin.add_collection(lc2)
for typ, st in style.items():
    sub = df[df["type"] == typ]
    axin.scatter(sub["Lon_n"], sub["Lat_n"], s=st["size"] * 0.45, c=st["color"],
                 marker="o", edgecolors=st["edge"], linewidths=0.2, zorder=6, alpha=0.9)
axin.set_xlim(105, 123)
axin.set_ylim(2, 24)
axin.set_aspect("equal", adjustable="box")
axin.set_xticks([]); axin.set_yticks([])
for spine in axin.spines.values():
    spine.set_edgecolor("#5d6d7e"); spine.set_linewidth(1.1)
axin.set_title("南海诸岛", fontproperties=fp, fontsize=10, color="#1b3a5c", pad=3)

# 数据来源注记
fig.text(0.08, 0.045,
         "底图：Natural Earth 地形晕渲（公有领域）　行政区划与境界线：2016 年省级行政区划数据　站点：CN05.1 台站信息",
         fontproperties=fp, fontsize=8.5, color="#95a5a6", va="bottom")

plt.savefig(OUT, dpi=200, bbox_inches="tight", facecolor=fig.get_facecolor())
print("已生成:", OUT)
