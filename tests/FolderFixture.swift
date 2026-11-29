import Foundation

@main
struct FolderFixture {
    static func main() throws {
        let manager = FileManager.default
        let root = manager.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try manager.createDirectory(at: root, withIntermediateDirectories: false)
        defer { try? manager.removeItem(at: root) }
        let store = FolderAccess(fixtureDirectory: root)
        let album = try store.named("Album", in: root)
        try store.makeDirectory(album)
        let original = album.appendingPathComponent("Sample.txt")
        try Data("Fixture".utf8).write(to: original)
        let item = try store.list(album)[0]
        let preview = try store.preview(item)
        let data = try Data(contentsOf: preview)
        precondition(data == Data("Fixture".utf8))
        try manager.removeItem(at: preview.deletingLastPathComponent())
        let target = try store.named("Renamed.txt", in: root)
        try store.move(item, to: target)
        let renamed = try store.list(root).first { !$0.folder }!
        try store.remove(renamed)
        let removed = try store.removed()
        precondition(removed.count == 1)
        try Data("Collision".utf8).write(to: target)
        do { try store.restore(removed[0]); fatalError("Restore overwrote a file") } catch {}
        try manager.removeItem(at: target)
        try store.restore(removed[0])
        let restored = try Data(contentsOf: target)
        precondition(restored == data)
        print("Native folder creation, preview, rename, quarantine, collision handling and restore passed.")
    }
}
