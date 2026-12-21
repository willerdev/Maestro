import { Image, View } from "react-native";
import Svg, { Path, Rect } from "react-native-svg";
import { colors } from "./theme";

type Props = { size?: number; rounded?: boolean };

/** Crisp SVG mark matching the Maestro blue palette. */
export function MaestroLogoMark({ size = 40, rounded = true }: Props) {
  const r = rounded ? size * 0.22 : 0;
  return (
    <Svg width={size} height={size} viewBox="0 0 64 64" accessibilityLabel="Maestro">
      <Rect x="0" y="0" width="64" height="64" rx={r} fill={colors.prussian3} />
      <Path
        d="M12 46 L22 18 L32 38 L42 18 L52 46"
        fill="none"
        stroke={colors.smartBlue}
        strokeWidth="5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <Path d="M22 18 L32 38 L42 18 Z" fill={colors.sapphire} opacity="0.9" />
      <Path d="M28 46 H36" stroke={colors.lavenderGrey} strokeWidth="3" strokeLinecap="round" />
    </Svg>
  );
}

/** Raster logo asset for splash / larger brand moments. */
export function MaestroLogoImage({ size = 72 }: { size?: number }) {
  return (
    <View style={{ width: size, height: size, borderRadius: size * 0.22, overflow: "hidden", backgroundColor: colors.prussian3 }}>
      <Image source={require("../assets/maestro-logo.jpg")} style={{ width: size, height: size }} accessibilityLabel="Maestro" />
    </View>
  );
}
