import { loadAsync } from "expo-font";

const FONT_REGULAR = "Roboto-Regular";
const FONT_MEDIUM = "Roboto-Medium";
const FONT_BOLD = "Roboto-Bold";

let appFontReady = false;

export function installAppFont() {
  /* Android already uses Roboto. Leave the platform text components unchanged. */
}

export function appFontsReady() {
  return appFontReady;
}

export async function loadAppFonts() {
  try {
    await loadAsync({
      [FONT_REGULAR]: require("../assets/fonts/Roboto-Regular.ttf"),
      [FONT_MEDIUM]: require("../assets/fonts/Roboto-Medium.ttf"),
      [FONT_BOLD]: require("../assets/fonts/Roboto-Bold.ttf"),
    });
    appFontReady = true;
  } catch {
    appFontReady = false;
  }
}
