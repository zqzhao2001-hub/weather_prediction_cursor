#!/bin/bash
echo "══════════════════════════════════════"
echo "  首尔天气预测系统"
echo "  启动中..."
echo "══════════════════════════════════════"

cd "$(dirname "$0")/backend"
source venv/bin/activate
python app.py
