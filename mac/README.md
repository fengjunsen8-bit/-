# NoiseFeedback macOS 版 — 噪音自动反馈系统 v3.0

楼下安静了？用这个程序来提醒楼上的噪音。

## 功能

- 实时麦克风噪音检测（dB 显示 + 频段分析）
- 噪音超过阈值时自动播放提醒音频
- 可设置连续播放次数和时长
- 自动录音保存证据（WAV）
- 触发历史记录

## 构建方法（需在 Mac 上操作）

### 前置条件

- macOS 11 (Big Sur) 或更高版本
- Python 3.10+
- 可选：`brew install create-dmg`（更好看的 DMG）

### 一键构建

```bash
cd noise_feedback_mac
chmod +x build_macos.sh create_dmg.sh
./build_macos.sh     # 编译 .app 包
./create_dmg.sh      # 生成 DMG 安装包
```

构建完成后：

- `dist/NoiseFeedback.app` — 可直接运行的 .app 包
- `NoiseFeedback.dmg` — 可分发的 DMG 安装包

### 手动运行（不编译）

在 Mac 上直接运行 Python 源码：

```bash
cd noise_feedback_mac
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 src/noise_feedback_app.py
```

## 文件说明

| 文件 | 说明 |
|---|---|
| `src/noise_feedback_app.py` | macOS 适配版 Python 源码 |
| `alert.wav` | 默认提醒音频 |
| `requirements.txt` | Python 依赖 |
| `Info.plist` | macOS 应用元信息（含麦克风权限声明） |
| `NoiseFeedback.spec` | PyInstaller 编译配置 |
| `build_macos.sh` | 构建脚本 |
| `create_dmg.sh` | DMG 生成脚本 |

## macOS 特别说明

- **麦克风权限**：首次运行会弹出系统权限对话框，需要允许
- **数据存储**：配置和历史记录保存在 `~/Library/Application Support/NoiseFeedback/`
- **字体**：自动使用 macOS 系统字体（Helvetica Neue / Menlo）
