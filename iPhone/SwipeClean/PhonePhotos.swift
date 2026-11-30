import AVKit
import Photos
import SwiftUI

@MainActor
private final class PhoneLibrary: NSObject, ObservableObject, PHPhotoLibraryChangeObserver {
    @Published var permission = PHPhotoLibrary.authorizationStatus(for: .readWrite)
    @Published var page: [PHAsset] = []
    @Published var total = 0
    @Published var offset = 0
    let pageSize = 48
    private var observing = false

    func refresh(start: Int? = nil) {
        permission = PHPhotoLibrary.authorizationStatus(for: .readWrite)
        guard permission == .authorized || permission == .limited else {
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

struct PhonePhotos: View {
    @StateObject private var library = PhoneLibrary()
    @Environment(\.scenePhase) private var phase
    @State private var selected: PHAsset?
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
                                    Button { selected = asset } label: {
                                        AssetImage(asset: asset, thumbnail: true)
                                            .frame(height: 105).clipped()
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
            .sheet(isPresented: Binding(get: { selected != nil }, set: { if !$0 { selected = nil } })) {
                if let selected { AssetReview(asset: selected) }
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
    let asset: PHAsset
    @Environment(\.dismiss) private var dismiss
    @State private var player: AVPlayer?
    @State private var request = PHInvalidImageRequestID
    @State private var generation = UUID()
    @State private var message = ""
    @State private var confirming = false
    @State private var deleting = false

    var body: some View {
        NavigationStack {
            VStack {
                if asset.mediaType == .video {
                    if let player { VideoPlayer(player: player) }
                    else if message.isEmpty { ProgressView("Loading video…") }
                } else { AssetImage(asset: asset, thumbnail: false) }
                Text("\(asset.pixelWidth) × \(asset.pixelHeight)").font(.caption)
                if let date = asset.creationDate { Text(date.formatted()).font(.caption) }
                if !message.isEmpty { Text(message).padding() }
                Button("Delete from Photos", role: .destructive) { confirming = true }
                    .disabled(!asset.canPerform(.delete) || deleting)
            }
            .navigationTitle(asset.mediaType == .video ? "Video" : "Photo")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Done") { dismiss() } }
            .confirmationDialog("Delete this item from iPhone Photos?", isPresented: $confirming, titleVisibility: .visible) {
                Button("Delete from Photos", role: .destructive) {
                    deleting = true
                    Task {
                        do {
                            try await PHPhotoLibrary.shared().performChanges {
                                PHAssetChangeRequest.deleteAssets([asset] as NSArray)
                            }
                            dismiss()
                        } catch { message = error.localizedDescription }
                        deleting = false
                    }
                }
            } message: { Text("With iCloud Photos, deletion syncs to your other devices.") }
        }
        .onAppear {
            guard asset.mediaType == .video else { return }
            let token = UUID()
            generation = token
            let options = PHVideoRequestOptions()
            options.isNetworkAccessAllowed = true
            request = PHImageManager.default().requestPlayerItem(forVideo: asset, options: options) { item, _ in
                DispatchQueue.main.async {
                    guard generation == token else { return }
                    if let item { player = AVPlayer(playerItem: item) }
                    else { message = "Photos could not load this video. Check your iCloud connection." }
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
