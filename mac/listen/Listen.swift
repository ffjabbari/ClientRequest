// ClientRequest's ears (iteration.004): the sound the Mac plays (the client's voice in Webex, Zoom, Teams or Meet) turned into text, and,
// if asked, the microphone too (Fred, or a client across the desk). System audio comes from ScreenCaptureKit (Screen & System Audio
// Recording); speech becomes text with Apple's speech recognition on this Mac. No audio leaves the Mac and none is kept.
// Output: one JSON object per line, on stdout and appended to --out FILE:
//   {"ready": true, "mic": false, ...}                            listening
//   {"src": "mac", "seg": 3, "text": "so we need a report", "final": false}   a line so far (it grows; the same src+seg replaces itself)
//   {"error": "..."}                                              a problem (the process exits after it, except for the microphone)
// A new line (segment) starts at a pause in speech (--pause seconds) or after --seg seconds of talking without one.
// Options: --out FILE  --watch PID (quit when that process ends)  --locale en-US  --pause 1.2  --seg 45  --mic
// Build: python3 scripts/build-listen.py (the app "ClientRequest Listen"; macOS asks for its permissions once per build).
import AVFoundation
import CoreMedia
import Foundation
import ScreenCaptureKit
import Speech

setvbuf(stdout, nil, _IOLBF, 0)

func opt(_ name: String, _ fallback: String) -> String {
    let a = CommandLine.arguments
    if let i = a.firstIndex(of: name), i + 1 < a.count { return a[i + 1] }
    return fallback
}
let outPath = opt("--out", "")
let outFile: FileHandle? = {
    guard !outPath.isEmpty else { return nil }
    if !FileManager.default.fileExists(atPath: outPath) {
        FileManager.default.createFile(atPath: outPath, contents: nil, attributes: [.posixPermissions: 0o600])
    }
    let h = FileHandle(forWritingAtPath: outPath)
    h?.seekToEndOfFile()
    return h
}()
let emitLock = NSLock()

func emit(_ d: [String: Any]) {
    if let j = try? JSONSerialization.data(withJSONObject: d), let s = String(data: j, encoding: .utf8) {
        emitLock.lock()
        print(s)
        fflush(stdout)
        outFile?.write((s + "\n").data(using: .utf8)!)
        emitLock.unlock()
    }
}

func fail(_ msg: String, _ code: Int32) -> Never {
    emit(["error": msg])
    exit(code)
}

// One stream of speech (the Mac's sound, or the microphone) and its recognition requests.
final class Ears: NSObject, SCStreamOutput, SCStreamDelegate {
    let name: String
    let recognizer: SFSpeechRecognizer
    let pause: Double
    let maxSeg: Double
    var request: SFSpeechAudioBufferRecognitionRequest?
    var task: SFSpeechRecognitionTask?
    var seg = 0
    var started = Date()
    var changed = Date()
    var lastText = ""
    let lock = NSLock()
    let queue: DispatchQueue

    init(name: String, recognizer: SFSpeechRecognizer, pause: Double, maxSeg: Double) {
        self.name = name
        self.recognizer = recognizer
        self.pause = pause
        self.maxSeg = maxSeg
        self.queue = DispatchQueue(label: "clientrequest.listen.\(name)")
        super.init()
    }

    func next() {
        request?.endAudio()  // the old request still delivers its final text, under its own segment number
        let r = SFSpeechAudioBufferRecognitionRequest()
        r.shouldReportPartialResults = true
        if recognizer.supportsOnDeviceRecognition { r.requiresOnDeviceRecognition = true }
        if #available(macOS 13.0, *) { r.addsPunctuation = true }
        lock.lock()
        seg += 1
        let mine = seg
        started = Date()
        changed = Date()
        lastText = ""
        lock.unlock()
        request = r
        let src = name
        task = recognizer.recognitionTask(with: r) { [weak self] result, _ in
            guard let self = self, let result = result else { return }  // errors are "no speech" or a finished request
            let text = result.bestTranscription.formattedString
            guard !text.isEmpty else { return }
            emit(["src": src, "seg": mine, "text": text, "final": result.isFinal])
            self.lock.lock()
            if mine == self.seg && text != self.lastText {
                self.lastText = text
                self.changed = Date()
            }
            self.lock.unlock()
        }
    }

