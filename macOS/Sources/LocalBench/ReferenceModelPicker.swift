import AppKit
import BenchCore
import SwiftUI

@MainActor
struct ReferenceModelPicker: View {
    @EnvironmentObject private var app: Workspace
    @Binding var model: StandardModel?
    @Binding var useReference: Bool
    @State private var consent = false
    @State private var downloading = false

    private var title: String {
        quickText("固定参考模型", "Fixed reference model", "固定参照モデル", "고정 참조 모델")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            Toggle(title + " · Qwen2.5 0.5B Q4_K_M", isOn: $useReference)
                .disabled(app.busy)
                .onChange(of: useReference) { value in
                    if value && model == nil { inspect([]) }
                }
            if useReference {
                Text(quickText("用同一份 GGUF 和文本工具协议比较不同设备。可选择本地文件，或确认后下载。运行前校验 SHA-256。",
                               "Compare devices using the same GGUF and portable tools. Choose a local file or confirm a download. SHA-256 is checked before loading.",
                               "同一の GGUF とテキストツールで比較します。ローカルファイルまたは確認後のダウンロードを選び、SHA-256 を検証します。",
                               "동일한 GGUF 및 텍스트 도구로 기기를 비교합니다. 로컬 파일을 선택하거나 다운로드를 승인하세요. 로드 전에 SHA-256을 확인합니다."))
                    .font(.caption).foregroundStyle(.secondary)
                HStack {
                    Button(quickText("选择本地 GGUF", "Choose local GGUF", "GGUF を選択", "로컬 GGUF 선택")) {
                        let picker = NSOpenPanel()
                        picker.allowsMultipleSelection = false
                        if picker.runModal() == .OK, let file = picker.url { inspect(["--path", file.path]) }
                    }.disabled(app.busy)
                    if model?.verified == true {
                        Label(tr("已验证", "Verified"), systemImage: "checkmark.shield.fill").foregroundStyle(.teal)
                    } else if downloading {
                        ProgressView().controlSize(.small)
                        Button(tr("取消", "Cancel")) { app.signal(stop: true) }
                    } else if let model {
                        Button(quickText("下载", "Download", "ダウンロード", "다운로드") + " · " +
                               ByteCountFormatter.string(fromByteCount: model.bytes, countStyle: .file)) {
                            consent = true
                        }.disabled(app.busy)
                        if model.installed {
                            Text(quickText("文件校验失败", "File mismatch", "ファイルが不一致です", "파일 불일치"))
                                .foregroundStyle(.orange)
                        }
                    }
                }
                if let model {
                    Text(model.path).font(.caption.monospaced()).lineLimit(1)
                        .truncationMode(.middle).textSelection(.enabled)
                }
            }
        }
        .alert(title, isPresented: $consent) {
            Button(tr("取消", "Cancel"), role: .cancel) {}
            Button(quickText("下载并校验", "Download and verify", "ダウンロードして検証", "다운로드 및 확인")) {
                inspect(["--download"])
            }
        } message: {
            Text(quickText("将从 Hugging Face 下载 Qwen 官方模型（约 491 MB，Apache 2.0）。不会上传评测或本机数据。",
                           "Download the official Qwen model from Hugging Face (about 491 MB, Apache 2.0). No reports or device data are uploaded.",
                           "Hugging Face から Qwen 公式モデル（約 491 MB、Apache 2.0）を取得します。結果や端末情報は送信しません。",
                           "Hugging Face에서 공식 Qwen 모델(약 491 MB, Apache 2.0)을 다운로드합니다. 평가 및 기기 정보는 업로드하지 않습니다."))
        }
    }

    private func inspect(_ options: [String]) {
        app.perform {
            downloading = options.contains("--download")
            defer { downloading = false }
            model = nil
            model = try await app.cli.query(StandardModel.self, at: app.executable, args: ["standard-model"] + options)
        }
    }
}
