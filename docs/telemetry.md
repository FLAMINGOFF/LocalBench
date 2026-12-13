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
