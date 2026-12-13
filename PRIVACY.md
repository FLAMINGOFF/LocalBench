# Privacy · 隐私

## English

- **Data on this Mac.** By default `~/.localbench` holds measurements, plans, paths, identifiers and checkpoints. The data directory can be changed with `LOCALBENCH_HOME`. Settings and presets may be stored separately by macOS. Local model discovery reads file metadata and can query loopback services.
- **Answer retention.** Enable `lab --retain-cases` or `plan --retain-raw` only for data you can keep. Private answer files, annotations, workload imports, patch exports, previews and logs can contain personal data or code. Automated masking is incomplete. [Backups](docs/transfer.md) include any retained text and are unencrypted.
- **Inference.** Selected models and judges receive the relevant prompts, media, replies or references. A service listening on this Mac can log or forward them. Check its policies. Only process authorized documents, trusted models and inputs.
- **Network.** Release checks, downloads, community synchronization and links to GitHub or the public site contact those hosts. They may receive your IP address, request metadata and any text put into a URL. Disable automatic update checks in settings to avoid scheduled release lookups. Core offline tests use local files or services.
- **Sharing and deletion.** Benchmark results are not automatically posted. Review exports before sharing. Opening a prefilled submission can transmit its contents. A published issue may be cached and appear in public snapshots and Git history even after removal. Delete unwanted runs and separately remove any copies, exports and backups. Never publish a backup.

## 简体中文

- **本机数据**　`~/.localbench` 默认保存测量数据、计划、路径、标识及恢复记录。可用 `LOCALBENCH_HOME` 更改位置。macOS 还可能单独保存设置和预设。发现模型时会读取文件元数据，也可能查询本机服务。
- **原文留存**　仅对允许保存的数据启用 `lab --retain-cases` 或 `plan --retain-raw`。答卷、批注、自备题库、补丁、预览和日志可能包含个人信息或源代码。自动遮盖可能遗漏内容。[备份](docs/transfer.md#简体中文)包含已留存的原文，未加密。
- **推理服务**　所选模型与评委将接收对应的提示、媒体、回答或参考答案。本机服务也可能记录或转发请求。使用前请核对服务策略，以及模型、文档和输入的授权。
- **网络访问**　检查与下载更新、同步榜单或打开 GitHub 和公开网站时，对方可能收到 IP、请求信息和网址内的文本。可在设置中关闭自动检查更新。核心离线测试使用本地文件或服务。
- **分享与删除**　成绩不会自动投稿。打开预填链接可能发送其中内容。发布的议题即使删除，也可能保留在缓存、公开快照和 Git 历史中。分享前检查导出文件。删除本地运行后，请单独清理副本、导出物及备份。请勿公开备份。
