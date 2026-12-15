# -*- coding: utf-8 -*-
"""绘制 CN05.1 中国国家级气象台站分布图（Lambert 投影 + 浅绿灰地形晕渲）。
国界（陆地边界）与海岸线分离绘制，南海诸岛插图置于主图外，不遮挡主体。"""
import json
import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import reproject, Resampling, calculate_default_transform
from pyproj import CRS, Transformer
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon, FancyArrowPatch
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from shapely.geometry import shape
from shapely.ops import unary_union, transform as sh_transform
from scipy.ndimage import binary_dilation, median_filter

BASE = "D:/WorkSpace/2026/ClimateChangeData网站"
TIF = r"C:/Users/lenovo/AppData/Local/Temp/ne_50m_sr/NE1_50M_SR_W/NE1_50M_SR_W.tif"
PROV = f"{BASE}/中国_省_201610.geojson"
STATIONS = f"{BASE}/stations-geo.csv"
OUT = f"{BASE}/static/images/cn05-stations-map.png"

fp = FontProperties(fname="C:/Windows/Fonts/simhei.ttf")
fp_b = FontProperties(fname="C:/Windows/Fonts/msyhbd.ttc")

# ---------- 1. Lambert 等角圆锥投影 ----------
LCC = CRS.from_proj4("+proj=lcc +lat_1=25 +lat_2=47 +lat_0=35 +lon_0=105 "
                     "+x_0=0 +y_0=0 +ellps=WGS84 +datum=WGS84 +units=m +no_defs")
WGS = CRS.from_epsg(4326)
to_lcc = Transformer.from_crs(WGS, LCC, always_xy=True)
to_wgs = Transformer.from_crs(LCC, WGS, always_xy=True)

# ---------- 2. 地形晕渲重投影 ----------
bbox = (55, 0, 150, 68)  # 栅格范围充分大于主图显示区，避免 Lambert 投影扇形边角外露
with rasterio.open(TIF) as ds:
    win = ds.window(*bbox)
    src = ds.read(window=win)
    src_crs, src_tr = ds.crs, ds.window_transform(win)

dst_tr, dst_w, dst_h = calculate_default_transform(
    src_crs, LCC, src.shape[2], src.shape[1],
    left=bbox[0], bottom=bbox[1], right=bbox[2], top=bbox[3], resolution=4000)
rgb = np.zeros((3, dst_h, dst_w), dtype=np.uint8)
for i in range(3):
    reproject(src[i], rgb[i], src_transform=src_tr, src_crs=src_crs,
              dst_transform=dst_tr, dst_crs=LCC, resampling=Resampling.bilinear)
# 有效像素掩膜：源栅格重投影后在 Lambert 平面呈扇形，扇形外无数据
valid_src = np.ones(src.shape[1:], dtype=np.uint8)
valid_dst = np.zeros((dst_h, dst_w), dtype=np.uint8)
reproject(valid_src, valid_dst, src_transform=src_tr, src_crs=src_crs,
          dst_transform=dst_tr, dst_crs=LCC, resampling=Resampling.nearest)

R, G, B = rgb[0].astype(np.float32), rgb[1].astype(np.float32), rgb[2].astype(np.float32)
# 海洋掩膜：明显蓝色
sea = (B > R + 25) & (B > G + 12)

lum = 0.299 * R + 0.587 * G + 0.114 * B
lo = np.percentile(lum[~sea], 3)
hi = np.percentile(lum[~sea], 97)
g = np.clip((lum - lo) / (hi - lo + 1e-6), 0, 1)

# 浅绿明亮地形（参考配色：阴影灰绿、平地浅薄荷绿、高光近白）
g2 = np.clip((g - 0.5) * 1.35 + 0.52, 0, 1)
S = np.array([0.45, 0.57, 0.52], dtype=np.float32)   # 阴影
M = np.array([0.76, 0.87, 0.81], dtype=np.float32)   # 中间调
H = np.array([0.97, 0.99, 0.98], dtype=np.float32)   # 高光
land = np.zeros((*g2.shape, 3), dtype=np.float32)
for k in range(3):
    land[..., k] = np.interp(g2, [0.0, 0.52, 1.0], [S[k], M[k], H[k]])

