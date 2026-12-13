import BenchCore
import SwiftUI

@MainActor
struct LabRoundProgress: View {
    let live: LabProgress

    private func finishTime(_ seconds: Double) -> String {
        let date = live.started.addingTimeInterval(seconds)
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: UserDefaults.standard.string(forKey: "appLanguage") ?? "zh")
        formatter.timeStyle = .short
        formatter.dateStyle = Calendar.current.isDate(date, inSameDayAs: live.started) ? .none : .short
        return quickText("预计完成 ", "Estimated finish ", "完了予定 ", "예상 완료 ") + formatter.string(from: date)
    }

    private var details: String {
        var fields = [String]()
        if let round = live.round { fields.append(tr("第 \(round) 轮", "Round \(round)")) }
        if let index = live.caseIndex {
            let count = live.caseTotal.map { " / \($0)" } ?? ""
            fields.append(tr("题目 ", "Case ") + String(index) + count)
        }
        if let id = live.caseId { fields.append(id) }
        if let requests = live.requests { fields.append(tr("\(requests) 次请求", "\(requests) requests")) }
        if let elapsed = live.elapsed, let target = live.targetDuration {
            fields.append(duration(elapsed) + " / " + duration(target))
        }
        return fields.joined(separator: " · ")
    }

    var body: some View {
        if !details.isEmpty || live.predictedSeconds != nil {
            HStack {
                Text(verbatim: details).lineLimit(1).truncationMode(.middle).textSelection(.enabled)
                Spacer()
                if let estimate = live.predictedSeconds {
                    VStack(alignment: .trailing, spacing: 3) {
                        Text(tr("预计总耗时 ", "Estimated total ") + duration(estimate))
                        Text(finishTime(estimate))
                    }.foregroundStyle(.secondary)
                }
            }.font(.callout).monospacedDigit()
        }
        if let fraction = live.fraction {
            ProgressView(value: fraction).tint(.indigo).controlSize(.small)
                .accessibilityLabel(tr("轮内进度", "Round progress"))
        }
    }
}

@MainActor
struct LabRetryPanel: View {
    @EnvironmentObject private var app: Workspace
    let report: LabReport
    @State private var selected: Set<Int> = []

    private var unfinished: [Int] {
        report.rows.indices.filter { i in
            let row = report.rows[i]
            return row.status != "complete"
        }
    }

    var body: some View {
        let rows = unfinished
        if !rows.isEmpty {
            DisclosureGroup(tr("指定重试项", "Retry selected rows")) {
                VStack(alignment: .leading, spacing: 10) {
                    Text(tr("所选结果行将从头重测。", "Selected rows start again from the beginning."))
                        .font(.caption).foregroundStyle(.secondary)
                    ForEach(rows, id: \.self) { index in
                        let row = report.rows[index]
                        Toggle(isOn: binding(index)) {
                            Text(row.model + " · " + labTitle(row.suite)).lineLimit(2)
                        }
                    }
                    HStack {
                        Button(tr("全选未完成项", "Select unfinished")) { selected = Set(rows) }
                        Spacer()
                        Button(tr("重试所选项", "Retry selected")) {
                            app.retryRows(selected)
                        }.disabled(selected.isEmpty)
                    }
                }.padding(.top, 8)
            }
        }
    }

    private func binding(_ row: Int) -> Binding<Bool> {
        Binding(get: { selected.contains(row) }, set: { enabled in
            if enabled { selected.insert(row) } else { selected.remove(row) }
        })
    }
}
