# 栖语 QiYu V13.1 · 普通聊天自动共享版

一台 Windows 电脑运行 Ollama，一个 Android 身份用可信 Wi-Fi 连接。使用「栖语共享版.exe」，不要打开旧版独立窗口。先开启平板连接，再添加手机。首次扫描二维码，换机用「管理设备 / 换绑」。只有同一人换设备时才换绑，因为旧身份的数据会保留。不要把服务暴露到公网。

## 两个人怎么用

- 电脑点「我的称呼和角色」，手机点菜单中的「模型设定」。分别设置称呼、角色、温度。两人的聊天上下文和设置分开。
- 两个聊天窗口独立。新版普通对话完成后，双方的发言会自动用于后续回答，无需发命令。例如手机说「我最喜欢的水果是草莓」，电脑新开对话问「她喜欢哪种水果？」。对方可能从回答中了解你说过的话。新建对话不会关闭记忆。
- 每人最近 400 条发言中，取最新 2 条和最多 3 条关键词匹配的旧发言，每条最多摘取约 300 字。只自动引用用户发言，模型回复、原文列表和个人设置不跨端同步。可能遗漏或误解，重要内容可用「共同记住」置顶。旧版历史不会自动加入。
- 「查看共同记忆」查看双方可参考发言数量和置顶条目，「忘掉共同记忆 3」删除自己写的第 3 号。每人可置顶 8 条，每条 120 字。清空自己的聊天记录会移除本人的自动记忆来源，不会清除置顶或对方已收到的回答。
- 个人记录可用「查记忆 我 上周 电影」「查记忆 我 上周 电影 第2页」「查看原文 15」。双人记忆菜单可恢复本人最近 10 轮已完成的对话，跨新对话合并。清空本人的记录不会清除共同记忆。新对话只重置当前窗口。
- 最近最多 10 轮按总长 32000 字符滑动，单条提问 2500 字符，回复上限 24000。模型实际可用长度受分词、显存和生成配置影响。忙时等待最长 75 秒，网络断线若服务端已完成写入，原输入直接重试可复用该次回复。
- 聊天保存在电脑本地 SQLite，问「我是谁」优先使用个人昵称，配对名只标识设备。首次配对应扫描共享版二维码，旧版查找入口在旧版连接下。应用按身份限制查询。电脑管理员能读取数据库。不要存放密码等敏感信息。V13 独立目录不导入旧版历史，旧版保持原样。Android V13 更换签名，须卸载旧签名版再安装，这会删除设备上的配对和本地应用数据，连接独立的 V13 电脑端需重新扫码。先退出 V9 电脑端以释放端口。
- Android V13 连接共享空间时要求同版 V13 自动共享服务。旧单机模式没有双人功能。实际回答可能出错，重要事项请核对原文。

## 源码布局

| 路径 | 内容 |
| --- | --- |
| `windows/Build-Windows.ps1` | Windows 构建及本机证书初始化 |
| `windows/QiYu_V1/src/` | WinForms、Ollama 桥接、配对、个人设定及共享记忆 |
| `android/` | Android Java 源码、清单、资源和构建脚本 |
| `tests/test_shared.py` | 电脑和手机模拟客户端、TLS、检索、设备撤销与设定隔离测试 |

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

产物为 `android/build/QiYu.apk`。首次迁移前请确认已保留需要的数据。后续更新请沿用 V13 的密钥。安装后，从左上角菜单扫码加入共享空间，再进入「模型设定」。

### 测试

```bash
PYTHONPATH="$PWD/windows/QiYu_V1/src" python tests/test_shared.py
PYTHONPATH="$PWD/windows/QiYu_V1/src" python tests/test_recall.py
```

测试会生成临时证书和数据库并启动模拟模型；需要 OpenSSL 命令。Windows `-SelfTest` 则用真实 Ollama 回复和独立临时库验证桌面入口。

## 数据和授权

公开仓库不包含用户聊天、设备凭证、证书私钥、个性设定、模型、运行时及安装包。仓库暂未声明原创代码的开源许可证；第三方代码按其自身许可证使用：Nayuki QR Code generator 的 MIT 声明保留在源码中，ZXing 的 Apache 2.0 许可证见 `android/lib/ZXing-LICENSE.txt`。