ocean = np.zeros_like(land)
ocean[..., 0] = 0.77; ocean[..., 1] = 0.87; ocean[..., 2] = 0.92
terrain = np.clip(np.where(sea[..., None], ocean, land), 0, 1)

# 扇形数据区之外统一为背景色，消除投影梯形边角
terrain[valid_dst == 0] = np.array([0.91, 0.94, 0.96], dtype=np.float32)

h, w = terrain.shape[:2]
ext = (dst_tr.c, dst_tr.c + dst_tr.a * w, dst_tr.f + dst_tr.e * h, dst_tr.f)

def proj_geom(geom):
    return sh_transform(lambda xx, yy, z=None: to_lcc.transform(xx, yy), geom)

def geom_segments(gs):
    geoms = list(gs.geoms) if gs.geom_type in ("MultiLineString", "GeometryCollection") else [gs]
    segs = []
    for ln in geoms:
        if ln.geom_type != "LineString":
            continue
        pp = proj_geom(ln)
        arr = np.array(pp.coords)
        if len(arr) >= 2:
            segs.append(arr)
    return segs

# ---------- 3. 行政区、国界与海岸线 ----------
with open(PROV, encoding="utf-8") as f:
    gj = json.load(f)

land_geoms, border_lines = [], []
for ft in gj["features"]:
    geom, gs = ft["geometry"], shape(ft["geometry"])
    if geom["type"] in ("Polygon", "MultiPolygon"):
        land_geoms.append(gs)
    elif geom["type"] in ("LineString", "MultiLineString"):
        border_lines.append(gs)

prov_patches = []
for gs in land_geoms:
    polys = list(gs.geoms) if gs.geom_type == "MultiPolygon" else [gs]
    for p in polys:
        pp = proj_geom(p)
        prov_patches.append(MplPolygon(np.array(pp.exterior.coords), closed=True))

# 并集外边界（含海岸线 + 陆地国界）。大陆外边界是一条连续闭合环，
# 必须按顶点是否临海拆成若干段，不能整环归类（否则海岸线会被当成国界）。
outer = unary_union(land_geoms).boundary
outer_segs = geom_segments(outer)

# 海掩膜膨胀 2 像素：顶点落在膨胀后的海区即视为海岸线
sea_dil = binary_dilation(sea, iterations=2)

def split_ring(seg):
    """把一条边界环按“顶点临海与否”拆分为海岸线段与陆界段。"""
    xs, ys = seg[:, 0], seg[:, 1]
    c = np.clip(((xs - dst_tr.c) / dst_tr.a).astype(int), 0, sea.shape[1] - 1)
    r = np.clip(((ys - dst_tr.f) / dst_tr.e).astype(int), 0, sea.shape[0] - 1)
    flag = sea_dil[r, c]
    if len(flag) >= 9:
        flag = median_filter(flag.astype(np.uint8), size=9, mode="nearest").astype(bool)
    changes = np.where(np.diff(flag.astype(int)) != 0)[0] + 1
    bounds = np.concatenate(([0], changes, [len(seg)]))
    coast, border = [], []
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        sub = seg[a:min(b + 1, len(seg))]  # 带入切换顶点，保证线段连续
        if len(sub) >= 2:
            (coast if flag[a] else border).append(sub)
    return coast, border

coast_segs, land_border_segs = [], []
for seg in outer_segs:
    c_segs, b_segs = split_ring(seg)
    coast_segs.extend(c_segs)
    land_border_segs.extend(b_segs)

# 其他境界线（南海断续线等，完整保留）
other_segs = []
for gs in border_lines:
    other_segs.extend(geom_segments(gs))

print("陆地国界段:", len(land_border_segs), "海岸线段:", len(coast_segs), "断续线等:", len(other_segs))

