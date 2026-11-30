# Technical specifications

## Runtime and interfaces

| Component | Specification |
| --- | --- |
| Mac host | macOS with Apple's system Python 3.9 or later and Xcode Command Line Tools. The implementation uses macOS filesystem calls, diskutil, lsof, sips and avconvert. |
| Mac interface | Browser-based HTML, CSS and JavaScript served by Python. Loopback by default. Optional trusted-LAN mode also binds a private IPv4 interface. Default TCP port 8765. |
| iPhone application | SwiftUI, Foundation file coordination, document picker, Quick Look, PhotoKit and AVKit. iOS 17 or later. A compatible Xcode installation and iOS SDK are required to build. |
| Local file discovery | Top-down enumeration of personal folders. Mounted external disks are discovered on demand. External browse pages contain at most 64 candidate entries. |
| Apple Photos | A locally compiled and signed helper uses PhotoKit for the Mac's System Photo Library. Photos authorization is required. Eligible assets can be marked and submitted for confirmed deletion. |

## State and filesystem behavior

| Location | Contents |
| --- | --- |
| Mac `~/.swipeclean/review.json` | Mac review decisions and recovery records. |
| Mac `~/.swipeclean/quarantine/` | Removed Mac files and empty folders. |
| Mac `~/.swipeclean/drives/` | External-drive review history keyed by a hash of the volume UUID. |
| External volume `.swipeclean-quarantine/` | Removed items from that volume. Recovery requires the corresponding Mac history and matching volume. |
| Mac `~/.swipeclean/photo-marks.sqlite3` and `helpers/` | Local Photos selections and compiled PhotoKit helper. |
| iPhone selected folder, `SwipeClean Review Bin/` | Removed items with records of their original paths. Visible in Files. |
| Temporary storage | Mac inspection and transcoding files. The native app previews local temporary snapshots and removes them after dismissal. |

Mac file validation uses the path, filesystem device, inode, size and modification timestamp. Directory identity uses device and inode where changes to children are expected. External edits require a recognized writable volume with a stable identifier. The editor restricts operations to that mount, checks the mounted device and uses the same mutation and dependency checks as the personal-folder workflow. After a remount, a changed item identity can prevent restoration. Use one server process per Mac review database.

On filesystems such as exFAT that lack exclusive rename, file moves use an exclusive destination, copy and flush the file, recheck its identity and size, then remove the source. Allow temporary space for a second copy. A populated directory rename reserves a vacant sibling name and uses the filesystem directory-rename operation. Folder removal still requires an empty directory.

The Mac queries open file handles with libproc for small selections and uses lsof for batches. The dependency check examines these handles, selected project manifests, links and literal filename references in nearby text files. It checks up to 32 files, 64 KiB per file, and up to 512 entries per directory level. Folder rename checks cover subtrees of up to 8,192 entries, reuse the nearby reference-file list, and count eligible reference candidates toward their directory search limit. Runtime dependencies and references outside the search area can go undetected. The iPhone app uses provider coordination, file metadata and collision checks. It does not perform the Mac process or dependency scan.

## Media

| Source | Preview behavior |
| --- | --- |
| HEIC or HEIF file on Mac or external drive | macOS Image I/O through sips produces a JPEG preview up to 2048 pixels on the longest edge. Input limit 128 MiB. |
| Browser-supported video and audio | Authenticated, item-specific stream with HTTP byte-range and HEAD support for seeking and metadata. The browser supplies decoding. |
| Incompatible video | Explicit conversion on the Mac using avconvert's Apple 720p compatibility preset. The server returns an H.264 MP4-family stream with byte-range support. Input limit 2 GiB and conversion timeout ten minutes. One conversion runs at a time and the most recent completed preview is cached in temporary storage until replacement or normal exit. |
| Text and PDF files | Text inspection samples up to 16 KiB and returns up to 4,000 characters. Supported PDFs up to 24 MiB can show a first-page preview. |
| Documents and archives on the host | DOCX and ODT text, first-slide PPTX text, first-worksheet XLSX cells, and ZIP member names for archives up to 32 MiB. Original download and Finder reveal are also available. |
| Other host images | TIFF, selected camera RAW formats, PSD and ICNS use the macOS image decoder when the installed codec supports the file. |
| Native iPhone | Files uses Quick Look. The Photos tab fetches authorized images and videos in pages of 50. Focused review follows the library order at the time a thumbnail is opened and skips unavailable assets during navigation. Keep and Back change only the review position. PhotoKit handles thumbnails and deletion, and AVKit handles video playback. The native app does not invoke the Mac transcoder. |

## Access and privacy

Mac API requests require the per-launch key. Media URLs carry an item-specific ticket tied to the file version. Treat links as secrets. LAN mode uses unencrypted HTTP. Deploy on a trusted local network and avoid exposing the listener through router port forwarding. Review data, original files and generated previews are processed locally. Cloud file providers and Apple Photos can independently transfer assets or synchronize changes.

The native app uses the directory access granted by the iOS picker and releases it when the review root changes or the app exits. Each provider controls access to its content. PhotoKit authorization is requested separately when the user selects Connect iPhone Photos. Limited access exposes only the permitted assets. iOS sandboxing excludes other apps’ private storage. [Apple Photos privacy and authorization](https://developer.apple.com/documentation/photokit/delivering-an-enhanced-privacy-experience-in-your-photos-app) There is no Mac pairing, hosted backend, analytics SDK or project account requirement. [Apple directory access documentation](https://developer.apple.com/documentation/uikit/providing-access-to-directories)

## Validation

From the repository root on macOS, run the following commands.

```sh
/usr/bin/python3 -B -m unittest -v
SWIPECLEAN_TEST_MEDIA=1 SWIPECLEAN_TEST_LAN=1 /usr/bin/python3 -B -m unittest -v
```

The optional media test generates a HEIC image and Motion JPEG movie, then checks the JPEG and H.264 outputs. The LAN suite requires an active private Wi-Fi interface. The filesystem tests use temporary fixtures. Build the native target with Xcode and a simulator or a development-signed device. To exercise the native file operations with generated data on the Mac, run the fixture with the full Xcode toolchain.

```sh
fixture_dir=$(mktemp -d)
xcrun swiftc -D REVIEW_FIXTURES iPhone/SwipeClean/FolderAccess.swift tests/FolderFixture.swift -o "$fixture_dir/folder-test"
"$fixture_dir/folder-test"
```
