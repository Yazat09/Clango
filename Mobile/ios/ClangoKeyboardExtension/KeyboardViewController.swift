import UIKit
import AVFoundation
import Speech

/// Native iOS System Keyboard (UIInputViewController) with clean high-res keys + one-tap Voice Dictation bar
/// for freeform typing in WhatsApp, Safari, Messages, Mail, Notes, and every iOS app.
final class KeyboardViewController: UIInputViewController {
    private var shifted = false
    private var numericMode = false
    private var listening = false

    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-IN")) ?? SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
    private let audioEngine = AVAudioEngine()
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var recTask: SFSpeechRecognitionTask?
    private var latestRaw = ""

    private let micButton = UIButton(type: .system)
    private let statusLabel = UILabel()
    private let rowsStack = UIStackView()

    private let alphaRows = [
        ["q","w","e","r","t","y","u","i","o","p"],
        ["a","s","d","f","g","h","j","k","l"],
        ["SHIFT","z","x","c","v","b","n","m","DEL"],
        ["?123","GLOBE",",","SPACE",".","RETURN"]
    ]
    private let numRows = [
        ["1","2","3","4","5","6","7","8","9","0"],
        ["@","#","$","_","&","-","+","(",")","/"],
        ["ABC","*","\"","'",":",";","!","?","DEL"],
        ["ABC","GLOBE",",","SPACE",".","RETURN"]
    ]

    override func viewDidLoad() {
        super.viewDidLoad()
        ClangoNameEngine.shared.ensureLoaded()
        buildUI()
    }

