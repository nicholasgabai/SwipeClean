import SwiftUI
import QuickLook
import UniformTypeIdentifiers

@main
struct SwipeCleanApp: App {
    var body: some Scene {
        WindowGroup {
            TabView {
                ReviewView().tabItem { Label("Files", systemImage: "folder") }
                PhonePhotos().tabItem { Label("Photos", systemImage: "photo.on.rectangle") }
            }
        }
    }
}

struct ReviewView: View {
    @State private var access: FolderAccess?
    @State private var folder: URL?
    @State private var rows = [Entry]()
    @State private var kept = Set<URL>()
    @State private var later = [URL]()
    @State private var selecting = false
    @State private var selectingFolder = true
    @State private var showingBin = false
    @State private var moving: Entry?
    @State private var removal: Entry?
    @State private var rename: Entry?
    @State private var enteringName = false
    @State private var name = ""
    @State private var preview: URL?
    @State private var snapshot: URL?
    @State private var busy = false
    @State private var message: String?

    var sortedRows: [Entry] {
        if showingBin { return rows }
        let visible = rows.filter { !kept.contains($0.url) && (moving == nil || $0.folder) }
        let positions = Dictionary(uniqueKeysWithValues: later.enumerated().map { ($1, $0) })
        return visible.sorted { a, b in
            let pa = positions[a.url] ?? -1, pb = positions[b.url] ?? -1
            if pa != pb { return pa < pb }
            if a.folder != b.folder { return a.folder }
            return a.name.localizedStandardCompare(b.name) == .orderedAscending
        }
    }

    func work<T>(_ action: @escaping () throws -> T, then: @escaping (T) -> Void) {
        busy = true
        Task { @MainActor in
            do {
                let value = try await Task.detached(priority: .userInitiated) { try action() }.value
                busy = false
                then(value)
            } catch {
                busy = false
                message = error.localizedDescription
            }
        }
    }

    func load(_ path: URL, bin: Bool = false) {
        guard let access else { return }
        work({ try bin ? access.removed() : access.list(path) }) { result in
            folder = path
            showingBin = bin
            rows = result
        }
    }

    func pick(_ result: Result<URL, Error>) {
        do {
            let selection = try FolderAccess(result.get())
            if !selectingFolder {
                work({ try selection.previewSelectedFile() }) { copy in snapshot = copy; preview = copy }
                return
            }
            access = selection
            kept.removeAll()
            later.removeAll()
            moving = nil
            folder = selection.root
            showingBin = false
            rows = []
            load(selection.root)
        } catch {
            if (error as NSError).code != NSUserCancelledError { message = error.localizedDescription }
        }
    }

    func show(_ item: Entry) {
        guard let access else { return }
        work({ try access.preview(item) }) { copy in
            snapshot = copy
            preview = copy
        }
    }

    func nameDialog(_ item: Entry?) {
        rename = item
        name = item?.name ?? ""
        enteringName = true
    }

    func saveName() {
        guard let access, let folder else { return }
        let value = name, item = rename
        work({
            let dest = try access.named(value, in: folder)
            if let item { try access.move(item, to: dest) }
            else { try access.makeDirectory(dest) }
        }) { load(folder) }
    }

