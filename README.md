# 栖语 QiYu V14.4

## 连接平板

1. 启动 Windows 的「栖语共享版.exe」。首次在左侧点「显示配对二维码」，输入设备名，电脑将开启连接并显示五分钟有效的二维码。
2. 平板连接同一可信 Wi-Fi 或 Windows 默认移动热点。在连接中心点「打开相机 · 扫电脑上的二维码」。聊天页右上角也有「扫码」。发现电脑和授权配对是两步，首次需扫码确认。
3. 以后打开已绑定的共享版会尝试自动启动局域网服务。平板会重试并按证书寻找地址。若电脑切换网络后不通，先关闭再开启电脑的平板连接。只有本人换机时使用「重新扫码 / 换绑」并选「生成换绑二维码」，否则新设备将继承旧身份和历史。不要映射到公网。
4. 安卓 1.14.4 可使用同一 V13 证书覆盖升级，保留本地配对。不同签名不能直接升级。旧版独立桌面程序及 8767 端口不用于共享。

## 空间与设定

电脑端「我的称呼和角色」及移动端「模型设定」分开保存。配对名代表设备，昵称代表自选称呼，二者都不证明人物关系。
在 QiYu_V1/shared-v7 创建 test-space.flag 标记现有 records.sqlite3 为测试空间。测试平板与电脑共享测试发言。正式使用时先关闭测试窗口，运行「栖语共享版.exe --formal」，它使用独立 formal.sqlite3，不继承任何测试身份或资料。需用另一台正式设备重新扫码。两空间不能同时占用同一端口。

## 如何使用记忆

- 普通对话完成后，双方发言可在当前空间中供回答参考。以前未共享的历史不会自动加入。新对话清空窗口，不清空长期记忆。「临时聊 」加空格后输入问题可跳过本次存档与记忆检索。不要输入私钥、口令等敏感信息。
- 电脑点「双人记忆 → 我的记忆 · 管理」，平板打开聊天菜单，查看自己的来源、纠正内容、停用或恢复。停用让内容退出以后自动引用，保留原文。清空本人记录会一并移除对应自动记忆，无法撤回对方已经收到的内容。纠正后建议另开对话。
- 「共同记住 我喜欢草莓」写入置顶。「查看共同记忆」「查看共同记忆 第2页」「忘掉共同记忆 3」查看或移除。每人上限 200 条、每条 1000 字，单次最多参考 12 条置顶，每条最多截取 300 字。清空记录不会删除置顶。
- 「查记忆 我 上周 电影」「查记忆 我 上周 电影 第2页」「查看原文 15」仅限本人。可恢复本人最近 10 轮。窗口保留最多 10 轮、32000 字符，较早内容使用约 850 字的滚动摘录。自动检索按发言主体选近期和相关内容，每人最多 5 条，每条约 300 字。
- 日期、偏好更新和转述采用中文规则，支持常见相对日期与明确表达，不能识别所有复杂句。原文、临时计划、转述不等于已核实事实。语义模型不可用时保留关键词检索。任何回答都可能有误。
- SQLite 明文保存在本机，管理员可读。启动、运行及正常退出时自动备份，每个空间最多保留 7 个日期的快照，位于 shared-v7/backups。清空数据不会抹去以前的备份。

## 本地检索依赖

用 Ollama 下载 qwen3-embedding:0.6b 到与 qwen3.5:4b 相同的 QiYu_V1/models，模型服务分别使用回环地址端口 11449 与 11442（或复用 11439/11441）。Windows x64 Python 需支持 SQLite FTS5 和 load_extension。将 PyPI sqlite-vec 0.1.6 Windows x64 wheel 中的 sqlite_vec/vec0.dll 放到 QiYu_V1/runtime。加载前核对源码 v14_memory.py 中的哈希。索引仅在本机生成。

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
