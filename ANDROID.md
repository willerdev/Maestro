# Maestro Android APK

The Android app is the existing Maestro desk, wrapped with Capacitor. The UI is the Next.js desk in `frontend/`. The API stays the Python FastAPI service.

## Requirements

- Node.js 22
- JDK 21
- Android SDK with platform 35, build-tools 35, and platform-tools
- Gradle 8.11.1 (the project wrapper downloads it on the first `./gradlew` run)
- Android Studio is optional. The command-line SDK is enough to produce the APK.

Set `JAVA_HOME` and `ANDROID_HOME` before building. If they are unset, `npm run apk` uses a local JDK and SDK under `.tools/jdk` and `.tools/android-sdk` when those folders exist. If `.tools/gradle-8.11.1/bin/gradle` exists, the APK script uses that Gradle instead of downloading the wrapper distribution.

## API URL

The APK cannot use Next.js `/api` rewrites. It calls the Maestro API directly.

- Default for the Android emulator: `http://10.0.2.2:8000` (the host machine API on port 8000)
- A physical phone needs a reachable API, for example `NEXT_PUBLIC_API_URL=http://192.168.1.20:8000` or the hosted Maestro API URL
- Override at build time: `NEXT_PUBLIC_API_URL=https://your-maestro-api.example`
- Runtime override inside the APK assets: `frontend/public/maestro-config.js` (`window.MAESTRO_API_URL`)

Auth uses the existing Bearer `tg_access` token. The backend CORS list includes the Capacitor origin `https://localhost`.

## Rebuild

```bash
cd frontend
npm install
NEXT_PUBLIC_API_URL=http://10.0.2.2:8000 npm run apk
```

The APK is written to `dist/Maestro.apk`.

```bash
# Sync only, after a web build
npm run apk:sync
```

Install on a device or emulator:

```bash
adb install -r dist/Maestro.apk
```
