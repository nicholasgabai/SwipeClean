# SwipeClean

SwipeClean helps you review personal files one folder at a time. The Mac app runs a local web interface. The native iPhone app works with folders you select in Files. Both are free to use under the [MIT License](LICENSE).

| What you want to review | Where to start |
| --- | --- |
| Files on a Mac | Open **Files** in the Mac web app. |
| A drive attached to the Mac | Open **External drives**, choose the drive, then **Review and edit folder** or **Edit file**. |
| The Mac from a phone | Start the Wi-Fi launcher and open the private phone link on the same trusted network. |
| Files stored on the iPhone | Build and run the native iPhone app, then select **Choose a folder → On My iPhone**. |
| Photos managed by Apple Photos on the Mac | Open **Apple Photos** in the Mac web app and grant access when prompted. |

## Start on macOS

Download the source using **Code → Download ZIP**, extract it, and open Terminal in the extracted folder. Install Apple's Xcode Command Line Tools if the Mac prompts for them. The server uses the system Python 3 and its standard library.

```sh
./swipe-clean --files-only
```

Open the **On this Mac** link printed in Terminal. To use your phone to review the Mac over trusted Wi-Fi, stop the server with Control-C and run the following command.

```sh
./swipe-clean --lan --files-only
```

The **Start SwipeClean on Wi-Fi.command** launcher runs the same command. Keep Terminal open while reviewing. Each launch prints fresh links. Anyone with a valid link and network access can use the enabled review actions. Wi-Fi traffic uses HTTP.

## Run on iPhone

Open `iPhone/SwipeClean.xcodeproj` in Xcode on a Mac. Select the **SwipeClean** target and an iPhone simulator, then choose **Product → Run**. For a physical iPhone, select your signing team and a unique bundle identifier under **Signing & Capabilities**, choose the connected phone, enable Developer Mode if prompted and run. The deployment target is iOS 17. The iPhone app is distributed as source. It works independently of the Mac server once installed.

## Documentation

- [User guide](docs/USER_GUIDE.md) covers previews, organizing, removal, recovery and troubleshooting.
- [Technical specifications](docs/SPECIFICATIONS.md) describes platform requirements, data storage, access controls, codec limits and validation.
