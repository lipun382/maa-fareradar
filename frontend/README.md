# MAA FareRadar — Progressive Web App & Bubblewrap TWA Package

## Included Files
- `index.html` — PWA-enabled MAA FareRadar web app (install prompt + offline badge + service worker registration).
- `manifest.webmanifest` — Web App Manifest (`standalone` display, theme `#0f172a`, 192x192 & 512x512 icons).
- `sw.js` — Service Worker with precaching and network-first offline fallback.
- `icons/icon-192.png`, `icons/icon-512.png` — Maskable & standard PWA icons.
- `.well-known/assetlinks.json` — Digital Asset Links template to hide the Chrome URL bar in Trusted Web Activity (TWA).

## 1. Host over HTTPS
Deploy this folder to any HTTPS static host (Cloudflare Pages, Vercel, Netlify, GitHub Pages, or Firebase Hosting).
Verify in Chrome DevTools -> Application -> Manifest & Service Workers that both load cleanly with zero errors.

## 2. Generate the Android App Bundle (.aab) with Bubblewrap
Requires Node.js 18+. On first run, Bubblewrap can automatically download JDK and Android CLI tools.

```bash
npm install -g @bubblewrap/cli
mkdir maa-fareradar-twa && cd maa-fareradar-twa
bubblewrap init --manifest=https://YOUR-DOMAIN.COM/manifest.webmanifest
bubblewrap build
```

This creates:
- `app-release-bundle.aab` (upload this to Google Play Console)
- `android.keystore` (keep this file and password safe—you need it for every future update)

## 3. Configure Digital Asset Links (Hide Chrome Address Bar)
1. Get your signing certificate SHA-256 fingerprint:
   - From local keystore: `keytool -list -v -keystore android.keystore -alias android`
   - After uploading to Google Play Console (recommended): copy the **App signing key certificate SHA-256** from **Play Console -> Setup -> App signing**.
2. Update `.well-known/assetlinks.json` with your exact `package_name` (from `bubblewrap init`) and `sha256_cert_fingerprints`, then re-deploy so `https://YOUR-DOMAIN.COM/.well-known/assetlinks.json` returns `200 OK` with `Content-Type: application/json`.

## 4. Target API Level & Play Store Submission
- Ensure your generated `twa-manifest.json` / `app/build.gradle` targets **Android 16 (API level 36)** or higher (required for new Play Store apps starting August 31, 2026).
- Upload `app-release-bundle.aab` to the **Closed testing** track in Google Play Console (personal accounts created after Nov 13, 2023 need 12 opted-in testers for 14 continuous days before applying for Production).
