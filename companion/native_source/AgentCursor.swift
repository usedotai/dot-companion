import AppKit

@MainActor
final class AgentCursor {
    static let shared = AgentCursor()
    private var window: NSWindow?
    private var view: CursorArtwork?
    private(set) var point: CGPoint?
    private var hideTask: Task<Void, Never>?

    func place(_ point: CGPoint, above windowID: Int) {
        if window == nil {
            let panel = NSPanel(contentRect: CGRect(x: 0, y: 0, width: 52, height: 58), styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
            panel.isOpaque = false; panel.backgroundColor = .clear
            panel.ignoresMouseEvents = true; panel.hasShadow = false
            panel.hidesOnDeactivate = false
            panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
            let artwork = CursorArtwork(frame: panel.contentView!.bounds)
            panel.contentView = artwork; window = panel; view = artwork
        }
        hideTask?.cancel()
        let desktopTop = NSScreen.screens.first?.frame.maxY ?? 0
        window?.setFrameOrigin(CGPoint(x: point.x-12, y: desktopTop-point.y-46))
        window?.order(.above, relativeTo: windowID)
        self.point = point
    }
    func pressed(_ down: Bool) { view?.pressed = down; view?.needsDisplay = true }
    func finish() {
        pressed(false)
        hideTask?.cancel()
        hideTask = Task { try? await Task.sleep(nanoseconds: 650_000_000); if !Task.isCancelled { self.window?.orderOut(nil) } }
    }
    func hide() { hideTask?.cancel(); window?.orderOut(nil); point = nil }
}

@MainActor
private final class CursorArtwork: NSView {
    var pressed = false
    override var isFlipped: Bool { true }
    override func draw(_ dirtyRect: NSRect) {
        let path = NSBezierPath()
        path.move(to: NSPoint(x: 12, y: 12)); path.line(to: NSPoint(x: 35, y: 22))
        path.curve(to: NSPoint(x: 35, y: 27), controlPoint1: NSPoint(x: 39, y: 24), controlPoint2: NSPoint(x: 39, y: 26))
        path.line(to: NSPoint(x: 26, y: 29)); path.line(to: NSPoint(x: 22, y: 40))
        path.curve(to: NSPoint(x: 17, y: 39), controlPoint1: NSPoint(x: 20, y: 44), controlPoint2: NSPoint(x: 18, y: 43))
        path.close()
        NSGraphicsContext.saveGraphicsState()
        let shadow = NSShadow(); shadow.shadowColor = NSColor.systemRed.withAlphaComponent(0.35)
        shadow.shadowBlurRadius = pressed ? 13 : 7; shadow.shadowOffset = .zero; shadow.set()
        NSColor(calibratedRed: 0.94, green: pressed ? 0.24 : 0.39, blue: 0.45, alpha: 0.95).setFill(); path.fill()
        NSGraphicsContext.restoreGraphicsState()
        NSColor.white.withAlphaComponent(0.94).setStroke(); path.lineWidth = 1.4; path.stroke()
    }
}
