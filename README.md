# NoiseFeedback — 噪音自动反馈系统 v3.0

检测楼上/周围噪音，自动播放提醒音频，录音保留证据。

## 项目结构

```
noise-feedback/
├── src/                  # 跨平台 Python 源码 + HTML 网页版
├── windows/              # Windows 打包配置 (NoiseFeedback.spec)
├── mac/                  # macOS 适配源码 + 一键构建脚本 → .app → .dmg
├── android/              # Android 原生应用源码 + APK
├── alert.wav             # 默认提醒音频
└── records/              # 录音存储目录
```

## 平台版本

| 平台 | 运行方式 | 位置 |
|---|---|---|
| **Windows** | `dist/NoiseFeedback/NoiseFeedback.exe`（已打包） | /windows |
| **macOS** | 用 `build_macos.sh` 构建 .app → .dmg | /mac |
| **Android** | 直接安装 `NoiseFeedback.apk` | /android |
| **Web** | 用浏览器打开 `noise_feedback.html` | /src |
| **Python 源码** | `python3 src/noise_feedback_app.py` | /src |

## macOS 构建（在 Mac 上运行）

```bash
cd mac
chmod +x build_macos.sh create_dmg.sh
./build_macos.sh      # 编译 .app
./create_dmg.sh       # 打包 .dmg
```

## 构建依赖

- **Python 版本**: sounddevice, numpy, scipy, PyInstaller
- **Android 版本**: Android Studio, Gradle 8.9
- **Web 版本**: 无依赖，纯 HTML/JS
