#!/usr/bin/env swift
import AppKit
import WebKit

func reply(_ line: String) {
    print(line.replacingOccurrences(of: "\n", with: " ").replacingOccurrences(of: "\r", with: " "))
    fflush(stdout)
}

let args = CommandLine.arguments
let root = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("fixtures")
let fixtures = ["accounts", "invoices", "hotel", "venus", "studio"].map { root.appendingPathComponent($0 + "/index.html") }
guard args.count == 4, let uri = URL(string: args[1]),
      let query = uri.query, query.wholeMatch(of: try! Regex("seed=-?[0-9]+&run=[0-9a-fA-F]+(&layout=alt)?")) != nil,
      let file = fixtures.first(where: { args[1] == $0.absoluteString + "?" + query }),
      file.resolvingSymlinksInPath().path == file.standardizedFileURL.path,
      FileManager.default.isReadableFile(atPath: file.path),
      let width = Int(args[2]), let height = Int(args[3]), width > 0, height > 0 else {
    reply("ERROR expected local test fixture URI and positive width height")
    exit(1)
}

let observing = file.deletingLastPathComponent().lastPathComponent == "venus"

let studio = file.deletingLastPathComponent().lastPathComponent == "studio"
let interactive = observing || studio

// A sibling of the web view, excluded from every model snapshot.
@MainActor
final class Pointer: NSView {
    private var left = false
    private var above = false
    private var pressed = false
    private var serial = 0

    func move(to point: NSPoint, within bounds: NSRect) {
        serial += 1
        pressed = false
        left = point.x > bounds.maxX - 96
        above = point.y < 76
        let origin = NSPoint(x: point.x - (left ? 92 : 20), y: point.y - (above ? 20 : 76))
        let moving = !isHidden && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        isHidden = false
        needsDisplay = true
        if moving {
            NSAnimationContext.runAnimationGroup { context in
                context.duration = 0.13
                animator().setFrameOrigin(origin)
            }
        } else { setFrameOrigin(origin) }
    }

    func pulse() {
        let tick = serial
        pressed = true
        needsDisplay = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.32) {
            if tick == self.serial { self.pressed = false; self.needsDisplay = true }
        }
    }

    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    override func draw(_ dirtyRect: NSRect) {
        let x: CGFloat = left ? 92 : 20, y: CGFloat = above ? 20 : 76
        let dx: CGFloat = left ? -1 : 1, dy: CGFloat = above ? 1 : -1
        let color = studio ? NSColor(srgbRed: 0.87, green: 0.09, blue: 0.40, alpha: 1)
                           : NSColor(srgbRed: 0.32, green: 0.19, blue: 0.96, alpha: 1)
        let ink = pressed ? NSColor.systemOrange : color
        let r: CGFloat = pressed ? 19 : 12
        let halo = NSBezierPath(ovalIn: NSRect(x:x-r, y:y-r, width:2*r, height:2*r))
        ink.withAlphaComponent(0.20).setFill()
        halo.fill()
        ink.setStroke()
        halo.lineWidth = 2
        halo.stroke()
        let arrow = NSBezierPath()
        arrow.move(to: NSPoint(x:x, y:y))
        for (u,v): (CGFloat,CGFloat) in [(7,28),(13,20),(25,16)] {
            arrow.line(to: NSPoint(x:x+dx*u, y:y+dy*v))
        }
        arrow.close()
        arrow.lineJoinStyle = .round
        arrow.lineWidth = 4
        NSColor.white.setStroke()
        arrow.stroke()
        ink.setFill()
        arrow.fill()
        let tag = NSRect(x:left ? 9 : 23, y:above ? 52 : 18, width:64, height:25)
        let badge = NSBezierPath(roundedRect: tag, xRadius: 10, yRadius: 10)
        badge.lineWidth = 2
        badge.stroke()
        badge.fill()
        ((studio ? "Venus" : "Qwen") as NSString).draw(at: NSPoint(x:tag.minX+12,y:tag.minY+4),
            withAttributes: [.font: NSFont.systemFont(ofSize: 14, weight: .bold), .foregroundColor: NSColor.white])
    }
}

