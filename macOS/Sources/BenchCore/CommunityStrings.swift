// The order of each pair is Japanese, Korean.
let communityStrings: [String: [String]] = [
    "Save and preview": ["保存してプレビュー", "저장 및 미리보기"],
    "Community": ["コミュニティ", "커뮤니티"],
    "Import results": ["結果を読み込む", "결과 가져오기"],
    "Sync from GitHub": ["GitHub から同期", "GitHub에서 동기화"],
    "Read public results from GitHub?": ["GitHub の公開結果を取得しますか？", "GitHub에서 공개 결과를 가져올까요?"],
    "Cancel": ["キャンセル", "취소"],
    "Sync leaderboard": ["ランキングを同期", "순위표 동기화"],
    "Connect to the GitHub API to read public FLAMINGOFF/LocalBench issues. Local results stay on this Mac.": [
        "GitHub API で FLAMINGOFF/LocalBench の公開 Issue を読み取ります。この Mac の結果は送信しません。",
        "GitHub API에서 FLAMINGOFF/LocalBench의 공개 이슈를 읽습니다. 이 Mac의 결과는 전송하지 않습니다."],
    "Imported %ld, skipped %ld": ["%ld 件を読み込み、%ld 件をスキップ", "%ld개 가져옴, %ld개 건너뜀"],
    "Import community results": ["コミュニティ結果を読み込む", "커뮤니티 결과 가져오기"],
    "Choose Ed25519 key…": ["Ed25519 鍵を選択…", "Ed25519 키 선택…"],
    "Choose a private PEM file readable only by you. Signing runs locally.": [
        "自分だけが読み取れる PEM 秘密鍵を選択してください。署名はローカルで行います。",
        "본인만 읽을 수 있는 PEM 개인 키를 선택하세요. 서명은 로컬에서 진행됩니다."],
    "Remove key": ["鍵の選択を解除", "키 선택 해제"],
    "Signing is optional. The public key can link multiple submissions.": [
        "署名は任意です。公開鍵で複数の投稿を関連付けることができます。",
        "서명은 선택 사항입니다. 공개 키로 여러 제출 기록을 연결할 수 있습니다."],
    "Share a local result": ["ローカル結果を共有", "로컬 결과 공유"],
    "Result": ["結果", "결과"],
    "Save and preview…": ["保存してプレビュー…", "저장 및 미리보기…"],
    "Save a JSON file on this Mac, then decide whether to share it with GitHub.": [
        "まずこの Mac に JSON ファイルを保存し、GitHub で共有するかを選びます。",
        "먼저 이 Mac에 JSON 파일을 저장한 후 GitHub에 공유할지 결정하세요."],
    "Select a completed local inference run. Synthetic, imported or incomplete results are ineligible.": [
        "ローカルで完了した推論テストを選択してください。シミュレーション、読み込んだ結果、未完了の結果は対象外です。",
        "로컬에서 완료한 추론 테스트를 선택하세요. 모의 실행, 가져온 결과, 미완료 결과는 제출할 수 없습니다."],
    "Choose a local run": ["ローカル履歴から選択", "로컬 기록 선택"],
    "Inference": ["推論性能", "추론 성능"],
    "No community results yet": ["コミュニティの結果はまだありません", "아직 커뮤니티 결과가 없습니다"],
    "Import a community JSON file or sync the public leaderboard. Opening this page only reads local data.": [
        "コミュニティ JSON を読み込むか、公開ランキングを同期してください。このページを開くとローカルデータだけを読み込みます。",
        "커뮤니티 JSON 파일을 가져오거나 공개 순위표를 동기화하세요. 페이지를 열면 로컬 데이터만 읽습니다."],
    "Self-reported results. A signature authenticates content. Measurements still need review. Legacy, flagged and unmatched entries are unranked.": [
        "自己申告の結果です。署名で内容を確認できますが、測定の検証は別途必要です。旧版、要確認、条件不一致の記録は順位対象外です。",
        "자가 보고 결과입니다. 서명은 내용의 무결성을 확인합니다. 측정값은 별도 검토가 필요합니다. 구버전, 검토 대상 및 조건 불일치 결과는 순위에서 제외합니다."],
    "Reload local leaderboard": ["ローカルランキングを再読込", "로컬 순위표 새로고침"],
    "Comparison group": ["比較グループ", "비교 그룹"],
    "Search model, chip or backend": ["モデル、チップ、バックエンドを検索", "모델, 칩 또는 백엔드 검색"],
    "Model": ["モデル", "모델"],
    "Engine": ["エンジン", "엔진"],
    "Ranked by average generation speed within this group · %ld results · Search preserves ranks": [
        "グループ内の平均生成速度順 · %ld 件 · 検索後も順位を保持",
        "그룹 내 평균 생성 속도순 · 결과 %ld개 · 검색 시 순위 유지"],
    "No matches. Clear search": ["該当なし。検索をクリア", "결과 없음. 검색 지우기"],
    "Unranked": ["順位なし", "순위 없음"],
    "Hardware unverified": ["ハードウェア未確認", "하드웨어 미확인"],
    "TTFT %@ · Total %@": ["初回応答 %@ · 合計 %@", "첫 응답 %@ · 전체 %@"],
    "Issue ↗": ["Issue ↗", "이슈 ↗"],
    "Open public issue in browser": ["公開 Issue をブラウザで開く", "브라우저에서 공개 이슈 열기"],
    "Local": ["ローカル", "로컬"],
    "Review shared data": ["共有内容を確認", "공유 내용 검토"],
    "Saved locally. Nothing has been sent.": ["ローカルに保存済みです。まだ送信していません。", "로컬에 저장했습니다. 아직 전송하지 않았습니다."],
    "Opening this link sends the above data to GitHub and may save it in browser history. Review and submit on GitHub to publish your result and GitHub username.": [
        "リンクを開くと上記のデータが GitHub に送られ、ブラウザの履歴に残る場合があります。GitHub で確認して投稿すると、結果とユーザー名が公開されます。",
        "링크를 열면 위 데이터가 GitHub에 전송되며 브라우저 기록에 남을 수 있습니다. GitHub에서 검토 후 제출하면 결과와 사용자 이름이 공개됩니다."],
    "I have reviewed the information and agree to send it to GitHub.": [
        "内容を確認し、GitHub への送信に同意します。", "내용을 검토했으며 GitHub 전송에 동의합니다."],
    "Unable to open your browser. Check the default browser setting.": [
        "ブラウザを開けません。デフォルトブラウザの設定を確認してください。", "브라우저를 열 수 없습니다. 기본 브라우저 설정을 확인하세요."],
    "Keep local": ["ローカルにのみ保存", "로컬에만 저장"],
    "Open GitHub draft": ["GitHub の下書きを開く", "GitHub 초안 열기"],
    "Could not verify the draft against this result. The local file is still available.": [
        "下書きと結果の一致を確認できません。ローカルファイルは保存済みです。",
        "초안과 결과가 일치하는지 확인할 수 없습니다. 로컬 파일은 보관됩니다."],
    "Close": ["閉じる", "닫기"],
    "Trusted signer": ["信頼済みの署名者", "신뢰하는 서명자"],
    "Signed, untrusted key": ["署名有効、鍵は未承認", "유효한 서명, 신뢰되지 않은 키"],
    "Legacy, display only": ["旧版、表示のみ", "구버전, 표시 전용"],
    "Flagged for review": ["要確認", "검토 필요"],
    "Verification unavailable": ["署名を検証できません", "서명 확인 불가"],
    "Unsigned self-report": ["未署名の自己申告", "서명 없는 자가 보고"],
    "Inconsistent timing": ["計測時間が不整合", "시간 측정 불일치"],
    "Group outlier": ["グループ内の外れ値", "그룹 내 이상치"],
    "Extreme speed": ["極端な速度", "비정상적인 속도"],
    "%ld context · %ld in / %ld out · %ld concurrent · %ld warmups · %ld repeats · seed %ld · v%@": [
        "コンテキスト %ld · 入力 %ld / 出力 %ld · 並列 %ld · ウォームアップ %ld · 反復 %ld · シード %ld · v%@",
        "컨텍스트 %ld · 입력 %ld / 출력 %ld · 동시 요청 %ld · 준비 %ld회 · 반복 %ld회 · 시드 %ld · v%@"],
]
