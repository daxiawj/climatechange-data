# -*- coding: utf-8 -*-
"""绘制 CN05.1 中国国家级气象台站分布图（Lambert 等角圆锥投影 + 地形晕渲）。"""
import json
import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import reproject, Resampling, calculate_default_transform
from rasterio.transform import from_origin
from pyproj import CRS, Transformer
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon, FancyArrowPatch
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from mpl_toolkits.axes_grid1.inset_locator import inset_axes
from shapely.geometry import shape
from shapely.ops import unary_union

BASE = "D:/WorkSpace/2026/ClimateChangeData网站"
TIF = r"C:/Users/lenovo/AppData/Local/Temp/ne_50m_sr/NE1_50M_SR_W/NE1_50M_SR_W.tif"
PROV = f"{BASE}/中国_省_201610.geojson"
STATIONS = f"{BASE}/stations-geo.csv"
OUT = f"{BASE}/static/images/cn05-stations-map.png"

fp = FontProperties(fname="C:/Windows/Fonts/simhei.ttf")
fp_b = FontProperties(fname="C:/Windows/Fonts/msyhbd.ttc")

# ---------- 1. Lambert 等角圆锥投影 ----------
# 标准纬线 25N/47N，中央经线 105E —— 中国区域常用配置，形态比例自然
LCC = CRS.from_proj4("+proj=lcc +lat_1=25 +lat_2=47 +lat_0=35 +lon_0=105 "
                     "+x_0=0 +y_0=0 +ellps=WGS84 +datum=WGS84 +units=m +no_defs")
WGS = CRS.from_epsg(4326)
to_lcc = Transformer.from_crs(WGS, LCC, always_xy=True)

# ---------- 2. 地形晕渲：重投影到 Lambert ----------
bbox = (72, 3, 136, 55)  # west, south, east, north（贴近显示区，减少投影后梯形边角外露）
with rasterio.open(TIF) as ds:
    win = ds.window(*bbox)
    src = ds.read(window=win)
    src_crs = ds.crs
    src_tr = ds.window_transform(win)

# 目标分辨率 4000 m，按源裁剪范围计算目标 transform
dst_tr, dst_w, dst_h = calculate_default_transform(
    src_crs, LCC, src.shape[2], src.shape[1],
    left=bbox[0], bottom=bbox[1], right=bbox[2], top=bbox[3],
    resolution=4000)
terrain_rgb = np.zeros((3, dst_h, dst_w), dtype=np.uint8)
for i in range(3):
    reproject(src[i], terrain_rgb[i], src_transform=src_tr, src_crs=src_crs,
              dst_transform=dst_tr, dst_crs=LCC, resampling=Resampling.bilinear)

R = terrain_rgb[0].astype(np.float32)
G = terrain_rgb[1].astype(np.float32)
B = terrain_rgb[2].astype(np.float32)
# 海洋为明显蓝色：B 显著大于 R；雪地/高亮陆地 RGB 接近，不会被误判
sea = (B > R + 25) & (B > G + 12)

lum = 0.299 * R + 0.587 * G + 0.114 * B
lo = np.percentile(lum[~sea], 2)
hi = np.percentile(lum[~sea], 98)
# 地形高程归一化，保留完整明暗起伏
g = np.clip((lum - lo) / (hi - lo + 1e-6), 0, 1)

# 陆地：以地形明暗为主调制颜色，低地偏暖浅色、高地转冷灰白，
# 阴影细节直接来自原始晕渲亮度，山脉纹理因此清晰可见
land = np.zeros((*g.shape, 3), dtype=np.float32)
land[..., 0] = 0.92 - 0.42 * g          # R 随高程变暗
land[..., 1] = 0.93 - 0.38 * g          # G
land[..., 2] = 0.90 - 0.30 * g          # B：高地相对更亮，呈灰白
# 适度提升对比
land = np.clip((land - 0.5) * 1.15 + 0.5, 0, 1)

ocean = np.zeros_like(land)
ocean[..., 0] = 0.74; ocean[..., 1] = 0.84; ocean[..., 2] = 0.90

terrain = np.clip(np.where(sea[..., None], ocean, land), 0, 1)

# 把栅格梯形边角（超出中国及周边范围）统一为背景海洋色，消除斜切三角
from pyproj import Transformer as _Tf
_to_wgs = _Tf.from_crs(LCC, WGS, always_xy=True)
ys, xs = np.mgrid[0:terrain.shape[0], 0:terrain.shape[1]]
px = dst_tr.c + dst_tr.a * (xs + 0.5)
py = dst_tr.f + dst_tr.e * (ys + 0.5)
plon, plat = _to_wgs.transform(px, py)
outside = (plon < 73) | (plon > 136) | (plat < 16) | (plat > 55)
terrain[outside] = np.array([0.88, 0.91, 0.94], dtype=np.float32)  # 与背景接近的浅灰蓝

