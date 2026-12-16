#!/usr/bin/env swift
import AppKit
import ScreenCaptureKit

func pointerPosition(_ xy: [Int], in area: CGRect) -> CGPoint? {
    guard xy.count == 2, xy.allSatisfy({ (0...1000).contains($0) }) else { return nil }
    return CGPoint(x: area.minX + CGFloat(xy[0]) * area.width / 1000,
                   y: area.maxY - CGFloat(xy[1]) * area.height / 1000)
}

if CommandLine.arguments.contains("--self-test") {
    let area = CGRect(x: -1600, y: 80, width: 1600, height: 900)
    precondition(pointerPosition([250, 600], in: area) == CGPoint(x: -1200, y: 440))
    precondition(pointerPosition([1000, 0], in: area) == CGPoint(x: 0, y: 980))
    precondition(pointerPosition([-1, 200], in: area) == nil)
    print("Pointer mapping OK")
    exit(0)
}

final class Frames: NSObject, SCStreamOutput, SCStreamDelegate {
    let (frames, continuation) = AsyncStream<CMSampleBuffer?>.makeStream(bufferingPolicy: .bufferingNewest(1))

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        continuation.finish()
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, sample.isValid,
              let info = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false)
                as? [[SCStreamFrameInfo: Any]],
              let status = info.first?[.status] as? Int,
              let state = SCFrameStatus(rawValue: status) else { return }
        if state == .complete { continuation.yield(sample) }
        if state == .suspended || state == .blank { continuation.yield(nil) }
    }
}

