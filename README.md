# SwipeClean

SwipeClean lets you review files one folder at a time. **Where the app runs determines whose storage you see.** Both versions are free under the [MIT License](LICENSE).

| Where you open SwipeClean | What you can review | How to start |
| --- | --- | --- |
| Mac web browser | The host Mac’s personal folders, attached drives, and Mac System Photo Library | Run `./swipe-clean --files-only` on the Mac. Open the **On this Mac** link. |
| Safari or another browser on the phone | That same Mac’s files, attached drives, and Mac System Photo Library. Actions affect the Mac. | Run `./swipe-clean --lan --files-only` on the Mac. On the same trusted Wi-Fi, open its **On your phone** link. Keep the Mac running. |
| Installed SwipeClean iPhone app | The iPhone’s Files-provider folders and its permitted Photos library, including videos | Run the iPhone target from Xcode. Open **Files** or **Photos** in the app. Once installed, it works independently of the Mac server. |

iOS controls which folders each app may access. **On My iPhone**, iCloud Drive, and installed file providers can expose folders through Files. Private app containers and the iOS system filesystem remain sandboxed.

## Start on macOS

Download the source using **Code → Download ZIP**, extract it, and open Terminal in the extracted folder. Install Apple's Xcode Command Line Tools if the Mac prompts for them. The server uses the system Python 3 and its standard library.

```sh
./swipe-clean --files-only
```

Open the full **On this Mac** link printed in Terminal, including its key. Keep that Terminal open and stop the server with Control-C when finished. To use your phone to review the Mac over trusted Wi-Fi, stop the server with Control-C and run the following command.

```sh
./swipe-clean --lan --files-only
```

The **Start SwipeClean on Wi-Fi.command** launcher runs the same command. Keep Terminal open while reviewing. Each launch prints fresh links. Anyone with a valid link and network access can use the enabled review actions. Wi-Fi traffic uses HTTP.

For access over cellular or another network, follow the [private HTTPS setup](docs/USER_GUIDE.md#reach-your-mac-over-cellular-or-another-network).

Windows and Linux users can open the web interface in a browser to review a connected Mac. Hosting SwipeClean to review a computer’s own storage currently requires macOS.

## Run on iPhone

Open `iPhone/SwipeClean.xcodeproj` in Xcode on a Mac. Select the **SwipeClean** target and an iPhone simulator, then choose **Product → Run**. For a physical iPhone, select your signing team and a unique bundle identifier under **Signing & Capabilities**, choose the connected phone, enable Developer Mode if prompted and run. The deployment target is iOS 17. The iPhone app is distributed as source. To update an installed copy, select the same signing team, bundle identifier and physical iPhone, then choose **Product → Run** again. Open **Photos → Connect iPhone Photos** for photos and videos, or **Files → Choose a folder** for documents.

## Documentation

- [User guide](docs/USER_GUIDE.md) covers previews, organizing, removal, recovery and troubleshooting.
- [Technical specifications](docs/SPECIFICATIONS.md) describes platform requirements, data storage, access controls, codec limits and validation.
