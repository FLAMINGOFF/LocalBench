# Local memory checks · 核实本机容量与测量依据

Planning and live monitoring use the same thresholds. The first matching physical memory tier applies. Unknown capacity keeps the workstation settings. The defaults are initial safeguards pending hardware validation. A new plan stores the selected byte values. An existing plan retains its original settings. For a custom classic plan use `--reserve-gib`, `--warning-gib`, `--emergency-gib` and `--swap-growth-gib`.

| Physical RAM 物理内存 (GiB) | Reserve 预留 (GiB) | Warning 预警 (GiB) | Emergency 紧急 (GiB) | Swap growth 交换增量 (GiB) |
| --- | ---: | ---: | ---: | ---: |
| ≤ 16 | 4 | 3 | 2 | 1 |
| ≤ 24 | 6 | 4 | 2 | 2 |
| ≤ 32 | 8 | 6 | 3 | 2 |
| ≤ 48 | 12 | 8 | 4 | 3 |
| ≤ 64 | 16 | 10 | 5 | 4 |
| ≤ 96 | 24 | 14 | 7 | 6 |
| > 96 or unknown / 未知 | 32 | 16 | 8 | 8 |

Read the live baseline and the preflight decision before loading. A 16 GiB Mac reporting 12 GiB available has an 8 GiB budget. Even a small model can remain high risk when workspace or GPU measurements are missing. Only a foreground calibration with spare room can proceed in that case. The measured capacity file for a classic plan must match the device, model, runtime, options and tier. It cannot authorize unsupported configurations. LocalBench checks the reference digest format. The operator must verify the original measurement independently.

The managed MLX and Ollama lab clients accept one text request at a time. They monitor memory throughout loading, inference and shutdown. Managed GGUF checks the sum of all shards before launch. For supported dense attention layouts, the provisional KV estimate includes every concurrent slot. It assumes two bytes per element and retains an unverified status. Unknown layouts require a single slot. The lab cannot automatically promote a configuration with missing evidence above 8,192 tokens per slot.

## 按设备选择保护阈值

上表从上到下取第一个匹配的档位。预检与实时监控共用同一组阈值。小内存主机保留至少 4 GiB，交换增量的预警线更低。容量未知时沿用大内存工作站的保护设置。新计划会保存本次阈值，已保存的计划不会自动更改。常规计划可用 `--reserve-gib`、`--warning-gib`、`--emergency-gib` 和 `--swap-growth-gib` 调整。各档默认值仍需实机验证。

例如，16 GiB 主机基线可用量为 12 GiB 时，整机预算为 8 GiB。即使模型权重较小，缺少工作区或 GPU 实测数据仍标高风险。只有满足安全余量的前台校准才可尝试。

实验模式中的受管 MLX 和 Ollama 客户端一次只接受一条文本请求，加载、推理和释放期间持续监测。受管 GGUF 在启动前核对全部分片大小。支持的常规注意力布局按每元素两字节临时估计所有并发槽的 KV 占用，并保留未核实状态。布局未知时仅允许单并发。证据不全时实验模式不会自行升到每个并发槽超过 8,192 token 的窗口。

每次加载前，LocalBench 重新采集约 5 秒的空闲基线。可用量中位数减预留容量得到本轮预算。基线可用量的极差超过 1 GiB 与物理内存 2% 中的较大值时，基线标记为不稳定。512 GB 档默认预留 32 GiB，所有计算使用整数字节。Metal 建议工作集只提示性能风险。只有明确要求锁定且需求超过已知限制时，才因锁定限制阻止加载。

内存估计有三个阶段。加载阶段累加所选权重、读入缓冲和转换副本。预填充与解码分别累加驻留权重、对应档位的 KV 缓存、工作区和运行时开销。三个阶段取最大值。缺少任何必需分量时保留未知，已知的下界仍可用于阻止超预算的尝试。8K 与 32K 的实测峰值增量可用于外推更高档位的风险，不能凭外推批准加载。

