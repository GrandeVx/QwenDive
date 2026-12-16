#!/usr/bin/env swift
import AppKit

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let frame = CGRect(x: 0, y: 0, width: 720, height: 450)
let window = NSWindow(contentRect: frame, styleMask: .borderless, backing: .buffered, defer: false)
window.title = "Taccuino"
window.level = .normal
window.ignoresMouseEvents = true
window.backgroundColor = .white
window.appearance = NSAppearance(named: .aqua)
window.center()

let panel = window.contentView!
let blue = NSColor(srgbRed: 0.12, green: 0.32, blue: 0.82, alpha: 1)
let challenge = CommandLine.arguments.contains("--challenge")
let micro = !challenge && CommandLine.arguments.contains("--micro")
let rowCenters: [CGFloat] = [258, 210, 162]

func label(_ text: String, x: CGFloat? = nil, y: CGFloat, font: NSFont, color: NSColor) {
    let field = NSTextField(labelWithString: text)
    field.font = font
    field.textColor = color
    field.sizeToFit()
    field.setFrameOrigin(CGPoint(x: x ?? (frame.width - field.frame.width) / 2, y: y))
    panel.addSubview(field)
}

if micro {
    label("Attività in corso", x: 54, y: 334, font: .systemFont(ofSize: 24, weight: .bold), color: .labelColor)
    let header = NSFont.systemFont(ofSize: 12, weight: .semibold)
    label("Attività", x: 54, y: 294, font: header, color: .secondaryLabelColor)
    label("Stato", x: 398, y: 294, font: header, color: .secondaryLabelColor)
    let rows = [
        ("Preparare il preventivo", "In bozza"),
        ("Verificare le fatture di novembre", "In revisione"),
        ("Aggiornare il report vendite", "In lavorazione")
    ]
    for (y, row) in zip(rowCenters, rows) {
        let line = NSBox(frame: CGRect(x: 54, y: y + 24, width: 612, height: 1))
        line.boxType = .separator
        panel.addSubview(line)
        label(row.0, x: 54, y: y - 9, font: .systemFont(ofSize: 14), color: .labelColor)
        label(row.1, x: 398, y: y - 8, font: .systemFont(ofSize: 13), color: .secondaryLabelColor)
    }
} else {
    let icon = NSImageView(frame: CGRect(x: 322, y: 288, width: 76, height: 76))
    icon.image = NSImage(systemSymbolName: "book.closed.fill", accessibilityDescription: nil)
    icon.imageScaling = .scaleProportionallyUpOrDown
    icon.contentTintColor = blue
    panel.addSubview(icon)
    label("Benvenuto in Taccuino", y: 219, font: .systemFont(ofSize: 34, weight: .bold), color: .labelColor)
    label("Raccogli idee, appunti e liste in un unico posto.", y: 181,
          font: .systemFont(ofSize: 18), color: .secondaryLabelColor)
}

let button = NSButton(title: "Continua", target: nil, action: nil)
button.isBordered = false
func setButtonTitle(_ title: String) {
    button.attributedTitle = NSAttributedString(string: title, attributes: [
        .font: NSFont.systemFont(ofSize: micro ? 12 : 22, weight: .semibold), .foregroundColor: NSColor.white
    ])
}
setButtonTitle("Continua")
button.wantsLayer = true
button.layer?.backgroundColor = blue.cgColor
button.layer?.cornerRadius = micro ? 6 : 13
button.frame = micro ? CGRect(x: 0, y: 0, width: 80, height: 26) : CGRect(x: 0, y: 56, width: 192, height: 60)
button.isHidden = true
panel.addSubview(button)

let sessionCode = Int.random(in: 100000...999999)
var sceneNumber = 0
let sessionLabel = NSTextField(labelWithString: "")
sessionLabel.font = .systemFont(ofSize: 11)
sessionLabel.textColor = .secondaryLabelColor
sessionLabel.frame = CGRect(x: 12, y: 10, width: 180, height: 16)
panel.addSubview(sessionLabel)

window.orderFrontRegardless()
print(window.windowNumber)
fflush(stdout)

let timing = ProcessInfo.processInfo.environment["QWENDIVE_TIMING"] == "1"
let start = ProcessInfo.processInfo.systemUptime
func scene(_ x: CGFloat?, y: CGFloat = 56, title: String = "Continua", event: String = "") {
    button.isHidden = x == nil
    if let x {
        button.setFrameOrigin(CGPoint(x: x, y: y))
        if button.title != title { setButtonTitle(title) }
    }
    var box = "absent"
    if !button.isHidden && button.title == "Continua" {
        let rect = button.frame
        func nx(_ value: CGFloat) -> Int { Int((1000 * value / frame.width).rounded()) }
        func ny(_ value: CGFloat) -> Int { Int((1000 * (frame.height - value) / frame.height).rounded()) }
        box = "visible [\(nx(rect.minX)), \(ny(rect.maxY)), \(nx(rect.maxX)), \(ny(rect.minY))]"
    }
    sceneNumber += 1
    sessionLabel.stringValue = "Sessione \(sessionCode) · \(sceneNumber)/7"
    window.displayIfNeeded()
    let now = ProcessInfo.processInfo.systemUptime
    let time = timing ? "uptime=\(now)" : String(format: "t=%.3fs", now - start)
    print(time, box + (event.isEmpty ? "" : " event=\(event)"))
    fflush(stdout)
}

let scenes: [() -> Void]
if challenge {
    scenes = [
        { scene(nil, event: "empty") },
        { scene(48, title: "Continuo", event: "Continuo") },
        { scene(48, event: "relabel-Continua") },
        {
            let status = NSTextField(labelWithString: "Note salvate")
            status.font = .systemFont(ofSize: 20, weight: .medium)
            status.sizeToFit()
            status.setFrameOrigin(CGPoint(x: 540, y: 386))
            panel.addSubview(status)
            scene(48, event: "status-added")
        },
        { scene(480, event: "moved") },
        { scene(480, title: "Continui", event: "Continui") },
        {
            label("Continua", y: 70, font: .systemFont(ofSize: 28, weight: .bold), color: .labelColor)
            scene(nil, event: "heading-Continua")
        }
    ]
} else if micro {
    scenes = [
        { scene(nil, event: "empty") },
        { scene(586, y: rowCenters[0] - 13, event: "row-1") },
        { scene(nil, event: "empty") },
        { scene(586, y: rowCenters[2] - 13, event: "row-3") },
        { scene(nil, event: "empty") },
        { scene(586, y: rowCenters[1] - 13, event: "row-2") },
        { scene(nil, event: "empty") }
    ]
} else {
    let positions: [CGFloat?] = [nil, 480, nil, 48, nil, 264, nil]
    scenes = positions.map { x in { scene(x) } }
}

scenes[0]()
for (index, draw) in scenes.dropFirst().enumerated() {
    DispatchQueue.main.asyncAfter(deadline: .now() + .seconds(3 + 2 * index)) { draw() }
}
DispatchQueue.main.asyncAfter(deadline: .now() + 16) { app.terminate(nil) }
app.run()