    var body: some View {
        NavigationStack {
            List {
                if let access, let folder {
                    Section {
                        if showingBin {
                            Button("Back to files") { load(folder) }
                        } else {
                            if folder != access.root {
                                Button("Up one folder") { load(folder.deletingLastPathComponent()) }
                            }
                            if let item = moving {
                                Button("Move here") {
                                    work({ try access.move(item, to: folder.appendingPathComponent(item.name)) }) {
                                        moving = nil
                                        load(folder)
                                    }
                                }.disabled(folder == item.url.deletingLastPathComponent())
                                Button("Cancel move") { moving = nil; load(item.url.deletingLastPathComponent()) }
                            }
                            Button("New folder") { nameDialog(nil) }
                        }
                    } header: {
                        Text(showingBin ? "Removed items" : moving.map { "Choose a folder for " + $0.name } ?? folder.lastPathComponent)
                    }
                    ForEach(sortedRows) { item in
                        HStack {
                            Button { if item.folder { if !showingBin { load(item.url) } } else { show(item) } } label: {
                                Label {
                                    VStack(alignment: .leading, spacing: 3) {
                                        Text(item.name).foregroundStyle(.primary)
                                        if !item.folder {
                                            Text(ByteCountFormatter.string(fromByteCount: Int64(item.size), countStyle: .file))
                                                .font(.caption).foregroundStyle(.secondary)
                                        }
                                    }
                                } icon: { Image(systemName: item.folder ? "folder" : "doc") }
                            }.buttonStyle(.borderless).disabled(showingBin)
                            Spacer()
                            if showingBin {
                                Button("Restore") {
                                    work({ try access.restore(item) }) { load(folder, bin: true) }
                                }.buttonStyle(.borderless)
                            } else if moving == nil {
                                Menu {
                                    Button("Keep") { kept.insert(item.url) }
                                    Button("Later") { later.removeAll { $0 == item.url }; later.append(item.url) }
                                    Button("Rename") { nameDialog(item) }
                                    if !item.folder { Button("Organize") { moving = item; load(access.root) } }
                                    Button("Move to review bin", role: .destructive) { removal = item }
                                } label: { Image(systemName: "ellipsis.circle").padding(8) }
                                .accessibilityLabel("Actions for " + item.name)
                            }
                        }
                    }
                    if sortedRows.isEmpty { Text(showingBin ? "The review bin is empty." : "No eligible items here.").foregroundStyle(.secondary) }
                } else {
                    Section {
                        Button("Choose a folder", systemImage: "folder") { selectingFolder = true; selecting = true }
                        Button("Preview a file", systemImage: "doc") { selectingFolder = false; selecting = true }
                    } footer: { Text("Choose a folder from On My iPhone, iCloud Drive, or another Files location.") }
                }
            }
            .disabled(busy)
            .overlay { if busy { ProgressView().padding().background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12)) } }
            .navigationTitle("SwipeClean")
            .toolbar {
                if access != nil {
                    Menu("Options") {
                        Button("Choose another folder") { selectingFolder = true; selecting = true }
                        Button("Preview a file") { selectingFolder = false; selecting = true }
                        if let folder {
                            Button("Refresh") { load(folder, bin: showingBin) }
                            Button("Review bin") { moving = nil; load(folder, bin: true) }
                            if !kept.isEmpty { Button("Show kept items") { kept.removeAll() } }
                        }
                    }.disabled(busy)
                }
            }
        }
        .fileImporter(isPresented: $selecting, allowedContentTypes: selectingFolder ? [.folder] : [.item], onCompletion: pick)
        .quickLookPreview($preview)
        .onChange(of: preview) { _, url in
            if url == nil, let snapshot {
                try? FileManager.default.removeItem(at: snapshot.deletingLastPathComponent())
                self.snapshot = nil
            }
        }
        .alert(rename == nil ? "New folder" : "Rename item", isPresented: $enteringName) {
            TextField("Name", text: $name)
            Button("Cancel", role: .cancel) {}
            Button("Save", action: saveName)
        }
        .alert("Move to review bin?", isPresented: Binding(get: { removal != nil }, set: { if !$0 { removal = nil } }),
               presenting: removal) { item in
            Button("Move", role: .destructive) {
                guard let access, let folder else { return }
                work({ try access.remove(item) }) { load(folder) }
            }
            Button("Cancel", role: .cancel) {}
        } message: { item in Text("You can restore “" + item.name + "” from Options → Review bin.") }
        .alert("SwipeClean", isPresented: Binding(get: { message != nil }, set: { if !$0 { message = nil } })) {
            Button("OK") { message = nil }
        } message: { Text(message ?? "") }
    }
}
