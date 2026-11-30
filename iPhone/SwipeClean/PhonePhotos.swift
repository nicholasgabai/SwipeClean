import AVKit
import Photos
import SwiftUI

@MainActor
private final class PhoneLibrary: NSObject, ObservableObject, PHPhotoLibraryChangeObserver {
    @Published var permission = PHPhotoLibrary.authorizationStatus(for: .readWrite)
    @Published var page: [PHAsset] = []
    @Published var total = 0
    @Published var offset = 0
    let pageSize = 50
    private(set) var assets: PHFetchResult<PHAsset>?
    @Published private(set) var kept = Set<String>()
    private var keepOrder: [String] = []

    func keep(_ asset: PHAsset) {
        if kept.insert(asset.localIdentifier).inserted { keepOrder.append(asset.localIdentifier) }
    }

    func undoKeep() -> String? {
        guard let id = keepOrder.popLast() else { return nil }
        kept.remove(id)
        return id
    }

    func didDelete(_ asset: PHAsset) {
        kept.remove(asset.localIdentifier)
        keepOrder.removeAll { $0 == asset.localIdentifier }
        refresh()
    }
    private var observing = false

    func refresh(start: Int? = nil) {
        permission = PHPhotoLibrary.authorizationStatus(for: .readWrite)
        guard permission == .authorized || permission == .limited else {
            assets = nil
            kept.removeAll()
            keepOrder.removeAll()
            total = 0
            page = []
            return
        }
        if !observing {
            PHPhotoLibrary.shared().register(self)
            observing = true
        }
        let options = PHFetchOptions()
        options.predicate = NSPredicate(format: "mediaType == %d OR mediaType == %d",
                                        PHAssetMediaType.image.rawValue, PHAssetMediaType.video.rawValue)
        options.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: false)]
        let assets = PHAsset.fetchAssets(with: options)
        self.assets = assets
        total = assets.count
        offset = max(0, min(start ?? offset, (max(0, total - 1) / pageSize) * pageSize))
        page = (offset..<min(total, offset + pageSize)).map { assets.object(at: $0) }
    }

    nonisolated func photoLibraryDidChange(_ changeInstance: PHChange) {
        Task { @MainActor in self.refresh() }
    }

    deinit {
        if observing { PHPhotoLibrary.shared().unregisterChangeObserver(self) }
    }
}

private struct FocusStart: Identifiable {
    let id = UUID()
    let assets: PHFetchResult<PHAsset>
    let index: Int
}

struct PhonePhotos: View {
    @StateObject private var library = PhoneLibrary()
    @Environment(\.scenePhase) private var phase
    @State private var selected: FocusStart?
    @State private var requesting = false

    var body: some View {
        NavigationStack {
            Group {
                switch library.permission {
                case .notDetermined:
                    Button("Connect iPhone Photos") {
                        requesting = true
                        Task {
                            _ = await PHPhotoLibrary.requestAuthorization(for: .readWrite)
                            library.refresh()
                            requesting = false
                        }
                    }.disabled(requesting)
                case .authorized, .limited:
                    ScrollView {
                        if library.permission == .limited {
                            Text("Showing the photos and videos you allowed.").font(.footnote)
                            settingsLink
                        }
                        if library.total == 0 {
                            Text("No accessible photos or videos.").padding()
                        } else {
                            HStack {
                                Button("Previous") { library.refresh(start: library.offset - library.pageSize) }
                                    .disabled(library.offset == 0)
                                Spacer()
                                Text("\(library.offset + 1)–\(library.offset + library.page.count) of \(library.total)")
                                    .font(.footnote)
                                Spacer()
                                Button("Next") { library.refresh(start: library.offset + library.pageSize) }
                                    .disabled(library.offset + library.page.count >= library.total)
                            }.padding(.horizontal)
                            LazyVGrid(columns: [GridItem(.adaptive(minimum: 96))], spacing: 5) {
                                ForEach(library.page, id: \.localIdentifier) { asset in
                                    Button {
                                        if let assets = library.assets {
                                            let index = assets.index(of: asset)
                                            if index != NSNotFound { selected = FocusStart(assets: assets, index: index) }
                                        }
                                    } label: {
                                        AssetImage(asset: asset, thumbnail: true)
                                            .frame(height: 105).clipped()
                                            .overlay(alignment: .topLeading) {
                                                if library.kept.contains(asset.localIdentifier) {
                                                    Image(systemName: "checkmark.circle.fill").foregroundStyle(.white, .green)
                                                }
                                            }
                                            .overlay(alignment: .bottomTrailing) {
                                                if asset.mediaType == .video {
                                                    Image(systemName: "play.fill").foregroundStyle(.white)
                                                        .padding(5).background(.black.opacity(0.65))
                                                }
                                            }
                                    }.accessibilityLabel(asset.mediaType == .video ? "Open video" : "Open photo")
                                }
                            }.padding(.horizontal, 6)
                        }
                    }
                default:
                    VStack(spacing: 12) {
                        Text("Photos access is unavailable. Check Photos permissions in Settings.")
                        settingsLink
                    }.padding()
                }
            }
            .navigationTitle("iPhone Photos")
            .onAppear { library.refresh() }
            .onChange(of: phase) { _, next in if next == .active { library.refresh() } }
            .toolbar {
                if !library.kept.isEmpty { Button("Undo Keep") { _ = library.undoKeep() } }
            }
            .sheet(item: $selected) { start in
                AssetReview(start: start, library: library)
            }
        }
    }