## 从前台校准到补充证据

以下命令使用同一套本地 MLX 模型。请把示例目录改为已有模型的绝对路径。先生成计划，查看每档风险与缺项。

```bash
localbench plan --a /absolute/path/to/mlx --preset studio \
  --contexts 8192,32768 --seed 42 --out initial.json
localbench profile initial.json --out measurements.json
```

仅当有安全余量时，才可在有人值守的情况下使用 `localbench run initial.json --calibrate` 逐档采样。该命令不会自动填充证据表。单个整机采样峰值、模型文件大小或 MLX 分配器峰值都无法拆解出全部工作区，也无法代替 GPU 工作集的实测值。

`profile` 仅为配置和档位均可核实的组合生成模板。必须能确认实际引擎、版本、权重摘要、上下文上限、缓存策略和 KV 布局。无法核实 KV 的 Ollama 模型没有可补录的档位。合成计划不使用本机测量表。

### 填写测量记录

在 `profiles` 下按配置 A 或 B 和上下文长度选择条目。删除未测的整条记录，若某配置没有记录则删除该配置。保留的条目必须完整，不能把较低档数值沿用到较高档。所有容量值都填**整数字节**，应能覆盖计划中最大的实际负载，保留测量波动的余量。

| 字段 | 填写依据 |
| --- | --- |
| `binding` | 保留生成的绑定摘要。它包含配置快照、标签、档位、芯片、系统、物理内存、Metal 建议值、系统锁定限制、工具版本、生成选项和题库。 |
| `source_sha256` | 本机原始测量记录的 SHA-256 摘要，64 位小写十六进制。例如用 `shasum -a 256 measurement.log` 获取。保留记录以便复核。 |
| `resident` | 完整驻留的权重，不得低于所选权重分片字节数。 |
| `read_buffer`、`conversion` | 加载时与权重同时存活的读取缓冲和转换副本。仅在确认没有相应分配时填 0。 |
| `overhead` | 推理期间独立于权重、KV 和工作区的运行时固定开销。 |
| `workspace_prefill`、`workspace_decode` | 对应档位、分块和批量下，预填充与解码各自的临时工作区峰值。 |
| `gpu` | 各阶段 GPU 工作集需求的最大值。 |
| `wired_required`、`wired` | 运行时是否必须锁定及其锁定需求。没有强制锁定时分别为 `false` 和 0。不能在表中提高系统或 MLX 的限制。 |

已知字段不能改写。不接受额外字段、重复键、模型路径、日志原文或凭据。工具只检查摘要格式及配置绑定，无法证明外部测量内容真实可靠。应仅使用本人已核实的本机记录，避免使用来源不明的表格。

### 重新制订计划

```bash
localbench plan --a /absolute/path/to/mlx --preset studio \
  --contexts 8192,32768 --seed 42 --evidence measurements.json --out measured.json
```

再次检查预检结果。只补充已经测量的字段，不改变适配器配置或原始计划。若模板、权重、实际引擎、运行选项、设备或系统限制变化，重新获取匹配的测量依据。运行时仍会重新评估可用量和系统压力。无人值守仅在当前档位为可尝试时加载。

## 监控与验证范围

真实运行期间默认每 200 毫秒采样，macOS 还尝试订阅系统内存压力事件。系统接口不可用时保留未知。合成回放使用 20 秒的虚拟采样间隔，在报告内保留该间隔。每次加载使用独立基线，恢复会话不会拼接时钟。

在仓库根目录运行 `python3 -m scripts.sampling_overhead`，可重复 T08 的 30 对采样开销测量。该离线管道固定等待 10、70、200 毫秒并逐行刷新，配对交替开关采样。用时包含样本入队与 SQLite 持久化，排除进程启动、采样器启动与停止、空闲基线采集。结果包含配对纳秒记录、平台、工具版本与偏差中位数。该测试不改变真实模型的资源保护。目标机仍需验证 macOS 压力事件、模型加载与释放、各档实测峰值和采样开销。
