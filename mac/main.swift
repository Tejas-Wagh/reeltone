// Reeltone for Mac: a window around app.py, which runs only while this app is open.
import Cocoa
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private let files = FileManager.default
    private lazy var downloads = files.homeDirectoryForCurrentUser
        .appendingPathComponent("Reeltone", isDirectory: true)
    private lazy var log = files.urls(for: .libraryDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Logs/Reeltone.log")

    private lazy var support = files.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Reeltone", isDirectory: true)

    private var window: NSWindow!
    private var web: WKWebView!
    private let server = Process()
    private let serverInput = Pipe()  // closing this, even in a crash, stops the server
    private var received = ""
    private var address: URL?
    private var quitting = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        buildWindow()
        startServer()
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        quitting = true
        try? serverInput.fileHandleForWriting.close()
    }

    // MARK: Server

    private func startServer() {
        guard let resources = Bundle.main.resourceURL,
              files.fileExists(atPath: resources.appendingPathComponent("launch.py").path) else {
            return fail("The app is incomplete. Please download it again.")
        }
        try? files.createDirectory(at: log.deletingLastPathComponent(), withIntermediateDirectories: true)
        files.createFile(atPath: log.path, contents: nil)

        // Everything the converter needs is inside the app; -I and PATH keep other installs out of it.
        server.executableURL = resources.appendingPathComponent("python/bin/python3")
        server.arguments = ["-I", "-B", resources.appendingPathComponent("launch.py").path, "--mac-app"]
        server.environment = ProcessInfo.processInfo.environment.merging([
            "PATH": resources.appendingPathComponent("bin").path + ":/usr/bin:/bin:/usr/sbin:/sbin",
            "REELTONE_DOWNLOADS": downloads.path,
            "REELTONE_SUPPORT": support.path,
        ]) { $1 }
        let output = Pipe()
        server.standardInput = serverInput
        server.standardOutput = output
        server.standardError = (try? FileHandle(forWritingTo: log)) ?? FileHandle.nullDevice

        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil; return }
            let text = String(decoding: data, as: UTF8.self)
            DispatchQueue.main.async { self?.read(text) }
        }
        server.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async { self?.serverStopped() }
        }
        do { try server.run() } catch { fail(error.localizedDescription) }
    }

    private func read(_ text: String) {
        guard address == nil else { return }
        received += text
        for line in received.split(separator: "\n", omittingEmptySubsequences: false).dropLast()
        where line.hasPrefix("READY ") {
            guard let url = URL(string: String(line.dropFirst(6))) else { continue }
            address = url
            web.load(URLRequest(url: url))
            return
        }
    }

    private func serverStopped() {
        guard !quitting else { return }
        let details = (try? String(contentsOf: log, encoding: .utf8)) ?? ""
        fail(details.isEmpty ? "The converter stopped unexpectedly." : String(details.suffix(600)))
    }

    private func fail(_ message: String) {
        let alert = NSAlert()
        alert.alertStyle = .critical
        alert.messageText = "Reeltone can't run"
        alert.informativeText = message
        alert.addButton(withTitle: "Quit")
        alert.runModal()
        NSApp.terminate(nil)
    }

    // MARK: Window

    private func buildWindow() {
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name: "reveal")
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.underPageBackgroundColor = .windowBackgroundColor

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 680, height: 700),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Reeltone"
        window.isReleasedWhenClosed = false
        window.contentMinSize = NSSize(width: 360, height: 480)
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("Main")
        window.makeKeyAndOrderFront(nil)
    }

    /// Keeps the window on Reeltone's own page.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        let url = action.request.url
        decisionHandler(url?.host == address?.host && url?.port == address?.port ? .allow : .cancel)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let name = message.body as? String else { return }
        let file = downloads.appendingPathComponent((name as NSString).lastPathComponent)
        if files.fileExists(atPath: file.path) {
            NSWorkspace.shared.activateFileViewerSelecting([file])
        } else {
            openDownloads()
        }
    }

    @objc private func openDownloads() {
        try? files.createDirectory(at: downloads, withIntermediateDirectories: true)
        NSWorkspace.shared.open(downloads)
    }

    // MARK: Menu (also what makes copy and paste shortcuts work)

    private func buildMenu() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [NSMenuItem]) {
            let holder = NSMenuItem()
            holder.submenu = NSMenu(title: title)
            items.forEach { holder.submenu!.addItem($0) }
            bar.addItem(holder)
        }
        func item(_ title: String, _ action: Selector, _ key: String = "") -> NSMenuItem {
            NSMenuItem(title: title, action: action, keyEquivalent: key)
        }
        let open = item("Open Reeltone Folder", #selector(openDownloads), "o")
        open.target = self
        menu("Reeltone", [
            item("About Reeltone", #selector(NSApplication.orderFrontStandardAboutPanel(_:))),
            .separator(),
            item("Hide Reeltone", #selector(NSApplication.hide(_:)), "h"),
            item("Quit Reeltone", #selector(NSApplication.terminate(_:)), "q"),
        ])
        menu("File", [open, .separator(), item("Close", #selector(NSWindow.performClose(_:)), "w")])
        menu("Edit", [
            item("Undo", Selector(("undo:")), "z"),
            item("Redo", Selector(("redo:")), "Z"),
            .separator(),
            item("Cut", #selector(NSText.cut(_:)), "x"),
            item("Copy", #selector(NSText.copy(_:)), "c"),
            item("Paste", #selector(NSText.paste(_:)), "v"),
            item("Select All", #selector(NSText.selectAll(_:)), "a"),
        ])
        menu("Window", [item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m")])
        NSApp.mainMenu = bar
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