// Display-only panels are never part of the page, its hit testing or its snapshots.
private struct Card: Decodable {
    let id: Int
    let text: String
    let point: [Int]

    @MainActor
    func show(on screen: NSScreen, avoiding others: [NSPanel]) -> NSPanel {
        let question = id == 0
        let area = screen.visibleFrame.insetBy(dx: 18, dy: 18)
        let heading = NSTextField(labelWithString: question ? "Qwen  ·  Domanda" : "Qwen  ·  Nota \(id)")
        heading.font = .systemFont(ofSize: 13, weight: .semibold)
        heading.textColor = question ? .init(white: 1, alpha: 0.8) : NSColor(srgbRed: 0.46, green: 0.31, blue: 0.08, alpha: 1)
        let body = NSTextField(wrappingLabelWithString: text)
        body.font = .systemFont(ofSize: 21, weight: .semibold)
        body.textColor = question ? .white : NSColor(srgbRed: 0.18, green: 0.13, blue: 0.06, alpha: 1)
        let w = min(area.width, min(380, max(215, body.intrinsicContentSize.width + 42)))
        body.preferredMaxLayoutWidth = w - 36
        let h = ceil(body.intrinsicContentSize.height) + 60
        let x = area.minX + (area.width - w) * CGFloat(point[0]) / 1000
        let y = area.maxY - h - (area.height - h) * CGFloat(point[1]) / 1000
        var rect = NSRect(x: x, y: y, width: w, height: h)
        for panel in others.sorted(by: { y > area.midY ? $0.frame.maxY > $1.frame.maxY : $0.frame.minY < $1.frame.minY }) {
            if rect.intersects(panel.frame) {
                rect.origin.y = y > area.midY ? panel.frame.minY - h - 10 : panel.frame.maxY + 10
            }
        }
        rect.origin.y = min(area.maxY - h, max(area.minY, rect.minY))
        let panel = NSPanel(contentRect: rect.integral, styleMask: [.borderless, .nonactivatingPanel],
                            backing: .buffered, defer: false)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.level = .floating
        panel.hidesOnDeactivate = false
        panel.ignoresMouseEvents = true
        panel.hasShadow = true
        let card = NSView(frame: NSRect(origin: .zero, size: rect.integral.size))
        card.wantsLayer = true
        card.layer?.cornerRadius = 16
        card.layer?.backgroundColor = (question
            ? NSColor(srgbRed: 0.31, green: 0.20, blue: 0.79, alpha: 1)
            : NSColor(srgbRed: 1, green: 0.94, blue: 0.72, alpha: 1)).cgColor
        heading.frame = NSRect(x: 18, y: h - 32, width: w - 36, height: 19)
        body.frame = NSRect(x: 18, y: 16, width: w - 36, height: h - 57)
        card.addSubview(heading)
        card.addSubview(body)
        panel.contentView = card
        panel.orderFrontRegardless()
        return panel
    }
}

@MainActor
final class Bridge: NSObject, WKNavigationDelegate {
    private let uri: URL
    let pointer = Pointer(frame: NSRect(x: 0, y: 0, width: 112, height: 96))
    let status = NSTextField(labelWithString: "QwenDive")
    let caption = NSTextField(wrappingLabelWithString: "")
    let control = NSButton(title: "Avvia microfono", target: nil, action: nil)
    private var started = false

    @objc func toggle() {
        if started { exit(0) }
        started = true
        control.title = "Termina"
        status.stringValue = "Venus   /   Avvio microfono…"
    }

    private var panels: [Int: NSPanel] = [:]
    init(uri: URL) { self.uri = uri }

    private var loading: CheckedContinuation<Void, Error>?

