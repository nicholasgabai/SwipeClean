import Foundation

private struct ReviewError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

struct Entry: Identifiable {
    let url: URL
    let folder: Bool
    let size: Int
    let modified: Date?
    let identity: AnyHashable?
    var id: URL { url }
    var name: String { url.lastPathComponent }
}

final class FolderAccess {
    let root: URL
    private let fm = FileManager.default
    private let binName = "SwipeClean Review Bin"
    private let marker = ".swipeclean-bin-v1"
    private let keys: Set<URLResourceKey> = [.isDirectoryKey, .isRegularFileKey, .isSymbolicLinkKey,
        .isPackageKey, .isHiddenKey, .fileSizeKey, .contentModificationDateKey, .fileResourceIdentifierKey]

    private let scoped: Bool
    #if REVIEW_FIXTURES
    init(fixtureDirectory: URL) {
        root = fixtureDirectory
        scoped = false
    }
    #endif

    init(_ url: URL) throws {
        if url.pathComponents.contains(where: { $0 == "SwipeClean Review Bin" ||
            ["photoslibrary","photolibrary","app","bundle"].contains(($0 as NSString).pathExtension.lowercased()) }) {
            throw ReviewError(message: "Choose an ordinary Files folder.")
        }
        guard url.startAccessingSecurityScopedResource() else {
            throw ReviewError(message: "Access expired. Choose this folder again in Files.")
        }
        root = url
        scoped = true
    }

    deinit { if scoped { root.stopAccessingSecurityScopedResource() } }

    private func childPath(_ url: URL) throws -> [String] {
        let base = root.standardizedFileURL.pathComponents
        let parts = url.standardizedFileURL.pathComponents
        guard parts.starts(with: base) else { throw ReviewError(message: "Choose a location inside the selected folder.") }
        return Array(parts.dropFirst(base.count))
    }

    private func check(_ url: URL, allowBin: Bool = false) throws {
        let parts = try childPath(url)
        var current = root
        for part in parts {
            current.appendPathComponent(part)
            let values = try current.resourceValues(forKeys: keys)
            if part.hasPrefix(".") || values.isHidden == true || values.isSymbolicLink == true ||
                values.isPackage == true || ["photoslibrary","app","bundle","photolibrary"].contains(current.pathExtension.lowercased()) ||
                (!allowBin && parts.first == binName) {
                throw ReviewError(message: "This item is protected.")
            }
        }
    }

    private func read<T>(_ url: URL, _ body: (URL) throws -> T) throws -> T {
        var error: NSError?
        var result: Result<T, Error>?
        NSFileCoordinator().coordinate(readingItemAt: url, options: [], error: &error) { actual in
            result = Result { try body(actual) }
        }
        if let error { throw error }
        guard let result else { throw ReviewError(message: "The file provider did not complete the request.") }
        return try result.get()
    }

    private func entry(_ url: URL) throws -> Entry {
        var fresh = url
        fresh.removeAllCachedResourceValues()
        let values = try fresh.resourceValues(forKeys: keys)
        guard values.isDirectory == true || values.isRegularFile == true else {
            throw ReviewError(message: "This item cannot be reviewed.")
        }
        return Entry(url: url, folder: values.isDirectory == true, size: values.fileSize ?? 0,
                     modified: values.contentModificationDate, identity: values.fileResourceIdentifier as? AnyHashable)
    }

    func list(_ folder: URL, inBin: Bool = false) throws -> [Entry] {
        try check(folder, allowBin: inBin)
        return try read(folder) { actual in
            let children = try fm.contentsOfDirectory(at: actual, includingPropertiesForKeys: Array(keys), options: [.skipsHiddenFiles])
            return children.compactMap { url -> Entry? in
                do { try check(url, allowBin: inBin); return try entry(url) } catch { return nil }
            }.sorted { a, b in
                if a.folder != b.folder { return a.folder }
                return a.name.localizedStandardCompare(b.name) == .orderedAscending
            }
        }
    }

    private func verify(_ item: Entry, inBin: Bool = false) throws {
        try check(item.url, allowBin: inBin)
        let actual = try entry(item.url)
        guard actual.folder == item.folder, actual.identity == item.identity,
              actual.size == item.size, actual.modified == item.modified else {
            throw ReviewError(message: "The item changed. Refresh this folder.")
        }
    }

    func previewSelectedFile() throws -> URL {
        let properties = try root.resourceValues(forKeys: keys)
        guard properties.isRegularFile == true, properties.isSymbolicLink != true, properties.isPackage != true else {
            throw ReviewError(message: "Choose an individual file to preview.")
        }
        return try preview(entry(root))
    }

