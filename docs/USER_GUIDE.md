# User guide

## Review Mac files

Start SwipeClean with `./swipe-clean --files-only`. Open **Files**, then select a starting folder such as Downloads or Pictures. Open folders to review their immediate contents. **Keep folder** skips the folder and its descendants in review. **Later** puts a file at the end of the current folder's queue. **Review history** lets you undo decisions.

Select **Preview** for file details and supported image, video, audio, text or PDF content. HEIC and HEIF images get a JPEG preview on the Mac. For a video that loads without playing, choose **Use compatible playback**, wait for conversion, then press Play. You can choose this option even when the browser reports no error. The conversion operates on a temporary copy. Damaged files and codecs the Mac cannot decode can still fail.

**Organize** opens a destination picker. Navigate to a directory, or choose **New folder** and enter its name. Verify the destination path, then choose **Move here**. **Rename** changes the selected name in place. SwipeClean checks nearby references and open handles before a move. A clean check offers evidence to consider when deciding whether another application needs a file.

**Remove** moves a file into quarantine. Open **Review history → Restore file** to return it to its original location. **Remove empty folder** checks all physical entries, including hidden files, before removing a folder. **Show hidden items** helps explain why a folder appears empty. Review history also supports undoing renames and restoring empty folders. Quarantine occupies disk space until you manage its contents yourself.

## Edit a connected drive

1. Attach the drive to the Mac and open **External drives**. Select **Refresh drives** if it was just connected.
2. Choose the drive and navigate to the folder. Choose **Review and edit folder** to work through its contents. To start with a particular file, tap its name and choose **Edit file**.
3. Choose **Rename**, **Organize**, or **Remove** in the review screen. The destination picker stays on the selected drive. Removal moves the item to a hidden quarantine folder on that same volume.
4. To recover an item, reconnect the same drive, select it under **External drives**, and choose **Drive review history**. Restore to a vacant original location. Keep the drive attached during moves and restores.

For exFAT drives, allow room for a temporary second copy when moving or renaming a file. SwipeClean can rename empty directories on these drives.

Read-only volumes and volumes without a stable identifier offer browsing and previews. macOS permissions, dependency checks and filesystem capabilities can also prevent a particular operation. If macOS asks whether Terminal may access removable volumes, grant access on the Mac. A managed Photos library appears as one entry. Open it in Photos, or use SwipeClean's Apple Photos view if it is the System Photo Library.

## Review iPhone files

1. Launch the native SwipeClean app. Choose a folder from **On My iPhone**, iCloud Drive or another provider in Files.
2. Select a subfolder to browse. Tap a file to open its Quick Look preview. Large or cloud-only files may take time and temporary local space. The provider determines whether it can supply or modify an item.
3. Use the menu beside an item to **Keep**, defer with **Later**, or **Rename**. For a file, **Organize** opens a destination chooser within the selected folder. Browse or create a directory and choose **Move here**.
4. Choose **Move to review bin** and confirm to remove a file or an empty folder from its current location. To restore it, select **Options → Review bin → Restore**. After relaunching, choose the same starting folder to find its bin. Leave the bin and its recovery records together. Restores require the original parent and a vacant filename.

Keep and Later apply to the current iPhone review session. **Options → Show kept items** returns hidden review items to the list. Folder renames and moves on iPhone are limited to empty folders. The phone app reviews Files locations. For an image or video that exists only in the iPhone Photos library, use **Share → Save to Files** to review an exported copy. Changes to a copy in Files affect that copy. Providers such as iCloud Drive can synchronize file changes to other devices.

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
