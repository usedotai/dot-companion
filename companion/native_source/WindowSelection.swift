import Foundation
import CoreGraphics

struct CaptureWindow {
    let id: UInt32
    let bounds: CGRect
    let title: String
}
struct PreferredWindow {
    let bounds: CGRect
    let title: String
}

enum WindowSelection {
    static func near(_ a: CGRect, _ b: CGRect) -> Bool {
        [a.minX-b.minX, a.minY-b.minY, a.width-b.width, a.height-b.height].allSatisfy { abs($0) <= 2 }
    }
    // AX focus order is authoritative. Never choose an arbitrary frontmost
    // same-process surface such as an Electron status strip.
    static func select(_ candidates: [CaptureWindow], preferred: [PreferredWindow]) -> UInt32? {
        for window in preferred {
            let matches = candidates.filter { near($0.bounds, window.bounds) }
            if matches.count == 1 { return matches[0].id }
            let titled = matches.filter { !window.title.isEmpty && $0.title == window.title }
            if titled.count == 1 { return titled[0].id }
            if !matches.isEmpty { return nil }
        }
        // Missing AX metadata is not permission to guess between multiple windows.
        return preferred.isEmpty && candidates.count == 1 ? candidates[0].id : nil
    }
}
