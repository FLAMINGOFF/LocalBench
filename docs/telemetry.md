# Device telemetry · 设备遥测

[English](#english) · [简体中文](#简体中文) · [Lab](lab.md) · [Memory protection](capacity.md)

```sh
localbench telemetry --json
localbench lab --backend mlx --model /absolute/path/to/model \
  --suite performance --repeat 10 --json
```

## English

`telemetry` reads a single host sample. Replace the example directory with an installed model for the second command. Real Lab suites emit a `lab_telemetry` event about once a second, beginning after any configured warm-up. Synthetic runs omit host measurements. The full JSON report keeps observations under each row's `telemetry.samples`. Check `sources`, `limitations`, the elapsed times and each metric's `stats.n` before comparing systems. Missing signals remain `null`. The [200 ms protection monitor](capacity.md) runs independently.

| Signal | Source and interpretation |
| --- | --- |
| CPU and memory | Host-wide psutil CPU activity over a 50 ms sample, memory used equals physical minus available. On macOS, kernel memory pressure is reported separately. |
| GPU | macOS IORegistry accelerator device utilization. Ambiguous multiple devices are left unknown. Power tools may provide GPU active residency instead. |
| Temperature | CPU or GPU die readings in °C from a supported meter. Linux uses available CPU sensors. Check the source to distinguish the hottest reported die from the higher of the two reported averages. |
| Thermal pressure and throttling | macOS `NSProcessInfo.thermalState` gives nominal, fair, serious or critical pressure. A reported CPU or GPU speed limit below 100% in `pmset -g therm` signals a cap. Power policy can also cause a limit. A high temperature by itself cannot establish a cap. |
| Power | Where present, `AppleSmartBattery` system load in mW is converted to W. Other sources can describe the chip or CPU + GPU + ANE. Compare the same power domain. The reading includes background work. |
| Memory bandwidth | Decimal GB/s from the named meter or from the time difference of cumulative DRAM read and write byte counters. Available memory, model size and token rate do not measure traffic. |

### Request phases and long runs

The row's `ttft_s` object gives the sample count, median and nearest-rank P90, P95 and P99 across requests with an observed first text. `latency_s` measures the whole request. The first text can arrive later than the first reasoning token.

For a single active speed-test request, the first streamed response token, including a reported reasoning fragment, separates the prefill and decode windows. They include transport and scheduling overhead. `prefill_power_w` and `decode_power_w` require at least two distinct readings from a consistent source inside the relevant window. Missing or non-streaming boundaries leave these fields unavailable. Compare only matching sensor domains. These are host measurements during request phases, not isolated GPU kernel measurements.

For an idle, exclusive managed GGUF slot, `kv_tokens` is the logical token count the server retained after a successful request. `kv_occupancy_pct` divides this by the live slot capacity. `kv_growth_tokens` subtracts reported prompt tokens where consistent. The final sampled token may not be cached. These metrics do not indicate allocated bytes or physical free memory.

Under `telemetry.trend`, `swap_growth_bytes` measures the peak increase above the first sample. At least five memory samples spanning 30 seconds are needed for a linear slope in bytes per second and a difference between the last and first fifths' medians. This host-wide trend may reflect caches or other apps. It cannot diagnose a leak by itself. Long endurance runs space telemetry readings farther apart to retain about 4096 observations per row. Memory protection continues independently.

### Optional local meters

LocalBench never runs a privilege prompt, installs a meter or contacts a telemetry service. To try the macOS `powermetrics` utility with the **existing** permissions of the CLI process, set `LOCALBENCH_POWERMETRICS=1`. It requests a 100 ms CPU, GPU and thermal sample per tick. Permission checks, OS versions and hardware can leave fields unavailable. This adds overhead. Do not run LocalBench as root to obtain counters.

A meter already installed on the same host can supply a local sensor file. For example, in one terminal run the following with [macmon](https://github.com/vladkens/macmon#json-output). Stop the meter with Control-C after testing.

```sh
umask 077
macmon pipe -i 500 > "$HOME/localbench-meter.jsonl"
```

In the terminal used for the test, run the following first. The environment settings apply to commands in that shell.

```sh
export LOCALBENCH_TELEMETRY_FILE="$HOME/localbench-meter.jsonl"
localbench telemetry --json
```

macmon can supply system or chip power, temperature and GPU activity. For bandwidth, the reader also accepts a fresh [mactop](https://github.com/metaspartan/mactop) headless JSON object or single-element array. Have the meter refresh the file atomically. mactop can estimate bandwidth using rate histograms or DRAM power on some chips. LocalBench flags this source as potentially estimated. Never use it to certify a measured peak.

An independent local logger can instead publish a timestamped JSON object. The following **synthetic format example** is deliberately stale. Supply actual readings and Unix seconds or an ISO 8601 timestamp with an explicit time zone. Omit unavailable fields.

```json
{
  "timestamp": "2026-01-01T00:00:00Z",
  "power_w": 35.2,
  "temperature_c": 52.6,
  "gpu_pct": 71,
  "thermal_state": "nominal",
  "throttled": false,
  "dram_read_bytes": 180000000000,
  "dram_write_bytes": 20000000000,
  "bandwidth_peak_gbps": 400
}
```

- `bandwidth_gbps` can replace the two cumulative byte counters. Deltas require two successive, nondecreasing observations at most three seconds apart. A one-off snapshot cannot calculate a delta. The suffix `gbps` in these field names means **gigabytes per second**.
- `bandwidth_pct` is 100 times GB/s divided by the supplied peak. `LOCALBENCH_BANDWIDTH_PEAK_GBPS` overrides the file's reference. Use a verified value for the exact hardware or omit it. Values above 100% trigger a warning and remain visible.
- Use an absolute regular file path. Symbolic links and named pipes are rejected. The reader uses at most the last 256 KiB, accepts samples at most three seconds old and tolerates one second of forward clock skew. It retains only recognized measurements. Keep the meter file private, as the original output can contain unrelated system details.
- File readings take precedence for power and temperature when present. Use one consistent source and measurement scope per run. The operator is responsible for verifying the external sensor and clock.

### Energy and coverage

The monitor integrates adjacent valid power samples using trapezoids and a monotonic clock. Equal meter timestamps, missing readings and gaps longer than twice the requested interval leave gaps in coverage. For an otherwise complete span the latest reading is held through at most one final partial period. A change of power source suppresses integration. `energy_j` covers only the observed span indicated by `energy_coverage_pct`. `joules_per_token` requires complete coverage, at least two distinct readings and a known positive total of completion tokens. Short tests may have no result. This is energy within the monitored window, including prompt processing and other activity. It does not isolate decoding or subtract idle consumption.

### Power state, startup I/O and peak references

Record matched runs on AC and battery by repeating an identical plan with `--power-source ac` and `--power-source battery`. The default `auto` records available observations. A requested state must be confirmed before loading and remain confirmed across samples. A change or missing reading invalidates the strict comparison. The battery percentage is a charge level. Only a power meter can supply watts.

For `startup`, host disk counters bracket opening the managed backend, including its preflight and model inspection. Read and write byte deltas cover all processes. Read MB/s uses decimal units and the measured load interval. OS page caching, unrelated disk activity or unavailable counters can change or suppress these readings.

For serial dense performance and decode tests, supply `--peak-gbps` in decimal GB/s and `--peak-tflops` for the precision being compared. With decode rate R, approximate weight traffic is `weight bytes × R / 10⁹` GB/s. With a known stored parameter count P, estimated compute is `2 × P × R / 10¹²` TFLOPS. The percentages divide by the supplied peaks. These proxies omit cache traffic, attention, quantization overhead and device scheduling. They can exceed 100% and cannot establish GPU occupancy. MoE, draft and multi-request runs omit the proxies.

### Optional external meter and MoE counters

The same `LOCALBENCH_TELEMETRY_FILE` can contain either or both objects below. Replace the example times with current readings and the actual calibration time. Never send credentials or prompt text. This example describes a sensor schema.

```json
{"timestamp":"2026-12-13T10:00:00Z","external_meter":{"watts":31.2,"gain":1.01,"offset_w":-0.1,"calibrated_at":"2026-11-30T00:00:00Z","uncertainty_pct":1.5,"scope":"wall"},"moe":{"tokens":4,"dispatches":[4,3,1,0]}}
```

- External power uses `watts × gain + offset_w`. Provide calibration metadata from the instrument, including uncertainty and a scope of `wall`, `dc` or `device`. Calibration must date from the last 365 days. The app validates fields, timing and consistency. It cannot independently certify the instrument. Watts from this source stay separate from chip power. Calibration changes suppress aggregate external watts.
- For one router layer, provide the number of tokens in an interval and an array counting assignments to each expert. The report shows assignments per token, busiest expert share and fraction of experts used. Each token can use each expert at most once. These observations belong to the supplied router stream. Ensure it is isolated to the model under test. The architecture’s configured expert fraction is a separate quantity.
- A startup probe samples host memory before opening, while loaded and immediately after verified close. Reclaimed bytes equal loaded use minus post-close use. Residual change equals post-close use minus baseline. Both can be negative due to background activity. The first pressure marker records an OS warning, a critical state or at least 64 MiB of swap growth since the first observed sample. This observation threshold alone cannot establish a leak.
- Use `--power-pair AC_RUN_ID` on a battery run or the reverse. Only matched managed rows count. LocalBench compares device and software, model digests, workload, settings, actual token counts, cache counts and timing sources. Reported differences are `100 × (battery / AC − 1)`. Energy per token also requires the same meter source. No match yields a count of zero.

## 简体中文

`telemetry` 读取一次整机状态。将开头第二条命令的路径替换为已有的本机模型目录。实验室在真实测试的预热结束后约每秒发出一条 `lab_telemetry` 事件，合成演示不记录本机遥测。完整 JSON 报告的每行结果包含 `telemetry.samples`。比较前请核对 `sources`、`limitations`、时间间隔和各项 `stats.n`。读取不到的值保留为 `null`。[200 毫秒资源保护](capacity.md)独立运行。

| 指标 | 来源及解释 |
| --- | --- |
| CPU 与内存 | psutil 采集 50 毫秒内的整机 CPU 活动。已用内存为物理内存减可用量，macOS 内核内存压力单独记录。 |
| GPU | macOS IORegistry 加速器的设备利用率。多设备归属不明时留空。功耗工具也可能提供 GPU 活跃时间占比。 |
| 温度 | 由可用仪表读取 CPU 或 GPU 芯片温度，单位 °C。Linux 尝试读取 CPU 传感器。请区分芯片最高温与两组平均温度的较大值。 |
| 热压力和限速 | macOS 通过 `NSProcessInfo.thermalState` 读出正常、轻度、严重或危急状态。`pmset -g therm` 明确报告 CPU 或 GPU 速度上限低于 100% 时才据此标记限速。电源策略也会影响上限。不能仅凭高温判定降频。 |
| 功耗 | 支持的设备从 `AppleSmartBattery` 读取整机负载，将毫瓦换算成瓦。其他仪表可能给出芯片或 CPU、GPU、ANE 合计功耗。应比较相同口径，读数包含后台活动。 |
| 内存带宽 | 使用仪表提供的十进制 GB/s，或用两次 DRAM 累计读写字节数之差除以时间差。不能用内存余量、模型大小或 token 速度代替流量。 |

### 启用可选的本机仪表

LocalBench 不主动提权、不安装仪表、不连接遥测服务。macOS 上可在运行命令前设置 `LOCALBENCH_POWERMETRICS=1`。程序将以**已有权限**尝试使用 `powermetrics`，每次请求 100 毫秒的 CPU、GPU 与热状态样本。系统版本、硬件和权限都会影响可用字段。这会引入额外开销，请勿用管理员权限运行 LocalBench。

若已安装 [macmon](https://github.com/vladkens/macmon#json-output)，可按本页英文部分的两段命令操作。第一个终端运行 `macmon pipe`，第二个终端设置 `LOCALBENCH_TELEMETRY_FILE` 后启动评测。测完用 Control-C 停止仪表。环境变量仅影响当前终端启动的进程。

macmon 可提供整机或芯片功耗、温度及 GPU 活跃时间。需要带宽时，还可让本机采集程序持续以原子替换方式写入 [mactop](https://github.com/metaspartan/mactop) 的 headless JSON 对象或单元素数组。部分芯片上，mactop 会用速率直方图或 DRAM 功耗估算带宽。报告会注明可能为估计值，不能据此验证实测峰值。

也可以使用上文的 JSON 格式接入独立记录仪。示例数据为**故意过期的合成格式示例**。请填写本机真实读数，时间戳使用 Unix 秒或带时区的 ISO 8601 时间，无法获得的字段直接省略。

- `bandwidth_gbps` 可替代两个累计字节计数。差分需要连续两次读数，计数不得回退，间隔不超过三秒。单次快照无法计算差分。本协议的 `gbps` 字段均表示**每秒十亿字节**。
- `bandwidth_pct` 为当前带宽除以参考峰值再乘 100。`LOCALBENCH_BANDWIDTH_PEAK_GBPS` 优先于文件中的参考值。请使用已核对的对应硬件规格，缺少依据时留空。超过 100% 时保留原值并提示核查。
- 路径须为本地普通文件的绝对路径。拒绝符号链接和命名管道。最多读取文件末尾 256 KiB，拒绝超过三秒的旧记录和超前一秒以上的记录。仅保留指定指标。仪表原始文件可能包含其他系统信息，请妥善保管。
- 文件提供有效功耗或温度时优先采用。请在同一次运行中保持来源和测量范围一致，并自行核实外部仪表和时钟的准确性。

### 能耗与覆盖率

程序按单调时钟对相邻的有效功耗读数做梯形积分。外部时间戳重复、读数缺失或间隔超过采样周期两倍时，该段不计入覆盖率。此前完整覆盖时，最后不足一个周期的尾段按末次功耗估算。功耗来源变化时不合并积分。`energy_j` 只包含 `energy_coverage_pct` 对应时段的能耗。计算 `joules_per_token` 需要完整覆盖、至少两次不同时间的有效功耗读数和已知的正数输出 token 总量。短测可能没有该值。结果包含窗口内的提示处理和后台活动，未扣除空闲功耗，不能单独归因于解码。


### 请求阶段和长时间测试

每行的 `ttft_s` 包含可测首段正文等待的请求数、中位数及按最近秩计算的 P90、P95 和 P99。`latency_s` 统计请求总耗时。首段正文可能晚于首个推理 token。

单请求测速用首个流式回复片段划分预填充和解码阶段，包括后端单独返回的推理片段。阶段耗时包含传输及调度。每阶段至少取得两次同一来源的独立功耗读数，才计算 `prefill_power_w` 或 `decode_power_w`。无流式边界时保留未知。请仅比较相同传感器口径。阶段功耗包含整机其他活动，不能隔离 GPU 算子的功耗。

受管 GGUF 独占单槽空闲后，`kv_tokens` 记录服务实际保留的逻辑 token 数。`kv_occupancy_pct` 以当前槽容量为分母。`kv_growth_tokens` 在计数一致时扣除后端报告的输入数量。末次采样的 token 可能没有写入缓存。以上指标无法确定实际分配字节或物理可用内存。

在 `telemetry.trend` 中，`swap_growth_bytes` 是交换空间相对首个样本的峰值增量。至少五个内存样本且跨度达到 30 秒后，才计算每秒字节数的线性斜率以及末尾和开头各五分之一样本的中位数差值。整机趋势受缓存和其他应用影响，无法单独诊断泄漏。长时间测试会增大遥测间隔，每行保留约 4096 个观测点。独立的内存保护继续运行。

### 供电状态、启动读写与峰值参考

用完全相同的方案分别指定 `--power-source ac` 和 `--power-source battery`，对比接电与电池运行。默认 `auto` 会记录可用观测。指定状态时须在加载前核实，并在所有采样点保持一致。状态变化或缺失时无法严格比较。电量百分比表示剩余电量，功耗瓦数须由仪表提供。

`startup` 在打开受管后端前后读取系统磁盘计数，范围含容量预检和模型检查。读写字节增量包含其他进程的活动。读取速率按十进制 MB 与实际加载时间换算，系统缓存、其他磁盘活动及计数缺失均会影响结果。

在稠密模型的串行性能和解码测试中，可用 `--peak-gbps` 输入十进制内存带宽 GB/s，用 `--peak-tflops` 输入相应精度的理论算力。设解码速率为 R，估计权重流量为 `权重字节数 × R / 10⁹` GB/s。已知存储参数总数 P 时，计算量近似为 `2 × P × R / 10¹²` TFLOPS。各自除以输入峰值得到参考比例。此估算忽略缓存流量、注意力计算、量化开销与调度，可能超过 100%，不能用来判断 GPU 实际占用。混合专家、草稿模型及并行请求不提供这两项估算。

### 外部功率计与 MoE 计数

`LOCALBENCH_TELEMETRY_FILE` 可按英文部分 JSON 示例提供任一个或两个对象。请替换为实际采集和校准时间，切勿输入凭据或提示文本。

- 外部功率采用 `watts × gain + offset_w`。请按仪表的校准数据填入不确定度和测量范围 `wall`、`dc` 或 `device`。校准日期须在最近 365 天内。应用检查字段、时效与一致性，无法独立认证仪表。外部读数与芯片功率分开记录。校准条件变化时不汇总外部瓦数。
- MoE 使用同一路由层、同一时间段的 token 数和每位专家接收的派发次数。每个 token 对单个专家至多计一次。报告显示每 token 派发次数、最繁忙专家占比与专家覆盖率。请确保数据流仅属于受测模型。模型结构中的配置专家占比另行展示。
- 启动测试分别在打开前、载入时和确认关闭后立即采样系统内存。回收量等于载入时用量减去关闭后用量，净变化等于关闭后用量减去初始值。后台活动可能使两项均为负数。首次系统警告、危急状态或相对首个样本增长至少 64 MiB 的交换量会触发压力标记。该阈值用于观测，不能证明内存泄漏。
- 电池运行时用 `--power-pair AC_RUN_ID` 指定接电对照，也可反向选择。仅比较匹配的受管模型结果，核对设备、软件、模型摘要、负载、配置、实际 token 数、缓存计数和计时来源。差异统一按 `100 × (电池 / 接电 − 1)` 计算。每 token 能耗另需使用同一仪表来源。无符合条件的行时显示匹配数为零。
