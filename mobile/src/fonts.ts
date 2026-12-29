import React from "react";
import { StyleSheet, Text, TextInput, type TextStyle } from "react-native";
import { loadAsync } from "expo-font";

const FONT_REGULAR = "Roboto-Regular";
const FONT_MEDIUM = "Roboto-Medium";
const FONT_BOLD = "Roboto-Bold";

let appFontReady = false;

function familyForWeight(weight: TextStyle["fontWeight"]): string {
  const value = String(weight || "400");
  if (value === "700" || value === "800" || value === "900" || value === "bold") return FONT_BOLD;
  if (value === "500" || value === "600") return FONT_MEDIUM;
  return FONT_REGULAR;
}

function withAppFont<P extends { style?: unknown }>(Orig: React.ComponentType<P>, name: string) {
  const Wrapped = React.forwardRef<unknown, P>((props, ref) => {
    const flat = StyleSheet.flatten(props.style as TextStyle) as TextStyle | undefined;
    if (!appFontReady || flat?.fontFamily) {
      return React.createElement(Orig, { ...props, ref } as P & { ref: typeof ref });
    }
    return React.createElement(Orig, {
      ...props,
      ref,
      style: [props.style, { fontFamily: familyForWeight(flat?.fontWeight), fontWeight: "400" }],
    } as P & { ref: typeof ref });
  });
  Wrapped.displayName = name;
  return Wrapped;
}

export function installAppFont() {
  // Patch the live CommonJS exports so every screen picks up Roboto.
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const rn = require("react-native") as { Text: typeof Text; TextInput: typeof TextInput };
  rn.Text = withAppFont(Text, "Text") as unknown as typeof Text;
  rn.TextInput = withAppFont(TextInput, "TextInput") as unknown as typeof TextInput;
}

export async function loadAppFonts() {
  await loadAsync({
    [FONT_REGULAR]: require("../assets/fonts/Roboto-Regular.ttf"),
    [FONT_MEDIUM]: require("../assets/fonts/Roboto-Medium.ttf"),
    [FONT_BOLD]: require("../assets/fonts/Roboto-Bold.ttf"),
  });
  appFontReady = true;
}

installAppFont();
