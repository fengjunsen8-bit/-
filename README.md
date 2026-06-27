# NoiseFeedback — 噪音自动反馈系统

## 简介

**NoiseFeedback** 是一个跨平台的噪音自动监测与提醒系统。当检测到超过设定阈值的噪音时，它会自动播放提醒音频、录制噪音证据，帮助解决楼上噪音、办公环境嘈杂等场景下的沟通问题。

## 功能特性

- **实时噪音监测** — 通过麦克风采集环境音频，实时显示当前分贝值和频谱分布（低频/中频/高频）
- **智能触发** — 噪音超过设定阈值时自动触发，支持可配置的触发灵敏度（校准偏移）和阈值
- **多级回击播放** — 触发后可连续播报提醒音频，支持设置播放次数和总时长
- **录音取证** — 触发时可自动录制噪音现场，保存为 WAV 格式文件作为证据
- **触发记录** — 内置历史记录面板，记录每次触发的 dB 值、时间戳和录音文件
- **多平台支持** — 同一套逻辑横跨 Windows、macOS、Android、Web 四大平台

## 截图

### Windows 端
（启动后界面：设备设置、参数面板、实时 dB 显示、频段分析、触发记录、日志面板）

### Android 端
（通过 WebView 加载的 HTML 版本，支持麦克风授权、推送通知）

## 平台版本

| 平台 | 构建方式 | 说明 |
|---|---|---|
| **Windows** | `windows/NoiseFeedback.exe` | PyInstaller 打包的直接可执行文件，双击即用 |
| **macOS** | `mac/build_macos.sh` → `mac/create_dmg.sh` | 在 Mac 上运行构建脚本生成 .app 和 .dmg |
| **Android** | `android/NoiseFeedback.apk` | 直接安装 APK，原生 Java 应用 |
| **Web** | `src/noise_feedback.html` | 纯前端 Web Audio API 版本，浏览器打开即可使用 |
| **Python 源码** | `python3 src/noise_feedback_app.py` | 跨平台 Python 源码，需安装依赖 |

## 使用说明

### Windows / Python 跨平台版

1. 选择输入设备（麦克风）和输出设备（音箱）
2. 加载提醒音频（支持 WAV，或直接点击"生成提示音"）
3. 设置触发阈值（dB）和校准偏移
4. 配置反馈参数：播放次数、时长、是否录音
5. 点击"开始运行" — 当环境噪音超过阈值时自动播报

### Android 版

安装 APK 后，授予麦克风权限即可使用。界面采用与桌面端相同的布局，通过 WebView 加载自适应 HTML 页面。

### macOS 版

在 Mac 上执行以下命令构建：

```bash
cd mac
chmod +x build_macos.sh create_dmg.sh
./build_macos.sh      # 编译 .app 包
./create_dmg.sh       # 生成 .dmg 安装包
```

构建完成后可直接运行 `NoiseFeedback.app` 或分发 `.dmg`。

### Web 版

直接用浏览器打开 `src/noise_feedback.html`，点击"授权麦克风"即可开始使用。

## 技术栈

- **桌面端（Windows/macOS）**: Python 3 + tkinter + sounddevice + numpy + scipy
- **Android**: Java + Android WebView + Gradle 8.9
- **Web**: 纯 HTML/JS + Web Audio API
- **桌面打包**: PyInstaller

## 构建依赖

### Python 依赖

```bash
pip install sounddevice numpy scipy pyinstaller
```

### Android 依赖

- Android Studio
- Gradle 8.9（已在项目中配置 wrapper）
- Android SDK 34+

### macOS 依赖

- Python 3.10+
- 可选：`brew install create-dmg`（生成更美观的 DMG）

## 目录结构

```
noise-feedback/
├── src/                      # 跨平台 Python 源码 + HTML 网页版
├── windows/                  # Windows 版本（exe + 构建配置）
├── mac/                      # macOS 适配版 + 一键构建脚本
├── android/                  # Android 原生源码 + APK
├── alert.wav                 # 默认提醒音频
└── README.md                 # 本文档
```
