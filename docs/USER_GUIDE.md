# User guide

## Choose the device whose data you want to change

**Control the Mac from your phone.** Start `./swipe-clean --lan --files-only` on the Mac, then open the private **On your phone** link in Safari on the same trusted Wi-Fi. The Mac supplies the files and executes edits. **External drives** means disks attached to the Mac. **Apple Photos** means the Mac’s System Photo Library.

**Work on the iPhone itself.** Open the installed SwipeClean app from the iPhone Home Screen. The **Files** and **Photos** tabs use iOS permissions on that phone. No server link or shared Wi-Fi is required. An iCloud-backed provider may need an internet connection.

## Reach your Mac over cellular or another network

With Tailscale installed and connected on both devices, you can use the phone browser over an encrypted private connection. Keep the Mac awake. On a shared Tailscale network, restrict access to the Mac’s HTTPS service to the intended users or devices.

1. In the SwipeClean folder on the Mac, run `./swipe-clean --files-only` and keep that Terminal open.
2. In a second Terminal, run `tailscale serve 8765`. Follow Tailscale’s setup prompt if HTTPS needs enabling.
3. On the connected phone, open the HTTPS address printed by Tailscale. Append the complete `/?key=…` portion from SwipeClean’s **On this Mac** link. This key grants review and editing access. Keep it private.
4. Press Control-C in the second Terminal to stop the foreground sharing session. Press Control-C in the first to stop SwipeClean.

