# LocalBench for macOS

SwiftUI 单窗口客户端，支持 macOS 13 及以上系统和 Swift 5.9 以上工具链。先在仓库根目录安装 Python 命令行。使用 MLX-LM 时按主文档安装可选依赖。客户端通过 `Process` 调用本机程序，读取 JSON 和逐行事件，不直接访问 SQLite 或计算分数。

## 从仓库根目录启动

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
swift run --package-path macOS LocalBench
```

也可运行 `./macOS/build-app.sh` 生成仅供本机使用的临时签名应用 `macOS/.build/LocalBench.app`。通过 Finder 启动时，若未识别到命令行，使用侧栏底部「命令行路径」选择已安装的 `localbench`，可用 ⌘⇧G 输入虚拟环境内的完整路径。只选择自己信任的程序。

## 使用

1. 点「载入合成示例」查看 A/B 工作流，或选择已安装的 Ollama 标签、MLX-LM 本地目录。合成结果不代表设备性能。
2. 生成预检清单后展开各档原因。修改配置将使当前预检失效，需重新预检。高风险只在允许前台校准时开放，夜间排程仅用于全部可尝试的计划。
3. 运行期间保持应用打开、设备清醒。暂停发送 SIGINT，停止发送 SIGTERM。退出应用时先等待编排器处理暂停。
4. 在历史中查看同题证据、查看离线 HTML、导出 HTML 与 JSON 或新建关联复测。UI 始终使用脱敏导出。主动保留的回答原文需通过命令行另外选择导出。

计划和本地报告位于 `~/Library/Application Support/LocalBench/`。运行历史沿用命令行的 `LOCALBENCH_HOME`，默认 `~/.localbench`。从 Finder 启动时不会自动继承终端中临时设置的环境变量。

## 测试

```sh
swift test --package-path macOS
LOCALBENCH_CLI="$(command -v localbench)" LOCALBENCH_HOME="$(mktemp -d)" swift test --package-path macOS
```

第二条启用 CLI 集成测试，以合成数据检查请求总数、报告分母、事件与同题配对。实机验收需另外运行本地模型。