    private var settingsLink: some View {
        Link("Open Settings", destination: URL(string: UIApplication.openSettingsURLString)!)
    }
}

private struct AssetImage: View {
    let asset: PHAsset
    let thumbnail: Bool
    @State private var image: UIImage?
    @State private var failed = false
    @State private var request = PHInvalidImageRequestID
    @State private var generation = UUID()

    var body: some View {
        ZStack {
            Color.secondary.opacity(0.12)
            if let image {
                Image(uiImage: image).resizable().aspectRatio(contentMode: thumbnail ? .fill : .fit)
            } else if failed {
                Image(systemName: "photo.badge.exclamationmark").accessibilityLabel("Preview unavailable")
            } else { ProgressView() }
        }
        .onAppear {
            let token = UUID()
            generation = token
            let options = PHImageRequestOptions()
            options.isNetworkAccessAllowed = true
            let side: CGFloat = thumbnail ? 240 : 2048
            request = PHImageManager.default().requestImage(for: asset, targetSize: CGSize(width: side, height: side),
                         contentMode: thumbnail ? .aspectFill : .aspectFit, options: options) { value, info in
                DispatchQueue.main.async {
                    guard generation == token else { return }
                    if let value { image = value }
                    else if info?[PHImageResultIsDegradedKey] as? Bool != true { failed = true }
                }
            }
        }
        .onDisappear {
            generation = UUID()
            PHImageManager.default().cancelImageRequest(request)
        }
    }
}

private struct AssetReview: View {
    let start: FocusStart
    @ObservedObject var library: PhoneLibrary
    @Environment(\.dismiss) private var dismiss
    @State private var index: Int
    @State private var deleting = false
    @State private var message = ""
    @State private var drag: CGFloat = 0

    init(start: FocusStart, library: PhoneLibrary) {
        self.start = start
        self.library = library
        _index = State(initialValue: start.index)
    }

    private var asset: PHAsset? {
        index < start.assets.count ? start.assets.object(at: index) : nil
    }

    private func advance() {
        drag = 0
        var next = index + 1
        while next < start.assets.count {
            let candidate = start.assets.object(at: next)
            if !library.kept.contains(candidate.localIdentifier),
               PHAsset.fetchAssets(withLocalIdentifiers: [candidate.localIdentifier], options: nil).count > 0 { break }
            next += 1
        }
        index = next
    }

    private func decide(keep: Bool) {
        guard let asset, !deleting else { return }
        message = ""
        guard let current = PHAsset.fetchAssets(withLocalIdentifiers: [asset.localIdentifier], options: nil).firstObject else {
            advance()
            message = "That item is no longer available."
            return
        }
        if keep {
            library.keep(current)
            advance()
            return
        }
        guard current.canPerform(.delete) else {
            message = "Photos does not allow this item to be deleted."
            return
        }
        deleting = true
        Task { @MainActor in
            defer { deleting = false }
            do {
                try await PHPhotoLibrary.shared().performChanges {
                    PHAssetChangeRequest.deleteAssets([current] as NSArray)
                }
                library.didDelete(current)
                advance()
                message = "Deleted. To undo, open Recently Deleted in Photos and tap Recover."
            } catch {
                message = "Deletion did not finish. " + error.localizedDescription
            }
        }
    }