    func preview(_ item: Entry) throws -> URL {
        try read(item.url) { actual in
            try verify(item)
            let dir = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
            try fm.createDirectory(at: dir, withIntermediateDirectories: false)
            do {
                let copy = dir.appendingPathComponent(item.name)
                try fm.copyItem(at: actual, to: copy)
                return copy
            } catch {
                try? fm.removeItem(at: dir)
                throw error
            }
        }
    }

    func named(_ name: String, in folder: URL) throws -> URL {
        if name.isEmpty || name.hasPrefix(".") || name.contains("/") || name.contains(":") ||
            name.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }) ||
            name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || name == binName {
            throw ReviewError(message: "Enter a single visible name.")
        }
        return folder.appendingPathComponent(name)
    }

    func makeDirectory(_ dest: URL) throws {
        var error: NSError?
        var outcome: Error?
        NSFileCoordinator().coordinate(writingItemAt: dest, options: [], error: &error) { actual in
            do {
                try check(actual.deletingLastPathComponent())
                try fm.createDirectory(at: actual, withIntermediateDirectories: false)
            } catch { outcome = error }
        }
        if let failure = error ?? (outcome as NSError?) { throw failure }
    }

    func move(_ item: Entry, to destination: URL, inBin: Bool = false, toBin: Bool = false) throws {
        var error: NSError?
        var outcome: Error?
        let coordinator = NSFileCoordinator()
        coordinator.coordinate(writingItemAt: item.url, options: .forMoving, writingItemAt: destination,
                               options: [], error: &error) { source, target in
            do {
                try verify(item, inBin: inBin)
                try check(target.deletingLastPathComponent(), allowBin: toBin)
                if item.folder, try !fm.contentsOfDirectory(atPath: source.path).isEmpty {
                    throw ReviewError(message: "Only empty folders can be moved.")
                }
                guard !fm.fileExists(atPath: target.path) else { throw ReviewError(message: "The destination already exists.") }
                try fm.moveItem(at: source, to: target)
                coordinator.item(at: source, didMoveTo: target)
            } catch { outcome = error }
        }
        if let failure = error ?? (outcome as NSError?) { throw failure }
    }

    var bin: URL { root.appendingPathComponent(binName, isDirectory: true) }

    private func validateBin(create: Bool) throws {
        var error: NSError?
        var outcome: Error?
        NSFileCoordinator().coordinate(writingItemAt: bin, options: [], error: &error) { actual in
            do {
                if !fm.fileExists(atPath: actual.path) && create {
                    try fm.createDirectory(at: actual, withIntermediateDirectories: false)
                    try Data().write(to: actual.appendingPathComponent(marker), options: .withoutOverwriting)
                }
                try check(actual, allowBin: true)
                guard fm.fileExists(atPath: actual.appendingPathComponent(marker).path) else {
                    throw ReviewError(message: "A folder already uses the review bin name. Choose another review root.")
                }
            } catch { outcome = error }
        }
        if let failure = error ?? (outcome as NSError?) { throw failure }
    }

    func remove(_ item: Entry) throws {
        try verify(item)
        try validateBin(create: true)
        // Store the original name under a unique directory. The sidecar records its original parent.
        let slot = bin.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try fm.createDirectory(at: slot, withIntermediateDirectories: false)
        let record = slot.appendingPathComponent(".origin.json")
        do {
            try JSONEncoder().encode(try childPath(item.url)).write(to: record, options: .withoutOverwriting)
            try move(item, to: slot.appendingPathComponent(item.name), toBin: true)
        } catch {
            try? fm.removeItem(at: record)
            _ = rmdir(slot.path)
            throw error
        }
    }

    func removed() throws -> [Entry] {
        guard fm.fileExists(atPath: bin.path) else { return [] }
        try validateBin(create: false)
        return try list(bin, inBin: true).filter { $0.folder && UUID(uuidString: $0.name) != nil }
            .flatMap { try list($0.url, inBin: true) }
    }

    func restore(_ item: Entry) throws {
        try validateBin(create: false)
        let slot = item.url.deletingLastPathComponent()
        let record = slot.appendingPathComponent(".origin.json")
        let metadata = try record.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
        guard metadata.isRegularFile == true, metadata.isSymbolicLink != true, (metadata.fileSize ?? Int.max) < 65536 else {
            throw ReviewError(message: "The restore record is unavailable.")
        }
        let parts = try read(record) { try JSONDecoder().decode([String].self, from: Data(contentsOf: $0)) }
        guard parts.last == item.name else { throw ReviewError(message: "The restore record has changed.") }
        var dest = root
        for part in parts { dest = try named(part, in: dest) }
        try move(item, to: dest, inBin: true)
        try? fm.removeItem(at: record)
        _ = rmdir(slot.path)
    }
}
