import AppKit
import ApplicationServices
import ScreenCaptureKit

@_silgen_name("DotCompanionFrontPID")
func liveForegroundPID() -> Int32

struct CompanionError: Error, LocalizedError {
    var message: String
    var code: String?
    init(_ message: String, code: String? = nil) { self.message = message; self.code = code }
    var errorDescription: String? { message }
}

@main
struct ComputerHelper {
    static let actions = ["capabilities", "status", "scope", "request_permissions", "apps", "open_app", "accessibility", "screenshot", "click", "type", "key", "scroll", "drag"]
    static let inputActions = ["click", "type", "key", "scroll", "drag"]
    static let source = CGEventSource(stateID: .privateState)
    static let blockedApps = ["com.apple.SecurityAgent", "com.apple.loginwindow", "com.apple.authorizationhost"]

    static func status() -> [String: Any] {
        ["platform": "macos", "backend": "native", "supported": true, "ready": CGPreflightScreenCaptureAccess() && AXIsProcessTrusted(), "permissions": ["screen": CGPreflightScreenCaptureAccess(), "accessibility": AXIsProcessTrusted()], "screen_recording": CGPreflightScreenCaptureAccess(),
         "accessibility": AXIsProcessTrusted(), "actions": actions,
         "permission_model": "macOS grants Screen Recording and Accessibility separately. This helper never resets or bypasses them.",
         "cursor": "Uses the system pointer. Move to a display corner to stop input.",
         "coordinate_system": "Main display logical pixels, top-left origin. Input requires expected_pid from a fresh observation.",
         "helper_path": CommandLine.arguments.first ?? ""]
    }
    static func verifiedStatus() async -> [String: Any] {
        var result = status()
        let screen = CGPreflightScreenCaptureAccess()
        let access = AXIsProcessTrusted()
        var screenState = screen ? "granted" : "not_determined"
        var captured = false
        if screen {
            do {
                let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
                guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) else {
                    throw CompanionError("No screen available")
                }
                let filter = SCContentFilter(display: display, excludingWindows: [])
                let configuration = SCStreamConfiguration()
                configuration.width = 2; configuration.height = 2
                configuration.showsCursor = false
                _ = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: configuration)
                captured = true
            } catch { screenState = "stale_grant" }
        }
        let input = access && CGPreflightPostEventAccess()
        result["ready"] = captured && input
        result["permissions"] = ["screen": captured, "accessibility": input]
        result["permission_states"] = ["screen": screenState, "accessibility": input ? "granted" : access ? "restart_required" : "not_determined"]
        result["capture_verified"] = captured
        result["input_preflight"] = input
        return result
    }

    static func appInfo(_ app: NSRunningApplication?) -> [String: Any] {
        guard let app else { return [:] }
        return ["name": String((app.localizedName ?? "").prefix(300)), "bundle_id": String((app.bundleIdentifier ?? "").prefix(300)), "pid": app.processIdentifier, "launch_time": app.launchDate?.timeIntervalSince1970 as Any? ?? NSNull()]
    }
    static func identity(_ p: [String: Any]) throws -> [String: Any] {
        if p.keys.contains("expected_pid") {
            let pid = try expectedPID(p)
            guard let app = NSRunningApplication(processIdentifier: pid), !app.isTerminated,
                  app.activationPolicy == .regular, let bundle = app.bundleIdentifier,
                  !blockedApps.contains(bundle), app.launchDate != nil else { throw CompanionError("The target app is unavailable or protected.") }
            return appInfo(app)
        }
        guard let bundle = p["bundle_id"] as? String, !blockedApps.contains(bundle),
              let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundle),
              let installed = Bundle(url: url), installed.bundleIdentifier == bundle else { throw CompanionError("An installed app bundle_id is required.") }
        if let app = NSRunningApplication.runningApplications(withBundleIdentifier: bundle).first {
            return try identity(["expected_pid": app.processIdentifier])
        }
        return ["bundle_id": bundle, "name": String((installed.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? installed.object(forInfoDictionaryKey: "CFBundleName") as? String ?? bundle).prefix(300)), "pid": NSNull(), "launch_time": NSNull()]
    }
    static func validateScope(_ p: [String: Any], opening: Bool = false) throws {
        guard let scope = p["_app_scope"] as? [String: Any] else { return }
        guard let bundle = scope["bundle_id"] as? String, !blockedApps.contains(bundle) else { throw CompanionError("Invalid app access grant.") }
        if opening {
            guard p["bundle_id"] as? String == bundle else { throw CompanionError("This task does not have access to that app.") }
            if scope["pid"] is NSNull || scope["pid"] == nil { return }
        }
        guard let pid = scope["pid"] as? NSNumber, CFGetTypeID(pid) != CFBooleanGetTypeID(),
              let launched = scope["launch_time"] as? NSNumber,
              let app = NSRunningApplication(processIdentifier: pid.int32Value), !app.isTerminated,
              app.activationPolicy == .regular, app.bundleIdentifier == bundle,
              app.launchDate?.timeIntervalSince1970 == launched.doubleValue else { throw CompanionError("The approved app changed or restarted. Approve app access again.") }
        if !opening { guard (try expectedPID(p)) == pid.int32Value else { throw CompanionError("This task does not have access to that app.") } }
    }
    static func visibleWindowBounds(_ pid: pid_t) -> [CGRect] {
        let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
        return windows.compactMap { row in
            guard (row[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == pid,
                  let rect = row[kCGWindowBounds as String] as? [String: Any] else { return nil }
            return CGRect(dictionaryRepresentation: rect as CFDictionary)
        }
    }
    static func waitForStableWindows(_ p: [String: Any]) async throws {
        guard p["_app_scope"] != nil else { return }
        let pid = try expectedPID(p)
        var previous: [CGRect] = [], unchanged = 0
        for _ in 0..<25 {
            try validateScope(p); try checkObservationTarget(p)
            let current = visibleWindowBounds(pid)
            if !current.isEmpty && current == previous { unchanged += 1 } else { unchanged = 0 }
            if unchanged >= 3 { return }
            previous = current
            try await Task.sleep(nanoseconds: 80_000_000)
        }
        throw CompanionError("The approved app's windows are still moving or unavailable. Observe again when they settle.")
    }
    static func checkObservedWindow(_ p: [String: Any], preflight: Bool = true) throws {
        guard let scope = p["_app_scope"] as? [String: Any], let raw = scope["observed_window_bounds"] else { return }
        guard let values = raw as? [Any], values.count == 4 else { throw CompanionError("Invalid observed window bounds.") }
        let valuesD = try values.map { try number($0) }, display = CGDisplayBounds(CGMainDisplayID())
        let expected = CGRect(x: valuesD[0] + display.minX, y: valuesD[1] + display.minY, width: valuesD[2], height: valuesD[3])
        guard expected.width > 0, expected.height > 0, visibleWindowBounds(try expectedPID(p)).contains(expected) else {
            throw CompanionError("The app window changed since the observation. Observe again before sending input.", code: preflight ? "observation_stale" : nil)
        }
    }
    static func checkScopedPoint(_ at: CGPoint, _ p: [String: Any], preflight: Bool = false) throws {
        guard p["_app_scope"] != nil else { return }
        try validateScope(p)
        let pid = try expectedPID(p)
        let owned = visibleWindowBounds(pid).contains { $0.contains(at) }
        guard owned else { throw CompanionError("That point is outside the approved app's visible windows.", code: preflight ? "point_outside_app" : nil) }
        let system = AXUIElementCreateSystemWide(); AXUIElementSetMessagingTimeout(system, 0.2)
        var element: AXUIElement?, owner: pid_t = 0
        guard AXUIElementCopyElementAtPosition(system, Float(at.x), Float(at.y), &element) == .success,
              let element, AXUIElementGetPid(element, &owner) == .success, owner == pid else { throw CompanionError("That point belongs to another app or cannot be verified.") }
    }
    static func front() -> NSRunningApplication? {
        // Query the live Process Manager state: NSWorkspace's KVO properties
        // can remain cached until the main AppKit run loop advances in a CLI.
        var pid: pid_t = liveForegroundPID()
        if pid > 0 {
            return NSRunningApplication(processIdentifier: pid)
        }
        // AX provides a second live source; never fall back to a cached PID.
        if AXIsProcessTrusted() {
            let system = AXUIElementCreateSystemWide()
            AXUIElementSetMessagingTimeout(system, 0.2)
            var focused: CFTypeRef?
            guard AXUIElementCopyAttributeValue(system, kAXFocusedApplicationAttribute as CFString, &focused) == .success,
                  let focused, CFGetTypeID(focused) == AXUIElementGetTypeID() else { return nil }
            guard AXUIElementGetPid(focused as! AXUIElement, &pid) == .success, pid > 0 else { return nil }
            return NSRunningApplication(processIdentifier: pid)
        }
        return nil
    }
    static func expectedPID(_ parameters: [String: Any]) throws -> pid_t {
        guard let value = parameters["expected_pid"] as? NSNumber, CFGetTypeID(value) != CFBooleanGetTypeID(), value.doubleValue.isFinite,
              value.doubleValue.rounded() == value.doubleValue, value.doubleValue > 0, value.doubleValue <= Double(Int32.max) else {
            throw CompanionError("Input requires expected_pid from a fresh screenshot or accessibility observation.")
        }
        return value.int32Value
    }
    static func restoreTarget(_ parameters: [String: Any]) async throws {
        guard let flag = parameters["restore_target"] else { return }
        guard let boolean = flag as? NSNumber, CFGetTypeID(boolean) == CFBooleanGetTypeID() else { throw CompanionError("restore_target must be true or false.") }
        guard boolean.boolValue else { return }
        let pid = try expectedPID(parameters)
        guard let target = NSRunningApplication(processIdentifier: pid), !target.isTerminated else { throw CompanionError("The observed app is no longer running. Observe again.") }
        guard !blockedApps.contains(target.bundleIdentifier ?? ""), target.activationPolicy == .regular else { throw CompanionError("Only the observed regular app can be restored. System authentication must be completed locally.") }
        guard let current = front() else { throw CompanionError("Could not identify the active app. No app was activated and no input was sent.") }
        guard !blockedApps.contains(current.bundleIdentifier ?? "") else { throw CompanionError("Complete the system authentication prompt locally before continuing.") }
        if current.processIdentifier == pid { return }
        var requested = false
        if AXIsProcessTrusted() {
            let application = AXUIElementCreateApplication(pid)
            AXUIElementSetMessagingTimeout(application, 0.3)
            requested = AXUIElementSetAttributeValue(application, kAXFrontmostAttribute as CFString, kCFBooleanTrue) == .success
        }
        // Normal activation remains a fallback for apps without AXFrontmost.
        // The deprecated ignoringOtherApps flag has no effect on macOS 14+.
        if !requested { requested = target.activate(options: []) }
        guard requested else { throw CompanionError("Could not restore the approved target app.") }
        for _ in 0..<40 {
            if front()?.processIdentifier == pid { return }
            try await Task.sleep(nanoseconds: 50_000_000)
        }
        throw CompanionError("The approved target app did not become active. No input was sent.")
    }
    static func checkObservationTarget(_ parameters: [String: Any]) throws {
        guard parameters.keys.contains("expected_pid") else { return }
        let expected = try expectedPID(parameters)
        guard let app = front(), app.processIdentifier == expected else {
            throw CompanionError("The foreground app does not match expected_pid. Observe the intended app or explicitly approve restore_target before capturing it.")
        }
        guard !blockedApps.contains(app.bundleIdentifier ?? "") else { throw CompanionError("System authentication UI is not inspected.") }
    }
    static func checkFocus(_ parameters: [String: Any]) throws {
        try validateScope(parameters)
        guard AXIsProcessTrusted() else { throw CompanionError("Enable Accessibility for the Companion helper in System Settings.") }
        let expected = try expectedPID(parameters)
        guard let app = front(), app.processIdentifier == expected else { throw CompanionError("The foreground app changed. Observe again before sending input.") }
        guard !blockedApps.contains(app.bundleIdentifier ?? "") else { throw CompanionError("System authentication controls must be completed locally by the user.") }
        if let location = CGEvent(source: nil)?.location {
            let b = CGDisplayBounds(CGMainDisplayID())
            if (location.x <= b.minX + 2 || location.x >= b.maxX - 2) && (location.y <= b.minY + 2 || location.y >= b.maxY - 2) {
                throw CompanionError("Input stopped because the pointer is in a display corner.")
            }
        }
    }
    static func number(_ value: Any?) throws -> Double {
        guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(), n.doubleValue.isFinite else { throw CompanionError("Expected a finite coordinate.") }
        return n.doubleValue
    }
    static func point(_ p: [String: Any], _ x: String = "x", _ y: String = "y") throws -> CGPoint {
        let b = CGDisplayBounds(CGMainDisplayID()), px = try number(p[x]), py = try number(p[y])
        guard px >= 0, py >= 0, px < b.width, py < b.height else { throw CompanionError("Coordinate is outside the main display.") }
        return CGPoint(x: b.minX + px, y: b.minY + py)
    }
    static func event(_ type: CGEventType, _ at: CGPoint, _ button: CGMouseButton = .left) throws {
        guard let e = CGEvent(mouseEventSource: source, mouseType: type, mouseCursorPosition: at, mouseButton: button) else { throw CompanionError("Could not construct input event.") }
        e.setIntegerValueField(.mouseEventClickState, value: 1)
        e.post(tap: .cghidEventTap)
    }
    static func move(_ from: CGPoint, _ to: CGPoint, _ p: [String: Any], _ drag: Bool = false) async throws {
        let bounds = CGDisplayBounds(CGMainDisplayID())
        if p["_app_scope"] != nil && !drag {
            try checkFocus(p); try checkScopedPoint(to, p); try event(.mouseMoved, to)
            try await Task.sleep(nanoseconds: 50_000_000); return
        }
        let frames = drag ? 30 : 12
        for i in 1...frames {
            try checkFocus(p)
            guard bounds == CGDisplayBounds(CGMainDisplayID()) else { throw CompanionError("Display changed. Observe again.") }
            let t = Double(i) / Double(frames), eased = drag ? t : t*t*(3-2*t)
            let point = CGPoint(x: from.x + (to.x-from.x)*eased, y: from.y + (to.y-from.y)*eased)
            try checkScopedPoint(point, p)
            try event(drag ? .leftMouseDragged : .mouseMoved, point)
            try await Task.sleep(nanoseconds: 12_000_000)
        }
    }
    static func attribute(_ element: AXUIElement, _ key: String) -> CFTypeRef? {
        var result: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, key as CFString, &result) == .success else { return nil }
        return result
    }
    static func accessibility(_ parameters: [String: Any]) throws -> [String: Any] {
        guard AXIsProcessTrusted(), let app = front() else { throw CompanionError("Enable Accessibility to inspect the foreground app.") }
        guard !blockedApps.contains(app.bundleIdentifier ?? "") else { throw CompanionError("System authentication UI is not inspected.") }
        if parameters.keys.contains("expected_pid"), app.processIdentifier != (try expectedPID(parameters)) { throw CompanionError("The foreground app does not match expected_pid. Observe again.") }
        if app.bundleIdentifier == "org.freecad.FreeCAD" { return ["foreground": appInfo(app), "elements": [], "note": "Use screenshot observations for this app."] }
        let root = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetMessagingTimeout(root, 0.2)
        var windows = attribute(root, kAXWindowsAttribute) as? [AXUIElement] ?? []
        if let focused = attribute(root, kAXFocusedWindowAttribute) ?? attribute(root, kAXMainWindowAttribute), CFGetTypeID(focused) == AXUIElementGetTypeID() {
            windows.insert(focused as! AXUIElement, at: 0)
        }
        var queue: [(AXUIElement, Int)] = windows.map { ($0, 0) } + [(root, 0)], index = 0, rows: [[String: Any]] = []
        var visited: [AXUIElement] = []
        var rowBytes = 0, sizeTruncated = false
        let deadline = Date().addingTimeInterval(2)
        while index < queue.count && index < 500 && Date() < deadline {
            let (node, depth) = queue[index]; index += 1
            if visited.contains(where: { CFEqual($0, node) }) { continue }
            visited.append(node)
            var owner: pid_t = 0
            guard AXUIElementGetPid(node, &owner) == .success, owner == app.processIdentifier else { continue }
            let role = attribute(node, kAXRoleAttribute) as? String ?? ""
            let subrole = attribute(node, kAXSubroleAttribute) as? String ?? ""
            if subrole == kAXSecureTextFieldSubrole { continue }
            let title = attribute(node, kAXTitleAttribute) as? String ?? attribute(node, kAXDescriptionAttribute) as? String ?? ""
            var row: [String: Any] = ["role": role, "label": String(title.prefix(300))]
            if let value = attribute(node, kAXValueAttribute) as? String { row["value"] = String(value.prefix(500)) }
            if let position = attribute(node, kAXPositionAttribute), let size = attribute(node, kAXSizeAttribute), CFGetTypeID(position) == AXValueGetTypeID(), CFGetTypeID(size) == AXValueGetTypeID() {
                var origin = CGPoint.zero, dimension = CGSize.zero
                if AXValueGetValue(position as! AXValue, .cgPoint, &origin), AXValueGetValue(size as! AXValue, .cgSize, &dimension) {
                    let b = CGDisplayBounds(CGMainDisplayID())
                    row["bounds"] = [origin.x-b.minX, origin.y-b.minY, dimension.width, dimension.height]
                }
            }
            if !title.isEmpty || row["value"] != nil || role == kAXButtonRole {
                let size = try JSONSerialization.data(withJSONObject: row).count + 1
                if rowBytes + size > 75_000 { sizeTruncated = true; break }
                rows.append(row); rowBytes += size
            }
            if depth < 10, let children = attribute(node, kAXChildrenAttribute) as? [AXUIElement] { queue.insert(contentsOf: children.prefix(100).map { ($0, depth+1) }, at: index) }
        }
        try validateScope(parameters)
        guard front()?.processIdentifier == app.processIdentifier else { throw CompanionError("The foreground app changed during accessibility observation. Observe again.") }
        return ["foreground": appInfo(app), "expected_pid": app.processIdentifier, "elements": rows, "window_roots": windows.count, "nodes_visited": index,
                "truncated": sizeTruncated || index < queue.count, "coordinate_system": "Main display logical pixels, top-left origin"]
    }
    static func run(_ request: [String: Any]) async throws -> [String: Any] {
        guard let action = request["action"] as? String, (actions.contains(action) || action == "validate_point") else { throw CompanionError("Unknown desktop action.") }
        var p = request["parameters"] as? [String: Any] ?? [:]
        p.removeValue(forKey: "_app_scope")
        if let scope = request["app_scope"] {
            guard let scope = scope as? [String: Any] else { throw CompanionError("Invalid app access grant.") }
            p["_app_scope"] = scope
            try validateScope(p, opening: action == "open_app")
        }
        if action == "validate_point" {
            guard p["_app_scope"] != nil else { throw CompanionError("Point validation requires an approved app scope.") }
            try checkObservationTarget(p)
            if p["settle"] as? Bool == true { try await waitForStableWindows(p) }
            try checkObservedWindow(p)
            let at = try point(p), pid = try expectedPID(p)
            let windows = visibleWindowBounds(pid).map { [$0.minX, $0.minY, $0.width, $0.height] }
            do { try checkScopedPoint(at, p); return ["point_valid": true, "owned_window_bounds": windows] }
            catch { return ["point_valid": false, "owned_window_bounds": windows, "error": error.localizedDescription] }
        }
        if action == "scope" { return try identity(p) }
        if action == "capabilities" { return status() }
        if action == "status" { return await verifiedStatus() }
        if action == "request_permissions" {
            guard let permission = p["permission"] as? String, ["accessibility", "screen_recording", "screen"].contains(permission) else { throw CompanionError("Choose accessibility or screen_recording.") }
            if permission == "accessibility" {
                _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
            } else { _ = CGRequestScreenCaptureAccess() }
            let pane = permission == "accessibility" ? "Privacy_Accessibility" : "Privacy_ScreenCapture"
            if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?" + pane) { NSWorkspace.shared.open(url) }
            return await verifiedStatus()
        }
        if action == "apps" {
            return ["apps": NSWorkspace.shared.runningApplications.filter { $0.activationPolicy == .regular }.map { appInfo($0) }, "foreground": appInfo(front())]
        }
        if action == "open_app" {
            guard let current = front(), !blockedApps.contains(current.bundleIdentifier ?? "") else { throw CompanionError("Complete system authentication locally before opening an app.") }
            guard let id = p["bundle_id"] as? String, !blockedApps.contains(id), let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: id) else { throw CompanionError("An installed app bundle_id is required.") }
            let configuration = NSWorkspace.OpenConfiguration(); configuration.activates = true
            let app = try await NSWorkspace.shared.openApplication(at: url, configuration: configuration)
            return ["opened": appInfo(app), "verification": "Observe the screen to verify the result."]
        }
        if inputActions.contains(action) || action == "accessibility" || action == "screenshot" { try await restoreTarget(p) }
        if inputActions.contains(action) { try await waitForStableWindows(p); try await Task.sleep(nanoseconds: 150_000_000); try checkFocus(p); try checkObservedWindow(p) }
        if action == "accessibility" || action == "screenshot" { try checkObservationTarget(p) }
        if action == "accessibility" { return try accessibility(p) }
        if action == "screenshot" {
            guard CGPreflightScreenCaptureAccess() else { throw CompanionError("Enable Screen Recording for the Companion helper, then retry. The helper does not request it implicitly.") }
            guard let path = request["screenshot_path"] as? String else { throw CompanionError("Missing screenshot output path.") }
            guard #available(macOS 14.0, *) else { throw CompanionError("Native screenshots require macOS 14 or newer.") }
            guard let observedApp = front(), !blockedApps.contains(observedApp.bundleIdentifier ?? "") else { throw CompanionError("System authentication UI is not captured.") }
            let observedPID = observedApp.processIdentifier
            if p.keys.contains("expected_pid"), observedPID != (try expectedPID(p)) { throw CompanionError("The foreground app does not match expected_pid. Observe again.") }
            // Activation and the window server settle independently; inspect only the approved PID.
            try await waitForStableWindows(p)
            try checkObservationTarget(p)
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) else { throw CompanionError("Main display unavailable.") }
            let bounds = CGDisplayBounds(display.displayID), config = SCStreamConfiguration()
            config.showsCursor = false; config.capturesAudio = false; config.captureResolution = .nominal
            config.scalesToFit = true
            let filter: SCContentFilter
            var captureBounds = bounds
            var capturedWindow: SCWindow?
            if p["_app_scope"] != nil {
                try validateScope(p)
                let owned = content.windows.filter { $0.owningApplication?.processID == observedPID && $0.isOnScreen && $0.windowLayer == 0 && $0.frame.width > 1 && $0.frame.height > 1 }
                // The window server lists windows front-to-back. Selecting an owned window
                // prevents other apps or the desktop from entering an app-scoped image.
                let ordered = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
                let ids = ordered.compactMap { ($0[kCGWindowNumber as String] as? NSNumber)?.uint32Value }
                guard let window = ids.compactMap({ id in owned.first(where: { $0.windowID == id }) }).first else { throw CompanionError("The approved app has no visible window to capture.") }
                capturedWindow = window; captureBounds = window.frame
                filter = SCContentFilter(desktopIndependentWindow: window)
                config.ignoreShadowsSingleWindow = true
            } else {
                filter = SCContentFilter(display: display, excludingWindows: [])
                config.ignoreShadowsDisplay = true
            }
            let pixelScale = min(2.0, 1600.0 / max(captureBounds.width, captureBounds.height))
            config.width = max(1, Int((captureBounds.width * pixelScale).rounded()))
            config.height = max(1, Int((captureBounds.height * pixelScale).rounded()))
            let image: CGImage
            do {
                image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
            } catch {
                let failure = error as NSError
                if failure.domain == SCStreamErrorDomain && failure.code == -3811 {
                    try validateScope(p)
                    guard CGPreflightScreenCaptureAccess(), front()?.processIdentifier == observedPID else { throw CompanionError("Screen permission or app focus changed. Review access again.") }
                    throw CompanionError("Screen capture is temporarily unavailable (capture engine error -3811). No image was captured. Use a fresh accessibility observation if sufficient, or ask the user to restore screen capture.", code: "capture_unavailable")
                }
                throw error
            }
            guard let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else { throw CompanionError("Could not encode screenshot.") }
            guard front()?.processIdentifier == observedPID else { throw CompanionError("The foreground app changed during screenshot capture. Observe again.") }
            try validateScope(p)
            if let window = capturedWindow {
                let current = CGWindowListCopyWindowInfo([.optionIncludingWindow], window.windowID) as? [[String: Any]] ?? []
                guard let row = current.first,
                      (row[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == observedPID,
                      let rectangle = row[kCGWindowBounds as String] as? [String: Any],
                      let currentBounds = CGRect(dictionaryRepresentation: rectangle as CFDictionary),
                      currentBounds.equalTo(captureBounds) else { throw CompanionError("The app window moved during capture. Observe again before using coordinates.") }
            }
            try data.write(to: URL(fileURLWithPath: path), options: .atomic)
            let originX = captureBounds.minX - bounds.minX, originY = captureBounds.minY - bounds.minY
            return ["display_width": Int(bounds.width), "display_height": Int(bounds.height), "image_width": image.width, "image_height": image.height,
                    "expected_pid": observedPID, "foreground": appInfo(observedApp), "capture_scope": p["_app_scope"] != nil ? "app" : "display",
                    "capture_bounds": [originX, originY, captureBounds.width, captureBounds.height],
                    "image_to_display": ["origin_x": originX, "origin_y": originY, "scale_x": captureBounds.width / Double(image.width), "scale_y": captureBounds.height / Double(image.height)],
                    "coordinate_system": "Main display logical pixels. Convert image pixel (u,v): x=origin_x+u*scale_x, y=origin_y+v*scale_y using image_to_display."]

        }
        try checkFocus(p)
        if action == "click" {
            let target = try point(p), button = p["button"] as? String ?? "left"
            guard ["left", "right", "middle"].contains(button) else { throw CompanionError("Unknown mouse button.") }
            try checkScopedPoint(target, p, preflight: true)
            try await move(CGEvent(source: nil)?.location ?? target, target, p)
            let mouse: CGMouseButton = button == "right" ? .right : button == "middle" ? .center : .left
            let down: CGEventType = button == "right" ? .rightMouseDown : button == "middle" ? .otherMouseDown : .leftMouseDown
            let up: CGEventType = button == "right" ? .rightMouseUp : button == "middle" ? .otherMouseUp : .leftMouseUp
            try checkFocus(p); try checkObservedWindow(p, preflight: false); try checkScopedPoint(target, p); try event(down, target, mouse)
            try await Task.sleep(nanoseconds: 40_000_000)
            try event(up, target, mouse)
        } else if action == "drag" {
            let start = try point(p), end = try point(p, "to_x", "to_y")
            try await move(CGEvent(source: nil)?.location ?? start, start, p)
            try checkScopedPoint(start, p); try checkScopedPoint(end, p)
            try event(.leftMouseDown, start)
            defer { try? event(.leftMouseUp, CGEvent(source: nil)?.location ?? start) }
            try await move(start, end, p, true)
        } else if action == "type" {
            guard let text = p["text"] as? String, text.count <= 4000 else { throw CompanionError("Text must be at most 4000 characters.") }
            // One Unicode scalar per event avoids splitting surrogate pairs.
            for scalar in text.unicodeScalars {
                try checkFocus(p)
                let chunk = Array(String(scalar).utf16)
                for down in [true, false] {
                    guard let event = CGEvent(keyboardEventSource: source, virtualKey: 0, keyDown: down) else { throw CompanionError("Could not construct text event.") }
                    event.keyboardSetUnicodeString(stringLength: chunk.count, unicodeString: chunk)
                    event.post(tap: .cghidEventTap)
                }
            }
        } else if action == "key" {
            let codes: [String: CGKeyCode] = ["a":0,"s":1,"d":2,"f":3,"h":4,"g":5,"z":6,"x":7,"c":8,"v":9,"b":11,"q":12,"w":13,"e":14,"r":15,"y":16,"t":17,"1":18,"2":19,"3":20,"4":21,"6":22,"5":23,"9":25,"7":26,"8":28,"0":29,"o":31,"u":32,"i":34,"p":35,"l":37,"j":38,"k":40,"n":45,"m":46,"enter":36,"return":36,"tab":48,"space":49,"backspace":51,"delete":51,"escape":53,"esc":53,"left":123,"right":124,"up":126,"down":125,"home":115,"end":119,"pageup":116,"pagedown":121]
            let modifiers: [String: CGEventFlags] = ["cmd":.maskCommand,"command":.maskCommand,"ctrl":.maskControl,"control":.maskControl,"alt":.maskAlternate,"option":.maskAlternate,"shift":.maskShift]
            guard let keys = p["keys"] as? [String], keys.count >= 1, keys.count <= 4, let last = keys.last, let code = codes[last.lowercased()] else { throw CompanionError("Invalid key sequence.") }
            var flags: CGEventFlags = []
            for key in keys.dropLast() { guard let flag = modifiers[key.lowercased()] else { throw CompanionError("Modifiers must precede the key.") }; flags.insert(flag) }
            if p["_app_scope"] != nil {
                let key = last.lowercased()
                if flags.contains(.maskControl) || flags.contains(.maskAlternate) || (flags.contains(.maskCommand) && !["a", "c", "v", "x", "z", "s", "o", "n", "w", "f", "p", "r", "l"].contains(key)) {
                    throw CompanionError("Global shortcuts require a separate one-action approval.")
                }
            }
            for down in [true, false] {
                guard let e = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: down) else { throw CompanionError("Could not construct key event.") }
                e.flags = flags; e.post(tap: .cghidEventTap)
            }
        } else if action == "scroll" {
            if p["_app_scope"] != nil {
                guard let location = CGEvent(source: nil)?.location else { throw CompanionError("Pointer location unavailable.") }
                try checkScopedPoint(location, p)
            }
            let amount = try number(p["amount"])
            guard amount.rounded() == amount, abs(amount) <= 20 else { throw CompanionError("Scroll amount must be an integer between -20 and 20.") }
            guard let e = CGEvent(scrollWheelEvent2Source: source, units: .line, wheelCount: 1, wheel1: Int32(amount), wheel2: 0, wheel3: 0) else { throw CompanionError("Could not construct scroll event.") }
            e.post(tap: .cghidEventTap)
        }
        try await Task.sleep(nanoseconds: 80_000_000)
        return ["performed": action, "verification": "Observe the screen again to verify the result."]
    }
    static func main() async {
        do {
            let data = FileHandle.standardInput.readDataToEndOfFile()
            guard data.count <= 1_000_000, let request = try JSONSerialization.jsonObject(with: data) as? [String: Any] else { throw CompanionError("Invalid native request.") }
            let result = try await run(request)
            let encoded = try JSONSerialization.data(withJSONObject: result, options: [.sortedKeys])
            FileHandle.standardOutput.write(encoded)
        } catch {
            var result: [String: Any] = ["error": error.localizedDescription]
            if let error = error as? CompanionError, let code = error.code { result["code"] = code; result["performed"] = false }
            let encoded = try! JSONSerialization.data(withJSONObject: result)
            FileHandle.standardOutput.write(encoded)
        }
    }
}
