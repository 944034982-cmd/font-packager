# 字体封装工具（部署版）

## 零预算公网部署（Streamlit Community Cloud）

本项目可以直接通过 GitHub 免费部署到 Streamlit Community Cloud：

1. 将整个项目推送到 GitHub 仓库。
2. 登录 <https://share.streamlit.io/> 并连接 GitHub。
3. 创建应用时选择该仓库和 `main` 分支。
4. Main file path 填写 `app_spacing_adjust.py`。
5. Python 版本选择 `3.12`，然后点击 Deploy。

平台会读取：

- `requirements.txt` 安装 Python 依赖；
- `packages.txt` 安装 FontForge 和 potrace；
- `.streamlit/config.toml` 将上传上限设置为 300MB。

免费应用连续 12 小时无人访问后会休眠，下一位访问者可以唤醒。免费实例资源有限，
不适合多人同时封装大型字体。

## 一、这是什么

将手写中文字体图片（PNG / ZIP）自动封装为可安装的 TTF 字体文件，同时注入英文字母、数字、标点符号，并生成展示海报和字体 Icon。

核心流程：
```
用户上传 ZIP（内含按 Unicode 命名的 PNG）
  → 解压、识别字符（汉字/英数/标点分组）
  → potrace 将 PNG 位图矢量化为 SVG 路径
  → 从内置字体提取英文/数字/标点 SVG
  → FontForge 将所有 SVG 合并为 TTF
  → fonttools 修复 cmap 编码 + name 元数据
  → 输出 TTF + 展示海报 + 字体 Icon
```

---

## 二、系统依赖

### 必须安装的系统级工具

| 依赖 | 用途 | macOS | Linux (apt) | Linux (yum) |
|------|------|-------|-------------|-------------|
| **FontForge** | SVG→TTF 字形合并 | `brew install fontforge` | `apt install fontforge` | `yum install fontforge` |
| **potrace** | PNG 位图转 SVG 矢量 | `brew install potrace` | `apt install potrace` | `yum install potrace` |
| **Python 3.10+** | 运行 Streamlit 应用 | `brew install python@3.12` | `apt install python3` | `yum install python3` |

验证安装：
```bash
fontforge --version
potrace --version
python3 --version
```

### Python 依赖

```bash
pip install -r requirements.txt
```

依赖清单（`requirements.txt`）：
```
streamlit>=1.32.0
Pillow>=10.0.0
fonttools>=4.40.0
pypinyin>=0.49.0
```

---

## 三、文件结构

```
font-packager-deploy/
├── app.py                        # 核心库：PNG→SVG→TTF pipeline、字体渲染、海报/Icon 生成
├── app_spacing_adjust.py         # 主入口（Streamlit Web 界面，当前主力版本）
├── app_rough.py                  # 不平滑变体（保留噪点边缘）
├── assets/
│   ├── SourceHanSansCN-Light.otf  # 内置细体字源（英文/标点提取用，7.9MB）
│   ├── SourceHanSansCN-Heavy.ttf  # 内置粗体字源（8.8MB）
│   └── fonts/                     # 16 款内置英文字体（用户可选）
│       ├── Roboto-Regular.ttf
│       ├── Montserrat-Regular.ttf
│       ├── Lato-Regular.ttf
│       ├── Nunito-Regular.ttf
│       ├── WorkSans-Regular.ttf
│       ├── Barlow-Regular.ttf
│       ├── Oswald-Regular.ttf
│       ├── BebasNeue-Regular.ttf
│       ├── Quicksand-Regular.ttf
│       ├── Merriweather-Regular.ttf
│       ├── Cormorant-Regular.ttf
│       ├── Pacifico-Regular.ttf
│       ├── DancingScript-Regular.ttf
│       ├── Caveat-Regular.ttf
│       ├── SourceCodePro-Regular.ttf
│       └── SpaceMono-Regular.ttf
├── .streamlit/
│   └── config.toml               # Streamlit 配置（上传限制 300MB）
├── requirements.txt              # Python pip 依赖
├── packages.txt                  # 系统级依赖清单
├── start_local.sh                # 本机启动（基础版）
├── start_lan.sh                  # 局域网启动
├── start_local_spacing.sh       # 本机启动（平滑版，推荐）
├── start_local_rough.sh          # 本机启动（粗糙版）
├── setup_new_mac.sh              # macOS 一键部署脚本（含 launchd 守护进程）
├── .gitignore
└── README.md                     # 本文件
```

---

## 四、快速启动

### 方式一：直接运行

```bash
cd font-packager-deploy

# 安装依赖
pip install -r requirements.txt

# 启动（推荐平滑版）
streamlit run app_spacing_adjust.py \
  --server.port 8899 \
  --server.address 0.0.0.0 \
  --server.headless true
```

浏览器访问：`http://localhost:8899`

### 方式二：用启动脚本

```bash
# 本机访问
bash start_local_spacing.sh

# 局域网访问（0.0.0.0）
bash start_lan.sh
```

> **注意**：启动脚本里写死了 `/opt/anaconda3/bin/streamlit` 路径，如果用其他 Python 环境，请修改脚本或直接用 `streamlit run` 命令。

### 方式三：macOS 一键部署（含开机自启）

