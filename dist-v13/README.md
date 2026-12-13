# 栖语 V13 自动共享版备份

源码位于本分支根目录，版本为 08749f6。下载后先核对 SHA256SUMS。

- Windows 可将三个 exe 放进仓库的 windows 目录。将 python-runtime.zip 解压到 windows/QiYu_V1，确认 runtime/python.exe 存在。运行 windows/Build-Windows.ps1 生成本机证书并重建程序。使用「栖语共享版.exe」。
- 需要本机安装 Ollama。可在 PowerShell 进入 windows/QiYu_V1，将 $env:OLLAMA_MODELS 设为该目录下 models 文件夹的绝对路径，将 $env:OLLAMA_HOST 设为 127.0.0.1:11442，启动 ollama serve。在另一个终端设置相同的 OLLAMA_HOST 后运行 ollama pull qwen3.5:4b。下载结束后可停止该服务，由栖语启动。
- Android 直接安装 QiYu-V13.apk。已使用新签名，V9 用户需先卸载旧应用，平板本地数据将被删除。首次用电脑上的二维码配对。未签名包只供签名流程使用。
- 私钥、口令、配对凭证、个人设置、历史数据和模型权重未纳入公开备份。更新签名需要另外保管的 V13 密钥。运行时许可见压缩包内 LICENSE.txt。
