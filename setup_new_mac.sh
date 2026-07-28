#!/bin/bash
# ============================================================
# 字体封装工具 - 新 Mac 一键部署脚本
# 使用方法：
#   把整个项目文件夹拷到新 Mac，在终端执行：
#     bash setup_new_mac.sh
# ============================================================

set -e

USERNAME="$(whoami)"
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLIST_LABEL="com.${USERNAME}.fontpkg.spacing"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_LABEL}.plist"
STREAMLIT_BIN=""
PORT=8507

echo ""
echo "=============================="
echo " 字体封装工具 - 环境检查 & 部署"
echo "=============================="
echo "用户名  : $USERNAME"
echo "项目路径: $PROJECT_DIR"
echo "端口    : $PORT"
echo ""

# ---- 检测 streamlit 路径 ----
for bin in \
    "$HOME/anaconda3/bin/streamlit" \
    "$HOME/miniconda3/bin/streamlit" \
    "/opt/anaconda3/bin/streamlit" \
    "/opt/miniconda3/bin/streamlit" \
    "$(which streamlit 2>/dev/null)"; do
    if [ -x "$bin" ]; then
        STREAMLIT_BIN="$bin"
        break
    fi
done

if [ -z "$STREAMLIT_BIN" ]; then
    echo "❌ 未找到 streamlit，请先安装 Anaconda：https://www.anaconda.com"
    echo "   安装后执行：pip install streamlit"
    exit 1
fi
echo "✅ streamlit : $STREAMLIT_BIN"

PYTHON_BIN="$(dirname "$STREAMLIT_BIN")/python"

# ---- 检测 fontforge ----
if ! command -v fontforge &>/dev/null; then
    echo "⚠️  未找到 fontforge，尝试 Homebrew 安装..."
    if command -v brew &>/dev/null; then
        brew install fontforge
    else
        echo "❌ 请先安装 Homebrew（https://brew.sh），再重新运行此脚本"
        exit 1
    fi
fi
echo "✅ fontforge : $(which fontforge)"

# ---- 安装 Python 依赖 ----
echo ""
echo "📦 安装 Python 依赖..."
"$PYTHON_BIN" -m pip install --quiet streamlit pillow fonttools
echo "✅ Python 依赖安装完成"

# ---- 停止旧守护进程（如有）----
if [ -f "$PLIST_PATH" ]; then
    launchctl unload "$PLIST_PATH" 2>/dev/null || true
    echo "🔄 已停止旧守护进程"
fi

CONDA_BIN_DIR="$(dirname "$STREAMLIT_BIN")"

# ---- 写守护进程 plist ----
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST_PATH" << PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${PLIST_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>${STREAMLIT_BIN}</string>
        <string>run</string>
        <string>${PROJECT_DIR}/app_spacing_adjust.py</string>
        <string>--server.port</string>
        <string>${PORT}</string>
        <string>--server.address</string>
        <string>0.0.0.0</string>
        <string>--server.headless</string>
        <string>true</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/tmp/fontpkg_spacing.log</string>
    <key>StandardErrorPath</key>
    <string>/tmp/fontpkg_spacing_err.log</string>
    <key>WorkingDirectory</key>
    <string>${PROJECT_DIR}</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>${CONDA_BIN_DIR}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
        <key>HOME</key>
        <string>${HOME}</string>
    </dict>
</dict>
</plist>
PLIST

echo ""
echo "🚀 启动守护进程..."
launchctl load "$PLIST_PATH"
sleep 4

# ---- 验证 ----
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:$PORT 2>/dev/null || echo "000")

LOCAL_IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "（请手动查看网络设置）")

echo ""
if [ "$HTTP_CODE" = "200" ]; then
    echo "=============================="
    echo "✅ 部署成功！"
    echo ""
    echo "内网访问地址："
    echo "  http://${LOCAL_IP}:${PORT}"
    echo ""
    echo "本机访问地址："
    echo "  http://127.0.0.1:${PORT}"
    echo ""
    echo "重启 Mac 后会自动恢复运行，无需手动启动。"
    echo "日志位置：/tmp/fontpkg_spacing.log"
    echo "=============================="
else
    echo "⚠️  服务启动中或未响应（HTTP $HTTP_CODE），等几秒后访问："
    echo "  http://${LOCAL_IP}:${PORT}"
    echo ""
    echo "如有问题，查看日志："
    echo "  cat /tmp/fontpkg_spacing_err.log"
fi
