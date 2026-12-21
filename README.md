# ClipKey — Cross-Device 10s Meme & Video Keyboard App

**ClipKey** is a native **Windows Desktop App** and **Android Keyboard App (IME)** backed by **Supabase** (Auth, Postgres, Storage, Edge Functions).

## Download & Install (Free on GitHub Releases)
- **Windows PC**: Download `ClipKey-Windows.exe` from the [Releases](../../releases) page and run it.
- **Android Phone**: Download `ClipKey-Android.apk` from the [Releases](../../releases) page, install it, and enable **ClipKey Meme Keyboard** in *Settings > System > Keyboard*.

## Features
- **Secure Username + Password Login**:
  - Create a unique username & password (with optional recovery email), password strength validation, 5-attempt brute-force lockout, optional TOTP 2FA, and Security Activity Log.
  - **Remember Me**: Sessions are encrypted locally with Windows DPAPI (on PC) and Android `EncryptedSharedPreferences` (on Android) so you stay signed in automatically across restarts.
- **Upload, Import & 10-Second Trimmer (with Audio)**:
  - Upload local videos, images, GIFs, or text memes—or import YouTube videos / Instagram Reels by URL.
  - Trim any video/reel/short to **at most 10.0 seconds** with AAC audio preserved (`H.264 + AAC`).
- **Live Typewriter / Keyboard Suggestions**:
  - **Windows**: Runs in the system tray and displays a non-focus-stealing suggestion bar above your cursor as you type saved keywords. Click to copy/paste (`CF_HDROP` / `CF_DIB` / text) into WhatsApp Desktop, Telegram, Discord, or drag directly into Instagram Web.
  - **Android**: Custom `InputMethodService` keyboard with a live Meme Suggestion Strip above the QWERTY keys and 1-tap `commitContent` / targeted `ACTION_SEND` into WhatsApp and Instagram.

## Build from Source

### Windows App
```powershell
cd apps/windows
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
$env:PYTHONPATH = "."
python -m clipkey.main
```

### Android App
Open `apps/android/` in Android Studio (AGP 8.7+, JDK 17) and run or build `assembleDebug`.
