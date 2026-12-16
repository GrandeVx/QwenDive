#!/usr/bin/env swift
import AppKit

// An interpreted script has no app bundle of its own for TCC usage descriptions.
// Leave audio capture entirely to the user's macOS Dictation shortcut.
guard CommandLine.arguments.count == 1 else {
    fputs("Uso: swift mac/dictate.swift\n", stderr)
    exit(2)
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let dialog = NSAlert()
dialog.messageText = "Qual è l’obiettivo?"
dialog.informativeText = """
Scrivi l’obiettivo oppure usa la scorciatoia di Dettatura di macOS con la lingua italiana. Termina la dettatura e controlla il testo prima di confermare.

La dettatura di macOS potrebbe inviare audio ad Apple. Per restare offline, usa la tastiera.
"""
let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 420, height: 26))
field.usesSingleLineMode = true
field.placeholderString = "Es. Mostra le fatture scadute di marzo"
dialog.accessoryView = field
dialog.addButton(withTitle: "Conferma")
dialog.addButton(withTitle: "Annulla").keyEquivalent = "\u{1b}"
dialog.window.initialFirstResponder = field
app.activate(ignoringOtherApps: true)

fputs("In attesa di conferma nella finestra dell’obiettivo…\n", stderr)
guard dialog.runModal() == .alertFirstButtonReturn else {
    fputs("Operazione annullata.\n", stderr)
    exit(1)
}
let goal = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
guard !goal.isEmpty else {
    fputs("Obiettivo vuoto.\n", stderr)
    exit(2)
}
print(goal)