```bash
bash setup_new_mac.sh
```

这会自动安装依赖、配置 launchd 守护进程，重启后自动恢复运行。

### 方式四：Docker 部署

```dockerfile
FROM python:3.12-slim

# 系统依赖
RUN apt-get update && apt-get install -y \
    fontforge potrace && \
    rm -rf /var/lib/apt/lists/*

# Python 依赖
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

# 项目文件
COPY . .

# Streamlit 配置（已含 .streamlit/config.toml）

EXPOSE 8899
CMD ["streamlit", "run", "app_spacing_adjust.py", \
     "--server.port", "8899", \
     "--server.address", "0.0.0.0", \
     "--server.headless", "true"]
```

```bash
docker build -t font-packager .
docker run -p 8899:8899 font-packager
```

---

## 五、核心配置

### 5.1 Streamlit 配置（`.streamlit/config.toml`）

```toml
[server]
maxUploadSize = 300   # ZIP 上传限制 300MB（默认 200MB 不够）
```

### 5.2 可调参数（Web 界面）

| 参数 | 范围 | 默认值 | 说明 |
|------|------|--------|------|
| 粗糙度 | 64-512 | 128 | potrace 矢量化分辨率，越低越平滑 |
| 字宽 | 50-150 | 100 | 中文字形缩放比 |
| 间距 | 400-1000 | 700 | 中文字符间距 |
| 英文/数字间距 | 300-800 | 540 | 英数字符间距 |
| 英文/数字大小 | 50-150 | 100 | 英数字形缩放比 |
| 标点间距 | 200-700 | 420 | 标点字符间距 |
| 标点大小 | 50-150 | 100 | 标点字形缩放比 |
| 英数上下偏移 | -800~100 | -480 | 英数字形垂直对齐 |
| 顶部边界 | - | 880 | 字体 ascent |
| 底部边界 | - | 120 | 字体 descent |

### 5.3 FontForge 超时

当前 `app_spacing_adjust.py` 中 FontForge 子进程超时设为 **2400 秒**（40 分钟），因为大型字库（3000+ 字）合并耗时较长。

封装已开启 `skip_simplify=True`（跳过 `simplify()`/`removeOverlap()`），大幅缩短封装时间。

---

## 六、性能指标

| 指标 | 数值 |
|------|------|
| 单次封装耗时 | 3000 字约 2-5 分钟 |
| 内存占用 | 约 1-2 GB |
| CPU 占用 | 高（potrace + FontForge 串行，占满 1 核） |
| 临时磁盘 | 约 500MB-1GB（`/tmp`，完成后自动清理） |
| 并发 | **不支持**（单进程 Streamlit，同时只能处理一个封装任务） |

---

## 七、网络与安全

### 7.1 端口

- 默认端口：**8899**（可改）
- 仅需放行 inbound TCP 8899
- **无** outbound 请求（fontforge/potrace 都是本地子进程调用）

### 7.2 认证

- 当前**无**认证机制
- 建议放在内网/VPN 后面，或加 nginx basic auth 反代

### 7.3 数据

- 上传文件**不持久化**，封装完成后临时文件自动清理
- 无数据库、无 API Key、无外部服务依赖

---

## 八、封装结果输出

封装完成后，页面展示：

1. **展示海报**（1080×1440 竖版 PNG）— 再别康桥前 4 句 + 1 句英文 + 字体名
2. **字体 Icon**（456×216 圆角透明 PNG）— 字体名居中
3. **TTF 字体文件**

点击「一键下载全部」按钮，打包为 ZIP 一次性下载（TTF + 海报 + Icon）。

---

## 九、部署检查清单

- [ ] 服务器已安装 FontForge（`fontforge --version` 能输出）
- [ ] 服务器已安装 potrace（`potrace --version` 能输出）
- [ ] Python 3.10+ 可用
- [ ] `pip install -r requirements.txt` 成功
- [ ] `/tmp` 有 ≥ 2GB 可用空间
- [ ] 端口 8899（或自定义端口）已放行
- [ ] `.streamlit/config.toml` 已就位（maxUploadSize=300）
- [ ] `assets/` 目录完整（含 2 个思源字体 + 16 个英文字体）
- [ ] 是否需要认证？（当前无）
- [ ] 是否需要并发？（当前不支持，需多实例部署）

---

## 十、常见问题

### Q: 上传 ZIP 很慢？
A: WiFi 带宽限制 + Streamlit 上传使用 base64 编码有 33% 额外开销。建议用有线网络或部署在服务器上本地访问。

### Q: 封装卡在"合并字体"很久？
A: 正常现象。3000+ 字的 `removeOverlap()` 是 O(n²) 操作。当前已开启 `skip_simplify=True` 跳过此步骤，耗时约 2-5 分钟。

### Q: 局域网其他同事打不开？
A: 检查：① 是否同一网段（`172.31.x.x`）② macOS 防火墙是否放行 ③ 用 `http://你的IP:8899` 而不是 `localhost`。

### Q: 封装后的字体在某些软件里显示乱码？
A: 字体 cmap 编码已用 fonttools 修复。如果仍有问题，检查 PNG 文件名是否正确对应 Unicode 码点（如 `4E00.png` 对应"一"）。
