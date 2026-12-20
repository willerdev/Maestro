import { spawnSync } from "child_process";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const frontend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repo = path.resolve(frontend, "..");
const android = path.join(frontend, "android");
const localJdk = path.join(repo, ".tools", "jdk");
const localSdk = path.join(repo, ".tools", "android-sdk");
const localGradle = path.join(repo, ".tools", "gradle-8.11.1", "bin", process.platform === "win32" ? "gradle.bat" : "gradle");

if (!process.env.JAVA_HOME && fs.existsSync(path.join(localJdk, "bin", "java"))) {
  process.env.JAVA_HOME = localJdk;
}
if (!process.env.ANDROID_HOME && fs.existsSync(localSdk)) {
  process.env.ANDROID_HOME = localSdk;
  process.env.ANDROID_SDK_ROOT = localSdk;
}
if (process.env.JAVA_HOME) {
  process.env.PATH = `${path.join(process.env.JAVA_HOME, "bin")}${path.delimiter}${process.env.PATH || ""}`;
}

function run(command, args, cwd, env = {}) {
  const result = spawnSync(command, args, {
    cwd,
    env: { ...process.env, ...env },
    stdio: "inherit",
    shell: process.platform === "win32",
  });
  if (result.status !== 0) {
    throw new Error(`${command} ${args.join(" ")} failed`);
  }
}

const api = process.env.NEXT_PUBLIC_API_URL || process.env.MAESTRO_APK_API_URL || "http://10.0.2.2:8000";
run(process.execPath, [path.join(frontend, "scripts", "write-apk-config.mjs")], frontend, {
  NEXT_PUBLIC_API_URL: api,
});
run("npx", ["next", "build"], frontend, {
  CAPACITOR_BUILD: "1",
  NEXT_PUBLIC_CAPACITOR: "1",
  NEXT_PUBLIC_API_URL: api,
});
run(process.execPath, [path.join(frontend, "scripts", "write-apk-config.mjs")], frontend, {
  NEXT_PUBLIC_API_URL: api,
});

if (!fs.existsSync(android)) {
  run("npx", ["cap", "add", "android"], frontend);
}
if (process.env.ANDROID_HOME) {
  fs.writeFileSync(path.join(android, "local.properties"), `sdk.dir=${process.env.ANDROID_HOME}\n`);
}
run("npx", ["cap", "sync", "android"], frontend);

if (fs.existsSync(localGradle)) {
  run(localGradle, ["assembleDebug"], android);
} else {
  const gradlew = process.platform === "win32" ? "gradlew.bat" : "./gradlew";
  run(gradlew, ["assembleDebug"], android);
}

const built = path.join(android, "app", "build", "outputs", "apk", "debug", "app-debug.apk");
if (!fs.existsSync(built)) {
  throw new Error(`APK missing: ${built}`);
}
const destDir = path.join(repo, "dist");
fs.mkdirSync(destDir, { recursive: true });
const dest = path.join(destDir, "Maestro.apk");
fs.copyFileSync(built, dest);
console.log(`Wrote ${dest}`);
