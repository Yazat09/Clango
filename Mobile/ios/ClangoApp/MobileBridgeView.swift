import SwiftUI
import WebKit
import AVFoundation
import Speech

struct MobileBridgeView: UIViewRepresentable {
    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.userContentController.add(context.coordinator, name: "ClangoIOS")
        let web = WKWebView(frame: .zero, configuration: cfg)
        web.isOpaque = false
        web.backgroundColor = UIColor(red: 0.055, green: 0.063, blue: 0.071, alpha: 1.0)
        context.coordinator.webView = web
        if let url = Bundle.main.url(forResource: "clango-mobile", withExtension: "html") {
            web.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
        }
        return web
    }

    func updateUIView(_ uiView: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKScriptMessageHandler {
        weak var webView: WKWebView?
        private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-IN")) ?? SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
        private let audioEngine = AVAudioEngine()
        private var request: SFSpeechAudioBufferRecognitionRequest?
        private var task: SFSpeechRecognitionTask?
        private var latestRaw = ""

        func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
            guard let body = message.body as? [String: Any],
                  let action = body["action"] as? String else { return }
            let payload = (body["payload"] as? [String: Any]) ?? [:]

            switch action {
            case "ready":
                let cfg = ClangoNameEngine.shared.loadSettings()
                if let d = try? JSONSerialization.data(withJSONObject: cfg),
                   let s = String(data: d, encoding: .utf8) {
                    evalJS("window.onNativeConfig(\(s))")
                }
            case "start_dictation":
                startDictation()
            case "stop_dictation":
                stopDictation()
            case "save_settings":
                ClangoNameEngine.shared.saveSettings(
                    userName: (payload["user_name"] as? String) ?? "",
                    model: (payload["model"] as? String) ?? "clango-x2",
                    theme: (payload["theme"] as? String) ?? "dark",
                    apiKey: (payload["api_key"] as? String) ?? "",
                    words: (payload["words"] as? [String]) ?? ["Clango"]
                )
            case "polish_text":
                let raw = (payload["text"] as? String) ?? ""
                let out = ClangoNameEngine.shared.cleanAndApply(raw)
                emitDictation(raw: raw, polished: out, engine: "Clango X Polish", error: nil)
            case "copy_text":
                UIPasteboard.general.string = (payload["text"] as? String) ?? ""
            case "open_keyboard_settings":
                if let url = URL(string: UIApplication.openSettingsURLString) {
                    DispatchQueue.main.async { UIApplication.shared.open(url) }
                }
            default:
                break
            }
        }

        private func startDictation() {
            SFSpeechRecognizer.requestAuthorization { auth in
                guard auth == .authorized else {
                    self.emitDictation(raw: "", polished: "", engine: "", error: "Allow Speech Recognition in iOS Settings")
                    return
                }
                AVAudioSession.sharedInstance().requestRecordPermission { ok in
                    guard ok else {
                        self.emitDictation(raw: "", polished: "", engine: "", error: "Allow Microphone in iOS Settings")
                        return
                    }
                    DispatchQueue.main.async { self.beginCapture() }
                }
            }
        }

        private func beginCapture() {
            stopAudioOnly()
            latestRaw = ""
            guard let rec = recognizer, rec.isAvailable else {
                emitDictation(raw: "", polished: "", engine: "", error: "Speech recognizer unavailable")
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
            node.installTap(onBus: 0, bufferSize: 1024, format: fmt) { buf, _ in
                req.append(buf)
            }
            audioEngine.prepare()
            try? audioEngine.start()

            task = rec.recognitionTask(with: req) { res, err in
                if let r = res {
                    self.latestRaw = r.bestTranscription.formattedString
                    if r.isFinal {
                        let polished = ClangoNameEngine.shared.cleanAndApply(self.latestRaw)
                        self.emitDictation(raw: self.latestRaw, polished: polished, engine: "Clango X iOS", error: nil)
                        self.stopAudioOnly()
                    }
                } else if let e = err {
                    self.emitDictation(raw: "", polished: "", engine: "", error: e.localizedDescription)
                    self.stopAudioOnly()
                }
            }
        }

        private func stopDictation() {
            audioEngine.stop()
            audioEngine.inputNode.removeTap(onBus: 0)
            request?.endAudio()
        }

        private func stopAudioOnly() {
            if audioEngine.isRunning { audioEngine.stop() }
            audioEngine.inputNode.removeTap(onBus: 0)
            request?.endAudio()
            request = nil
            task?.cancel()
            task = nil
        }

        private func emitDictation(raw: String, polished: String, engine: String, error: String?) {
            var map: [String: Any] = ["raw": raw, "polished": polished, "engine": engine]
            if let e = error { map["error"] = e }
            if let d = try? JSONSerialization.data(withJSONObject: map),
               let s = String(data: d, encoding: .utf8) {
                evalJS("window.onNativeDictation(\(s))")
            }
        }

        private func evalJS(_ js: String) {
            DispatchQueue.main.async { self.webView?.evaluateJavaScript(js, completionHandler: nil) }
        }
    }
}
