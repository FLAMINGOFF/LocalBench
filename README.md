# LocalBench

在 Apple Silicon 上对比本地 MLX-LM 和 Ollama 模型。先预检可用内存，再跑同题测试。报告分别给出等待时间、正确率、长文检索、稳定性和单位时间完成量。

[设计文档](LocalBench_Design_v0.2_zh-CN.md) · [SwiftUI 客户端](macOS/README.md) · [容量预检](docs/capacity.md) · [验收记录](docs/validation.md) · [离线双列报告](examples/studio.html)

**当前为 0.2.0 开发版。** 仓库内的演示数据来自虚拟时钟。M5 Ultra 512 GB 的承载能力、实机速度及安全阈值仍需目标机验收。程序不会自动下载模型、拉取 Docker 镜像或修改系统限制。

## 先跑一次完整演示

需要 Python 3.11 或更新版本。macOS 和 Linux 均可回放。下列命令在仓库根目录执行，安装时仅需 Python 包依赖。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
localbench doctor
localbench plan --a demo:a --b demo:b --preset studio --python \
  --mode quantization --seed 42 --out plan.json
localbench run plan.json
run_id=$(localbench history --json | python -c 'import json,sys; print(json.load(sys.stdin)[0]["run"])')
localbench report "$run_id" --formats html,json --out reports
```

打开 `reports/` 内的 HTML 即可展开查看每题证据。演示中的 Python 题回放既定判定，不启动 Docker。两套配置各做 73 次固定请求，再各跑 30 分钟虚拟持续测试。示例中的 A 答对 44/45，B 答对 30/30，二者均稳定，窗口内分别完成 45 和 30 次。可用 `python -m scripts.replay --check` 核对仓库内的示例。

在有 Swift 5.9 及以上工具链的 macOS 13+ 上，可从已激活的虚拟环境执行 `swift run --package-path macOS LocalBench`。也可用 `./macOS/build-app.sh` 构建本机应用。客户端通过同一 CLI 获取预检结果、进度和报告。

## 使用真实模型

- **MLX-LM** 在 Apple Silicon 上安装可选依赖 `python -m pip install '.[mlx]'`。用已有模型的绝对目录，目录内需有配置、分词器和完整 safetensors 分片。程序逐个校验选中分片，超大模型的摘要计算可能耗时较长。可用 `LOCALBENCH_MLX_PATH` 指定额外搜索目录，多个路径以冒号分隔。
- **Ollama** 需要本机已有 `ollama` 程序和本地模型。先核实启动日志和 `/api/status` 的离线状态，再访问本轮独立的回环服务。使用默认模型目录或 `OLLAMA_MODELS`。不连接共享实例，不接受云标签、代理或外部地址。缺乏模板分词和完整输入证据时，检索保持未验证，不能据此升档。
- 所有实测串行执行。规划时可能启动仅查询元数据的本地 Ollama 服务，只有运行命令会发起推理。MLX 使用受管离线子进程，拒绝仓库自定义代码。

```sh
localbench models list
# 将下面的标签和目录替换为本机实际存在的模型
localbench plan --a local-4bit --b /absolute/path/to/mlx --preset standard \
  --max-ttft 1 --min-zh 18 --out compare.json
localbench run compare.json --calibrate
```

先复核每个档位的风险和缺项。默认使用目标机策略，预留 32 GiB，预警线为 16 GiB，紧急线为 8 GiB。可在计划中显式指定 `--reserve-gib`、`--warning-gib`、`--emergency-gib` 和 `--swap-growth-gib`。默认策略可能阻止在小内存设备上运行。**容量预检不能保证安全**，不要为了通过预检而虚填容量。

已知超预算、缺失组件或架构不兼容时不加载。证据不足时默认暂停。`--calibrate` 表示前台有人值守，仍须符合校准条件并逐档复核。若需要无人值守，先阅读[实测容量证据和风险规则](docs/capacity.md)。工具不会用一次峰值自动补齐工作集或锁定需求。

## 选择计划

| 预设 | 每套配置的默认内容 | 适合判断 |
| --- | --- | --- |
| `quick` | 首跑、预热、5 道短题 | 兼容性和交互速度 |
| `standard` | quick 加 20 道中文题 | 同题正确率和判定差异 |
| `studio` | standard 加 8K、32K、64K、128K 各 9 道检索题，32K 通过后持续 30 分钟 | 输入完整性、检索和稳定性 |

```sh
localbench plan --a /absolute/path/to/4bit --b /absolute/path/to/8bit \
  --preset studio --contexts 8192,32768 --soak-at 32768 --same-document \
  --mode quantization --seed 42 --out studio.json