@MainActor
final class Desktop: NSObject, NSWindowDelegate {
    let window = NSPanel(contentRect: NSRect(x:0,y:0,width:450,height:307),
                         styleMask: [.titled,.closable,.utilityWindow], backing: .buffered, defer: false)
    let display = NSPopUpButton()
    let toggle = NSButton()
    let profile = NSPopUpButton()
    let modes = ProcessInfo.processInfo.environment["QWENDIVE_NATIVE"] == "1" ? [
        ("Live HD · GB10 nativo", "live"), ("Continuo · pausa adattiva", "responsive"),
        ("Visione continua · 500 ms", "vision"), ("Autonomo · 500 ms", "open"),
        ("Autonomo · 200 ms · lab", "fast")
    ] : [("Live HD · puntatore", "live"), ("Conversazione", "default"), ("Duplex 500 ms · beta", "duplex"),
                 ("Flussi separati · beta", "split"), ("Audio progressivo · lab", "progressive"),
                 ("Memoria visiva · lab", "flow"), ("Note vocali · beta", "notes"),
                 ("Flusso integrale", "raw"), ("Video anticipato · BF16", "stage"),
                 ("Conversazione · FP8", "fp8"),
                 ("Note vocali · FP8", "fp8-notes"), ("Video anticipato · FP8", "fp8-stage")]
    let reset = NSButton()
    let pin = NSButton()
    let erase = NSButton()
    let state = NSTextField(labelWithString: "")
    let caption = NSTextField(wrappingLabelWithString: "")
    let stats = NSTextField(labelWithString: "")
    let meter = NSLevelIndicator()
    let presence = NSPanel(contentRect: NSRect(x:0,y:0,width:90,height:34),
                           styleMask:[.borderless,.nonactivatingPanel], backing:.buffered, defer:false)
    let pointer = NSPanel(contentRect: NSRect(x:0,y:0,width:42,height:42),
                          styleMask:[.borderless,.nonactivatingPanel], backing:.buffered, defer:false)
    var selectedMode: String { profile.selectedItem == nil ? "" : modes[profile.indexOfSelectedItem].1 }
    var continuous: Bool { ["vision", "open", "fast", "responsive"].contains(selectedMode) }
    var liveHD: Bool { selectedMode == "live" || continuous }
    var previousCaption: (text: String, pinnable: Bool)?
    var sharedScreen: NSScreen? {
        NSScreen.screens.first {
            ($0.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value == selected
        }
    }
    var expiry: Task<Void,Never>?
    var lastFrame: Data?
    var notes = [NSPanel]()
    var serial = 0
    var active = false
    var stream: SCStream?
    var task: Task<Void,Never>?
    var selected: CGDirectDisplayID = 0
    var model = ""
    var epoch = 0
    var revision = 0
    var answering = false
    var voiceUntil = 0.0
    var detail = 0
    var lag = 0
    var seen = 0
    var received = 0

    func configurePointer() {
        for panel in [presence, pointer] {
            panel.isOpaque = false
            panel.backgroundColor = .clear
            panel.ignoresMouseEvents = true
            panel.level = .statusBar
            panel.hidesOnDeactivate = false
            panel.collectionBehavior = [.canJoinAllSpaces,.fullScreenAuxiliary]
        }
        let badge = presence.contentView!
        badge.wantsLayer = true
        badge.layer?.cornerRadius = 17
        badge.layer?.backgroundColor = NSColor(srgbRed:0.14, green:0.08, blue:0.16, alpha:0.94).cgColor
        badge.layer?.borderWidth = 1
        badge.layer?.borderColor = NSColor.systemPink.cgColor
        let name = NSTextField(labelWithString:"Venus")
        name.frame = NSRect(x:32,y:8,width:52,height:18)
        name.font = .systemFont(ofSize:14, weight:.semibold)
        name.textColor = .white
        badge.addSubview(name)
        let light = NSView(frame:NSRect(x:12,y:11,width:12,height:12))
        light.wantsLayer = true
        light.layer?.cornerRadius = 6
        light.layer?.backgroundColor = NSColor.systemPink.cgColor
        badge.addSubview(light)
        let ring = pointer.contentView!
        ring.wantsLayer = true
        ring.layer?.cornerRadius = 21
        ring.layer?.borderWidth = 4
        ring.layer?.borderColor = NSColor.systemPink.cgColor
        ring.layer?.backgroundColor = NSColor.systemPink.withAlphaComponent(0.13).cgColor
        let dot = NSView(frame: NSRect(x:16,y:16,width:10,height:10))
        dot.wantsLayer = true
        dot.layer?.cornerRadius = 5
        dot.layer?.backgroundColor = NSColor.systemPink.cgColor
        dot.layer?.borderColor = NSColor.white.cgColor
        dot.layer?.borderWidth = 2
        ring.addSubview(dot)
    }

    func launch() {
        configurePointer()
        window.title = "QwenDive   ·   Live"
        window.level = .floating
        window.hidesOnDeactivate = false
        window.collectionBehavior = [.canJoinAllSpaces,.fullScreenAuxiliary]
        window.isReleasedWhenClosed = false
        window.delegate = self
        func place(_ item: NSView, _ x: Int,_ y: Int,_ w: Int,_ h: Int) {
            item.frame = NSRect(x:x,y:y,width:w,height:h)
            window.contentView!.addSubview(item)
        }
        state.font = .systemFont(ofSize: 14, weight:.semibold)
        state.lineBreakMode = .byTruncatingTail
        stats.font = .monospacedDigitSystemFont(ofSize:12, weight:.regular)
        stats.textColor = .secondaryLabelColor
        caption.font = .systemFont(ofSize:17, weight:.medium)
        caption.maximumNumberOfLines = 4
        caption.lineBreakMode = .byWordWrapping
        place(state,18,268,324,20)
        meter.levelIndicatorStyle = .continuousCapacity
        meter.maxValue = 1
        meter.warningValue = 1
        meter.criticalValue = 1
        place(meter,350,273,70,10)
        place(display,14,225,253,32)
        profile.addItems(withTitles:modes.map { $0.0 })
        if ProcessInfo.processInfo.environment["QWENDIVE_RESPONSIVE"] == "1",
           let i = modes.firstIndex(where: { $0.1 == "responsive" }) {
            profile.selectItem(at: i)
        }
        place(profile,14,188,253,32)
        place(caption,19,91,402,83)
        place(stats,19,66,402,21)
        func button(_ item:NSButton, _ title:String, _ action:Selector,_ x:Int,_ y:Int,_ w:Int) {
            item.title = title
            item.target = self
            item.action = action
            item.bezelStyle = .rounded
            place(item,x,y,w,34)
        }
        button(toggle,"Condividi e parla",#selector(startStop),269,224,166)
        button(reset,"Nuovo contesto",#selector(newContext),269,187,166)
        reset.isEnabled = false
        button(pin,"Fissa risposta",#selector(pinCaption),13,16,146)
        button(erase,"Rimuovi ultima",#selector(removeLast),162,16,150)
        pin.isEnabled = false
        erase.isEnabled = false
        listDisplays()
        state.stringValue = "Schermo e microfono spenti"
        caption.stringValue = "Condividendo invii alla Spark l’intero monitor scelto e la voce. Puoi cambiare app mentre parli. Le risposte appaiono qui."
        stats.stringValue = "Solo osservazione   ·   Nessun clic o modifica"
        window.center()
        window.orderFrontRegardless()
        NSApp.activate(ignoringOtherApps:true)
        window.makeKeyAndOrderFront(nil)
    }

    func showPresence() {
        guard liveHD, let area = sharedScreen?.visibleFrame else { return }
        presence.setFrameOrigin(NSPoint(x:area.maxX-110, y:area.midY-17))
        presence.orderFrontRegardless()
    }

    func hidePointer() {
        expiry?.cancel()
        pointer.orderOut(nil)
    }

    func indicate(_ xy: [Int]) {
        hidePointer()
        guard let screen = sharedScreen, let p = pointerPosition(xy, in:screen.frame) else { return }
        pointer.setFrameOrigin(NSPoint(x:p.x-21,y:p.y-21))
        pointer.orderFrontRegardless()
        if pointer.isVisible && serial > 0 { emit("overlay") }
        expiry = Task {
            try? await Task.sleep(nanoseconds: 4_000_000_000)
            if !Task.isCancelled { pointer.orderOut(nil) }
        }
        caption.stringValue = "Venus ha indicato il punto in rosa."
        pin.isEnabled = false
    }

    func listDisplays() {
        display.removeAllItems()
        for (i,screen) in NSScreen.screens.enumerated() {
            guard let id = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else { continue }
            display.addItem(withTitle: "\(i+1) · \(screen.localizedName)")
            display.lastItem?.representedObject = id
        }
        toggle.isEnabled = display.numberOfItems > 0
    }

    func emit(_ op:String, data:String = "") {
        let event:[String:Any] = ["id":serial,"op":op,"data":data]
        guard var packet = try? JSONSerialization.data(withJSONObject:event) else { return }
        packet.append(10)
        FileHandle.standardOutput.write(packet)
    }

    @objc func startStop() {
        if active { stop("Sessione terminata"); return }
        guard let id = display.selectedItem?.representedObject as? NSNumber else { return }
        selected = id.uint32Value
        serial += 1
        active = true
        epoch = 0
        revision = 0
        answering = false
        lag = 0
        detail = 0
        seen = 0
        received = 0
        display.isEnabled = false
        profile.isEnabled = false
        pin.isEnabled = false
        toggle.title = "Ferma"
        state.stringValue = "Connessione alla Spark…"
        stats.stringValue = "Schermo e microfono spenti"
        caption.stringValue = "Il primo caricamento può richiedere circa due minuti. Attendi prima di parlare."
        let mode = modes[profile.indexOfSelectedItem].1
        previousCaption = nil
        if continuous || ["split", "progressive", "flow", "live"].contains(mode) {
            caption.stringValue = "Invio fino a 5 schermate diverse al secondo e audio continuo alla Spark. Attendi prima di parlare."
        }
        emit("start",data:mode)
    }

    @objc func newContext() {
        guard active && reset.isEnabled else { return }
        hidePointer()
        detail = 0
        previousCaption = nil
        epoch += 1
        revision = 0
        answering = false
        emit("reset")
        reset.isEnabled = false
        pin.isEnabled = false
        state.stringValue = "● Ripristino   ·   microfono acceso"
        caption.stringValue = "Nuova conversazione. Le note fissate restano sul Mac."
    }

    func stop(_ message:String) {
        if active { emit("stop") }
        active = false
        presence.orderOut(nil)
        hidePointer()
        lastFrame = nil
        task?.cancel()
        task = nil
        stream?.stopCapture(completionHandler:nil)
        stream = nil
        state.stringValue = message
        meter.doubleValue = 0
        display.isEnabled = true
        profile.isEnabled = true
        reset.isEnabled = false
        listDisplays()
        toggle.title = "Condividi e parla"
        stats.stringValue = "Schermo e microfono spenti"
    }

    func windowWillClose(_ notification:Notification) {
        if notification.object as? NSWindow === window {
            stop("Fine")
            NSApp.terminate(nil)
        }
    }

    @objc func removeLast() {
        notes.popLast()?.orderOut(nil)
        erase.isEnabled = !notes.isEmpty
    }

    @objc func pinCaption() { addNote(caption.stringValue) }

    func addNote(_ text:String) {
        guard let screen = window.screen ?? NSScreen.main, !text.isEmpty else { return }
        let area = screen.visibleFrame
        if notes.count >= 4 { notes.removeFirst().orderOut(nil) }
        let label = NSTextField(wrappingLabelWithString:String(text.prefix(300)))
        label.font = .systemFont(ofSize:17, weight:.medium)
        label.textColor = NSColor(srgbRed:0.19,green:0.15,blue:0.06,alpha:1)
        label.preferredMaxLayoutWidth = 266
        let height = min(320, max(58,ceil(label.intrinsicContentSize.height)+32))
        let shift = CGFloat(notes.count)*42
        let rect = NSRect(x:area.maxX-322-shift,y:area.maxY-height-28-shift,width:298,height:height)
        let note = NSPanel(contentRect:rect,styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
        note.backgroundColor = NSColor(srgbRed:1,green:0.94,blue:0.73,alpha:1)
        note.level = .floating
        note.collectionBehavior = [.canJoinAllSpaces,.fullScreenAuxiliary]
        note.hidesOnDeactivate = false
        note.isMovableByWindowBackground = true
        note.hasShadow = true
        label.frame = NSRect(x:16,y:16,width:266,height:height-32)
        note.contentView!.addSubview(label)
        note.orderFrontRegardless()
        notes.append(note)
        erase.isEnabled = true
    }

    func capture(_ id:Int, edge:Int) async {
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(true,onScreenWindowsOnly:true)
            guard active, serial == id else { return }
            guard let screen = content.displays.first(where: { $0.displayID == selected }),
                  let own = content.applications.first(where: { $0.processID == ProcessInfo.processInfo.processIdentifier }) else {
                stop("Monitor o pannello non individuato")
                return
            }
            let filter = SCContentFilter(display:screen,excludingApplications:[own],exceptingWindows:[])
            let config = SCStreamConfiguration()
            let scale = min(1, Double(edge)/Double(max(screen.width,screen.height)))
            config.width = Int(Double(screen.width)*scale)
            config.height = Int(Double(screen.height)*scale)
            config.queueDepth = 3
            config.showsCursor = true
            config.capturesAudio = false
            config.pixelFormat = kCVPixelFormatType_32BGRA
            config.minimumFrameInterval = CMTime(value:1,timescale:5)
            let output = Frames()
            let feed = SCStream(filter:filter,configuration:config,delegate:output)
            stream = feed
            try feed.addStreamOutput(output,type:.screen,sampleHandlerQueue:DispatchQueue(label:"qwendive.display"))
            try await feed.startCapture()
            defer { feed.stopCapture(completionHandler:nil) }
            let context = CIContext()
            for await sample in output.frames {
                guard active, serial == id, !Task.isCancelled else { return }
                guard let buffer = sample?.imageBuffer else { break }
                let image = CIImage(cvImageBuffer:buffer)
                guard let cg = context.createCGImage(image,from:image.extent),
                      let png = NSBitmapImageRep(cgImage:cg).representation(using:.png,properties:[:]) else { break }
                if pointer.isVisible && png != lastFrame { hidePointer() }
                lastFrame = png
                seen += 1
                emit("frame",data:png.base64EncodedString())
            }
            if active && serial == id { stop("Condivisione interrotta") }
        } catch {
            if active && serial == id {
                stop("Acquisizione non disponibile")
                caption.stringValue = error.localizedDescription + " Controlla Registrazione schermo per Terminale."
            }
        }
    }

    func dismissPreview() {
        if let old = previousCaption {
            caption.stringValue = old.text
            pin.isEnabled = old.pinnable
        }
        previousCaption = nil
    }

    func voiceOnset(_ number:Int) {
        dismissPreview()
        revision = number
        voiceUntil = ProcessInfo.processInfo.systemUptime + 0.4
        detail = 0
        hidePointer()
        if answering && !liveHD {
            caption.stringValue = ""
            pin.isEnabled = false
            answering = false
        }
        state.stringValue = "● Voce rilevata   ·   " + model
    }

    func update(_ msg:[String:Any]) {
        guard active, msg["id"] as? Int == serial else { return }
        switch msg["state"] as? String {
        case "ready":
            model = msg["model"] as? String ?? "Spark"
            state.stringValue = "Avvio condivisione…"
            let id = serial, edge = msg["edge"] as? Int ?? 1280
            task = Task { await capture(id,edge:edge) }
        case "live":
            reset.isEnabled = true
            state.stringValue = "● In ascolto   ·   " + model
            showPresence()
            caption.stringValue = liveHD
                ? "Venus è sul bordo destro del monitor. Chiedi in inglese “Point to the title”. Il cerchio rosa indica il punto scelto."
                : "Puoi fare una domanda in inglese su ciò che vedi."
        case "error":
            stop("Sessione interrotta")
            caption.stringValue = msg["message"] as? String ?? "Connessione non disponibile"
            pin.isEnabled = false
            return
        default: break
        }
        if let onset = msg["onset"] as? Int {
            guard msg["epoch"] as? Int == epoch, onset > revision else { return }
            voiceOnset(onset)
        }
        if let preview = msg["preview"] as? String {
            guard selectedMode == "responsive", msg["epoch"] as? Int == epoch,
                  msg["revision"] as? Int == revision else { return }
            if previousCaption == nil { previousCaption = (caption.stringValue, pin.isEnabled) }
            caption.stringValue = preview + "…"
            pin.isEnabled = false
            state.stringValue = "● Risposta in corso   ·   " + model
            return
        }
        if let n = msg["seq"] as? Int {
            guard msg["epoch"] as? Int == epoch else { return }
            reset.isEnabled = true
            lag = msg["delay"] as? Int ?? 0
            received = n
            if let current = msg["revision"] as? Int {
                guard current >= revision, msg["stale"] as? Bool != true else { return }
                if current > revision { voiceOnset(current) }
            }
            dismissPreview()
            if msg["recovered"] as? Bool == true {
                caption.stringValue = "Ripetizione rilevata. Riparto con la domanda in corso e lo schermo attuale."
                pin.isEnabled = false
            }
            if let phase = msg["phase"] as? String {
                if continuous {
                    if let frames = msg["observed_frames"] as? [Int], !frames.isEmpty { detail = frames.count }
                } else if let tokens = msg["vision"] as? Int, tokens > 64 { detail = tokens }
                let names = ["voice":"Voce rilevata", "thinking":"Elaboro", "retry":"Riprovo",
                             "answer":"Risposta", "silent":"Nessuna risposta",
                             "stalled":"Risposta interrotta", "idle":"In ascolto"]
                // Suppress short status flashes within a spoken sentence.
                let now = ProcessInfo.processInfo.systemUptime
                if phase == "voice" { voiceUntil = now + 0.25 }
                let visible = phase == "thinking" && now < voiceUntil ? "voice" : phase
                let title = "● " + (names[visible] ?? "In ascolto") + "   ·   " + model
                if state.stringValue != title { state.stringValue = title }
                answering = phase == "answer"
                if phase == "silent" && !pin.isEnabled {
                    caption.stringValue = "Venus non ha risposto. Puoi parlare di nuovo."
                    pin.isEnabled = false
                } else if phase == "stalled" {
                    if msg["loop"] as? Bool == true {
                        caption.stringValue = "Venus si stava ripetendo. Puoi fare un’altra domanda."
                    } else if caption.stringValue.isEmpty { caption.stringValue = "Puoi parlare di nuovo." }
                    pin.isEnabled = false
                }
            } else {
                if msg["unit_closed"] as? Bool == false { return }
                let listen = msg["listen"] as? Bool == true
                answering = !listen && msg["end"] as? Bool != true
                let mode = msg["held"] as? Bool == true ? "Quiete" : (listen ? "In ascolto" : "Risposta")
                state.stringValue = "● " + mode + "   ·   " + model
            }
        }
        if let xy = msg["point"] as? [Int] { indicate(xy) }
        if msg["point_missing"] as? Bool == true {
            caption.stringValue = "Coordinate non valide o schermata cambiata. Riprova a schermo fermo."
            pin.isEnabled = false
        }
        if let value = msg["caption"] as? String {
            caption.stringValue = String(value.suffix(180))
            pin.isEnabled = true
        }
        if let text = msg["note"] as? String { addNote(text) }
        if msg["erase"] as? Bool == true { removeLast() }
        if let peak = msg["peak"] as? Int {
            meter.doubleValue = min(1,sqrt(Double(peak)/11000))
            let vision = continuous ? "Frame per blocco \(detail)" : (detail > 0 ? "HD \(detail) token" : "Video \(seen)")
            stats.stringValue = "\(vision)   ·   Blocchi \(received)   ·   Coda \(msg["pending"] as? Int ?? 0)   ·   \(lag) ms"
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
Task { @MainActor in
    let desktop = Desktop()
    if CommandLine.arguments.contains("--overlay-test") {
        desktop.configurePointer()
        desktop.profile.addItems(withTitles:desktop.modes.map { $0.0 })
        desktop.active = true
        desktop.selected = CGMainDisplayID()
        desktop.update(["id":0,"state":"live"])
        precondition(desktop.presence.isVisible && desktop.presence.ignoresMouseEvents)
        desktop.update(["id":0,"epoch":0,"seq":1,"phase":"voice","revision":1])
        desktop.update(["id":0,"epoch":0,"seq":1,"phase":"thinking","revision":1])
        precondition(desktop.state.stringValue.contains("Voce rilevata"))
        desktop.voiceUntil = 0
        desktop.update(["id":0,"epoch":0,"seq":1,"phase":"thinking","revision":1])
        precondition(desktop.state.stringValue.contains("Elaboro"))
        desktop.update(["id":0,"epoch":0,"seq":2,"phase":"idle","revision":1,"point":[500,500]])
        precondition(desktop.pointer.isVisible && desktop.pointer.ignoresMouseEvents)
        try? await Task.sleep(nanoseconds: 1_500_000_000)
        desktop.update(["id":0,"epoch":0,"seq":3,"revision":1,"caption":"Last reply"])
        if let i = desktop.modes.firstIndex(where: { $0.1 == "responsive" }) {
            desktop.profile.selectItem(at: i)
            desktop.update(["id":0,"epoch":0,"revision":1,"preview":"Provisional"])
            precondition(desktop.caption.stringValue == "Provisional…" && !desktop.pin.isEnabled)
        }
        desktop.update(["id":0,"epoch":0,"onset":2])
        precondition(desktop.presence.isVisible && desktop.caption.stringValue == "Last reply")
        precondition(!desktop.pointer.isVisible)
        desktop.update(["id":0,"epoch":0,"seq":3,"revision":1,"point":[50,100]])
        precondition(!desktop.pointer.isVisible)
        desktop.update(["id":0,"epoch":0,"seq":4,"revision":2,"phase":"silent"])
        precondition(desktop.caption.stringValue == "Last reply")
        precondition(desktop.state.stringValue.contains("Nessuna risposta"))
        desktop.update(["id":0,"epoch":0,"seq":5,"revision":2,"phase":"stalled","loop":true])
        precondition(desktop.caption.stringValue.contains("ripetendo") && !desktop.pin.isEnabled)
        desktop.update(["id":0,"epoch":0,"seq":6,"revision":3,"phase":"voice","recovered":true])
        precondition(desktop.caption.stringValue.contains("Ripetizione rilevata") && !desktop.pin.isEnabled)
        desktop.update(["id":0,"epoch":0,"seq":7,"revision":3,"caption":"Fresh reply"])
        precondition(desktop.caption.stringValue == "Fresh reply" && desktop.pin.isEnabled)
        desktop.active = false
        desktop.stop("Test")
        precondition(!desktop.presence.isVisible && !desktop.pointer.isVisible)
        print("Overlay OK")
        app.terminate(nil)
        return
    }
    desktop.launch()
    while let line = await Task.detached(operation:{ readLine() }).value {
        if let event = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String:Any] {
            desktop.update(event)
        }
    }
    app.terminate(nil)
}
app.run()
