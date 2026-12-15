# 项目长期记忆：气候变化研究格点数据集网站

## 项目概况
- 站点：https://climatechange-data.netlify.app/ ，目标域名 www.climatechange-data.cn（CNAME 待用户侧解析）。
- Hugo v0.172.3 自建主题（layouts/ + static/css/style.css）；仓库 git@github.com:daxiawj/climatechange-data.git（main）。
- Netlify site_id=6bab69e9-5e38-4ead-a6ff-31b0d9129993；部署方式：hugo 构建 → zip 上传 /api/v1/sites/<id>/deploys（Git 自动部署未授权 GitHub App，勿依赖 push 自动构建）。
- 内容页：content/datasets/{cn05,regcm4-projections,regcm4-bias-corrected}.md；站点全名“气候变化研究格点数据集”。

## 用户明确要求（须遵守）
- 全站不得出现竺可桢-南森国际研究中心/NZC 的中英文名称与 logo，页脚无联系方式；页脚左访问统计（busuanzi）、右版权。
- 不得改动用户提供的正文内容：数据页正文（来自原站抓取）原样保留，不要往正文里加图说明段落；说明信息放图内或 alt。
- 站点图为 Lambert 等角圆锥投影（+proj=lcc +lat_1=25 +lat_2=47 +lat_0=35 +lon_0=105），地形晕渲底图，站点按类型分色（基准/基本/一般）。
- 海岸线不得画成国界：海岸线细蓝线、陆地国界粗深线（逐顶点近海判定拆分环）；南海断续线按数据现有 10 段完整绘制，不自行增删、不标段数。
- 南海诸岛插图放主图框内右下角（不遮挡陆地/站点）；主图须含海南岛，边界用省级多边形投影外包计算，不能用经纬角点。
- 页眉全站统一两行结构（品牌行 + 导航行），首页带副标题、内页导航右对齐，高度一致。
- 所有页面页眉用 climate-hero.webp 背景大图。

## 工具与脚本
- Hugo 二进制：C:/Users/lenovo/.workbuddy/binaries/hugo/hugo.exe（/tmp/hugo-bin/hugo.exe 副本）。
- 站点图脚本 scripts/draw_stations.py：输出 static/images/cn05-stations-map.png → 转 webp → cp 到根 cn05-stations-map-source.png → 删 static 下 png；脚注 fig.text y=0.012，ax [0.07,0.105,0.86,0.73]。
- GIF 重投影脚本 scripts/reproject_gif.py：源 regcm4-bias-corrected-source.gif（628×380, 3帧）；有效色判定：亮黄/橙 (R≥245 & R−B≥20) | 深红 (R≥195 & G,B≤95) | 纯白 (min≥250)，其余最近邻回填；输出 1056×624 GIF。
- 地形底图：Natural Earth 50m shaded relief（C:/Users/lenovo/AppData/Local/Temp/ne_50m_sr/NE1_50M_SR_W/NE1_50M_SR_W.tif）。
- 数据源：stations-geo.csv（2421 站）、中国_省/市/县_201610.geojson。
- 坑：Git Bash /tmp = C:/Users/lenovo/AppData/Local/Temp；rasterio Affine 的 a/e 是缩放、c/f 是平移；Hugo 语言码全小写、keywords 用字符串、页面级用 metakeywords；range 内用 {{ $item := . }} 保存上下文。

## 部署流程（每轮改动后）
hugo --gc --minify → zip public → POST Netlify deploys（Authorization Bearer token 由用户每轮提供，不写入仓库/记忆）→ 轮询 state=ready → curl 线上验证。
