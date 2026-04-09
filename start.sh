#!/bin/bash
# Seedance 2.0 可视化操作界面 - 一键启动脚本

echo "=================================="
echo "  Seedance 2.0 可视化操作界面"
echo "=================================="
echo ""

# 检查 Python
if ! command -v python3 &> /dev/null; then
    echo "错误: 未找到 python3，请先安装 Python 3"
    exit 1
fi

cd "$(dirname "$0")"

# 安装依赖
echo "正在检查并安装依赖..."
pip3 install flask requests -q 2>/dev/null

if [ $? -ne 0 ]; then
    echo "依赖安装失败，请手动运行: pip3 install flask requests"
    exit 1
fi

echo ""
echo "启动成功！请在浏览器中打开:"
echo ""
echo "  http://localhost:5000"
echo ""
echo "按 Ctrl+C 停止服务"
echo "=================================="
echo ""

# 启动
python3 app.py
