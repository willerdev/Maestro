import { Image, View } from "react-native";

type Props = { size?: number; rounded?: boolean };

const logo = require("../assets/maestro-logo.png");

/** White tile with the grey Maestro mark. */
export function MaestroLogoMark({ size = 40, rounded = true }: Props) {
  const r = rounded ? size * 0.22 : 0;
  return (
    <View style={{ width: size, height: size, borderRadius: r, overflow: "hidden", backgroundColor: "#FFFFFF" }}>
      <Image source={logo} style={{ width: size, height: size }} accessibilityLabel="Maestro" />
    </View>
  );
}

/** Raster logo asset for splash / larger brand moments. */
export function MaestroLogoImage({ size = 72 }: { size?: number }) {
  return (
    <View style={{ width: size, height: size, borderRadius: size * 0.22, overflow: "hidden", backgroundColor: "#FFFFFF" }}>
      <Image source={logo} style={{ width: size, height: size }} accessibilityLabel="Maestro" />
    </View>
  );
}