# ---------- 4. 站点 ----------
df = pd.read_csv(STATIONS, encoding="utf-8-sig")
df["X"], df["Y"] = to_lcc.transform(df["Lon_n"].values, df["Lat_n"].values)
style = {
    "基准站": dict(color="#c0392b", size=30, edge="#7b1c12", lw=0.5, label="基准站 Reference"),
    "基本站": dict(color="#e67e22", size=15, edge="#a3520f", lw=0.3, label="基本站 National"),
    "一般站": dict(color="#2c7fb8", size=8, edge="none", lw=0, label="一般站 Regional"),
}

# 主图范围：取省级多边形顶点（纬度≥17°）投影后的真实外包，
# 避免 Lambert 投影下用经纬角点换算导致的裁切/留白
_vx, _vy = [], []
for _gs in land_geoms:
    _polys = list(_gs.geoms) if _gs.geom_type == "MultiPolygon" else [_gs]
    for _p in _polys:
        _arr = np.asarray(_p.exterior.coords)
        _m = _arr[:, 1] >= 17.0
        if _m.any():
            _vx.append(_arr[_m, 0]); _vy.append(_arr[_m, 1])
_vlon = np.concatenate(_vx); _vlat = np.concatenate(_vy)
_px, _py = to_lcc.transform(_vlon, _vlat)
_gx0, _gx1, _gy0, _gy1 = _px.min(), _px.max(), _py.min(), _py.max()
_gdx, _gdy = _gx1 - _gx0, _gy1 - _gy0
x_min = _gx0 - 0.012 * _gdx
x_max = _gx1 + 0.012 * _gdx + 0.13 * _gdx   # 东侧留海域放南海诸岛插图
y_min = _gy0 - 0.012 * _gdy
y_max = _gy1 + 0.012 * _gdy

plt.rcParams["axes.unicode_minus"] = False
fig = plt.figure(figsize=(15, 11), dpi=200, facecolor="#f5f8fa")
ax = fig.add_axes([0.07, 0.085, 0.86, 0.75])
ax.set_facecolor("#e6eef2")
ax.imshow(terrain, extent=ext, origin="upper", interpolation="bilinear", zorder=1)

# 省界
ax.add_collection(PatchCollection(prov_patches, facecolor="none", edgecolor="white",
                                  linewidth=1.0, alpha=0.8, zorder=3))
ax.add_collection(PatchCollection(prov_patches, facecolor="none", edgecolor="#8c9aa5",
                                  linewidth=0.45, alpha=0.9, zorder=3))
# 海岸线：细的蓝色灰线，表示海陆分界（不是国界）
ax.add_collection(LineCollection(coast_segs, colors="#4a86a8", linewidths=0.7,
                                 zorder=4, alpha=0.85))
# 陆地国界：粗深色
ax.add_collection(LineCollection(land_border_segs, colors="#2b3a4a", linewidths=2.0,
                                 zorder=5, capstyle="round"))
# 南海断续线等
ax.add_collection(LineCollection(other_segs, colors="#2b3a4a", linewidths=1.2,
                                 zorder=5, capstyle="round"))

for typ, st in style.items():
    sub = df[df["type"] == typ]
    ax.scatter(sub["X"], sub["Y"], s=st["size"], c=st["color"], marker="o",
               edgecolors=st["edge"], linewidths=st["lw"], zorder=7,
               label=st["label"], alpha=0.92)

ax.set_xlim(x_min, x_max)
ax.set_ylim(y_min, y_max)
ax.set_aspect("equal", adjustable="box")
xticks_deg = np.arange(75, 136, 5)
yticks_deg = np.arange(20, 56, 5)
ax.set_xticks([to_lcc.transform(v, 35)[0] for v in xticks_deg])
ax.set_xticklabels([f"{v}°E" for v in xticks_deg], fontsize=9)
ax.set_yticks([to_lcc.transform(105, v)[1] for v in yticks_deg])
ax.set_yticklabels([f"{v}°N" for v in yticks_deg], fontsize=9)
ax.tick_params(colors="#2c3e50")
ax.set_xlabel("经度 Longitude", fontproperties=fp, fontsize=11, color="#2c3e50", labelpad=8)
ax.set_ylabel("纬度 Latitude", fontproperties=fp, fontsize=11, color="#2c3e50", labelpad=8)
for spine in ax.spines.values():
    spine.set_edgecolor("#95a5a6"); spine.set_linewidth(1.0)

