# 栖语 QiYu

[![Tests](https://github.com/Duixiansheng/qiyu/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Duixiansheng/qiyu/actions/workflows/ci.yml)
[![Source preview v9.0.0-rc.1](https://img.shields.io/badge/Source_preview-v9.0.0--rc.1-A35B32?style=flat-square)](https://github.com/Duixiansheng/qiyu/releases/)
[![MIT](https://img.shields.io/badge/License-MIT-28665C?style=flat-square)](LICENSE)

栖语是一个基于 Ollama 的本地 AI 聊天项目：Windows 运行模型，Android 在同一可信局域网内连接。Windows 客户端为原生 WinForms，Android 使用原生控件，不依赖浏览器。

## 当前版本：V9

**源码预览版** · 仅提供 Windows、Android 源码和构建说明，不包含 EXE、APK、模型或运行时。预览版的自动测试使用模拟客户端与模拟模型。

- Windows 独立桌面窗口；Enter 发送、Shift + Enter 换行，支持流式回复和停止。
- Android 原生聊天、局域网自动发现；共享模式首次用一次性二维码绑定电脑证书和自己的设备身份。
- 共享聊天在电脑 SQLite 中保存。可按人物、日期或中文关键词查用户原话，显示发言者和北京时间。例如 `查记忆 电脑用户 昨天 电影`。
- V9 支持常见自然问法、按北京时间查「上周」「前天」等范围、引用栖语的回复；Android 菜单增加「查共享记忆」。保持与 V8 配对、数据库兼容。
- 每个手机身份可单独设置称呼、角色、语气和温度。设定只用于该身份，不进入共享聊天检索。
- 共享版使用 HTTPS；成员只加入一次，该空间内的新消息对其他已配对成员可查。单独的旧版桌面窗口不写入共享历史。

> 目前面向同一可信 Wi‑Fi。不要开放 Ollama 的端口或把栖语局域网端口映射到公网。上一版未保存的聊天不能恢复。未验证鸿蒙系统；V9 Android 真机端到端尚未确认。

## 源码布局

| 路径 | 内容 |
| --- | --- |
| `windows/Build-Windows.ps1` | Windows 构建及本机证书初始化 |
| `windows/QiYu_V1/src/` | WinForms、Ollama 桥接、配对、个人设定及共享记忆 |
| `android/` | Android Java 源码、清单、资源和构建脚本 |
| `tests/test_shared.py` | 两个模拟客户端、TLS、检索、设备撤销与设定隔离测试 |

### Windows 构建

准备 PowerShell 7、.NET Framework 4.x、Python（带 SQLite FTS5）和 Ollama。Qwen3.5 4B 是当前代码使用的模型；用 Ollama 自行下载模型，不提交权重。优先复用已经运行且能列出该模型的本地 Ollama。

```powershell
ollama pull qwen3.5:4b
$env:QIYU_PYTHON = (Get-Command python.exe).Source
pwsh -File .\windows\Build-Windows.ps1 -SelfTest
```

若未设 `QIYU_PYTHON`，可把 Python 运行时放到 `windows/QiYu_V1/runtime`。构建后打开 `windows/栖语共享版.exe`，点「开启平板连接 → 添加手机」。本机构建脚本会生成属于当前电脑的证书。

### Android 构建

准备 JDK、Android SDK Platform 35、Build Tools 35，以及 [ZXing Core 3.5.3](https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/) 的 JAR，将 JAR 置于 `android/lib/zxing-core-3.5.3.jar`。构建时通过环境变量提供自己生成的 PKCS#12 签名密钥和外置密码文件；密钥别名为 `qiyu`。

```bash
export ANDROID_JAR=/path/to/sdk/platforms/android-35/android.jar
export ANDROID_BT=/path/to/sdk/build-tools/35.0.0
export JAVA_HOME=/path/to/jdk
export QIYU_KEYSTORE=/path/outside/repo/qiyu.p12
export QIYU_PASSWORD_FILE=/path/outside/repo/key-password
bash android/build.sh
```

产物为 `android/build/QiYu.apk`。不同签名的 APK 不能覆盖彼此；不要因测试签名不同而卸载含有配对的正式应用。安装后，从左上角菜单扫码加入共享空间，再进入「模型设定」。

### 测试

每次推送到 main 或提交拉取请求时，GitHub Actions 都会运行下列两组测试。使用 Python 3.13（SQLite 含 FTS5 和 trigram）和 OpenSSL 3，在仓库根目录执行，不需要下载模型。请勿使用 `python -O`，它会跳过脚本中的断言。

- [共享对话](tests/test_shared.py)：两台模拟设备、TLS 配对、设备撤销、个性设定隔离和消息去重。
- [记忆检索](tests/test_recall.py)：自然语言日期、用户与助手发言、旧版数据库迁移。

Windows PowerShell：

```powershell
$env:PYTHONPATH = "$PWD/windows/QiYu_V1/src"
python tests/test_recall.py
python tests/test_shared.py
```

Bash：

```bash
PYTHONPATH="$PWD/windows/QiYu_V1/src" python tests/test_shared.py
PYTHONPATH="$PWD/windows/QiYu_V1/src" python tests/test_recall.py
```

测试会生成临时证书和数据库并启动模拟模型；需要 OpenSSL 命令。Windows `-SelfTest` 则用真实 Ollama 回复和独立临时库验证桌面入口。

## 数据和授权

公开仓库不包含用户聊天、设备凭证、证书私钥、个性设定、模型、运行时及安装包。本仓库原创代码采用 [MIT 许可证](LICENSE)；第三方代码按其自身许可证使用：[Nayuki QR Code generator](windows/QiYu_V1/src/qrcodegen.py) 的 MIT 声明保留在源码中，ZXing 的 Apache 2.0 许可证见 [android/lib/ZXing-LICENSE.txt](android/lib/ZXing-LICENSE.txt)。