```

- 把 K 按 1024 计算。检索题按各自分词器填满扣除 256 个输出 token 后的 98% 至 100%。`--same-document` 另外每档生成三份完全相同的文本，只有两侧均完整接收且摘要一致时才配对计时。
- `--soak-at 0` 关闭持续测试。省略 32K 档且未指定其他目标时，持续测试也关闭。可用 `--soak-seconds` 指定其他时长。缩短时长可能导致稳定性证据不足。
- 默认 `--mode experience`。量化对照 `quantization` 和运行时对照 `runtime` 会核验可归因条件。资料不全时报告列明降级原因。单模型只判断目标。
- `--review` 使用 ABBA 顺序，每轮短题重复三次。质量题只取首答。`--sampling recommended` 为独立采样计划，质量题各做三个固定种子。默认温度 0.7、top-p 0.9、top-k 40，可按模型卡用 `--temperature`、`--top-p`、`--top-k` 覆盖。固定档为贪心解码。两档均尝试关闭思考。
- 初次计划提供工作量、条件算例和共同限时。后续从同设备、相同配置的已完成记录估时，外推会标明。每档限时生成后即锁定。

### 可选 Python 判题

加 `--python --image 'python@sha256:…' --min-python 9` 启用内置 10 题。请使用已安装且可信的 Linux Python 镜像完整摘要或 `sha256:…` 镜像 ID。模型全部释放后才检查本地 Docker 上下文和资源限制。候选函数在独立、非 root、断网、只读、无宿主挂载的容器内运行。每题 1 核、256 MiB、无额外交换、32 个进程、5 秒、64 KiB 输出。容器仍有风险。设施不满足条件时标为未完成，绝不在宿主 Python 中执行候选代码。

### 夜间运行、恢复与复测

```sh
localbench schedule studio.json --zone Australia/Melbourne \
  --start 2026-12-15T22:00 --end 2026-12-16T07:00
localbench history
localbench resume "$run_id"
localbench repeat "$run_id"
localbench repeat "$run_id" --seed 73
```

日期按需要替换。手动运行和排程二选一。排程进程需要保持运行，电脑需要清醒。重复时刻可带明确 UTC 偏移，未指定时采用第一次出现的时刻。到点停止派题，在途请求最多宽限 60 秒且不超过原截止。相同计划和绝对起止时间只登记一次。

运行中按 Ctrl-C 暂停，SIGTERM 停止。恢复前检查资源归属和配置变化。已提交题不重复计分，崩溃时已派发但未提交的质量题保留缺口，短测和持续测试另开整轮。模型、引擎、题库或设备变化会暂停并要求复核关联记录。复测始终新建记录。

### 历史与隐私

SQLite 位于 `~/.localbench/history.sqlite3`，可用 `LOCALBENCH_HOME` 更换目录。请保护本机数据库和计划文件，它们包含本地模型路径和运行信息。默认不存提示词、回答原文或候选源码。需回看时用 `plan --retain-raw` 主动保留回答，再用 `report --include-raw` 单独导出。原文导出使用不同文件名。HTML 无脚本、无外部资源，可断网打开。

所有子命令可在末尾加 `--json`。运行命令输出逐行刷新的 v2 事件。详见[协议与验收](docs/validation.md)。退出码 0 表示命令成功，2 包括计划暂停、被阻止或未完成。模型答错不等于进程失败。

## Contributors

[FLAMINGOFF](https://github.com/FLAMINGOFF)