    private func buildUI() {
        view.backgroundColor = UIColor(red: 0.055, green: 0.063, blue: 0.071, alpha: 1.0)
        let root = UIStackView()
        root.axis = .vertical
        root.spacing = 6
        root.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(root)

        NSLayoutConstraint.activate([
            root.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 6),
            root.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -6),
            root.topAnchor.constraint(equalTo: view.topAnchor, constant: 8),
            root.bottomAnchor.constraint(equalTo: view.bottomAnchor, constant: -8),
            view.heightAnchor.constraint(greaterThanOrEqualToConstant: 292)
        ])

        // Top Voice Bar
        let top = UIStackView()
        top.axis = .horizontal
        top.spacing = 8
        top.alignment = .center
        top.heightAnchor.constraint(equalToConstant: 40).isActive = true

        micButton.setTitle("🎙 Tap to Dictate (Clango X)", for: .normal)
        micButton.setTitleColor(.white, for: .normal)
        micButton.titleLabel?.font = .systemFont(ofSize: 13.5, weight: .bold)
        micButton.backgroundColor = UIColor(red: 0.063, green: 0.725, blue: 0.506, alpha: 1.0)
        micButton.layer.cornerRadius = 12
        micButton.addTarget(self, action: #selector(toggleDictation), for: .touchUpInside)

        statusLabel.text = "Ready"
        statusLabel.textColor = UIColor(red: 0.58, green: 0.63, blue: 0.67, alpha: 1.0)
        statusLabel.font = .systemFont(ofSize: 11.5, weight: .semibold)
        statusLabel.textAlignment = .right
        statusLabel.setContentHuggingPriority(.required, for: .horizontal)

        top.addArrangedSubview(micButton)
        top.addArrangedSubview(statusLabel)
        root.addArrangedSubview(top)

        rowsStack.axis = .vertical
        rowsStack.spacing = 6
        rowsStack.distribution = .fillEqually
        root.addArrangedSubview(rowsStack)

        rebuildKeys()
    }

    private func rebuildKeys() {
        rowsStack.arrangedSubviews.forEach { rowsStack.removeArrangedSubview($0); $0.removeFromSuperview() }
        let rows = numericMode ? numRows : alphaRows
        for rKeys in rows {
            let row = UIStackView()
            row.axis = .horizontal
            row.spacing = 5
            row.distribution = .fill
            for raw in rKeys {
                let btn = UIButton(type: .system)
                let label: String
                switch raw {
                case "SHIFT": label = shifted ? "⇧ ON" : "⇧"
                case "DEL": label = "⌫"
                case "GLOBE": label = "🌐"
                case "SPACE": label = "space"
                case "RETURN": label = "↵"
                default: label = (!numericMode && shifted && raw.count == 1) ? raw.uppercased() : raw
                }
                btn.setTitle(label, for: .normal)
                btn.setTitleColor(.white, for: .normal)
                btn.titleLabel?.font = .systemFont(ofSize: raw.count > 2 ? 12 : 16, weight: .semibold)
                btn.backgroundColor = raw == "RETURN"
                    ? UIColor(red: 0.012, green: 0.31, blue: 0.275, alpha: 1.0)
                    : UIColor(red: 0.11, green: 0.125, blue: 0.141, alpha: 1.0)
                btn.layer.cornerRadius = 9
                btn.accessibilityIdentifier = raw
                if raw == "GLOBE" {
                    btn.addTarget(self, action: #selector(handleInputModeList(from:with:)), for: .allTouchEvents)
                } else {
                    btn.addTarget(self, action: #selector(onKeyTap(_:)), for: .touchUpInside)
                }
                if raw == "SPACE" {
                    btn.widthAnchor.constraint(greaterThanOrEqualToConstant: 118).isActive = true
                } else if ["SHIFT","DEL","RETURN","?123","ABC"].contains(raw) {
                    btn.widthAnchor.constraint(greaterThanOrEqualToConstant: 44).isActive = true
                }
                row.addArrangedSubview(btn)
            }
            rowsStack.addArrangedSubview(row)
        }
    }

    @objc private func onKeyTap(_ sender: UIButton) {
        let key = sender.accessibilityIdentifier ?? ""
        switch key {
        case "SHIFT":
            shifted.toggle()
            rebuildKeys()
        case "?123":
            numericMode = true
            rebuildKeys()
        case "ABC":
            numericMode = false
            rebuildKeys()
        case "DEL":
            textDocumentProxy.deleteBackward()
        case "SPACE":
            textDocumentProxy.insertText(" ")
        case "RETURN":
            textDocumentProxy.insertText("\n")
        default:
            let ch = (!numericMode && shifted && key.count == 1) ? key.uppercased() : key
            textDocumentProxy.insertText(ch)
            if shifted { shifted = false; rebuildKeys() }
        }
    }

    @objc private func toggleDictation() {
        if listening {
            stopAudio()
            return
        }
        guard hasFullAccess else {
            statusLabel.text = "Enable Full Access"
            return
        }
        SFSpeechRecognizer.requestAuthorization { auth in
            guard auth == .authorized else {
                DispatchQueue.main.async { self.statusLabel.text = "Allow Speech" }
                return
            }
            DispatchQueue.main.async { self.startCapture() }
        }
    }

    private func startCapture() {
        stopAudio(cancelTask: true)
        latestRaw = ""
        guard let rec = recognizer, rec.isAvailable else {
            statusLabel.text = "Mic busy"
            return
        }
        let session = AVAudioSession.sharedInstance()
        try? session.setCategory(.record, mode: .measurement, options: .duckOthers)
        try? session.setActive(true, options: .notifyOthersOnDeactivation)

        let req = SFSpeechAudioBufferRecognitionRequest()
        req.shouldReportPartialResults = false
        if #available(iOS 13.0, *), rec.supportsOnDeviceRecognition {
            req.requiresOnDeviceRecognition = true
        }
        request = req
        let node = audioEngine.inputNode
        let fmt = node.outputFormat(forBus: 0)
        node.removeTap(onBus: 0)
        node.installTap(onBus: 0, bufferSize: 1024, format: fmt) { buf, _ in req.append(buf) }
        audioEngine.prepare()
        try? audioEngine.start()

        listening = true
        micButton.setTitle("⏹ Finish Dictation", for: .normal)
        micButton.backgroundColor = UIColor(red: 0.937, green: 0.267, blue: 0.267, alpha: 1.0)
        statusLabel.text = "Listening..."

        recTask = rec.recognitionTask(with: req) { res, err in
            if let r = res {
                self.latestRaw = r.bestTranscription.formattedString
                if r.isFinal {
                    let polished = ClangoNameEngine.shared.cleanAndApply(self.latestRaw)
                    DispatchQueue.main.async {
                        self.textDocumentProxy.insertText(polished + " ")
                        self.statusLabel.text = "Inserted ✓"
                    }
                    self.stopAudio()
                }
            } else if err != nil {
                DispatchQueue.main.async { self.statusLabel.text = "Tap to retry" }
                self.stopAudio()
            }
        }
    }

    private func stopAudio(cancelTask: Bool = false) {
        listening = false
        if audioEngine.isRunning { audioEngine.stop() }
        audioEngine.inputNode.removeTap(onBus: 0)
        request?.endAudio()
        request = nil
        if cancelTask { recTask?.cancel(); recTask = nil }
        DispatchQueue.main.async {
            self.micButton.setTitle("🎙 Tap to Dictate (Clango X)", for: .normal)
            self.micButton.backgroundColor = UIColor(red: 0.063, green: 0.725, blue: 0.506, alpha: 1.0)
        }
    }
}