This setup uses Tailscale Serve within your private network and requires no router port forwarding. [Tailscale Serve documentation](https://tailscale.com/docs/reference/tailscale-cli/serve)

## Review Mac files

Start SwipeClean with `./swipe-clean --files-only`. Open **Files**, then select a starting folder such as Downloads or Pictures. Open folders to review their immediate contents. **Keep folder** skips the folder and its descendants in review. **Later** puts a file at the end of the current folder's queue. **Review history** lets you undo decisions.

Select **Preview** for file details and supported image, video, audio, text or PDF content. HEIC and HEIF images get a JPEG preview on the Mac. For a video that loads without playing, choose **Use compatible playback**, wait for conversion, then press Play. You can choose this option even when the browser reports no error. The conversion operates on a temporary copy. Damaged files and codecs the Mac cannot decode can still fail.

To work on one file directly, expand **Choose a file** inside a folder, find the filename and choose **Rename** or **Edit**. The text editor accepts regular UTF-8 documents and BOM-marked UTF-16 documents up to 1 MiB. It checks for changes before saving. For binary documents or other encodings, **Show in Finder on Mac** selects the original for editing in its associated app. From **Preview**, **Download original** saves a separate copy to your browser’s device.

**Organize** opens in the file’s current folder. Choose a subfolder, use **Up one level** to reach a sibling or another available root, or choose **New folder** and enter its name. Verify the destination path, then choose **Move here**. **Rename** changes the selected name in place. SwipeClean checks nearby references and open handles before a move. A clean check offers evidence to consider when deciding whether another application needs a file.

**Remove** moves a file into quarantine. Open **Review history → Restore file** to return it to its original location. **Remove empty folder** checks all physical entries, including hidden files, before removing a folder. **Show hidden items** helps explain why a folder appears empty. Review history also supports undoing renames and restoring empty folders. Quarantine occupies disk space until you manage its contents yourself.

## Edit a connected drive

1. Attach the drive to the Mac and open **External drives**. Select **Refresh drives** if it was just connected.
2. Choose the drive and navigate to the folder. Choose **Rename** beside a file or subfolder, or **Edit** beside a file, to change that item directly. Choose **Review and edit folder** to work through its contents. To start with a particular file, tap its name and choose **Edit file**.
3. Choose **Rename**, **Organize**, or **Remove** in the review screen. The destination picker starts in the file’s folder and stays on the selected drive. Removal moves the item to a hidden quarantine folder on that same volume.
4. To recover an item, reconnect the same drive, select it under **External drives**, and choose **Drive review history**. Restore to a vacant original location. Keep the drive attached during moves and restores.

For exFAT drives, allow room for a temporary second copy when moving or renaming a file. Eligible populated folders can be renamed in place. Only empty folders can be removed. A dependency or protected descendant can block a rename. Read the reason in the rename dialog.

Read-only volumes and volumes without a stable identifier offer browsing and previews. macOS permissions, dependency checks and filesystem capabilities can also prevent a particular operation. If macOS asks whether Terminal may access removable volumes, grant access on the Mac. A managed Photos library appears as one entry. Open it in Photos, or use SwipeClean's Apple Photos view if it is the System Photo Library.

## Review iPhone files

1. Launch the native SwipeClean app. Choose a folder from **On My iPhone**, iCloud Drive or another provider in Files. For a provider that exposes individual documents, choose **Preview a file**.
2. Select a subfolder to browse. Tap a file to open its Quick Look preview. Large or cloud-only files may take time and temporary local space. The provider determines whether it can supply or modify an item.
3. Use the menu beside an item to **Keep**, defer with **Later**, or **Rename**. For a file, **Organize** opens a destination chooser within the selected folder. Browse or create a directory and choose **Move here**.
4. Choose **Move to review bin** and confirm to remove a file or an empty folder from its current location. To restore it, select **Options → Review bin → Restore**. After relaunching, choose the same starting folder to find its bin. Leave the bin and its recovery records together. Restores require the original parent and a vacant filename.

Keep and Later apply to the current iPhone review session. **Options → Show kept items** returns hidden review items to the list. Folder renames and moves on iPhone are limited to empty folders. The Files tab displays the locations exposed by the iOS Files picker, including participating providers. Other apps’ private storage is outside this permission. Providers such as iCloud Drive can synchronize file changes to other devices.

## Review photos and videos stored on the iPhone

In the native app, choose **Photos → Connect iPhone Photos**. Grant full access to browse the whole accessible library, or limited access for just the assets you select. Use **Open Settings** to change a previous choice. Browse 50 thumbnails per page. Tap any thumbnail to begin focused review there. Swipe right to keep the item and advance, or swipe left to request deletion. **Keep →** and **← Delete** perform the same actions. Videos have playback controls. Cloud-backed previews may take time to load.

**Keep** leaves the item as it is and advances. Tap **Back** to revisit the previous available photo or video, including after reaching the end. You can delete it there, or tap **Done** and choose any thumbnail to start from that point. A deletion goes directly to Apple Photos, which can ask for system confirmation. Cancel to stay on the same item. With iCloud Photos enabled, deletions sync across devices. To recover a deleted photo or video within 30 days, open Apple Photos and choose **Recently Deleted → [item] → Recover**. [Apple’s recovery guide](https://support.apple.com/en-us/124460)

## Review Apple Photos on the Mac

Open **Apple Photos → Connect Apple Photos** and respond to the macOS Photos permission prompt. Browse the System Photo Library, open a photo, then mark or skip it. **Review marked** shows the next batch of up to 24 images. Unmark anything you want to keep. Confirm **Delete N photos from Apple Photos** only after checking the displayed selection. Apple Photos handles the change through PhotoKit. With iCloud Photos enabled, deletions synchronize across devices. Eligible photos can be recovered in Photos under **Recently Deleted**.

## Optional Mac views

**Applications** lists installed apps and their versions. For optional conversation review, start the server with `./swipe-clean --pick-export`, select an export and open **AI chats**. Chat decisions are stored locally. Running without `--files-only` enables the additional views and reads available local Codex sessions. Use the files-only launch commands for ordinary file review.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| A phone cannot open the Mac link | Connect to the same trusted network, keep the Mac awake, and open the current **On your phone** link. Run `./swipe-clean --lan --diagnose` in another Terminal to check the listeners. |
| Finder shows the disk but editing is unavailable | Refresh drives. Check in Finder that the volume and folder are writable. A write-protected or read-only filesystem must be made writable outside SwipeClean. |
| A preview fails | Refresh the folder and retry. For videos, try compatible playback. Check free space and the conversion limits in the specifications. |
| Restore reports a collision or changed item | Reconnect the original drive, check the original folder and review the conflicting item. SwipeClean refuses to overwrite an existing destination. |
| Xcode cannot find an iPhone run destination | Use Xcode Settings → Components to install the iOS platform or simulator runtime requested by Xcode. Select a compatible destination, then build again. |