# 投影后的 extent（米）
h, w = terrain.shape[:2]
# Affine(a,b,c,d,e,f)：a/e 为 x/y 缩放（e 为负），c/f 为原点平移
ext = (dst_tr.c, dst_tr.c + dst_tr.a * w,
       dst_tr.f + dst_tr.e * h, dst_tr.f)

def proj_geom(geom):
    """把 shapely 几何转换到 Lambert 坐标。"""
    from shapely.ops import transform as sh_transform
    return sh_transform(lambda xx, yy, z=None: to_lcc.transform(xx, yy), geom)

# ---------- 3. 行政区与国界 ----------
with open(PROV, encoding="utf-8") as f:
    gj = json.load(f)

land_geoms = []   # 陆地面（省界用）
border_lines = [] # 境界线（含南海断续线）
for ft in gj["features"]:
    geom = ft["geometry"]
    gs = shape(geom)
    if geom["type"] in ("Polygon", "MultiPolygon"):
        land_geoms.append(gs)
    elif geom["type"] in ("LineString", "MultiLineString"):
        border_lines.append(gs)

# 国界：所有陆地面并集的外边界（海岸线 + 陆地国界）
union = unary_union(land_geoms)
national_border = union.boundary

def poly_patches(geoms):
    pats = []
    for gs in geoms:
        polys = list(gs.geoms) if gs.geom_type == "MultiPolygon" else [gs]
        for p in polys:
            pp = proj_geom(p)
            pats.append(MplPolygon(np.array(pp.exterior.coords), closed=True))
    return pats

def geom_segments(gs):
    """把（可能 Multi 的）LineString 转成投影后的线段数组列表。"""
    geoms = list(gs.geoms) if gs.geom_type in ("MultiLineString", "GeometryCollection") else [gs]
    segs = []
    for ln in geoms:
        if ln.geom_type != "LineString":
            continue
        pp = proj_geom(ln)
        segs.append(np.array(pp.coords))
    return segs

prov_patches = poly_patches(land_geoms)
# 国界（并集边界）
border_segs = geom_segments(national_border)
# 其他境界线（含南海断续线）
other_segs = []
for gs in border_lines:
    other_segs.extend(geom_segments(gs))

# ---------- 4. 站点投影 ----------
df = pd.read_csv(STATIONS, encoding="utf-8-sig")
df["X"], df["Y"] = to_lcc.transform(df["Lon_n"].values, df["Lat_n"].values)

style = {
    "基准站": dict(color="#c0392b", size=30, edge="#7b1c12", lw=0.5, label="基准站 Reference"),
    "基本站": dict(color="#e67e22", size=15, edge="#a3520f", lw=0.3, label="基本站 National"),
    "一般站": dict(color="#2c7fb8", size=8, edge="none", lw=0, label="一般站 Regional"),
}

# 主图显示范围（投影米）—— 由经纬度四角投影确定
x_min, y_min = to_lcc.transform(73, 17)
x_max, y_max = to_lcc.transform(136, 54)

plt.rcParams["axes.unicode_minus"] = False
fig = plt.figure(figsize=(14, 11), dpi=200, facecolor="#f7f9fb")
ax = fig.add_axes([0.08, 0.10, 0.84, 0.80])
ax.set_facecolor("#e0e8ef")
ax.imshow(terrain, extent=ext, origin="upper", interpolation="bilinear", zorder=1)

# 省界：白色描边 + 浅灰细线
ax.add_collection(PatchCollection(prov_patches, facecolor="none", edgecolor="white",
                                  linewidth=1.1, alpha=0.8, zorder=3))
ax.add_collection(PatchCollection(prov_patches, facecolor="none", edgecolor="#6c7a89",
                                  linewidth=0.5, alpha=0.95, zorder=3))
# 国界：加粗深蓝灰
ax.add_collection(LineCollection(border_segs, colors="#1f2d3d", linewidths=2.0,
                                 zorder=5, capstyle="round"))
# 其他境界线（南海断续线等）
ax.add_collection(LineCollection(other_segs, colors="#2c3e50", linewidths=1.2,
                                 zorder=5, capstyle="round"))

for typ, st in style.items():
    sub = df[df["type"] == typ]
    ax.scatter(sub["X"], sub["Y"], s=st["size"], c=st["color"], marker="o",
               edgecolors=st["edge"], linewidths=st["lw"], zorder=7,
               label=st["label"], alpha=0.92)