fig.text(0.07, 0.945, "CN05.1 中国国家级气象台站分布",
         fontproperties=fp_b, fontsize=22, color="#1b3a5c", va="top")
fig.text(0.07, 0.912, "Distribution of National Meteorological Stations in China (CN05.1)",
         fontsize=11, color="#5d6d7e", va="top", style="italic")
fig.text(0.07, 0.884, "2421 个台站　|　基准站 211 · 基本站 631 · 一般站 1579　|　Lambert 等角圆锥投影 · 地形晕渲",
         fontproperties=fp, fontsize=10.5, color="#7f8c8d", va="top")

handles = [Line2D([0], [0], marker="o", ls="", color="w",
                  markerfacecolor=style[t]["color"], markeredgecolor=style[t]["edge"],
                  markersize=style[t]["size"] ** 0.5 * 1.5, label=style[t]["label"])
           for t in ("基准站", "基本站", "一般站")]
leg = ax.legend(handles=handles, loc="upper left", frameon=True, fontsize=10,
                prop=fp, framealpha=0.92, edgecolor="#bdc3c7", borderpad=0.9)
leg.get_frame().set_facecolor("#ffffff")

arrow = FancyArrowPatch((0.94, 0.88), (0.94, 0.94), transform=fig.transFigure,
                        arrowstyle="-|>", mutation_scale=18, linewidth=1.4, color="#1b3a5c")
fig.add_artist(arrow)
fig.text(0.94, 0.955, "N", fontproperties=fp_b, fontsize=12, ha="center", va="bottom", color="#1b3a5c")

# ---------- 5. 南海诸岛插图：主图框内右下角空白海域 ----------
axin = ax.inset_axes([0.832, 0.015, 0.155, 0.315])
axin.set_facecolor("#e6eef2")
axin.imshow(terrain, extent=ext, origin="upper", interpolation="bilinear", zorder=1)
axin.add_collection(PatchCollection(prov_patches, facecolor="#dfe8ea", edgecolor="#8c9aa5",
                                    linewidth=0.4, alpha=0.95, zorder=3))
axin.add_collection(LineCollection(coast_segs, colors="#4a86a8", linewidths=0.5, zorder=4))
axin.add_collection(LineCollection(land_border_segs, colors="#2b3a4a", linewidths=1.1, zorder=5))
axin.add_collection(LineCollection(other_segs, colors="#2b3a4a", linewidths=1.0, zorder=5))
for typ, st in style.items():
    sub = df[df["type"] == typ]
    axin.scatter(sub["X"], sub["Y"], s=st["size"] * 0.4, c=st["color"], marker="o",
                 edgecolors=st["edge"], linewidths=0.2, zorder=7, alpha=0.9)
x1, y1 = to_lcc.transform(106, 3)
x2, y2 = to_lcc.transform(123, 24)
axin.set_xlim(x1, x2); axin.set_ylim(y1, y2)
axin.set_aspect("equal", adjustable="box")
axin.set_xticks([]); axin.set_yticks([])
for spine in axin.spines.values():
    spine.set_edgecolor("#5d6d7e"); spine.set_linewidth(1.2)
axin.set_title("南海诸岛", fontproperties=fp, fontsize=10, color="#1b3a5c", pad=3)

fig.text(0.07, 0.045,
         "底图：Natural Earth 地形晕渲（公有领域）　行政区划与境界线：2016 年省级行政区划数据　站点：CN05.1 台站信息",
         fontproperties=fp, fontsize=8.5, color="#95a5a6", va="bottom")

plt.savefig(OUT, dpi=200, bbox_inches="tight", facecolor=fig.get_facecolor())
print("已生成:", OUT)