    func load(_ view: WKWebView) async throws {
        try await withCheckedThrowingContinuation { continuation in
            loading = continuation
            if view.loadFileURL(uri, allowingReadAccessTo: URL(fileURLWithPath: uri.path).deletingLastPathComponent()) == nil {
                finish(CocoaError(.fileReadUnknown))
            }
        }
    }

    private func finish(_ error: Error? = nil) {
        let pending = loading
        loading = nil
        if let error { pending?.resume(throwing: error) }
        else { pending?.resume() }
    }

    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
        let allowed = loading != nil && action.targetFrame?.isMainFrame == true && action.request.url == uri
        return allowed ? .allow : .cancel
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) { finish() }
    func webView(_ view: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { finish(error) }
    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        finish(error)
    }
    func webViewWebContentProcessDidTerminate(_ view: WKWebView) { finish(CocoaError(.xpcConnectionInterrupted)) }

    func command(_ line: String, on view: WKWebView) async throws -> String {
        if interactive {
            if line == "ARM" { control.isEnabled = true; return "OK" }
            if line == "STARTED" { return started ? "YES" : "NO" }
            if line.hasPrefix("CAPTION ") {
                caption.stringValue = String(line.dropFirst(8).suffix(230))
                return "OK"
            }
            if studio && line.hasPrefix("APPLY ") {
                let action = String(line.dropFirst(6))
                let ok = try await view.callAsyncJavaScript("return applyAction(command)",
                    arguments:["command": action], in:nil, contentWorld:.page)
                guard ok as? Bool == true else { return "MISS" }
                if action.hasPrefix("CLICK|") && !pointer.isHidden { pointer.pulse() }
                return "OK"
            }
            if studio && line == "STATE" {
                return try await view.evaluateJavaScript("JSON.stringify(window.snapshot())") as? String ?? "ERROR invalid state"
            }
            let point = studio && (line.hasPrefix("POINT ") || line == "HIDE")
            if !point && !["PNG", "QUIT", "SIZE"].contains(line) && !line.hasPrefix("TITLE ") {
                return "ERROR observation only"
            }
        }
        if line.hasPrefix("CARD ") {
            guard let card = try? JSONDecoder().decode(Card.self, from: Data(line.dropFirst(5).utf8)),
                  (0...4).contains(card.id), card.text.count <= 120, card.point.count == 2,
                  card.point.allSatisfy({ (0...1000).contains($0) }),
                  let screen = view.window?.screen ?? NSScreen.main else { return "ERROR invalid card" }
            panels.removeValue(forKey: card.id)?.orderOut(nil)
            if !card.text.isEmpty {
                panels[card.id] = card.show(on: screen, avoiding: Array(panels.values))
            }
            return "OK"
        }
        let parts = line.split(whereSeparator: \.isWhitespace)
        if line.hasPrefix("TITLE ") {
            status.stringValue = String(line.dropFirst(6).prefix(160))
            return "OK"
        }
        switch parts {
        case ["QUIT"]:
            reply("OK")
            exit(0)
        case ["RELOAD"]:
            try await load(view)
        case ["HIDE"]:
            pointer.isHidden = true
        case ["STATE"]:
            return try await view.evaluateJavaScript("JSON.stringify(window.snapshot())") as? String ?? "ERROR invalid state"
        case ["SIZE"]:
            return try await view.evaluateJavaScript("JSON.stringify([window.innerWidth,window.innerHeight])")
                as? String ?? "ERROR invalid viewport"
        case ["PNG"]:
            let options = WKSnapshotConfiguration()
            // WebKit measures snapshotWidth in points, including on Retina displays.
            options.snapshotWidth = NSNumber(value: view.bounds.width / (view.window?.backingScaleFactor ?? 1))
            let image = try await view.takeSnapshot(configuration: options)
            guard let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil),
                  let data = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:])
            else { return "ERROR PNG encoding failed" }
            return data.base64EncodedString()
        default:
            guard parts.count == 3, parts[0] == "CLICK" || parts[0] == "POINT" else { return "ERROR invalid command" }
            guard let x = Double(parts[1]), let y = Double(parts[2]),
                  x >= 0, x < view.bounds.width, y >= 0, y < view.bounds.height
            else { return "ERROR invalid coordinates" }
            if parts[0] == "POINT" {
                pointer.move(to: NSPoint(x: x, y: view.bounds.height - y), within: view.bounds)
            } else {
                if !pointer.isHidden { pointer.pulse() }
                _ = try await view.evaluateJavaScript("document.elementFromPoint(\(x),\(y))?.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: \(x), clientY: \(y) })); true")
            }
        }
        return "OK"
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
Task { @MainActor in
    do {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let rules = """
        [{"trigger":{"url-filter":".*"},"action":{"type":"block"}},
         {"trigger":{"url-filter":"^file:///"},"action":{"type":"ignore-previous-rules"}}]
        """
        let blocker = try await WKContentRuleListStore.default().compileContentRuleList(
            forIdentifier: "qwendive-local-only", encodedContentRuleList: rules)
        guard let blocker else { throw CocoaError(.coderInvalidValue) }
        config.userContentController.add(blocker)
        let frame = CGRect(x: 0, y: 0, width: width, height: height)
        let view = WKWebView(frame: frame, configuration: config)
        let bridge = Bridge(uri: uri)
        view.navigationDelegate = bridge
        let panel = NSRect(x: 0, y: 0, width: width, height: height + (interactive ? 134 : 32))
        let window = NSWindow(contentRect: panel, styleMask: [.titled, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "Qwendive Fixture"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.backgroundColor = NSColor(srgbRed: 0.13, green: 0.10, blue: 0.24, alpha: 1)
        let content = NSView(frame: panel)
        window.contentView = content
        let status = bridge.status
        status.frame = NSRect(x: 18, y: height + 6, width: width - 36, height: 20)
        status.textColor = .white
        status.font = .systemFont(ofSize: 14, weight: .semibold)
        status.lineBreakMode = .byTruncatingTail
        content.addSubview(status)
        content.addSubview(view)
        bridge.pointer.isHidden = true
        content.addSubview(bridge.pointer, positioned: .above, relativeTo: view)
        if interactive {
            window.title = studio ? "QwenDive Studio" : "Venus Live"
            window.backgroundColor = NSColor(srgbRed: 0.06, green: 0.15, blue: 0.19, alpha: 1)
            status.frame = NSRect(x: 24, y: height + 91, width: width - 210, height: 24)
            status.font = .systemFont(ofSize: 15, weight: .semibold)
            status.textColor = NSColor(srgbRed: 0.55, green: 0.92, blue: 0.8, alpha: 1)
            let caption = bridge.caption
            caption.frame = NSRect(x: 24, y: height + 8, width: width - 48, height: 74)
            caption.textColor = .white
            caption.font = .systemFont(ofSize: 19, weight: .medium)
            caption.maximumNumberOfLines = 3
            caption.lineBreakMode = .byWordWrapping
            content.addSubview(caption)
            let control = bridge.control
            control.isEnabled = false
            control.target = bridge
            control.action = #selector(Bridge.toggle)
            control.bezelStyle = .rounded
            control.frame = NSRect(x: width - 182, y: height + 86, width: 166, height: 34)
            content.addSubview(control)
            window.isMovableByWindowBackground = true
        }
        window.ignoresMouseEvents = !interactive
        window.center()
        window.orderFrontRegardless()
        if interactive { app.activate(ignoringOtherApps: true); window.makeKeyAndOrderFront(nil) }
        try await bridge.load(view)
        reply("READY")
        while let line = await Task.detached(operation: { readLine() }).value {
            do { reply(try await bridge.command(line, on: view)) }
            catch { reply("ERROR \(error.localizedDescription)") }
        }
        exit(0)
    } catch {
        reply("ERROR \(error.localizedDescription)")
        exit(1)
    }
}
app.run()