ax.set_xlim(x_min, x_max)
ax.set_ylim(y_min, y_max)
ax.set_aspect("equal", adjustable="box")
# 用经纬度标注刻度
xticks_deg = np.arange(75, 136, 5)
yticks_deg = np.arange(20, 56, 5)
xt = [to_lcc.transform(v, 35)[0] for v in xticks_deg]
yt = [to_lcc.transform(105, v)[1] for v in yticks_deg]
ax.set_xticks(xt); ax.set_xticklabels([f"{v}°E" for v in xticks_deg], fontsize=9)
ax.set_yticks(yt); ax.set_yticklabels([f"{v}°N" for v in yticks_deg], fontsize=9)
ax.tick_params(colors="#2c3e50")
ax.set_xlabel("经度 Longitude", fontproperties=fp, fontsize=11, color="#2c3e50", labelpad=8)
ax.set_ylabel("纬度 Latitude", fontproperties=fp, fontsize=11, color="#2c3e50", labelpad=8)
for spine in ax.spines.values():
    spine.set_edgecolor("#95a5a6"); spine.set_linewidth(1.0)

fig.text(0.08, 0.945, "CN05.1 中国国家级气象台站分布",
         fontproperties=fp_b, fontsize=22, color="#1b3a5c", va="top")
fig.text(0.08, 0.912, "Distribution of National Meteorological Stations in China (CN05.1)",
         fontsize=11, color="#5d6d7e", va="top", style="italic")
fig.text(0.08, 0.884, "2421 个台站　|　基准站 211 · 基本站 631 · 一般站 1579　|　Lambert 等角圆锥投影 · 地形晕渲",
         fontproperties=fp, fontsize=10.5, color="#7f8c8d", va="top")

handles = [Line2D([0], [0], marker="o", ls="", color="w",
                  markerfacecolor=style[t]["color"], markeredgecolor=style[t]["edge"],
                  markersize=style[t]["size"] ** 0.5 * 1.5, label=style[t]["label"])
           for t in ("基准站", "基本站", "一般站")]
leg = ax.legend(handles=handles, loc="upper left", frameon=True, fontsize=10,
                prop=fp, framealpha=0.92, edgecolor="#bdc3c7", borderpad=0.9)
leg.get_frame().set_facecolor("#ffffff")

arrow = FancyArrowPatch((0.955, 0.87), (0.955, 0.93), transform=fig.transFigure,
                        arrowstyle="-|>", mutation_scale=18, linewidth=1.4, color="#1b3a5c")
fig.add_artist(arrow)
fig.text(0.955, 0.945, "N", fontproperties=fp_b, fontsize=12, ha="center", va="bottom", color="#1b3a5c")

# ---------- 5. 南海诸岛插图（同样 Lambert 投影） ----------
axin = inset_axes(ax, width="20%", height="30%", loc="lower right",
                  bbox_to_anchor=(0, 0.02, 1, 1), bbox_transform=ax.transAxes, borderpad=0.5)
axin.set_facecolor("#dfe9f2")
axin.imshow(terrain, extent=ext, origin="upper", interpolation="bilinear", zorder=1)
axin.add_collection(PatchCollection(prov_patches, facecolor="#e8eef3", edgecolor="#7f8c8d",
                                    linewidth=0.4, alpha=0.95, zorder=3))
axin.add_collection(LineCollection(border_segs, colors="#1f2d3d", linewidths=1.4, zorder=5))
axin.add_collection(LineCollection(other_segs, colors="#2c3e50", linewidths=1.0, zorder=5))
for typ, st in style.items():
    sub = df[df["type"] == typ]
    axin.scatter(sub["X"], sub["Y"], s=st["size"] * 0.45, c=st["color"], marker="o",
                 edgecolors=st["edge"], linewidths=0.2, zorder=7, alpha=0.9)
x1, y1 = to_lcc.transform(105, 2)
x2, y2 = to_lcc.transform(123, 24)
axin.set_xlim(x1, x2); axin.set_ylim(y1, y2)
axin.set_aspect("equal", adjustable="box")
axin.set_xticks([]); axin.set_yticks([])
for spine in axin.spines.values():
    spine.set_edgecolor("#5d6d7e"); spine.set_linewidth(1.1)
axin.set_title("南海诸岛", fontproperties=fp, fontsize=10, color="#1b3a5c", pad=3)

fig.text(0.08, 0.045,
         "底图：Natural Earth 地形晕渲（公有领域）　行政区划与境界线：2016 年省级行政区划数据　站点：CN05.1 台站信息",
         fontproperties=fp, fontsize=8.5, color="#95a5a6", va="bottom")

plt.savefig(OUT, dpi=200, bbox_inches="tight", facecolor=fig.get_facecolor())
print("已生成:", OUT)