    // Called with every piece of audio: start a new line at a pause, or when one has run too long.
    func rotateIfNeeded() {
        lock.lock()
        let talking = !lastText.isEmpty
        let quiet = Date().timeIntervalSince(changed)
        let age = Date().timeIntervalSince(started)
        lock.unlock()
        if talking && (quiet > pause || age > maxSeg) { next() }
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sb: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .audio, sb.isValid else { return }
        rotateIfNeeded()
        request?.appendAudioSampleBuffer(sb)
    }

    func append(_ buffer: AVAudioPCMBuffer) {
        rotateIfNeeded()
        request?.append(buffer)
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        fail("system audio stopped: \(error.localizedDescription)", 3)
    }
}

let locale = opt("--locale", "en-US")
let pause = Double(opt("--pause", "1.2")) ?? 1.2
let maxSeg = Double(opt("--seg", "45")) ?? 45
let useMic = CommandLine.arguments.contains("--mic")
let watchPid = Int32(opt("--watch", "0")) ?? 0
if watchPid > 0 {  // the watcher started this app; when the watcher ends, so does listening
    Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { _ in
        if kill(watchPid, 0) != 0 { exit(0) }
    }
}
guard let recMac = SFSpeechRecognizer(locale: Locale(identifier: locale)),
      let recMic = SFSpeechRecognizer(locale: Locale(identifier: locale)) else { fail("no speech recognizer for \(locale)", 2) }
let mac = Ears(name: "mac", recognizer: recMac, pause: pause, maxSeg: maxSeg)
let mic = Ears(name: "mic", recognizer: recMic, pause: pause, maxSeg: maxSeg)
var stream: SCStream?
let engine = AVAudioEngine()

func startMic() {
    AVCaptureDevice.requestAccess(for: .audio) { ok in
        guard ok else { emit(["error": "microphone not allowed for ClientRequest Listen (System Settings, Privacy & Security, Microphone)"]); return }
        DispatchQueue.main.async {
            let input = engine.inputNode
            let fmt = input.outputFormat(forBus: 0)
            input.installTap(onBus: 0, bufferSize: 2048, format: fmt) { buf, _ in mic.append(buf) }
            do {
                try engine.start()
                mic.queue.async { mic.next() }
                emit(["ready": true, "src": "mic"])
            } catch {
                emit(["error": "can't start the microphone: \(error.localizedDescription)"])
            }
        }
    }
}

SFSpeechRecognizer.requestAuthorization { status in
    guard status == .authorized else {
        fail("Speech Recognition is not allowed for ClientRequest Listen: System Settings, Privacy & Security, Speech Recognition", 2)
    }
    SCShareableContent.getExcludingDesktopWindows(false, onScreenWindowsOnly: true) { content, error in
        guard let content = content, let display = content.displays.first else {
            fail("can't capture the Mac's sound: turn on ClientRequest Listen in System Settings, Privacy & Security, Screen & System Audio "
                 + "Recording (\(error?.localizedDescription ?? "no display"))", 4)
        }
        let filter = SCContentFilter(display: display, excludingApplications: [], exceptingWindows: [])
        let cfg = SCStreamConfiguration()
        cfg.capturesAudio = true
        cfg.excludesCurrentProcessAudio = true
        cfg.sampleRate = 16000
        cfg.channelCount = 1
        cfg.width = 2  // the stream needs a video size; the smallest, at one frame a second, costs nothing
        cfg.height = 2
        cfg.minimumFrameInterval = CMTime(value: 1, timescale: 1)
        let s = SCStream(filter: filter, configuration: cfg, delegate: mac)
        do {
            try s.addStreamOutput(mac, type: .audio, sampleHandlerQueue: mac.queue)
        } catch {
            fail("can't add the audio output: \(error.localizedDescription)", 4)
        }
        stream = s
        mac.queue.async { mac.next() }
        s.startCapture { error in
            if let error = error { fail("can't start capturing the Mac's sound: \(error.localizedDescription)", 4) }
            emit(["ready": true, "src": "mac", "locale": locale, "on_device": recMac.supportsOnDeviceRecognition, "mic": useMic])
            if useMic { startMic() }
        }
    }
}
signal(SIGTERM) { _ in exit(0) }
RunLoop.main.run()