    private func undo() {
        guard let id = library.undoKeep() else { return }
        if let restored = PHAsset.fetchAssets(withLocalIdentifiers: [id], options: nil).firstObject {
            let previous = start.assets.index(of: restored)
            if previous != NSNotFound { index = previous }
        }
        message = "Keep undone."
    }

    private func swipe(videoHeight: CGFloat? = nil) -> some Gesture {
        DragGesture(minimumDistance: 18)
            .onChanged { value in
                if value.startLocation.y < (videoHeight.map { $0 - 60 } ?? .infinity),
                   !deleting, abs(value.translation.width) > abs(value.translation.height) {
                    drag = max(-100, min(100, value.translation.width))
                }
            }
            .onEnded { value in
                drag = 0
                guard value.startLocation.y < (videoHeight.map { $0 - 60 } ?? .infinity) else { return }
                let dx = value.translation.width
                if abs(dx) >= 65, abs(dx) > 1.4 * abs(value.translation.height) {
                    decide(keep: dx > 0)
                }
            }
    }

    var body: some View {
        NavigationStack {
            VStack(spacing: 12) {
                if let asset {
                    GeometryReader { geometry in
                        Group {
                            if asset.mediaType == .video { ReviewVideo(asset: asset) }
                            else { AssetImage(asset: asset, thumbnail: false) }
                        }
                        .id(asset.localIdentifier)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .offset(x: drag * 0.35)
                        .contentShape(Rectangle())
                        .simultaneousGesture(swipe(videoHeight: asset.mediaType == .video ? geometry.size.height : nil))
                    }
                    VStack {
                        Text("Swipe left to delete · Swipe right to keep")
                        Text("\(asset.pixelWidth) × \(asset.pixelHeight)").font(.caption)
                        if let date = asset.creationDate { Text(date.formatted()).font(.caption) }
                    }
                    .frame(maxWidth: .infinity, minHeight: 64)
                    .contentShape(Rectangle()).gesture(swipe())
                    HStack {
                        Button("← Delete", role: .destructive) { decide(keep: false) }
                            .disabled(!asset.canPerform(.delete))
                        Spacer()
                        Button("Keep →") { decide(keep: true) }
                    }.buttonStyle(.bordered).padding(.horizontal)
                } else {
                    Spacer()
                    Text("Review complete").font(.headline)
                    Spacer()
                }
                if !message.isEmpty { Text(message).font(.footnote).padding(.horizontal) }
                if deleting { ProgressView("Waiting for Photos…") }
            }
            .disabled(deleting)
            .padding(.bottom)
            .navigationTitle(asset.map { $0.mediaType == .video ? "Video" : "Photo" } ?? "Review")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Undo Keep", action: undo).disabled(library.kept.isEmpty || deleting)
                }
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() }.disabled(deleting) }
            }
            .interactiveDismissDisabled(deleting)
            .onChange(of: library.permission) { _, status in
                if status != .authorized && status != .limited { dismiss() }
            }
        }
    }
}

private struct ReviewVideo: View {
    let asset: PHAsset
    @State private var player: AVPlayer?
    @State private var request = PHInvalidImageRequestID
    @State private var generation = UUID()
    @State private var failed = false

    var body: some View {
        Group {
            if let player { VideoPlayer(player: player) }
            else if failed { Text("Photos could not load this video. Check your iCloud connection.") }
            else { ProgressView("Loading video…") }
        }
        .onAppear {
            let token = UUID()
            generation = token
            let options = PHVideoRequestOptions()
            options.isNetworkAccessAllowed = true
            request = PHImageManager.default().requestPlayerItem(forVideo: asset, options: options) { item, _ in
                DispatchQueue.main.async {
                    guard generation == token else { return }
                    if let item { player = AVPlayer(playerItem: item) }
                    else { failed = true }
                }
            }
        }
        .onDisappear {
            generation = UUID()
            player?.pause()
            PHImageManager.default().cancelImageRequest(request)
        }
    }
}
